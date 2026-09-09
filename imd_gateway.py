"""
IMD API Gateway client (https://api.imd.gov.in).

Responsibilities:
  * authentication (JWT bearer / api-key header / query key -- see imd_endpoints)
  * IP-whitelist detection with an actionable diagnostic instead of a bare 403
  * on-disk response caching with TTL, so a demo does not re-hit rate limits
  * polite rate limiting + backoff retry on 429/5xx
  * tolerant normalisation of responses into flat dict records
  * a provenance tag on every record: LIVE-API vs CACHED-API

Nothing here invents data. If the gateway cannot be reached, the client raises;
choosing to fall back to an offline fixture is a decision made explicitly by the
caller (run_live.py --allow-fixtures), and fixtures are tagged SYNTHETIC-FIXTURE
everywhere they appear.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import imd_endpoints as EP
from provenance import Origin, Provenance


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class IMDGatewayError(RuntimeError):
    pass


class IPNotWhitelistedError(IMDGatewayError):
    """Raised when the gateway rejects us in a way consistent with IP whitelisting."""


class AuthError(IMDGatewayError):
    pass


class RateLimitedError(IMDGatewayError):
    pass


class EndpointNotFoundError(IMDGatewayError):
    """Configured path 404s -- almost certainly the UNVERIFIED path is wrong."""


# ---------------------------------------------------------------------------
# Disk cache
# ---------------------------------------------------------------------------
class ResponseCache:
    """Simple keyed JSON cache on disk, with TTL and stale-fallback support."""

    def __init__(self, cache_dir: str = "cache/imd", ttl_seconds: int = 6 * 3600):
        self.cache_dir = cache_dir
        self.ttl = ttl_seconds
        os.makedirs(self.cache_dir, exist_ok=True)

    def _key(self, url: str, params: dict) -> str:
        blob = url + "?" + urllib.parse.urlencode(sorted(params.items()))
        return hashlib.sha256(blob.encode()).hexdigest()[:24]

    def path_for(self, url: str, params: dict) -> str:
        return os.path.join(self.cache_dir, self._key(url, params) + ".json")

    def get(self, url: str, params: dict, allow_stale: bool = False):
        """Return (payload, fetched_at, is_stale) or None."""
        p = self.path_for(url, params)
        if not os.path.exists(p):
            return None
        try:
            with open(p, encoding="utf-8") as fh:
                blob = json.load(fh)
        except (json.JSONDecodeError, OSError):
            return None
        age = time.time() - blob.get("_cached_at_epoch", 0)
        is_stale = age > self.ttl
        if is_stale and not allow_stale:
            return None
        return blob.get("payload"), blob.get("_cached_at_iso"), is_stale

    def put(self, url: str, params: dict, payload) -> None:
        now = time.time()
        blob = {
            "_cached_at_epoch": now,
            "_cached_at_iso": _dt.datetime.fromtimestamp(
                now, _dt.timezone.utc).isoformat(timespec="seconds"),
            "_url": url,
            "_params": params,
            "payload": payload,
        }
        tmp = self.path_for(url, params) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(blob, fh, indent=1)
        os.replace(tmp, self.path_for(url, params))

    def describe(self) -> str:
        try:
            files = [f for f in os.listdir(self.cache_dir) if f.endswith(".json")]
        except OSError:
            return "cache unavailable"
        return f"{len(files)} cached response(s) in {self.cache_dir} (TTL {self.ttl}s)"


# ---------------------------------------------------------------------------
# Tolerant field extraction
# ---------------------------------------------------------------------------
def _canon(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def pick(record: dict, candidates: list[str], default=None):
    """Case/underscore/space-insensitive lookup over candidate key names."""
    canon_rec = {_canon(k): v for k, v in record.items()}
    for cand in candidates:
        if cand in record:
            return record[cand]
        c = _canon(cand)
        if c in canon_rec:
            return canon_rec[c]
    return default


def to_float(v, default=None):
    """IMD payloads mix numbers, numeric strings and sentinels like 'NIL'/'-'/''."""
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s.lower() in ("", "-", "na", "n/a", "nil", "null", "none", "trace", "t"):
        # 'TRACE' in IMD rainfall reporting means >0 but <0.1 mm
        return 0.0 if s.lower() in ("trace", "t", "nil") else default
    s = re.sub(r"[^0-9.\-+eE]", "", s)
    try:
        return float(s)
    except ValueError:
        return default


def extract_records(payload, record_paths: list) -> list[dict]:
    """Find the list-of-records inside an unknown response envelope."""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if not isinstance(payload, dict):
        return []
    for path in record_paths:
        node = payload
        ok = True
        for key in path:
            if isinstance(node, dict) and key in node:
                node = node[key]
            else:
                ok = False
                break
        if ok:
            if isinstance(node, list):
                return [r for r in node if isinstance(r, dict)]
            if isinstance(node, dict) and node and all(
                    isinstance(v, dict) for v in node.values()):
                return list(node.values())
    # last resort: first list-of-dicts anywhere in the envelope
    for v in payload.values():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return v
    return []


def normalize(records: list[dict], field_map: dict) -> list[dict]:
    """Map raw records onto our logical field names, keeping the raw copy."""
    out = []
    for raw in records:
        rec = {logical: pick(raw, cands) for logical, cands in field_map.items()}
        rec["_raw"] = raw
        out.append(rec)
    return out


# ---------------------------------------------------------------------------
# The client
# ---------------------------------------------------------------------------
class IMDGatewayClient:
    def __init__(self, api_key: str | None = None, base_url: str = EP.BASE_URL,
                 cache_dir: str = "cache/imd", ttl_seconds: int = 6 * 3600,
                 min_interval: float = 1.2, timeout: int = 20,
                 offline: bool = False, ledger=None):
        self.api_key = api_key or os.environ.get("IMD_API_KEY") or None
        self.base_url = base_url.rstrip("/")
        self.cache = ResponseCache(cache_dir, ttl_seconds)
        self.min_interval = min_interval   # seconds between live calls
        self.timeout = timeout
        self.offline = offline             # cache-only; never touch the network
        self.ledger = ledger
        self._last_call = 0.0
        self._jwt = None
        self.public_ip = None

    # -- auth ---------------------------------------------------------------
    def _auth_headers(self) -> dict:
        token = self._jwt or self.api_key
        if not token:
            return {}
        if EP.AUTH_STYLE == "bearer":
            return {"Authorization": f"Bearer {token}"}
        if EP.AUTH_STYLE == "header_key":
            return {EP.AUTH_HEADER_NAME: token}
        return {}

    def _auth_params(self) -> dict:
        token = self._jwt or self.api_key
        if token and EP.AUTH_STYLE == "query_key":
            return {EP.AUTH_QUERY_NAME: token}
        return {}

    def login(self, username: str, password: str) -> str:
        """
        Exchange portal credentials for a JWT, if the gateway works that way.
        UNVERIFIED: TOKEN_PATH and the body field names come from imd_endpoints.
        """
        url = self.base_url + EP.TOKEN_PATH
        body = json.dumps({"username": username, "password": password}).encode()
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": "application/json", "User-Agent": self._ua()})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise AuthError(f"login failed: HTTP {e.code} at {url}") from e
        token = pick(payload, ["token", "access_token", "jwt", "id_token"])
        if not token:
            raise AuthError(f"login response had no recognisable token: "
                            f"{list(payload)[:8]}")
        self._jwt = token
        return token

    @staticmethod
    def _ua() -> str:
        return "rainfall-downscaler/1.0 (+IMD gateway client)"

    # -- diagnostics --------------------------------------------------------
    def detect_public_ip(self) -> str | None:
        """
        IMD whitelists by source IP. Knowing the egress IP is the single most
        useful thing to print when the gateway refuses us, because that is the
        value that has to be registered on the portal.
        """
        if self.public_ip or self.offline:
            return self.public_ip
        for svc in ("https://api.ipify.org", "https://checkip.amazonaws.com",
                    "https://ifconfig.me/ip"):
            try:
                req = urllib.request.Request(svc, headers={"User-Agent": self._ua()})
                with urllib.request.urlopen(req, timeout=6) as r:
                    ip = r.read().decode().strip()
                if re.fullmatch(r"[0-9a-fA-F.:]{7,45}", ip):
                    self.public_ip = ip
                    return ip
            except Exception:
                continue
        return None

    def _whitelist_hint(self, status: int, body: str) -> str:
        ip = self.detect_public_ip()
        return (
            f"\n  IMD gateway refused the request (HTTP {status}).\n"
            f"  This machine's public egress IP is: {ip or 'UNKNOWN (lookup failed)'}\n"
            f"  IMD's gateway whitelists by source IP as well as by key, so check:\n"
            f"    1. that IP is registered against your account at "
            f"{self.base_url}/ (Login -> profile/IP registration)\n"
            f"    2. your API key is current and sent in the style the reference\n"
            f"       specifies -- currently AUTH_STYLE={EP.AUTH_STYLE!r} in "
            f"imd_endpoints.py\n"
            f"    3. if you are on a dynamic/CGNAT/VPN connection, the egress IP\n"
            f"       may have changed since you registered it\n"
            f"  Gateway said: {body[:300]!r}"
        )

    # -- core fetch ---------------------------------------------------------
    def _throttle(self) -> None:
        wait = self.min_interval - (time.time() - self._last_call)
        if wait > 0:
            time.sleep(wait)

    def _raw_get(self, url: str, params: dict, retries: int = 3):
        """One live HTTP GET with throttling and backoff. Returns parsed JSON."""
        qs = urllib.parse.urlencode({**params, **self._auth_params()})
        full = url + ("?" + qs if qs else "")
        headers = {"User-Agent": self._ua(), "Accept": "application/json",
                   **self._auth_headers()}
        last_exc = None
        for attempt in range(retries):
            self._throttle()
            self._last_call = time.time()
            try:
                req = urllib.request.Request(full, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = resp.read().decode("utf-8", "replace")
                ctype = "application/json"
                try:
                    return json.loads(body), full
                except json.JSONDecodeError:
                    raise IMDGatewayError(
                        f"expected JSON from {full} but got {ctype} starting "
                        f"{body[:200]!r}. If this is HTML, the path in "
                        f"imd_endpoints.py is probably wrong.")
            except urllib.error.HTTPError as e:
                body = ""
                try:
                    body = e.read().decode("utf-8", "replace")
                except Exception:
                    pass
                if e.code == 404:
                    raise EndpointNotFoundError(
                        f"HTTP 404 for {full}\n"
                        f"  The path is marked UNVERIFIED in imd_endpoints.py.\n"
                        f"  Open the official API reference and correct it, then "
                        f"re-run `python run_live.py probe`.") from e
                if e.code in (401, 403):
                    low = body.lower()
                    if any(t in low for t in ("ip", "whitelist", "forbidden",
                                              "not allowed", "denied")):
                        raise IPNotWhitelistedError(
                            self._whitelist_hint(e.code, body)) from e
                    raise AuthError(
                        f"HTTP {e.code} from {full}. Key rejected or missing."
                        + self._whitelist_hint(e.code, body)) from e
                if e.code == 429 or e.code >= 500:
                    last_exc = e
                    backoff = min(2 ** attempt * 2.0, 20.0)
                    print(f"    [retry] HTTP {e.code}, backing off {backoff:.0f}s "
                          f"(attempt {attempt + 1}/{retries})")
                    time.sleep(backoff)
                    continue
                raise IMDGatewayError(f"HTTP {e.code} from {full}: {body[:200]}") from e
            except urllib.error.URLError as e:
                last_exc = e
                backoff = min(2 ** attempt * 2.0, 20.0)
                print(f"    [retry] network error {e.reason}, backing off "
                      f"{backoff:.0f}s (attempt {attempt + 1}/{retries})")
                time.sleep(backoff)
        if isinstance(last_exc, urllib.error.HTTPError) and last_exc.code == 429:
            raise RateLimitedError(f"still rate limited after {retries} attempts: {full}")
        raise IMDGatewayError(f"giving up on {full} after {retries} attempts: {last_exc}")

    def fetch(self, endpoint_key: str, params: dict | None = None,
              force_refresh: bool = False):
        """
        Fetch + normalise one endpoint.

        Returns (records, provenance). Cache is consulted first unless
        force_refresh. On a live failure we fall back to STALE cache if any
        exists (tagged CACHED-API, with the original fetch time) rather than
        inventing data.
        """
        spec = EP.ENDPOINTS[endpoint_key]
        params = {**spec.params, **(params or {})}
        url = self.base_url + spec.path

        # 1. fresh cache
        if not force_refresh:
            hit = self.cache.get(url, params)
            if hit:
                payload, fetched_at, _ = hit
                recs = normalize(extract_records(payload, spec.record_paths),
                                 spec.field_map)
                return recs, Provenance(Origin.CACHED_API, endpoint_key,
                                        fetched_at, url,
                                        f"{len(recs)} records, cache hit")

        # 2. offline mode: stale cache or bust
        if self.offline:
            hit = self.cache.get(url, params, allow_stale=True)
            if hit:
                payload, fetched_at, _ = hit
                recs = normalize(extract_records(payload, spec.record_paths),
                                 spec.field_map)
                return recs, Provenance(Origin.CACHED_API, endpoint_key,
                                        fetched_at, url,
                                        f"{len(recs)} records, STALE cache "
                                        f"(offline mode)")
            raise IMDGatewayError(
                f"offline mode and no cached response for {endpoint_key}. "
                f"Run once with network access, or use --allow-fixtures.")

        if not (self.api_key or self._jwt):
            raise AuthError(
                "no IMD API key configured. Set IMD_API_KEY in the environment "
                "or pass --api-key. Register at https://api.imd.gov.in/ to get "
                "one (and to whitelist this machine's IP).")

        # 3. live
        try:
            payload, full = self._raw_get(url, params)
        except IMDGatewayError:
            hit = self.cache.get(url, params, allow_stale=True)
            if hit:
                payload, fetched_at, _ = hit
                recs = normalize(extract_records(payload, spec.record_paths),
                                 spec.field_map)
                if self.ledger:
                    self.ledger.warn(
                        f"{endpoint_key}: live fetch failed, replaying STALE "
                        f"cached response from {fetched_at}")
                return recs, Provenance(Origin.CACHED_API, endpoint_key,
                                        fetched_at, url,
                                        f"{len(recs)} records, STALE cache after "
                                        f"live failure")
            raise

        self.cache.put(url, params, payload)
        raw = extract_records(payload, spec.record_paths)
        recs = normalize(raw, spec.field_map)
        if not recs:
            keys = list(payload)[:10] if isinstance(payload, dict) else type(payload).__name__
            if self.ledger:
                self.ledger.warn(
                    f"{endpoint_key}: response parsed but no records found. "
                    f"Envelope keys: {keys}. Adjust record_paths in imd_endpoints.py.")
        now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")
        return recs, Provenance(Origin.LIVE_API, endpoint_key, now, full,
                                f"{len(recs)} records")

    # -- endpoint discovery -------------------------------------------------
    def probe(self) -> list[dict]:
        """
        Test every configured endpoint path and report what the gateway says.
        Use this to correct the UNVERIFIED paths in imd_endpoints.py.
        """
        results = []
        for key, spec in EP.ENDPOINTS.items():
            url = self.base_url + spec.path
            entry = {"endpoint": key, "url": url}
            try:
                payload, _ = self._raw_get(url, spec.params, retries=1)
                recs = extract_records(payload, spec.record_paths)
                entry.update(status="OK", n_records=len(recs),
                             sample_keys=sorted(recs[0])[:15] if recs else [],
                             envelope=list(payload)[:10]
                             if isinstance(payload, dict) else "list")
            except IMDGatewayError as e:
                entry.update(status=type(e).__name__, message=str(e)[:400])
            results.append(entry)
        return results

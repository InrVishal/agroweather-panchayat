"""Product-flow diagram for the SIH26074 hackathon prototype."""
import os

W, H = 720, 1280
FONT = "'Segoe UI',Roboto,Arial,sans-serif"
S = []


def esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def txt(x, y, t, size=15, weight="600", fill="#1b2a26"):
    S.append(
        f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" '
        f'font-weight="{weight}" fill="{fill}" text-anchor="middle">{esc(t)}</text>'
    )


def box(y, title, sub, fill="#e8f2ee", stroke="#2e7d57"):
    S.append(
        f'<rect x="160" y="{y}" width="400" height="86" rx="10" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="1.8"/>'
    )
    txt(360, y + 36, title, 17, "700", "#12352c")
    txt(360, y + 62, sub, 12.5, "400", "#3d5a52")


def arrow(y):
    S.append(f'<path d="M 360 {y} L 360 {y + 28}" stroke="#5d6d68" stroke-width="2" '
             f'marker-end="url(#arrow)"/>')


def build():
    S.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
    S.append('<rect width="100%" height="100%" fill="#f7faf8"/>')
    S.append('<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="4" refY="4" orient="auto">'
             '<path d="M0,0 L8,4 L0,8 z" fill="#5d6d68"/></marker></defs>')
    txt(360, 48, "AgroWeather Panchayat — product flow", 22, "700")
    txt(360, 74, "Demonstration of the intended decision path", 13, "400", "#5d6d68")
    steps = [
        (110, "USER", "Judge / extension officer / farmer"),
        (224, "SELECT LOCATION", "India → Karnataka → district → block → Panchayat"),
        (338, "SELECT FORECAST PERIOD", "Date and lead from verified ECMWF archive"),
        (452, "FORECAST ENGINE", "0.25° cell sample if available; Panchayat pending"),
        (566, "RAINFALL DISTRIBUTION", "UI present; model pending validation"),
        (680, "UNCERTAINTY", "Predictive interval — research stage"),
        (794, "THRESHOLD PROBABILITIES", ">10 / >25 / >50 mm — not fabricated in Real Data mode"),
        (908, "AGRO-ADVISORY", "Irrigation, spray, sow, fertiliser, harvest, heavy rain"),
        (1022, "ACTION", "Decision support only after a validated forecast exists"),
    ]
    for i, (y, title, sub) in enumerate(steps):
        box(y, title, sub)
        if i < len(steps) - 1:
            arrow(y + 86)
    txt(360, 1160, "Real Data mode never invents rainfall.", 13, "700", "#b23b2a")
    txt(360, 1184, "Demo mode is labelled: DEMONSTRATION SCENARIO — NOT A LIVE FORECAST", 12, "400", "#7a5300")
    txt(360, 1220, "SIH26074 · docs/HACKATHON_PRODUCT_FLOW.svg", 11, "400", "#78909c")
    S.append("</svg>")
    return "\n".join(S)


if __name__ == "__main__":
    os.makedirs("docs", exist_ok=True)
    svg = build()
    open("docs/HACKATHON_PRODUCT_FLOW.svg", "w", encoding="utf-8").write(svg)
    print("wrote docs/HACKATHON_PRODUCT_FLOW.svg")
    try:
        try:
            import ecmwflibs
            _p = os.path.dirname(ecmwflibs.__file__)
            os.add_dll_directory(_p)
            os.environ["PATH"] = _p + os.pathsep + os.environ.get("PATH", "")
        except Exception:
            pass
        from svglib.svglib import svg2rlg
        from reportlab.graphics import renderPM
        d = svg2rlg("docs/HACKATHON_PRODUCT_FLOW.svg")
        renderPM.drawToFile(d, "docs/HACKATHON_PRODUCT_FLOW.png", fmt="PNG", dpi=120)
        print("wrote docs/HACKATHON_PRODUCT_FLOW.png")
    except Exception as e:
        print("PNG rasterisation failed:", e)

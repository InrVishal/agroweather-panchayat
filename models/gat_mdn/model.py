"""
Difference-Aware GAT + MDN shared model module.

SIH26074 hackathon research prototype.

Two architectures, both reused from the verified project code:

  * DifferenceGATConv  --  h_i = x_i W_self + sum_j a_ij (x_j - x_i) W_nb
                           The neighbourhood term is a sum of DIFFERENCES, so it
                           vanishes on a uniform neighbourhood and is NOT a convex
                           combination of neighbour values (the standard-GAT trap).
  * GAT_MDN             --  two difference-aware layers feeding an MDN head that
                           returns per-component softmax weights pi, mean mu, and a
                           positive softplus sigma.  Used to predict a residual
                           additive correction and a conditional distribution.

Numerical stability rules (enforced here, never in the experiment loop):
  * pi  -> softmax
  * sigma -> softplus(...) + 1e-3   (strictly positive)
  * log NLL via logsumexp (never a raw normal pdf, which underflows)
  * gradient clipping + a NaN/inf loss guard up the call stack
"""
from __future__ import annotations

import math

import torch
import torch.nn as nn
import torch.nn.functional as F

__all__ = ["DifferenceGATConv", "GAT_MDN", "GAT_Deterministic",
           "mdn_nll", "mdn_mean", "mdn_sample", "mdn_quantile"]


class DifferenceGATConv(nn.Module):
    """h_i = x_i W_self + sum_j a_ij (x_j - x_i) W_nb.

    edge_attr: [E, edge_dim] used as additive context for the attention logits so the
    graph can carry distance / elevation-difference / same-block flags.
    """

    def __init__(self, dim_in, dim_out, edge_dim, heads=4):
        super().__init__()
        assert dim_out % heads == 0, "dim_out must divide evenly across heads"
        self.h, self.d = heads, dim_out // heads
        self.w_self = nn.Linear(dim_in, dim_out)
        self.w_nb = nn.Linear(dim_in, dim_out)
        self.att = nn.Linear(2 * self.d + edge_dim, 1)
        self.edge_dim = edge_dim

    def forward(self, x, edge_index, edge_attr):
        n = x.size(0)
        src, dst = edge_index
        hs = self.w_self(x).view(n, self.h, self.d)
        hn = self.w_nb(x).view(n, self.h, self.d)
        diff = hn[src] - hn[dst]                            # (E, h, d)
        ea = edge_attr.unsqueeze(1).expand(-1, self.h, -1)
        logit = self.att(torch.cat([hn[dst], diff, ea], -1)).squeeze(-1)
        logit = torch.tanh(logit) * 5.0                      # bounded logits
        # softmax over incoming edges of each destination node (stably)
        m = torch.full((n, self.h), -1e30, device=x.device)
        m = m.index_reduce(0, dst, logit, "amax", include_self=True)
        e = torch.exp(logit - m[dst])
        s = torch.zeros((n, self.h), device=x.device).index_add_(0, dst, e) + 1e-12
        a = (e / s[dst]).unsqueeze(-1)                       # (E, h, 1)
        agg = torch.zeros((n, self.h, self.d), device=x.device)
        agg.index_add_(0, dst, a * diff)
        return (hs + agg).reshape(n, -1)


class GAT_MDN(nn.Module):
    """Difference-aware GAT + Mixture Density Network.

    Inputs are node-level feature rows [N, dim_in]; the graph topology is shared by the
    whole batch. Returns (log_pi, mu, sigma) each [N, k] for an MDN, or a point scalar
    [N] when mdn=False.
    """

    def __init__(self, dim_in, hidden=64, k=3, heads=4, edge_dim=3, mdn=True, dropout=0.0):
        super().__init__()
        self.mdn = mdn
        self.k = k
        self.g1 = DifferenceGATConv(dim_in, hidden, edge_dim, heads)
        self.g2 = DifferenceGATConv(hidden, hidden, edge_dim, heads)
        self.act = nn.GELU()
        self.drop = nn.Dropout(dropout) if dropout > 0 else nn.Identity()
        out = 3 * k if mdn else 1
        self.head = nn.Sequential(nn.Linear(hidden, hidden), nn.GELU(),
                                  nn.Linear(hidden, out))

    def forward(self, x, ei, ea):
        h = self.act(self.g1(x, ei, ea))
        h = self.drop(h)
        h = self.act(self.g2(h, ei, ea)) + h
        o = self.head(h)
        if not self.mdn:
            return o.squeeze(-1)
        pi, mu, sg = o[:, :self.k], o[:, self.k:2 * self.k], o[:, 2 * self.k:]
        return torch.log_softmax(pi, -1), mu, F.softplus(sg) + 1e-3


class GAT_Deterministic(GAT_MDN):
    """Convenience: the same graph encoder with a point output head."""

    def __init__(self, dim_in, hidden=64, heads=4, edge_dim=3, dropout=0.0):
        super().__init__(dim_in, hidden, k=1, heads=heads, edge_dim=edge_dim,
                         mdn=False, dropout=dropout)


class GATStateMDN(nn.Module):
    """Difference-Aware GAT encoder + per-station-day state-conditioned MDN head.

    The GAT runs ONCE over the station nodes, producing a node embedding H [n_st, hid]
    that carries spatial/terrain/neighbourhood structure.  Then, for each STATION-DAY
    row, the head consumes concat(H[node_of(row)], day_state(row)) and emits an MDN
    (or a deterministic scalar) for the residual r = y - fc.

    This is the honest formulation: the graph supplies the spatial term; the day-state
    conditions each day's distribution (so sigma can depend on THAT day's forecast).
    """

    def __init__(self, node_dim, state_dim, hid=64, k=3, heads=4, edge_dim=3,
                 mdn=True, layers=2, dropout=0.0):
        super().__init__()
        self.mdn = mdn
        self.k = k
        self.layers = layers
        self.g1 = DifferenceGATConv(node_dim, hid, edge_dim, heads)
        self.g2 = DifferenceGATConv(hid, hid, edge_dim, heads)
        self.act = nn.GELU()
        self.drop = nn.Dropout(dropout) if dropout > 0 else nn.Identity()
        enc_out = hid          # DifferenceGATConv total output is dim_out == hid
        head_in = enc_out + state_dim
        out = 3 * k if mdn else 1
        self.head = nn.Sequential(nn.Linear(head_in, hid), nn.GELU(),
                                  nn.Linear(hid, out))

    def encode(self, node_x, ei, ea):
        h = self.act(self.g1(node_x, ei, ea))
        h = self.drop(h)
        if self.layers >= 2:
            h = self.act(self.g2(h, ei, ea)) + h
        return h

    def forward(self, node_x, ei, ea, day_state, node_of):
        """node_x: [n_st, node_dim]; day_state: [N_row, state_dim]; node_of: [N_row]."""
        H = self.encode(node_x, ei, ea)                       # [n_st, hid*heads]
        x = torch.cat([H[node_of], day_state], dim=-1)        # [N_row, hid*heads+state]
        o = self.head(x)
        if not self.mdn:
            return o.squeeze(-1)
        pi, mu, sg = o[:, :self.k], o[:, self.k:2 * self.k], o[:, 2 * self.k:]
        return torch.log_softmax(pi, -1), mu, F.softplus(sg) + 1e-3


# ------------------------------------------------------------------ MDN math
def mdn_nll(log_pi, mu, sigma, y):
    """Stable negative log-likelihood of a Gaussian mixture.

    y: [N].   log_pi, mu, sigma: [N, k].
    """
    y = y.unsqueeze(-1)
    z = (y - mu) / sigma
    logp = -0.5 * z ** 2 - torch.log(sigma) - 0.9189385332046727  # -0.5 log(2 pi)
    return -torch.logsumexp(log_pi + logp, -1).mean()


def mdn_mean(log_pi, mu, sigma):
    """Mixture expectation.  sigma is unused but kept for a uniform signature."""
    return (torch.exp(log_pi) * mu).sum(-1)


def mdn_sample(log_pi, mu, sigma, n=1, seed=None):
    """Sample a batch of draws [N] per row from the mixture (one draw returned)."""
    pi = torch.exp(log_pi)
    g = torch.Generator(device=mu.device)
    if seed is not None:
        g.manual_seed(seed)
    idx = torch.multinomial(pi, 1, replacement=True, generator=g).squeeze(-1)
    m = torch.gather(mu, 1, idx.unsqueeze(-1)).squeeze(-1)
    s = torch.gather(sigma, 1, idx.unsqueeze(-1)).squeeze(-1)
    return m + s * torch.randn(m.shape, generator=g, device=mu.device)


def mdn_quantile(log_pi, mu, sigma, q, n=4000, seed=0):
    """Empirical quantiles of the mixture via Monte Carlo (stable, no root finding).

    q: tensor of quantile levels in [0,1].  Returns [n_q, N].
    """
    g = torch.Generator(device=mu.device).manual_seed(seed)
    pi = torch.exp(log_pi)
    idx = torch.multinomial(pi, n, replacement=True, generator=g)
    m = torch.gather(mu, 1, idx)
    s = torch.gather(sigma, 1, idx)
    samp = m + s * torch.randn(m.shape, generator=g, device=mu.device)
    return torch.quantile(samp, torch.tensor(q, device=mu.device), dim=1)


def _check_finite(*tensors):
    for t in tensors:
        if not torch.isfinite(t).all():
            raise ValueError("non-finite tensor in model output")

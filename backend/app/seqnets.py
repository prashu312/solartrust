"""Self-supervised pretraining and dropout uncertainty for the small estimation network (research profile)."""
from __future__ import annotations

import copy

import numpy as np
import torch
from torch import nn

from .nets import Scaler, seed_all


def _encoder(d, h):
    return nn.Sequential(nn.Linear(d, h), nn.SiLU(), nn.Linear(h, h), nn.SiLU())


def pretrain(x: np.ndarray, xv: np.ndarray, seed: int, hidden: int = 64, mask: float = 0.3, epochs: int = 60):
    """Learn weather structure without any meter value: hide 30% of valid inputs and predict them. Rows with real gaps are removed first."""
    g = seed_all(seed)
    ok, okv = np.isfinite(x).all(1), np.isfinite(xv).all(1)
    sc = Scaler(x[ok])
    X, V, d = sc(x[ok]), sc(xv[okv]), x.shape[1]
    enc, dec = _encoder(2 * d, hidden), nn.Linear(hidden, d)
    opt = torch.optim.AdamW([*enc.parameters(), *dec.parameters()], lr=2e-3, weight_decay=1e-4)
    mv = (torch.rand(V.shape, generator=g) < mask).float()
    loss = lambda a, m: (((dec(enc(torch.cat([a * (1 - m), m], 1))) - a) ** 2) * m).sum() / m.sum()
    best, state, wait, hist = np.inf, None, 0, []
    for ep in range(epochs):
        for b in torch.randperm(len(X), generator=g).split(256):
            v = loss(X[b], (torch.rand((len(b), d), generator=g) < mask).float())
            opt.zero_grad()
            v.backward()
            opt.step()
        with torch.no_grad():
            q = float(loss(V, mv))
        hist.append({"epoch": ep + 1, "validation": q})
        if q < best - 1e-5:
            best, state, wait = q, copy.deepcopy(enc.state_dict()), 0
        elif (wait := wait + 1) > 8:
            break
    enc.load_state_dict(state)
    return enc, sc, {"rows": int(ok.sum()), "rows_removed_for_real_gaps": int((~ok).sum()), "masked_error": best, "epochs": len(hist)}


class Regressor:
    """The same network, started at random or from the pretrained encoder; optionally the encoder stays fixed."""

    def __init__(self, seed, encoder=None, scaler=None, freeze=False, hidden=64, dropout=0.0, epochs=120):
        self.seed, self.encoder, self.scale, self.freeze, self.hidden, self.dropout, self.epochs = seed, encoder, scaler, freeze, hidden, dropout, epochs

    def fit(self, x, y, xv, yv):
        g, d = seed_all(self.seed), x.shape[1]
        self.scale = self.scale or Scaler(x)
        enc = copy.deepcopy(self.encoder) if self.encoder is not None else _encoder(2 * d, self.hidden)
        self.net = nn.Sequential(enc, nn.Dropout(self.dropout), nn.Linear(self.hidden, 1))
        if self.freeze:
            for p in enc.parameters():
                p.requires_grad_(False)
        J = lambda a: torch.cat([self.scale(a), torch.zeros(len(a), d)], 1)
        X, V, Y, YV = J(x), J(xv), *(torch.as_tensor(np.asarray(a), dtype=torch.float32) for a in (y, yv))
        self.join = J
        opt = torch.optim.AdamW([p for p in self.net.parameters() if p.requires_grad], lr=2e-3, weight_decay=1e-4)
        best, state, wait = np.inf, None, 0
        for _ in range(self.epochs):
            self.net.train()
            for b in torch.randperm(len(X), generator=g).split(min(256, max(16, len(X) // 8))):
                loss = ((self.net(X[b]).squeeze(-1) - Y[b]) ** 2).mean()
                opt.zero_grad()
                loss.backward()
                opt.step()
            self.net.eval()
            with torch.no_grad():
                v = float(((self.net(V).squeeze(-1) - YV) ** 2).mean())
            if v < best - 1e-6:
                best, state, wait = v, copy.deepcopy(self.net.state_dict()), 0
            elif (wait := wait + 1) > 15:
                break
        self.net.load_state_dict(state)
        return self

    def predict(self, x, passes: int = 0):
        """passes > 0 keeps dropout switched on and returns one row per pass."""
        self.net.train(passes > 0)
        torch.manual_seed(self.seed)
        with torch.no_grad():
            X = self.join(x)
            r = np.stack([self.net(X).squeeze(-1).numpy() for _ in range(max(passes, 1))]).astype(float)
        self.net.eval()
        return r if passes else r[0]

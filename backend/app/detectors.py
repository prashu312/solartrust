"""More anomaly detectors and drift monitors. All day-level detectors share the alarm budget of the published benchmark."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .evalstats import SEED


class PCAScore:
    """Reconstruction error after keeping the main shapes of a normal day."""

    def __init__(self, keep: float = 0.95):
        self.keep = keep

    def fit(self, z, _=None):
        from sklearn.decomposition import PCA
        self.m = PCA(self.keep, svd_solver="full").fit(z)
        return self

    def score(self, z):
        return ((z - self.m.inverse_transform(self.m.transform(z))) ** 2).mean(1)


class OneClass:
    def fit(self, z, _=None):
        from sklearn.svm import OneClassSVM
        self.m = OneClassSVM(nu=.05, gamma="scale").fit(z)
        return self

    def score(self, z):
        return -self.m.score_samples(z)


class NetScore:
    """Dense variational autoencoder, or an LSTM autoencoder reading a day hour by hour (measured and gap channels)."""

    def __init__(self, kind: str, seed: int = SEED, epochs: int = 150):
        self.kind, self.seed, self.epochs = kind, seed, epochs

    def fit(self, z, zv):
        import copy

        import torch
        from torch import nn

        from .nets import seed_all
        g = seed_all(self.seed)
        self.mean, self.std = z.mean(0), np.maximum(z.std(0), 1e-3)
        d, h = z.shape[1], z.shape[1] // 2
        T = lambda a: torch.as_tensor((a - self.mean) / self.std, dtype=torch.float32)

        class VAE(nn.Module):
            def __init__(s):
                super().__init__()
                s.e, s.mu, s.lv, s.d = nn.Sequential(nn.Linear(d, 24), nn.SiLU()), nn.Linear(24, 4), nn.Linear(24, 4), nn.Sequential(nn.Linear(4, 24), nn.SiLU(), nn.Linear(24, d))

            def forward(s, x):
                e = s.e(x)
                mu, lv = s.mu(e), s.lv(e).clamp(-6, 4)
                q = mu + torch.randn(mu.shape, generator=g) * (lv / 2).exp() if s.training else mu
                return s.d(q), .5 * (mu ** 2 + lv.exp() - 1 - lv).sum(1).mean()

        class LSTMAE(nn.Module):
            def __init__(s):
                super().__init__()
                s.e, s.dec, s.o = nn.LSTM(2, 12, batch_first=True), nn.LSTM(12, 12, batch_first=True), nn.Linear(12, 2)

            def forward(s, x):
                q = torch.stack([x[:, :h], x[:, h:]], -1)
                c = s.e(q)[1][0][-1][:, None].expand(-1, h, -1)
                y = s.o(s.dec(c)[0])
                return torch.cat([y[..., 0], y[..., 1]], 1), torch.zeros(())
        m = VAE() if self.kind == "vae" else LSTMAE()
        X, V = T(z), T(zv)
        opt = torch.optim.AdamW(m.parameters(), lr=5e-3, weight_decay=1e-4)
        best, state, wait = np.inf, None, 0
        for _ in range(self.epochs):
            m.train()
            for b in torch.randperm(len(X), generator=g).split(64):
                r, kl = m(X[b])
                loss = ((r - X[b]) ** 2).mean() + .01 * kl
                opt.zero_grad()
                loss.backward()
                opt.step()
            m.eval()
            with torch.no_grad():
                v = float(((m(V)[0] - V) ** 2).mean())
            if v < best - 1e-5:
                best, state, wait = v, copy.deepcopy(m.state_dict()), 0
            elif (wait := wait + 1) > 15:
                break
        m.load_state_dict(state)
        self.m, self.T = m.eval(), T
        return self

    def score(self, z):
        import torch
        with torch.no_grad():
            x = self.T(z)
            return ((self.m(x)[0] - x) ** 2).mean(1).numpy().astype(float)


# ------------------------------------------------------------------ sequential monitors (one value per day)
def cusum(x, mean: float, sd: float, k: float = 0.5, h: float = 5.0) -> list[int]:
    """Two-sided CUSUM with reset after each alarm. k and h are in standard deviations."""
    up = dn = 0.0
    out = []
    for i, v in enumerate(np.asarray(x, float)):
        if not np.isfinite(v):
            continue
        z = (v - mean) / max(sd, 1e-9)
        up, dn = max(0.0, up + z - k), max(0.0, dn - z - k)
        if up > h or dn > h:
            out.append(i)
            up = dn = 0.0
    return out


def page_hinkley(x, delta: float = 0.005, threshold: float = 0.5) -> list[int]:
    """Page-Hinkley test for a rise of the mean, with reset after each alarm."""
    out, n, mean, cum, low = [], 0, 0.0, 0.0, 0.0
    for i, v in enumerate(np.asarray(x, float)):
        if not np.isfinite(v):
            continue
        n += 1
        mean += (v - mean) / n
        cum += v - mean - delta
        low = min(low, cum)
        if n > 30 and cum - low > threshold:
            out.append(i)
            n, mean, cum, low = 0, 0.0, 0.0, 0.0
    return out


def change_points(x, min_size: int = 30, penalty: float | None = None) -> list[int]:
    """Exact least-squares segmentation of the mean of one or several series (optimal partitioning). Returns the start of each new segment."""
    x = np.atleast_2d(np.asarray(x, float))
    x = x if x.shape[0] < x.shape[1] else x.T
    x = (x - np.nanmean(x, 1, keepdims=True)) / np.maximum(np.nanstd(x, 1, keepdims=True), 1e-9)
    d, n = x.shape
    pen = penalty if penalty is not None else 3 * d * np.log(max(n, 2)) * max(1.0, float(np.median([_inflation(r) for r in x])))
    s1, s2 = np.c_[np.zeros((d, 1)), np.cumsum(x, 1)], np.r_[0, np.cumsum((x ** 2).sum(0))]
    cost = lambda i, j: s2[j] - s2[i] - ((s1[:, [j]] - s1[:, i]) ** 2).sum(0) / (j - i)
    best, prev = np.full(n + 1, np.inf), np.zeros(n + 1, int)
    best[0] = -pen
    for j in range(min_size, n + 1):
        i = np.arange(0, j - min_size + 1)
        i = i[np.isfinite(best[i])]
        v = best[i] + cost(i, j) + pen
        prev[j], best[j] = i[np.argmin(v)], v.min()
    out, j = [], n
    while j > 0:
        j = prev[j]
        if j > 0:
            out.append(int(j))
    return sorted(out)


def _inflation(r) -> float:
    """Neighbouring days are related, so ordinary penalties would find changes everywhere. This is the usual (1 + rho) / (1 - rho) factor."""
    rho = float(np.clip(np.corrcoef(r[:-1], r[1:])[0, 1], 0, .95)) if len(r) > 3 else 0.0
    return (1 + rho) / (1 - rho)


def psi(reference, current, bins: int = 10) -> float:
    """Population stability index. Under 0.1 is usually read as stable, over 0.25 as a clear shift."""
    ref, cur = (np.asarray(v, float)[np.isfinite(np.asarray(v, float))] for v in (reference, current))
    e = np.unique(np.quantile(ref, np.linspace(0, 1, bins + 1)))
    if len(e) < 3 or not len(cur):
        return float("nan")
    e[0], e[-1] = -np.inf, np.inf
    p, q = (np.clip(np.histogram(v, e)[0] / len(v), 1e-4, None) for v in (ref, cur))
    return float(((q - p) * np.log(q / p)).sum())


def classify_day(meter_ratio: float, sensor_ratio: float, meter_low: float, sensor_band: tuple[float, float]) -> str:
    """Generation problem or sensor problem? The satellite is the witness for both.

    meter_ratio   measured energy / NSRDB model        sensor_ratio   ground irradiation / NSRDB irradiation
    """
    m, s = meter_ratio < meter_low, not sensor_band[0] <= sensor_ratio <= sensor_band[1]
    return "both" if m and s else "generation" if m else "sensor" if s else "normal"


def quarterly_psi(f: pd.DataFrame, cols: list[str], tz: str, train: tuple[str, str]) -> dict:
    """Each quarter against the same calendar quarter of the training years, so that seasons are not mistaken for drift."""
    t = f.index.tz_convert(tz)
    q, tr = t.quarter, (f.index >= pd.Timestamp(train[0], tz=tz)) & (f.index < pd.Timestamp(train[1], tz=tz))
    out = {}
    for y, k in sorted({(a, b) for a, b in zip(t.year, q)}):
        now = (t.year == y) & (q == k)
        if y >= pd.Timestamp(train[1]).year and now.sum() > 100:
            out[f"{y}-Q{k}"] = {c: psi(f[c][tr & (q == k)], f[c][now]) for c in cols}
    return out

"""PyTorch networks (research profile). CPU only, deterministic seeds, weights stored as plain arrays rather than pickled objects."""
from __future__ import annotations

import copy

import numpy as np
import torch
from torch import nn

torch.set_num_threads(4)


def seed_all(seed: int) -> torch.Generator:
    torch.manual_seed(seed)
    return torch.Generator().manual_seed(seed)


class Scaler:
    def __init__(self, x):
        self.mean, self.std = x.mean(0), np.where(x.std(0) > 1e-9, x.std(0), 1.0)

    def __call__(self, x):
        return torch.as_tensor((x - self.mean) / self.std, dtype=torch.float32)


class PhysicsMLP:
    """Small network trained on L = L_data + w1 L_physics + w2 L_nonnegative + w3 L_capacity + w4 L_night.

    Targets are fractions of the AC limit, so every term is dimensionless. This is physics-REGULARIZED learning: the physics enters as
    soft penalties and a prior estimate. It does not solve a differential equation, so it is not a PINN in the usual sense.
    """

    def __init__(self, p: dict, seed: int):
        self.p, self.seed, self.history = p, seed, []

    def _net(self, d):
        h, layers = self.p["hidden"], []
        for i in range(self.p["layers"]):
            layers += [nn.Linear(d if i == 0 else h, h), nn.SiLU(), nn.Dropout(self.p["dropout"])]
        return nn.Sequential(*layers, nn.Linear(h, 1))

    def fit(self, x, y, phys, xv, yv, night=None, tick=None):
        g = seed_all(self.seed)
        self.scale = Scaler(x)
        self.net = self._net(x.shape[1])
        X, Y, P, XV, YV = self.scale(x), *(torch.as_tensor(a, dtype=torch.float32) for a in (y, phys)), self.scale(xv), torch.as_tensor(yv, dtype=torch.float32)
        N = self.scale(night) if night is not None and len(night) else None
        opt = torch.optim.AdamW(self.net.parameters(), lr=self.p["lr"], weight_decay=1e-4)
        best, state, wait = np.inf, None, 0
        for ep in range(self.p["epochs"]):
            self.net.train()
            tot, order = np.zeros(5), torch.randperm(len(X), generator=g)
            batches = order.split(self.p["batch"])
            for b in batches:
                out = self.net(X[b]).squeeze(-1)
                parts = [((out - Y[b]) ** 2).mean(), ((out - P[b]) ** 2).mean(), (torch.relu(-out) ** 2).mean(), (torch.relu(out - 1) ** 2).mean(), torch.zeros(())]
                if N is not None:
                    parts[4] = (self.net(N[torch.randint(len(N), (64,), generator=g)]) ** 2).mean()
                loss = parts[0] + sum(w * q for w, q in zip((self.p["w_physics"], self.p["w_nonneg"], self.p["w_capacity"], self.p["w_night"]), parts[1:]))
                opt.zero_grad()
                loss.backward()
                opt.step()
                tot += [float(q.detach()) for q in parts]
            self.net.eval()
            with torch.no_grad():
                v = float(((self.net(XV).squeeze(-1) - YV) ** 2).mean())
            self.history.append({"epoch": ep + 1, "train": tot[0] / len(batches), "validation": v, "physics": tot[1] / len(batches), "nonnegative": tot[2] / len(batches), "capacity": tot[3] / len(batches), "night": tot[4] / len(batches)})
            if tick:
                tick(ep + 1, self.p["epochs"], self.history[-1])
            if v < best - 1e-6:
                best, state, wait = v, copy.deepcopy(self.net.state_dict()), 0
            else:
                wait += 1
                if wait >= self.p["patience"]:
                    break
        self.net.load_state_dict(state)
        return self

    def predict(self, x):
        self.net.eval()
        with torch.no_grad():
            return self.net(self.scale(x)).squeeze(-1).numpy().astype(float)

    def integrated_gradients(self, x, steps: int = 64) -> tuple[np.ndarray, float]:
        """Contributions relative to the average training hour (midpoint rule), and the network's output for that hour."""
        self.net.eval()
        z, base = self.scale(x), torch.zeros(1, x.shape[1])          # zero is the training mean after scaling
        tot = torch.zeros_like(z)
        for k in range(steps):
            q = (z * ((k + .5) / steps)).requires_grad_(True)
            tot += torch.autograd.grad(self.net(q).sum(), q)[0]
        with torch.no_grad():
            return (z * tot / steps).numpy().astype(float), float(self.net(base))

    @property
    def parameters(self):
        return sum(q.numel() for q in self.net.parameters())


class Causal(nn.Module):
    """Dilated causal convolution block: an output never sees a later hour."""

    def __init__(self, a, b, k, d):
        super().__init__()
        self.pad, self.conv, self.skip = (k - 1) * d, nn.Conv1d(a, b, k, dilation=d), nn.Conv1d(a, b, 1)

    def forward(self, x):
        return torch.relu(self.conv(nn.functional.pad(x, (self.pad, 0)))) + self.skip(x)


class Sequence(nn.Module):
    """LSTM, GRU, temporal convolution or a small transformer encoder over past hours, combined with known-future inputs for every hour ahead."""

    def __init__(self, kind: str, past: int, future: int, hidden: int):
        super().__init__()
        self.kind = kind
        if kind == "transformer":
            self.inp = nn.Linear(past, hidden)
            self.pos = nn.Parameter(torch.zeros(1, 512, hidden))
            self.enc = nn.TransformerEncoder(nn.TransformerEncoderLayer(hidden, 4, hidden * 2, 0.0, batch_first=True), 2, enable_nested_tensor=False)
        elif kind == "tcn":
            self.enc = nn.Sequential(Causal(past, hidden, 3, 1), Causal(hidden, hidden, 3, 2), Causal(hidden, hidden, 3, 4), Causal(hidden, hidden, 3, 8))
        else:
            self.enc = {"lstm": nn.LSTM, "gru": nn.GRU}[kind](past, hidden, batch_first=True)
        self.head = nn.Sequential(nn.Linear(hidden + future, hidden), nn.SiLU(), nn.Linear(hidden, 1))

    def state(self, past):
        if self.kind == "transformer":
            return self.enc(self.inp(past) + self.pos[:, :past.shape[1]])[:, -1]
        return self.enc(past.transpose(1, 2))[:, :, -1] if self.kind == "tcn" else self.enc(past)[0][:, -1]

    def forward(self, past, future):
        z = self.state(past)
        # The network predicts a share of cloudless output (first future column), so it does not have to learn that nights are dark.
        return self.head(torch.cat([z[:, None].expand(-1, future.shape[1], -1), future], -1)).squeeze(-1) * future[..., 0]


class GRN(nn.Module):
    """Gated residual network of the Temporal Fusion Transformer, with an optional context vector."""

    def __init__(self, a, h, b=None, ctx=0):
        super().__init__()
        b = b or a
        self.f1, self.c, self.f2, self.gate = nn.Linear(a, h), nn.Linear(ctx, h, bias=False) if ctx else None, nn.Linear(h, h), nn.Linear(h, 2 * b)
        self.skip, self.norm = nn.Linear(a, b) if a != b else nn.Identity(), nn.LayerNorm(b)

    def forward(self, x, c=None):
        z = self.f1(x)
        if self.c is not None and c is not None:
            z = z + self.c(c)
        return self.norm(self.skip(x) + nn.functional.glu(self.gate(self.f2(nn.functional.elu(z))), -1))


class Select(nn.Module):
    """Variable selection network: one weight per input and hour."""

    def __init__(self, n, h, ctx):
        super().__init__()
        self.emb = nn.ModuleList(nn.Linear(1, h) for _ in range(n))
        self.each = nn.ModuleList(GRN(h, h) for _ in range(n))
        self.w = GRN(n * h, h, n, ctx)

    def forward(self, x, c):
        e = torch.stack([m(x[..., i:i + 1]) for i, m in enumerate(self.emb)], -2)
        w = torch.softmax(self.w(e.flatten(-2), c), -1)
        return (torch.stack([m(e[..., i, :]) for i, m in enumerate(self.each)], -2) * w[..., None]).sum(-2), w


class TFT(nn.Module):
    """Temporal Fusion Transformer: static context, variable selection, LSTM encoder and decoder, static enrichment, interpretable causal attention, quantile outputs."""
    QUANTILES = (0.1, 0.5, 0.9)

    def __init__(self, past: int, future: int, static, hidden: int = 16, heads: int = 4):
        super().__init__()
        h = hidden
        self.register_buffer("static", torch.as_tensor(static, dtype=torch.float32)[None])
        self.sel, self.enr, self.h0, self.c0 = (GRN(len(static), h, h) for _ in range(4))
        self.vp, self.vf = Select(past, h, h), Select(future, h, h)
        self.enc, self.dec = nn.LSTM(h, h, batch_first=True), nn.LSTM(h, h, batch_first=True)
        self.g1, self.n1, self.enrich = nn.Linear(h, 2 * h), nn.LayerNorm(h), GRN(h, h, h, h)
        self.heads, d = heads, h // heads
        self.q, self.k, self.v, self.o = nn.Linear(h, heads * d), nn.Linear(h, heads * d), nn.Linear(h, d), nn.Linear(d, h)
        self.g2, self.n2, self.ff, self.g3, self.n3 = nn.Linear(h, 2 * h), nn.LayerNorm(h), GRN(h, h), nn.Linear(h, 2 * h), nn.LayerNorm(h)
        self.out = nn.Linear(h, len(self.QUANTILES))

    def forward(self, past, future, details=False):
        n, tp, tf = past.shape[0], past.shape[1], future.shape[1]
        s = self.static.expand(n, -1)
        cs, ce = self.sel(s)[:, None], self.enr(s)[:, None]
        x, wp = self.vp(past, cs)
        y, wf = self.vf(future, cs)
        a, st = self.enc(x, (self.h0(s)[None].contiguous(), self.c0(s)[None].contiguous()))
        b, _ = self.dec(y, st)
        z = self.n1(torch.cat([x, y], 1) + nn.functional.glu(self.g1(torch.cat([a, b], 1)), -1))
        e = self.enrich(z, ce)
        d = self.v.out_features
        q = self.q(e[:, tp:]).view(n, tf, self.heads, d).transpose(1, 2)
        k = self.k(e).view(n, tp + tf, self.heads, d).transpose(1, 2)
        mask = torch.ones(tf, tp + tf, dtype=torch.bool).triu(tp + 1)           # a decoder hour attends to itself and earlier hours only
        w = torch.softmax((q @ k.transpose(-1, -2) / d ** .5).masked_fill(mask, float("-inf")), -1).mean(1)      # shared values: averaged heads stay readable
        r = self.n2(e[:, tp:] + nn.functional.glu(self.g2(self.o(w @ self.v(e))), -1))
        r = self.n3(z[:, tp:] + nn.functional.glu(self.g3(self.ff(r)), -1))
        out = self.out(r).sort(-1).values * future[..., :1]
        return (out, wp.mean((0, 1)), wf.mean((0, 1))) if details else out


def _loss(m, out, y, mask):
    if isinstance(m, TFT):
        e = y[..., None] - out
        q = torch.tensor(TFT.QUANTILES)
        return (torch.maximum(q * e, (q - 1) * e).sum(-1) * mask).sum() / mask.sum().clamp(min=1)
    return (((out - y) ** 2) * mask).sum() / mask.sum().clamp(min=1)


def train_sequence(kind, past, fut, y, mask, vp, vf, vy, vmask, epochs=12, hidden=48, lr=2e-3, batch=256, seed=0, tick=None, static=(1.0,), init=None):
    """Early stopping on the validation period. All arrays are float32: past (n, L, a), fut (n, H, b), y and mask (n, H)."""
    g = seed_all(seed)
    m = init or (TFT(past.shape[2], fut.shape[2], static, 16) if kind == "tft" else Sequence(kind, past.shape[2], fut.shape[2], hidden))
    batch = 128 if kind == "tft" else batch
    T = lambda a: torch.as_tensor(a, dtype=torch.float32)
    past, fut, y, mask, vp, vf, vy, vmask = map(T, (past, fut, y, mask, vp, vf, vy, vmask))
    opt = torch.optim.AdamW(m.parameters(), lr=lr, weight_decay=1e-4)
    hist, best, state = [], np.inf, None
    for ep in range(epochs):
        m.train()
        tot, k = 0.0, 0
        for b in torch.randperm(len(past), generator=g).split(batch):
            loss = _loss(m, m(past[b], fut[b]), y[b], mask[b])
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(m.parameters(), 1.0)
            opt.step()
            tot, k = tot + float(loss.detach()), k + 1
        with torch.no_grad():
            m.eval()
            v = float(np.average([float(_loss(m, m(vp[i:i + 512], vf[i:i + 512]), vy[i:i + 512], vmask[i:i + 512])) for i in range(0, len(vp), 512)]))
        hist.append({"epoch": ep + 1, "train": tot / k, "validation": v})
        if tick:
            tick(ep + 1, epochs, hist[-1])
        if v < best:
            best, state = v, copy.deepcopy(m.state_dict())
        elif len(hist) - int(np.argmin([h["validation"] for h in hist])) > 4:
            break
    m.load_state_dict(state)
    return m, hist


def sequence_predict(m, past, fut, batch=512, quantiles=False):
    m.eval()
    past, fut = torch.as_tensor(past, dtype=torch.float32), torch.as_tensor(fut, dtype=torch.float32)
    with torch.no_grad():
        o = torch.cat([m(past[i:i + batch], fut[i:i + batch]) for i in range(0, len(past), batch)]).numpy()
    if isinstance(m, TFT):
        return o if quantiles else o[..., 1]
    return o


class AutoEncoder:
    """Dense autoencoder over daily profiles. mask_rate > 0 trains it to fill in hidden values (self-supervised representation)."""

    def __init__(self, width=32, code=8, epochs=150, lr=2e-3, mask_rate=0.0, noise=0.0, seed=0):
        self.width, self.code, self.epochs, self.lr, self.mask_rate, self.noise, self.seed, self.history = width, code, epochs, lr, mask_rate, noise, seed, []

    def fit(self, x, xv, tick=None):
        g = seed_all(self.seed)
        self.scale = Scaler(x)
        d = x.shape[1]
        self.enc = nn.Sequential(nn.Linear(d, self.width), nn.SiLU(), nn.Linear(self.width, self.code))
        self.dec = nn.Sequential(nn.SiLU(), nn.Linear(self.code, self.width), nn.SiLU(), nn.Linear(self.width, d))
        X, V = self.scale(x), self.scale(xv)
        opt = torch.optim.AdamW([*self.enc.parameters(), *self.dec.parameters()], lr=self.lr, weight_decay=1e-4)
        best, state = np.inf, None
        for ep in range(self.epochs):
            tot = 0.0
            for b in torch.randperm(len(X), generator=g).split(64):
                z = X[b]
                hide = torch.rand(z.shape, generator=g) < self.mask_rate
                inp = torch.where(hide, 0.0, z) + self.noise * torch.randn(z.shape, generator=g)
                e = (self.dec(self.enc(inp)) - z) ** 2
                loss = e[hide].mean() if self.mask_rate and hide.any() else e.mean()
                opt.zero_grad()
                loss.backward()
                opt.step()
                tot += float(loss.detach()) * len(b)
            with torch.no_grad():
                v = float(((self.dec(self.enc(V)) - V) ** 2).mean())
            self.history.append({"epoch": ep + 1, "train": tot / len(X), "validation": v})
            if tick:
                tick(ep + 1, self.epochs, self.history[-1])
            if v < best:
                best, state = v, copy.deepcopy((self.enc.state_dict(), self.dec.state_dict()))
        self.enc.load_state_dict(state[0])
        self.dec.load_state_dict(state[1])
        return self

    def codes(self, x):
        with torch.no_grad():
            return self.enc(self.scale(x)).numpy()

    def rebuild(self, x):
        with torch.no_grad():
            return self.dec(self.enc(self.scale(x))).numpy() * self.scale.std + self.scale.mean

    def score(self, x):
        with torch.no_grad():
            z = self.scale(x)
            return ((self.dec(self.enc(z)) - z) ** 2).mean(1).numpy()

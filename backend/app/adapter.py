"""One interface for every estimation model: predict, explain, capabilities, metadata.

A page asks the adapter what a model can do. An explanation that is not possible is a normal answer, never an error that hides a valid prediction.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import zoo
from .pipelines import cell_temperature

LINEAR, FOREST = {"linear", "ridge", "elastic", "hybrid_ridge"}, {"forest", "extra_trees", "hybrid_forest"}
METHOD = {
    "linear": ("Coefficient contributions", True, "Each input's coefficient times its distance from the training mean, in the units of the original input."),
    "tree": ("TreeSHAP", True, "Exact Shapley values computed by the tree library itself."),
    "gradient": ("Integrated gradients", False, "Gradients added up between the average training hour and this hour. The sum matches the prediction to within a small numerical error, which is shown."),
    "sampling": ("Shapley values by sampling", False, "Inputs are switched from a typical hour to this hour in random order. The sum is exact; the split between inputs is an estimate."),
    "physics": ("Physical steps", True, "Ideal output at 25 °C, then heat, fixed losses, inverter and limit."),
}


def kind_of(name: str) -> str:
    base = name.removeprefix("hybrid_")
    if name == "physics":
        return "physics"
    if name in LINEAR:
        return "linear"
    if base in ("xgboost", "lightgbm", "catboost"):
        return "tree"
    return "gradient" if name in zoo.TORCH_MODELS else "sampling"


class ModelAdapter:
    def __init__(self, m: zoo.Fitted, site=None, background: pd.DataFrame | None = None):
        self.m, self.site, self.background, self.kind = m, site, background, kind_of(m.name)

    def predict(self, f: pd.DataFrame) -> np.ndarray:
        return self.m.predict(f)

    def capabilities(self) -> dict:
        label, exact, about = METHOD[self.kind]
        return {"model": self.m.name, "name": zoo.NAMES[self.m.name], "forecast": self.m.source == "nsrdb", "local_explanation": True, "method": label, "exact": exact, "about": about, "dependence": self.kind != "physics", "deployable": True,
                "fast": self.kind in ("linear", "tree", "gradient", "physics")}

    def metadata(self) -> dict:
        return {"model": self.m.name, "source": self.m.source, "inputs": self.m.cols, "params": self.m.params, "seed": self.m.seed, "ac_limit_kw": self.m.limit, "hybrid": self.m.name.startswith("hybrid_")}

    def explain(self, f: pd.DataFrame, permutations: int = 24, seed: int = zoo.SEED) -> tuple[list[str], np.ndarray, float]:
        """Input names, contributions in kW (rows x inputs) and the base value. base + sum = the learned part before clipping."""
        m, lim = self.m, self.m.limit
        if self.kind == "physics":
            return self._physics(f)
        x = f[m.cols].to_numpy(float)
        if self.kind == "linear":
            sc, est = m.model[0], m.model[-1]
            return m.cols, (x - sc.mean_) / sc.scale_ * np.ravel(est.coef_) * lim, float(np.ravel(est.intercept_)[0] * lim)
        if self.kind == "tree":
            v = self._trees(x)
            return m.cols, v[:, :-1] * lim, float(v[0, -1] * lim)
        if self.kind == "gradient":
            v, b = m.model.integrated_gradients(x)
            return m.cols, v * lim, b * lim
        return m.cols, *self._sampling(x, permutations, seed)

    def _trees(self, x):
        base = self.m.name.removeprefix("hybrid_")
        if base == "xgboost":
            import xgboost as xgb
            return self.m.model.get_booster().predict(xgb.DMatrix(x), pred_contribs=True)
        if base == "lightgbm":
            return np.asarray(self.m.model.predict(x, pred_contrib=True))
        from catboost import Pool
        return self.m.model.get_feature_importance(Pool(x), type="ShapValues")

    def _sampling(self, x, permutations, seed):
        """Permutation-sampling Shapley values against typical training hours. Antithetic orders lower the noise."""
        if self.background is None or not len(self.background):
            raise ValueError("This model needs a background sample to be explained.")
        rng, k = np.random.default_rng(seed), x.shape[1]
        bg = self.background[self.m.cols].dropna().to_numpy(float)
        bg = bg[rng.integers(0, len(bg), permutations)]
        rows, orders = [], []
        for p in range(permutations):
            o = rng.permutation(k) if p % 2 == 0 else orders[-1][::-1]
            orders.append(o)
            z = np.repeat(bg[p][None], len(x), 0)
            rows.append(z.copy())
            for j in o:
                z[:, j] = x[:, j]
                rows.append(z.copy())
        y = np.asarray(self.m.model.predict(np.concatenate(rows)), float).reshape(permutations, k + 1, len(x)) * self.m.limit
        out = np.zeros_like(x)
        for p, o in enumerate(orders):
            out[:, o] += np.diff(y[p], axis=0).T
        return out / permutations, float(y[:, 0, 0].mean())

    def _physics(self, f):
        s, src = self.site, self.m.source
        if s is None:
            raise ValueError("The physical steps need the plant description.")
        poa = f[f"poa_{src}"].to_numpy(float)
        ideal = s.dc_kwp * poa / 1000
        tc = np.asarray(cell_temperature(s, poa, f[f"temp_{src}"].to_numpy(float), f[f"wind_{src}"].to_numpy(float)), float)
        heat = ideal * s.gamma_pdc * (tc - 25)
        loss = -(ideal + heat) * s.total_loss()
        ac = f[f"physics_{src}"].to_numpy(float)
        return ["ideal", "heat", "losses", "inverter"], np.stack([ideal, heat, loss, ac - (ideal + heat + loss)], 1), 0.0

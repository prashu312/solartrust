"""Three independent environmental pipelines (ground, NASA, NSRDB) feeding one photovoltaic model, on hourly data.

Horizontal and tilted irradiance are never compared directly: NASA and NSRDB values are converted to the plane of the array first.
Ground POA is already measured in that plane and is used as is.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import lru_cache

import numpy as np
import pandas as pd
import pvlib

from .physics import DEFAULT_LOSSES, MOUNTING

SOURCES = ("ground", "nasa", "nsrdb")
SOURCE_NAMES = {"ground": "Ground sensors", "nasa": "NASA POWER", "nsrdb": "NSRDB"}
MET = {"ground": ("ground_temp_c", "ground_wind_ms"), "nasa": ("merra2_temp_c", "merra2_wind_2m_ms"), "nsrdb": ("nsrdb_temp_c", "nsrdb_wind_ms")}
STEPS = 6                    # ten-minute geometry steps inside each hour


@dataclass(frozen=True)
class Site:
    latitude: float
    longitude: float
    dc_kwp: float
    ac_limit_kw: float
    tilt: float
    azimuth: float
    mounting: str = "open_rack"
    gamma_pdc: float = -0.0044
    inverter_efficiency: float = 0.96
    albedo: float = 0.2
    altitude: float = 60.0
    losses: tuple = field(default_factory=lambda: tuple(sorted(DEFAULT_LOSSES.items())))
    transposition: str = "haydavies"        # isotropic | haydavies | perez
    decomposition: str = "erbs"             # erbs | disc | dirint (GHI-only sources)
    cell_model: str = "sapm"                # sapm | faiman | pvsyst

    def total_loss(self) -> float:
        return 1 - float(np.prod([1 - v / 100 for _, v in self.losses]))

    def but(self, **kw) -> Site:
        return replace(self, **kw)

    @classmethod
    def from_spec(cls, d: dict, **kw) -> Site:
        keys = ("latitude", "longitude", "dc_kwp", "ac_limit_kw", "tilt", "azimuth", "mounting", "gamma_pdc", "inverter_efficiency", "albedo")
        return cls(**{k: d[k] for k in keys if d.get(k) is not None}, losses=tuple(sorted({**DEFAULT_LOSSES, **(d.get("losses") or {})}.items())), **kw)


@lru_cache(maxsize=6)
def _sun(lat: float, lon: float, alt: float, first: int, n: int) -> pd.DataFrame:
    t = pd.date_range(pd.Timestamp(first, unit="s", tz="UTC"), periods=n * STEPS, freq=f"{60 // STEPS}min") + pd.Timedelta(f"{30 // STEPS}min")
    sp = pvlib.solarposition.get_solarposition(t, lat, lon, altitude=alt)
    out = pd.DataFrame({"zenith": sp.apparent_zenith.to_numpy(), "true_zenith": sp.zenith.to_numpy(), "azimuth": sp.azimuth.to_numpy()}, index=t)
    out["cosz"] = np.clip(np.cos(np.radians(out.zenith)), 0, None)
    out["extra"] = np.asarray(pvlib.irradiance.get_extra_radiation(t), float)
    return out


def sun_steps(site: Site, index: pd.DatetimeIndex) -> tuple[pd.DataFrame, np.ndarray]:
    """Ten-minute sun geometry for each hour in `index`. Second value: integer hour number of each row."""
    first, last = index[0].floor("h"), index[-1].floor("h")
    n = int((last - first) / pd.Timedelta("1h")) + 1
    s = _sun(site.latitude, site.longitude, site.altitude, int(first.timestamp()), n)
    pos = ((index - first) // pd.Timedelta("1h")).to_numpy()
    rows = (pos[:, None] * STEPS + np.arange(STEPS)).ravel()
    return s.iloc[rows], np.repeat(np.arange(len(index)), STEPS)


def geometry(site: Site, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Hourly sun position (hour middle) and mean top-of-atmosphere horizontal irradiance."""
    s, h = sun_steps(site, index)
    mid = s.iloc[STEPS // 2::STEPS]
    out = pd.DataFrame({"elevation": 90 - mid.zenith.to_numpy(), "sun_azimuth": mid.azimuth.to_numpy()}, index=index)
    out["extra_ghi"] = np.bincount(h, (s.extra * s.cosz).to_numpy(), len(index)) / STEPS
    out["lit"] = np.bincount(h, (s.cosz > 0).to_numpy(), len(index)) > 0
    return out


def _decompose(site: Site, s: pd.DataFrame, ghi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if site.decomposition == "erbs":
        d = pvlib.irradiance.erbs(ghi, s.true_zenith.to_numpy(), s.index)
        return np.nan_to_num(np.asarray(d["dni"], float)), np.nan_to_num(np.asarray(d["dhi"], float))
    if site.decomposition == "disc":
        dni = np.asarray(pvlib.irradiance.disc(ghi, s.true_zenith.to_numpy(), s.index)["dni"], float)
    elif site.decomposition == "dirint":
        dni = np.asarray(pvlib.irradiance.dirint(pd.Series(ghi, s.index), s.true_zenith, s.index, use_delta_kt_prime=False), float)
    else:
        raise ValueError(f"Unknown decomposition model {site.decomposition}")
    dni = np.nan_to_num(dni)
    return dni, np.clip(ghi - dni * s.cosz.to_numpy(), 0, None)


def plane_of_array(site: Site, index: pd.DatetimeIndex, ghi: np.ndarray, dni: np.ndarray | None = None, dhi: np.ndarray | None = None) -> pd.DataFrame:
    """Hourly mean horizontal irradiance -> hourly mean plane-of-array irradiance.

    Inside an hour GHI follows the sun's height and DNI/DHI are held constant, so sunrise and sunset hours keep their energy.
    With no DNI/DHI (NASA) the components are estimated from GHI by the site's decomposition model.
    """
    s, h = sun_steps(site, index)
    n = len(index)
    cz = s.cosz.to_numpy()
    mean_cz = np.bincount(h, cz, n) / STEPS
    g = np.nan_to_num(ghi)[h] * np.divide(cz, mean_cz[h], out=np.zeros_like(cz), where=mean_cz[h] > 0)
    g = np.minimum(g, 1.2 * s.extra.to_numpy())
    if dni is None:
        b, d = _decompose(site, s, g)
    else:
        lit = np.bincount(h, cz > 0, n) / STEPS
        k = np.divide(1.0, lit, out=np.zeros(n), where=lit > 0)
        b, d = (np.where(cz > 0, (np.nan_to_num(x) * k)[h], 0) for x in (dni, dhi))
    kw = {"airmass": pvlib.atmosphere.get_relative_airmass(s.zenith.to_numpy())} if site.transposition == "perez" else {}
    r = pvlib.irradiance.get_total_irradiance(site.tilt, site.azimuth, s.zenith.to_numpy(), s.azimuth.to_numpy(), b, g, d, dni_extra=s.extra.to_numpy(), albedo=site.albedo, model=site.transposition, **kw)
    up = cz > 0
    mean = lambda x: np.bincount(h, np.where(up, np.nan_to_num(np.asarray(x, float)), 0), n) / STEPS
    out = pd.DataFrame({"poa": mean(r["poa_global"]), "beam": mean(r["poa_direct"]), "diffuse": mean(r["poa_sky_diffuse"]), "ground_reflected": mean(r["poa_ground_diffuse"]), "dni": mean(b), "dhi": mean(d)}, index=index).clip(lower=0)
    out[np.isnan(ghi)] = np.nan
    return out


def source_poa(site: Site, d: pd.DataFrame, source: str) -> pd.Series:
    if source == "ground":
        return d.ground_poa_wm2                                   # measured in the plane: no decomposition, no transposition
    if source == "nasa":
        return plane_of_array(site, d.index, d.nasa_ghi_wh_m2.to_numpy(float) / 1.0).poa      # Wh/m2 over 1 h = mean W/m2
    if source == "nsrdb":
        return plane_of_array(site, d.index, *(d[f"nsrdb_{c}_wm2"].to_numpy(float) for c in ("ghi", "dni", "dhi"))).poa
    raise ValueError(f"Unknown source {source}")


def cell_temperature(site: Site, poa, temp, wind):
    if site.cell_model == "faiman":
        return pvlib.temperature.faiman(poa, temp, wind)
    if site.cell_model == "pvsyst":
        u = {"open_rack": "freestanding", "roof_tilted": "freestanding", "roof_flush": "insulated"}[site.mounting]
        return pvlib.temperature.pvsyst_cell(poa, temp, wind, **pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["pvsyst"][u])
    return pvlib.temperature.sapm_cell(poa, temp, wind, **pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"][MOUNTING[site.mounting][0]])


def power(site: Site, poa, temp, wind) -> pd.DataFrame:
    """P_dc = kWp x G/1000 x [1 + gamma (T_cell - 25)] x (1 - losses); PVWatts inverter curve, capped at the AC limit."""
    idx = poa.index if isinstance(poa, pd.Series) else None
    poa, temp, wind = (np.asarray(x, float) for x in (poa, temp, wind))
    tc = np.asarray(cell_temperature(site, poa, temp, wind), float)
    raw = np.clip(site.dc_kwp * poa / 1000 * (1 + site.gamma_pdc * (tc - 25)), 0, None)
    dc = raw * (1 - site.total_loss())
    pdc0 = site.ac_limit_kw / site.inverter_efficiency
    ac = np.clip(np.where(dc > 0, pvlib.inverter.pvwatts(np.maximum(dc, 1e-9), pdc0, eta_inv_nom=site.inverter_efficiency), 0), 0, site.ac_limit_kw)
    ac = np.where(np.isnan(poa) | np.isnan(tc), np.nan, ac)
    return pd.DataFrame({"poa": poa, "cell_temp": tc, "dc_raw_kw": raw, "dc_kw": dc, "ac_kw": ac, "clipped": dc >= pdc0 * 0.999}, index=idx)


def run(site: Site, d: pd.DataFrame, source: str, met: str | None = None) -> pd.DataFrame:
    """Physics estimate for one irradiance source; meteorology from the same source unless `met` says otherwise."""
    t, w = MET[met or source]
    return power(site, source_poa(site, d, source), d[t], d[w])


def assemble(site: Site, d: pd.DataFrame) -> pd.DataFrame:
    """The dataset plus geometry and all three POA and physics estimates."""
    out = d.join(geometry(site, d.index))
    for s in SOURCES:
        p = run(site, d, s)
        out[f"poa_{s}"], out[f"cell_{s}"], out[f"physics_{s}"] = p.poa, p.cell_temp, p.ac_kw
    return out

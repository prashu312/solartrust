"""Independent physics estimate. Uses weather and plant metadata only, never measured generation."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd
import pvlib

# PVWatts loss categories in percent. Availability is 0 on purpose: downtime is what we look for.
DEFAULT_LOSSES = {"soiling": 2.0, "shading": 1.0, "mismatch": 2.0, "wiring": 2.0, "connections": 0.5,
                  "lid": 1.5, "nameplate": 1.0, "availability": 0.0}
MOUNTING = {
    "open_rack": ("open_rack_glass_polymer", "Fixed open rack (ground)"),
    "roof_tilted": ("open_rack_glass_polymer", "Tilted racks on a flat roof"),
    "roof_flush": ("close_mount_glass_glass", "Flush to the roof"),
}


@dataclass
class PlantSpec:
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
    losses: dict = field(default_factory=lambda: dict(DEFAULT_LOSSES))

    def total_loss(self) -> float:
        return 1 - float(np.prod([1 - v / 100 for v in self.losses.values()]))

    def as_dict(self) -> dict:
        return asdict(self)


def expected_from_weather(w: pd.DataFrame, spec: PlantSpec, minutes: int, midpoint: bool = True) -> pd.DataFrame:
    """Expected AC power for interval-mean weather indexed by interval start (UTC).

    w columns: ghi, dni, dhi (W/m2), temp_air (degC), wind_speed (m/s). dni/dhi may be missing (NaN):
    they are then estimated from ghi with the Erbs model.
    Sun position is evaluated at the interval midpoint.
    """
    t = w.index + pd.Timedelta(minutes=minutes / 2 if midpoint else 0)
    sp = pvlib.solarposition.get_solarposition(t, spec.latitude, spec.longitude)
    out = pd.DataFrame(index=w.index)
    out["zenith"] = sp["apparent_zenith"].to_numpy()
    out["elevation"] = 90 - out["zenith"]
    out["sun_azimuth"] = sp["azimuth"].to_numpy()
    ghi = w["ghi"].clip(lower=0).to_numpy(float)
    have = "dni" in w and "dhi" in w and w["dni"].notna().any()
    if have:
        dni, dhi = w["dni"].to_numpy(float), w["dhi"].to_numpy(float)
    else:
        erbs = pvlib.irradiance.erbs(ghi, out["zenith"].to_numpy(), pd.DatetimeIndex(t))
        dni, dhi = np.asarray(erbs["dni"], float), np.asarray(erbs["dhi"], float)
    extra = np.asarray(pvlib.irradiance.get_extra_radiation(t), float)
    poa = pvlib.irradiance.get_total_irradiance(
        spec.tilt, spec.azimuth, out["zenith"].to_numpy(), out["sun_azimuth"].to_numpy(),
        dni, ghi, dhi, dni_extra=extra, albedo=spec.albedo, model="haydavies")
    aoi = pvlib.irradiance.aoi(spec.tilt, spec.azimuth, out["zenith"].to_numpy(), out["sun_azimuth"].to_numpy())
    up = out["elevation"].to_numpy() > 0
    clean = lambda x: np.where(up, np.nan_to_num(np.asarray(x, float)), 0.0)
    out["poa_direct"] = clean(poa["poa_direct"])
    out["poa_diffuse"] = clean(poa["poa_diffuse"])
    out["poa_global"] = out["poa_direct"] + out["poa_diffuse"]
    iam = np.nan_to_num(np.asarray(pvlib.iam.physical(aoi), float))
    out["aoi"] = aoi
    out["poa_effective"] = out["poa_direct"] * iam + out["poa_diffuse"]
    temp = w["temp_air"].fillna(25.0).to_numpy(float) if "temp_air" in w else np.full(len(w), 25.0)
    wind = w["wind_speed"].fillna(1.0).to_numpy(float) if "wind_speed" in w else np.full(len(w), 1.0)
    par = pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"][MOUNTING[spec.mounting][0]]
    out["cell_temp"] = pvlib.temperature.sapm_cell(out["poa_global"].to_numpy(), temp, wind, **par)
    dc_raw = pvlib.pvsystem.pvwatts_dc(out["poa_effective"], out["cell_temp"], spec.dc_kwp, spec.gamma_pdc)
    out["dc_before_loss_kw"] = dc_raw.clip(lower=0)
    out["dc_kw"] = out["dc_before_loss_kw"] * (1 - spec.total_loss())
    pdc0_inv = spec.ac_limit_kw / spec.inverter_efficiency
    ac = pvlib.inverter.pvwatts(out["dc_kw"], pdc0_inv, eta_inv_nom=spec.inverter_efficiency)
    out["ac_kw"] = np.nan_to_num(np.clip(np.asarray(ac, float), 0, spec.ac_limit_kw))
    out["clipped"] = out["dc_kw"] >= pdc0_inv * 0.999
    out.loc[w["ghi"].isna(), ["poa_global", "poa_effective", "dc_kw", "ac_kw"]] = np.nan
    return out


def energy_summary(expected_kwh: float, measured_kwh: float, tariff: float | None) -> dict:
    """Signed gap and the figures derived from it. Missing factors stay unavailable (None)."""
    gap = expected_kwh - measured_kwh
    shortfall = max(0.0, gap)
    return {
        "expected_kwh": expected_kwh, "measured_kwh": measured_kwh, "signed_gap_kwh": gap, "shortfall_kwh": shortfall,
        "relative_gap_pct": gap / expected_kwh * 100 if expected_kwh > 1e-6 else None,
        "revenue_exposure": shortfall * tariff if tariff is not None else None,
    }

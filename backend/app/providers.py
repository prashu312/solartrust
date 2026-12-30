"""Outbound integrations. Every call is a bounded GET to an allowlisted host."""
from __future__ import annotations

import json
import logging
import time
from urllib.parse import urlsplit

import httpx
import pandas as pd

from . import config

log = logging.getLogger("solartrust.providers")
SATELLITE = "https://satellite-api.open-meteo.com/v1/archive"
WEATHER = "https://api.open-meteo.com/v1/forecast"
POWER = "https://power.larc.nasa.gov/api/temporal/hourly/point"
ALLOWED = {"satellite-api.open-meteo.com", "api.open-meteo.com", "power.larc.nasa.gov", "oedi-data-lake.s3.amazonaws.com", "nrel-pds-nsrdb.s3.amazonaws.com"}
MAX_RESPONSE = 5 * 1024 * 1024
RETRIES, BACKOFF = 3, 0.6


class ProviderError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = True):
        super().__init__(message)
        self.code, self.retryable = code, retryable


def make_client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(40, connect=5), follow_redirects=False)


def get_json(url: str, params: dict | None = None, headers: dict | None = None, extra_host: str | None = None, client=None, sleep=time.sleep):
    host = urlsplit(url).hostname or ""
    if host not in ALLOWED | ({extra_host} if extra_host else set()) or urlsplit(url).scheme != "https":
        raise ProviderError("host_not_allowed", f"Host {host} is not on the allowlist.", False)
    if config.external_disabled():
        raise ProviderError("offline", "External calls are switched off (SOLARTRUST_OFFLINE=1).")
    last = ProviderError("unreachable", "The provider could not be reached.")
    with (client or make_client()) as c:
        for attempt in range(RETRIES):
            wait = BACKOFF * 2 ** attempt
            try:
                r = c.get(url, params=params, headers=headers)
                if r.status_code == 429:
                    last = ProviderError("quota", "The provider's request quota is used up. Try again later.")
                    wait = min(float(r.headers.get("retry-after", wait) or wait), 5)
                elif r.status_code >= 500:
                    last = ProviderError("provider_error", f"The provider answered with status {r.status_code}.")
                elif r.status_code in (401, 403):
                    raise ProviderError("not_authorized", "The provider refused the credentials.", False)
                elif r.status_code != 200:
                    raise ProviderError("bad_request", f"The provider rejected the request (status {r.status_code}).", False)
                elif len(r.content) > MAX_RESPONSE:
                    raise ProviderError("too_large", "The provider's response was larger than allowed.", False)
                else:
                    return r.json(), r.content
            except httpx.TimeoutException:
                last = ProviderError("timeout", "The provider did not answer in time.")
            except httpx.HTTPError as e:
                last = ProviderError("unreachable", f"The provider could not be reached ({type(e).__name__}).")
            except json.JSONDecodeError:
                last = ProviderError("bad_response", "The provider's answer was not valid JSON.")
            log.warning("provider %s attempt %d failed: %s", host, attempt + 1, last.code)
            if attempt < RETRIES - 1:
                sleep(wait)
    raise last


def _power(lat: float, lon: float, span: tuple[str, str], client, sleep) -> tuple[pd.DataFrame, bytes]:
    """NASA POWER hourly temperature and wind, relabelled from hour start to hour end like the radiation feed."""
    d, raw = get_json(POWER, {"parameters": "T2M,WS10M", "community": "RE", "latitude": round(lat, 4), "longitude": round(lon, 4), "start": span[0].replace("-", ""),
                              "end": span[1].replace("-", ""), "format": "JSON", "time-standard": "UTC"}, client=client, sleep=sleep)
    p = d["properties"]["parameter"]
    w = pd.DataFrame({"temp_air": p["T2M"], "wind_speed": p["WS10M"]}, dtype=float)
    w.index = pd.to_datetime(w.index, format="%Y%m%d%H", utc=True) + pd.Timedelta("1h")
    return w.where(w > -900), raw


def get_text(url: str, headers: dict, binary: bool = False):
    """Small ranged GET used to confirm that a public archive is reachable."""
    host = urlsplit(url).hostname or ""
    if host not in ALLOWED:
        raise ProviderError("host_not_allowed", f"Host {host} is not on the allowlist.", False)
    if config.external_disabled():
        raise ProviderError("offline", "External calls are switched off (SOLARTRUST_OFFLINE=1).")
    try:
        with make_client() as c:
            r = c.get(url, headers=headers)
    except httpx.HTTPError as e:
        raise ProviderError("unreachable", f"The provider could not be reached ({type(e).__name__}).") from e
    if r.status_code not in (200, 206) or len(r.content) > 100_000:
        raise ProviderError("provider_error", f"The provider answered with status {r.status_code}.")
    return r.content if binary else r.text


def fetch_open_meteo(lat: float, lon: float, past_days: int = 7, client_factory=None, sleep=time.sleep,
                     span: tuple[str, str] | None = None) -> tuple[pd.DataFrame, dict, bytes]:
    """Hourly satellite radiation plus weather-model temperature and wind, both indexed by interval start (UTC)."""
    mk = client_factory or (lambda: None)
    base = {"latitude": round(lat, 4), "longitude": round(lon, 4), "timezone": "GMT",
            **({"start_date": span[0], "end_date": span[1]} if span else {"past_days": past_days, "forecast_days": 1})}
    sat, raw = get_json(SATELLITE, {**base, "models": "satellite_radiation_seamless",
                                    "hourly": "shortwave_radiation,direct_normal_irradiance,diffuse_radiation"}, client=mk(), sleep=sleep)
    try:
        h = sat["hourly"]
        df = pd.DataFrame({"ghi": h["shortwave_radiation"], "dni": h["direct_normal_irradiance"], "dhi": h["diffuse_radiation"]},
                          index=pd.to_datetime(h["time"], utc=True), dtype=float)
    except (KeyError, TypeError, ValueError) as e:
        raise ProviderError("bad_response", "The satellite response did not have the documented fields.", False) from e
    notes = []
    try:
        if span:
            w, raw2 = _power(lat, lon, span, mk(), sleep)
        else:
            wx, raw2 = get_json(WEATHER, {**base, "hourly": "temperature_2m,wind_speed_10m", "wind_speed_unit": "ms"}, client=mk(), sleep=sleep)
            w = pd.DataFrame({"temp_air": wx["hourly"]["temperature_2m"], "wind_speed": wx["hourly"]["wind_speed_10m"]},
                             index=pd.to_datetime(wx["hourly"]["time"], utc=True), dtype=float)
            # Instantaneous hourly samples -> preceding-hour means, to match the radiation convention.
            w = (w + w.shift(1)) / 2
        df = df.join(w)
        raw += raw2
    except (ProviderError, KeyError, TypeError, ValueError):
        df["temp_air"], df["wind_speed"] = float("nan"), float("nan")
        notes.append("Temperature and wind were unavailable; 25 degC and 1 m/s are assumed.")
    df = df[df.ghi.notna()]
    if df.empty:
        raise ProviderError("no_data", "The satellite product has no values for this location and period.", False)
    df.index = df.index - pd.Timedelta("1h")         # documented as preceding-hour mean
    df.index = df.index.as_unit("ns")
    df["minutes"] = 60
    meta = {"product": "Open-Meteo Satellite Radiation API (satellite_radiation_seamless)", "kind": "Satellite-derived estimate",
            "temperature_kind": "NASA POWER hourly means (MERRA-2 reanalysis, not measured)" if span else "Weather-model analysis/forecast (not measured)", "resolution_minutes": 60,
            "time_convention": "Provider labels the preceding-hour mean; stored by interval start",
            "grid_point": {"latitude": sat.get("latitude"), "longitude": sat.get("longitude")}, "licence": "CC BY 4.0, non-commercial free tier",
            "attribution": "Weather data by Open-Meteo.com", "attribution_url": "https://open-meteo.com/", "notes": notes}
    return df, meta, raw


def inverter_status() -> dict:
    url = config.inverter_url()
    if not url or not config.inverter_token():
        return {"state": "not_connected", "label": "Not connected",
                "detail": "No authorized inverter credentials are configured. Upload a meter CSV instead, or see the README."}
    return {"state": "configured", "label": "Configured, read-only", "detail": f"Host {urlsplit(url).hostname}. Readings appear after a successful refresh."}


def fetch_inverter(client_factory=None, sleep=time.sleep) -> bytes:
    """GET a JSON list of {timestamp, interval_minutes, ac_power_kw}; returned as CSV so it passes the same validation as an upload."""
    st = inverter_status()
    if st["state"] == "not_connected":
        raise ProviderError("not_connected", st["detail"], False)
    url = config.inverter_url()
    data, _ = get_json(url, headers={"Authorization": f"Bearer {config.inverter_token()}"}, extra_host=urlsplit(url).hostname,
                       client=client_factory() if client_factory else None, sleep=sleep)
    try:
        return pd.DataFrame(data)[["timestamp", "interval_minutes", "ac_power_kw"]].to_csv(index=False).encode()
    except (KeyError, ValueError, TypeError) as e:
        raise ProviderError("bad_response", "The inverter response did not have the documented fields.", False) from e

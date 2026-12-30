from __future__ import annotations

from datetime import date
from typing import Literal
from zoneinfo import available_timezones

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .physics import DEFAULT_LOSSES


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class PlantIn(Strict):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, json_schema_extra={"example": {
        "name": "Main block rooftop", "latitude": 12.97, "longitude": 77.59, "timezone": "Asia/Kolkata", "dc_kwp": 100, "ac_limit_kw": 80,
        "tilt": 13, "azimuth": 180, "mounting": "roof_tilted", "tariff": 3.0, "currency": "INR"}})
    name: str = Field(min_length=2, max_length=100)
    latitude: float = Field(ge=-66, le=66)
    longitude: float = Field(ge=-180, le=180)
    timezone: str
    dc_kwp: float = Field(gt=0, le=1_000_000)
    ac_limit_kw: float = Field(gt=0, le=1_000_000)
    tilt: float = Field(ge=0, le=90)
    azimuth: float = Field(ge=0, lt=360, description="Degrees clockwise from north; 180 faces south")
    mounting: Literal["open_rack", "roof_tilted", "roof_flush"] = "roof_tilted"
    losses: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_LOSSES), description="Percent per category")
    tariff: float | None = Field(default=None, ge=0, le=1000)
    currency: str = Field(default="INR", pattern="^[A-Z]{3}$")
    installed_on: date | None = None
    module_manufacturer: str | None = Field(default=None, max_length=80)
    module_model: str | None = Field(default=None, max_length=80)
    module_count: int | None = Field(default=None, ge=1, le=10_000_000)
    module_watts: float | None = Field(default=None, gt=0, le=2000)
    gamma_pdc: float = Field(default=-0.0044, ge=-0.01, le=0, description="Power change per degree C")
    inverter_manufacturer: str | None = Field(default=None, max_length=80)
    inverter_model: str | None = Field(default=None, max_length=80)
    inverter_efficiency: float = Field(default=0.96, ge=0.7, le=1)
    installation_cost: float | None = Field(default=None, ge=0)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        if v not in available_timezones():
            raise ValueError("Use an IANA timezone such as Asia/Kolkata.")
        return v

    @field_validator("losses")
    @classmethod
    def _losses(cls, v):
        if set(v) - set(DEFAULT_LOSSES) or any(not 0 <= x <= 50 for x in v.values()):
            raise ValueError(f"Losses must be 0 to 50 percent for: {', '.join(DEFAULT_LOSSES)}.")
        return {**DEFAULT_LOSSES, **v}

    @model_validator(mode="after")
    def _ratio(self):
        if not 0.5 <= self.dc_kwp / self.ac_limit_kw <= 3:
            raise ValueError("The DC size must be between 0.5 and 3 times the AC limit. Check that both describe the whole site.")
        return self


class Params(Strict):
    min_run: int = Field(default=3, ge=2, le=24)
    fixed_pct: float = Field(default=20, ge=5, le=80)


class RunIn(Strict):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {"plant_id": 1, "start": "2022-09-08", "end": "2022-09-21"}})
    plant_id: int
    start: date
    end: date
    mode: Literal["replay", "connected"] = "replay"
    meter_snapshot_id: int | None = None
    weather_snapshot_id: int | None = None
    params: Params = Field(default_factory=Params)


class Change(Strict):
    kind: Literal["reduction", "outage", "missing"]
    start: str = Field(description="ISO timestamp with UTC offset")
    end: str
    percent: float | None = Field(default=None, gt=0, le=100)

    @model_validator(mode="after")
    def _p(self):
        if (self.kind == "reduction") != (self.percent is not None):
            raise ValueError("percent is required for a reduction and not allowed otherwise.")
        return self


class ScenarioIn(Strict):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {"run_id": "abc123", "name": "30% drop", "changes": [
        {"kind": "reduction", "percent": 30, "start": "2022-09-13T10:00:00-07:00", "end": "2022-09-13T16:00:00-07:00"}]}})
    run_id: str
    name: str = Field(min_length=1, max_length=120)
    changes: list[Change] = Field(min_length=1, max_length=10)


class TariffIn(Strict):
    tariff: float | None = Field(ge=0, le=1000)


class QuestionIn(Strict):
    question: str = Field(min_length=2, max_length=300)
    day: date | None = None


class RuleParams(Strict):
    period: Literal["explore", "confirm"] = "explore"
    rules: list[Literal["fixed_pct", "physics_band", "ml_band"]] = Field(default=["fixed_pct", "physics_band", "ml_band"], min_length=1)
    min_runs: list[int] = Field(default=[2, 3, 4, 6], min_length=1, max_length=6)
    losses: list[int] = Field(default=[20, 30, 50], min_length=1, max_length=6)
    level: float = Field(default=0.9, ge=0.6, le=0.98)
    fixed_pct: float = Field(default=20, ge=5, le=80)
    days: int = Field(default=80, ge=10, le=200)
    from_hour: int = Field(default=10, ge=5, le=18)
    to_hour: int = Field(default=16, ge=6, le=20)
    seed: int = Field(default=20240611, ge=0, le=2**31)

    @model_validator(mode="after")
    def _ok(self):
        self.rules, self.min_runs, self.losses = sorted(set(self.rules)), sorted(set(self.min_runs)), sorted(set(self.losses))
        if any(not 1 <= x <= 24 for x in self.min_runs) or any(not 1 <= x <= 100 for x in self.losses):
            raise ValueError("Intervals in a row must be 1 to 24, and losses 1 to 100 percent.")
        if self.from_hour >= self.to_hour:
            raise ValueError("The loss must start before it ends.")
        return self


class ModelParams(Strict):
    period: Literal["explore", "confirm"] = "explore"
    algorithms: list[Literal["boosted trees", "random forest", "linear"]] = Field(default=["boosted trees", "random forest", "linear"], min_length=1)
    remove_groups: list[Literal["irradiance", "weather", "sun position", "calendar", "physics estimate"]] = Field(default=[])
    training_months: list[Literal[3, 6, 12, 18]] = Field(default=[])
    seed: int = Field(default=20240611, ge=0, le=2**31)

    @model_validator(mode="after")
    def _ok(self):
        for k in ("algorithms", "remove_groups", "training_months"):
            setattr(self, k, sorted(set(getattr(self, k))))
        return self


class ExperimentIn(Strict):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"example": {"plant_id": 1, "kind": "rules", "name": "How long should a dip last?", "rules": {"min_runs": [2, 3, 6]}}})
    plant_id: int
    kind: Literal["rules", "models"]
    name: str = Field(min_length=2, max_length=120)
    rules: RuleParams | None = None
    models: ModelParams | None = None


class LabelIn(Strict):
    start: str = Field(max_length=40)
    end: str = Field(max_length=40)
    label: Literal["loss_confirmed", "planned_outage", "meter_problem", "weather_or_shade", "normal"] | None
    note: str = Field(default="", max_length=500)


class HistoryIn(Strict):
    start: date
    end: date

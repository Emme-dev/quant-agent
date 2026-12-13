"""Day 8: schema for config/settings.yaml and config/risk.yaml.

Pure module -- pydantic only, no file I/O -- so tests can feed it bad dicts
directly. The loader in core/config.py reads the YAML and passes it here.

What this catches before any script runs:
- typos / unknown keys        (extra="forbid": `max_postion_pct` is an error,
                               not a silently ignored key next to a default)
- missing keys                (no field has a default)
- wrong types                 (strict=True: `kill_switch: "false"` is a string,
                               which a truthiness check would treat as ON)
- out-of-range values         (`max_position_pct: 10` meaning 10% is rejected;
                               percentages here are fractions, 0.10 == 10%)
- unknown timeframes          (checked against core/timeframes.BAR_SECONDS,
                               the single source of truth -- no second list)
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .timeframes import BAR_SECONDS


class ConfigError(ValueError):
    """Raised when a config file is missing, unparseable, or fails validation."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


def _fraction(name: str, v: float, *, allow_one: bool) -> float:
    upper_ok = v <= 1 if allow_one else v < 1
    if not (v > 0 and upper_ok):
        bound = "(0, 1]" if allow_one else "(0, 1)"
        raise ValueError(
            f"{name} must be a fraction in {bound}, e.g. 0.10 for 10%"
        )
    return v


class UniverseConfig(_Strict):
    top_n: int = Field(ge=1, le=500)
    min_quote_volume_24h: float = Field(ge=0)
    exclude_bases: list[str]


class Settings(_Strict):
    mode: Literal["paper", "live"]
    exchange: str = Field(pattern=r"^[a-z0-9]+$")
    quote: str = Field(pattern=r"^[A-Z]{2,10}$")
    timeframe: str
    history_days: int = Field(ge=1, le=3650)
    universe: UniverseConfig
    default_account: str = Field(min_length=1)

    @field_validator("timeframe")
    @classmethod
    def _known_timeframe(cls, v: str) -> str:
        if v not in BAR_SECONDS:
            raise ValueError(f"unknown timeframe '{v}'; known: {list(BAR_SECONDS)}")
        return v


class RiskConfig(_Strict):
    initial_capital: float = Field(gt=0)
    max_position_pct: float
    max_gross_exposure_pct: float
    daily_loss_limit_pct: float
    kill_switch: bool
    fee_bps: float = Field(ge=0, le=500)
    slippage_bps: float = Field(ge=0, le=500)
    top_k: int = Field(ge=1)

    @field_validator("max_position_pct", "max_gross_exposure_pct")
    @classmethod
    def _cap_fraction(cls, v: float, info) -> float:
        # Long-only, no leverage: a cap of exactly 100% is allowed, above is not.
        return _fraction(info.field_name, v, allow_one=True)

    @field_validator("daily_loss_limit_pct")
    @classmethod
    def _loss_fraction(cls, v: float, info) -> float:
        return _fraction(info.field_name, v, allow_one=False)

    @model_validator(mode="after")
    def _position_within_gross(self):
        if self.max_position_pct > self.max_gross_exposure_pct:
            raise ValueError(
                f"max_position_pct ({self.max_position_pct}) cannot exceed "
                f"max_gross_exposure_pct ({self.max_gross_exposure_pct})"
            )
        return self


def _format(err: ValidationError, source: str) -> str:
    lines = [f"{source} is invalid ({err.error_count()} problem(s)):"]
    for e in err.errors():
        loc = ".".join(str(p) for p in e["loc"]) or "<top level>"
        msg = e["msg"].removeprefix("Value error, ")
        if e["type"] == "extra_forbidden":
            msg = "unknown key (typo?)"
        elif e["type"] == "missing":
            msg = "required key is missing"
        else:
            msg = f"{msg} (got {e['input']!r})"
        lines.append(f"  - {loc}: {msg}")
    return "\n".join(lines)


def parse_settings(data: object, source: str = "config/settings.yaml") -> Settings:
    try:
        return Settings.model_validate(data)
    except ValidationError as err:
        raise ConfigError(_format(err, source)) from None


def parse_risk(data: object, source: str = "config/risk.yaml") -> RiskConfig:
    try:
        return RiskConfig.model_validate(data)
    except ValidationError as err:
        raise ConfigError(_format(err, source)) from None


def check_cross_file(s: Settings, r: RiskConfig) -> None:
    """Rules that span both files."""
    if r.top_k > s.universe.top_n:
        raise ConfigError(
            f"risk.yaml top_k ({r.top_k}) is larger than settings.yaml "
            f"universe.top_n ({s.universe.top_n}): the strategy can never fill it"
        )

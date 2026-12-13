"""Day 8: config validation. Pure tests -- no network, DB or LightGBM.
Each test starts from a known-good config and breaks exactly one thing, so a
pass means that specific mistake is caught, not that something else failed."""
import copy

import pytest
import yaml

from quantagent.core.config import validate_config
from quantagent.core.config_schema import ConfigError, parse_risk, parse_settings
from quantagent.core.timeframes import BAR_SECONDS

GOOD_SETTINGS = {
    "mode": "paper",
    "exchange": "kraken",
    "quote": "USD",
    "timeframe": "1d",
    "history_days": 365,
    "universe": {
        "top_n": 20,
        "min_quote_volume_24h": 20_000_000,
        "exclude_bases": ["USDC", "DAI"],
    },
    "default_account": "default",
}

GOOD_RISK = {
    "initial_capital": 10000,
    "max_position_pct": 0.10,
    "max_gross_exposure_pct": 0.60,
    "daily_loss_limit_pct": 0.03,
    "kill_switch": False,
    "fee_bps": 10,
    "slippage_bps": 5,
    "top_k": 3,
}


def _with(base, path, value):
    d = copy.deepcopy(base)
    *parents, last = path.split(".")
    node = d
    for p in parents:
        node = node[p]
    node[last] = value
    return d


def _without(base, key):
    d = copy.deepcopy(base)
    del d[key]
    return d


# ---- known-good configs pass ----------------------------------------------

def test_good_configs_pass():
    parse_settings(GOOD_SETTINGS)
    parse_risk(GOOD_RISK)


def test_repo_config_files_are_valid():
    # Guards against committing a broken config/settings.yaml or risk.yaml.
    validate_config()


@pytest.mark.parametrize("tf", sorted(BAR_SECONDS))
def test_every_supported_timeframe_is_accepted(tf):
    parse_settings(_with(GOOD_SETTINGS, "timeframe", tf))


# ---- settings.yaml ---------------------------------------------------------

@pytest.mark.parametrize("bad", ["3h", "1D", "daily", "", 1])
def test_unknown_timeframe_rejected(bad):
    with pytest.raises(ConfigError, match="timeframe"):
        parse_settings(_with(GOOD_SETTINGS, "timeframe", bad))


def test_typo_key_rejected():
    d = _without(GOOD_SETTINGS, "timeframe")
    d["timefrme"] = "1d"
    with pytest.raises(ConfigError) as e:
        parse_settings(d)
    msg = str(e.value)
    assert "timefrme: unknown key" in msg
    assert "timeframe: required key is missing" in msg


def test_typo_in_nested_universe_rejected():
    d = copy.deepcopy(GOOD_SETTINGS)
    d["universe"]["topn"] = 20
    with pytest.raises(ConfigError, match=r"universe\.topn: unknown key"):
        parse_settings(d)


@pytest.mark.parametrize("key", list(GOOD_SETTINGS))
def test_each_missing_settings_key_rejected(key):
    with pytest.raises(ConfigError, match=f"{key}: required key is missing"):
        parse_settings(_without(GOOD_SETTINGS, key))


@pytest.mark.parametrize("path,value", [
    ("mode", "Live"),
    ("mode", "real"),
    ("exchange", "Kraken"),
    ("exchange", ""),
    ("quote", "usd"),
    ("history_days", 0),
    ("history_days", "365"),       # quoted number: strict, not coerced
    ("history_days", 365.5),
    ("universe.top_n", 0),
    ("universe.min_quote_volume_24h", -1),
    ("universe.exclude_bases", "USDC"),
    ("default_account", ""),
])
def test_bad_settings_values_rejected(path, value):
    with pytest.raises(ConfigError, match=path):
        parse_settings(_with(GOOD_SETTINGS, path, value))


def test_settings_not_a_mapping_rejected():
    with pytest.raises(ConfigError):
        parse_settings(["mode", "paper"])


# ---- risk.yaml -------------------------------------------------------------

@pytest.mark.parametrize("key", list(GOOD_RISK))
def test_each_missing_risk_key_rejected(key):
    with pytest.raises(ConfigError, match=f"{key}: required key is missing"):
        parse_risk(_without(GOOD_RISK, key))


def test_percent_written_as_whole_number_rejected():
    # The headline mistake: meaning 10% but writing 10 (1000%).
    with pytest.raises(ConfigError, match=r"max_position_pct.*e\.g\. 0\.10 for 10%"):
        parse_risk(_with(GOOD_RISK, "max_position_pct", 10))


@pytest.mark.parametrize("path,value", [
    ("max_position_pct", 0),
    ("max_position_pct", -0.1),
    ("max_gross_exposure_pct", 1.5),
    ("max_gross_exposure_pct", 60),
    ("daily_loss_limit_pct", 0),
    ("daily_loss_limit_pct", 1),
    ("daily_loss_limit_pct", 3),
    ("initial_capital", 0),
    ("fee_bps", -1),
    ("fee_bps", 10_000),
    ("slippage_bps", -5),
    ("top_k", 0),
    ("top_k", 2.5),
])
def test_bad_risk_values_rejected(path, value):
    with pytest.raises(ConfigError, match=path):
        parse_risk(_with(GOOD_RISK, path, value))


@pytest.mark.parametrize("value", ["false", "no", 0, 1, None])
def test_kill_switch_must_be_a_real_bool(value):
    # "false" as a string is truthy: a .get("kill_switch") check would read it
    # as ON (or 0 as OFF by accident). Only YAML true/false is accepted.
    with pytest.raises(ConfigError, match="kill_switch"):
        parse_risk(_with(GOOD_RISK, "kill_switch", value))


def test_typo_risk_key_rejected():
    d = _without(GOOD_RISK, "max_position_pct")
    d["max_postion_pct"] = 0.10
    with pytest.raises(ConfigError, match="max_postion_pct: unknown key"):
        parse_risk(d)


def test_position_cap_above_gross_cap_rejected():
    d = _with(GOOD_RISK, "max_position_pct", 0.7)
    with pytest.raises(ConfigError, match="cannot exceed max_gross_exposure_pct"):
        parse_risk(d)


def test_whole_number_capital_and_fees_accepted():
    # YAML `10000` / `10` load as int; float fields must still accept them.
    r = parse_risk(GOOD_RISK)
    assert r.initial_capital == 10000 and r.fee_bps == 10


def test_all_problems_reported_at_once():
    d = _with(_with(GOOD_RISK, "max_position_pct", 10), "top_k", 0)
    with pytest.raises(ConfigError) as e:
        parse_risk(d)
    assert "2 problem(s)" in str(e.value)


# ---- files on disk, through the same entry point scripts use ---------------

def _write(tmp_path, settings=GOOD_SETTINGS, risk=GOOD_RISK):
    (tmp_path / "settings.yaml").write_text(yaml.safe_dump(settings))
    (tmp_path / "risk.yaml").write_text(yaml.safe_dump(risk))
    return tmp_path


def test_validate_config_good_files(tmp_path):
    validate_config(_write(tmp_path))


def test_validate_config_names_the_bad_file(tmp_path):
    d = _write(tmp_path, risk=_with(GOOD_RISK, "max_position_pct", 10))
    with pytest.raises(ConfigError, match=r"risk\.yaml is invalid"):
        validate_config(d)


def test_validate_config_bad_timeframe_file(tmp_path):
    d = _write(tmp_path, settings=_with(GOOD_SETTINGS, "timeframe", "3h"))
    with pytest.raises(ConfigError, match=r"settings\.yaml is invalid.*\n.*timeframe"):
        validate_config(d)


def test_validate_config_missing_file(tmp_path):
    (tmp_path / "settings.yaml").write_text(yaml.safe_dump(GOOD_SETTINGS))
    with pytest.raises(ConfigError, match="not found"):
        validate_config(tmp_path)


def test_validate_config_empty_file_reports_missing_keys(tmp_path):
    d = _write(tmp_path)
    (d / "risk.yaml").write_text("")
    with pytest.raises(ConfigError, match="required key is missing"):
        validate_config(d)


def test_validate_config_broken_yaml(tmp_path):
    d = _write(tmp_path)
    (d / "settings.yaml").write_text("mode: paper\n  timeframe: [1d\n")
    with pytest.raises(ConfigError, match="not valid YAML"):
        validate_config(d)


def test_top_k_larger_than_universe_rejected(tmp_path):
    d = _write(tmp_path, risk=_with(GOOD_RISK, "top_k", 25))
    with pytest.raises(ConfigError, match="top_k .* larger than .* universe.top_n"):
        validate_config(d)


def test_utf8_bom_file_is_read_correctly(tmp_path):
    # Notepad / PowerShell 5.1 write a BOM; it must not corrupt the first key.
    d = _write(tmp_path)
    text = (d / "settings.yaml").read_text()
    (d / "settings.yaml").write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))
    validate_config(d)


def test_problems_in_both_files_reported_together(tmp_path):
    d = _write(tmp_path,
               settings=_with(GOOD_SETTINGS, "timeframe", "3h"),
               risk=_with(GOOD_RISK, "max_position_pct", 10))
    with pytest.raises(ConfigError) as e:
        validate_config(d)
    msg = str(e.value)
    assert "settings.yaml is invalid" in msg and "risk.yaml is invalid" in msg

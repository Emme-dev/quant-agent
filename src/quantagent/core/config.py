from functools import lru_cache
from pathlib import Path
import os
import yaml
from dotenv import load_dotenv

from .config_schema import ConfigError, check_cross_file, parse_risk, parse_settings

ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = ROOT / "config"
load_dotenv(ROOT / ".env")


def load_yaml(path: Path) -> object:
    """Read a YAML file, turning I/O and syntax problems into ConfigError.
    An empty file loads as {} so validation reports every missing key."""
    try:
        # utf-8-sig: Notepad and PowerShell 5.1 save UTF-8 with a BOM, which
        # the Windows default codec would read into the first key's name.
        with open(path, encoding="utf-8-sig") as f:
            data = yaml.safe_load(f)
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except yaml.YAMLError as e:
        raise ConfigError(f"{path} is not valid YAML:\n{e}") from None
    return {} if data is None else data


# settings() and risk() return plain dicts (validated, then dumped) so every
# existing cfg["key"] call site keeps working unchanged. They can only ever
# return data that passed the schema in core/config_schema.py.

@lru_cache
def settings() -> dict:
    path = CONFIG_DIR / "settings.yaml"
    return parse_settings(load_yaml(path), source=str(path)).model_dump()


@lru_cache
def risk() -> dict:
    path = CONFIG_DIR / "risk.yaml"
    return parse_risk(load_yaml(path), source=str(path)).model_dump()


def validate_config(config_dir: Path | None = None) -> None:
    """Startup check: validate both files and the rules that span them.
    Every entry point calls this first, so a bad config fails before any
    data is fetched, model loaded or order considered. Raises ConfigError."""
    d = Path(config_dir) if config_dir else CONFIG_DIR
    problems: list[str] = []
    parsed = {}
    for name, parse in (("settings.yaml", parse_settings), ("risk.yaml", parse_risk)):
        try:
            parsed[name] = parse(load_yaml(d / name), source=str(d / name))
        except ConfigError as e:
            problems.append(str(e))  # keep going: report both files at once
    if problems:
        raise ConfigError("\n\n".join(problems))
    check_cross_file(parsed["settings.yaml"], parsed["risk.yaml"])


def database_url() -> str:
    return os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'data' / 'quant.db'}")

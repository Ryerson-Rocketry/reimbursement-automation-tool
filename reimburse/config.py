"""Load config.json (shared team settings: Apps Script URL/key, Jira IDs)."""

import json
import sys
from pathlib import Path

from .paths import app_dir, user_data_dir

REQUIRED = ("apps_script_url", "apps_script_key", "jira_site",
            "jira_service_desk_id", "jira_request_type_id")


class ConfigError(Exception):
    pass


def user_config_path() -> Path:
    return user_data_dir() / "config.json"


def find_config() -> Path | None:
    """The copy imported through the app (per-user folder) wins; otherwise a
    config.json placed next to the program."""
    for p in (user_config_path(), app_dir() / "config.json"):
        if p.is_file():
            return p
    return None


def parse_config(path: Path) -> dict:
    """Read and check a config file; raises ConfigError explaining what's wrong."""
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError(f"Could not read {path}: {e}") from e
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path} is not valid JSON: {e}") from e
    if not isinstance(cfg, dict):
        raise ConfigError(f"{path} is not a config file.")
    missing = [k for k in REQUIRED if not cfg.get(k) or "REPLACE_ME" in str(cfg[k])]
    if missing:
        raise ConfigError(f"{path} is missing values for: {', '.join(missing)}")
    cfg["jira_site"] = cfg["jira_site"].rstrip("/")
    return cfg


def load_config() -> dict:
    path = find_config()
    if path is None:
        raise ConfigError("config.json not found.")
    cfg = parse_config(path)
    # Packaged app: keep our own copy of a config.json found next to the program,
    # so the app still works if that file is deleted or the program is moved.
    # (Not when running from source, so edits to the project's config.json apply.)
    if getattr(sys, "frozen", False) and path != user_config_path():
        user_config_path().write_bytes(path.read_bytes())
    return cfg


def import_config(src: Path) -> dict:
    """Check `src`, then save a copy in the per-user folder (used from now on)."""
    cfg = parse_config(src)
    dest = user_config_path()
    if Path(src).resolve() != dest.resolve():
        dest.write_bytes(Path(src).read_bytes())
    return cfg

"""Lecture, validation et création du fichier de configuration ``config.yaml``."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from velo.errors import ConfigError

DEFAULT_NETWORK_NAME = "V'Lille"
DEFAULT_GBFS_URL = "https://media.ilevia.fr/opendata/gbfs.json"
MIN_INTERVAL_SECONDS = 60
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def config_dir() -> Path:
    """Dossier de configuration (``VELO_CONFIG_DIR`` permet de le remplacer)."""
    override = os.environ.get("VELO_CONFIG_DIR")
    return Path(override) if override else Path.home() / ".config" / "velo"


def config_path() -> Path:
    """Chemin du fichier ``config.yaml``."""
    return config_dir() / "config.yaml"


def default_data_dir() -> Path:
    """Dossier de données par défaut (``VELO_DATA_DIR`` permet de le remplacer)."""
    override = os.environ.get("VELO_DATA_DIR")
    return Path(override) if override else Path.home() / ".local" / "share" / "velo"


@dataclass(frozen=True)
class Config:
    """Configuration validée, avec les valeurs par défaut du code."""

    network_name: str = DEFAULT_NETWORK_NAME
    gbfs_url: str = DEFAULT_GBFS_URL
    data_folder: Path = Path.home() / ".local" / "share" / "velo"
    max_age_days: int = 7
    interval_seconds: int = 120
    low_bikes: int = 2
    low_docks: int = 2
    dashboard_refresh_seconds: int = 60
    log_level: str = "INFO"


_TEMPLATE = """\
network:
  name: {name}
  gbfs_url: {url}

data:
  folder: {folder}

refresh:
  max_age_days: 7           # au-delà : avertissement

collect:
  interval_seconds: 120     # minimum 60

alerts:
  low_bikes: 2              # 2 vélos ou moins : presque vide
  low_docks: 2              # 2 places ou moins : presque pleine

dashboard:
  refresh_seconds: 60       # minimum 60

logging:
  level: INFO
"""


def _quote(value: str) -> str:
    """Écrit une chaîne YAML entre guillemets (les chaînes JSON sont du YAML valide)."""
    import json

    return json.dumps(value, ensure_ascii=False)


def write_default_config(path: Path | None = None, force: bool = False) -> bool:
    """Crée ``config.yaml`` avec les valeurs par défaut.

    Retourne ``True`` si le fichier a été écrit, ``False`` s'il existait déjà
    (et n'a pas été écrasé, faute de ``force``).
    """
    path = path or config_path()
    if path.exists() and not force:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    content = _TEMPLATE.format(
        name=_quote(DEFAULT_NETWORK_NAME),
        url=_quote(DEFAULT_GBFS_URL),
        folder=_quote(str(default_data_dir())),
    )
    path.write_text(content, encoding="utf-8")
    return True


def _section(raw: dict[str, Any], name: str) -> dict[str, Any]:
    value = raw.get(name)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"Configuration invalide : « {name} » doit être une section.")
    return value


def _get_int(section: dict[str, Any], key: str, setting: str, default: int, minimum: int) -> int:
    value = section.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(
            f"Configuration invalide : {setting} doit être un entier supérieur ou égal à "
            f"{minimum} (valeur lue : {value!r})."
        )
    return value


def _get_str(section: dict[str, Any], key: str, setting: str, default: str) -> str:
    value = section.get(key, default)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(
            f"Configuration invalide : {setting} doit être un texte non vide "
            f"(valeur lue : {value!r})."
        )
    return value.strip()


def parse_config(raw: Any) -> Config:
    """Valide le contenu YAML déjà lu et construit la configuration."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("Configuration invalide : le fichier doit contenir des sections.")
    defaults = Config()

    network = _section(raw, "network")
    data = _section(raw, "data")
    refresh = _section(raw, "refresh")
    collect = _section(raw, "collect")
    alerts = _section(raw, "alerts")
    dashboard = _section(raw, "dashboard")
    logging_section = _section(raw, "logging")

    gbfs_url = _get_str(network, "gbfs_url", "network.gbfs_url", defaults.gbfs_url)
    if not gbfs_url.startswith(("http://", "https://")):
        raise ConfigError(
            f"Configuration invalide : network.gbfs_url doit être une URL http(s) "
            f"(valeur lue : {gbfs_url!r})."
        )
    level = _get_str(logging_section, "level", "logging.level", defaults.log_level).upper()
    if level not in LOG_LEVELS:
        raise ConfigError(
            f"Configuration invalide : logging.level doit être l'un de "
            f"{', '.join(LOG_LEVELS)} (valeur lue : {level!r})."
        )
    folder_text = _get_str(data, "folder", "data.folder", str(default_data_dir()))

    return Config(
        network_name=_get_str(network, "name", "network.name", defaults.network_name),
        gbfs_url=gbfs_url,
        data_folder=Path(folder_text).expanduser(),
        max_age_days=_get_int(refresh, "max_age_days", "refresh.max_age_days", 7, 0),
        interval_seconds=_get_int(
            collect, "interval_seconds", "collect.interval_seconds", 120, MIN_INTERVAL_SECONDS
        ),
        low_bikes=_get_int(alerts, "low_bikes", "alerts.low_bikes", 2, 0),
        low_docks=_get_int(alerts, "low_docks", "alerts.low_docks", 2, 0),
        dashboard_refresh_seconds=_get_int(
            dashboard, "refresh_seconds", "dashboard.refresh_seconds", 60, MIN_INTERVAL_SECONDS
        ),
        log_level=level,
    )


def load_config(path: Path | None = None) -> Config:
    """Lit et valide ``config.yaml`` ; lève ``ConfigError`` avec un message clair."""
    path = path or config_path()
    if not path.exists():
        raise ConfigError(f"Configuration introuvable ({path}) : lancez d'abord « velo init ».")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"Configuration illisible ({path}) : {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"Configuration invalide ({path}) : YAML incorrect ({exc}).") from exc
    return parse_config(raw)

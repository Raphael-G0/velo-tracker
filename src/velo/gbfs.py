"""Lecture des flux GBFS : seul module qui connaît ce format.

Le reste de l'outil manipule uniquement ``Station``, ``StationStatus`` et ``Snapshot``.
Les versions 2.x et 3.0 du standard sont toutes deux comprises (champs ``num_bikes_available``
ou ``num_vehicles_available``, noms de stations en texte ou en liste localisée, dates en
secondes Unix ou en RFC 3339).
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import requests

from velo.errors import DataError, NetworkError, VeloError
from velo.models import Snapshot, Station, StationStatus

logger = logging.getLogger(__name__)

STATIC_FEEDS = ("system_information", "station_information", "vehicle_types")
REQUIRED_STATIC_FEEDS = ("system_information", "station_information")
PREFERRED_LANGUAGES = ("fr", "en")


# --------------------------------------------------------------------------- conversions
def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "false", "1", "0"):
        return value.strip().lower() in ("true", "1")
    raise TypeError(f"booléen attendu, reçu {value!r}")


def _as_count(value: Any) -> int:
    """Entier positif ou nul (nombre de vélos ou de places)."""
    if isinstance(value, bool):
        raise TypeError("entier attendu")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value)
    if not isinstance(value, int) or value < 0:
        raise TypeError(f"entier positif attendu, reçu {value!r}")
    return value


def _as_text(value: Any) -> str:
    """Texte simple (GBFS 2.x) ou liste de textes localisés (GBFS 3.0)."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, list) and value:
        first = value[0]
        if isinstance(first, dict) and isinstance(first.get("text"), str) and first["text"]:
            return first["text"].strip()
    raise TypeError(f"texte attendu, reçu {value!r}")


def _as_time(value: Any) -> datetime:
    """Date en secondes Unix (2.x) ou en RFC 3339 (3.0), convertie en heure locale."""
    if isinstance(value, bool):
        raise TypeError("date attendue")
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value)
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, tz=UTC).astimezone()
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.strip())
        return parsed.astimezone()
    raise TypeError(f"date attendue, reçu {value!r}")


def _data(raw: Any, feed: str) -> dict[str, Any]:
    if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
        raise DataError(f"Flux {feed} invalide : champ « data » absent.")
    return raw["data"]


# --------------------------------------------------------------------------- analyse
def parse_feed_index(index: Any) -> dict[str, str]:
    """Extrait ``{nom du flux: url}`` de ``gbfs.json`` (versions 2.x et 3.0)."""
    data = _data(index, "gbfs")
    feeds: Any
    if isinstance(data.get("feeds"), list):  # GBFS 3.0
        feeds = data["feeds"]
    else:  # GBFS 2.x : un bloc par langue
        languages = [lang for lang in PREFERRED_LANGUAGES if lang in data]
        languages += [lang for lang in data if lang not in languages]
        feeds = None
        for lang in languages:
            block = data[lang]
            if isinstance(block, dict) and isinstance(block.get("feeds"), list):
                feeds = block["feeds"]
                break
    if feeds is None:
        raise DataError("Flux gbfs invalide : liste des flux introuvable.")

    urls: dict[str, str] = {}
    for feed in feeds:
        if isinstance(feed, dict) and isinstance(feed.get("name"), str):
            url = feed.get("url")
            if isinstance(url, str) and url.startswith(("http://", "https://")):
                urls[feed["name"]] = url
    return urls


def parse_stations(raw: Any, warn: bool = True) -> list[Station]:
    """Valide ``station_information`` et retourne les stations (lignes invalides ignorées).

    ``warn=False`` évite de répéter l'avertissement quand on relit un fichier déjà validé.
    """
    items = _data(raw, "station_information").get("stations")
    if not isinstance(items, list):
        raise DataError("Flux station_information invalide : liste « stations » absente.")
    stations: list[Station] = []
    skipped = 0
    for item in items:
        try:
            lat, lon, capacity = item.get("lat"), item.get("lon"), item.get("capacity")
            stations.append(
                Station(
                    station_id=str(item["station_id"]),
                    name=_as_text(item["name"]),
                    lat=float(lat) if lat is not None else None,
                    lon=float(lon) if lon is not None else None,
                    capacity=_as_count(capacity) if capacity is not None else None,
                )
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            skipped += 1
    if skipped and warn:
        logger.warning("station_information : %d station(s) invalide(s) ignorée(s).", skipped)
    return stations


def parse_snapshot(raw: Any) -> Snapshot:
    """Valide ``station_status`` et retourne le relevé (lignes invalides ignorées)."""
    items = _data(raw, "station_status").get("stations")
    if not isinstance(items, list):
        raise DataError("Flux station_status invalide : liste « stations » absente.")
    try:
        timestamp = _as_time(raw.get("last_updated"))
    except (ValueError, TypeError, OverflowError, OSError):
        raise DataError(
            "Flux station_status invalide : « last_updated » absent ou illisible."
        ) from None

    statuses: list[StationStatus] = []
    skipped = 0
    for item in items:
        try:
            bikes_value = item.get("num_bikes_available", item.get("num_vehicles_available"))
            last_reported = item.get("last_reported")
            statuses.append(
                StationStatus(
                    station_id=str(item["station_id"]),
                    bikes=_as_count(bikes_value),
                    docks=_as_count(item.get("num_docks_available")),
                    is_installed=_as_bool(item.get("is_installed", True)),
                    is_renting=_as_bool(item.get("is_renting", True)),
                    is_returning=_as_bool(item.get("is_returning", True)),
                    last_reported=_as_time(last_reported) if last_reported else None,
                )
            )
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError):
            skipped += 1
    if skipped:
        logger.warning("station_status : %d station(s) invalide(s) ignorée(s).", skipped)
    if items and not statuses:
        raise DataError("Flux station_status invalide : aucune station exploitable.")
    return Snapshot(timestamp=timestamp, statuses=tuple(statuses))


# --------------------------------------------------------------------------- téléchargement
class GbfsClient:
    """Télécharge les flux d'un réseau à partir de l'URL de son ``gbfs.json``."""

    def __init__(
        self, gbfs_url: str, session: requests.Session | None = None, timeout: float = 15.0
    ) -> None:
        self.gbfs_url = gbfs_url
        self._session = session or requests.Session()
        self._timeout = timeout
        self._feeds: dict[str, str] | None = None

    def _get_json(self, url: str) -> dict[str, Any]:
        logger.debug("GET %s", url)
        try:
            response = self._session.get(url, timeout=self._timeout)
            response.raise_for_status()
        except requests.RequestException as exc:
            raise NetworkError(f"Réseau indisponible ({url}) : {exc}") from exc
        try:
            payload = response.json()
        except ValueError:
            raise DataError(f"Réponse invalide (JSON attendu) : {url}") from None
        if not isinstance(payload, dict):
            raise DataError(f"Réponse invalide (objet JSON attendu) : {url}")
        return payload

    def feed_urls(self, refresh: bool = False) -> dict[str, str]:
        """Découvre les URLs des flux à partir de ``gbfs.json`` (mises en cache)."""
        if self._feeds is None or refresh:
            self._feeds = parse_feed_index(self._get_json(self.gbfs_url))
        return self._feeds

    def download_static(self) -> dict[str, dict[str, Any]]:
        """Télécharge et valide les flux qui changent rarement."""
        urls = self.feed_urls(refresh=True)
        files: dict[str, dict[str, Any]] = {}
        for name in STATIC_FEEDS:
            url = urls.get(name)
            if url is None:
                if name in REQUIRED_STATIC_FEEDS:
                    raise DataError(f"Le flux {name} est absent de {self.gbfs_url}.")
                logger.warning("Le flux %s n'est pas proposé par ce réseau (ignoré).", name)
                continue
            raw = self._get_json(url)
            if name == "station_information":
                parse_stations(raw)
            else:
                _data(raw, name)
            files[name] = raw
        return files

    def fetch_snapshot(self) -> Snapshot:
        """Télécharge l'état actuel de toutes les stations."""
        url = self.feed_urls().get("station_status")
        if url is None:
            self._feeds = None
            raise DataError(f"Le flux station_status est absent de {self.gbfs_url}.")
        try:
            return parse_snapshot(self._get_json(url))
        except VeloError:
            self._feeds = None  # les URLs seront redécouvertes au prochain essai
            raise

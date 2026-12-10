"""Stockage sur disque : fichiers du réseau, historique CSV et favoris."""

from __future__ import annotations

import csv
import functools
import json
import logging
import re
import unicodedata
from collections.abc import Container, Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from velo.errors import DataError, VeloError
from velo.gbfs import REQUIRED_STATIC_FEEDS, STATIC_FEEDS, parse_stations
from velo.models import Reading, Snapshot, Station, StationStatus

logger = logging.getLogger(__name__)

CSV_COLUMNS = (
    "timestamp",
    "station_id",
    "bikes",
    "docks",
    "is_installed",
    "is_renting",
    "is_returning",
    "last_reported",
)
MAX_FAVORITES = 10
_HISTORY_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})\.csv$")


def slugify(name: str) -> str:
    """Nom de dossier d'un réseau : « V'Lille » devient « vlille »."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", ascii_name.lower()) or "reseau"


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


def _parse_bool(text: str) -> bool:
    lowered = text.strip().lower()
    if lowered not in ("true", "false"):
        raise ValueError(f"booléen attendu, reçu {text!r}")
    return lowered == "true"


# Une même date revient sur chaque ligne d'un relevé (une par station) : on la lit une fois.
@functools.lru_cache(maxsize=4096)
def _parse_timestamp(text: str) -> datetime:
    parsed = datetime.fromisoformat(text.strip())
    # On garde le décalage écrit dans le fichier (l'heure locale du relevé) ;
    # une date sans décalage est supposée être à l'heure locale de la machine.
    return parsed if parsed.tzinfo is not None else parsed.astimezone()


class NetworkStore:
    """Dossier d'un réseau : fichiers rarement modifiés, historique et favoris."""

    def __init__(self, data_folder: Path, network_name: str) -> None:
        self.folder = data_folder / slugify(network_name)
        self.history_dir = self.folder / "history"

    def ensure_folders(self) -> None:
        """Crée le dossier du réseau et celui de l'historique s'ils n'existent pas."""
        self.history_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ fichiers rarement modifiés
    def static_path(self, name: str) -> Path:
        """Chemin d'un des fichiers qui changent rarement (``station_information``...)."""
        return self.folder / f"{name}.json"

    def save_static(self, files: dict[str, dict[str, Any]]) -> None:
        """Enregistre les fichiers JSON (écriture complète d'abord, puis remplacement)."""
        self.ensure_folders()
        temporary: list[tuple[Path, Path]] = []
        try:
            for name, content in files.items():
                target = self.static_path(name)
                tmp = target.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
                temporary.append((tmp, target))
            for tmp, target in temporary:
                tmp.replace(target)
        except OSError as exc:
            raise DataError(f"Impossible d'écrire les fichiers du réseau : {exc}") from exc

    def load_static(self, name: str) -> dict[str, Any]:
        """Relit un fichier qui change rarement ; erreur claire s'il manque."""
        path = self.static_path(name)
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise DataError(
                f"Fichier {path.name} absent ou illisible : lancez « velo refresh » "
                f"(ou « velo init »)."
            ) from exc
        if not isinstance(content, dict):
            raise DataError(f"Fichier {path.name} invalide : lancez « velo refresh ».")
        return content

    def static_age(self, now: datetime) -> timedelta | None:
        """Âge du plus ancien fichier rarement modifié (``None`` s'il en manque)."""
        ages: list[timedelta] = []
        for name in REQUIRED_STATIC_FEEDS:
            path = self.static_path(name)
            if not path.exists():
                return None
            modified = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
            ages.append(now - modified)
        for name in STATIC_FEEDS:
            if name not in REQUIRED_STATIC_FEEDS and self.static_path(name).exists():
                modified = datetime.fromtimestamp(self.static_path(name).stat().st_mtime)
                ages.append(now - modified.astimezone())
        return max(ages)

    def load_stations(self) -> dict[str, Station]:
        """Stations du réseau, indexées par identifiant."""
        stations = parse_stations(self.load_static("station_information"), warn=False)
        return {station.station_id: station for station in stations}

    # ------------------------------------------------------------ favoris
    @property
    def favorites_path(self) -> Path:
        """Fichier des favoris (géré par l'outil, distinct de config.yaml)."""
        return self.folder / "favorites.json"

    def load_favorites(self) -> list[str]:
        """Identifiants des stations favorites, dans l'ordre d'ajout."""
        path = self.favorites_path
        if not path.exists():
            return []
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(content, list):
                raise TypeError("liste attendue")
            return [str(item) for item in content]
        except (OSError, ValueError, TypeError) as exc:
            raise VeloError(
                f"Fichier des favoris illisible ({path}) : {exc}. Corrigez-le ou supprimez-le."
            ) from exc

    def save_favorites(self, favorites: list[str]) -> None:
        """Enregistre la liste des favoris (fichier complet écrit, puis remplacement)."""
        self.ensure_folders()
        tmp = self.favorites_path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(favorites, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.favorites_path)
        except OSError as exc:
            raise VeloError(f"Impossible d'écrire les favoris : {exc}") from exc

    def add_favorite(self, station_id: str, known: Container[str]) -> list[str]:
        """Ajoute une station connue aux favoris (terminal et carte web) ; retourne la liste."""
        favorites = self.load_favorites()
        if station_id not in known:
            raise VeloError(
                f"Identifiant inconnu : {station_id} "
                "(cherchez-le avec « velo station search <texte> »)."
            )
        if station_id in favorites:
            raise VeloError(f"La station {station_id} est déjà dans les favoris.")
        if len(favorites) >= MAX_FAVORITES:
            raise VeloError(
                f"Les favoris sont pleins ({MAX_FAVORITES} au maximum) : retirez-en un "
                "avec « velo favorites remove <id> »."
            )
        favorites.append(station_id)
        self.save_favorites(favorites)
        return favorites

    def remove_favorite(self, station_id: str) -> list[str]:
        """Retire une station des favoris ; retourne la liste."""
        favorites = self.load_favorites()
        if station_id not in favorites:
            raise VeloError(f"La station {station_id} n'est pas dans les favoris.")
        favorites.remove(station_id)
        self.save_favorites(favorites)
        return favorites

    # ------------------------------------------------------------ historique
    def history_files(self) -> list[tuple[date, Path]]:
        """Fichiers CSV de l'historique, triés par date."""
        if not self.history_dir.is_dir():
            return []
        found: list[tuple[date, Path]] = []
        for path in self.history_dir.iterdir():
            match = _HISTORY_NAME.match(path.name)
            if match:
                try:
                    found.append((date.fromisoformat(match.group(1)), path))
                except ValueError:
                    continue
        return sorted(found)

    def append_snapshot(self, snapshot: Snapshot) -> Path:
        """Ajoute un relevé au fichier CSV du jour de ce relevé."""
        self.ensure_folders()
        path = self.history_dir / f"{snapshot.timestamp.date().isoformat()}.csv"
        is_new = not path.exists() or path.stat().st_size == 0
        timestamp = snapshot.timestamp.isoformat(timespec="seconds")
        try:
            with path.open("a", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle, lineterminator="\n")
                if is_new:
                    writer.writerow(CSV_COLUMNS)
                for status in snapshot.statuses:
                    reported = status.last_reported
                    writer.writerow(
                        [
                            timestamp,
                            status.station_id,
                            status.bikes,
                            status.docks,
                            _bool_text(status.is_installed),
                            _bool_text(status.is_renting),
                            _bool_text(status.is_returning),
                            reported.isoformat(timespec="seconds") if reported else "",
                        ]
                    )
        except OSError as exc:
            raise DataError(f"Impossible d'écrire dans {path} : {exc}") from exc
        return path

    @staticmethod
    def _open_rows(path: Path) -> Iterator[list[str]]:
        with path.open("r", encoding="utf-8", newline="") as handle:
            yield from csv.reader(handle)

    def _file_timestamps(self, path: Path) -> list[datetime]:
        """Dates des relevés d'un fichier (on ne lit la date que lorsqu'elle change)."""
        stamps: list[datetime] = []
        previous = None
        index = 0
        try:
            for number, row in enumerate(self._open_rows(path)):
                if number == 0:
                    if "timestamp" not in row:
                        logger.warning("%s : en-tête CSV invalide, fichier ignoré.", path.name)
                        return []
                    index = row.index("timestamp")
                    continue
                if len(row) <= index or row[index] == previous:
                    continue
                previous = row[index]
                try:
                    stamps.append(_parse_timestamp(row[index]))
                except ValueError:
                    logger.warning("%s : date invalide ignorée (%r).", path.name, row[index])
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            logger.warning("Fichier d'historique illisible (%s) : %s", path.name, exc)
        return stamps

    def read_timestamps(self) -> list[datetime]:
        """Dates de tous les relevés enregistrés, triées et sans doublon."""
        stamps: set[datetime] = set()
        for _, path in self.history_files():
            stamps.update(self._file_timestamps(path))
        return sorted(stamps)

    def last_timestamp(self) -> datetime | None:
        """Date du dernier relevé enregistré."""
        for _, path in reversed(self.history_files()):
            stamps = self._file_timestamps(path)
            if stamps:
                return max(stamps)
        return None

    def iter_readings(
        self, start: datetime | None = None, end: datetime | None = None
    ) -> Iterator[Reading]:
        """Lit les lignes de l'historique entre ``start`` et ``end`` (inclus)."""
        for file_date, path in self.history_files():
            if start is not None and file_date < start.date():
                continue
            if end is not None and file_date > end.date():
                continue
            yield from self._iter_file(path, start, end)

    def _iter_file(
        self, path: Path, start: datetime | None, end: datetime | None
    ) -> Iterator[Reading]:
        invalid = 0
        index: dict[str, int] = {}
        try:
            for number, row in enumerate(self._open_rows(path)):
                if number == 0:
                    index = {name: position for position, name in enumerate(row)}
                    missing = [c for c in CSV_COLUMNS[:7] if c not in index]
                    if missing:
                        logger.warning(
                            "%s : colonnes manquantes (%s), fichier ignoré.",
                            path.name,
                            ", ".join(missing),
                        )
                        return
                    continue
                try:
                    reading = self._parse_row(row, index)
                except (ValueError, IndexError):
                    invalid += 1
                    continue
                if start is not None and reading.timestamp < start:
                    continue
                if end is not None and reading.timestamp > end:
                    continue
                yield reading
        except (OSError, UnicodeDecodeError, csv.Error) as exc:
            logger.warning("Fichier d'historique illisible (%s) : %s", path.name, exc)
        if invalid:
            logger.warning("%s : %d ligne(s) invalide(s) ignorée(s).", path.name, invalid)

    @staticmethod
    def _parse_row(row: list[str], index: dict[str, int]) -> Reading:
        def cell(name: str) -> str:
            """Valeur de la colonne ``name`` dans la ligne."""
            return row[index[name]]

        bikes, docks = int(cell("bikes")), int(cell("docks"))
        if bikes < 0 or docks < 0:
            raise ValueError("valeur négative")
        station_id = cell("station_id").strip()
        if not station_id:
            raise ValueError("station_id vide")
        reported_text = row[index["last_reported"]].strip() if "last_reported" in index else ""
        status = StationStatus(
            station_id=station_id,
            bikes=bikes,
            docks=docks,
            is_installed=_parse_bool(cell("is_installed")),
            is_renting=_parse_bool(cell("is_renting")),
            is_returning=_parse_bool(cell("is_returning")),
            last_reported=_parse_timestamp(reported_text) if reported_text else None,
        )
        return Reading(timestamp=_parse_timestamp(cell("timestamp")), status=status)

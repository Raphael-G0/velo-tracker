"""Analyse de l'historique : sélection des relevés, métriques, regroupement.

Définitions des métriques (justifiées dans le README) :

- ``avg_bikes`` / ``avg_docks`` : moyenne, par station et par relevé, du nombre de vélos /
  de places libres (toutes les lignes de la sélection comptent) ;
- ``empty_rate`` / ``full_rate`` : proportion des lignes où la station est vide / pleine,
  parmi les lignes où la station est en service.

Les interruptions de la collecte ne sont jamais comblées : on n'utilise que les relevés
réellement enregistrés.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Any

from velo.analysis import id_sort_key
from velo.errors import NoDataError, VeloError
from velo.models import Reading
from velo.periods import Period, find_period
from velo.storage import NetworkStore

METRICS = ("avg_bikes", "avg_docks", "empty_rate", "full_rate")
GROUPS = ("station", "hour", "weekday", "day")
RATE_METRICS = ("empty_rate", "full_rate")


@dataclass(frozen=True)
class Selection:
    """Critères de sélection des relevés (tous optionnels)."""

    day: date | None = None
    start: datetime | None = None
    end: datetime | None = None
    periods: tuple[int, ...] = ()
    days: frozenset[int] | None = None
    hours: tuple[int, int] | None = None
    station_id: str | None = None


@dataclass
class QueryRow:
    """Résultat pour un groupe : valeur de chaque métrique et nombre de relevés."""

    key: Any
    values: dict[str, float | None]
    snapshots: int


@dataclass
class QueryResult:
    """Résultat complet d'une requête, prêt à être affiché."""

    metrics: tuple[str, ...]
    by: str | None
    rows: list[QueryRow]
    snapshots: int
    periods_used: list[int]
    interrupted: bool = False
    station_id: str | None = None


@dataclass
class _Accumulator:
    lines: int = 0
    bikes: int = 0
    docks: int = 0
    in_service: int = 0
    empty: int = 0
    full: int = 0
    timestamps: set[datetime] = field(default_factory=set)

    def add(self, reading: Reading) -> None:
        """Ajoute une ligne de l'historique au groupe."""
        status = reading.status
        self.lines += 1
        self.bikes += status.bikes
        self.docks += status.docks
        self.timestamps.add(reading.timestamp)
        if status.in_service:
            self.in_service += 1
            self.empty += status.bikes == 0
            self.full += status.docks == 0

    def metric(self, name: str) -> float | None:
        """Valeur d'une métrique (``None`` si elle n'est pas définie sur ce groupe)."""
        if name == "avg_bikes":
            return self.bikes / self.lines
        if name == "avg_docks":
            return self.docks / self.lines
        if not self.in_service:
            return None
        return (self.empty if name == "empty_rate" else self.full) / self.in_service


def _bounds(selection: Selection, periods: list[Period]) -> tuple[datetime | None, datetime | None]:
    """Bornes de lecture de l'historique (pour ne lire que les fichiers utiles)."""
    if selection.periods:
        known = {period.number: period for period in periods}
        unknown = [str(n) for n in selection.periods if n not in known]
        if unknown:
            raise VeloError(
                f"Période inconnue : {', '.join(unknown)} "
                f"(consultez « velo history », {len(periods)} période(s) disponible(s))."
            )
        chosen = [known[n] for n in selection.periods]
        return min(p.start for p in chosen), max(p.end for p in chosen)
    if selection.day is not None:
        return (
            datetime.combine(selection.day, time.min).astimezone(),
            datetime.combine(selection.day, time.max).astimezone(),
        )
    return selection.start, selection.end


def _group_key(by: str | None, reading: Reading) -> Any:
    if by == "station":
        return reading.status.station_id
    if by == "hour":
        return reading.timestamp.hour
    if by == "weekday":
        return reading.timestamp.weekday()
    if by == "day":
        return reading.timestamp.date()
    return "all"


def _sort_desc(rows: list[QueryRow], metric: str) -> list[QueryRow]:
    """Tri décroissant sur une métrique (les valeurs absentes en dernier)."""
    present = [row for row in rows if row.values[metric] is not None]
    absent = [row for row in rows if row.values[metric] is None]
    present.sort(key=lambda row: row.values[metric], reverse=True)  # type: ignore[arg-type,return-value]
    return present + absent


def run_query(
    store: NetworkStore,
    periods: list[Period],
    selection: Selection,
    metrics: tuple[str, ...],
    by: str | None = None,
    top: int | None = None,
) -> QueryResult:
    """Exécute une requête sur l'historique enregistré."""
    start, end = _bounds(selection, periods)
    allowed = set(selection.periods)
    period_cache: dict[datetime, int | None] = {}

    def period_number(moment: datetime) -> int | None:
        """Numéro de la période d'un relevé (mis en cache)."""
        if moment not in period_cache:
            found = find_period(periods, moment)
            period_cache[moment] = found.number if found else None
        return period_cache[moment]

    checks: list[Callable[[Reading], bool]] = []
    if allowed:
        checks.append(lambda r: period_number(r.timestamp) in allowed)
    if selection.days is not None:
        days = selection.days
        checks.append(lambda r: r.timestamp.weekday() in days)
    if selection.hours is not None:
        first, last = selection.hours
        checks.append(lambda r: first <= r.timestamp.hour < last)
    if selection.station_id is not None:
        wanted = selection.station_id
        checks.append(lambda r: r.status.station_id == wanted)

    groups: dict[Any, _Accumulator] = {}
    all_timestamps: set[datetime] = set()
    for reading in store.iter_readings(start, end):
        if not all(check(reading) for check in checks):
            continue
        groups.setdefault(_group_key(by, reading), _Accumulator()).add(reading)
        all_timestamps.add(reading.timestamp)

    if not groups:
        raise NoDataError("Aucune donnée enregistrée pour la sélection demandée.")

    rows = [
        QueryRow(
            key=key,
            values={name: acc.metric(name) for name in metrics},
            snapshots=len(acc.timestamps),
        )
        for key, acc in groups.items()
    ]
    if by == "station":  # identifiants dans l'ordre naturel, puis meilleure valeur d'abord
        rows.sort(key=lambda row: id_sort_key(row.key))
        rows = _sort_desc(rows, metrics[0])
    elif by is not None:
        rows.sort(key=lambda row: row.key)
    if top is not None:
        rows = _sort_desc(rows, metrics[0])[:top]

    used = sorted({n for n in map(period_number, all_timestamps) if n is not None})
    return QueryResult(
        metrics=metrics,
        by=by,
        rows=rows,
        snapshots=len(all_timestamps),
        periods_used=used,
        interrupted=len(used) > 1,
        station_id=selection.station_id,
    )

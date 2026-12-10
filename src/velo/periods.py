"""Découpage de l'historique en périodes (suites de relevés sans interruption)."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

# Deux relevés consécutifs appartiennent à la même période si leur écart est
# inférieur ou égal à 3 fois l'intervalle de collecte configuré.
GAP_FACTOR = 3


@dataclass(frozen=True)
class Period:
    """Suite de relevés consécutifs, numérotée à partir de 1."""

    number: int
    start: datetime
    end: datetime
    snapshots: int

    @property
    def duration(self) -> timedelta:
        """Temps écoulé entre le premier et le dernier relevé."""
        return self.end - self.start


def max_gap(interval_seconds: int) -> timedelta:
    """Écart maximal toléré entre deux relevés d'une même période."""
    return timedelta(seconds=GAP_FACTOR * interval_seconds)


def detect_periods(timestamps: Iterable[datetime], gap: timedelta) -> list[Period]:
    """Regroupe des dates de relevés en périodes, de la plus ancienne à la plus récente."""
    ordered = sorted(set(timestamps))
    periods: list[Period] = []
    if not ordered:
        return periods
    start = previous = ordered[0]
    count = 1
    for moment in ordered[1:]:
        if moment - previous <= gap:
            count += 1
        else:
            periods.append(Period(len(periods) + 1, start, previous, count))
            start, count = moment, 1
        previous = moment
    periods.append(Period(len(periods) + 1, start, previous, count))
    return periods


def find_period(periods: list[Period], moment: datetime) -> Period | None:
    """Période contenant ``moment`` (ou ``None`` s'il n'en existe aucune)."""
    index = bisect_right([period.start for period in periods], moment) - 1
    if index >= 0 and periods[index].start <= moment <= periods[index].end:
        return periods[index]
    return None

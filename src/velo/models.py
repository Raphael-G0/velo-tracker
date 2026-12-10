"""Objets manipulés par l'outil, indépendants du format GBFS."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Station:
    """Description (rarement modifiée) d'une station."""

    station_id: str
    name: str
    lat: float | None = None
    lon: float | None = None
    capacity: int | None = None


@dataclass(frozen=True)
class StationStatus:
    """État (changeant en permanence) d'une station."""

    station_id: str
    bikes: int
    docks: int
    is_installed: bool
    is_renting: bool
    is_returning: bool
    last_reported: datetime | None = None

    @property
    def in_service(self) -> bool:
        """Une station est en service si on peut y emprunter ET y rendre un vélo."""
        return self.is_installed and self.is_renting and self.is_returning


@dataclass(frozen=True)
class Snapshot:
    """Relevé : état de toutes les stations à un instant (``last_updated``)."""

    timestamp: datetime
    statuses: tuple[StationStatus, ...]


@dataclass(frozen=True)
class Reading:
    """Ligne de l'historique : l'état d'une station lors d'un relevé."""

    timestamp: datetime
    status: StationStatus

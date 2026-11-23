"""Calculs sur l'état en temps réel : résumé, alertes, étiquettes, recherche.

Aucun affichage ici : le module ``display`` met en forme ces résultats.

Définitions (justifiées dans le README) :

- *hors service* : la station ne permet pas à la fois d'emprunter et de rendre un vélo
  (``is_installed``, ``is_renting`` ou ``is_returning`` faux) ;
- *vide* : en service et 0 vélo ; *presque vide* : en service et au plus ``low_bikes`` vélos ;
- *pleine* : en service et 0 place ; *presque pleine* : en service et au plus ``low_docks`` places.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field

from velo.errors import VeloError
from velo.models import Station, StationStatus


def id_sort_key(station_id: str) -> tuple[int, int, str]:
    """Tri naturel des identifiants : les numéros dans l'ordre numérique, puis le reste."""
    if station_id.isdigit():
        return (0, int(station_id), "")
    return (1, 0, station_id)


@dataclass(frozen=True)
class Summary:
    """Résumé de l'état du réseau."""

    total: int
    in_service: int
    out_of_service: int
    empty: int
    full: int
    bikes: int
    docks: int

    @property
    def fill_rate(self) -> float | None:
        """Vélos / (vélos + places libres) sur les stations en service."""
        capacity = self.bikes + self.docks
        return self.bikes / capacity if capacity else None


def summarize(statuses: Iterable[StationStatus]) -> Summary:
    """Calcule le résumé du réseau (vélos et places : stations en service uniquement)."""
    total = in_service = empty = full = bikes = docks = 0
    for status in statuses:
        total += 1
        if not status.in_service:
            continue
        in_service += 1
        bikes += status.bikes
        docks += status.docks
        empty += status.bikes == 0
        full += status.docks == 0
    return Summary(total, in_service, total - in_service, empty, full, bikes, docks)


@dataclass
class Alerts:
    """Stations à signaler, classées par type (une station n'apparaît que dans un type
    « hors service » ; sinon elle peut être à la fois presque vide et presque pleine
    si les seuils sont grands par rapport à sa capacité)."""

    out_of_service: list[StationStatus] = field(default_factory=list)
    empty: list[StationStatus] = field(default_factory=list)
    full: list[StationStatus] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.out_of_service or self.empty or self.full)


def compute_alerts(
    statuses: Iterable[StationStatus], low_bikes: int, low_docks: int
) -> Alerts:
    """Classe les stations : hors service, vides ou presque, pleines ou presque."""
    alerts = Alerts()
    for status in statuses:
        if not status.in_service:
            alerts.out_of_service.append(status)
            continue
        if status.bikes <= low_bikes:
            alerts.empty.append(status)
        if status.docks <= low_docks:
            alerts.full.append(status)
    alerts.out_of_service.sort(key=lambda s: id_sort_key(s.station_id))
    alerts.empty.sort(key=lambda s: (s.bikes, id_sort_key(s.station_id)))
    alerts.full.sort(key=lambda s: (s.docks, id_sort_key(s.station_id)))
    return alerts


def station_label(status: StationStatus, low_bikes: int, low_docks: int) -> str:
    """Étiquette courte d'une station : « vide », « presque pleine », etc."""
    if not status.in_service:
        return "hors service"
    if status.bikes == 0:
        return "vide"
    if status.docks == 0:
        return "pleine"
    if status.bikes <= low_bikes:
        return "presque vide"
    if status.docks <= low_docks:
        return "presque pleine"
    return ""


def normalize_text(text: str) -> str:
    """Minuscules sans accents : « Solférino » devient « solferino »."""
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(char for char in decomposed if not unicodedata.combining(char))
    return stripped.casefold()


def search_stations(stations: Iterable[Station], text: str) -> list[Station]:
    """Stations dont le nom correspond à l'expression régulière ``text``.

    La recherche ignore la casse et les accents, et porte sur une partie du nom
    (``re.search``). Le texte est interprété comme une expression régulière.
    """
    try:
        pattern = re.compile(normalize_text(text))
    except re.error as exc:
        raise VeloError(f"Expression régulière invalide : {text!r} ({exc}).") from None
    found = [s for s in stations if pattern.search(normalize_text(s.name))]
    return sorted(found, key=lambda s: id_sort_key(s.station_id))
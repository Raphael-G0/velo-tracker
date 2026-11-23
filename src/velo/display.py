"""Mise en forme (Rich) des résultats. Aucun calcul métier ici : seulement de l'affichage."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from rich.console import Console, Group, RenderableType
from rich.table import Table
from rich.text import Text

from velo.analysis import Alerts, Summary, station_label
from velo.models import Station, StationStatus
from velo.parsing import DAY_NAMES
from velo.periods import Period
from velo.query import QueryResult

console = Console()


@dataclass(frozen=True)
class FavoriteEntry:
    """Une ligne de la table des favoris (``status`` vaut ``None`` si la station est absente)."""

    station_id: str
    name: str
    status: StationStatus | None


def format_dt(moment: datetime) -> str:
    """16/11/2026 à 12:05"""
    return moment.strftime("%d/%m/%Y à %H:%M")


def format_duration(duration: timedelta) -> str:
    """3 h 00"""
    minutes = int(duration.total_seconds() // 60)
    return f"{minutes // 60} h {minutes % 60:02d}"


def format_decimal(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def format_percent(value: float | None) -> str:
    return "n/d" if value is None else f"{round(value * 100)} %"


def _table(*columns: tuple[str, str]) -> Table:
    """Table sans bordure : (titre, justification) pour chaque colonne."""
    table = Table(box=None, pad_edge=False, header_style="bold", show_edge=False)
    for title, justify in columns:
        table.add_column(title, justify=justify)  # type: ignore[arg-type]
    return table


def render_status(network: str, when: datetime, summary: Summary) -> RenderableType:
    """Résumé de l'état du réseau (commande ``status`` et tableau de bord)."""
    title = Text(f"{network} - données du {format_dt(when)}", style="bold")
    grid = Table.grid(padding=(0, 4))
    for _ in range(3):
        grid.add_column()
    rate = format_percent(summary.fill_rate)
    grid.add_row(
        "Stations",
        f"en service {summary.in_service} / {summary.total}",
        f"hors service {summary.out_of_service}",
    )
    grid.add_row("", f"vides {summary.empty}", f"pleines {summary.full}")
    grid.add_row("Vélos", f"disponibles {summary.bikes}", f"places libres {summary.docks}")
    grid.add_row("", f"taux de remplissage {rate}", "")
    return Group(title, Text(""), grid)


def render_stations(stations: Iterable[Station]) -> Table:
    table = _table(("ID", "left"), ("Station", "left"))
    for station in stations:
        table.add_row(Text(station.station_id), Text(station.name))
    return table


def _with_delta(value: int, previous: int | None) -> str:
    if previous is None or previous == value:
        return str(value)
    return f"{value} ({value - previous:+d})"


def render_favorites(
    entries: Iterable[FavoriteEntry],
    low_bikes: int,
    low_docks: int,
    previous: Mapping[str, StationStatus] | None = None,
) -> Table:
    """Favoris avec leur état ; ``previous`` ajoute l'évolution depuis la dernière mise à jour."""
    table = _table(("ID", "left"), ("Station", "left"), ("Vélos", "right"),
                   ("Places", "right"), ("", "left"))
    for entry in entries:
        status = entry.status
        if status is None:
            table.add_row(Text(entry.station_id), Text(entry.name), "-", "-", "absente du flux")
            continue
        before = previous.get(entry.station_id) if previous else None
        table.add_row(
            Text(entry.station_id),
            Text(entry.name),
            _with_delta(status.bikes, before.bikes if before else None),
            _with_delta(status.docks, before.docks if before else None),
            station_label(status, low_bikes, low_docks),
        )
    return table


def _station_names(statuses: Iterable[StationStatus], names: Mapping[str, str]) -> list[str]:
    return [f"{status.station_id} {names.get(status.station_id, '?')}" for status in statuses]


def render_alerts(
    network: str, when: datetime, alerts: Alerts, names: Mapping[str, str]
) -> RenderableType:
    """Alertes classées par type (commande ``alerts`` et tableau de bord)."""
    title = Text(f"{network} - alertes du {format_dt(when)}", style="bold")
    if not alerts:
        return Group(title, Text("Aucune alerte : toutes les stations sont en situation normale."))
    grid = Table.grid(padding=(0, 3))
    grid.add_column(no_wrap=True)
    grid.add_column()
    if alerts.out_of_service:
        listing = ", ".join(_station_names(alerts.out_of_service, names))
        grid.add_row(f"Hors service ({len(alerts.out_of_service)})", Text(listing))
    if alerts.empty:
        listing = ", ".join(
            f"{label} ({status.bikes})"
            for label, status in zip(_station_names(alerts.empty, names), alerts.empty)
        )
        grid.add_row(f"Vide ou presque ({len(alerts.empty)})", Text(listing))
    if alerts.full:
        listing = ", ".join(
            f"{label} ({status.docks} {'place' if status.docks <= 1 else 'places'})"
            for label, status in zip(_station_names(alerts.full, names), alerts.full)
        )
        grid.add_row(f"Pleine ou presque ({len(alerts.full)})", Text(listing))
    return Group(title, grid)


def render_history(network: str, periods: list[Period]) -> RenderableType:
    total = sum(period.snapshots for period in periods)
    plural = "s" if len(periods) > 1 else ""
    title = Text(f"Historique {network} : {len(periods)} période{plural}, {total} relevés")
    table = _table(("#", "right"), ("Début", "left"), ("Fin", "left"),
                   ("Durée", "right"), ("Relevés", "right"))
    for period in periods:
        table.add_row(
            str(period.number),
            period.start.strftime("%d/%m/%Y %H:%M"),
            period.end.strftime("%d/%m/%Y %H:%M"),
            format_duration(period.duration),
            str(period.snapshots),
        )
    return Group(title, Text(""), table)


_GROUP_TITLES = {
    "station": "Station",
    "hour": "Heure",
    "weekday": "Jour",
    "day": "Date",
    None: "Réseau",
}


def _group_label(by: str | None, key: object, names: Mapping[str, str]) -> str:
    if by == "station":
        return f"{key} {names.get(str(key), '(station inconnue)')}"
    if by == "hour":
        return f"{key:02d} h"
    if by == "weekday":
        return DAY_NAMES[int(key)]  # type: ignore[call-overload]
    if by == "day" and isinstance(key, date):
        return key.strftime("%d/%m/%Y")
    return "toutes les stations"


def render_query(result: QueryResult, names: Mapping[str, str]) -> RenderableType:
    """Résultat d'une requête sur l'historique."""
    numbers = ", ".join(str(n) for n in result.periods_used)
    plural = "s" if len(result.periods_used) > 1 else ""
    lines: list[RenderableType] = [
        Text(f"Données : période{plural} {numbers} - {result.snapshots} relevés")
    ]
    if result.interrupted:
        lines.append(Text("Avertissement : la sélection comporte des interruptions.",
                          style="yellow"))
    lines.append(Text(""))

    columns = [(_GROUP_TITLES[result.by], "left")]
    columns += [(metric, "right") for metric in result.metrics]
    columns.append(("Relevés", "right"))
    table = _table(*columns)
    for row in result.rows:
        cells = [Text(_group_label(result.by, row.key, names))]
        for metric in result.metrics:
            value = row.values[metric]
            if value is None or metric.endswith("_rate"):
                cells.append(Text(format_percent(value)))
            else:
                cells.append(Text(format_decimal(value)))
        cells.append(Text(str(row.snapshots)))
        table.add_row(*cells)
    lines.append(table)
    return Group(*lines)
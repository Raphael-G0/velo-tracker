"""Tableau de bord en temps réel : réutilise les rendus de status, favorites et alerts."""

from __future__ import annotations

import logging
import time as time_module
from collections.abc import Callable
from datetime import datetime, timedelta

from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.text import Text

from velo.analysis import compute_alerts, summarize
from velo.display import (
    FavoriteEntry,
    format_dt,
    render_alerts,
    render_favorites,
    render_status,
)
from velo.errors import VeloError
from velo.models import Snapshot, Station, StationStatus

logger = logging.getLogger(__name__)

# Stations affichées au plus par type d'alerte (la commande ``alerts`` les montre toutes).
DASHBOARD_ALERT_LIMIT = 8


class DashboardState:
    """Dernières données connues et prochaine mise à jour."""

    def __init__(
        self,
        network: str,
        stations: dict[str, Station],
        favorites: list[str],
        low_bikes: int,
        low_docks: int,
        fetch: Callable[[], Snapshot],
        refresh_seconds: int,
    ) -> None:
        self.network = network
        self.stations = stations
        self.names = {station_id: station.name for station_id, station in stations.items()}
        self.favorites = favorites
        self.low_bikes = low_bikes
        self.low_docks = low_docks
        self._fetch = fetch
        self.refresh_seconds = refresh_seconds
        self.snapshot: Snapshot | None = None
        self.previous: dict[str, StationStatus] | None = None
        self.error: str | None = None
        self.next_refresh: datetime | None = None

    def refresh(self, now: datetime) -> None:
        """Télécharge de nouvelles données ; en cas d'erreur, garde les anciennes."""
        self.next_refresh = now + timedelta(seconds=self.refresh_seconds)
        try:
            snapshot = self._fetch()
        except VeloError as exc:
            self.error = f"{now.strftime('%H:%M:%S')} : {exc}"
            logger.warning("Tableau de bord : mise à jour impossible : %s", exc)
            return
        if self.snapshot is not None:
            self.previous = {s.station_id: s for s in self.snapshot.statuses}
        self.snapshot = snapshot
        self.error = None

    def render(self, now: datetime) -> RenderableType:
        """Construit l'écran à partir des dernières données."""
        if self.snapshot is None:
            return Text("Chargement...")
        statuses = self.snapshot.statuses
        by_id = {status.station_id: status for status in statuses}
        remaining = 0
        if self.next_refresh is not None:
            remaining = max(0, int((self.next_refresh - now).total_seconds()))
        header = Text(
            f"{self.network} - {format_dt(self.snapshot.timestamp)}"
            f" - prochaine mise à jour dans {remaining} s (Ctrl+C pour quitter)",
            style="bold reverse",
        )
        blocks: list[RenderableType] = [header, Text("")]
        if self.error:
            blocks += [
                Text(f"Erreur réseau à {self.error}", style="red"),
                Text("Les dernières données reçues restent affichées.", style="red"),
                Text(""),
            ]
        blocks += [
            render_status(self.network, self.snapshot.timestamp, summarize(statuses)),
            Text(""),
            Text("Favoris", style="bold"),
        ]
        if self.favorites:
            entries = [
                FavoriteEntry(
                    station_id,
                    self.names.get(station_id, "(station inconnue)"),
                    by_id.get(station_id),
                )
                for station_id in self.favorites
            ]
            blocks.append(
                render_favorites(entries, self.low_bikes, self.low_docks, self.previous)
            )
        else:
            blocks.append(Text("Aucun favori (velo favorites add <id>)."))
        blocks += [
            Text(""),
            render_alerts(
                self.network,
                self.snapshot.timestamp,
                compute_alerts(statuses, self.low_bikes, self.low_docks),
                self.names,
                limit=DASHBOARD_ALERT_LIMIT,
            ),
        ]
        return Group(*blocks)


def _now() -> datetime:
    return datetime.now().astimezone()


def run_dashboard(
    state: DashboardState,
    console: Console,
    sleep: Callable[[float], None] = time_module.sleep,
    now: Callable[[], datetime] = _now,
    max_ticks: int | None = None,
) -> None:
    """Affiche le tableau de bord jusqu'à Ctrl+C (ou ``max_ticks`` pour les tests).

    La première mise à jour doit avoir réussi (``state.refresh`` appelé avant) : sans
    donnée, il n'y aurait rien à afficher.
    """
    ticks = 0
    with Live(state.render(now()), console=console, screen=console.is_terminal,
              auto_refresh=False) as live:
        while max_ticks is None or ticks < max_ticks:
            current = now()
            if state.next_refresh is not None and current >= state.next_refresh:
                state.refresh(current)
            live.update(state.render(current), refresh=True)
            ticks += 1
            sleep(1)
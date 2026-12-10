"""Collecte régulière de l'état de toutes les stations."""

from __future__ import annotations

import logging
import time as time_module
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from velo.errors import VeloError
from velo.gbfs import GbfsClient
from velo.storage import NetworkStore

logger = logging.getLogger(__name__)


@dataclass
class CollectResult:
    """Bilan d'une collecte."""

    recorded: int = 0
    first: datetime | None = None
    last: datetime | None = None


def _now() -> datetime:
    return datetime.now().astimezone()


def collect(
    store: NetworkStore,
    client: GbfsClient,
    interval: int,
    deadline: datetime | None = None,
    once: bool = False,
    result: CollectResult | None = None,
    sleep: Callable[[float], None] = time_module.sleep,
    now: Callable[[], datetime] = _now,
) -> CollectResult:
    """Enregistre un relevé toutes les ``interval`` secondes.

    S'arrête après un seul relevé (``once``), quand le prochain relevé dépasserait
    ``deadline``, ou à Ctrl+C (``KeyboardInterrupt`` propagée : ``result``, rempli au fur
    et à mesure, permet alors d'afficher le bilan).

    - un relevé dont ``last_updated`` est identique au précédent n'est pas réenregistré ;
    - une erreur réseau est journalisée et la collecte continue (sauf avec ``once``).
    """
    result = result if result is not None else CollectResult()
    store.ensure_folders()
    last_seen = store.last_timestamp()
    while True:
        try:
            snapshot = client.fetch_snapshot()
        except VeloError as exc:
            if once:
                raise
            logger.warning("Relevé impossible, nouvel essai au prochain passage : %s", exc)
        else:
            if snapshot.timestamp == last_seen:
                logger.info(
                    "Données inchangées (last_updated %s) : relevé non enregistré.",
                    snapshot.timestamp.strftime("%H:%M:%S"),
                )
            else:
                store.append_snapshot(snapshot)
                last_seen = snapshot.timestamp
                result.recorded += 1
                result.first = result.first or snapshot.timestamp
                result.last = snapshot.timestamp
                logger.info(
                    "Relevé enregistré : %d stations (%s).",
                    len(snapshot.statuses),
                    snapshot.timestamp.strftime("%d/%m/%Y %H:%M:%S"),
                )
        if once:
            return result
        if deadline is not None and now() + timedelta(seconds=interval) > deadline:
            return result
        sleep(interval)

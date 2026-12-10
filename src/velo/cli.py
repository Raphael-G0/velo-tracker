"""Définition de la ligne de commande (argparse)."""

from __future__ import annotations

import argparse
from collections.abc import Callable

from velo import __version__, commands
from velo.config import MIN_INTERVAL_SECONDS
from velo.query import GROUPS, METRICS


def _integer(minimum: int, label: str) -> Callable[[str], int]:
    """Fabrique un type argparse : entier supérieur ou égal à ``minimum``."""

    def convert(text: str) -> int:
        """Convertit le texte saisi ou explique pourquoi il est refusé."""
        try:
            value = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{text!r} n'est pas un entier") from None
        if value < minimum:
            raise argparse.ArgumentTypeError(f"{label} doit être supérieur ou égal à {minimum}")
        return value

    return convert


def _add_thresholds(parser: argparse.ArgumentParser) -> None:
    """Options qui remplacent les seuils d'alerte de la configuration."""
    parser.add_argument(
        "--low-bikes",
        type=_integer(0, "--low-bikes"),
        metavar="N",
        help="seuil de vélos pour « presque vide » (défaut : configuration)",
    )
    parser.add_argument(
        "--low-docks",
        type=_integer(0, "--low-docks"),
        metavar="N",
        help="seuil de places libres pour « presque pleine » (défaut : configuration)",
    )


def build_parser() -> argparse.ArgumentParser:
    """Construit l'analyseur d'arguments de la commande ``velo``."""
    parser = argparse.ArgumentParser(
        prog="velo",
        description="Suivre en temps réel un réseau de vélos en libre-service (V'Lille par "
        "défaut), enregistrer son historique et l'analyser.",
    )
    parser.add_argument("--version", action="version", version=f"velo {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="commande")

    def add(
        name: str, handler: Callable[..., int], help_text: str, needs_config: bool = True
    ) -> argparse.ArgumentParser:
        """Déclare une sous-commande et la fonction qui l'exécute."""
        command = sub.add_parser(name, help=help_text, description=help_text)
        command.set_defaults(handler=handler, needs_config=needs_config)
        return command

    init = add(
        "init",
        commands.cmd_init,
        "Crée la configuration et le dossier de données",
        needs_config=False,
    )
    init.add_argument(
        "--force", action="store_true", help="réinitialise config.yaml s'il existe déjà"
    )

    add(
        "refresh",
        commands.cmd_refresh,
        "Met à jour les données rarement modifiées (stations, réseau, types de vélos)",
    )
    add("status", commands.cmd_status, "Résumé de l'état du réseau en temps réel")

    station = add("station", commands.cmd_station, "Consulter ou chercher des stations")
    station_sub = station.add_subparsers(dest="action", required=True, metavar="action")
    search = station_sub.add_parser("search", help="chercher une station par son nom")
    search.add_argument("text", help="texte (expression régulière) à chercher dans le nom")
    station_sub.add_parser("list", help="lister toutes les stations")
    show = station_sub.add_parser("show", help="consulter une station : état en temps réel")
    show.add_argument("station_id", metavar="id")
    _add_thresholds(show)

    favorites = add("favorites", commands.cmd_favorites, "Afficher et gérer les stations favorites")
    _add_thresholds(favorites)
    fav_sub = favorites.add_subparsers(dest="action", metavar="action")
    fav_add = fav_sub.add_parser("add", help="ajouter une station aux favoris")
    fav_add.add_argument("station_id", metavar="id")
    fav_remove = fav_sub.add_parser("remove", help="retirer une station des favoris")
    fav_remove.add_argument("station_id", metavar="id")

    alerts = add(
        "alerts",
        commands.cmd_alerts,
        "Stations vides, presque vides, pleines, presque pleines ou hors service",
    )
    _add_thresholds(alerts)

    dashboard = add(
        "dashboard", commands.cmd_dashboard, "Tableau de bord du réseau, mis à jour en temps réel"
    )
    dashboard.add_argument(
        "--refresh",
        type=_integer(MIN_INTERVAL_SECONDS, "--refresh"),
        metavar="SECONDES",
        help="secondes entre deux mises à jour (min. 60)",
    )
    _add_thresholds(dashboard)

    collect = add(
        "collect",
        commands.cmd_collect,
        "Enregistre l'état de toutes les stations à intervalle régulier",
    )
    collect.add_argument(
        "--interval",
        type=_integer(MIN_INTERVAL_SECONDS, "--interval"),
        metavar="SECONDES",
        help="secondes entre deux relevés (min. 60)",
    )
    stop = collect.add_mutually_exclusive_group()
    stop.add_argument("--duration", metavar="DUREE", help="arrêt après une durée (ex. 3h, 90m)")
    stop.add_argument("--until", metavar='"AAAA-MM-JJ HH:MM"', help="arrêt à une date et une heure")
    stop.add_argument("--once", action="store_true", help="un seul relevé, puis arrêt")

    history = add("history", commands.cmd_history, "Périodes et relevés enregistrés")
    history.add_argument("--from", dest="date_from", metavar="AAAA-MM-JJ")
    history.add_argument("--to", dest="date_to", metavar="AAAA-MM-JJ")

    query = add("query", commands.cmd_query, "Analyse l'historique enregistré")
    query.add_argument(
        "--metric",
        nargs="+",
        required=True,
        choices=METRICS,
        metavar="METRIQUE",
        help=f"une ou plusieurs métriques parmi : {', '.join(METRICS)}",
    )
    query.add_argument("--date", metavar="AAAA-MM-JJ", help="un jour")
    query.add_argument(
        "--from",
        dest="date_from",
        metavar="DATE",
        help="début (AAAA-MM-JJ ou « AAAA-MM-JJ HH:MM »)",
    )
    query.add_argument(
        "--to", dest="date_to", metavar="DATE", help="fin (AAAA-MM-JJ ou « AAAA-MM-JJ HH:MM »)"
    )
    query.add_argument(
        "--period",
        nargs="+",
        type=int,
        metavar="N",
        help="numéro(s) de période (voir velo history)",
    )
    query.add_argument(
        "--days",
        nargs="+",
        metavar="JOUR",
        help="weekdays, weekend ou une liste de jours (lun mar ...)",
    )
    query.add_argument("--hours", metavar="H1-H2", help="plage horaire, par exemple 7-9")
    query.add_argument("--station", metavar="id", help="une seule station")
    query.add_argument("--by", choices=GROUPS, help="regroupe les résultats")
    query.add_argument(
        "--top",
        type=_integer(1, "--top"),
        metavar="N",
        help="n'affiche que les N premiers résultats",
    )
    web = add("web", commands.cmd_web, "Carte interactive locale dans le navigateur")
    web.add_argument(
        "--port", type=_integer(1, "--port"), default=8000, help="port local (défaut : 8000)"
    )
    return parser

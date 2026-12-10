"""Une fonction par commande de l'outil : lit les arguments, appelle les calculs, affiche."""

from __future__ import annotations

import argparse
import logging
from datetime import datetime, timedelta

from velo.analysis import compute_alerts, id_sort_key, search_stations, summarize
from velo.collector import CollectResult, collect
from velo.config import Config, config_path, load_config, write_default_config
from velo.dashboard import DashboardState, run_dashboard
from velo.display import (
    FavoriteEntry,
    console,
    format_dt,
    render_alerts,
    render_favorites,
    render_history,
    render_query,
    render_station,
    render_stations,
    render_status,
)
from velo.errors import DataError, NoDataError, VeloError
from velo.gbfs import GbfsClient
from velo.logging_setup import LOG_FILE_NAME, quiet_console, setup_logging
from velo.models import Station, StationStatus
from velo.parsing import (
    parse_date,
    parse_datetime,
    parse_days,
    parse_duration,
    parse_hours,
)
from velo.periods import Period, detect_periods, max_gap
from velo.query import Selection, run_query
from velo.storage import NetworkStore

logger = logging.getLogger(__name__)

MAX_FAVORITES = 10


def _now() -> datetime:
    return datetime.now().astimezone()


def _open(config: Config) -> tuple[NetworkStore, GbfsClient]:
    return NetworkStore(config.data_folder, config.network_name), GbfsClient(config.gbfs_url)


def _load_stations(store: NetworkStore, config: Config) -> dict[str, Station]:
    """Charge les stations ; avertit si les fichiers rarement modifiés sont trop anciens."""
    stations = store.load_stations()
    age = store.static_age(_now())
    if age is not None and age > timedelta(days=config.max_age_days):
        logger.warning(
            "Les données du réseau datent de %d jour(s) (limite : %d) : lancez « velo refresh ».",
            age.days,
            config.max_age_days,
        )
    return stations


def _thresholds(args: argparse.Namespace, config: Config) -> tuple[int, int]:
    """Seuils « presque vide » et « presque pleine » : option de la commande, sinon config."""
    low_bikes = getattr(args, "low_bikes", None)
    low_docks = getattr(args, "low_docks", None)
    return (
        low_bikes if low_bikes is not None else config.low_bikes,
        low_docks if low_docks is not None else config.low_docks,
    )


def _periods(store: NetworkStore, config: Config) -> list[Period]:
    return detect_periods(store.read_timestamps(), max_gap(config.interval_seconds))


# --------------------------------------------------------------------------- init / refresh
def cmd_init(args: argparse.Namespace, _config: Config | None) -> int:
    """``velo init`` : configuration, dossier de données, premiers téléchargements."""
    path = config_path()
    if write_default_config(path, force=args.force):
        console.print(f"Configuration créée : {path}")
    else:
        console.print(
            f"Configuration existante conservée : {path} (« velo init --force » la réinitialise)"
        )
    config = load_config(path)
    existed = config.data_folder.exists()
    setup_logging(config.log_level, config.data_folder / LOG_FILE_NAME)

    store, client = _open(config)
    store.ensure_folders()
    label = "Dossier de données" if existed else "Dossier de données créé"
    console.print(f"{label} : {config.data_folder}/")

    try:
        store.save_static(client.download_static())
        count = len(store.load_stations())
    except VeloError as exc:
        logger.warning(
            "Connexion à %s impossible (%s). Relancez « velo refresh » quand le réseau "
            "sera disponible.",
            config.network_name,
            exc,
        )
    else:
        console.print(f"Connexion à {config.network_name} : OK ({count} stations)")
    return 0


def cmd_refresh(_args: argparse.Namespace, config: Config) -> int:
    """``velo refresh`` : retélécharge les trois fichiers qui changent rarement."""
    store, client = _open(config)
    store.save_static(client.download_static())
    count = len(store.load_stations())
    console.print(
        f"{config.network_name} : données mises à jour le {format_dt(_now())} ({count} stations)."
    )
    return 0


# --------------------------------------------------------------------------- temps réel
def cmd_status(_args: argparse.Namespace, config: Config) -> int:
    """``velo status`` : résumé de l'état du réseau en temps réel."""
    store, client = _open(config)
    _load_stations(store, config)
    snapshot = client.fetch_snapshot()
    console.print(render_status(config.network_name, snapshot.timestamp,
                                summarize(snapshot.statuses)))
    return 0


def cmd_station(args: argparse.Namespace, config: Config) -> int:
    """``velo station search|list|show`` : chercher, lister ou consulter des stations."""
    store, client = _open(config)
    stations = _load_stations(store, config)
    if args.action == "show":
        station = stations.get(args.station_id)
        if station is None:
            raise VeloError(
                f"Identifiant inconnu : {args.station_id} "
                "(cherchez-le avec « velo station search <texte> »)."
            )
        snapshot = client.fetch_snapshot()
        status = next(
            (s for s in snapshot.statuses if s.station_id == station.station_id), None
        )
        low_bikes, low_docks = _thresholds(args, config)
        console.print(render_station(station, status, snapshot.timestamp, low_bikes, low_docks))
        return 0
    if args.action == "list":
        ordered = sorted(stations.values(), key=lambda s: id_sort_key(s.station_id))
        console.print(render_stations(ordered))
        return 0
    found = search_stations(stations.values(), args.text)
    if not found:
        console.print(f"Aucune station ne correspond à « {args.text} ».")
        return 0
    console.print(render_stations(found))
    return 0


def _favorite_entries(
    favorites: list[str], stations: dict[str, Station], by_id: dict[str, StationStatus]
) -> list[FavoriteEntry]:
    """Lignes de la table des favoris, dans l'ordre où ils ont été ajoutés."""
    return [
        FavoriteEntry(
            station_id,
            stations[station_id].name if station_id in stations else "(station inconnue)",
            by_id.get(station_id),
        )
        for station_id in favorites
    ]


def cmd_favorites(args: argparse.Namespace, config: Config) -> int:
    """``velo favorites [add|remove <id>]`` : état et gestion des favoris."""
    store, client = _open(config)
    stations = _load_stations(store, config)
    favorites = store.load_favorites()

    if args.action == "add":
        station_id = args.station_id
        if station_id not in stations:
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
        store.save_favorites(favorites)
        console.print(
            f"Station {station_id} {stations[station_id].name} ajoutée aux favoris "
            f"({len(favorites)}/{MAX_FAVORITES})."
        )
        return 0

    if args.action == "remove":
        station_id = args.station_id
        if station_id not in favorites:
            raise VeloError(f"La station {station_id} n'est pas dans les favoris.")
        favorites.remove(station_id)
        store.save_favorites(favorites)
        console.print(f"Station {station_id} retirée des favoris ({len(favorites)}/{MAX_FAVORITES}).")
        return 0

    if not favorites:
        console.print(
            "Aucun favori. Ajoutez-en avec « velo favorites add <id> » "
            "(l'identifiant se trouve avec « velo station search <texte> »)."
        )
        return 0
    snapshot = client.fetch_snapshot()
    by_id = {status.station_id: status for status in snapshot.statuses}
    entries = _favorite_entries(favorites, stations, by_id)
    console.print(render_favorites(entries, *_thresholds(args, config)))
    return 0


def cmd_alerts(args: argparse.Namespace, config: Config) -> int:
    """``velo alerts`` : stations hors service, vides ou pleines (ou presque)."""
    low_bikes, low_docks = _thresholds(args, config)
    store, client = _open(config)
    stations = _load_stations(store, config)
    snapshot = client.fetch_snapshot()
    alerts = compute_alerts(snapshot.statuses, low_bikes, low_docks)
    names = {station_id: station.name for station_id, station in stations.items()}
    console.print(render_alerts(config.network_name, snapshot.timestamp, alerts, names))
    return 0


def cmd_dashboard(args: argparse.Namespace, config: Config) -> int:
    """``velo dashboard`` : tableau de bord mis à jour jusqu'à Ctrl+C."""
    refresh = args.refresh if args.refresh is not None else config.dashboard_refresh_seconds
    low_bikes, low_docks = _thresholds(args, config)
    store, client = _open(config)
    stations = _load_stations(store, config)
    state = DashboardState(
        network=config.network_name,
        stations=stations,
        favorites=store.load_favorites(),
        low_bikes=low_bikes,
        low_docks=low_docks,
        fetch=client.fetch_snapshot,
        refresh_seconds=refresh,
    )
    now = _now()
    state.snapshot = client.fetch_snapshot()  # sans première donnée, rien à afficher
    state.next_refresh = now + timedelta(seconds=refresh)
    with quiet_console():
        try:
            run_dashboard(state, console)
        except KeyboardInterrupt:
            pass
    console.print("Tableau de bord fermé.")
    return 0


# --------------------------------------------------------------------------- historique
def cmd_collect(args: argparse.Namespace, config: Config) -> int:
    """``velo collect`` : enregistre des relevés à intervalle régulier, puis un bilan."""
    interval = args.interval if args.interval is not None else config.interval_seconds
    now = _now()
    deadline: datetime | None = None
    if args.duration is not None:
        deadline = now + parse_duration(args.duration)
    elif args.until is not None:
        deadline = parse_datetime(args.until)
        if deadline <= now:
            raise VeloError(f"--until doit être dans le futur (valeur : {args.until}).")

    store, client = _open(config)
    end_text = f", jusqu'au {format_dt(deadline)}" if deadline else ""
    if args.once:
        console.print(f"Collecte {config.network_name} : un seul relevé.")
    else:
        console.print(
            f"Collecte {config.network_name} : un relevé toutes les {interval} s{end_text} "
            "(Ctrl+C pour arrêter)."
        )
    result = CollectResult()
    try:
        collect(store, client, interval, deadline, args.once, result)
    except KeyboardInterrupt:
        console.print("\nCollecte interrompue.")
    finally:
        if result.recorded and result.first and result.last:
            console.print(
                f"Bilan : {result.recorded} relevé(s) enregistré(s), du {format_dt(result.first)}"
                f" au {format_dt(result.last)}."
            )
        else:
            console.print("Bilan : aucun relevé enregistré.")
    return 0


def cmd_history(args: argparse.Namespace, config: Config) -> int:
    """``velo history`` : périodes de collecte enregistrées."""
    store, _ = _open(config)
    first = parse_date(args.date_from) if args.date_from else None
    last = parse_date(args.date_to) if args.date_to else None
    if first and last and first > last:
        raise VeloError("--from doit précéder --to.")
    periods = _periods(store, config)
    if not periods:
        console.print("Aucun historique enregistré : lancez « velo collect ».")
        return 0
    shown = [
        p for p in periods
        if (first is None or p.end.date() >= first) and (last is None or p.start.date() <= last)
    ]
    if not shown:
        console.print("Aucune période enregistrée sur les dates demandées.")
        return 0
    console.print(render_history(config.network_name, shown))
    return 0


def _build_selection(args: argparse.Namespace) -> Selection:
    """Traduit les options de sélection de ``velo query`` en ``Selection``."""
    if args.period and (args.date or args.date_from or args.date_to):
        raise VeloError("--period ne peut pas être combiné avec --date, --from ou --to.")
    if args.date and (args.date_from or args.date_to):
        raise VeloError("--date ne peut pas être combiné avec --from ou --to.")
    start = parse_datetime(args.date_from) if args.date_from else None
    end = parse_datetime(args.date_to, end_of_day=True) if args.date_to else None
    if start and end and start > end:
        raise VeloError("--from doit précéder --to.")
    return Selection(
        day=parse_date(args.date) if args.date else None,
        start=start,
        end=end,
        periods=tuple(args.period or ()),
        days=parse_days(args.days) if args.days else None,
        hours=parse_hours(args.hours) if args.hours else None,
        station_id=args.station,
    )


def cmd_query(args: argparse.Namespace, config: Config) -> int:
    """``velo query`` : analyse de l'historique (sélection, métriques, regroupement)."""
    selection = _build_selection(args)
    metrics = tuple(dict.fromkeys(args.metric))
    store, _ = _open(config)
    try:
        names = {sid: s.name for sid, s in store.load_stations().items()}
    except DataError as exc:
        logger.warning("Noms des stations indisponibles (%s).", exc)
        names = {}
    if selection.station_id and names and selection.station_id not in names:
        raise VeloError(f"Identifiant de station inconnu : {selection.station_id}.")

    periods = _periods(store, config)
    if not periods:
        raise VeloError("Aucun historique enregistré : lancez « velo collect ».")
    try:
        result = run_query(store, periods, selection, metrics, args.by, args.top)
    except NoDataError as exc:
        logger.error("%s", exc)
        console.print("Périodes disponibles :")
        console.print(render_history(config.network_name, periods))
        return 1
    console.print(render_query(result, names))
    return 0
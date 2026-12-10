"""Point d'entrée de la commande ``velo``."""

from __future__ import annotations

import logging

from velo.cli import build_parser
from velo.config import load_config
from velo.display import console
from velo.errors import VeloError
from velo.logging_setup import LOG_FILE_NAME, setup_logging

logger = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    """Lance la commande demandée et retourne le code de sortie (0 si tout va bien).

    Une erreur attendue affiche un message clair (jamais une trace d'exception) et
    donne un code de sortie non nul.
    """
    args = build_parser().parse_args(argv)
    setup_logging()  # console seule, en attendant de connaître la configuration
    try:
        config = None
        if args.needs_config:
            config = load_config()
            setup_logging(config.log_level, config.data_folder / LOG_FILE_NAME)
        return args.handler(args, config)
    except VeloError as exc:
        logger.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        console.print("\nInterrompu.")
        return 130
    except Exception as exc:  # dernier filet : jamais de trace à l'écran
        logger.exception("Erreur inattendue : %s (détails dans le fichier de log).", exc)  # noqa: TRY401
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

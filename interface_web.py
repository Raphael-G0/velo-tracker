"""Lance l'interface V'Lille depuis la racine du dépôt."""
from pathlib import Path

from velo.web_server import main

if __name__ == "__main__":
    raise SystemExit(main(Path(__file__).resolve().parent / "web"))

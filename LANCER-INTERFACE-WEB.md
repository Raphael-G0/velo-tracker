# Carte web V’Lille

Extension locale de `velo-tracker` : carte, station, filtres et état du réseau. L’interface ne modifie ni les données ni le code des commandes existantes.

## Installation sur Windows / VS Code

Extraire cette archive **dans le dossier `velo-tracker`**, au même niveau que `pyproject.toml`. Il faut obtenir un fichier `interface_web.py` et un dossier `web` à cet emplacement.

Depuis le terminal du projet, sur une branche dédiée si souhaité :

```powershell
git switch -c interface-web
uv run --no-editable interface_web.py
```

Ouvrir **http://127.0.0.1:8000** dans Chrome. Laisser le terminal ouvert. Pour fermer le serveur : **Ctrl+C**.

- Déjà fait `velo init` ? Pas besoin de le refaire : la carte reprend la même configuration.
- Première exécution sur un nouveau PC : lancer `uv run --no-editable velo init` avant la carte.
- Port occupé : ajouter `--port 8001` et ouvrir **http://127.0.0.1:8001**.
- Pas de bibliothèque Python à rajouter : le serveur utilise la bibliothèque standard, le stockage et le client GBFS déjà présents dans le projet.
- Il faut Internet pour recevoir les disponibilités Ilévia, afficher le fond OpenStreetMap. Si le fond ne charge pas, la recherche et la liste restent utilisables. Si le flux coupe après un premier relevé, la carte conserve ce relevé et le signale.
- La carte s’actualise suivant l’intervalle du tableau de bord configuré dans `config.yaml` (60 secondes par défaut). Le serveur écoute uniquement sur cet ordinateur, pas sur le réseau ni sur Internet.

## Tests

`uv run --no-editable python -m unittest tests_web` vérifie le classement des stations, la conservation du dernier relevé en cas de coupure et les routes HTTP locales.

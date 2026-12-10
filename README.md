# velo — suivi du réseau V'Lille

Outil en ligne de commande qui suit en temps réel le réseau de vélos en libre-service
**V'Lille** (Lille), enregistre son historique en CSV et l'analyse. Les données viennent
du flux ouvert au standard [GBFS](https://gbfs.org/) publié par Ilévia. Une
[interface web locale](#interface-web) affiche aussi les disponibilités sur une carte.

Projet du module « Langage Interprété », ISEN Lille.
Auteurs : Raphael-G0, estebanppr, thomasroger247.

## Installation

### 1. Installer uv

[uv](https://docs.astral.sh/uv/) gère Python, les dépendances et l'installation de l'outil
(il télécharge lui-même Python 3.11 ou plus si besoin).

- Linux / macOS : `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows (PowerShell) : `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

Rouvrir ensuite le terminal pour que la commande `uv` soit trouvée.

### 2. Installer velo

```bash
uv tool install git+https://github.com/Raphael-G0/velo-tracker.git
```

ou, depuis une copie locale du dépôt :

```bash
git clone https://github.com/Raphael-G0/velo-tracker.git
cd velo-tracker
uv tool install .
```

La commande `velo` est alors disponible dans tous les terminaux (si uv signale que son
dossier n'est pas dans le `PATH`, lancer `uv tool update-shell` puis rouvrir le terminal).
Pour mettre à jour après une modification : `uv tool install --reinstall .`

### 3. Premier lancement

```bash
velo init       # crée la configuration et le dossier de données, télécharge les stations
velo status
```

### Pour développer

```bash
uv sync                 # crée .venv/ et installe les dépendances figées dans uv.lock
uv run velo status      # lance la version du dépôt sans l'installer
uv run pytest
uv run ruff check
```

## Utilisation

| Commande | Rôle |
|---|---|
| `velo init [--force]` | crée `config.yaml` et le dossier de données, vérifie la connexion |
| `velo refresh` | met à jour les données rarement modifiées (stations, réseau, types de vélos) |
| `velo status` | résumé du réseau : stations en service, vides, pleines, vélos, taux de remplissage |
| `velo station search <texte>` | cherche une station par son nom (expression régulière) |
| `velo station list` | liste toutes les stations |
| `velo station show <id>` | fiche d'une station : état en temps réel, capacité, position |
| `velo favorites [--low-bikes N] [--low-docks N]` | état des stations favorites |
| `velo favorites add <id>` / `remove <id>` | gère les favoris (10 au maximum) |
| `velo alerts [--low-bikes N] [--low-docks N]` | stations hors service, vides ou presque, pleines ou presque |
| `velo dashboard [--refresh SECONDES] [--low-bikes N] [--low-docks N]` | tableau de bord mis à jour en continu (Ctrl+C pour quitter) |
| `velo collect [--interval S] [--duration 3h \| --until "AAAA-MM-JJ HH:MM" \| --once]` | enregistre l'état de toutes les stations à intervalle régulier |
| `velo history [--from AAAA-MM-JJ] [--to AAAA-MM-JJ]` | périodes de collecte enregistrées |
| `velo query --metric ... [sélection] [--by ...] [--top N]` | analyse de l'historique |
| `velo web [--port N]` | carte interactive locale dans le navigateur (Ctrl+C pour quitter) |

Remplacer la configuration le temps d'une commande : `--interval` (`collect`),
`--refresh` (`dashboard`), `--low-bikes` et `--low-docks` (`alerts`, `favorites`,
`station show`, `dashboard`). L'ordre de priorité est toujours : l'option de la commande,
sinon la valeur de `config.yaml`, sinon la valeur par défaut du code.

Exemples :

```bash
velo station search "gare|r[ée]publique"
velo station show 10
velo favorites add 10
velo alerts --low-bikes 5
velo collect --duration 2h
velo query --metric avg_bikes empty_rate --days weekdays --hours 7-9 --by station --top 10
velo query --metric full_rate --period 2 --by hour
velo query --metric avg_docks --station 10 --by weekday
```

Options de sélection de `query` : `--date`, `--from`/`--to` (date ou date et heure),
`--period N...` (numéros donnés par `velo history`), `--days` (`weekdays`, `weekend`, ou
des jours : `lun mar ...`), `--hours 7-9`, `--station <id>`. Regroupements :
`--by station|hour|weekday|day`.

Une erreur prévisible (pas de réseau, configuration invalide, option incorrecte, aucune
donnée) affiche un message clair et rend un code de sortie non nul, sans trace Python.

## Configuration et fichiers

| Emplacement | Contenu |
|---|---|
| `~/.config/velo/config.yaml` | configuration (créée par `velo init`) |
| `~/.local/share/velo/vlille/` | fichiers du réseau (`station_information.json`, ...), `favorites.json` |
| `~/.local/share/velo/vlille/history/AAAA-MM-JJ.csv` | historique, un fichier par jour |
| `~/.local/share/velo/velo.log` | journal (fichier tournant) |

Les variables d'environnement `VELO_CONFIG_DIR` et `VELO_DATA_DIR` remplacent ces
dossiers (les tests s'en servent).

```yaml
network:
  name: "V'Lille"
  gbfs_url: "https://media.ilevia.fr/opendata/gbfs.json"
data:
  folder: "~/.local/share/velo"
refresh:
  max_age_days: 7           # au-delà : avertissement « lancez velo refresh »
collect:
  interval_seconds: 120     # minimum 60
alerts:
  low_bikes: 2              # 2 vélos ou moins : presque vide
  low_docks: 2              # 2 places ou moins : presque pleine
dashboard:
  refresh_seconds: 60       # minimum 60
logging:
  level: INFO
```

Chaque réglage est validé ; un message d'erreur nomme le réglage fautif
(ex. `collect.interval_seconds`).

Format du CSV d'historique :

```
timestamp,station_id,bikes,docks,is_installed,is_renting,is_returning,last_reported
2026-11-30T17:45:04+01:00,2,11,20,true,true,true,2026-11-30T17:42:51+01:00
```

## Choix de conception

### Organisation du code (`src/velo/`)

| Module | Rôle |
|---|---|
| `main.py` | point d'entrée : charge la config, attrape les erreurs, code de sortie |
| `cli.py` | arguments (argparse), une sous-commande par commande |
| `commands.py` | une fonction `cmd_xxx` par commande, qui assemble les autres modules |
| `config.py` | lecture et validation de `config.yaml`, valeurs par défaut |
| `errors.py` | `VeloError` et ses dérivées (`ConfigError`, `NetworkError`, `DataError`, `NoDataError`) |
| `models.py` | `Station`, `StationStatus`, `Snapshot`, `Reading` (indépendants de GBFS) |
| `gbfs.py` | **seul module qui connaît le format GBFS** : téléchargement et validation |
| `storage.py` | fichiers du réseau, historique CSV, favoris |
| `parsing.py` | lecture des valeurs saisies (dates, durées, jours, heures) |
| `periods.py` | découpage de l'historique en périodes |
| `analysis.py` | calculs temps réel : résumé, alertes, étiquettes, recherche |
| `query.py` | analyse de l'historique : sélection, métriques, regroupement |
| `collector.py` | boucle de collecte |
| `display.py` | mise en forme Rich, aucun calcul |
| `dashboard.py` | tableau de bord Live (réutilise les rendus de `display`) |
| `logging_setup.py` | journal console + fichier tournant |

- **Isoler GBFS** : si le format change (passage de GBFS 2.3 à 3.0, autre réseau), seul
  `gbfs.py` est à modifier. Il comprend déjà les deux versions (noms localisés, dates en
  secondes Unix ou RFC 3339, `num_bikes_available` ou `num_vehicles_available`).
- **Aucune URL en dur** : seule l'URL de `gbfs.json` est dans la configuration ; les URLs
  des autres flux sont découvertes dans ce fichier, comme le prévoit le standard.
- **Calculs séparés de l'affichage** : `analysis.py` et `query.py` renvoient des données,
  `display.py` les met en forme. Les calculs se testent donc sans terminal, et le tableau de
  bord réutilise les mêmes rendus que `status`, `favorites` et `alerts`.
- **Lignes invalides ignorées, pas le fichier entier** : une station mal formée dans un
  flux ou une ligne abîmée dans un CSV est ignorée avec un avertissement dans le journal.

### Définitions

- **Hors service** : `is_installed`, `is_renting` ou `is_returning` faux — on ne peut pas à
  la fois y emprunter et y rendre un vélo. Une station hors service n'est jamais comptée en
  plus comme vide ou pleine (ses chiffres ne veulent rien dire pour l'usager).
- **Vide** : en service et 0 vélo ; **presque vide** : au plus `alerts.low_bikes` vélos.
- **Pleine** : en service et 0 place libre ; **presque pleine** : au plus `alerts.low_docks`.
- **Taux de remplissage** = vélos / (vélos + places libres), sur les stations en service.
- **Recherche** : le texte est une expression régulière, sans tenir compte de la casse ni
  des accents (« solferino » trouve « Solférino »).
- **Favoris** : 10 au maximum, rangés dans `favorites.json` (ce sont des données de
  l'utilisateur, pas un réglage : on ne réécrit donc jamais `config.yaml`).

### Collecte et historique

- **Un fichier CSV par jour** : les fichiers restent petits, une requête sur une date ne lit
  que les fichiers utiles, et l'on peut supprimer ou partager un jour facilement.
- **Dates ISO 8601 avec décalage horaire** (`+01:00`) : lisibles, triables, et sans
  ambiguïté au changement d'heure.
- **Pas de doublon** : un relevé dont `last_updated` est identique au précédent n'est pas
  réenregistré (le serveur n'a pas publié de nouvelles données).
- **Coupure réseau pendant la collecte** : l'erreur est journalisée et la collecte reprend
  au relevé suivant, sans s'arrêter. Avec `--once`, il n'y a pas de relevé suivant : la
  commande affiche l'erreur et rend un code non nul.
- **Période** : deux relevés consécutifs sont dans la même période si leur écart est au plus
  3 fois `collect.interval_seconds` (une ou deux réponses manquées ne coupent pas une
  période, un arrêt de la collecte si). Les périodes sont numérotées sur tout l'historique.

### Métriques de `query`

- `avg_bikes`, `avg_docks` : moyenne du nombre de vélos / places libres, par station et
  par relevé (toutes les lignes sélectionnées).
- `empty_rate`, `full_rate` : proportion des lignes où la station est vide / pleine,
  **parmi les lignes où elle est en service** (une station fermée n'est pas « vide »).
- `--hours 7-9` est semi-ouvert : de 7h00 inclus à 9h00 exclu, pour que `7-9` et `9-11`
  ne se recouvrent pas.
- Les interruptions ne sont jamais comblées : on n'utilise que les relevés réellement
  enregistrés. Si la sélection touche plusieurs périodes, un avertissement le signale ; si
  elle est vide, l'outil le dit et liste les périodes disponibles.

### Tableau de bord

Il réutilise les rendus de `status`, `favorites` et `alerts`. Sur le vrai réseau, une
cinquantaine de stations peuvent être vides ou presque en même temps : pour que l'écran
tienne dans un terminal, il montre au plus 8 stations par type d'alerte (les plus
critiques d'abord) suivies de « … et N autres » ; `velo alerts` donne la liste complète.
Les favoris affichent l'évolution depuis la mise à jour précédente (ex. `12 (+2)`). En cas
d'erreur réseau, les dernières données restent affichées avec un message.

## Fonctionnalités avancées

### Interface web

La carte affiche l'état du réseau, les vélos disponibles et les places libres par
station. La liste permet de chercher une station par nom ou numéro et de filtrer
celles qui ont des vélos ou des places libres.

```bash
velo web                # ou « uv run velo web » depuis le dépôt
```

Ouvrir [http://127.0.0.1:8000](http://127.0.0.1:8000) dans un navigateur. Le serveur
écoute seulement sur cet ordinateur ; garder le terminal ouvert (Ctrl+C pour quitter).
Si le port est occupé, lancer `velo web --port 8001` et ouvrir
[http://127.0.0.1:8001](http://127.0.0.1:8001).

- **Favoris** : cliquer sur l'étoile d'une station pour l'épingler en haut de la liste.
  Cliquer de nouveau pour la retirer. Ce sont les mêmes favoris que ceux de la commande
  `velo favorites` (fichier `favorites.json`, 10 au maximum).
- **Données** : `src/velo/web_server.py` réutilise la configuration, les stations enregistrées
  par `velo init` et le client GBFS. Il sert les disponibilités via `/api/stations`,
  sans écrire dans l'historique, et gère les favoris via `/api/favorites/<id>`
  (POST pour ajouter, DELETE pour retirer ; refusé si la requête vient d'un autre site).
- **Affichage** : le navigateur lit cette route toutes les 60 secondes par défaut
  (`dashboard.refresh_seconds`). Le bouton ↻ demande une mise à jour sans recharger
  la page. Leaflet affiche les stations sur le fond de carte OpenStreetMap.
- **Coupure réseau** : si le flux Ilévia ne répond plus, le dernier relevé disponible
  reste affiché avec un avertissement. Si le fond de carte ne charge pas, la liste
  et la recherche restent utilisables.

Voir le [guide de l'interface web](docs/interface-web.md) pour le dépannage et
l'organisation des fichiers.

## Tests et qualité

```bash
uv run pytest                   # tests, sans accès à internet
uv run pytest tests/test_web.py # tests de l'interface web uniquement
uv run ruff check               # analyse statique
uv run ruff format              # mise en forme du code
```

Les tests n'appellent jamais le vrai serveur : `requests.Session.get` est remplacé par une
API simulée qui sert un extrait réel des flux V'Lille (`tests/data/gbfs/`, 5 stations). Les
analyses d'historique s'appuient sur de petits CSV écrits à la main (`tests/data/history/`),
dont les résultats attendus se calculent sur papier (voir `tests/data/README.md`).
Les tests web utilisent un relevé simulé et un serveur local pour vérifier les routes
HTTP, la conservation du dernier relevé et le chargement des fichiers de la carte.

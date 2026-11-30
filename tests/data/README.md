# Données de test

- `gbfs/` : extrait réel des flux V'Lille (GBFS 2.3) téléchargé le 30/11/2026, réduit à
  5 stations : 2 et 3 (normales), 10 (pleine), 19 (vide), 72 (hors service). Les URLs de
  `gbfs.json` ont été remplacées par `https://exemple.test/gbfs/...` pour vérifier que l'outil
  suit bien les URLs découvertes au lieu d'URLs écrites en dur.
- `history/` : historique écrit à la main.
  - lundi 02/11 : période 1 (07:58, 08:00, 08:02) et période 2 (09:00, 09:02), séparées
    d'une heure ; la station 72 apparaît hors service à 09:02 ;
  - samedi 07/11 : période 3 (14:00, 14:02), station 19 pleine.

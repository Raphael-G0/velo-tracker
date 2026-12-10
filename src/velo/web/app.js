"use strict";

const $ = id => document.getElementById(id);
const labels = {
  available: "Disponible", low: "Presque vide", empty: "Vide",
  full: "Pleine", "near-full": "Presque pleine", closed: "Hors service",
};
const nf = new Intl.NumberFormat("fr-FR");
const clock = new Intl.DateTimeFormat("fr-FR", {
  hour: "2-digit", minute: "2-digit", timeZone: "Europe/Paris"
});
let stations = [], filter = "all", selected = null, map, layer, markers = new Map(), listButtons = new Map();
let busy = false, timer, first = true;
// Favoris partagés avec le terminal (favorites.json) ; l'ancienne clé du navigateur est migrée.
const legacyKey = "velo-tracker:favorites:v1";
let favorites = new Set();

function notifyFavorite(message) {
  $("favorite-notice").textContent = message;
  $("favorite-notice").hidden = !message;
}

async function sendFavorite(id, wanted) {
  const response = await fetch("/api/favorites/" + encodeURIComponent(id), {
    method: wanted ? "POST" : "DELETE", cache: "no-store",
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Favori non enregistré.");
  favorites = new Set(data.favorites);
}

async function toggleFavorite(id) {
  const key = String(id);
  const added = !favorites.has(key);
  try {
    await sendFavorite(key, added);
    notifyFavorite("");
  } catch (error) {
    notifyFavorite(error.message);
  }
  draw(true, added && favorites.has(key));
}

async function migrateLegacyFavorites() {
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem(legacyKey) || "[]");
  } catch {
    return;
  }
  if (!Array.isArray(saved)) return;
  for (const id of saved) {
    if (typeof id === "string" && !favorites.has(id)) {
      try { await sendFavorite(id, true); } catch { /* station inconnue ou favoris pleins */ }
    }
  }
  try { localStorage.removeItem(legacyKey); } catch { /* stockage bloqué : rien à migrer */ }
}

function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== null && text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function normalize(text) {
  return String(text).normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
}
function stateOf(row) {
  return Object.prototype.hasOwnProperty.call(labels, row.state) ? row.state : "closed";
}

if (typeof L !== "undefined") {
  map = L.map("map", {scrollWheelZoom: false}).setView([50.632, 3.059], 13);
  const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);
  let tileSeen = false;
  tiles.on("tileload", () => { tileSeen = true; $("map-message").hidden = true; });
  tiles.on("tileerror", () => { if (!tileSeen) $("map-message").hidden = false; });
  layer = L.layerGroup().addTo(map);
} else {
  $("map-message").hidden = false;
  $("map").hidden = true;
}

function visible(row) {
  const q = normalize($("search").value.trim());
  return (!q || normalize(row.name).includes(q) || String(row.id).includes(q)) &&
    (filter === "all" || (row.inService && (filter === "bikes" ? row.bikes : row.docks) > 0));
}

function showSelection(row, pan) {
  selected = row.id;
  for (const [id, button] of listButtons) {
    button.classList.toggle("selected", id === selected);
    button.setAttribute("aria-pressed", String(id === selected));
  }
  for (const [id, marker] of markers) {
    marker.getElement()?.classList.toggle("selected", id === selected);
    marker.setZIndexOffset(id === selected ? 1000 : 0);
  }
  const main = el("div");
  main.append(el("p", "STATION " + row.id, "eyebrow"),
    el("h2", row.name), el("p", labels[stateOf(row)] + (row.lat === null ? " · Position indisponible" : "")));
  const numbers = el("div", null, "detail-counters");
  for (const [n, unit] of [[row.bikes, "vélos"], [row.docks, "places"]]) {
    const number = el("span");
    number.append(el("b", row.inService ? nf.format(n) : "—"), document.createTextNode(" " + unit));
    numbers.append(number);
  }
  $("detail").replaceChildren(main, numbers);
  if (pan && map && markers.has(row.id)) map.setView(markers.get(row.id).getLatLng(), Math.max(15, map.getZoom()));
}

function draw(listOnly = false, revealFavorite = false) {
  const rows = stations.filter(visible);
  const pinned = [], others = [];
  for (const row of rows) (favorites.has(String(row.id)) ? pinned : others).push(row);
  $("count").textContent = nf.format(rows.length) + (rows.length === 1 ? " station" : " stations");
  const fragment = document.createDocumentFragment();
  const previousScroll = $("results").scrollTop;
  const previousFocus = document.activeElement?.dataset.station;
  const previousStar = document.activeElement?.dataset.favorite;
  const stars = new Map();
  if (!listOnly) {
    layer?.clearLayers();
    markers = new Map();
  }
  listButtons = new Map();
  for (const [group, title] of [[pinned, "Favoris"], [others, pinned.length ? "Autres stations" : ""]]) {
    if (group.length && title) {
      const header = el("li", title, "result-heading");
      fragment.append(header);
    }
    for (const row of group) {
      const item = el("li", null, "station-row");
      const button = el("button", null, "result");
      const state = stateOf(row);
      button.type = "button";
      button.dataset.station = row.id;
      button.setAttribute("aria-pressed", "false");
      button.append(el("i", null, "dot " + state), el("strong", row.name),
        el("small", row.inService ? row.bikes + " v. / " + row.docks + " pl." : "Hors service"));
      button.setAttribute("aria-label", row.name + ", " + labels[state] +
        (row.inService ? ", " + row.bikes + " vélos et " + row.docks + " places" : ""));
      button.addEventListener("click", () => showSelection(row, true));
      const key = String(row.id);
      const isFavorite = favorites.has(key);
      const star = el("button", isFavorite ? "★" : "☆", "favorite-button");
      star.type = "button";
      star.dataset.favorite = key;
      star.setAttribute("aria-label", "Favori : " + row.name);
      star.setAttribute("aria-pressed", String(isFavorite));
      star.title = isFavorite ? "Retirer des favoris" : "Ajouter aux favoris";
      star.addEventListener("click", () => toggleFavorite(key));
      item.append(button, star);
      fragment.append(item);
      stars.set(key, star);
      listButtons.set(row.id, button);

      if (!listOnly && map && Number.isFinite(row.lat) && Number.isFinite(row.lon)) {
        const icon = L.divIcon({className: "station-marker " + state, html: "<span></span>",
          iconSize: [15, 15], iconAnchor: [7, 7]});
        const marker = L.marker([row.lat, row.lon], {icon, title: button.getAttribute("aria-label"), keyboard: true});
        marker.bindTooltip(el("span", row.name));
        marker.on("click", () => showSelection(row, false));
        marker.addTo(layer);
        markers.set(row.id, marker);
      }
    }
  }

  if (!rows.length) fragment.append(el("li", stations.length ? "Aucune station ne correspond." : "Pas encore de données.", "empty-row"));
  $("results").replaceChildren(fragment);
  $("results").scrollTop = revealFavorite ? 0 : previousScroll;
  if (previousStar !== undefined) {
    const star = stars.get(previousStar);
    star?.focus({preventScroll: true});
    if (listOnly && !revealFavorite) star?.scrollIntoView({block: "nearest"});
  } else if (previousFocus !== undefined) {
    listButtons.get(previousFocus)?.focus({preventScroll: true});
  }
  const selectedRow = rows.find(row => row.id === selected);
  if (selectedRow) {
    showSelection(selectedRow, false);
  } else if (selected !== null) {
    selected = null;
    const div = el("div");
    div.append(el("p", "DÉTAIL STATION", "eyebrow"), el("h2", "Sélectionne une station"),
      el("p", "Sur la carte ou dans la liste."));
    $("detail").replaceChildren(div);
  }

  if (!listOnly && first && map && markers.size) {
    if (markers.size > 1) map.fitBounds(L.latLngBounds([...markers.values()].map(m => m.getLatLng())), {padding: [28, 28], maxZoom: 14});
    else map.setView([...markers.values()][0].getLatLng(), 14);
    first = false;
  }
}
function totals() {
  const active = stations.filter(row => row.inService);
  $("total-bikes").textContent = nf.format(active.reduce((sum, row) => sum + row.bikes, 0));
  $("total-docks").textContent = nf.format(active.reduce((sum, row) => sum + row.docks, 0));
  $("total-stations").textContent = nf.format(active.length) + " / " + nf.format(stations.length);
}
async function refresh() {
  if (busy) return;
  busy = true;
  clearTimeout(timer);
  $("refresh").disabled = true;
  let delay = 60;
  try {
    const response = await fetch("/api/stations", {cache: "no-store", signal: AbortSignal.timeout(25000)});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    stations = data.stations;
    favorites = new Set(data.favorites || []);
    if (first) await migrateLegacyFavorites();
    delay = data.refreshSeconds || 60;
    const date = new Date(data.updatedAt);
    const when = Number.isFinite(+date) ? clock.format(date) : "heure inconnue";
    const old = data.stale || (Number.isFinite(+date) && Date.now() - +date > Math.max(3 * delay, 300) * 1000);
    $("activity").textContent = (old ? "Dernier relevé : " : "Mis à jour à ") + when;
    $("indicator").dataset.state = old ? "error" : "live";
    $("notice").textContent = old ? "Le dernier relevé est affiché. Les disponibilités ont pu changer." : "";
    $("notice").hidden = !old;
    totals();
    draw();
  } catch (error) {
    $("activity").textContent = stations.length ? "Dernier relevé conservé" : "Flux indisponible";
    $("indicator").dataset.state = "error";
    $("notice").hidden = false;
    $("notice").textContent = error.message && error.message.startsWith("Données indisponibles") ?
      error.message : "Actualisation impossible. Vérifie la connexion puis réessaie.";
    if (!stations.length) draw();
  } finally {
    $("refresh").disabled = false;
    busy = false;
    timer = setTimeout(refresh, delay * 1000);
  }
}

$("refresh").addEventListener("click", refresh);
$("search").addEventListener("input", () => draw());
for (const button of document.querySelectorAll("[data-filter]")) {
  button.addEventListener("click", () => {
    filter = button.dataset.filter;
    document.querySelectorAll("[data-filter]").forEach(b => b.setAttribute("aria-pressed", String(b === button)));
    draw();
  });
}
refresh();

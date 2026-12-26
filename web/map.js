import * as maplibregl from "./vendor/maplibre-gl.mjs";
import { mapStyle } from "./map-style.js";

const $ = (s) => document.querySelector(s);
const { t, english } = Dil; // dil.js
const WORLD = [[-25, -35], [70, 65]];
const ZOOM = { "Şehir": 11, "İl": 9, "İlçe merkezi": 12, "İlçe": 11, "Semt": 13, "Köy": 14, "Mahalle": 14, "Ada": 12 };
const CLOSE_AFTER = 30000; // ms
let map;
let marker;
let shown; // işaretli yer; harita kapanıp açılınca yeniden gösterilir
let closing;
let host; // app.js'in verdiği ortak işlevler ve ayarlar
let points = [];

export async function open(options) {
  host = options;
  const { date } = options;
  $("#place-search").hidden = $("#assembly").hidden = !options.places; // kurulu ülkelerin yer kaydı yoksa
  if (!options.places) $("#assembly-note").hidden = true;
  clearTimeout(closing);
  if (map) {
    map.resize();
    if (!host.guest) loadPoints().catch(() => {}); // yedekten yeni nokta gelmiş olabilir
    return;
  }
  map = new maplibregl.Map({
    container: "map",
    style: mapStyle(`${location.origin}/harita/{z}/{x}/{y}`),
    ...lastView(),
    minZoom: 0.5,
    maxZoom: 18,
    dragRotate: false,
    pitchWithRotate: false,
    // Cog sayfayı büyütürken devicePixelRatio 1 kalır; pencere genişliğinden bulunmazsa harita bulanık çizilir.
    pixelRatio: Math.max(devicePixelRatio, Math.round(outerWidth / innerWidth)),
    fadeDuration: 0, // sürekli yeniden çizimi azaltır, pil tasarrufu
    attributionControl: { compact: true, customAttribution: date ? `${t("Veri")}: ${date}` : undefined },
  });
  map.touchZoomRotate.disableRotation();
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
  map.addControl(new maplibregl.ScaleControl(), "bottom-left");
  const opened = map;
  map.on("load", async () => {
    await addAssembly(opened);
    if (map === opened && !host.guest) await addPoints(opened);
  });
  if (shown) showPlace(...shown);
  map.on("moveend", () => {
    const { lng, lat } = map.getCenter();
    localStorage.setItem("harita", JSON.stringify({ center: [lng, lat], zoom: map.getZoom() }));
  });
  // Kaynak bilgisi açılışta görünür, sonra ölçeği örtmemek için düğmeye küçülür.
  setTimeout(() => $("#map .maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"), 5000);
}

// Cog, harita parmakla sürüklendikten sonra da tıklama bildirir; parmağın kalktığı yerdeki nokta açılmasın.
let touched;
let dragged = false;
$("#map").addEventListener("touchstart", (e) => { touched = e.touches[0]; dragged = e.touches.length > 1; }, { capture: true, passive: true });
$("#map").addEventListener("touchmove", ({ touches: [t] }) => {
  if (Math.hypot(t.clientX - touched.clientX, t.clientY - touched.clientY) > 10) dragged = true;
}, { capture: true, passive: true });
$("#map").addEventListener("click", (e) => { if (dragged) e.stopPropagation(); dragged = false; }, true);

// Harita başka sayfadayken yaklaşık 200 MB bellek tutar. Kısa gidiş gelişte yeniden yüklenmesin diye biraz beklenir.
export function leave() {
  clearTimeout(closing);
  closing = setTimeout(() => {
    map?.remove();
    map = marker = undefined;
    $("#picker").hidden = true;
  }, CLOSE_AFTER);
}

// Uyarı bir süre sonra bilgi kutularını örtmemek için kalkar.
setTimeout(() => { $("#assembly-note").hidden = true; }, 10000);

function lastView() {
  try {
    const { center, zoom } = JSON.parse(localStorage.getItem("harita"));
    if ([...center, zoom].every(Number.isFinite)) return { center, zoom };
  } catch { /* kayıt yok veya bozuk */ }
  const country = host.bounds; // harita kurulu ülkelere açılır
  return { bounds: host.region?.bounds ?? (country ? [country.slice(0, 2), country.slice(2)] : WORLD) };
}

async function addAssembly(opened) {
  if (!host.places) return;
  let data;
  try { data = await (await fetch("api/assembly")).json(); } catch { host.notice(t("Toplanma alanları yüklenemedi."), 5000); return; }
  if (map !== opened) return; // veri gelene kadar harita kapandı
  if (host.region?.assembly === 0) { // kurulumda seçilen ilde kayıt yok: "alan yok" değil "veri yok" denir
    host.notice(t("Bu bölge için cihazda kayıtlı toplanma alanı bulunmuyor. Bölge verileri eksik olabilir."), 10000);
  }
  map.addSource("assembly", {
    type: "geojson", data, cluster: true, clusterMaxZoom: 11, clusterRadius: 45,
    attribution: [...new Set(data.features.map((f) => f.properties.source))].join(", "),
  });
  map.addLayer({
    id: "assembly-cluster", type: "circle", source: "assembly", filter: ["has", "point_count"],
    paint: {
      "circle-color": "#007a3d", "circle-stroke-color": "#fff", "circle-stroke-width": 1.5,
      "circle-radius": ["step", ["get", "point_count"], 12, 50, 16, 500, 21],
    },
  });
  map.addLayer({
    id: "assembly-count", type: "symbol", source: "assembly", filter: ["has", "point_count"],
    layout: { "text-field": ["to-string", ["get", "point_count"]], "text-font": ["Noto Sans"], "text-size": 12, "text-allow-overlap": true },
    paint: { "text-color": "#fff" },
  });
  map.addLayer({
    id: "assembly", type: "circle", source: "assembly", filter: ["!", ["has", "point_count"]],
    paint: {
      "circle-color": "#007a3d", "circle-stroke-color": "#fff", "circle-stroke-width": 2,
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 4, 10, 6, 15, 11],
    },
  });
  map.addLayer({
    id: "assembly-name", type: "symbol", source: "assembly", minzoom: 14, filter: ["!", ["has", "point_count"]],
    layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans"], "text-size": 13, "text-offset": [0, 1.2], "text-anchor": "top", "text-max-width": 9 },
    paint: { "text-color": "#00552a", "text-halo-color": "#fff", "text-halo-width": 2 },
  });
  showAssembly();
  map.on("click", "assembly", (e) => {
    const { geometry, properties } = e.features[0];
    showPlace(geometry.coordinates, properties.name || t("Toplanma alanı"), [t("Toplanma alanı"), properties.area, `${t("Kaynak")}: ${t(properties.source)}`].filter(Boolean).join(" · "));
  });
  map.on("click", "assembly-cluster", async (e) => {
    const feature = e.features[0];
    const zoom = await map.getSource("assembly").getClusterExpansionZoom(feature.properties.cluster_id);
    map.easeTo({ center: feature.geometry.coordinates, zoom });
  });
}

// --- Kullanıcının noktaları ---
const asGeoJSON = () => ({
  type: "FeatureCollection",
  features: points.map((p) => ({ type: "Feature", properties: { id: p.id, name: p.name }, geometry: { type: "Point", coordinates: [p.lon, p.lat] } })),
});

async function loadPoints() {
  const data = await host.api("points");
  points = data.points;
  $("#point-edit select").replaceChildren(...data.kinds.map((kind) => new Option(t(kind), kind)));
  map?.getSource("points")?.setData(asGeoJSON());
}

async function addPoints(opened) {
  try { await loadPoints(); } catch { host.notice(t("Noktaların yüklenemedi."), 5000); }
  if (map !== opened) return;
  map.addSource("points", { type: "geojson", data: asGeoJSON() });
  map.addLayer({
    id: "points", type: "circle", source: "points",
    paint: { "circle-color": "#ffb238", "circle-stroke-color": "#1d1503", "circle-stroke-width": 3, "circle-radius": 10 },
  });
  map.addLayer({
    id: "points-name", type: "symbol", source: "points", minzoom: 9,
    layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans"], "text-size": 14, "text-offset": [0, 1.1], "text-anchor": "top", "text-allow-overlap": true, "text-max-width": 9 },
    paint: { "text-color": "#1d1503", "text-halo-color": "#fff", "text-halo-width": 2 },
  });
  map.on("click", "points", (e) => {
    const point = points.find((p) => p.id === e.features[0].properties.id);
    if (point) openPoint(point);
  });
}

function openPoint(point) {
  showPlace([point.lon, point.lat], point.name, t(point.kind), () => editPoint(point));
}

function showList() {
  $("#points-empty").hidden = points.length > 0;
  $("#points ul").replaceChildren(...points.map((point) => {
    const li = document.createElement("li");
    const button = document.createElement("button");
    const small = document.createElement("small");
    small.textContent = t(point.kind);
    button.append(point.name, small);
    button.onclick = () => {
      $("#points").close();
      map.jumpTo({ center: [point.lon, point.lat], zoom: Math.max(map.getZoom(), 15) });
      openPoint(point);
    };
    li.append(button);
    return li;
  }));
  $("#points").showModal();
}

function hidePlace() {
  marker?.remove();
  shown = undefined;
}

let picked; // konumu seçilmekte olan nokta
function pick(point) {
  picked = point;
  hidePlace();
  $("#picker").hidden = false;
  if (point.id) map.jumpTo({ center: [point.lon, point.lat], zoom: Math.max(map.getZoom(), 15) });
}

function editPoint(point) {
  picked = point;
  const edit = $("#point-edit form");
  edit.elements.name.value = point.name ?? "";
  edit.elements.kind.value = point.kind ?? edit.elements.kind.options[0]?.value;
  $("#point-more").hidden = !point.id;
  $("#point-edit").showModal();
}

$("#my-points").onclick = showList;
$("#points-close").onclick = () => $("#points").close();
$("#point-new").onclick = () => { $("#points").close(); pick({}); };
$("#pick-cancel").onclick = () => { $("#picker").hidden = true; };
$("#pick-ok").onclick = () => {
  const { lng, lat } = map.getCenter();
  $("#picker").hidden = true;
  editPoint({ ...picked, lat, lon: lng });
};
$("#point-cancel").onclick = () => $("#point-edit").close();
$("#point-move").onclick = () => { $("#point-edit").close(); pick(picked); };
$("#point-delete").onclick = async () => {
  if (!await host.ask(t("\"{ad}\" silinsin mi? Geri alınamaz.", { ad: picked.name }), t("Sil"))) return;
  try { await host.api("points/" + picked.id, "DELETE"); await loadPoints(); }
  catch { host.notice(t("Nokta silinemedi."), 5000); return; }
  hidePlace();
  $("#point-edit").close();
};
$("#point-edit form").onsubmit = async (e) => {
  e.preventDefault();
  const { name, kind } = e.target.elements;
  const body = { name: name.value.trim(), kind: kind.value, lat: picked.lat, lon: picked.lon };
  if (!body.name) { name.value = ""; name.reportValidity(); return; }
  try {
    const saved = await host.api(picked.id ? "points/" + picked.id : "points", picked.id ? "PUT" : "POST", body);
    await loadPoints();
    $("#point-edit").close();
    openPoint(saved);
  } catch { $("#point-edit").close(); host.notice(t("Nokta kaydedilemedi."), 5000); }
};

function showPlace(point, name, detail, onEdit) {
  shown = [point, name, detail, onEdit];
  if (!map) return;
  const box = document.createElement("div");
  const title = document.createElement("b");
  const small = document.createElement("small");
  title.textContent = name;
  small.textContent = detail;
  box.append(title, small);
  if (onEdit) {
    const button = document.createElement("button");
    button.textContent = t("Düzenle");
    button.onclick = onEdit;
    box.append(button);
  }
  marker?.remove();
  marker = new maplibregl.Marker({ color: "#c22f16" }).setLngLat(point)
    .setPopup(new maplibregl.Popup({ offset: 36, closeButton: false }).setDOMContent(box)).addTo(map);
  marker.togglePopup();
}

// --- Yer arama ---
const form = $("#place-search");
const list = $("#place-results");
let timer;
let latest = 0;

async function search() {
  const q = form.q.value.trim();
  const request = ++latest;
  if (q.length < 2) { list.hidden = true; return []; }
  let items = null;
  try { items = await (await fetch("api/places?" + new URLSearchParams({ q }))).json(); } catch { /* aşağıda gösterilir */ }
  if (request !== latest) return [];
  list.hidden = false;
  if (!items?.length) {
    const li = document.createElement("li");
    li.className = "none";
    li.textContent = items ? t("Yer bulunamadı.") : t("Arama yapılamadı.");
    list.replaceChildren(li);
    return [];
  }
  list.replaceChildren(...items.map((place) => {
    const li = document.createElement("li");
    const button = document.createElement("button");
    const detail = document.createElement("small");
    button.type = "button";
    detail.textContent = describe(place);
    button.append(place.name, detail);
    button.onclick = () => go(place);
    li.append(button);
    return li;
  }));
  return items;
}

const describe = (place) => [t(place.kind), place.area, english ? place.country_en : place.country].filter(Boolean).join(" · ");

function go(place) {
  clearTimeout(timer);
  latest++;
  list.hidden = true;
  form.q.blur();
  map.jumpTo({ center: [place.lon, place.lat], zoom: ZOOM[place.kind] ?? 16 });
  showPlace([place.lon, place.lat], place.name, describe(place));
}

form.q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(search, 250); });
form.onsubmit = async (e) => {
  e.preventDefault();
  clearTimeout(timer);
  const items = await search();
  if (items.length) go(items[0]);
};
function showAssembly() {
  const on = $("#assembly").getAttribute("aria-pressed") === "true";
  for (const id of ["assembly", "assembly-name", "assembly-cluster", "assembly-count"])
    if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
}
$("#assembly").onclick = () => {
  $("#assembly").setAttribute("aria-pressed", $("#assembly").getAttribute("aria-pressed") !== "true");
  showAssembly();
};

// --- GPS ---
$("#locate").onclick = async () => {
  $("#locate").disabled = true;
  try {
    const p = await host.api("position");
    if (p.durum === "var") {
      host.notice("");
      map?.jumpTo({ center: [p.lon, p.lat], zoom: Math.max(map.getZoom(), 15) });
      showPlace([p.lon, p.lat], t("Buradasın"), p.hata ? t("Yaklaşık {n} m hata payı", { n: p.hata }) : t("GPS konumu"));
    } else {
      host.notice(t({ "alici-yok": "GPS alıcısı bulunamadı. Takılı mı?", araniyor: "Uydu aranıyor. Açık havada birkaç dakika sürebilir." }[p.durum] ?? "GPS servisi çalışmıyor."), 6000);
    }
  } catch { host.notice(t("Konum alınamadı."), 5000); }
  $("#locate").disabled = false;
};

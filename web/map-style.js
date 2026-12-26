// Protomaps şemasına göre sade, gün ışığında okunur stil.
// "glyphs" yok: yazılar cihazdaki yazı tipiyle çizilir, yazı tipi dosyası taşınmaz.
const FONT = ["Noto Sans"];
const z = (...stops) => ["interpolate", ["exponential", 1.5], ["zoom"], ...stops];
const is = (...kinds) => ["match", ["get", "kind"], kinds, true, false];
const detail = (...kinds) => ["match", ["get", "kind_detail"], kinds, true, false];
const name = ["coalesce", ...(Dil.english ? [["get", "name:en"]] : [["get", "name:tr"], ["get", "name:en"]]), ["get", "name"]];
const halo = { "text-halo-color": "#fff", "text-halo-width": 1.6 };

export function mapStyle(url) {
  const layer = (id, type, sourceLayer, rest) => ({ id, type, source: "harita", "source-layer": sourceLayer, ...rest });
  const far = (name) => ({
    id: "far-" + name, type: "fill", source: "kaba", "source-layer": name, minzoom: 7, filter: ["==", ["geometry-type"], "Polygon"],
    paint: { "fill-color": { earth: "#f4f3ec", landcover: "#dcebcd", water: "#a3cbe3" }[name], "fill-opacity": name === "landcover" ? 0.5 : 1 },
  });
  const road = (id, filter, color, width, minzoom) => layer(id, "line", "roads", {
    minzoom, filter,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": color, "line-width": width },
  });
  const place = (id, filter, minzoom, maxzoom, size, color = "#1f2523") => layer(id, "symbol", "places", {
    minzoom, maxzoom, filter,
    layout: { "text-field": name, "text-font": FONT, "text-size": size, "text-max-width": 8, "symbol-sort-key": ["-", ["coalesce", ["get", "population_rank"], 0]] },
    paint: { "text-color": color, ...halo },
  });
  const mid = detail("secondary", "tertiary");
  const major = ["any", is("highway"), detail("trunk", "primary")];
  const minor = ["all", is("minor_road"), ["!", mid]];
  const polygon = ["==", ["geometry-type"], "Polygon"];
  return {
    version: 8,
    sources: {
      kaba: { type: "vector", tiles: [url], maxzoom: 6 },
      harita: { type: "vector", tiles: [url], maxzoom: 15, attribution: `© ${Dil.t("OpenStreetMap katkıcıları")}, Protomaps` },
    },
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#a3cbe3" } },
      ...["earth", "landcover", "water"].map(far), // seçilmeyen ülkeler yakında da boş kalmasın
      layer("earth", "fill", "earth", { paint: { "fill-color": "#f4f3ec" } }),
      layer("landcover", "fill", "landcover", {
        filter: is("forest", "grassland", "scrub", "glacier"),
        paint: { "fill-color": ["match", ["get", "kind"], "forest", "#c9dfbd", "glacier", "#ffffff", "#dcebcd"], "fill-opacity": 0.8 },
      }),
      layer("green", "fill", "landuse", {
        filter: is("wood", "forest", "grass", "grassland", "meadow", "scrub", "park", "national_park", "nature_reserve", "wetland"),
        paint: { "fill-color": ["match", ["get", "kind"], ["wood", "forest"], "#c9dfbd", "wetland", "#d3e5df", "#dcebcd"], "fill-opacity": 0.8 },
      }),
      layer("residential", "fill", "landuse", { filter: is("residential"), paint: { "fill-color": "#e7e4da" } }),
      layer("public", "fill", "landuse", {
        minzoom: 12, filter: is("hospital", "school", "university", "college"),
        paint: { "fill-color": ["match", ["get", "kind"], "hospital", "#f6d5cf", "#ece3c4"] },
      }),
      layer("water", "fill", "water", { filter: polygon, paint: { "fill-color": "#a3cbe3" } }),
      layer("waterway", "line", "water", { minzoom: 9, filter: is("river", "stream", "canal"), paint: { "line-color": "#8fbcd8", "line-width": z(9, 0.6, 16, 4) } }),
      layer("building", "fill", "buildings", { minzoom: 14, paint: { "fill-color": "#d5d0c3", "fill-outline-color": "#bbb5a6" } }),
      road("path", is("path"), "#a69d88", z(13, 0.6, 18, 3), 13),
      road("minor-case", minor, "#c3bcab", z(13, 1.4, 18, 15), 13),
      road("minor", minor, "#ffffff", z(12, 0.5, 13, 0.8, 18, 12), 12),
      road("tertiary-case", mid, "#b9a568", z(9, 0.8, 18, 21), 9),
      road("tertiary", mid, "#ffeeb0", z(9, 0.4, 12, 1.6, 18, 17), 9),
      road("major-case", major, "#a8622c", z(5, 0.8, 12, 4, 18, 25), 4),
      road("major", major, "#f8b26a", z(5, 0.4, 12, 2.6, 18, 20), 4),
      road("rail", is("rail"), "#777", z(10, 0.6, 18, 3), 10),
      layer("boundary", "line", "boundaries", {
        filter: is("country", "region"),
        paint: { "line-color": "#80688f", "line-width": ["match", ["get", "kind"], "country", 2, 0.8], "line-dasharray": [3, 2] },
      }),
      layer("road-name", "symbol", "roads", {
        minzoom: 14, filter: ["all", ["has", "name"], ["!", is("rail")]],
        layout: { "symbol-placement": "line", "text-field": name, "text-font": FONT, "text-size": z(14, 11, 18, 15) },
        paint: { "text-color": "#3d3a32", ...halo },
      }),
      layer("poi", "symbol", "pois", {
        minzoom: 15, filter: is("hospital", "clinic", "pharmacy", "police", "fire_station", "school", "university", "park", "townhall", "bus_station", "station", "fuel"),
        layout: { "text-field": name, "text-font": FONT, "text-size": 12, "text-max-width": 8, "symbol-sort-key": ["coalesce", ["get", "min_zoom"], 15] },
        paint: { "text-color": ["match", ["get", "kind"], ["hospital", "clinic", "pharmacy"], "#b3261e", "park", "#37652a", "#5a4a78"], ...halo },
      }),
      place("village", ["any", is("neighbourhood", "macrohood"), detail("village", "hamlet", "suburb")], 12, 17, 13, "#48504b"),
      place("town", detail("town"), 8, 15, z(8, 12, 14, 18)),
      place("city", detail("city"), 4, 13, z(5, 12, 11, 22)),
      place("country", is("country"), 1, 6, z(1, 11, 5, 18), "#5c4a69"),
    ],
  };
}

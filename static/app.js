const state = {
  horizonLayer: null,
  horizonBins: [],
  selectedHorizonBin: null,
  intersectLine: null,
  intersectMarker: null,
  lineDrawMode: false,
  maxLocalTileZoom: 6,
  mapSource: "local",
  nativeTileZoom: 6,
  baseLayer: null,
  terrainProfile: null,
};

const map = L.map("map", {
  maxBounds: [[-85, -180], [85, 180]],
  maxBoundsViscosity: 1.0,
  preferCanvas: true,
  zoomAnimation: false,
  fadeAnimation: false,
  markerZoomAnimation: false,
}).setView([36.1699, -115.1398], 5);

const localTileLayer = L.tileLayer("/tiles/{z}/{x}/{y}.png", {
  maxZoom: 19,
  maxNativeZoom: 6,
  noWrap: true,
  updateWhenIdle: true,
  updateWhenZooming: false,
  updateInterval: 300,
  keepBuffer: 1,
  attribution: "Local raster tiles",
});

const onlineOsmTileLayer = L.tileLayer("/online-tiles/osm/{z}/{x}/{y}.png", {
  maxZoom: 19,
  maxNativeZoom: 19,
  noWrap: true,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
});

const onlineTopoTileLayer = L.tileLayer("/online-tiles/topo/{z}/{x}/{y}.png", {
  maxZoom: 17,
  maxNativeZoom: 17,
  noWrap: true,
  attribution:
    'Map data: &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, SRTM | style via proxy',
});

let localTileErrors = 0;
localTileLayer.on("tileerror", () => {
  localTileErrors += 1;
  if (localTileErrors < 8) return;
  setStatus("Local high-zoom tiles not ready yet; zoom out or wait for download to finish.");
  ensureVisibleLocalTiles();
});

localTileLayer.addTo(map);

function setMapSource(source) {
  const next = ["online-osm", "online-topo"].includes(source) ? source : "local";
  state.mapSource = next;

  [localTileLayer, onlineOsmTileLayer, onlineTopoTileLayer].forEach((layer) => {
    if (map.hasLayer(layer)) map.removeLayer(layer);
  });

  if (next === "online-osm" || next === "online-topo") {
    if (next === "online-topo") {
      onlineTopoTileLayer.addTo(map);
      state.baseLayer = onlineTopoTileLayer;
      map.setMaxZoom(17);
      setMapSourceLabel("online topographic");
      setStatus("Using online topographic tiles (native max zoom z17)");
    } else {
      onlineOsmTileLayer.addTo(map);
      state.baseLayer = onlineOsmTileLayer;
      map.setMaxZoom(19);
      setMapSourceLabel("online OSM streets");
      setStatus("Using online OSM tiles (native max zoom z19)");
    }
    return;
  }

  localTileLayer.addTo(map);
  state.baseLayer = localTileLayer;
  setMapSourceLabel("local PNG tiles");
  map.setMaxZoom(19);
  loadTileCapabilities().then(() => ensureVisibleLocalTiles());
}

const observerMarker = L.marker([36.1699, -115.1398], { draggable: true }).addTo(map);

function setStatus(text) {
  document.getElementById("status").textContent = text;
}

function setMapSourceLabel(text) {
  const node = document.getElementById("map-source-active");
  if (node) node.textContent = `Map source: ${text}`;
}

function setLineMode(enabled) {
  state.lineDrawMode = enabled;
  const btn = document.getElementById("line-mode-btn");
  btn.textContent = `Line Draw Mode: ${enabled ? "On" : "Off"}`;
}

function setProbe(text) {
  document.getElementById("probe").textContent = text;
}

function wrapLon(lon) {
  return ((((lon + 180) % 360) + 360) % 360) - 180;
}

function lonToTileX(lon, zoom) {
  const n = 2 ** zoom;
  return Math.floor(((wrapLon(lon) + 180) / 360) * n);
}

function latToTileY(lat, zoom) {
  const clamped = Math.max(-85.0511, Math.min(85.0511, lat));
  const latRad = deg2rad(clamped);
  const n = 2 ** zoom;
  return Math.floor((1 - Math.asinh(Math.tan(latRad)) / Math.PI) * 0.5 * n);
}

async function ensureVisibleLocalTiles() {
  if (state.mapSource !== "local") return;
  const center = map.getCenter();
  let startZoom = Math.min(map.getZoom(), state.maxLocalTileZoom);

  const tileExists = async (z, x, y) => {
    const max = 2 ** z;
    if (y < 0 || y >= max) return false;
    const wrappedX = ((x % max) + max) % max;
    const url = `/tiles/${z}/${wrappedX}/${y}.png`;
    try {
      const res = await fetch(url, { cache: "no-store" });
      return res.ok && (res.headers.get("content-type") || "").includes("image");
    } catch {
      return false;
    }
  };

  const viewHasTiles = async (z) => {
    const cx = lonToTileX(center.lng, z);
    const cy = latToTileY(center.lat, z);
    const checks = [];
    for (let dx = -1; dx <= 1; dx += 1) {
      for (let dy = -1; dy <= 1; dy += 1) {
        checks.push(tileExists(z, cx + dx, cy + dy));
      }
    }
    const results = await Promise.all(checks);
    return results.every(Boolean);
  };

  while (startZoom >= 0) {
    try {
      if (await viewHasTiles(startZoom)) {
        if (state.nativeTileZoom !== startZoom) {
          state.nativeTileZoom = startZoom;
          localTileLayer.options.maxNativeZoom = startZoom;
          localTileLayer.redraw();
        }
        if (map.getZoom() > startZoom) {
          setStatus(`Using local tiles up to z${startZoom} here; higher zoom is upscaled until download catches up`);
        } else {
          setStatus(`Using local tiles up to z${startZoom}`);
        }
        return;
      }
    } catch {
      // ignore and keep trying lower zoom
    }
    startZoom -= 1;
  }
  setStatus("No local tiles found at current location. Verify ARCTAN_TILE_DIR and tile download status.");
}

async function loadTileCapabilities() {
  if (state.mapSource !== "local") return;
  try {
    const res = await fetch("/api/v1/capabilities", { cache: "no-store" });
    if (!res.ok) return;
    const caps = await res.json();
    const localTiles = caps.local_tiles || {};
    const zooms = Array.isArray(localTiles.available_zooms)
      ? localTiles.available_zooms.filter((z) => Number.isInteger(z))
      : [];
    if (!zooms.length) return;
    const maxZoom = Math.max(...zooms);
    state.maxLocalTileZoom = maxZoom;
    localTileLayer.options.maxNativeZoom = Math.min(state.nativeTileZoom, maxZoom);
    if (map.getZoom() > maxZoom) {
      map.setZoom(maxZoom);
    }
  } catch {
    // leave defaults
  }
}

function deg2rad(value) {
  return (value * Math.PI) / 180;
}

function rad2deg(value) {
  return (value * 180) / Math.PI;
}

function bearingFromTo(lat1, lon1, lat2, lon2) {
  const phi1 = deg2rad(lat1);
  const phi2 = deg2rad(lat2);
  const lam1 = deg2rad(lon1);
  const lam2 = deg2rad(lon2);
  const y = Math.sin(lam2 - lam1) * Math.cos(phi2);
  const x =
    Math.cos(phi1) * Math.sin(phi2) -
    Math.sin(phi1) * Math.cos(phi2) * Math.cos(lam2 - lam1);
  return (rad2deg(Math.atan2(y, x)) + 360) % 360;
}

function angularDiffDeg(a, b) {
  let d = Math.abs(a - b) % 360;
  if (d > 180) d = 360 - d;
  return d;
}

function clearIntersectionWidgets() {
  state.selectedHorizonBin = null;
  if (state.intersectLine) {
    map.removeLayer(state.intersectLine);
    state.intersectLine = null;
  }
  if (state.intersectMarker) {
    map.removeLayer(state.intersectMarker);
    state.intersectMarker = null;
  }
}

function findNearestHorizonBinByBearing(targetBearing) {
  if (!state.horizonBins.length) return null;
  let best = null;
  for (const bin of state.horizonBins) {
    const diff = angularDiffDeg(targetBearing, bin.azimuth_deg);
    if (!best || diff < best.diff) {
      best = { diff, bin };
    }
  }
  return best ? best.bin : null;
}

function intersectionTooltipText(bin) {
  const poi = observerMarker.getLatLng();
  const bearing = bearingFromTo(poi.lat, poi.lng, bin.peak_lat, bin.peak_lon);
  return `bearing ${bearing.toFixed(1)}deg | horizon angle ${bin.terrain_horizon_angle_deg.toFixed(2)}deg | peak dist ${bin.peak_distance_km === null ? "n/a" : bin.peak_distance_km.toFixed(2)}km | peak elev ${bin.peak_elevation_m === null ? "n/a" : bin.peak_elevation_m.toFixed(0)}m`;
}

function renderIntersectionWidgets(bin) {
  if (!bin) return;
  state.selectedHorizonBin = bin;
  const poi = observerMarker.getLatLng();
  const hit = L.latLng(bin.peak_lat, bin.peak_lon);

  if (!state.intersectLine) {
    state.intersectLine = L.polyline([poi, hit], {
      color: "#ffd36b",
      weight: 2,
      opacity: 0.95,
      dashArray: "7 5",
    }).addTo(map);
  } else {
    state.intersectLine.setLatLngs([poi, hit]);
  }

  if (!state.intersectMarker) {
    state.intersectMarker = L.marker(hit, {
      draggable: true,
      icon: L.divIcon({
        className: "intersection-handle",
        html: '<div style="width:12px;height:12px;border-radius:50%;background:#ffd36b;border:1px solid #2f343a"></div>',
        iconSize: [12, 12],
        iconAnchor: [6, 6],
      }),
    }).addTo(map);
    state.intersectMarker.on("drag", () => {
      const p = state.intersectMarker.getLatLng();
      const o = observerMarker.getLatLng();
      const bearing = bearingFromTo(o.lat, o.lng, p.lat, p.lng);
      const snap = findNearestHorizonBinByBearing(bearing);
      if (snap) {
        renderIntersectionWidgets(snap);
      }
    });
  } else {
    state.intersectMarker.setLatLng(hit);
  }

  const tooltip = intersectionTooltipText(bin);
  state.intersectMarker.bindTooltip(tooltip, { direction: "top", opacity: 0.95 });
  state.intersectLine.bindTooltip(tooltip, { sticky: true, opacity: 0.95 });
  setProbe(tooltip);
}

function setIntersectionFromMapPoint(latlng) {
  const o = observerMarker.getLatLng();
  const bearing = bearingFromTo(o.lat, o.lng, latlng.lat, latlng.lng);
  const bin = findNearestHorizonBinByBearing(bearing);
  if (bin) {
    renderIntersectionWidgets(bin);
  }
}

function setObserverLocation(lat, lon, panMap = false) {
  const wrappedLon = wrapLon(lon);
  document.getElementById("obs-lat").value = lat.toFixed(8);
  document.getElementById("obs-lon").value = wrappedLon.toFixed(8);
  observerMarker.setLatLng([lat, wrappedLon]);
  if (state.selectedHorizonBin) {
    renderIntersectionWidgets(state.selectedHorizonBin);
  }
  if (panMap) {
    map.panTo([lat, wrappedLon]);
  }
}

function exportHorizonCsv() {
  if (!state.horizonBins.length) {
    setStatus("No horizon data to export. Compute horizon splat first.");
    return;
  }

  const poi = observerMarker.getLatLng();
  const poiLat = poi.lat;
  const poiLon = wrapLon(poi.lng);
  const poiHeight = Number(document.getElementById("obs-height").value);
  const rows = [
    [
      "poi_lat",
      "poi_lon",
      "poi_height_m",
      "azimuth_deg",
      "horizon_angle_deg",
      "peak_distance_km",
      "peak_elevation_m",
      "peak_lat",
      "peak_lon",
    ],
  ];

  for (const bin of state.horizonBins) {
    rows.push([
      poiLat.toFixed(8),
      poiLon.toFixed(8),
      Number.isFinite(poiHeight) ? poiHeight.toFixed(3) : "",
      bin.azimuth_deg,
      bin.terrain_horizon_angle_deg,
      bin.peak_distance_km,
      bin.peak_elevation_m,
      bin.peak_lat,
      bin.peak_lon,
    ]);
  }

  const csv = rows
    .map((r) =>
      r
        .map((v) => {
          const s = v === null || v === undefined ? "" : String(v);
          return s.includes(",") || s.includes("\"") || s.includes("\n")
            ? `"${s.replace(/"/g, '""')}"`
            : s;
        })
        .join(",")
    )
    .join("\n");

  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  const a = document.createElement("a");
  a.href = url;
  a.download = `horizon_arc_${stamp}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
  setStatus(`Exported ${state.horizonBins.length} arc datapoints to CSV`);
}

async function exportCurrentMapPng() {
  const mapNode = document.getElementById("map");
  if (!mapNode) {
    setStatus("Map container not found");
    return;
  }
  setStatus("Rendering map export...");

  const drawNode = (ctx, node, mapRect) => {
    const rect = node.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    const x = rect.left - mapRect.left;
    const y = rect.top - mapRect.top;
    ctx.drawImage(node, x, y, rect.width, rect.height);
  };

  const renderFromVisibleLayers = async () => {
    const mapRect = mapNode.getBoundingClientRect();
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(mapRect.width));
    canvas.height = Math.max(1, Math.round(mapRect.height));
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#252a30";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    const tileImgs = mapNode.querySelectorAll(".leaflet-tile-pane img.leaflet-tile");
    tileImgs.forEach((img) => {
      if (!img.complete || img.naturalWidth <= 0 || img.naturalHeight <= 0) return;
      drawNode(ctx, img, mapRect);
    });

    const paneCanvases = mapNode.querySelectorAll(".leaflet-overlay-pane canvas");
    paneCanvases.forEach((c) => {
      if (c.width <= 0 || c.height <= 0) return;
      drawNode(ctx, c, mapRect);
    });

    // Skip marker-pane raster icons to avoid cross-origin taint
    // from default Leaflet marker image assets.

    const svgs = mapNode.querySelectorAll(".leaflet-overlay-pane svg");
    const svgDraws = [];
    svgs.forEach((svg) => {
      const rect = svg.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const xml = new XMLSerializer().serializeToString(svg);
      const data = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(xml)}`;
      const x = rect.left - mapRect.left;
      const y = rect.top - mapRect.top;
      svgDraws.push(
        new Promise((resolve) => {
          const img = new Image();
          img.onload = () => {
            ctx.drawImage(img, x, y, rect.width, rect.height);
            resolve();
          };
          img.onerror = () => resolve();
          img.src = data;
        })
      );
    });
    if (svgDraws.length) {
      await Promise.all(svgDraws);
    }

    const drawPointMarker = (latlng, fill, stroke, radius) => {
      if (!latlng) return;
      const p = map.latLngToContainerPoint(latlng);
      if (p.x < -20 || p.y < -20 || p.x > canvas.width + 20 || p.y > canvas.height + 20) return;
      ctx.beginPath();
      ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = stroke;
      ctx.stroke();
    };

    drawPointMarker(observerMarker.getLatLng(), "#ffcf66", "#2f343a", 6);
    if (state.intersectMarker && typeof state.intersectMarker.getLatLng === "function") {
      drawPointMarker(state.intersectMarker.getLatLng(), "#ffd36b", "#2f343a", 5);
    }

    return canvas;
  };

  const renderWithLeafletImage = () =>
    new Promise((resolve, reject) => {
      if (typeof leafletImage === "undefined") {
        reject(new Error("leaflet-image unavailable"));
        return;
      }
      leafletImage(map, (err, canvas) => {
        if (err || !canvas) {
          reject(err || new Error("leaflet-image failed"));
          return;
        }
        resolve(canvas);
      });
    });

  let canvas;
  try {
    canvas = await renderFromVisibleLayers();
  } catch {
    try {
      canvas = await renderWithLeafletImage();
    } catch {
      if (typeof html2canvas === "undefined") {
        setStatus("Map export dependency missing");
        return;
      }
      canvas = await html2canvas(mapNode, {
        useCORS: true,
        allowTaint: false,
        backgroundColor: null,
        logging: false,
        scale: 1,
      });
    }
  }

  let dataUrl;
  try {
    dataUrl = canvas.toDataURL("image/png");
  } catch {
    setStatus("Map export blocked by cross-origin tiles. Use Local PNG or proxied online tiles.");
    return;
  }
  const stamp = new Date().toISOString().replace(/[:.]/g, "-");
  const a = document.createElement("a");
  a.href = dataUrl;
  a.download = `horizon_map_${stamp}.png`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setStatus("Exported current map view to PNG");
}

function syncObserverFromInputs() {
  const typedLat = Number(document.getElementById("obs-lat").value);
  const typedLon = Number(document.getElementById("obs-lon").value);
  const markerLL = observerMarker.getLatLng();
  const obsLat = Number.isFinite(typedLat) ? Math.max(-85, Math.min(85, typedLat)) : markerLL.lat;
  const obsLon = Number.isFinite(typedLon) ? wrapLon(typedLon) : wrapLon(markerLL.lng);
  setObserverLocation(obsLat, obsLon, false);
}

function getHorizonPayload() {
  const obsLL = observerMarker.getLatLng();
  return {
    observer: {
      lat: obsLL.lat,
      lon: wrapLon(obsLL.lng),
      height_m: Number(document.getElementById("obs-height").value),
    },
    sampling: {
      azimuth_step_deg: Number(document.getElementById("horizon-az-step").value),
      refraction_coeff: 0.0,
    },
  };
}

function getProfileTarget() {
  if (state.intersectMarker && typeof state.intersectMarker.getLatLng === "function") {
    const ll = state.intersectMarker.getLatLng();
    return { lat: ll.lat, lon: wrapLon(ll.lng) };
  }
  if (state.selectedHorizonBin && state.selectedHorizonBin.peak_lat !== null && state.selectedHorizonBin.peak_lon !== null) {
    return { lat: state.selectedHorizonBin.peak_lat, lon: state.selectedHorizonBin.peak_lon };
  }
  return null;
}

async function loadTerrainProfile() {
  const obsLL = observerMarker.getLatLng();
  const target = getProfileTarget();
  if (!target) {
    throw new Error("Set a horizon intersection first");
  }

  const payload = {
    observer: {
      lat: obsLL.lat,
      lon: wrapLon(obsLL.lng),
      height_m: Number(document.getElementById("obs-height").value),
    },
    target,
    sampling: {
      refraction_coeff: 0.0,
    },
  };

  const res = await fetch("/api/v1/terrain-profile", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || "terrain profile failed");
  }
  const data = await res.json();
  state.terrainProfile = data;
  return data;
}

function drawProfileChartOnCanvas(canvas, profile) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#1f242b";
  ctx.fillRect(0, 0, w, h);

  const padding = { left: 56, right: 20, top: 18, bottom: 34 };
  const plotW = w - padding.left - padding.right;
  const plotH = h - padding.top - padding.bottom;

  const samples = profile.samples || [];
  if (!samples.length) return;

  const xs = samples.map((s) => s.distance_m / 1000);
  const terrainYs = samples.map((s) => s.terrain_elevation_m);
  const apparentTerrainYs = samples.map((s) => s.apparent_elevation_m ?? s.terrain_elevation_m);
  const losYs = samples.map((s) => s.line_of_sight_m);
  const losAppYs = samples.map((s) => s.line_of_sight_apparent_m ?? s.line_of_sight_m);
  const yMin = Math.min(...terrainYs, ...apparentTerrainYs, ...losYs, ...losAppYs);
  const yMax = Math.max(...terrainYs, ...apparentTerrainYs, ...losYs, ...losAppYs);
  const yPad = Math.max(10, (yMax - yMin) * 0.08);
  const y0 = yMin - yPad;
  const y1 = yMax + yPad;
  const xMax = Math.max(...xs);

  const sx = (x) => padding.left + (x / Math.max(0.001, xMax)) * plotW;
  const sy = (y) => padding.top + ((y1 - y) / Math.max(0.001, y1 - y0)) * plotH;

  ctx.strokeStyle = "#475161";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 5; i += 1) {
    const yy = padding.top + (i / 5) * plotH;
    ctx.beginPath();
    ctx.moveTo(padding.left, yy);
    ctx.lineTo(w - padding.right, yy);
    ctx.stroke();
  }

  ctx.fillStyle = "#b8c1cd";
  ctx.font = "11px Segoe UI";
  for (let i = 0; i <= 5; i += 1) {
    const v = y1 - ((y1 - y0) * i) / 5;
    const yy = padding.top + (i / 5) * plotH;
    ctx.fillText(`${v.toFixed(0)}m`, 8, yy + 4);
  }

  const xTickCount = 6;
  ctx.textAlign = "center";
  for (let i = 0; i <= xTickCount; i += 1) {
    const xKm = (xMax * i) / xTickCount;
    const xx = sx(xKm);

    ctx.strokeStyle = "#3a4350";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(xx, padding.top);
    ctx.lineTo(xx, h - padding.bottom);
    ctx.stroke();

    ctx.strokeStyle = "#b8c1cd";
    ctx.beginPath();
    ctx.moveTo(xx, h - padding.bottom);
    ctx.lineTo(xx, h - padding.bottom + 4);
    ctx.stroke();

    const label = xMax < 10 ? xKm.toFixed(1) : xKm.toFixed(0);
    ctx.fillText(label, xx, h - padding.bottom + 16);
  }
  ctx.textAlign = "start";

  ctx.beginPath();
  samples.forEach((s, i) => {
    const x = sx(s.distance_m / 1000);
    const y = sy(s.apparent_elevation_m ?? s.terrain_elevation_m);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#7db0ff";
  ctx.lineWidth = 2;
  ctx.stroke();

  ctx.beginPath();
  samples.forEach((s, i) => {
    const x = sx(s.distance_m / 1000);
    const y = sy(s.terrain_elevation_m);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#86a38c";
  ctx.lineWidth = 1;
  ctx.setLineDash([3, 3]);
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.beginPath();
  samples.forEach((s, i) => {
    const x = sx(s.distance_m / 1000);
    const y = sy(s.line_of_sight_m);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#ffd36b";
  ctx.lineWidth = 2;
  ctx.setLineDash([]);
  ctx.stroke();

  ctx.beginPath();
  samples.forEach((s, i) => {
    const x = sx(s.distance_m / 1000);
    const y = sy(s.line_of_sight_apparent_m ?? s.line_of_sight_m);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#f28d8d";
  ctx.lineWidth = 1.2;
  ctx.setLineDash([5, 4]);
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.fillStyle = "#d0d7e1";
  ctx.fillText("distance (km)", w / 2 - 30, h - 10);
}

function createProfileTab() {
  const profileWin = window.open("about:blank", "_blank");
  if (!profileWin) {
    throw new Error("Pop-up blocked. Allow pop-ups for this site.");
  }
  profileWin.document.open();
  profileWin.document.write(`<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Terrain Profile</title>
    <style>
      body { margin: 0; background: #1f242b; color: #d0d7e1; font-family: Segoe UI, sans-serif; }
      .wrap { padding: 12px; }
      h1 { margin: 0 0 8px 0; font-size: 18px; }
      #summary { margin: 0 0 10px 0; font-size: 12px; color: #b8c1cd; }
      .legend { margin: 0 0 10px 0; padding: 8px; border: 1px solid #3f4753; border-radius: 6px; background: #252b33; font-size: 12px; color: #c6cfda; }
      .legend-row { display: flex; align-items: center; gap: 8px; margin: 4px 0; }
      .swatch { width: 18px; height: 0; border-top: 3px solid #7db0ff; }
      .swatch.apparent-los { border-top-color: #f28d8d; border-top-style: dashed; }
      .swatch.geo-los { border-top-color: #ffd36b; }
      .swatch.raw { border-top-color: #86a38c; border-top-style: dashed; border-top-width: 2px; }
      canvas { width: 100%; max-width: 1200px; height: 360px; border: 1px solid #505a66; border-radius: 6px; background: #1f242b; }
    </style>
  </head>
  <body>
    <div class="wrap">
      <h1>Terrain Profile</h1>
      <p id="summary">Loading...</p>
      <div class="legend">
        <div class="legend-row"><span class="swatch"></span><span>Blue: Terrain as it appears over distance (includes Earth curvature)</span></div>
        <div class="legend-row"><span class="swatch raw"></span><span>Green dashed: Raw ground elevation</span></div>
        <div class="legend-row"><span class="swatch geo-los"></span><span>Yellow: Straight line from POI to target</span></div>
        <div class="legend-row"><span class="swatch apparent-los"></span><span>Red dashed: Curvature-adjusted line-of-sight check</span></div>
      </div>
      <canvas id="profile-canvas" width="1200" height="360"></canvas>
    </div>
  </body>
</html>`);
  profileWin.document.close();
  return profileWin;
}

function renderProfileInTab(profileWin, profile) {
  if (!profileWin || profileWin.closed) return;
  const peak = profile.peak || {};
  const hit = profile.redline_intersection || peak;
  const summaryNode = profileWin.document.getElementById("summary");
  const cappedText = profile.target_within_horizon ? "within physical horizon" : "target capped at physical horizon";
  summaryNode.textContent =
    `Direction ${profile.bearing_deg.toFixed(1)} deg | Path ${profile.distance_km.toFixed(2)} km (${cappedText}) | Target elevation ${profile.target.terrain_elevation_m.toFixed(0)} m (appears as ${profile.target.apparent_elevation_m.toFixed(0)} m) | First red-line block at ${
      hit.distance_m !== undefined ? (hit.distance_m / 1000).toFixed(2) : "n/a"
    } km, angle ${
      hit.elevation_angle_deg !== undefined ? hit.elevation_angle_deg.toFixed(2) : "n/a"
    } deg`;
  const canvas = profileWin.document.getElementById("profile-canvas");
  drawProfileChartOnCanvas(canvas, profile);
}

function pointToSegmentDistancePx(p, a, b) {
  const abx = b.x - a.x;
  const aby = b.y - a.y;
  const apx = p.x - a.x;
  const apy = p.y - a.y;
  const ab2 = abx * abx + aby * aby;
  if (ab2 <= 1e-6) {
    const dx = p.x - a.x;
    const dy = p.y - a.y;
    return { distance: Math.sqrt(dx * dx + dy * dy), t: 0 };
  }
  const t = Math.max(0, Math.min(1, (apx * abx + apy * aby) / ab2));
  const projX = a.x + t * abx;
  const projY = a.y + t * aby;
  const dx = p.x - projX;
  const dy = p.y - projY;
  return { distance: Math.sqrt(dx * dx + dy * dy), t };
}

function pickHorizonBinAtCursor(latlng, thresholdPx = 10) {
  const bins = state.horizonBins;
  if (!bins || bins.length < 2) return null;

  const cursor = map.latLngToContainerPoint(latlng);
  let best = null;

  for (let i = 0; i < bins.length; i += 1) {
    const aBin = bins[i];
    const bBin = bins[(i + 1) % bins.length];
    const aPt = map.latLngToContainerPoint([aBin.peak_lat, aBin.peak_lon]);
    const bPt = map.latLngToContainerPoint([bBin.peak_lat, bBin.peak_lon]);
    const { distance, t } = pointToSegmentDistancePx(cursor, aPt, bPt);
    if (!best || distance < best.distance) {
      best = {
        distance,
        bin: t < 0.5 ? aBin : bBin,
      };
    }
  }

  if (!best || best.distance > thresholdPx) return null;
  return best.bin;
}

function updateHorizonProbe(latlng) {
  const bin = pickHorizonBinAtCursor(latlng);
  if (!bin) {
    return;
  }
  setProbe(
    `bearing ${bin.azimuth_deg.toFixed(1)}deg | horizon angle ${bin.terrain_horizon_angle_deg.toFixed(2)}deg | peak dist ${bin.peak_distance_km === null ? "n/a" : bin.peak_distance_km.toFixed(2)}km | peak elev ${bin.peak_elevation_m === null ? "n/a" : bin.peak_elevation_m.toFixed(0)}m`
  );
}

async function computeHorizonSplat() {
  const payload = getHorizonPayload();
  const res = await fetch("/api/v1/horizon-splat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || "horizon splat failed");
  }

  const data = await res.json();
  state.horizonBins = (data.horizon_bins || []).filter((b) => b.peak_lat !== null && b.peak_lon !== null);

  if (state.horizonLayer) {
    map.removeLayer(state.horizonLayer);
  }
  clearIntersectionWidgets();

  state.horizonLayer = L.geoJSON(data.horizon_splat_geojson, {
    style: {
      color: "#7db0ff",
      weight: 2,
      opacity: 0.95,
      fillColor: "#7db0ff",
      fillOpacity: 0.18,
    },
  }).addTo(map);

  if (data.peak) {
    setProbe(
      `peak bearing ${data.peak.azimuth_deg.toFixed(1)}deg | horizon angle ${data.peak.terrain_horizon_angle_deg.toFixed(2)}deg | peak dist ${data.peak.peak_distance_km === null ? "n/a" : data.peak.peak_distance_km.toFixed(2)}km | peak elev ${data.peak.peak_elevation_m === null ? "n/a" : data.peak.peak_elevation_m.toFixed(0)}m`
    );
  }

  if (state.horizonBins.length) {
    renderIntersectionWidgets(data.peak || state.horizonBins[0]);
  }

  setStatus(
    `Horizon splat ready | bins ${data.sampling.bins} | auto range ${data.sampling.effective_max_distance_km}km | step ${data.sampling.sample_step_m}m | terrain: ${data.terrain_mode}`
  );
}

observerMarker.on("dragend", () => {
  const ll = observerMarker.getLatLng();
  setObserverLocation(ll.lat, ll.lng, false);
});

map.on("click", (evt) => {
  if (state.lineDrawMode && state.horizonBins.length) {
    setIntersectionFromMapPoint(evt.latlng);
  } else {
    setObserverLocation(evt.latlng.lat, evt.latlng.lng, false);
  }
});

map.on("mousemove", (evt) => {
  updateHorizonProbe(evt.latlng);
});

document.getElementById("obs-lat").addEventListener("change", syncObserverFromInputs);
document.getElementById("obs-lon").addEventListener("change", syncObserverFromInputs);
const mapSourceSelect = document.getElementById("map-source");
mapSourceSelect.addEventListener("change", (evt) => {
  setMapSource(evt.target.value);
});

document.getElementById("horizon-btn").addEventListener("click", async () => {
  try {
    syncObserverFromInputs();
    const runLL = observerMarker.getLatLng();
    setObserverLocation(runLL.lat, runLL.lng, true);
    setStatus("Computing horizon splat...");
    await computeHorizonSplat();
    setLineMode(true);
  } catch (err) {
    setStatus(`Error: ${err.message}`);
  }
});

document.getElementById("profile-btn").addEventListener("click", async () => {
  let profileTab;
  try {
    profileTab = createProfileTab();
    setStatus("Computing terrain profile...");
    const profile = await loadTerrainProfile();
    renderProfileInTab(profileTab, profile);
    setStatus("Terrain profile ready");
  } catch (err) {
    if (profileTab && !profileTab.closed) {
      profileTab.close();
    }
    setStatus(`Error: ${err.message}`);
  }
});

setMapSource(mapSourceSelect.value);
loadTileCapabilities().then(() => ensureVisibleLocalTiles());

setInterval(() => {
  if (state.mapSource === "local") {
    loadTileCapabilities().then(() => ensureVisibleLocalTiles());
  }
}, 60000);

map.on("moveend zoomend", () => {
  if (state.mapSource === "local") {
    ensureVisibleLocalTiles();
  }
  if (state.mapSource === "online-osm" && map.getZoom() >= 19) {
    setStatus("Using online OSM tiles at native max zoom (z19)");
  }
  if (state.mapSource === "online-topo" && map.getZoom() >= 17) {
    setStatus("Using online topographic tiles at native max zoom (z17)");
  }
});

document.getElementById("line-mode-btn").addEventListener("click", () => {
  setLineMode(!state.lineDrawMode);
});

document.getElementById("export-csv-btn").addEventListener("click", () => {
  exportHorizonCsv();
});

document.getElementById("export-map-btn").addEventListener("click", async () => {
  try {
    await exportCurrentMapPng();
  } catch (err) {
    setStatus(`Map export failed: ${err.message}`);
  }
});

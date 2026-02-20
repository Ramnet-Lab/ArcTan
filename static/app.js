const state = {
  jobId: null,
  timelineBins: [],
  timeIndex: 0,
  geoLayer: null,
  trackLayer: null,
  satMarker: null,
  maskCanvas: null,
  currentMask: null,
};

const map = L.map("map").setView([39.7392, -104.9903], 8);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: "&copy; OpenStreetMap",
}).addTo(map);

const observerMarker = L.marker([39.7392, -104.9903], { draggable: true }).addTo(map);

function initMaskCanvas() {
  const canvas = document.createElement("canvas");
  canvas.style.position = "absolute";
  canvas.style.top = "0";
  canvas.style.left = "0";
  canvas.style.pointerEvents = "none";
  canvas.style.zIndex = "350";
  map.getPanes().overlayPane.appendChild(canvas);
  state.maskCanvas = canvas;
  resizeMaskCanvas();
}

function resizeMaskCanvas() {
  if (!state.maskCanvas) return;
  const size = map.getSize();
  state.maskCanvas.width = size.x;
  state.maskCanvas.height = size.y;
  redrawMaskCanvas();
}

function redrawMaskCanvas() {
  if (!state.maskCanvas) return;
  const ctx = state.maskCanvas.getContext("2d");
  ctx.clearRect(0, 0, state.maskCanvas.width, state.maskCanvas.height);
  if (!state.currentMask) return;

  const grid = state.currentMask.grid;
  const cols = grid.cols;
  ctx.fillStyle = "rgba(209, 31, 31, 0.45)";
  for (const idx of state.currentMask.visibleIndexes) {
    const row = Math.floor(idx / cols);
    const col = idx % cols;
    const minLat = grid.min_lat + row * grid.lat_step;
    const maxLat = minLat + grid.lat_step;
    const minLon = grid.min_lon + col * grid.lon_step;
    const maxLon = minLon + grid.lon_step;

    const pTopLeft = map.latLngToContainerPoint([maxLat, minLon]);
    const pBottomRight = map.latLngToContainerPoint([minLat, maxLon]);
    const width = pBottomRight.x - pTopLeft.x;
    const height = pBottomRight.y - pTopLeft.y;
    if (width <= 0 || height <= 0) continue;
    ctx.fillRect(pTopLeft.x, pTopLeft.y, width, height);
  }
}

map.on("move zoom", () => {
  redrawMaskCanvas();
});

map.on("resize", () => {
  resizeMaskCanvas();
});

initMaskCanvas();

function setObserverLocation(lat, lon, panMap = false) {
  document.getElementById("obs-lat").value = lat.toFixed(6);
  document.getElementById("obs-lon").value = lon.toFixed(6);
  observerMarker.setLatLng([lat, lon]);
  if (panMap) {
    map.panTo([lat, lon]);
  }
}

observerMarker.on("dragend", () => {
  const ll = observerMarker.getLatLng();
  setObserverLocation(ll.lat, ll.lng, false);
});

map.on("click", (evt) => {
  setObserverLocation(evt.latlng.lat, evt.latlng.lng, false);
});

function setStatus(text) {
  document.getElementById("status").textContent = text;
}

function setTimeLabel(text) {
  document.getElementById("time-label").textContent = text;
}

function getPayload() {
  const obsLat = Number(document.getElementById("obs-lat").value);
  const obsLon = Number(document.getElementById("obs-lon").value);
  const durationMin = Number(document.getElementById("duration-min").value);
  const workersRaw = document.getElementById("workers").value;
  const workers = workersRaw ? Number(workersRaw) : null;
  const now = new Date();
  const end = new Date(now.getTime() + durationMin * 60 * 1000);

  const bounds = map.getBounds();
  return {
    observer: {
      lat: obsLat,
      lon: obsLon,
      height_m: Number(document.getElementById("obs-height").value),
    },
    tle: {
      name: document.getElementById("tle-name").value,
      line1: document.getElementById("tle-l1").value,
      line2: document.getElementById("tle-l2").value,
    },
    time_window: {
      start_utc: now.toISOString(),
      end_utc: end.toISOString(),
    },
    aoi: {
      bbox: [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()],
    },
    sampling: {
      timestep_s: Number(document.getElementById("step-s").value),
      grid_m: Number(document.getElementById("grid-m").value),
    },
    options: {
      lighting_filter: false,
      curvature: true,
      refraction: false,
      compute_workers: workers,
    },
  };
}

async function createJob() {
  const payload = getPayload();
  const res = await fetch("/api/v1/jobs/viewshed", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || "job creation failed");
  }
  return res.json();
}

async function pollJob(jobId) {
  for (;;) {
    const res = await fetch(`/api/v1/jobs/${jobId}`);
    const data = await res.json();
    setStatus(`Job ${data.status} - ${data.progress_pct}%`);
    if (data.status === "completed") return;
    if (data.status === "failed") throw new Error(data.error || "job failed");
    await new Promise((r) => setTimeout(r, 1000));
  }
}

function drawTimeline(bins) {
  const canvas = document.getElementById("timeline-canvas");
  const ctx = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  const barHeight = 28;
  const tickTop = barHeight;
  const tickBottom = height - 14;

  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#424a54";
  ctx.fillRect(0, 0, width, barHeight);
  ctx.fillStyle = "#31373e";
  ctx.fillRect(0, barHeight, width, height - barHeight);

  if (!bins.length) return;
  const step = width / bins.length;
  for (let i = 0; i < bins.length; i += 1) {
    ctx.fillStyle = bins[i].observer_in_viewshed ? "#d11f1f" : "#666f7b";
    ctx.fillRect(i * step, 0, Math.max(1, step), barHeight);
  }

  const desiredTicks = 8;
  const tickCount = Math.max(2, Math.min(desiredTicks, bins.length));
  const tickStep = Math.max(1, Math.floor((bins.length - 1) / (tickCount - 1)));
  ctx.strokeStyle = "#9aa4b2";
  ctx.fillStyle = "#c6ced8";
  ctx.font = "11px Segoe UI";
  for (let i = 0; i < bins.length; i += tickStep) {
    const x = Math.min(width - 1, i * step);
    ctx.beginPath();
    ctx.moveTo(x, tickTop + 1);
    ctx.lineTo(x, tickBottom);
    ctx.stroke();

    const d = new Date(bins[i].time_utc);
    const label = `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
    ctx.fillText(label, Math.max(2, x - 14), height - 2);
  }

  if ((bins.length - 1) % tickStep !== 0) {
    const i = bins.length - 1;
    const x = width - 1;
    ctx.beginPath();
    ctx.moveTo(x, tickTop + 1);
    ctx.lineTo(x, tickBottom);
    ctx.stroke();
    const d = new Date(bins[i].time_utc);
    const label = `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
    ctx.fillText(label, Math.max(2, x - 28), height - 2);
  }
}

function pickInitialTimeIndex(bins) {
  if (!bins.length) return 0;
  const maxVisible = Math.max(...bins.map((b) => b.visible_cells || 0));
  const partialIdx = bins.findIndex(
    (b) => (b.visible_cells || 0) > 0 && (b.visible_cells || 0) < maxVisible
  );
  if (partialIdx >= 0) return partialIdx;
  const firstVisible = bins.findIndex((b) => (b.visible_cells || 0) > 0);
  if (firstVisible >= 0) return firstVisible;
  return 0;
}

async function loadTimeline(jobId) {
  const res = await fetch(`/api/v1/jobs/${jobId}/timeline`);
  const data = await res.json();
  state.timelineBins = data.bins;
  const slider = document.getElementById("timeline");
  slider.min = 0;
  slider.max = Math.max(0, data.bins.length - 1);
  const initialIdx = pickInitialTimeIndex(data.bins);
  slider.value = initialIdx;
  state.timeIndex = initialIdx;
  drawTimeline(data.bins);
  setTimeLabel(data.bins.length ? data.bins[initialIdx].time_utc : "No time bins");
}

async function loadMapFrame(timeIndex) {
  if (!state.jobId) return;
  const res = await fetch(`/api/v1/jobs/${state.jobId}/map?time_index=${timeIndex}&format=indexes`);
  const data = await res.json();

  if (data.encoding === "indexes") {
    state.currentMask = {
      grid: data.grid,
      visibleIndexes: data.visible_indexes || [],
    };
    redrawMaskCanvas();
    if (state.geoLayer) {
      map.removeLayer(state.geoLayer);
      state.geoLayer = null;
    }
  } else {
    if (state.geoLayer) {
      map.removeLayer(state.geoLayer);
    }
    state.geoLayer = L.geoJSON(data.los_polygons_geojson, {
      style: {
        color: data.overlay_style.stroke,
        weight: 0,
        fillColor: data.overlay_style.fill,
        fillOpacity: data.overlay_style.fill_opacity,
      },
    }).addTo(map);
  }

  if (!state.satMarker) {
    state.satMarker = L.circleMarker([data.sat.lat, data.sat.lon], {
      radius: 5,
      color: "#ffd36b",
      fillColor: "#ffd36b",
      fillOpacity: 0.95,
      weight: 1,
    }).addTo(map);
  } else {
    state.satMarker.setLatLng([data.sat.lat, data.sat.lon]);
  }

  setTimeLabel(`${data.timestamp_utc} | visible cells: ${data.visible_cells}`);
  if (data.terrain_mode || data.orbit_mode) {
    const currentStatus = document.getElementById("status").textContent || "Completed";
    setStatus(
      `${currentStatus.split(" | ")[0]} | terrain: ${data.terrain_mode || "unknown"} | orbit: ${data.orbit_mode || "unknown"}`
    );
  }
}

async function loadGroundTrack(jobId) {
  const res = await fetch(`/api/v1/jobs/${jobId}/ground-track`);
  if (!res.ok) return;
  const data = await res.json();
  if (state.trackLayer) {
    map.removeLayer(state.trackLayer);
  }
  state.trackLayer = L.geoJSON(data.ground_track_geojson, {
    style: {
      color: "#ffd36b",
      weight: 2,
      opacity: 0.85,
      dashArray: "6 4",
    },
  }).addTo(map);
}

let probeTimer = null;
map.on("mousemove", (evt) => {
  if (!state.jobId) return;
  if (probeTimer) return;

  probeTimer = setTimeout(async () => {
    probeTimer = null;
    const lat = evt.latlng.lat.toFixed(6);
    const lon = evt.latlng.lng.toFixed(6);
    const res = await fetch(
      `/api/v1/jobs/${state.jobId}/probe?time_index=${state.timeIndex}&lat=${lat}&lon=${lon}`
    );
    if (!res.ok) return;
    const data = await res.json();
    const visible = data.visible ? "visible" : "blocked";
    const marginText =
      data.terrain_margin_deg === null || data.terrain_margin_deg === undefined
        ? "n/a"
        : `${data.terrain_margin_deg.toFixed(2)}deg`;
    const horizonText =
      data.terrain_horizon_angle_deg === null || data.terrain_horizon_angle_deg === undefined
        ? "n/a"
        : `${data.terrain_horizon_angle_deg.toFixed(2)}deg`;
    document.getElementById("probe").textContent =
      `${visible} | elev ${data.terrain_elevation_m.toFixed(1)}m | sat el (geom) ${data.sat.elevation_deg.toFixed(2)}deg | terr horizon ${horizonText} | over terrain ${marginText} | range ${data.sat.range_km.toFixed(1)}km | ${data.terrain_mode}`;
  }, 120);
});

document.getElementById("timeline").addEventListener("input", async (evt) => {
  state.timeIndex = Number(evt.target.value);
  await loadMapFrame(state.timeIndex);
});

document.getElementById("run-btn").addEventListener("click", async () => {
  try {
    const obsLat = Number(document.getElementById("obs-lat").value);
    const obsLon = Number(document.getElementById("obs-lon").value);
    setObserverLocation(obsLat, obsLon, true);
    setStatus("Submitting job...");
    const created = await createJob();
    state.jobId = created.job_id;
    setStatus(`Job ${state.jobId} created`);
    await pollJob(state.jobId);
    await loadTimeline(state.jobId);
    await loadGroundTrack(state.jobId);
    await loadMapFrame(state.timeIndex);
    setStatus(`Completed ${state.jobId}`);
  } catch (err) {
    setStatus(`Error: ${err.message}`);
  }
});

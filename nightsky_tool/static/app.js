const state = {
  objects: [],
  objectsById: new Map(),
  constellations: [],
  selectedConstellationId: null,
  selectedId: null,
  hoverId: null,
  zoom: 1,
  calibrationSeenMag: null,
  calibrationMissedMag: null,
};

const elements = {
  canvas: document.querySelector("#skyCanvas"),
  statusText: document.querySelector("#statusText"),
  refreshButton: document.querySelector("#refreshButton"),
  nowButton: document.querySelector("#nowButton"),
  latInput: document.querySelector("#latInput"),
  lonInput: document.querySelector("#lonInput"),
  gpsButton: document.querySelector("#gpsButton"),
  locationForm: document.querySelector("#locationForm"),
  locationInput: document.querySelector("#locationInput"),
  locationSetButton: document.querySelector("#locationSetButton"),
  locationStatus: document.querySelector("#locationStatus"),
  timeInput: document.querySelector("#timeInput"),
  timezoneText: document.querySelector("#timezoneText"),
  yawInput: document.querySelector("#yawInput"),
  pitchInput: document.querySelector("#pitchInput"),
  rollInput: document.querySelector("#rollInput"),
  cameraAzInput: document.querySelector("#cameraAzInput"),
  cameraAzValue: document.querySelector("#cameraAzValue"),
  cameraAltInput: document.querySelector("#cameraAltInput"),
  fovInput: document.querySelector("#fovInput"),
  reverseButton: document.querySelector("#reverseButton"),
  reverseResults: document.querySelector("#reverseResults"),
  visibilityInput: document.querySelector("#visibilityInput"),
  visibilityValue: document.querySelector("#visibilityValue"),
  limitingMagnitudeText: document.querySelector("#limitingMagnitudeText"),
  skyStateText: document.querySelector("#skyStateText"),
  calibrationStatus: document.querySelector("#calibrationStatus"),
  calibrationList: document.querySelector("#calibrationList"),
  resetCalibrationButton: document.querySelector("#resetCalibrationButton"),
  searchInput: document.querySelector("#searchInput"),
  searchResults: document.querySelector("#searchResults"),
  selectionEmpty: document.querySelector("#selectionEmpty"),
  selectionDetails: document.querySelector("#selectionDetails"),
  slewButton: document.querySelector("#slewButton"),
  visibleOnlyInput: document.querySelector("#visibleOnlyInput"),
  constellationsInput: document.querySelector("#constellationsInput"),
  constellationLegend: document.querySelector("#constellationLegend"),
  zoomInput: document.querySelector("#zoomInput"),
  visibleCount: document.querySelector("#visibleCount"),
  hoverText: document.querySelector("#hoverText"),
  cameraText: document.querySelector("#cameraText"),
};

const ctx = elements.canvas.getContext("2d");
const referenceNames = [
  "Moon",
  "Jupiter",
  "Sirius",
  "Vega",
  "Polaris",
  "Dubhe",
  "Andromeda Galaxy",
  "Great Orion Nebula",
  "Hercules Globular Cluster",
];

function formatLocalDateTimeValue(date) {
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function selectedLocalDate() {
  const parsed = new Date(elements.timeInput.value);
  if (Number.isNaN(parsed.getTime())) return new Date();
  return parsed;
}

function timezoneName() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "Local timezone";
}

function timezoneOffsetMinutes() {
  return -selectedLocalDate().getTimezoneOffset();
}

function formatOffset(minutes) {
  const sign = minutes >= 0 ? "+" : "-";
  const absolute = Math.abs(minutes);
  const hours = String(Math.floor(absolute / 60)).padStart(2, "0");
  const remainder = String(absolute % 60).padStart(2, "0");
  return `UTC${sign}${hours}:${remainder}`;
}

/* ------------------------------------------------------------------ */
/* Observer location: GPS, pasted coordinates, or address / city name  */
/* ------------------------------------------------------------------ */

const LOCATION_STORAGE_KEY = "nightsky.location.v1";
const DEFAULT_LOCATION = { lat: 52.3676, lon: 4.9041, label: "Amsterdam (default)", source: "default" };

function formatCoordinate(value) {
  return Number(value).toFixed(5);
}

function setLocationStatus(message, level = "") {
  elements.locationStatus.textContent = message;
  elements.locationStatus.classList.toggle("warning", level === "warning");
  elements.locationStatus.classList.toggle("error", level === "error");
}

function describeLocation(location) {
  const coords = `${formatCoordinate(location.lat)}, ${formatCoordinate(location.lon)}`;
  if (location.source === "gps") {
    const accuracy = Number.isFinite(location.accuracy) ? ` (±${Math.round(location.accuracy)} m)` : "";
    return `GPS location: ${coords}${accuracy}`;
  }
  if (location.source === "address") return `${location.label} — ${coords}`;
  if (location.source === "coordinates") {
    if (location.place) return `Coordinates: ${coords}\n${location.place}`;
    if (location.placeError) return `Coordinates: ${coords}\n(${location.placeError})`;
    return `Coordinates: ${coords}\nLooking up which place this is...`;
  }
  return `${location.label}: ${coords}`;
}

function saveLocation(location) {
  try {
    localStorage.setItem(LOCATION_STORAGE_KEY, JSON.stringify(location));
  } catch (error) {
    // Storage can be unavailable (private mode); the location still works for this session.
  }
}

function loadSavedLocation() {
  try {
    const saved = JSON.parse(localStorage.getItem(LOCATION_STORAGE_KEY) || "null");
    if (saved && isValidLatLon(saved.lat, saved.lon)) return saved;
  } catch (error) {
    // Ignore corrupt storage.
  }
  return null;
}

function isValidLatLon(lat, lon) {
  return Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
}

function setObserverLocation(location, { persist = true, reload = true } = {}) {
  elements.latInput.value = String(location.lat);
  elements.lonInput.value = String(location.lon);
  state.location = location;
  if (persist) saveLocation(location);
  setLocationStatus(describeLocation(location));
  if (reload) loadSky();
}

function initLocation() {
  const saved = loadSavedLocation();
  if (saved) {
    setObserverLocation(saved, { persist: false, reload: false });
    if (saved.source !== "gps") elements.locationInput.value = saved.input || "";
    if (saved.source === "coordinates" && !saved.place) describeCoordinates(state.location);
  } else {
    setObserverLocation(DEFAULT_LOCATION, { persist: false, reload: false });
    setLocationStatus("No location set yet: using Amsterdam. Allow GPS or type your location.", "warning");
  }
}

function dmsToDecimal(degrees, minutes, seconds, hemisphere) {
  const value = Number(degrees) + Number(minutes || 0) / 60 + Number(seconds || 0) / 3600;
  return /[SWsw]/.test(hemisphere || "") ? -value : value;
}

/**
 * Parse coordinates typed or pasted by the user. Accepts, for example:
 *   51.86696587135785, 5.844215825916759   (Google Maps "copy coordinates")
 *   51.86696 5.84421
 *   51.86696° N, 5.84421° E
 *   51°52'01.1"N 5°50'39.2"E                 (Google Maps DMS format)
 * Returns {lat, lon} or null when the text does not look like coordinates.
 */
function parseCoordinates(text) {
  const cleaned = text.trim().replace(/[()]/g, "").replace(/[′’]/g, "'").replace(/[″”]/g, '"');
  if (!cleaned) return null;

  const decimal = cleaned.match(
    /^([+-]?\d{1,3}(?:\.\d+)?)\s*°?\s*([NSns])?\s*(?:[,;]\s*|\s+)([+-]?\d{1,3}(?:\.\d+)?)\s*°?\s*([EWOewo])?$/,
  );
  if (decimal) {
    let lat = Number(decimal[1]);
    let lon = Number(decimal[3]);
    if (/[Ss]/.test(decimal[2] || "")) lat = -Math.abs(lat);
    if (/[Ww]/.test(decimal[4] || "")) lon = -Math.abs(lon);
    return isValidLatLon(lat, lon) ? { lat, lon } : { error: "Latitude must be -90..90 and longitude -180..180." };
  }

  const part = String.raw`(\d{1,3}(?:\.\d+)?)\s*°\s*(?:(\d{1,2}(?:\.\d+)?)\s*'\s*)?(?:(\d{1,2}(?:\.\d+)?)\s*"\s*)?`;
  const dms = cleaned.match(new RegExp(`^${part}([NSns])\\s*,?\\s*${part}([EWOewo])$`));
  if (dms) {
    const lat = dmsToDecimal(dms[1], dms[2], dms[3], dms[4]);
    const lon = dmsToDecimal(dms[5], dms[6], dms[7], dms[8]);
    return isValidLatLon(lat, lon) ? { lat, lon } : { error: "Latitude must be -90..90 and longitude -180..180." };
  }

  return null;
}

async function geocodeAddress(query) {
  // OpenStreetMap Nominatim: free address/city lookup. Needs an internet connection.
  const language = encodeURIComponent(navigator.language || "en");
  const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&accept-language=${language}&q=${encodeURIComponent(query)}`;
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`lookup service answered ${response.status}`);
  const results = await response.json();
  if (!results.length) return null;
  return {
    lat: Number(results[0].lat),
    lon: Number(results[0].lon),
    label: results[0].display_name,
  };
}

function placeFromAddress(address) {
  if (!address) return "";
  const locality =
    address.city ||
    address.town ||
    address.village ||
    address.hamlet ||
    address.municipality ||
    address.suburb ||
    address.county ||
    address.state_district ||
    address.state ||
    "";
  const country = address.country || "";
  if (locality && country) return `${locality}, ${country}`;
  return locality || country;
}

async function reverseGeocode(lat, lon) {
  // OpenStreetMap Nominatim reverse lookup at city level (zoom 10).
  const language = encodeURIComponent(navigator.language || "en");
  const url = `https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=10&accept-language=${language}&lat=${lat}&lon=${lon}`;
  const response = await fetch(url, { headers: { Accept: "application/json" } });
  if (!response.ok) throw new Error(`lookup service answered ${response.status}`);
  const result = await response.json();
  if (result.error) return "";
  return placeFromAddress(result.address) || result.display_name || "";
}

async function describeCoordinates(location) {
  try {
    const place = await reverseGeocode(location.lat, location.lon);
    if (place) {
      location.place = place;
    } else {
      location.placeError = "No town or country here - open sea, or are latitude and longitude swapped?";
    }
  } catch (error) {
    location.placeError = "place name unavailable offline";
  }
  // Only update if the user has not picked another location meanwhile.
  if (state.location === location) {
    saveLocation(location);
    setLocationStatus(describeLocation(location), location.placeError && location.place === undefined ? "warning" : "");
  }
}

async function setLocationFromText() {
  const text = elements.locationInput.value.trim();
  if (!text) {
    setLocationStatus("Type coordinates (51.86696, 5.84421), a city, or an address.", "warning");
    return;
  }

  const coordinates = parseCoordinates(text);
  if (coordinates?.error) {
    setLocationStatus(coordinates.error, "error");
    return;
  }
  if (coordinates) {
    const location = { ...coordinates, label: "Coordinates", source: "coordinates", input: text };
    setObserverLocation(location);
    describeCoordinates(location);
    return;
  }

  setLocationStatus(`Looking up "${text}"...`);
  elements.locationSetButton.disabled = true;
  try {
    const found = await geocodeAddress(text);
    if (!found || !isValidLatLon(found.lat, found.lon)) {
      setLocationStatus(`Could not find "${text}". Try adding the country, or paste coordinates.`, "error");
      return;
    }
    setObserverLocation({ ...found, source: "address", input: text });
  } catch (error) {
    setLocationStatus(
      `Address lookup failed (${error.message}). It needs internet; coordinates always work offline.`,
      "error",
    );
  } finally {
    elements.locationSetButton.disabled = false;
  }
}

function requestGpsLocation({ automatic = false } = {}) {
  if (!("geolocation" in navigator)) {
    if (!automatic) setLocationStatus("This device/browser has no location support. Type your location instead.", "warning");
    return;
  }
  if (!window.isSecureContext) {
    setLocationStatus(
      "GPS is blocked because this page is not opened via localhost/https. Type your location instead.",
      "warning",
    );
    return;
  }

  if (!automatic) setLocationStatus("Requesting GPS location...");
  elements.gpsButton.disabled = true;
  navigator.geolocation.getCurrentPosition(
    (position) => {
      elements.gpsButton.disabled = false;
      setObserverLocation({
        lat: position.coords.latitude,
        lon: position.coords.longitude,
        accuracy: position.coords.accuracy,
        elevation: Number.isFinite(position.coords.altitude) ? position.coords.altitude : 0,
        label: "GPS",
        source: "gps",
      });
    },
    (error) => {
      elements.gpsButton.disabled = false;
      const reasons = {
        1: "Location permission was denied",
        2: "Location is unavailable on this device",
        3: "GPS took too long to answer",
      };
      const reason = reasons[error.code] || "GPS failed";
      if (automatic && state.location && state.location.source !== "default") {
        setLocationStatus(`${describeLocation(state.location)} (saved; GPS not available)`);
        return;
      }
      const current = state.location ? ` Still using ${describeLocation(state.location)}.` : "";
      setLocationStatus(`${reason}. Type a city, address, or coordinates above.${current}`, "warning");
    },
    { enableHighAccuracy: true, timeout: 20000, maximumAge: 5 * 60 * 1000 },
  );
}

function setCurrentLocalTime() {
  elements.timeInput.value = formatLocalDateTimeValue(new Date());
}

function normalizeDegrees(value) {
  return ((Number(value) % 360) + 360) % 360;
}

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, Number(value)));
}

function scoreToLimitingMagnitude(score) {
  const clamped = clamp(score, 1, 10);
  return 0.25 + ((clamped - 1) / 9) * 6.75;
}

function limitingMagnitudeToScore(limitingMagnitude) {
  return clamp(1 + ((limitingMagnitude - 0.25) / 6.75) * 9, 1, 10);
}

function cameraAzimuth() {
  return normalizeDegrees(elements.cameraAzInput.value);
}

function cameraAltitude() {
  return clamp(elements.cameraAltInput.value, 0, 90);
}

function fieldOfView() {
  return clamp(elements.fovInput.value, 2, 90);
}

function getInputs() {
  return {
    lat: elements.latInput.value,
    lon: elements.lonInput.value,
    elevation: state.location?.elevation ?? 0,
    time: elements.timeInput.value,
    timezone_name: timezoneName(),
    timezone_offset_minutes: timezoneOffsetMinutes(),
    yaw: elements.yawInput.value,
    pitch: elements.pitchInput.value,
    roll: elements.rollInput.value,
    visibility_score: elements.visibilityInput.value,
    camera_az: cameraAzimuth(),
    camera_alt: cameraAltitude(),
    fov: fieldOfView(),
  };
}

function queryString(extra = {}) {
  const params = new URLSearchParams({ ...getInputs(), ...extra });
  return params.toString();
}

async function loadSky() {
  const requestId = (loadSky.requestId = (loadSky.requestId || 0) + 1);
  elements.statusText.textContent = "Updating sky model";
  const response = await fetch(`/api/objects?${queryString()}`);
  const payload = await response.json();
  // Ignore stale responses when the location/time changed while this request was running.
  if (requestId !== loadSky.requestId) return;
  state.objects = payload.objects;
  state.objectsById = new Map(state.objects.map((item) => [item.id, item]));
  state.sky = payload.sky || null;

  const aboveHorizon = state.objects.filter((item) => item.visible).length;
  const detectable = state.objects.filter((item) => item.detectable).length;
  elements.visibleCount.textContent = `${detectable} detectable / ${aboveHorizon} above horizon`;
  const fixedCount = payload.catalog?.fixed_object_count ?? payload.objects.length;
  const dynamicCount = payload.catalog?.dynamic_object_count ?? 0;
  elements.statusText.textContent = `${fixedCount} catalog objects, ${dynamicCount} computed bodies`;

  if (state.selectedId && !state.objects.some((item) => item.id === state.selectedId)) {
    state.selectedId = null;
  }

  updateReadouts();
  renderSearchResults();
  renderCalibration();
  renderSelection();
  drawSky();
  reverseSearch();
}

function updateReadouts() {
  const score = Number(elements.visibilityInput.value);
  const limitingMagnitude = scoreToLimitingMagnitude(score);
  elements.visibilityValue.textContent = `${score.toFixed(1)} / 10`;
  elements.limitingMagnitudeText.textContent = `Limiting magnitude: ${limitingMagnitude.toFixed(2)}`;
  renderSkyState();
  elements.cameraAzValue.textContent = `${Math.round(cameraAzimuth())} deg`;
  elements.cameraText.textContent = `Camera ${Math.round(cameraAzimuth())} deg az, ${Math.round(cameraAltitude())} deg alt`;
  elements.timezoneText.textContent = `${timezoneName()} (${formatOffset(timezoneOffsetMinutes())})`;
}

function renderSkyState() {
  const sky = state.sky;
  if (!sky) return;
  const phase = sky.phase.charAt(0).toUpperCase() + sky.phase.slice(1);
  let text = `Sky: ${phase} (Sun ${formatNumber(sky.sun_altitude_deg, 1)} deg)`;
  if (sky.limited_by_twilight) {
    text += ` | sky brightness limits you to mag ${formatNumber(sky.effective_limiting_magnitude, 1)}`;
  }
  elements.skyStateText.textContent = text;
  elements.skyStateText.classList.toggle("warning-text", sky.limited_by_twilight);
}

function objectColor(item) {
  if (item.type === "sun") return "#ff9f43";
  if (item.type === "planet" || item.type === "moon") return "#ffd166";
  if (item.type === "galaxy") return "#cdb4db";
  if (item.type === "nebula") return "#ff8fab";
  if (item.type === "cluster") return "#8ce99a";
  return "#edf2f4";
}

function syncCanvasSize() {
  const rect = elements.canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const width = Math.max(1, Math.round(rect.width * dpr));
  const height = Math.max(1, Math.round(rect.height * dpr));

  if (elements.canvas.width !== width || elements.canvas.height !== height) {
    elements.canvas.width = width;
    elements.canvas.height = height;
  }

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return rect;
}

function resizeCanvas() {
  syncCanvasSize();
  drawSky();
}

function projectionBounds() {
  const rect = elements.canvas.getBoundingClientRect();
  const size = Math.min(rect.width, rect.height) * 0.43 * state.zoom;
  return {
    cx: rect.width / 2,
    cy: rect.height / 2,
    radius: size,
  };
}

function polarToCanvas(altitudeDeg, azimuthDeg) {
  const bounds = projectionBounds();
  const altitude = Math.max(-20, Math.min(90, altitudeDeg));
  const radius = ((90 - altitude) / 90) * bounds.radius;
  const relativeAzimuth = normalizeDegrees(azimuthDeg - cameraAzimuth());
  const angle = (relativeAzimuth * Math.PI) / 180;
  return {
    x: bounds.cx + Math.sin(angle) * radius,
    y: bounds.cy - Math.cos(angle) * radius,
    clipped: altitudeDeg < 0,
  };
}

function project(item) {
  return polarToCanvas(item.altitude_deg, item.azimuth_deg);
}

function canvasToAltAz(x, y) {
  const bounds = projectionBounds();
  const dx = x - bounds.cx;
  const dy = y - bounds.cy;
  const distance = Math.hypot(dx, dy);
  if (distance > bounds.radius) return null;

  const relativeAzimuth = normalizeDegrees((Math.atan2(dx, -dy) * 180) / Math.PI);
  return {
    altitude: clamp(90 - (distance / bounds.radius) * 90, 0, 90),
    azimuth: normalizeDegrees(relativeAzimuth + cameraAzimuth()),
  };
}

function starRadius(item) {
  const base = item.type === "star" ? 5.5 - item.magnitude : 6.5 - item.magnitude * 0.55;
  return Math.max(1.5, Math.min(9, base));
}

function drawSky() {
  const rect = syncCanvasSize();
  if (!rect.width || !rect.height) return;

  ctx.clearRect(0, 0, rect.width, rect.height);
  drawGrid();
  drawConstellations();
  drawCameraMarker();

  const detectableOnly = elements.visibleOnlyInput.checked;
  const constellationStars = shownConstellationStarIds();
  const drawable = state.objects.filter(
    (item) => !detectableOnly || item.detectable || (item.visible && constellationStars.has(item.id)),
  );

  for (const item of drawable) {
    drawObject(item);
  }
  drawConstellationLabels();
}

/* ------------------------------------------------------------------ */
/* Constellations                                                      */
/* ------------------------------------------------------------------ */

const CONSTELLATION_STORAGE_KEY = "nightsky.showConstellations.v1";

async function loadConstellations() {
  try {
    const response = await fetch("/api/constellations");
    const payload = await response.json();
    state.constellations = payload.constellations || [];
  } catch (error) {
    state.constellations = [];
  }
  renderSearchResults();
  drawSky();
}

function constellationsEnabled() {
  return elements.constellationsInput.checked;
}

function shownConstellations() {
  if (constellationsEnabled()) return state.constellations;
  const selected = selectedConstellation();
  return selected ? [selected] : [];
}

function shownConstellationStarIds() {
  const ids = new Set();
  for (const constellation of shownConstellations()) {
    for (const id of constellation.stars) ids.add(id);
  }
  return ids;
}

function selectedConstellation() {
  return state.constellations.find((item) => item.id === state.selectedConstellationId) || null;
}

function constellationStats(constellation) {
  const stars = constellation.stars.map((id) => state.objectsById.get(id)).filter(Boolean);
  const aboveHorizon = stars.filter((star) => star.visible);
  const detectable = stars.filter((star) => star.detectable);

  // Centre: average of the stars' directions (works across the 0/360 azimuth seam).
  let x = 0;
  let y = 0;
  let z = 0;
  for (const star of stars) {
    const alt = (star.altitude_deg * Math.PI) / 180;
    const az = (star.azimuth_deg * Math.PI) / 180;
    x += Math.cos(alt) * Math.cos(az);
    y += Math.cos(alt) * Math.sin(az);
    z += Math.sin(alt);
  }
  const centre = stars.length
    ? {
        altitude: (Math.atan2(z, Math.hypot(x, y)) * 180) / Math.PI,
        azimuth: normalizeDegrees((Math.atan2(y, x) * 180) / Math.PI),
      }
    : null;
  const brightest = stars.reduce((best, star) => (!best || star.magnitude < best.magnitude ? star : best), null);
  return { stars, aboveHorizon, detectable, centre, brightest };
}

function constellationVisibilityLabel(stats) {
  if (!stats.stars.length) return "loading";
  if (!stats.aboveHorizon.length) return "below horizon";
  if (!stats.detectable.length) return "not visible now (too faint)";
  return `${stats.detectable.length} of ${stats.stars.length} stars visible`;
}

function drawConstellations() {
  const constellations = shownConstellations();
  if (!constellations.length || !state.objectsById.size) return;

  const { cx, cy, radius } = projectionBounds();
  ctx.save();
  // Only draw on the visible sky disc; lines continue cleanly to the horizon.
  ctx.beginPath();
  ctx.arc(cx, cy, radius, 0, Math.PI * 2);
  ctx.clip();
  ctx.lineCap = "round";

  for (const constellation of constellations) {
    const selected = constellation.id === state.selectedConstellationId;
    for (const line of constellation.lines) {
      for (let index = 1; index < line.length; index += 1) {
        const a = state.objectsById.get(line[index - 1]);
        const b = state.objectsById.get(line[index]);
        if (!a || !b) continue;
        if (!a.visible && !b.visible) continue;
        const visibleNow = a.detectable && b.detectable;
        const start = project(a);
        const end = project(b);

        if (visibleNow) {
          // Light dotted line: both stars can be seen right now.
          ctx.strokeStyle = selected ? "rgba(170, 215, 255, 1)" : "rgba(150, 200, 255, 0.6)";
          ctx.lineWidth = selected ? 2.4 : 1.6;
          ctx.setLineDash([0.5, 5]);
        } else {
          // Grey dashed line: at least one star is too faint or below the horizon now.
          ctx.strokeStyle = selected ? "rgba(160, 162, 172, 0.85)" : "rgba(125, 128, 138, 0.45)";
          ctx.lineWidth = selected ? 1.8 : 1.1;
          ctx.setLineDash([3, 6]);
        }
        ctx.beginPath();
        ctx.moveTo(start.x, start.y);
        ctx.lineTo(end.x, end.y);
        ctx.stroke();
      }
    }
  }
  ctx.restore();
}

function drawConstellationLabels() {
  const constellations = shownConstellations();
  if (!constellations.length || !state.objectsById.size) return;

  ctx.save();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const constellation of constellations) {
    const stats = constellationStats(constellation);
    if (!stats.centre || stats.centre.altitude < 2) continue;
    const selected = constellation.id === state.selectedConstellationId;
    const position = polarToCanvas(stats.centre.altitude, stats.centre.azimuth);
    const visibleNow = stats.detectable.length >= Math.max(2, stats.stars.length / 2);
    ctx.font = `${selected ? 700 : 500} ${selected ? 13 : 11}px system-ui, sans-serif`;
    ctx.fillStyle = visibleNow
      ? `rgba(150, 200, 255, ${selected ? 1 : 0.75})`
      : `rgba(140, 143, 152, ${selected ? 0.95 : 0.6})`;
    ctx.fillText(constellation.name, position.x, position.y);
  }
  ctx.restore();
}

function selectConstellation(constellationId) {
  state.selectedConstellationId = constellationId;
  state.selectedId = null;
  renderSearchResults();
  renderSelection();
  drawSky();
}

function renderConstellationSelection(constellation) {
  const stats = constellationStats(constellation);
  elements.selectionEmpty.classList.add("hidden");
  elements.selectionDetails.classList.remove("hidden");
  elements.slewButton.disabled = !stats.centre || stats.centre.altitude < 0;
  elements.slewButton.textContent = "Point camera at constellation";
  const english = constellation.english && constellation.english !== constellation.name
    ? ` (${constellation.english})`
    : "";
  const centre = stats.centre;
  elements.selectionDetails.innerHTML = `
    <strong>${constellation.name}${english}</strong>
    <span class="muted">constellation ${constellation.abbreviation} | ${constellationVisibilityLabel(stats)}</span>
    <div class="metric-grid">
      ${metric("Centre alt", centre ? `${formatNumber(centre.altitude, 1)} deg` : "-")}
      ${metric("Centre az", centre ? `${formatNumber(centre.azimuth, 1)} deg` : "-")}
      ${metric("Stars in figure", String(stats.stars.length))}
      ${metric("Visible now", String(stats.detectable.length))}
    </div>
    ${stats.brightest ? `<span class="muted">Brightest star: ${stats.brightest.name} (mag ${formatNumber(stats.brightest.magnitude, 2)})</span>` : ""}
    <span class="muted">Lines: Stellarium "modern" sky culture (IAU constellations), CC BY-SA 4.0</span>
    ${constellationsEnabled() ? "" : `<span class="muted">Only this constellation is drawn. Turn on "Constellations" to see all of them.</span>`}
  `;
}

function pointAtSelectedConstellation() {
  const constellation = selectedConstellation();
  if (!constellation) return;
  const stats = constellationStats(constellation);
  if (!stats.centre) return;
  setCameraPointing(stats.centre.azimuth, Math.max(0, stats.centre.altitude));
  elements.statusText.textContent = `Camera view pointed at ${constellation.name}`;
}

function drawGrid() {
  const { cx, cy, radius } = projectionBounds();
  ctx.save();
  ctx.strokeStyle = "rgba(154, 168, 181, 0.24)";
  ctx.lineWidth = 1;
  ctx.fillStyle = "rgba(7, 9, 15, 0.55)";
  ctx.beginPath();
  ctx.arc(cx, cy, radius, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  for (const altitude of [30, 60]) {
    const ring = ((90 - altitude) / 90) * radius;
    ctx.beginPath();
    ctx.arc(cx, cy, ring, 0, Math.PI * 2);
    ctx.stroke();
  }

  for (const azimuth of [0, 45, 90, 135, 180, 225, 270, 315]) {
    const position = polarToCanvas(0, azimuth);
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(position.x, position.y);
    ctx.stroke();
  }

  ctx.fillStyle = "#9aa8b5";
  ctx.font = "700 13px system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const labels = [
    ["N", 0],
    ["E", 90],
    ["S", 180],
    ["W", 270],
  ];
  for (const [label, azimuth] of labels) {
    const position = polarToCanvas(-6, azimuth);
    ctx.fillText(label, position.x, position.y);
  }

  ctx.fillStyle = "rgba(112, 214, 255, 0.85)";
  ctx.font = "600 12px system-ui, sans-serif";
  ctx.fillText("Zenith", cx, cy);
  ctx.restore();
}

function drawCameraMarker() {
  const position = polarToCanvas(cameraAltitude(), cameraAzimuth());
  const fovRadius = ((fieldOfView() / 2) / 90) * projectionBounds().radius;

  ctx.save();
  ctx.strokeStyle = "rgba(255, 209, 102, 0.85)";
  ctx.fillStyle = "rgba(255, 209, 102, 0.16)";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(position.x, position.y, Math.max(8, fovRadius), 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(position.x - 9, position.y);
  ctx.lineTo(position.x + 9, position.y);
  ctx.moveTo(position.x, position.y - 9);
  ctx.lineTo(position.x, position.y + 9);
  ctx.stroke();
  ctx.restore();
}

function drawObject(item) {
  const position = project(item);
  const selected = item.id === state.selectedId;
  const hovered = item.id === state.hoverId;
  const radius = starRadius(item) + (selected ? 3 : 0);

  ctx.save();
  if (!item.visible) {
    ctx.globalAlpha = 0.16;
  } else if (!item.detectable) {
    ctx.globalAlpha = 0.24;
  } else {
    ctx.globalAlpha = 1;
  }

  ctx.fillStyle = objectColor(item);
  ctx.strokeStyle = selected ? "#ffd166" : hovered ? "#70d6ff" : "rgba(237, 242, 244, 0.35)";
  ctx.lineWidth = selected || hovered ? 2 : 1;
  ctx.beginPath();
  ctx.arc(position.x, position.y, radius, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  if (selected || hovered) {
    ctx.globalAlpha = 1;
    ctx.fillStyle = "#edf2f4";
    ctx.font = "600 13px system-ui, sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(item.name, position.x + radius + 7, position.y);
  }
  ctx.restore();
}

function findObjectAt(clientX, clientY) {
  const rect = elements.canvas.getBoundingClientRect();
  const x = clientX - rect.left;
  const y = clientY - rect.top;
  const detectableOnly = elements.visibleOnlyInput.checked;
  let closest = null;
  let closestDistance = Infinity;

  const constellationStars = shownConstellationStarIds();
  for (const item of state.objects) {
    if (detectableOnly && !item.detectable && !(item.visible && constellationStars.has(item.id))) continue;
    const position = project(item);
    const distance = Math.hypot(position.x - x, position.y - y);
    const hitRadius = Math.max(12, starRadius(item) + 5);
    if (distance <= hitRadius && distance < closestDistance) {
      closest = item;
      closestDistance = distance;
    }
  }

  return closest;
}

function selectObject(objectId) {
  state.selectedId = objectId;
  state.selectedConstellationId = null;
  renderSearchResults();
  renderSelection();
  drawSky();
}

function selectedObject() {
  return state.objects.find((item) => item.id === state.selectedId) || null;
}

function renderSelection() {
  const constellation = selectedConstellation();
  if (constellation) {
    renderConstellationSelection(constellation);
    return;
  }
  elements.slewButton.textContent = "Slew simulated mount";
  const item = selectedObject();
  if (!item) {
    elements.selectionEmpty.classList.remove("hidden");
    elements.selectionDetails.classList.add("hidden");
    elements.selectionDetails.innerHTML = "";
    elements.slewButton.disabled = true;
    return;
  }

  const command = item.mount_command;
  elements.selectionEmpty.classList.add("hidden");
  elements.selectionDetails.classList.remove("hidden");
  elements.slewButton.disabled = false;
  elements.selectionDetails.innerHTML = `
    <strong>${item.name}</strong>
    <span class="muted">${item.type} | magnitude ${formatNumber(item.magnitude, 2)} | ${visibilityLabel(item)}</span>
    <div class="metric-grid">
      ${metric("Altitude", `${formatNumber(item.altitude_deg, 2)} deg`)}
      ${metric("Azimuth", `${formatNumber(item.azimuth_deg, 2)} deg`)}
      ${metric("Motor alt", `${formatNumber(command.altitude_motor_deg, 2)} deg`)}
      ${metric("Motor az", `${formatNumber(command.azimuth_motor_deg, 2)} deg`)}
    </div>
    ${item.dynamic && item.description ? `<span class="muted">${item.description}</span>` : ""}
    <span class="muted">Source: ${item.source || "unknown"}${item.catalog_id ? ` | ${item.catalog_id}` : ""}</span>
    <span class="muted">${command.message}</span>
  `;
}

function metric(label, value) {
  return `<div class="metric"><span>${label}</span>${value}</div>`;
}

function formatNumber(value, digits) {
  return Number(value).toFixed(digits);
}

function visibilityLabel(item) {
  if (!item.visible) return "below horizon";
  if (item.detectable) return `detectable by ${formatNumber(item.visibility_margin, 1)} mag`;
  return `too faint by ${formatNumber(Math.abs(item.visibility_margin), 1)} mag`;
}

function renderSearchResults() {
  const needle = elements.searchInput.value.trim().toLowerCase();
  const constellationResults = needle
    ? state.constellations
        .filter((item) => `${item.name} ${item.english} ${item.abbreviation} constellation`.toLowerCase().includes(needle))
        .sort((a, b) => Number(!a.name.toLowerCase().startsWith(needle)) - Number(!b.name.toLowerCase().startsWith(needle)))
        .slice(0, 5)
    : [];
  const constellationHtml = constellationResults
    .map((item) => {
      const active = item.id === state.selectedConstellationId ? " active" : "";
      const english = item.english && item.english !== item.name ? ` (${item.english})` : "";
      return `
        <button class="result-button${active}" type="button" data-constellation-id="${item.id}">
          <span>${item.name}${english}<br><small class="constellation-tag">constellation</small></span>
          <small>${constellationVisibilityLabel(constellationStats(item))}</small>
        </button>
      `;
    })
    .join("");
  const results = state.objects
    .filter((item) => {
      if (!needle) return true;
      return `${item.name} ${item.type} ${item.description}`.toLowerCase().includes(needle);
    })
    .slice(0, 10);

  elements.searchResults.innerHTML = constellationHtml + results
    .map((item) => {
      const active = item.id === state.selectedId ? " active" : "";
      return `
        <button class="result-button${active}" type="button" data-id="${item.id}">
          <span>${item.name}<br><small>${item.type}</small></span>
          <small>${visibilityLabel(item)}</small>
        </button>
      `;
    })
    .join("");
}

async function slewSelected() {
  if (selectedConstellation()) {
    pointAtSelectedConstellation();
    return;
  }
  const item = selectedObject();
  if (!item) return;

  elements.slewButton.disabled = true;
  elements.slewButton.textContent = "Sending simulated command";
  const response = await fetch("/api/slew", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: item.id, ...getInputs() }),
  });
  const payload = await response.json();
  if (payload.target && !payload.target.mount_command.reachable) {
    elements.statusText.textContent = payload.target.mount_command.message;
  } else if (payload.target) {
    elements.statusText.textContent = `Simulated slew: ${payload.target.name}`;
  } else {
    elements.statusText.textContent = payload.error || "Simulated slew failed";
  }
  elements.slewButton.textContent = "Slew simulated mount";
  elements.slewButton.disabled = false;
}

async function reverseSearch() {
  const response = await fetch(`/api/reverse?${queryString()}`);
  const payload = await response.json();
  renderReverseResults(payload.objects || []);
}

function renderReverseResults(objects) {
  const detectable = objects.filter((item) => item.detectable);
  const shown = detectable.length ? detectable : objects;
  if (!shown.length) {
    elements.reverseResults.innerHTML = `<div class="muted">No catalog objects inside this field of view.</div>`;
    return;
  }

  elements.reverseResults.innerHTML = shown.slice(0, 5).map((item) => `
    <div class="mini-row">
      <div>
        <strong>${item.name}</strong>
        <small>${formatNumber(item.angular_distance_deg, 1)} deg from center | ${visibilityLabel(item)}</small>
      </div>
      <div class="mini-actions">
        <button type="button" data-id="${item.id}">Select</button>
      </div>
    </div>
  `).join("");
}

function renderCalibration() {
  const references = referenceNames
    .map((name) => state.objects.find((item) => item.name === name))
    .filter(Boolean)
    .filter((item) => item.visible)
    .sort((a, b) => a.effective_magnitude - b.effective_magnitude)
    .slice(0, 7);

  if (!references.length) {
    elements.calibrationList.innerHTML = `<div class="muted">No reference targets are above the horizon now.</div>`;
    return;
  }

  elements.calibrationList.innerHTML = references.map((item) => {
    const seenActive = state.calibrationSeenMag !== null && item.effective_magnitude <= state.calibrationSeenMag + 0.001;
    const missedActive = state.calibrationMissedMag !== null && item.effective_magnitude >= state.calibrationMissedMag - 0.001;
    return `
      <div class="mini-row">
        <div>
          <strong>${item.name}</strong>
          <small>effective mag ${formatNumber(item.effective_magnitude, 1)} | alt ${formatNumber(item.altitude_deg, 0)} deg</small>
        </div>
        <div class="mini-actions">
          <button type="button" data-point-reference="${item.id}">Point</button>
          <button class="${seenActive ? "active" : ""}" type="button" data-calibration-seen="${item.id}">Seen</button>
          <button class="${missedActive ? "active" : ""}" type="button" data-calibration-missed="${item.id}">Not</button>
        </div>
      </div>
    `;
  }).join("");

  if (state.calibrationSeenMag !== null && state.calibrationMissedMag !== null) {
    elements.calibrationStatus.textContent = `Estimated between mag ${formatNumber(state.calibrationSeenMag, 1)} and ${formatNumber(state.calibrationMissedMag, 1)}.`;
  } else if (state.calibrationSeenMag !== null) {
    elements.calibrationStatus.textContent = `Seen down to about mag ${formatNumber(state.calibrationSeenMag, 1)}.`;
  } else if (state.calibrationMissedMag !== null) {
    elements.calibrationStatus.textContent = `Not seeing about mag ${formatNumber(state.calibrationMissedMag, 1)}.`;
  } else {
    elements.calibrationStatus.textContent = "Point to references, then mark the faintest visible and first invisible target.";
  }
}

function applyCalibration(id, outcome) {
  const item = state.objects.find((target) => target.id === id);
  if (!item) return;

  if (outcome === "seen") {
    state.calibrationSeenMag = Math.max(state.calibrationSeenMag ?? -99, item.effective_magnitude);
  } else {
    state.calibrationMissedMag = Math.min(state.calibrationMissedMag ?? 99, item.effective_magnitude);
  }

  let limitingMagnitude;
  if (state.calibrationSeenMag !== null && state.calibrationMissedMag !== null) {
    const low = Math.min(state.calibrationSeenMag, state.calibrationMissedMag);
    const high = Math.max(state.calibrationSeenMag, state.calibrationMissedMag);
    limitingMagnitude = (low + high) / 2;
  } else if (state.calibrationSeenMag !== null) {
    limitingMagnitude = state.calibrationSeenMag + 0.35;
  } else {
    limitingMagnitude = state.calibrationMissedMag - 0.35;
  }

  elements.visibilityInput.value = limitingMagnitudeToScore(limitingMagnitude).toFixed(1);
  updateReadouts();
  loadSky();
}

function pointReference(id) {
  const item = state.objects.find((target) => target.id === id);
  if (!item) return;
  selectObject(id);
  setCameraPointing(item.azimuth_deg, Math.max(0, item.altitude_deg));
  slewSelected();
}

function setCameraPointing(azimuthDeg, altitudeDeg) {
  elements.cameraAzInput.value = Math.round(normalizeDegrees(azimuthDeg));
  elements.cameraAltInput.value = Math.round(clamp(altitudeDeg, 0, 90));
  updateReadouts();
  drawSky();
  scheduleReverseSearch();
}

function scheduleReload() {
  clearTimeout(scheduleReload.timer);
  scheduleReload.timer = setTimeout(loadSky, 180);
}

function scheduleReverseSearch() {
  clearTimeout(scheduleReverseSearch.timer);
  scheduleReverseSearch.timer = setTimeout(reverseSearch, 120);
}

setCurrentLocalTime();
updateReadouts();
initLocation();
try {
  elements.constellationsInput.checked = localStorage.getItem(CONSTELLATION_STORAGE_KEY) === "1";
} catch (error) {
  elements.constellationsInput.checked = false;
}
elements.constellationLegend.classList.toggle("hidden", !constellationsEnabled());
loadConstellations();
loadSky();
requestGpsLocation({ automatic: true });
resizeCanvas();

window.addEventListener("resize", resizeCanvas);
if ("ResizeObserver" in window) {
  const canvasObserver = new ResizeObserver(() => {
    requestAnimationFrame(resizeCanvas);
  });
  canvasObserver.observe(elements.canvas);
}
elements.refreshButton.addEventListener("click", loadSky);
elements.gpsButton.addEventListener("click", () => requestGpsLocation());
elements.locationForm.addEventListener("submit", (event) => {
  event.preventDefault();
  setLocationFromText();
});
elements.nowButton.addEventListener("click", () => {
  setCurrentLocalTime();
  loadSky();
});
for (const input of [
  elements.latInput,
  elements.lonInput,
  elements.timeInput,
  elements.yawInput,
  elements.pitchInput,
  elements.rollInput,
  elements.visibilityInput,
]) {
  input.addEventListener("input", () => {
    updateReadouts();
    scheduleReload();
  });
}
for (const input of [
  elements.cameraAzInput,
  elements.cameraAltInput,
  elements.fovInput,
]) {
  input.addEventListener("input", () => {
    updateReadouts();
    drawSky();
    scheduleReverseSearch();
  });
}
elements.searchInput.addEventListener("input", renderSearchResults);
elements.searchResults.addEventListener("click", (event) => {
  const constellationButton = event.target.closest("[data-constellation-id]");
  if (constellationButton) {
    selectConstellation(constellationButton.dataset.constellationId);
    return;
  }
  const button = event.target.closest("[data-id]");
  if (button) selectObject(button.dataset.id);
});
elements.reverseResults.addEventListener("click", (event) => {
  const button = event.target.closest("[data-id]");
  if (button) selectObject(button.dataset.id);
});
elements.calibrationList.addEventListener("click", (event) => {
  const pointButton = event.target.closest("[data-point-reference]");
  const seenButton = event.target.closest("[data-calibration-seen]");
  const missedButton = event.target.closest("[data-calibration-missed]");
  if (pointButton) pointReference(pointButton.dataset.pointReference);
  if (seenButton) applyCalibration(seenButton.dataset.calibrationSeen, "seen");
  if (missedButton) applyCalibration(missedButton.dataset.calibrationMissed, "missed");
});
elements.resetCalibrationButton.addEventListener("click", () => {
  state.calibrationSeenMag = null;
  state.calibrationMissedMag = null;
  renderCalibration();
});
elements.slewButton.addEventListener("click", slewSelected);
elements.reverseButton.addEventListener("click", reverseSearch);
elements.visibleOnlyInput.addEventListener("change", drawSky);
elements.constellationsInput.addEventListener("change", () => {
  try {
    localStorage.setItem(CONSTELLATION_STORAGE_KEY, constellationsEnabled() ? "1" : "0");
  } catch (error) {
    // Storage unavailable; the toggle still works for this session.
  }
  elements.constellationLegend.classList.toggle("hidden", !constellationsEnabled());
  renderSelection();
  drawSky();
});
elements.zoomInput.addEventListener("input", () => {
  state.zoom = Number(elements.zoomInput.value);
  drawSky();
});
elements.canvas.addEventListener("click", (event) => {
  const item = findObjectAt(event.clientX, event.clientY);
  if (item) {
    selectObject(item.id);
    return;
  }

  const rect = elements.canvas.getBoundingClientRect();
  const pointing = canvasToAltAz(event.clientX - rect.left, event.clientY - rect.top);
  if (pointing) {
    setCameraPointing(pointing.azimuth, pointing.altitude);
  }
});
elements.canvas.addEventListener("mousemove", (event) => {
  const item = findObjectAt(event.clientX, event.clientY);
  state.hoverId = item ? item.id : null;
  elements.hoverText.textContent = item
    ? `${item.name}: alt ${formatNumber(item.altitude_deg, 1)} deg, az ${formatNumber(item.azimuth_deg, 1)} deg`
    : "Click empty sky to point camera";
  drawSky();
});
elements.canvas.addEventListener("mouseleave", () => {
  state.hoverId = null;
  elements.hoverText.textContent = "Click empty sky to point camera";
  drawSky();
});

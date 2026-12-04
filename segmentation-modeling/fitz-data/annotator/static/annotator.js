const CLASS_COLORS = { organoid: "#2dd4bf", rosette: "#f43f5e", infold: "#facc15" };
const CLASS_HOTKEYS = { "1": "organoid", "2": "rosette", "3": "infold" };
const CLOSE_DISTANCE_PX = 10;
const HANDLE_DISTANCE_PX = 8;
const TRACE_SPACING_PX = 10;
const SAVE_DELAY_MS = 300;
const CUT_LINE_COLOR = "#ffffff";

const canvas = document.getElementById("canvas");
const context = canvas.getContext("2d");
const imageListElement = document.getElementById("image-list");
const saveStatus = document.getElementById("save-status");

const state = {
  images: [],
  classes: [],
  scope: "image",
  crops: [],
  crop: null,
  currentPath: null,
  image: null,
  annotations: [],
  reviewed: false,
  view: { scale: 1, x: 0, y: 0 },
  mode: "draw",
  activeClass: "organoid",
  drawing: [],
  selectedIds: [],
  drag: null,
  mouse: null,
  spaceDown: false,
  overlayHidden: false,
  saveTimer: null,
  resolveTicket: 0,
  dirty: false,
};

const encodePath = (path) => path.split("/").map(encodeURIComponent).join("/");

function imageToScreen(point) {
  return [point[0] * state.view.scale + state.view.x, point[1] * state.view.scale + state.view.y];
}

function eventToImage(event) {
  const rect = canvas.getBoundingClientRect();
  return [
    (event.clientX - rect.left - state.view.x) / state.view.scale,
    (event.clientY - rect.top - state.view.y) / state.view.scale,
  ];
}

function eventToScreen(event) {
  const rect = canvas.getBoundingClientRect();
  return [event.clientX - rect.left, event.clientY - rect.top];
}

function clampToImage(point) {
  return [
    Math.min(Math.max(point[0], 0), state.image.naturalWidth),
    Math.min(Math.max(point[1], 0), state.image.naturalHeight),
  ];
}

function screenDistance(pointA, pointB) {
  const [ax, ay] = imageToScreen(pointA);
  const [bx, by] = imageToScreen(pointB);
  return Math.hypot(ax - bx, ay - by);
}

function pointInPolygon(point, polygon) {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, yi] = polygon[i];
    const [xj, yj] = polygon[j];
    if ((yi > point[1]) !== (yj > point[1]) &&
        point[0] < ((xj - xi) * (point[1] - yi)) / (yj - yi) + xi) {
      inside = !inside;
    }
  }
  return inside;
}

function selectedAnnotations() {
  return state.annotations.filter((annotation) => state.selectedIds.includes(annotation.id));
}

function selectedAnnotation() {
  const selected = selectedAnnotations();
  return selected.length === 1 ? selected[0] : undefined;
}

function newId() {
  return crypto.randomUUID();
}

// ---- rendering ----

function resizeCanvas() {
  const rect = canvas.parentElement.getBoundingClientRect();
  canvas.width = rect.width;
  canvas.height = rect.height;
  render();
}

const FIT_PADDING = 32; // CSS pixels of margin around the image when fitted

function fitView() {
  if (!state.image) return;
  const scale = Math.min(
    (canvas.width - 2 * FIT_PADDING) / state.image.naturalWidth,
    (canvas.height - 2 * FIT_PADDING) / state.image.naturalHeight,
  );
  state.view.scale = scale;
  state.view.x = (canvas.width - state.image.naturalWidth * scale) / 2;
  state.view.y = (canvas.height - state.image.naturalHeight * scale) / 2;
}

function tracePolygon(points, closed) {
  context.beginPath();
  points.forEach((point, index) => {
    const [x, y] = imageToScreen(point);
    if (index === 0) context.moveTo(x, y);
    else context.lineTo(x, y);
  });
  if (closed) context.closePath();
}

function render() {
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!state.image) return;

  const brightness = document.getElementById("brightness").value;
  const contrast = document.getElementById("contrast").value;
  context.filter = `brightness(${brightness}) contrast(${contrast})`;
  context.drawImage(
    state.image,
    state.view.x, state.view.y,
    state.image.naturalWidth * state.view.scale, state.image.naturalHeight * state.view.scale,
  );
  context.filter = "none";
  if (state.overlayHidden) return;

  if (state.crop) {
    tracePolygon(state.crop.outline, true);
    context.strokeStyle = CLASS_COLORS.organoid;
    context.lineWidth = 2;
    context.setLineDash([8, 6]);
    context.stroke();
    context.setLineDash([]);
  }

  for (const annotation of state.annotations) {
    const color = CLASS_COLORS[annotation.class];
    const selected = state.selectedIds.includes(annotation.id);
    tracePolygon(annotation.points, true);
    context.fillStyle = color + (selected ? "55" : "33");
    context.fill();
    context.strokeStyle = color;
    context.lineWidth = selected ? 3 : 1.5;
    context.stroke();
    if (selected && state.mode === "edit" && state.selectedIds.length === 1) {
      for (const point of annotation.points) {
        const [x, y] = imageToScreen(point);
        context.fillStyle = "#fff";
        context.fillRect(x - 3, y - 3, 6, 6);
      }
    }
  }

  if (state.drawing.length > 0) {
    const color = state.mode === "split" ? CUT_LINE_COLOR : CLASS_COLORS[state.activeClass];
    tracePolygon(state.drawing, false);
    if (state.mouse) {
      const [x, y] = imageToScreen(state.mouse);
      context.lineTo(x, y);
    }
    context.strokeStyle = color;
    context.lineWidth = 2;
    context.stroke();
    state.drawing.forEach((point, index) => {
      const [x, y] = imageToScreen(point);
      context.fillStyle = index === 0 ? "#fff" : color;
      context.beginPath();
      context.arc(x, y, index === 0 ? 5 : 3, 0, 2 * Math.PI);
      context.fill();
    });
  }
}

// ---- saving ----

function setSaveStatus(text) {
  saveStatus.textContent = text;
}

function scheduleSave() {
  state.dirty = true;
  setSaveStatus("unsaved");
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(saveNow, SAVE_DELAY_MS);
}

async function saveNow() {
  clearTimeout(state.saveTimer);
  const crop = state.scope === "crop" ? state.crop : null;
  if (!state.dirty || !(crop || state.currentPath)) return;
  const path = state.currentPath;
  const url = crop
    ? `/api/crop/${crop.crop_id}/${encodePath(crop.image_path)}`
    : `/api/annotations/${encodePath(path)}`;
  const body = { reviewed: state.reviewed, annotations: state.annotations };
  state.dirty = false;
  setSaveStatus("saving…");
  try {
    const response = await fetch(url, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!response.ok) throw new Error(await response.text());
    const entry = crop
      ? state.crops.find((item) => item.crop_id === crop.crop_id)
      : state.images.find((item) => item.path === path);
    entry.annotation_count = body.annotations.length;
    entry.reviewed = body.reviewed;
    renderImageList();
    setSaveStatus("saved");
  } catch (error) {
    state.dirty = true;
    setSaveStatus("SAVE FAILED: " + error.message);
  }
}

// ---- image list ----

function visibleImages() {
  const text = document.getElementById("filter-text").value.toLowerCase();
  const unreviewedOnly = document.getElementById("filter-unreviewed").checked;
  return state.images.filter((item) =>
    item.path.toLowerCase().includes(text) && !(unreviewedOnly && item.reviewed));
}

function visibleCrops() {
  const text = document.getElementById("filter-text").value.toLowerCase();
  const unreviewedOnly = document.getElementById("filter-unreviewed").checked;
  return state.crops.filter((item) =>
    item.image_path.toLowerCase().includes(text) && !(unreviewedOnly && item.reviewed));
}

function cropLabel(entry) {
  const siblings = state.crops.filter((item) => item.image_path === entry.image_path);
  return `${entry.image_path.split("/").pop()} #${siblings.indexOf(entry) + 1}/${siblings.length}`;
}

function renderCropList() {
  imageListElement.replaceChildren();
  for (const item of visibleCrops()) {
    const element = document.createElement("li");
    element.textContent = (item.outline_changed ? "⚠ " : "") + cropLabel(item);
    element.title = item.outline_changed ? "The organoid mask changed after this crop was made" : item.image_path;
    const isCurrent = state.crop && item.crop_id === state.crop.crop_id;
    element.className = (item.reviewed ? "reviewed " : "") + (isCurrent ? "current" : "");
    if (item.annotation_count > 0) {
      const count = document.createElement("span");
      count.className = "count";
      count.textContent = `(${item.annotation_count})`;
      element.append(count);
    }
    element.addEventListener("click", () => loadCrop(item));
    imageListElement.append(element);
  }
  const reviewedCount = state.crops.filter((item) => item.reviewed).length;
  document.getElementById("progress").textContent = `${reviewedCount} / ${state.crops.length} crops reviewed`;
}

function renderImageList() {
  if (state.scope === "crop") return renderCropList();
  imageListElement.replaceChildren();
  for (const item of visibleImages()) {
    const element = document.createElement("li");
    element.textContent = item.path.split("/").pop();
    element.title = item.path;
    element.className = (item.reviewed ? "reviewed " : "") + (item.path === state.currentPath ? "current" : "");
    if (item.annotation_count > 0) {
      const count = document.createElement("span");
      count.className = "count";
      count.textContent = `(${item.annotation_count})`;
      element.append(count);
    }
    element.addEventListener("click", () => loadImage(item.path));
    imageListElement.append(element);
  }
  const reviewedCount = state.images.filter((item) => item.reviewed).length;
  document.getElementById("progress").textContent = `${reviewedCount} / ${state.images.length} reviewed`;
}

async function loadImage(path) {
  await saveNow();
  const [saved, image] = await Promise.all([
    fetch(`/api/annotations/${encodePath(path)}`).then((response) => response.json()),
    new Promise((resolve, reject) => {
      const element = new Image();
      element.onload = () => resolve(element);
      element.onerror = reject;
      element.src = `/image/${encodePath(path)}`;
    }),
  ]);
  state.scope = "image";
  state.crop = null;
  state.currentPath = path;
  state.image = image;
  state.annotations = saved.annotations;
  state.reviewed = saved.reviewed;
  state.drawing = [];
  state.selectedIds = [];
  state.dirty = false;
  document.getElementById("reviewed").checked = state.reviewed;
  setSaveStatus("");
  if (!state.reviewed) {
    state.reviewed = true;
    document.getElementById("reviewed").checked = true;
    scheduleSave();
  }
  fitView();
  updateToolbar();
  renderImageList();
  render();
}

async function loadCrop(entry) {
  await saveNow();
  const record = await fetch(`/api/crop/${entry.crop_id}/${encodePath(entry.image_path)}`).then((response) => response.json());
  const image = await new Promise((resolve, reject) => {
    const element = new Image();
    element.onload = () => resolve(element);
    element.onerror = reject;
    element.src = `/crop-image/${encodePath(entry.image_path)}?box=${record.box.join(",")}`;
  });
  entry.outline_changed = record.outline_changed;
  state.scope = "crop";
  state.crop = record;
  state.currentPath = entry.image_path;
  state.image = image;
  state.annotations = record.annotations;
  state.reviewed = record.reviewed;
  state.drawing = [];
  state.selectedIds = [];
  state.dirty = false;
  if (state.activeClass === "organoid") state.activeClass = "rosette";
  document.getElementById("reviewed").checked = state.reviewed;
  setSaveStatus("");
  fitView();
  updateToolbar();
  renderImageList();
  render();
}

async function setScope(scope) {
  if (scope === state.scope) return;
  await saveNow();
  if (scope === "image") return loadImage(state.currentPath);
  const data = await fetch("/api/crops").then((response) => response.json());
  state.crops = data.crops;
  if (state.crops.length === 0) {
    setSaveStatus("No crops yet: mark at least one image Reviewed first.");
    return;
  }
  await loadCrop(state.crops.find((item) => item.image_path === state.currentPath) || state.crops[0]);
}

function stepImage(direction) {
  if (state.scope === "crop") {
    const list = visibleCrops();
    const index = list.findIndex((item) => item.crop_id === state.crop.crop_id);
    const next = list[index + direction];
    if (next) loadCrop(next);
    return;
  }
  const list = visibleImages();
  const index = list.findIndex((item) => item.path === state.currentPath);
  const next = list[index + direction];
  if (next) loadImage(next.path);
}

// ---- editing ----

function finishPolygon() {
  if (state.drawing.length < 3) return;
  const annotation = { id: newId(), class: state.activeClass, points: state.drawing };
  state.annotations.push(annotation);
  state.drawing = [];
  state.selectedIds = [annotation.id];
  // Existing masks win over a newly drawn one, so the new mask is the one that gets clipped.
  const existingIds = state.annotations.filter((other) => other.id !== annotation.id).map((other) => other.id);
  commitEdit(existingIds).then(() => {
    if (!state.annotations.some((other) => other.id === annotation.id)) {
      setSaveStatus("New mask was fully covered by existing organoid masks and was discarded.");
    }
  });
}

function setActiveClass(className) {
  if (state.scope === "crop" && className === "organoid") return;
  state.activeClass = className;
  if (state.mode === "edit" && state.selectedIds.length > 0) {
    selectedAnnotations().forEach((annotation) => { annotation.class = className; });
    commitEdit(state.selectedIds);
  }
  updateToolbar();
  render();
}

function setMode(mode) {
  state.mode = mode;
  state.drawing = [];
  if (mode === "draw") state.selectedIds = [];
  updateToolbar();
  render();
}

function updateToolbar() {
  document.querySelectorAll("#mode-buttons button").forEach((button) =>
    button.classList.toggle("active", button.dataset.mode === state.mode));
  const inCrop = state.scope === "crop";
  document.getElementById("scope-button").textContent = inCrop ? "Crops (C)" : "Full image (C)";
  const cropInfo = document.getElementById("crop-info");
  const warning = inCrop && state.crop.outline_changed ? " ⚠ organoid mask changed since this crop was made" : "";
  cropInfo.textContent = inCrop ? `Crop ${state.crop.crop_id.slice(0, 8)}${warning}` : "";
  document.querySelectorAll("#class-buttons button").forEach((button) => {
    button.hidden = inCrop && button.dataset.className === "organoid";
    const active = button.dataset.className === state.activeClass;
    button.classList.toggle("active", active);
    button.style.background = active ? CLASS_COLORS[button.dataset.className] : "";
  });
}

function deleteSelected() {
  if (state.selectedIds.length === 0) return;
  state.annotations = state.annotations.filter((annotation) => !state.selectedIds.includes(annotation.id));
  state.selectedIds = [];
  scheduleSave();
  render();
}

async function postGeometry(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    setSaveStatus(result.error || `geometry request failed (${response.status})`);
    return null;
  }
  return result;
}

function replaceAnnotations(removedIds, added) {
  state.annotations = state.annotations.filter((annotation) => !removedIds.includes(annotation.id));
  state.annotations.push(...added);
  state.selectedIds = added.map((annotation) => annotation.id);
  commitEdit(state.selectedIds);
}

// Organoid masks may not overlap. The masks just edited win; the server cuts them out of the others.
async function commitEdit(winnerIds) {
  if (state.scope === "crop") {
    scheduleSave();
    render();
    return;
  }
  const winners = state.annotations.filter((annotation) => winnerIds.includes(annotation.id));
  const others = state.annotations.filter((annotation) => !winnerIds.includes(annotation.id));
  state.annotations = [...others, ...winners];
  scheduleSave();
  render();
  const ticket = ++state.resolveTicket;
  const path = state.currentPath;
  const result = await postGeometry("/api/geometry/resolve", { annotations: state.annotations });
  if (!result || ticket !== state.resolveTicket || path !== state.currentPath) return;
  state.annotations = result.annotations;
  state.selectedIds = state.selectedIds.filter((id) => state.annotations.some((annotation) => annotation.id === id));
  scheduleSave();
  render();
}

async function mergeSelected() {
  const selected = selectedAnnotations();
  if (selected.length < 2) {
    setSaveStatus("Edit mode: shift-click two or more masks, then press U to merge.");
    return;
  }
  const result = await postGeometry("/api/geometry/union", { polygons: selected.map((annotation) => annotation.points) });
  if (!result) return;
  const merged = { id: newId(), class: selected[0].class, points: result.polygon };
  replaceAnnotations(selected.map((annotation) => annotation.id), [merged]);
}

function maskUnderLine(line) {
  let best = null;
  let bestCount = 0;
  for (const annotation of state.annotations) {
    const count = line.filter((point) => pointInPolygon(point, annotation.points)).length;
    if (count > bestCount) {
      best = annotation;
      bestCount = count;
    }
  }
  return best;
}

async function splitWithLine() {
  const line = state.drawing;
  state.drawing = [];
  render();
  if (line.length < 2) return;
  const target = maskUnderLine(line);
  if (!target) {
    setSaveStatus("Trace the line through a mask to split it.");
    return;
  }
  const result = await postGeometry("/api/geometry/split", { polygon: target.points, line });
  if (!result) return;
  const pieces = result.polygons.map((points) => ({ id: newId(), class: target.class, points }));
  replaceAnnotations([target.id], pieces);
}

function finishTrace() {
  if (state.mode === "split") splitWithLine();
  else closeTrace();
}

function handleMouseDown(event) {
  if (!state.image) return;
  if (event.button === 1 || state.spaceDown) {
    const [sx, sy] = eventToScreen(event);
    state.drag = { type: "pan", startX: sx, startY: sy, viewX: state.view.x, viewY: state.view.y };
    return;
  }
  if (event.button !== 0) return;
  const point = clampToImage(eventToImage(event));

  if (state.mode === "draw" || state.mode === "split") {
    if (state.drawing.length === 0) {
      state.drawing.push(point);
    } else {
      finishTrace();
    }
    render();
    return;
  }

  const selected = selectedAnnotation();
  if (selected && !event.shiftKey) {
    const vertexIndex = selected.points.findIndex((vertex) => screenDistance(point, vertex) < HANDLE_DISTANCE_PX);
    if (vertexIndex >= 0) {
      state.drag = { type: "vertex", annotation: selected, vertexIndex };
      return;
    }
  }
  const hit = [...state.annotations].reverse().find((annotation) => pointInPolygon(point, annotation.points));
  if (event.shiftKey) {
    if (hit) {
      const alreadySelected = state.selectedIds.includes(hit.id);
      state.selectedIds = alreadySelected
        ? state.selectedIds.filter((id) => id !== hit.id)
        : [...state.selectedIds, hit.id];
    }
  } else {
    state.selectedIds = hit ? [hit.id] : [];
  }
  if (hit && state.selectedIds.length === 1) state.activeClass = hit.class;
  updateToolbar();
  render();
}

function handleMouseMove(event) {
  if (!state.image) return;
  state.mouse = clampToImage(eventToImage(event));
  if (state.drag?.type === "pan") {
    const [sx, sy] = eventToScreen(event);
    state.view.x = state.drag.viewX + sx - state.drag.startX;
    state.view.y = state.drag.viewY + sy - state.drag.startY;
  } else if (state.drag?.type === "vertex") {
    state.drag.annotation.points[state.drag.vertexIndex] = state.mouse;
  } else if ((state.mode === "draw" || state.mode === "split") && state.drawing.length > 0) {
    const last = state.drawing[state.drawing.length - 1];
    if (screenDistance(state.mouse, last) >= TRACE_SPACING_PX) state.drawing.push(state.mouse);
  }
  render();
}

function handleMouseUp() {
  if (state.drag?.type === "vertex") commitEdit([state.drag.annotation.id]);
  state.drag = null;
}

function closeTrace() {
  if (state.drawing.length < 3) {
    state.drawing = [];
    return;
  }
  finishPolygon();
}

function handleWheel(event) {
  event.preventDefault();
  if (!state.image) return;
  const [sx, sy] = eventToScreen(event);
  const factor = event.deltaY < 0 ? 1.15 : 1 / 1.15;
  const newScale = Math.min(Math.max(state.view.scale * factor, 0.05), 40);
  const ratio = newScale / state.view.scale;
  state.view.x = sx - (sx - state.view.x) * ratio;
  state.view.y = sy - (sy - state.view.y) * ratio;
  state.view.scale = newScale;
  render();
}

function handleKeyDown(event) {
  if (event.target.tagName === "INPUT" && event.target.type === "search") return;
  if (event.code === "Space") {
    state.spaceDown = true;
    event.preventDefault();
    return;
  }
  if (CLASS_HOTKEYS[event.key]) return setActiveClass(CLASS_HOTKEYS[event.key]);
  switch (event.key.toLowerCase()) {
    case "c": return setScope(state.scope === "crop" ? "image" : "crop");
    case "w": return setMode("draw");
    case "d": return stepImage(-1);
    case "f": return stepImage(1);
    case "e": return setMode("edit");
    case "s": return setMode("split");
    case "u": return mergeSelected();
    case "enter": return state.mode === "split" ? splitWithLine() : finishPolygon();
    case "escape": state.drawing = []; state.selectedIds = []; return render();
    case "backspace":
      if (state.mode === "edit") return deleteSelected();
      state.drawing.pop();
      return render();
    case "z": fitView(); return render();
    case "h": state.overlayHidden = !state.overlayHidden; return render();
    case "n": return stepImage(1);
    case "p": return stepImage(-1);
    case "r": return toggleReviewed();
  }
}

function toggleReviewed() {
  state.reviewed = !state.reviewed;
  document.getElementById("reviewed").checked = state.reviewed;
  scheduleSave();
}

// ---- setup ----

async function init() {
  const data = await fetch("/api/images").then((response) => response.json());
  state.images = data.images;
  state.classes = data.classes;

  const classButtons = document.getElementById("class-buttons");
  data.classes.forEach((className, index) => {
    const button = document.createElement("button");
    button.dataset.className = className;
    button.textContent = `${index + 1} ${className}`;
    button.style.borderColor = CLASS_COLORS[className];
    button.addEventListener("click", () => setActiveClass(className));
    classButtons.append(button);
  });
  document.querySelectorAll("#mode-buttons button").forEach((button) =>
    button.addEventListener("click", () => setMode(button.dataset.mode)));
  document.getElementById("merge-button").addEventListener("click", mergeSelected);
  document.getElementById("scope-button").addEventListener("click", () =>
    setScope(state.scope === "crop" ? "image" : "crop"));

  document.getElementById("filter-text").addEventListener("input", renderImageList);
  document.getElementById("filter-unreviewed").addEventListener("change", renderImageList);
  document.getElementById("brightness").addEventListener("input", render);
  document.getElementById("contrast").addEventListener("input", render);
  document.getElementById("reviewed").addEventListener("change", (event) => {
    state.reviewed = event.target.checked;
    scheduleSave();
  });

  canvas.addEventListener("mousedown", handleMouseDown);
  window.addEventListener("mousemove", handleMouseMove);
  window.addEventListener("mouseup", handleMouseUp);
  canvas.addEventListener("wheel", handleWheel, { passive: false });
  window.addEventListener("keydown", handleKeyDown);
  window.addEventListener("keyup", (event) => { if (event.code === "Space") state.spaceDown = false; });
  window.addEventListener("resize", () => { resizeCanvas(); });
  window.addEventListener("beforeunload", () => { if (state.dirty) saveNow(); });

  updateToolbar();
  renderImageList();
  resizeCanvas();
  const firstUnreviewed = state.images.find((item) => !item.reviewed) || state.images[0];
  if (firstUnreviewed) loadImage(firstUnreviewed.path);
}

init();

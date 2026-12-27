import { loadPhoto, renderPhoto, renderHalfPair, canvasToJpeg, FRAMES, canFrame, loadFrameArt } from './render.js';
import { parseRollCsv, fileNumber, pairHalves } from './roll.js';

const $ = (s) => document.querySelector(s);
const state = {
  recipes: [],
  photos: [],          // {file, bitmap, date}
  roll: null,          // Map from ROLL.CSV
  choice: 'camera',    // 'camera' (from ROLL.CSV) or a recipe id
  frame: 'recipe',     // 'recipe' or a FRAMES entry
  date: 'recipe',      // 'recipe' | 'on' | 'off'
  caption: '',
  maxEdge: 2048,
  pairAll: false,      // treat every 2 photos as a half-frame pair (no ROLL.CSV needed)
  fixedDate: null,     // Date used when a photo has no real date (camera clock was reset)
};

const items = () => pairHalves(state.photos, state.roll, state.pairAll);

function renderItem(item, maxEdge) {
  const recipe = recipeFor(item.photos[0]);
  const opts = optsFor(recipe, maxEdge, item.photos[0]);
  if (item.half) return renderHalfPair(item.photos[0], item.photos[1] || null, recipe, opts);
  return renderPhoto(item.photos[0], recipe, opts);
}

const itemName = (item) => item.photos.map((p) => p.file.name.replace(/\.jpe?g$/i, '')).join('+');

const byId = (id) => state.recipes.find((r) => r.id === id);

function recipeFor(photo) {
  if (state.choice === 'camera' && state.roll) {
    const hit = state.roll.get(fileNumber(photo.file.name));
    if (hit && byId(hit.recipe)) return byId(hit.recipe);
  }
  return byId(state.choice) || state.recipes[0];
}

// Photos listed in ROLL.CSV were framed + dated IN the camera already: by default
// the app adds no second frame or date to them (you can still pick one on purpose).
const fromCamera = (photo) => !!(state.roll && state.roll.has(fileNumber(photo.file.name)));

function optsFor(recipe, maxEdge, photo) {
  const camFramed = photo ? fromCamera(photo) : false;
  return {
    maxEdge,
    frame: state.frame === 'recipe' ? (camFramed ? 'none' : recipe.frame) : state.frame,
    date: state.date === 'recipe' ? (camFramed ? false : recipe.date) : state.date === 'on',
    caption: state.caption,
    fixedDate: state.fixedDate,
  };
}

// ---------------------------------------------------------------- UI
function renderChips() {
  const el = $('#recipes');
  el.innerHTML = '';
  const chips = [];
  if (state.roll) chips.push({ id: 'camera', name: '📷 As shot on camera' });
  chips.push(...state.recipes.filter((r) => canFrame(r.frame)));   // camera-only looks can't be added here
  if (state.choice === 'camera' && !state.roll) state.choice = state.recipes[0]?.id;
  for (const r of chips) {
    const b = document.createElement('button');
    b.className = 'chip' + (state.choice === r.id ? ' on' : '');
    b.textContent = r.model ? `${r.model} · ${r.name}` : r.name;   // "Contax T3 · Kodak Gold 200"
    b.onclick = () => { state.choice = r.id; renderChips(); renderGrid(); };
    el.append(b);
  }
}

let renderToken = 0;
async function renderGrid() {
  const token = ++renderToken;
  const grid = $('#grid');
  grid.innerHTML = '';
  $('#empty').hidden = state.photos.length > 0;
  $('#saveAll').disabled = state.photos.length === 0;
  const list = items();
  for (const item of list) {
    const card = document.createElement('figure');
    card.className = 'card loading' + (item.half ? ' half' : '');
    const cap = document.createElement('figcaption');
    cap.textContent = `${item.half ? '½ ' : ''}${itemName(item)} · ${recipeFor(item.photos[0]).name}`;
    card.append(cap);
    grid.append(card);
  }
  // render one at a time so the page stays responsive on a phone
  for (let i = 0; i < list.length; i++) {
    await new Promise((r) => setTimeout(r, 0));
    if (token !== renderToken) return;           // a newer render started
    const canvas = renderItem(list[i], 720);
    const card = grid.children[i];
    card.classList.remove('loading');
    card.prepend(canvas);
    card.onclick = () => openPreview(list[i]);
  }
}

async function openPreview(item) {
  const dlg = $('#preview');
  const recipe = recipeFor(item.photos[0]);
  $('#previewTitle').textContent = `${itemName(item)} · ${recipe.name}`;
  const box = $('#previewImg');
  box.innerHTML = '<p class="muted">Developing…</p>';
  dlg.showModal();
  await new Promise((r) => setTimeout(r, 30));
  const canvas = renderItem(item, 1600);
  box.innerHTML = '';
  box.append(canvas);
  $('#saveOne').onclick = () => saveFiles([item]);
}

async function saveFiles(list) {
  const status = $('#status');
  const files = [];
  for (let i = 0; i < list.length; i++) {
    status.textContent = `Developing ${i + 1}/${list.length}…`;
    await new Promise((r) => setTimeout(r, 0));
    const recipe = recipeFor(list[i].photos[0]);
    const canvas = renderItem(list[i], state.maxEdge);
    const blob = await canvasToJpeg(canvas);
    const name = itemName(list[i]) + (list[i].half ? '_half' : '') + `_${recipe.id}.jpg`;
    files.push(new File([blob], name, { type: 'image/jpeg' }));
  }
  status.textContent = '';
  // Phone: share sheet -> "Save to Gallery" / Photos. Laptop: plain downloads.
  if (navigator.canShare && navigator.canShare({ files })) {
    try { await navigator.share({ files, title: 'CanonMod' }); return; }
    catch (e) { if (e.name === 'AbortError') return; }
  }
  for (const f of files) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(f);
    a.download = f.name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
}

async function addFiles(fileList) {
  const status = $('#status');
  const files = [...fileList];
  for (const f of files.filter((f) => /\.csv$/i.test(f.name) || f.type === 'text/csv')) {
    state.roll = parseRollCsv(await f.text());
    state.choice = 'camera';
  }
  const jpegs = files.filter((f) => /\.jpe?g$/i.test(f.name) || f.type === 'image/jpeg');
  for (let i = 0; i < jpegs.length; i++) {
    status.textContent = `Loading ${i + 1}/${jpegs.length}…`;
    try { state.photos.push(await loadPhoto(jpegs[i])); }
    catch (e) { console.warn('skip', jpegs[i].name, e); }
  }
  // shooting order = file number (dates can be missing after a clock reset,
  // and half-frame A/B pairs depend on this order)
  state.photos.sort((a, b) => (fileNumber(a.file.name) ?? 1e9) - (fileNumber(b.file.name) ?? 1e9)
    || a.file.name.localeCompare(b.file.name));
  status.textContent = state.roll ? `Roll log loaded (${state.roll.size} shots).` : '';
  renderChips();
  renderGrid();
}

async function init() {
  await loadFrameArt();                       // wedding art frames (frames/*.png)
  const res = await fetch('recipes.json');
  state.recipes = (await res.json()).recipes;
  state.choice = state.recipes[0].id;

  const frameSel = $('#frame');
  for (const f of FRAMES) frameSel.append(new Option(f, f));
  frameSel.onchange = () => { state.frame = frameSel.value; renderGrid(); };
  $('#date').onchange = (e) => { state.date = e.target.value; renderGrid(); };
  $('#fixedDate').onchange = (e) => {
    const v = e.target.value;                       // "2026-12-12"
    state.fixedDate = v ? new Date(v + 'T12:00:00') : null;
    renderGrid();
  };
  $('#size').onchange = (e) => { state.maxEdge = +e.target.value; };
  $('#caption').oninput = (e) => { state.caption = e.target.value; };
  $('#caption').onchange = () => renderGrid();
  $('#files').onchange = (e) => { addFiles(e.target.files); e.target.value = ''; };
  $('#clear').onclick = () => { state.photos = []; state.roll = null; renderChips(); renderGrid(); };
  $('#saveAll').onclick = () => saveFiles(items());
  $('#pairAll').onchange = (e) => { state.pairAll = e.target.checked; renderGrid(); };
  $('#closePreview').onclick = () => $('#preview').close();

  renderChips();
  renderGrid();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
}

init();

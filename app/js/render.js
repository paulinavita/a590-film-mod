// Browser-only: decode a photo, run the film engine, add frame + date stamp.
import { applyFilm } from './film.js';
import { readExifDate, formatStamp, plausibleDate } from './exif.js';

export async function loadPhoto(file) {
  const buf = await file.arrayBuffer();
  // only trust real dates: a reset camera clock writes 1980 into the photo.
  // The file's modified time is only a fallback for photos with NO camera date
  // (it's usually when the photo was copied, not when it was taken).
  const exif = readExifDate(buf);
  const date = exif ? plausibleDate(exif) : plausibleDate(new Date(file.lastModified));
  // createImageBitmap applies the EXIF rotation (A590 has an orientation sensor)
  const bitmap = await createImageBitmap(new Blob([buf], { type: file.type || 'image/jpeg' }));
  return { file, bitmap, date };
}

// Stable seed per file so re-rendering gives identical grain.
function seedFor(name) {
  let h = 2166136261;
  for (const ch of name) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  return h >>> 0;
}

export function renderPhoto(photo, recipe, opts = {}) {
  const { maxEdge = 2048 } = opts;
  const { bitmap } = photo;
  const s = Math.min(1, maxEdge / Math.max(bitmap.width, bitmap.height));
  const w = Math.round(bitmap.width * s), h = Math.round(bitmap.height * s);
  const work = document.createElement('canvas');
  work.width = w; work.height = h;
  work.getContext('2d').drawImage(bitmap, 0, 0, w, h);
  return develop(work, photo, recipe, opts);
}

// HALF FRAME (same layout as the camera, CMFRAME.half_slice): A keeps the LEFT
// half of the frame, B the RIGHT half, with a thin gap between them.
export function halfSlice(w, h, letter = 'A') {
  const even = (n) => Math.floor(n) - (Math.floor(n) % 2);
  const half = even(w / 2);
  const gap = even(w / 60);
  return letter === 'B' ? { x: half + gap / 2, w: w - half - gap / 2 } : { x: 0, w: half - gap / 2 };
}

export function renderHalfPair(a, b, recipe, opts = {}) {
  // Same result as the camera's RAW sum: A's left half + B's right half.
  const { maxEdge = 2048 } = opts;
  const w0 = a.bitmap.width, h0 = a.bitmap.height;
  const s = Math.min(1, maxEdge / Math.max(w0, h0));
  const W = Math.round(w0 * s), H = Math.round(h0 * s);
  const work = document.createElement('canvas');
  work.width = W; work.height = H;
  const c = work.getContext('2d');
  c.fillStyle = '#0b0b0b';
  c.fillRect(0, 0, W, H);
  [[a, 'A'], [b, 'B']].forEach(([p, letter]) => {
    if (!p) return;                                    // A without B: right half stays dark
    const sl = halfSlice(p.bitmap.width, p.bitmap.height, letter);
    c.drawImage(p.bitmap, sl.x, 0, sl.w, p.bitmap.height, sl.x * s, 0, sl.w * s, H);
  });
  return develop(work, a, recipe, { ...opts, date: false });   // camera already dated it
}

// film look + date + frame on an already-composed canvas
function develop(work, photo, recipe, opts) {
  const { frame = recipe.frame, date = recipe.date, caption = '' } = opts;
  const w = work.width, h = work.height;
  const wc = work.getContext('2d', { willReadFrequently: true });
  const img = wc.getImageData(0, 0, w, h);
  applyFilm(img, recipe.film, { seed: seedFor(photo.file.name) });
  wc.putImageData(img, 0, 0);

  // 2. date stamp sits on the photo (like a real film camera burns it in)
  // no trustworthy date (camera clock was reset) -> the fixed date if given, else no stamp
  const when = photo.date || opts.fixedDate || null;
  const stamp = date && when ? formatStamp(when, opts.dateStyle) : null;
  // art frames cover the bottom-right corner: their date goes inside the window
  if (isArtFrame(frame)) return artFrame(work, frame, stamp);
  if (stamp) drawDate(wc, w, h, stamp);

  // 3. frame around it
  return drawFrame(work, frame, { caption: caption || recipe.name, recipe });
}

function drawDate(ctx, w, h, text) {
  const size = Math.round(h * 0.045);
  drawDateAt(ctx, w - size * 1.2, h - size * 1.0, size, text);
}

function drawDateAt(ctx, x, y, size, text) {
  ctx.save();
  ctx.font = `bold ${size}px "Courier New", ui-monospace, monospace`;
  ctx.textAlign = 'right';
  ctx.textBaseline = 'alphabetic';
  ctx.shadowColor = 'rgba(255, 120, 30, 0.9)';
  ctx.shadowBlur = size * 0.5;
  ctx.fillStyle = '#ff9a3c';
  ctx.globalAlpha = 0.92;
  ctx.fillText(text, x, y);
  ctx.shadowBlur = 0;
  ctx.globalAlpha = 0.6;
  ctx.fillStyle = '#ffd27a';
  ctx.fillText(text, x, y);   // hot centre, like LED-burned digits
  ctx.restore();
}

// looks whose frame only the camera can paint (receipt, photo strip, viewfinder) are not in
// this list: the app does not offer them, photos shot with them arrive already framed
export const canFrame = (kind) => !kind || FRAMES.includes(kind);
export const FRAMES = ['none', 'thin-white', 'white-bars', 'cinestill', 'polaroid', 'black-film', 'rounded', 'cinema', 'wedding', 'wedding-simple'];

// full-picture art frames (made by tools/frame_art.py --app): the photo shows
// through a see-through window; WINDOW is that window as fractions of the picture
const ART = { 'wedding': 'frames/wedding.png', 'wedding-simple': 'frames/wedding-simple.png' };
const ART_WINDOW = { x1: 0.0884, y1: 0.1797, x2: 0.9097, y2: 0.8698 };
const artImages = {};
export function loadFrameArt() {
  return Promise.all(Object.entries(ART).map(([k, src]) => new Promise((resolve) => {
    const im = new Image();
    im.onload = () => { artImages[k] = im; resolve(); };
    im.onerror = () => resolve();                     // missing art: that frame draws nothing
    im.src = src;
  })));
}
export const isArtFrame = (kind) => kind in ART;

function artFrame(photo, kind, dateText) {
  const im = artImages[kind];
  if (!im) return photo;
  const out = document.createElement('canvas');
  out.width = photo.width; out.height = photo.height;
  const c = out.getContext('2d');
  c.drawImage(photo, 0, 0);
  c.drawImage(im, 0, 0, out.width, out.height);
  if (dateText) {                                    // inside the window, top right (clear of the art)
    const h = out.height;
    drawDateAt(c, out.width * (ART_WINDOW.x2 - 0.03), h * (ART_WINDOW.y1 + 0.09), Math.round(h * 0.04), dateText);
  }
  return out;
}

function drawFrame(photo, kind, { caption }) {
  const w = photo.width, h = photo.height;
  if (kind === 'none' || !kind) return photo;
  if (kind === 'cinema') return cinemaFrame(photo, caption);
  if (kind === 'cinestill') return cinestillFrame(photo);
  if (kind === 'rounded') return roundedFrame(photo);

  let L, T, R, B, bg;
  if (kind === 'thin-white') { L = T = R = B = Math.round(w * 0.03); bg = '#fbfaf6'; }
  else if (kind === 'white-bars') { L = R = 0; T = B = Math.round(h * 0.087); bg = '#fbfaf6'; }  // white top + bottom, like a post
  else if (kind === 'polaroid') { L = T = R = Math.round(w * 0.05); B = Math.round(w * 0.22); bg = '#f3efe6'; }
  else if (kind === 'black-film') { L = R = Math.round(w * 0.03); T = B = Math.round(h * 0.11); bg = '#0d0d0d'; }
  else return photo;

  const out = document.createElement('canvas');
  out.width = w + L + R; out.height = h + T + B;
  const c = out.getContext('2d');
  c.fillStyle = bg;
  c.fillRect(0, 0, out.width, out.height);
  c.drawImage(photo, L, T);

  if (kind === 'polaroid') {
    c.fillStyle = '#2b2a28';
    c.font = `${Math.round(B * 0.28)}px "Marker Felt", "Segoe Print", "Comic Sans MS", cursive`;
    c.textAlign = 'center'; c.textBaseline = 'middle';
    c.fillText(caption, out.width / 2, T + h + B * 0.5);
  }
  if (kind === 'black-film') {
    // sprocket holes + edge print, like a 35mm negative scan
    const hole = Math.round(T * 0.32), gap = Math.round(hole * 0.8);
    c.fillStyle = '#e9e4d8';
    for (let x = gap; x < out.width - hole; x += hole + gap) {
      roundRect(c, x, T * 0.12, hole, hole * 1.3, hole * 0.2);
      roundRect(c, x, out.height - T * 0.12 - hole * 1.3, hole, hole * 1.3, hole * 0.2);
    }
    c.fillStyle = '#f0902d';
    c.font = `bold ${Math.round(T * 0.17)}px ui-monospace, "Courier New", monospace`;
    c.textBaseline = 'middle'; c.textAlign = 'left';
    c.fillText(`CANONMOD 400  ${caption.toUpperCase()}`, L, T * 0.78);
    c.textAlign = 'right';
    c.fillText('▶ 24A', out.width - R, out.height - T * 0.78);
  }
  return out;
}

// CineStill 800T film strip painted over the photo (same layout as the camera's
// CMFRAME "cinestill"): black base, 8 dark holes with an umber rim, lemon edge print
function cinestillFrame(photo, n = 8) {
  const w = photo.width, h = photo.height;
  const out = document.createElement('canvas');
  out.width = w; out.height = h;
  const c = out.getContext('2d');
  c.drawImage(photo, 0, 0);
  const B = Math.round(h * 0.16), side = Math.round(w / 100);
  c.fillStyle = '#000';
  c.fillRect(0, 0, w, B); c.fillRect(0, h - B, w, B);
  c.fillRect(0, 0, side, h); c.fillRect(w - side, 0, side, h);
  const pitch = w / 8, hw = pitch * 0.52, hh = B * 0.5;
  const holes = [B - B * 0.04 - hh, h - B + B * 0.04];
  c.strokeStyle = '#4b2812'; c.lineWidth = Math.max(2, w / 250);
  for (let i = 0; i < 8; i++) {
    const x = pitch * i + (pitch - hw) / 2;
    for (const y of holes) { c.beginPath(); c.roundRect ? c.roundRect(x, y, hw, hh, hw / 6) : c.rect(x, y, hw, hh); c.stroke(); }
  }
  const size = Math.round(B * 0.3);
  c.fillStyle = '#e6df4c';
  c.font = `bold ${size}px ui-monospace, "Courier New", monospace`;
  c.textBaseline = 'middle';
  const yTop = holes[0] / 2, yBot = holes[1] + hh + (h - holes[1] - hh) / 2;
  c.textAlign = 'left';  c.fillText(`8100-${n}`, w * 0.22, yTop);
  c.textAlign = 'right'; c.fillText('CINESTILL 800T', w * 0.94, yTop);
  c.textAlign = 'left';  c.fillText(`${n}`, w * 0.38, yBot);
  c.textAlign = 'right'; c.fillText(`▶${n}A`, w * 0.86, yBot);
  return out;
}

// 2.39:1 letterbox bars painted over the photo, caption as a subtitle
function cinemaFrame(photo, caption) {
  const w = photo.width, h = photo.height;
  const bar = Math.round((h - w / 2.39) / 2);
  const out = document.createElement('canvas');
  out.width = w; out.height = h;
  const c = out.getContext('2d');
  c.drawImage(photo, 0, 0);
  c.fillStyle = '#000';
  c.fillRect(0, 0, w, bar);
  c.fillRect(0, h - bar, w, bar);
  c.fillStyle = '#f4f1ea';
  c.font = `${Math.round(bar * 0.28)}px ui-monospace, "Courier New", monospace`;
  c.textAlign = 'center'; c.textBaseline = 'middle';
  c.fillText(caption.toUpperCase(), w / 2, h - bar / 2);
  return out;
}

// thin white border + rounded picture corners
function roundedFrame(photo) {
  const w = photo.width, h = photo.height, t = Math.round(h * 0.025), r = Math.round(h * 0.07);
  const out = document.createElement('canvas');
  out.width = w + 2 * t; out.height = h + 2 * t;
  const c = out.getContext('2d');
  c.fillStyle = '#fbfaf6';
  c.fillRect(0, 0, out.width, out.height);
  c.save();
  c.beginPath();
  c.moveTo(t + r, t);
  c.arcTo(t + w, t, t + w, t + h, r);
  c.arcTo(t + w, t + h, t, t + h, r);
  c.arcTo(t, t + h, t, t, r);
  c.arcTo(t, t, t + w, t, r);
  c.closePath();
  c.clip();
  c.drawImage(photo, t, t);
  c.restore();
  return out;
}

function roundRect(c, x, y, w, h, r) {
  c.beginPath();
  c.moveTo(x + r, y);
  c.arcTo(x + w, y, x + w, y + h, r);
  c.arcTo(x + w, y + h, x, y + h, r);
  c.arcTo(x, y + h, x, y, r);
  c.arcTo(x, y, x + w, y, r);
  c.fill();
}

export function canvasToJpeg(canvas, quality = 0.92) {
  return new Promise((res) => canvas.toBlob(res, 'image/jpeg', quality));
}

// Run: node --test test/
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { applyFilm, buildLuts, leakAmount } from '../app/js/film.js';
import { readExifDate, parseExifDateString, formatStamp, plausibleDate } from '../app/js/exif.js';
import { parseRollCsv, fileNumber, pairHalves } from '../app/js/roll.js';
import { halfSlice, canFrame, FRAMES } from '../app/js/render.js';

const recipes = JSON.parse(readFileSync(new URL('../recipes/recipes.json', import.meta.url))).recipes;

function makeImg(w, h, fn) {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const [r, g, b] = fn(x, y); const i = (y * w + x) * 4;
    data[i] = r; data[i + 1] = g; data[i + 2] = b; data[i + 3] = 255;
  }
  return { data, width: w, height: h };
}
const gradient = () => makeImg(64, 48, (x, y) => [x * 4, y * 5, 128]);

test('the app offers only looks whose frame it can draw', () => {
  const app = JSON.parse(readFileSync(new URL('../app/recipes.json', import.meta.url))).recipes;
  const hidden = app.filter((r) => !canFrame(r.frame)).map((r) => r.id);
  assert.deepEqual(hidden, ['receipt', 'photostrip', 'viewfinder']);
  assert.ok(app.filter((r) => canFrame(r.frame)).every((r) => FRAMES.includes(r.frame)));
});

test('fade lifts pure black and lowers pure white', () => {
  const [r] = buildLuts({ fade: 0.2 });
  assert.ok(r[0] >= 45, `black lifted to ${r[0]}`);
  assert.ok(r[255] < 255, `white lowered to ${r[255]}`);
});

test('warmth pushes red up and blue down', () => {
  const [r, , b] = buildLuts({ warmth: 0.5 });
  assert.ok(r[128] > 128 && b[128] < 128);
});

test('identity film leaves the image unchanged', () => {
  const img = gradient(); const before = img.data.slice();
  applyFilm(img, {});
  assert.deepEqual(img.data, before);
});

test('B&W recipe gives grey pixels (r == g == b)', () => {
  const bw = recipes.find((r) => r.film.bw);
  const img = applyFilm(gradient(), { ...bw.film, grain: 0, vignette: 0 });
  for (let i = 0; i < img.data.length; i += 4) {
    assert.ok(Math.abs(img.data[i] - img.data[i + 1]) <= 1 && Math.abs(img.data[i + 1] - img.data[i + 2]) <= 1);
  }
});

test('vignette darkens corners more than the centre', () => {
  const img = applyFilm(makeImg(80, 60, () => [200, 200, 200]), { vignette: 0.6 });
  const px = (x, y) => img.data[(y * 80 + x) * 4];
  assert.ok(px(0, 0) < px(40, 30) - 30);
});

test('grain is deterministic for the same seed and varies with another', () => {
  const a = applyFilm(gradient(), { grain: 0.5 }, { seed: 7 }).data;
  const b = applyFilm(gradient(), { grain: 0.5 }, { seed: 7 }).data;
  const c = applyFilm(gradient(), { grain: 0.5 }, { seed: 8 }).data;
  assert.deepEqual(a, b);
  assert.notDeepEqual(a, c);
});

test('halation adds red glow next to a bright spot', () => {
  const w = 200, h = 200;
  const img = makeImg(w, h, (x, y) => ((x - 100) ** 2 + (y - 100) ** 2 < 100 ? [255, 255, 255] : [40, 40, 40]));
  applyFilm(img, { halation: 1 });
  const i = (100 * w + 116) * 4; // just outside the bright dot
  assert.ok(img.data[i] > img.data[i + 2] + 5, `red ${img.data[i]} vs blue ${img.data[i + 2]}`);
});

test('light leak only near its edge', () => {
  assert.ok(leakAmount('left', 0.01, 0.3) > 0.8);
  assert.ok(leakAmount('left', 0.9, 0.3) < 0.01);
  assert.equal(leakAmount('none', 0, 0), 0);
});

test('every recipe runs without NaN and keeps alpha', () => {
  for (const r of recipes) {
    const img = applyFilm(gradient(), r.film, { seed: 3 });
    for (let i = 0; i < img.data.length; i += 4) assert.equal(img.data[i + 3], 255);
  }
});

test('EXIF date string + stamp format', () => {
  const d = parseExifDateString('2026:11:23 14:05:09');
  assert.equal(formatStamp(d), "'26 11 23");
  assert.equal(formatStamp(d, 'dd-mm-yy'), "23 11 '26");
  assert.equal(parseExifDateString('garbage'), null);
});

test('readExifDate parses a minimal little-endian Canon-style JPEG', () => {
  // SOI, APP1 Exif, TIFF II, IFD0 -> ExifIFD -> DateTimeOriginal
  const date = '2026:11:23 14:05:09\0';
  const tiff = [];
  const u16 = (v) => tiff.push(v & 255, v >> 8);
  const u32 = (v) => tiff.push(v & 255, (v >> 8) & 255, (v >> 16) & 255, v >>> 24);
  tiff.push(0x49, 0x49); u16(42); u32(8);              // header, IFD0 at 8
  u16(1); u16(0x8769); u16(4); u32(1); u32(26); u32(0); // IFD0: ExifIFD ptr -> 26
  u16(1); u16(0x9003); u16(2); u32(20); u32(44); u32(0); // ExifIFD: DTO at 44
  for (const ch of date) tiff.push(ch.charCodeAt(0));
  const app1 = [0x45, 0x78, 0x69, 0x66, 0, 0, ...tiff];
  const len = app1.length + 2;
  const bytes = new Uint8Array([0xff, 0xd8, 0xff, 0xe1, len >> 8, len & 255, ...app1, 0xff, 0xd9]);
  const d = readExifDate(bytes.buffer);
  assert.equal(d.getFullYear(), 2026); assert.equal(d.getDate(), 23); assert.equal(d.getHours(), 14);
});

test('ROLL.CSV parsing and file numbers', () => {
  const m = parseRollCsv('file_no,recipe,roll,shot\r\n1234,golden,3,12\n\n# note\n1235,bw,3,13\n');
  assert.equal(m.size, 2);
  assert.deepEqual(m.get(1234), { recipe: 'golden', roll: 3, shot: 12, half: null });
  assert.equal(fileNumber('IMG_1234.JPG'), 1234);
  assert.equal(fileNumber('photo.png'), null);
});

test('half frames: A+B pair up, lone A and normal shots stay single', () => {
  const roll = parseRollCsv('file_no,recipe,roll,shot,half\n1,golden,1,1,\n2,golden,1,2,A\n3,golden,1,3,B\n4,golden,1,4,A\n5,golden,1,5,\n');
  const photos = [1, 2, 3, 4, 5].map((n) => ({ file: { name: `IMG_000${n}.JPG` } }));
  const items = pairHalves(photos, roll);
  assert.deepEqual(items.map((it) => it.photos.map((p) => p.file.name.slice(7, 8)).join('+') + (it.half ? 'h' : '')),
    ['1', '2+3h', '4h', '5']);
});

test('half frames: "pair every 2" works without ROLL.CSV', () => {
  const photos = [1, 2, 3].map((n) => ({ file: { name: `IMG_000${n}.JPG` } }));
  const items = pairHalves(photos, null, true);
  assert.equal(items.length, 2);
  assert.equal(items[0].photos.length, 2);
  assert.equal(items[1].photos.length, 1);
});

test('half slices: A = left half, B = right half, same numbers as the camera', () => {
  // CMFRAME.half_slice(3264, 2448): half = 1632, gap = even(3264/60) = 54
  assert.deepEqual(halfSlice(3264, 2448, 'A'), { x: 0, w: 1605 });
  assert.deepEqual(halfSlice(3264, 2448, 'B'), { x: 1659, w: 1605 });
});

test('half frame pasted in the camera (A then P, normal photo between): only the print shows', () => {
  const roll = parseRollCsv('file_no,recipe,roll,shot,half\n20,golden,1,1,A\n21,golden,1,2,\n22,golden,1,3,P\n23,golden,1,4,A\n');
  const photos = [20, 21, 22, 23].map((n) => ({ file: { name: `IMG_00${n}.JPG` } }));
  const items = pairHalves(photos, roll);
  assert.deepEqual(items.map((it) => it.photos.map((p) => p.file.name).join('+') + (it.print ? ' print' : '') + (it.half ? ' half' : '')),
    ['IMG_0021.JPG', 'IMG_0022.JPG print', 'IMG_0023.JPG half']);
});

test('half frames joined in the camera (P row): only the print shows', () => {
  const roll = parseRollCsv('file_no,recipe,roll,shot,half\n9,golden,1,5,A\n10,golden,1,6,B\n11,golden,1,6,P\n12,golden,1,7,A\n');
  const photos = [9, 10, 11, 12].map((n) => ({ file: { name: `IMG_00${String(n).padStart(2, '0')}.JPG` } }));
  const items = pairHalves(photos, roll);
  assert.deepEqual(items.map((it) => it.photos.map((p) => p.file.name).join('+') + (it.print ? ' print' : '') + (it.half ? ' half' : '')),
    ['IMG_0011.JPG print', 'IMG_0012.JPG half']);
});

test('reset-clock dates (1980, 2008) are not trusted; real ones are', () => {
  assert.equal(plausibleDate(new Date(1980, 0, 1)), null);
  assert.equal(plausibleDate(new Date(2008, 0, 1)), null);
  assert.equal(plausibleDate(new Date('invalid')), null);
  const d = new Date(2026, 11, 12);
  assert.equal(plausibleDate(d), d);
});

test('half frames: A pairs with the next B even with a normal photo in between', () => {
  const roll = parseRollCsv('file_no,recipe,roll,shot,half\n1,golden,1,1,A\n2,golden,1,2,\n3,golden,1,3,B\n');
  const photos = [1, 2, 3].map((n) => ({ file: { name: `IMG_000${n}.JPG` } }));
  const items = pairHalves(photos, roll);
  assert.deepEqual(items.map((it) => it.photos.map((p) => p.file.name.slice(7, 8)).join('+')), ['1+3', '2']);
});

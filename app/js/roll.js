// Reads CHDK/LOGS/ROLL.CSV written by the camera script, so each photo
// automatically gets the recipe that was chosen on the camera when it was taken.
//
// Format (one line per shot):  file_no,recipe_id,roll_no,shot_in_roll[,half]
//   e.g. 1234,golden,3,12     -> IMG_1234.JPG was shot with "golden"
//        1235,golden,3,13,A   -> half-frame exposure A (pairs with the next B)

export function parseRollCsv(text) {
  const map = new Map();
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#') || line.startsWith('file_no')) continue;
    const [fileNo, recipe, roll, shot, half] = line.split(',').map((s) => s.trim());
    const n = parseInt(fileNo, 10);
    if (!Number.isFinite(n) || !recipe) continue;
    map.set(n, {
      recipe, roll: parseInt(roll, 10) || null, shot: parseInt(shot, 10) || null,
      half: half === 'A' || half === 'B' || half === 'P' ? half : null,   // P = print joined in camera
    });
  }
  return map;
}

// "IMG_1234.JPG" -> 1234 ; anything else -> null
export function fileNumber(name) {
  const m = /(\d{4})\.jpe?g$/i.exec(name || '');
  return m ? parseInt(m[1], 10) : null;
}

// Group photos into print items. Half-frame exposures (A then B, from ROLL.CSV,
// or every photo when `pairAll` is on) become one item with two photos.
//   photos: [{file: {name}}...] in shooting order
//   returns [{ photos: [p] } | { photos: [a, b], half: true }]
export function pairHalves(photos, roll, pairAll = false) {
  const items = [];
  const halfOf = (p) => (roll ? roll.get(fileNumber(p.file.name))?.half : null) || null;
  // Halves already joined IN THE CAMERA: show only the print ("P" row). Two
  // camera builds: A, B, P (merge + develop) or A, P (B pasted A in: B IS the
  // print). Normal photos may sit in between, so walk the rows in order.
  const joined = new Set();
  if (roll) {
    let a = null, b = null;
    for (const [n, r] of [...roll].sort((x, y) => x[0] - y[0])) {
      if (r.half === 'A') { a = n; b = null; }
      else if (r.half === 'B') b = n;
      else if (r.half === 'P') {
        if (a !== null) joined.add(a);
        if (b !== null) joined.add(b);
        a = b = null;
      }
    }
  }
  const used = new Set();                               // photo indexes already in a pair
  for (let i = 0; i < photos.length; i++) {
    const p = photos[i];
    if (joined.has(fileNumber(p.file.name))) continue;
    if (used.has(i)) continue;
    const h = halfOf(p);
    if (h === 'P') { items.push({ photos: [p], print: true }); continue; }
    if (pairAll) {
      const next = photos[i + 1];
      if (next) { items.push({ photos: [p, next], half: true }); used.add(i + 1); continue; }
      items.push({ photos: [p], half: true });
      continue;
    }
    if (h === 'A') {
      // its B is the next half-frame photo, even with normal photos in between
      let j = i + 1;
      while (j < photos.length && !['A', 'B'].includes(halfOf(photos[j]))) j += 1;
      if (j < photos.length && halfOf(photos[j]) === 'B' && !used.has(j)) {
        items.push({ photos: [p, photos[j]], half: true }); used.add(j); continue;
      }
      items.push({ photos: [p], half: true });          // A without its B (yet)
      continue;
    }
    items.push({ photos: [p], half: h === 'B' });       // stray B, or a normal photo
  }
  return items;
}

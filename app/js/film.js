// CanonMod film engine.
// Pure JS: works on any {data: Uint8ClampedArray (RGBA), width, height} object,
// so it runs the same in the browser (ImageData) and in Node tests.
//
// Pipeline (order matters):
//   1. tone + colour LUT   (warmth, tint, contrast, fade)
//   2. saturation / B&W
//   3. split toning        (shadows -> shadowTint, highlights -> highlightTint)
//   4. halation            (red glow around bright areas, from the ORIGINAL image)
//   5. light leak          (orange streak, screen blend)
//   6. vignette
//   7. grain               (luminance noise, strongest in mid-tones)

export const DEFAULT_FILM = {
  fade: 0, contrast: 0, warmth: 0, tint: 0, saturation: 1, gain: [1, 1, 1],
  shadowTint: [0, 0, 0], highlightTint: [255, 255, 255], split: 0,
  halation: 0, grain: 0, vignette: 0, leak: 'none', bw: false,
};

const clamp255 = (v) => (v < 0 ? 0 : v > 255 ? 255 : v);
const smoothstep = (a, b, x) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

// Small seeded RNG so the same photo + recipe always gives the same grain.
export function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Step 1: one 256-entry lookup table per channel.
export function buildLuts(film) {
  const f = { ...DEFAULT_FILM, ...film };
  const luts = [new Uint8ClampedArray(256), new Uint8ClampedArray(256), new Uint8ClampedArray(256)];
  const bal = f.gain || [1, 1, 1];                       // optional per-channel colour balance
  const gain = [(1 + f.warmth * 0.22) * bal[0], (1 - f.tint * 0.12) * bal[1], (1 - f.warmth * 0.22) * bal[2]];
  for (let c = 0; c < 3; c++) {
    for (let v = 0; v < 256; v++) {
      let x = (v / 255) * gain[c];
      x = 0.5 + (x - 0.5) * (1 + f.contrast);            // contrast around mid-grey
      x = Math.min(1, Math.max(0, x));
      x = f.fade + x * (1 - f.fade * 1.35);              // lift blacks, soften whites
      luts[c][v] = Math.round(x * 255);
    }
  }
  return luts;
}

// Step 4 helper: blurred highlight mask at 1/scale resolution.
export function highlightMask(img, scale = 8, threshold = 200) {
  const { data, width, height } = img;
  const mw = Math.max(1, Math.ceil(width / scale));
  const mh = Math.max(1, Math.ceil(height / scale));
  const mask = new Float32Array(mw * mh);
  const cnt = new Float32Array(mw * mh);
  // sample every 2nd pixel: plenty for a blurred mask, twice as fast
  for (let y = 0; y < height; y += 2) {
    const my = (y / scale) | 0;
    for (let x = 0; x < width; x += 2) {
      const i = (y * width + x) * 4;
      const L = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      const m = my * mw + ((x / scale) | 0);
      mask[m] += L > threshold ? (L - threshold) / (255 - threshold) : 0;
      cnt[m] += 1;
    }
  }
  for (let i = 0; i < mask.length; i++) mask[i] = cnt[i] ? mask[i] / cnt[i] : 0;
  const radius = Math.max(1, Math.round(Math.min(mw, mh) * 0.015));
  for (let pass = 0; pass < 3; pass++) boxBlur(mask, mw, mh, radius);
  return { mask, mw, mh, scale };
}

function boxBlur(buf, w, h, r) {
  const tmp = new Float32Array(buf.length);
  const win = 2 * r + 1;
  for (let y = 0; y < h; y++) {                       // horizontal
    let acc = 0;
    for (let x = -r; x <= r; x++) acc += buf[y * w + Math.min(w - 1, Math.max(0, x))];
    for (let x = 0; x < w; x++) {
      tmp[y * w + x] = acc / win;
      acc += buf[y * w + Math.min(w - 1, x + r + 1)] - buf[y * w + Math.max(0, x - r)];
    }
  }
  for (let x = 0; x < w; x++) {                       // vertical
    let acc = 0;
    for (let y = -r; y <= r; y++) acc += tmp[Math.min(h - 1, Math.max(0, y)) * w + x];
    for (let y = 0; y < h; y++) {
      buf[y * w + x] = acc / win;
      acc += tmp[Math.min(h - 1, y + r + 1) * w + x] - tmp[Math.max(0, y - r) * w + x];
    }
  }
}

function sampleBilinear(buf, w, h, fx, fy) {
  const x0 = Math.min(w - 1, Math.max(0, Math.floor(fx)));
  const y0 = Math.min(h - 1, Math.max(0, Math.floor(fy)));
  const x1 = Math.min(w - 1, x0 + 1), y1 = Math.min(h - 1, y0 + 1);
  const tx = Math.min(1, Math.max(0, fx - x0)), ty = Math.min(1, Math.max(0, fy - y0));
  const a = buf[y0 * w + x0] * (1 - tx) + buf[y0 * w + x1] * tx;
  const b = buf[y1 * w + x0] * (1 - tx) + buf[y1 * w + x1] * tx;
  return a * (1 - ty) + b * ty;
}

// Step 5 helper: how strong the leak is at a point (0..1), x/y normalised 0..1.
export function leakAmount(kind, nx, ny) {
  switch (kind) {
    case 'left':   return Math.exp(-(nx * nx) / 0.018) * (0.55 + 0.45 * Math.exp(-((ny - 0.3) ** 2) / 0.08));
    case 'right':  return Math.exp(-((1 - nx) ** 2) / 0.018) * (0.55 + 0.45 * Math.exp(-((ny - 0.7) ** 2) / 0.08));
    case 'top':    return Math.exp(-(ny * ny) / 0.02);
    case 'corner': return Math.exp(-(nx * nx + ny * ny) / 0.06);
    default:       return 0;
  }
}
const LEAK_RGB = [255, 110, 40];

export function applyFilm(img, film, { seed = 1 } = {}) {
  const f = { ...DEFAULT_FILM, ...film };
  const { data, width, height } = img;
  const [lr, lg, lb] = buildLuts(f);
  const hal = f.halation > 0 ? highlightMask(img) : null;
  const leak = f.leak && f.leak !== 'none' ? f.leak : null;
  const [sr, sg, sb] = f.shadowTint, [hr, hg, hb] = f.highlightTint;
  const sat = f.bw ? 0 : f.saturation;

  // grain plane at half resolution, sampled bilinearly = soft, film-like clumps
  let grain = null, gw = 0, gh = 0;
  if (f.grain > 0) {
    const rnd = mulberry32(seed);
    gw = Math.ceil(width / 2) + 1; gh = Math.ceil(height / 2) + 1;
    grain = new Float32Array(gw * gh);
    for (let i = 0; i < grain.length; i++) grain[i] = rnd() + rnd() - 1; // -1..1, peaked at 0
  }
  const grainAmp = f.grain * 30;
  const cx = width / 2, cy = height / 2;

  for (let y = 0; y < height; y++) {
    const ny = y / height;
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      let r = lr[data[i]], g = lg[data[i + 1]], b = lb[data[i + 2]];

      // 2. saturation / B&W
      let L = 0.299 * r + 0.587 * g + 0.114 * b;
      if (sat !== 1) { r = L + (r - L) * sat; g = L + (g - L) * sat; b = L + (b - L) * sat; }

      // 3. split toning
      if (f.split > 0) {
        const t = L / 255, ws = (1 - t) * (1 - t) * f.split, wh = t * t * f.split;
        r += ws * (sr - r) + wh * (hr - r);
        g += ws * (sg - g) + wh * (hg - g);
        b += ws * (sb - b) + wh * (hb - b);
      }

      // 4. halation: warm red glow bleeding out of highlights
      if (hal) {
        const m = sampleBilinear(hal.mask, hal.mw, hal.mh, x / hal.scale, y / hal.scale) * f.halation * 255;
        r += m * 0.9; g += m * 0.28; b += m * 0.12;
      }

      // 5. light leak (screen blend)
      if (leak) {
        const a = leakAmount(leak, x / width, ny);
        if (a > 0.004) {
          r = 255 - ((255 - clamp255(r)) * (255 - LEAK_RGB[0] * a)) / 255;
          g = 255 - ((255 - clamp255(g)) * (255 - LEAK_RGB[1] * a)) / 255;
          b = 255 - ((255 - clamp255(b)) * (255 - LEAK_RGB[2] * a)) / 255;
        }
      }

      // 6. vignette
      if (f.vignette > 0) {
        const dx = (x - cx) / cx, dy = (y - cy) / cy;
        const k = 1 - f.vignette * smoothstep(0.35, 1.25, Math.sqrt(dx * dx + dy * dy));
        r *= k; g *= k; b *= k;
      }

      // 7. grain, strongest in mid-tones
      if (grain) {
        L = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
        const mid = 1 - Math.abs(2 * L - 1) * 0.7;
        const n = sampleBilinear(grain, gw, gh, x / 2, y / 2) * grainAmp * mid;
        r += n; g += n; b += n;
      }

      data[i] = clamp255(r); data[i + 1] = clamp255(g); data[i + 2] = clamp255(b);
    }
  }
  return img;
}

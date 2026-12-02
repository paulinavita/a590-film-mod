// Minimal EXIF reader: just enough to get the date the photo was taken
// (DateTimeOriginal, falling back to DateTime) out of a JPEG.

const TAG_EXIF_IFD = 0x8769;
const TAG_DATETIME = 0x0132;
const TAG_DATETIME_ORIGINAL = 0x9003;

export function readExifDate(buffer) {
  const v = new DataView(buffer);
  if (v.byteLength < 4 || v.getUint16(0) !== 0xffd8) return null; // not a JPEG
  let off = 2;
  while (off + 4 <= v.byteLength) {
    const marker = v.getUint16(off);
    const len = v.getUint16(off + 2);
    if (marker === 0xffe1 && v.getUint32(off + 4) === 0x45786966) { // "Exif"
      return parseTiff(v, off + 10);
    }
    if ((marker & 0xff00) !== 0xff00 || marker === 0xffda) break; // start of scan
    off += 2 + len;
  }
  return null;
}

function parseTiff(v, tiff) {
  if (tiff + 8 > v.byteLength) return null;
  const le = v.getUint16(tiff) === 0x4949; // "II" = little endian (Canon)
  const u16 = (o) => v.getUint16(tiff + o, le);
  const u32 = (o) => v.getUint32(tiff + o, le);

  const readIfd = (ifdOff) => {
    const tags = {};
    if (tiff + ifdOff + 2 > v.byteLength) return tags;
    const n = u16(ifdOff);
    for (let k = 0; k < n; k++) {
      const e = ifdOff + 2 + k * 12;
      if (tiff + e + 12 > v.byteLength) break;
      tags[u16(e)] = { type: u16(e + 2), count: u32(e + 4), valueOff: e + 8 };
    }
    return tags;
  };
  const ascii = (t) => {
    const at = t.count > 4 ? u32(t.valueOff) : t.valueOff;
    let s = '';
    for (let i = 0; i < t.count - 1 && tiff + at + i < v.byteLength; i++) {
      s += String.fromCharCode(v.getUint8(tiff + at + i));
    }
    return s;
  };

  const ifd0 = readIfd(u32(4));
  let str = null;
  if (ifd0[TAG_EXIF_IFD]) {
    const exif = readIfd(u32(ifd0[TAG_EXIF_IFD].valueOff));
    if (exif[TAG_DATETIME_ORIGINAL]) str = ascii(exif[TAG_DATETIME_ORIGINAL]);
  }
  if (!str && ifd0[TAG_DATETIME]) str = ascii(ifd0[TAG_DATETIME]);
  return parseExifDateString(str);
}

// The A590's clock battery is flat: after a reset its photos say 1980 (or 2008).
// Anything before this year can't be a real CanonMod photo date.
export const EARLIEST_REAL_YEAR = 2025;
export function plausibleDate(d) {
  return d instanceof Date && !isNaN(d) && d.getFullYear() >= EARLIEST_REAL_YEAR ? d : null;
}

// "2026:11:23 14:05:09" -> Date (local time)
export function parseExifDateString(s) {
  const m = /^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})/.exec(s || '');
  if (!m) return null;
  const d = new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]);
  return isNaN(d) ? null : d;
}

// NOMO / disposable style: '26 11 23
export function formatStamp(d, style = 'yy-mm-dd') {
  const p = (n) => String(n).padStart(2, '0');
  const yy = p(d.getFullYear() % 100), mm = p(d.getMonth() + 1), dd = p(d.getDate());
  return style === 'dd-mm-yy' ? `${dd} ${mm} '${yy}` : `'${yy} ${mm} ${dd}`;
}

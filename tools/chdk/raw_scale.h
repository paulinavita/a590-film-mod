// CanonMod: shrink a rectangle of 10-bit packed Bayer data into a smaller one.
// Used by raw_merge.c (*SCALE*) and by test/raw_scale_test.c on the Mac.
// Needs malloc/free, memcpy and open/lseek/read/close from the including file.
//
// Works on 2x2 Bayer blocks: every destination block is the average of the source
// blocks it covers, each of the four positions on its own, so the colour pattern
// stays where it was (all coordinates even). Shrinks 1x to 4x.
//
// In place (source and destination in the same buffer, overlapping), every source
// pixel must be read before anything writes over it. The scale has a fixed point F
// (s(F) = F); every destination block reads source blocks at least as far from F as
// itself, on its own side. So rows (and, inside a row, columns) are done from F
// outward: F's row first, then down to the bottom, then up to the top.
#ifndef RAW_SCALE_H
#define RAW_SCALE_H

#define SCALE_MAXBOX 4                    // source blocks per destination block, each way

// rows(ctx, y, n): raw rows y .. y+n-1, rowlen bytes apart; NULL = could not read
typedef const unsigned char *(*scale_rows_fn)(void *ctx, unsigned y, unsigned n);

// 10-bit packed sensor data: 8 pixels in 10 bytes (the layout of core set_raw_pixel)
static unsigned rs_get10(const unsigned char *row, unsigned x)
{
    const unsigned char *a = row + (x >> 3) * 10;
    switch (x & 7) {
        case 0:  return ((unsigned)a[1] << 2) | (a[0] >> 6);
        case 1:  return ((unsigned)(a[0] & 0x3F) << 4) | (a[3] >> 4);
        case 2:  return ((unsigned)(a[3] & 0x0F) << 6) | (a[2] >> 2);
        case 3:  return ((unsigned)(a[2] & 0x03) << 8) | a[5];
        case 4:  return ((unsigned)a[4] << 2) | (a[7] >> 6);
        case 5:  return ((unsigned)(a[7] & 0x3F) << 4) | (a[6] >> 4);
        case 6:  return ((unsigned)(a[6] & 0x0F) << 6) | (a[9] >> 2);
        default: return ((unsigned)(a[9] & 0x03) << 8) | a[8];
    }
}

static void rs_put10(unsigned char *row, unsigned x, unsigned v)
{
    unsigned char *a = row + (x >> 3) * 10;
    switch (x & 7) {
        case 0: a[0] = (a[0] & 0x3F) | (v << 6); a[1] = v >> 2;                  break;
        case 1: a[0] = (a[0] & 0xC0) | (v >> 4); a[3] = (a[3] & 0x0F) | (v << 4); break;
        case 2: a[2] = (a[2] & 0x03) | (v << 2); a[3] = (a[3] & 0xF0) | (v >> 6); break;
        case 3: a[2] = (a[2] & 0xFC) | (v >> 8); a[5] = v;                       break;
        case 4: a[4] = v >> 2;                   a[7] = (a[7] & 0x3F) | (v << 6); break;
        case 5: a[6] = (a[6] & 0x0F) | (v << 4); a[7] = (a[7] & 0xC0) | (v >> 4); break;
        case 6: a[6] = (a[6] & 0xF0) | (v >> 6); a[9] = (a[9] & 0x03) | (v << 2); break;
        default: a[8] = v;                       a[9] = (a[9] & 0xFC) | (v >> 8); break;
    }
}

static int rs_floor_div(int a, int b)     // b > 0
{
    return (a >= 0) ? a / b : -((-a + b - 1) / b);
}

// the n-th index to do, from f outward: f, f+1 .. len-1, then f-1 .. 0
static unsigned rs_order(unsigned n, unsigned f, unsigned len)
{
    return (n < len - f) ? f + n : f - 1 - (n - (len - f));
}

// fill pixels x0..x1-1 of one packed sensor row: v_even at even x, v_odd at odd x.
// The frame painters (*OVERLAY*, *TINT*) call this for every run of every row, so it is
// the hot loop: the 10-byte pattern is kept between calls, the first whole group is
// written once and the filled stretch then doubles itself with a few big copies.
// Two patterns are kept: the painter alternates the two rows of each Bayer block.
static unsigned char rs_pat[2][10];
static unsigned rs_pat_e[2] = { 0xFFFFFFFF, 0xFFFFFFFF }, rs_pat_o[2] = { 0xFFFFFFFF, 0xFFFFFFFF }, rs_pat_next = 0;
static void rs_fill_span(unsigned char *row, unsigned x0, unsigned x1, unsigned v_even, unsigned v_odd)
{
    unsigned x = x0, i, k;
    while (x < x1 && (x & 7)) { rs_put10(row, x, (x & 1) ? v_odd : v_even); x++; }
    unsigned ng = (x1 > x) ? (x1 - x) >> 3 : 0;
    if (ng) {
        if (rs_pat_e[0] == v_even && rs_pat_o[0] == v_odd) k = 0;
        else if (rs_pat_e[1] == v_even && rs_pat_o[1] == v_odd) k = 1;
        else {
            k = rs_pat_next; rs_pat_next ^= 1;
            for (i = 0; i < 10; i++) rs_pat[k][i] = 0;
            for (i = 0; i < 8; i++) rs_put10(rs_pat[k], i, (i & 1) ? v_odd : v_even);
            rs_pat_e[k] = v_even; rs_pat_o[k] = v_odd;
        }
        unsigned char *d = row + (x >> 3) * 10;
        unsigned done = 1;
        memcpy(d, rs_pat[k], 10);
        while (done * 2 <= ng) { memcpy(d + done * 10, d, done * 10); done *= 2; }
        if (done < ng) memcpy(d + done * 10, d, (ng - done) * 10);
        x += ng * 8;
    }
    while (x < x1) { rs_put10(row, x, (x & 1) ? v_odd : v_even); x++; }
}

// one packed group (8 pixels in 10 bytes) <-> 8 values; same layout as rs_get10/rs_put10
static void rs_unpack8(const unsigned char *a, unsigned short *p)
{
    p[0] = (unsigned short)(((unsigned)a[1] << 2) | (a[0] >> 6));
    p[1] = (unsigned short)(((unsigned)(a[0] & 0x3F) << 4) | (a[3] >> 4));
    p[2] = (unsigned short)(((unsigned)(a[3] & 0x0F) << 6) | (a[2] >> 2));
    p[3] = (unsigned short)(((unsigned)(a[2] & 0x03) << 8) | a[5]);
    p[4] = (unsigned short)(((unsigned)a[4] << 2) | (a[7] >> 6));
    p[5] = (unsigned short)(((unsigned)(a[7] & 0x3F) << 4) | (a[6] >> 4));
    p[6] = (unsigned short)(((unsigned)(a[6] & 0x0F) << 6) | (a[9] >> 2));
    p[7] = (unsigned short)(((unsigned)(a[9] & 0x03) << 8) | a[8]);
}

static void rs_pack8(unsigned char *a, const unsigned short *p)
{
    a[0] = (unsigned char)((p[0] << 6) | (p[1] >> 4));
    a[1] = (unsigned char)(p[0] >> 2);
    a[2] = (unsigned char)((p[2] << 2) | (p[3] >> 8));
    a[3] = (unsigned char)((p[1] << 4) | (p[2] >> 6));
    a[4] = (unsigned char)(p[4] >> 2);
    a[5] = (unsigned char)p[3];
    a[6] = (unsigned char)((p[5] << 4) | (p[6] >> 6));
    a[7] = (unsigned char)((p[4] << 6) | (p[5] >> 4));
    a[8] = (unsigned char)p[7];
    a[9] = (unsigned char)((p[6] << 2) | (p[7] >> 8));
}

// pixels x0 .. x1-1 of a packed row -> out[0 ..]; x0 a multiple of 8
static void rs_unpack_row(const unsigned char *row, unsigned x0, unsigned x1, unsigned short *out)
{
    unsigned x;
    for (x = x0; x < x1; x += 8, out += 8) rs_unpack8(row + (x >> 3) * 10, out);
}

// out[0 .. n) -> pixels x0 .. x0+n-1 of a packed row: whole groups packed at once,
// the ragged ends pixel by pixel
static void rs_pack_row(unsigned char *row, unsigned x0, unsigned n, const unsigned short *v)
{
    unsigned x = x0, x1 = x0 + n;
    while (x < x1 && (x & 7)) { rs_put10(row, x, v[x - x0]); x++; }
    while (x + 8 <= x1) { rs_pack8(row + (x >> 3) * 10, v + (x - x0)); x += 8; }
    while (x < x1) { rs_put10(row, x, v[x - x0]); x++; }
}

// dst: the raw buffer (rowlen bytes per row); d* = destination, s* = source rectangle
// in raw pixels, all even. in_place: rows() returns rows of dst itself.
// Per destination row: the source rows it needs are unpacked into a buffer FIRST,
// then the row is worked out and packed back. So inside a row nothing can be read
// after it was written; across rows the fixed-point order (above) takes care of it.
static int scale10(unsigned char *dst, unsigned rowlen,
                   unsigned dx, unsigned dy, unsigned dw, unsigned dh,
                   unsigned sx, unsigned sy, unsigned sw, unsigned sh,
                   int in_place, scale_rows_fn rows, void *ctx)
{
    unsigned bw = dw / 2, bh = dh / 2, sbw = sw / 2, sbh = sh / 2;
    unsigned i, j, n, r, c, k;
    if ((dx | dy | dw | dh | sx | sy | sw | sh) & 1) return 0;
    if (!bw || !bh || sbw < bw || sbh < bh) return 0;                 // shrink only
    if (sbw > bw * SCALE_MAXBOX || sbh > bh * SCALE_MAXBOX) return 0;
    if (in_place && (sbw == bw || sbh == bh)) return 0;               // no fixed point to work from

    unsigned ux0 = sx & ~7u, ux1 = (sx + sw + 7) & ~7u, uw = ux1 - ux0;   // unpacked span, whole groups
    unsigned nbuf = 2 * SCALE_MAXBOX;                                   // source rows per destination row
    unsigned short *c0 = (unsigned short *)malloc((bw * 2 + uw * nbuf + dw * 2) * sizeof(unsigned short));
    if (!c0) return 0;
    unsigned short *c1 = c0 + bw, *src = c1 + bw, *out = src + uw * nbuf;
    for (j = 0; j < bw; j++) {                                         // source pixel columns, from ux0
        unsigned a = (j * sbw) / bw, b = ((j + 1) * sbw) / bw;
        if (b <= a) b = a + 1;
        c0[j] = (unsigned short)(sx + 2 * a - ux0);
        c1[j] = (unsigned short)(sx + 2 * b - ux0);
    }
    int fi = 0;                                                        // the fixed point's row
    if (in_place) {
        fi = rs_floor_div(((int)(dy / 2) - (int)(sy / 2)) * (int)bh, (int)(sbh - bh));
        if (fi < 0) fi = 0;
        if (fi > (int)bh - 1) fi = (int)bh - 1;
    }

    for (n = 0; n < bh; n++) {
        i = rs_order(n, (unsigned)fi, bh);
        unsigned r0 = sy / 2 + (i * sbh) / bh, r1 = sy / 2 + ((i + 1) * sbh) / bh;
        if (r1 <= r0) r1 = r0 + 1;
        unsigned nr = 2 * (r1 - r0);
        const unsigned char *s = rows(ctx, r0 * 2, nr);
        if (!s) { free(c0); return 0; }
        for (k = 0; k < nr; k++) rs_unpack_row(s + k * rowlen, ux0, ux1, src + k * uw);
        for (j = 0; j < bw; j++) {
            unsigned s0 = 0, s1 = 0, s2 = 0, s3 = 0, a = c0[j], b = c1[j];
            unsigned cnt = (r1 - r0) * ((b - a) / 2);
            for (r = 0; r < nr; r += 2) {
                const unsigned short *e = src + r * uw, *o = e + uw;
                for (c = a; c < b; c += 2) { s0 += e[c]; s1 += e[c + 1]; s2 += o[c]; s3 += o[c + 1]; }
            }
            unsigned h = cnt / 2;
            out[2 * j] = (unsigned short)((s0 + h) / cnt); out[2 * j + 1] = (unsigned short)((s1 + h) / cnt);
            out[dw + 2 * j] = (unsigned short)((s2 + h) / cnt); out[dw + 2 * j + 1] = (unsigned short)((s3 + h) / cnt);
        }
        unsigned char *d0 = dst + (dy + 2 * i) * rowlen;
        rs_pack_row(d0, dx, dw, out);
        rs_pack_row(d0 + rowlen, dx, dw, out + dw);
    }
    free(c0);
    return 1;
}

// A's CRW is read in blocks of SCALE_WIN rows (66 KB, like the paste), front to back:
// the rows a destination row needs are almost always in the block already read.
#define SCALE_WIN 16
// The block buffer is taken on the FIRST read, after scale10 has its own buffers:
// 16 rows (66 KB) when memory allows, else 8 (the camera can run with ~190 KB free).
typedef struct { int fd; unsigned char *buf; unsigned rowlen, nrows, maxrows, first, have, rows; } scale_file;

static const unsigned char *scale_file_rows(void *ctx, unsigned y, unsigned n)
{
    scale_file *f = (scale_file *)ctx;
    if (!f->buf) {
        f->nrows = f->maxrows;
        f->buf = (unsigned char *)malloc(f->rowlen * f->nrows);
        if (!f->buf && f->nrows > 2 * SCALE_MAXBOX) {
            f->nrows = 2 * SCALE_MAXBOX;
            f->buf = (unsigned char *)malloc(f->rowlen * f->nrows);
        }
        if (!f->buf) return 0;
    }
    if (n > f->nrows) return 0;
    if (!(f->have && y >= f->first && y + n <= f->first + f->have)) {
        unsigned want = f->nrows;
        if (y + want > f->rows) want = f->rows - y;
        if (want < n) return 0;
        long off = (long)y * f->rowlen;
        if (lseek(f->fd, off, SEEK_SET) != off) return 0;
        if (read(f->fd, f->buf, want * f->rowlen) != (int)(want * f->rowlen)) { f->have = 0; return 0; }
        f->first = y; f->have = want;
    }
    return f->buf + (y - f->first) * f->rowlen;
}

// open A's CRW for scale_file_rows. maxrows: SCALE_WIN normally (>= 2 * SCALE_MAXBOX,
// the most one destination row needs); the buffer itself comes on the first read.
static int scale_file_open(scale_file *f, const char *path, unsigned rowlen, unsigned rows, unsigned maxrows)
{
    f->rowlen = rowlen;
    f->maxrows = (maxrows < 2 * SCALE_MAXBOX) ? 2 * SCALE_MAXBOX : maxrows;
    f->nrows = 0;
    f->buf = 0;
    f->first = f->have = 0;
    f->rows = rows;
    f->fd = open(path, O_RDONLY, 0777);
    return f->fd >= 0;
}

static void scale_file_close(scale_file *f)
{
    close(f->fd);
    if (f->buf) free(f->buf);
}

#endif

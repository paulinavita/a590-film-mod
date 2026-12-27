// REFERENCE for test/raw_scale_test.c: the first, simple version of tools/chdk/raw_scale.h
// (pixel by pixel). The fast version must give exactly the same pixels.
// CanonMod: shrink a rectangle of 10-bit packed Bayer data into a smaller one.
// Used by raw_merge.c (*SCALE*) and by test/raw_scale_test.c on the Mac.
// Needs malloc/free from the including file.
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
#ifndef RAW_SCALE_REF_H
#define RAW_SCALE_REF_H

#define REF_SCALE_MAXBOX 4                    // source blocks per destination block, each way

// rows(ctx, y, n): raw rows y .. y+n-1, rowlen bytes apart; NULL = could not read
typedef const unsigned char *(*ref_scale_rows_fn)(void *ctx, unsigned y, unsigned n);

// 10-bit packed sensor data: 8 pixels in 10 bytes (the layout of core set_raw_pixel)
static unsigned ref_rs_get10(const unsigned char *row, unsigned x)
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

static void ref_rs_put10(unsigned char *row, unsigned x, unsigned v)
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

static int ref_rs_floor_div(int a, int b)     // b > 0
{
    return (a >= 0) ? a / b : -((-a + b - 1) / b);
}

// the n-th index to do, from f outward: f, f+1 .. len-1, then f-1 .. 0
static unsigned ref_rs_order(unsigned n, unsigned f, unsigned len)
{
    return (n < len - f) ? f + n : f - 1 - (n - (len - f));
}

// dst: the raw buffer (rowlen bytes per row); d* = destination, s* = source rectangle
// in raw pixels, all even. in_place: rows() returns rows of dst itself.
static int ref_scale10(unsigned char *dst, unsigned rowlen,
                   unsigned dx, unsigned dy, unsigned dw, unsigned dh,
                   unsigned sx, unsigned sy, unsigned sw, unsigned sh,
                   int in_place, ref_scale_rows_fn rows, void *ctx)
{
    unsigned bw = dw / 2, bh = dh / 2, sbw = sw / 2, sbh = sh / 2;
    unsigned i, j, n, m, r, c;
    if ((dx | dy | dw | dh | sx | sy | sw | sh) & 1) return 0;
    if (!bw || !bh || sbw < bw || sbh < bh) return 0;                 // shrink only
    if (sbw > bw * REF_SCALE_MAXBOX || sbh > bh * REF_SCALE_MAXBOX) return 0;
    if (in_place && (sbw == bw || sbh == bh)) return 0;               // no fixed point to work from

    unsigned short *c0 = (unsigned short *)malloc(bw * 2 * sizeof(unsigned short));
    if (!c0) return 0;
    unsigned short *c1 = c0 + bw;
    for (j = 0; j < bw; j++) {                                         // source block columns [c0, c1)
        unsigned a = (j * sbw) / bw, b = ((j + 1) * sbw) / bw;
        if (b <= a) b = a + 1;
        c0[j] = (unsigned short)(sx / 2 + a);
        c1[j] = (unsigned short)(sx / 2 + b);
    }
    int fi = 0, fj = 0;                                                // the fixed point, in destination blocks
    if (in_place) {
        fj = ref_rs_floor_div(((int)(dx / 2) - (int)(sx / 2)) * (int)bw, (int)(sbw - bw));
        fi = ref_rs_floor_div(((int)(dy / 2) - (int)(sy / 2)) * (int)bh, (int)(sbh - bh));
        if (fj < 0) fj = 0;
        if (fj > (int)bw - 1) fj = (int)bw - 1;
        if (fi < 0) fi = 0;
        if (fi > (int)bh - 1) fi = (int)bh - 1;
    }

    for (n = 0; n < bh; n++) {
        i = ref_rs_order(n, (unsigned)fi, bh);
        unsigned r0 = sy / 2 + (i * sbh) / bh, r1 = sy / 2 + ((i + 1) * sbh) / bh;
        if (r1 <= r0) r1 = r0 + 1;
        const unsigned char *src = rows(ctx, r0 * 2, (r1 - r0) * 2);
        if (!src) { free(c0); return 0; }
        unsigned char *d0 = dst + (dy + 2 * i) * rowlen, *d1 = d0 + rowlen;
        for (m = 0; m < bw; m++) {
            j = ref_rs_order(m, (unsigned)fj, bw);
            unsigned s0 = 0, s1 = 0, s2 = 0, s3 = 0;
            unsigned cnt = (r1 - r0) * (c1[j] - c0[j]);
            for (r = 0; r < r1 - r0; r++) {
                const unsigned char *a = src + (2 * r) * rowlen, *b = a + rowlen;
                for (c = c0[j]; c < c1[j]; c++) {
                    unsigned x = 2 * c;
                    s0 += ref_rs_get10(a, x); s1 += ref_rs_get10(a, x + 1);
                    s2 += ref_rs_get10(b, x); s3 += ref_rs_get10(b, x + 1);
                }
            }
            unsigned x = dx + 2 * j, h = cnt / 2;                      // read all four, then write
            ref_rs_put10(d0, x, (s0 + h) / cnt); ref_rs_put10(d0, x + 1, (s1 + h) / cnt);
            ref_rs_put10(d1, x, (s2 + h) / cnt); ref_rs_put10(d1, x + 1, (s3 + h) / cnt);
        }
    }
    free(c0);
    return 1;
}

#endif

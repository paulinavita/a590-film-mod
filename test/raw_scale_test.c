// Checks tools/chdk/raw_scale.h on the Mac (the camera module includes the same file):
//   cc -O2 -Itools/chdk -o /tmp/raw_scale_test test/raw_scale_test.c && /tmp/raw_scale_test
// 1. 10-bit get/put round trip.
// 2. Shrinking IN PLACE gives exactly what shrinking from an untouched copy gives
//    (nothing is read after it was written over), for the PHOTO STRIP geometry and
//    for many random rectangles (fixed point inside, outside, on the edges).
// 3. Pixels outside the destination are untouched; a flat colour stays flat.
// 4. The fast version gives exactly the pixels of the first (reference) version, and is
//    timed against it on the PHOTO STRIP geometry.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <fcntl.h>
#include <unistd.h>
#include "raw_scale.h"
#include "raw_scale_ref.h"            // the first, pixel-by-pixel version: must give the same pixels

#define W 3336                      // A590 raw row: 3336 px = 4170 bytes
#define H 2480
#define ROWLEN (W * 10 / 8)

static const unsigned char *mem_rows(void *ctx, unsigned y, unsigned n)
{
    (void)n;
    return (const unsigned char *)ctx + y * ROWLEN;
}

static unsigned rnd(unsigned n) { return (unsigned)(rand() % (int)n); }

static int fails = 0;
static void check(int ok, const char *msg) { if (!ok) { printf("✖ %s\n", msg); fails++; } }

static int one(unsigned dx, unsigned dy, unsigned dw, unsigned dh,
               unsigned sx, unsigned sy, unsigned sw, unsigned sh, const unsigned char *orig)
{
    static unsigned char *a, *b, *c;
    if (!a) { a = malloc((size_t)ROWLEN * H); b = malloc((size_t)ROWLEN * H); c = malloc((size_t)ROWLEN * H); }
    memcpy(a, orig, (size_t)ROWLEN * H);
    memcpy(b, orig, (size_t)ROWLEN * H);
    memcpy(c, orig, (size_t)ROWLEN * H);
    int ra = scale10(a, ROWLEN, dx, dy, dw, dh, sx, sy, sw, sh, 0, mem_rows, (void *)orig);
    int rb = scale10(b, ROWLEN, dx, dy, dw, dh, sx, sy, sw, sh, 1, mem_rows, (void *)b);
    int rc = ref_scale10(c, ROWLEN, dx, dy, dw, dh, sx, sy, sw, sh, 1, (ref_scale_rows_fn)mem_rows, (void *)c);
    if (!ra || !rb || !rc) return -1;
    if (memcmp(a, b, (size_t)ROWLEN * H) != 0) return 0;
    if (memcmp(b, c, (size_t)ROWLEN * H) != 0) return 0;          // = the reference, byte for byte
    // outside the destination: untouched
    for (unsigned y = 0; y < H; y += 7)
        for (unsigned x = 0; x < W; x += 5)
            if ((x < dx || x >= dx + dw || y < dy || y >= dy + dh) &&
                rs_get10(b + y * ROWLEN, x) != rs_get10(orig + y * ROWLEN, x)) return 0;
    return 1;
}

int main(void)
{
    unsigned char *orig = malloc((size_t)ROWLEN * H);
    srand(7);
    for (size_t k = 0; k < (size_t)ROWLEN * H; k++) orig[k] = (unsigned char)rand();

    // 1. round trip
    unsigned char g[10] = {0};
    int rt = 1;
    for (unsigned t = 0; t < 2000; t++) {
        unsigned x = rnd(8), v = rnd(1024);
        rs_put10(g, x, v);
        if (rs_get10(g, x) != v) rt = 0;
    }
    check(rt, "10-bit get/put round trip");

    // 2a. PHOTO STRIP: slots 1088 x 928 at (1088, 64) / (1088, 1040) in the JPEG, the
    // middle 60% of the frame (1722 x 1468) shrunk into them; JPEG at raw (24, 21) -> even
    unsigned jl = 24, jt = 20;
    unsigned sx = jl + 772, sy = jt + 490, sw = 1722, sh = 1468;
    int r2 = one(jl + 1088, jt + 1040, 1088, 928, sx, sy, sw, sh, orig);
    check(r2 == 1, "strip slot 2 (shot B, in place) = the same as from a copy");
    int r1 = one(jl + 1088, jt + 64, 1088, 928, sx, sy, sw, sh, orig);
    check(r1 == 1, "strip slot 1 geometry, in place = the same as from a copy");

    // 2b. random rectangles
    int bad = 0, ran = 0;
    for (int t = 0; t < 60; t++) {
        unsigned dw = 2 * (8 + rnd(400)), dh = 2 * (8 + rnd(300));
        unsigned sw = dw + 2 * (1 + rnd(dw / 2 * 3 / 2)), sh = sh = dh + 2 * (1 + rnd(dh / 2 * 3 / 2));
        if (sw > W - 4 || sh > H - 4) continue;
        unsigned sx = 2 * rnd((W - sw) / 2), sy = 2 * rnd((H - sh) / 2);
        unsigned dx = 2 * rnd((W - dw) / 2), dy = 2 * rnd((H - dh) / 2);
        if (t % 3 == 0) { dx = sx + 2 * rnd((sw - dw) / 2 + 1); dy = sy + 2 * rnd((sh - dh) / 2 + 1); }   // inside the source
        int r = one(dx, dy, dw, dh, sx, sy, sw, sh, orig);
        if (r < 0) continue;
        ran++;
        if (r != 1) { bad++; printf("  mismatch: d %u,%u %ux%u  s %u,%u %ux%u\n", dx, dy, dw, dh, sx, sy, sw, sh); }
    }
    check(bad == 0 && ran > 40, "random rectangles: in place = from a copy, outside untouched");

    // 3. a flat colour (per Bayer position) stays exactly flat
    unsigned char *flat = malloc((size_t)ROWLEN * H);
    for (unsigned y = 0; y < H; y++)
        for (unsigned x = 0; x < W; x++) rs_put10(flat + y * ROWLEN, x, 100 + (y & 1) * 400 + (x & 1) * 200);
    scale10(flat, ROWLEN, 1112, 1060, 1088, 928, sx, sy, sw, sh, 1, mem_rows, flat);
    int fl = 1;
    for (unsigned y = 1060; y < 1060 + 928; y++)
        for (unsigned x = 1112; x < 1112 + 1088; x += 3)
            if (rs_get10(flat + y * ROWLEN, x) != 100 + (y & 1) * 400 + (x & 1) * 200) fl = 0;
    check(fl, "flat colours stay flat (the Bayer pattern is kept)");

    // 6. the frame painter's span fill = pixel by pixel, for random spans and colours
    {
        unsigned char *a6 = malloc(ROWLEN), *b6 = malloc(ROWLEN);
        int same = 1;
        for (int t6 = 0; t6 < 3000 && same; t6++) {
            memcpy(a6, orig + (t6 % H) * ROWLEN, ROWLEN);
            memcpy(b6, a6, ROWLEN);
            unsigned x0 = rnd(W), x1 = x0 + rnd(W - x0 + 1), ve = rnd(1024), vo = (t6 & 1) ? ve : rnd(1024);
            if (t6 % 7 == 0) { ve = 500; vo = 300; }                 // repeat colours: the kept patterns
            if (t6 % 7 == 1) { ve = 200; vo = 900; }                 // (two rows of a block, alternating)
            rs_fill_span(a6, x0, x1, ve, vo);
            for (unsigned x = x0; x < x1; x++) rs_put10(b6, x, (x & 1) ? vo : ve);
            same = memcmp(a6, b6, ROWLEN) == 0;
        }
        check(same, "frame span fill (kept pattern, doubling copies) = pixel by pixel");
        free(a6); free(b6);
    }

    // 5. shot A comes from its CRW file, read in 16-row blocks: same pixels as from memory
    {
        char path[] = "/tmp/raw_scale_test_XXXXXX";
        int fd = mkstemp(path);
        int wrote = fd >= 0 && write(fd, orig, (size_t)ROWLEN * H) == (ssize_t)((size_t)ROWLEN * H);
        if (fd >= 0) close(fd);
        unsigned char *m = malloc((size_t)ROWLEN * H), *f2 = malloc((size_t)ROWLEN * H);
        memcpy(m, orig, (size_t)ROWLEN * H);
        memcpy(f2, orig, (size_t)ROWLEN * H);
        int rm = scale10(m, ROWLEN, jl + 1088, jt + 64, 1088, 928, sx, sy, sw, sh, 0, mem_rows, orig);
        for (unsigned win = 8; win <= SCALE_WIN; win += 8) {          // 8 rows = the low-memory blocks
            scale_file sf;
            memcpy(f2, orig, (size_t)ROWLEN * H);
            int ok = wrote && scale_file_open(&sf, path, ROWLEN, H, win);
            int rf = ok && scale10(f2, ROWLEN, jl + 1088, jt + 64, 1088, 928, sx, sy, sw, sh, 0, scale_file_rows, &sf);
            if (ok) scale_file_close(&sf);
            check(rm && rf && memcmp(m, f2, (size_t)ROWLEN * H) == 0,
                  win == 8 ? "shot A from its file, 8-row blocks (low memory) = from memory"
                           : "shot A from its file, 16-row blocks = from memory");
        }
        unlink(path);
        free(m); free(f2);
    }

    // 4. speed on the strip geometry: reference vs fast (both in place, slot 2)
    {
        unsigned char *t = malloc((size_t)ROWLEN * H);
        clock_t t0, t1, t2;
        memcpy(t, orig, (size_t)ROWLEN * H);
        t0 = clock();
        ref_scale10(t, ROWLEN, jl + 1088, jt + 1040, 1088, 928, sx, sy, sw, sh, 1, (ref_scale_rows_fn)mem_rows, t);
        t1 = clock();
        memcpy(t, orig, (size_t)ROWLEN * H);
        clock_t t1b = clock();
        scale10(t, ROWLEN, jl + 1088, jt + 1040, 1088, 928, sx, sy, sw, sh, 1, mem_rows, t);
        t2 = clock();
        double ref = (double)(t1 - t0), fast = (double)(t2 - t1b);
        printf("  speed (Mac): reference %.1f ms, fast %.1f ms -> %.1fx\n",
               ref * 1000 / CLOCKS_PER_SEC, fast * 1000 / CLOCKS_PER_SEC, fast > 0 ? ref / fast : 0);
        check(fast < ref, "the fast version is faster than the reference");
        free(t);
    }

    // refuses odd coordinates and growing
    check(!scale10(orig, ROWLEN, 1, 0, 100, 100, 0, 0, 200, 200, 0, mem_rows, orig), "refuses odd x");
    check(!scale10(orig, ROWLEN, 0, 0, 200, 200, 0, 0, 100, 100, 0, mem_rows, orig), "refuses growing");

    printf(fails ? "✖ raw_scale: %d problem(s)\n" : "✔ raw_scale: in-place shrink matches, %d random rectangles\n", fails ? fails : ran);
    return fails ? 1 : 0;
}

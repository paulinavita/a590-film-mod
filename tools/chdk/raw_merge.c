#include "camera_info.h"
#include "debug_led.h"
#include "sd_card.h"
#include "gui_mbox.h"
#include "gui_draw.h"
#include "raw.h"
#include "gui_lang.h"
#include "lang.h"
#include "conf.h"
#include "time.h"

#include "raw_merge.h"
#include "module_def.h"
#include "raw_scale.h"                       // CanonMod: *SCALE* (shrink a photo into a slot)

#define TEMP_FILE_NAME   "A/raw16.tmp"
#define TEMP_FILE_NAME_1 "A/raw16_1.tmp"

static int running = 0;
static int raw_action;
static int raw_count;
static unsigned short *row;
static unsigned char *rawrow;
static char namebuf[100];

extern void reverse_bytes_order2(char* from, char* to, int count);

// note: if processing with dcraw etc, zeros may get replaced with interpolated values
// this may or may not be what you want
static int raw_subtract_values(int from, int sub)
{
    int result;
    if ((from==0) || (sub==0)) return 0; // bad pixel
    result = from - sub + camera_sensor.black_level;
    if (result < camera_sensor.black_level) result = camera_sensor.black_level;
    if (result > camera_sensor.white_level) result = camera_sensor.white_level;
    return result;
}

// subtract "sub" from "from"
int raw_subtract(const char *fromName, const char* fromDir, const char *subName, const char* subDir)
{
    char from[100];
    char sub[100];

    unsigned int req = (camera_sensor.raw_size >> 20) + 1;      // Raw size in MB
    unsigned int avail = GetFreeCardSpaceKb() >> 10;            // Free space in MB

    if (avail < req)
    {
        sprintf(namebuf,lang_str(LANG_AVERAGE_NO_CARD_SPACE),req,avail);
        gui_mbox_init((int)"RAW OP", (int)namebuf, MBOX_BTN_OK|MBOX_TEXT_CENTER, NULL);
        return 0;
    }

    int fromDNG = 0;
    int subDNG = 0;
    struct stat st;

    sprintf(from, "%s/%s", fromDir, fromName);
    if (stat(from,&st) != 0 || st.st_size < camera_sensor.raw_size)
    {
        // TODO: error popup
        return 0;
    }
    fromDNG = st.st_size - camera_sensor.raw_size;

    sprintf(sub, "%s/%s", subDir, subName);
    if (stat(sub,&st) != 0 || st.st_size < camera_sensor.raw_size)
    {
        // TODO: error popup
        return 0;
    }
    subDNG = st.st_size - camera_sensor.raw_size;

    sprintf(namebuf, "%s/%s%s", fromDir, img_prefixes[conf.sub_batch_prefix], fromName+4);
    strcpy(namebuf + strlen(namebuf) - 4, (fromDNG && conf.raw_dng_ext) ? ".DNG" : img_exts[conf.sub_batch_ext]);

    FILE *ffrom = fopen(from, "rb");
    FILE *fsub = fopen(sub, "rb");
    FILE *fdest = fopen(namebuf, "wb");

    unsigned char *bacc = malloc(camera_sensor.raw_rowlen);
    unsigned char *bsub = malloc(camera_sensor.raw_rowlen);

    int status = 0;
    unsigned short s,d;
    unsigned i,j;

    running = 1;

    if (bacc && bsub && ffrom && fsub && fdest)
    {
        started();

        if (fromDNG)
        {
            // Copy DNG header to output file
            int len = fromDNG;
            while (len > 0)
            {
                unsigned l = len;
                if (l > camera_sensor.raw_rowlen) l = camera_sensor.raw_rowlen;
                fread(bacc, 1, l, ffrom);
                fwrite(bacc, 1, l, fdest);
                len -= l;
            }
            fseek(ffrom, fromDNG, SEEK_SET);
        }
        if (subDNG)
        {
            fseek(fsub, subDNG, SEEK_SET);
        }

        for (j = 0; j < camera_sensor.raw_rows; j++)
        {
            fread(bacc, 1, camera_sensor.raw_rowlen, ffrom);
            if (fromDNG) reverse_bytes_order2((char*)bacc, (char*)bacc, camera_sensor.raw_rowlen);
            fread(bsub, 1, camera_sensor.raw_rowlen, fsub);
            if (subDNG) reverse_bytes_order2((char*)bsub, (char*)bsub, camera_sensor.raw_rowlen);

            if (camera_sensor.bits_per_pixel == 10)
            {
                for (i=0; i<camera_sensor.raw_rowlen; i+=10)
                {
                    s = ((0x3fc&(((unsigned short)bsub[i+1])<<2)) | (bsub[i+0] >> 6));
                    d = ((0x3fc&(((unsigned short)bacc[i+1])<<2)) | (bacc[i+0] >> 6));
                    d = raw_subtract_values(d,s);
                    bacc[i+0] = (bacc[i+0]&0x3F)|(d<<6); 
                    bacc[i+1] = d>>2;

                    s = ((0x3f0&(((unsigned short)bsub[i+0])<<4)) | (bsub[i+3] >> 4));
                    d = ((0x3f0&(((unsigned short)bacc[i+0])<<4)) | (bacc[i+3] >> 4));
                    d = raw_subtract_values(d,s);
                    bacc[i+0] = (bacc[i+0]&0xC0)|(d>>4);
                    bacc[i+3] = (bacc[i+3]&0x0F)|(d<<4);

                    s = ((0x3c0&(((unsigned short)bsub[i+3])<<6)) | (bsub[i+2] >> 2));
                    d = ((0x3c0&(((unsigned short)bacc[i+3])<<6)) | (bacc[i+2] >> 2));
                    d = raw_subtract_values(d,s);
                    bacc[i+2] = (bacc[i+2]&0x03)|(d<<2);
                    bacc[i+3] = (bacc[i+3]&0xF0)|(d>>6);

                    s = ((0x300&(((unsigned short)bsub[i+2])<<8)) | (bsub[i+5])); 
                    d = ((0x300&(((unsigned short)bacc[i+2])<<8)) | (bacc[i+5])); 
                    d = raw_subtract_values(d,s);
                    bacc[i+2] = (bacc[i+2]&0xFC)|(d>>8); 
                    bacc[i+5] = d;

                    s = ((0x3fc&(((unsigned short)bsub[i+4])<<2)) | (bsub[i+7] >> 6)); 
                    d = ((0x3fc&(((unsigned short)bacc[i+4])<<2)) | (bacc[i+7] >> 6)); 
                    d = raw_subtract_values(d,s);
                    bacc[i+4] = d>>2;
                    bacc[i+7] = (bacc[i+7]&0x3F)|(d<<6);

                    s = ((0x3f0&(((unsigned short)bsub[i+7])<<4)) | (bsub[i+6] >> 4)); 
                    d = ((0x3f0&(((unsigned short)bacc[i+7])<<4)) | (bacc[i+6] >> 4)); 
                    d = raw_subtract_values(d,s);
                    bacc[i+6] = (bacc[i+6]&0x0F)|(d<<4);
                    bacc[i+7] = (bacc[i+7]&0xC0)|(d>>4);

                    s = ((0x3c0&(((unsigned short)bsub[i+6])<<6)) | (bsub[i+9] >> 2)); 
                    d = ((0x3c0&(((unsigned short)bacc[i+6])<<6)) | (bacc[i+9] >> 2)); 
                    d = raw_subtract_values(d,s);
                    bacc[i+6] = (bacc[i+6]&0xF0)|(d>>6);
                    bacc[i+9] = (bacc[i+9]&0x03)|(d<<2);

                    s = ((0x300&(((unsigned short)bsub[i+9])<<8)) | (bsub[i+8])); 
                    d = ((0x300&(((unsigned short)bacc[i+9])<<8)) | (bacc[i+8])); 
                    d = raw_subtract_values(d,s);
                    bacc[i+8] = d;
                    bacc[i+9] = (bacc[i+9]&0xFC)|(d>>8);
                }
            }
            else if (camera_sensor.bits_per_pixel == 12)
            {
                for (i=0; i<camera_sensor.raw_rowlen; i+=6)
                {
                    s = ((0xFF0&(((unsigned short)bsub[i+1])<<4)) | (bsub[i+0] >> 4));
                    d = ((0xFF0&(((unsigned short)bacc[i+1])<<4)) | (bacc[i+0] >> 4));
                    d = raw_subtract_values(d,s);
                    bacc[i+0] = (bacc[i+0]&0x0F)|(d<<4);
                    bacc[i+1] = d>>4;

                    s = ((0xF00&(((unsigned short)bsub[i+0])<<8)) | (bsub[i+3]     ));
                    d = ((0xF00&(((unsigned short)bacc[i+0])<<8)) | (bacc[i+3]   ));
                    d = raw_subtract_values(d,s);
                    bacc[i+0] = (bacc[i+0]&0xF0)|(d>>8);
                    bacc[i+3] = d;

                    s = ((0xFF0&(((unsigned short)bsub[i+2])<<4)) | (bsub[i+5] >> 4));
                    d = ((0xFF0&(((unsigned short)bacc[i+2])<<4)) | (bacc[i+5] >> 4));
                    d = raw_subtract_values(d,s);
                    bacc[i+2] = d>>4;
                    bacc[i+5] = (bacc[i+5]&0x0F)|(d<<4);

                    s = ((0xF00&(((unsigned short)bsub[i+5])<<8)) | (bsub[i+4]     ));
                    d = ((0xF00&(((unsigned short)bacc[i+5])<<8)) | (bacc[i+4]     ));
                    d = raw_subtract_values(d,s);
                    bacc[i+4] = d;
                    bacc[i+5] = (bacc[i+5]&0xF0)|(d>>8);
                }
            }
            else if (camera_sensor.bits_per_pixel == 14)
            {
                for (i=0; i<camera_sensor.raw_rowlen; i+=14)
                {
                    s = ((unsigned short)(bsub[i+ 1])        <<  6) | (bsub[i+ 0] >> 2);
                    d = ((unsigned short)(bacc[i+ 1])        <<  6) | (bacc[i+ 0] >> 2);
                    d = raw_subtract_values(d,s);
                    bacc[i+ 0] = (bacc[i+ 0]&0x03)|(d<< 2);
                    bacc[i+ 1] = d>>6;

                    s = ((unsigned short)(bsub[i+ 0] & 0x03) << 12) | ((unsigned short)(bsub[i+ 3]) << 4) | (bsub[i+ 2] >> 4);
                    d = ((unsigned short)(bacc[i+ 0] & 0x03) << 12) | ((unsigned short)(bacc[i+ 3]) << 4) | (bacc[i+ 2] >> 4);
                    d = raw_subtract_values(d,s);
                    bacc[i+ 0] = (bacc[i+ 0]&0xFC)|(d>>12);
                    bacc[i+ 2] = (bacc[i+ 2]&0x0F)|(d<< 4);
                    bacc[i+ 3] = d>>4;

                    s = ((unsigned short)(bsub[i+ 2] & 0x0F) << 10) | ((unsigned short)(bsub[i+ 5]) << 2) | (bsub[i+ 4] >> 6);
                    d = ((unsigned short)(bacc[i+ 2] & 0x0F) << 10) | ((unsigned short)(bacc[i+ 5]) << 2) | (bacc[i+ 4] >> 6);
                    d = raw_subtract_values(d,s);
                    bacc[i+ 2] = (bacc[i+ 2]&0xF0)|(d>>10);
                    bacc[i+ 4] = (bacc[i+ 4]&0x3F)|(d<< 6);
                    bacc[i+ 5] = d>>2;

                    s = ((unsigned short)(bsub[i+ 4] & 0x3F) <<  8) | (bsub[i+ 7]);
                    d = ((unsigned short)(bacc[i+ 4] & 0x3F) <<  8) | (bacc[i+ 7]);
                    d = raw_subtract_values(d,s);
                    bacc[i+ 4] = (bacc[i+ 4]&0xC0)|(d>> 8);
                    bacc[i+ 7] = d;

                    s = ((unsigned short)(bsub[i+ 6])        <<  6) | (bsub[i+ 9] >> 2);
                    d = ((unsigned short)(bacc[i+ 6])        <<  6) | (bacc[i+ 9] >> 2);
                    d = raw_subtract_values(d,s);
                    bacc[i+ 6] = d>>6;
                    bacc[i+ 9] = (bacc[i+ 9]&0x03)|(d<< 2);

                    s = ((unsigned short)(bsub[i+ 9] & 0x03) << 12) | ((unsigned short)(bsub[i+ 8]) << 4) | (bsub[i+11] >> 4);
                    d = ((unsigned short)(bacc[i+ 9] & 0x03) << 12) | ((unsigned short)(bacc[i+ 8]) << 4) | (bacc[i+11] >> 4);
                    d = raw_subtract_values(d,s);
                    bacc[i+ 8] = d>>4;
                    bacc[i+ 9] = (bacc[i+ 9]&0xFC)|(d>>12);
                    bacc[i+11] = (bacc[i+11]&0x0F)|(d<< 4);

                    s = ((unsigned short)(bsub[i+11] & 0x0F) << 10) | ((unsigned short)(bsub[i+10]) << 2) | (bsub[i+13] >> 6);
                    d = ((unsigned short)(bacc[i+11] & 0x0F) << 10) | ((unsigned short)(bacc[i+10]) << 2) | (bacc[i+13] >> 6);
                    d = raw_subtract_values(d,s);
                    bacc[i+10] = d>>2;
                    bacc[i+11] = (bacc[i+11]&0xF0)|(d>>10);
                    bacc[i+13] = (bacc[i+13]&0x3F)|(d<< 6);

                    s = ((unsigned short)(bsub[i+13] & 0x3F) <<  8) | (bsub[i+12]);
                    d = ((unsigned short)(bacc[i+13] & 0x3F) <<  8) | (bacc[i+12]);
                    d = raw_subtract_values(d,s);
                    bacc[i+12] = d;
                    bacc[i+13] = (bacc[i+13]&0xC0)|(d>> 8);
                }
            }

            if (fromDNG) reverse_bytes_order2((char*)bacc, (char*)bacc, camera_sensor.raw_rowlen);
            fwrite(bacc, 1, camera_sensor.raw_rowlen, fdest);
            if ((j & 0x1F) == 0)
                draw_progress_bar(namebuf, j*100/camera_sensor.raw_rows);
        }
        draw_progress_bar(namebuf, 100);
        finished();
        status = 1;
    }

    if (bacc)   free(bacc);
    if (bsub)   free(bsub);
    if (ffrom)  fclose(ffrom);
    if (fsub)   fclose(fsub);
    if (fdest)  
    {
        fclose(fdest);
        struct utimbuf t;
        t.actime = t.modtime = time(NULL);
        utime(namebuf, &t);
    }

    running = 0;
    return status;
}

int raw_merge_start(int action)
{
    unsigned int req = (camera_sensor.raw_size >> 18) + 1;      // Raw size * 4 in MB
    unsigned int avail = GetFreeCardSpaceKb() >> 10;            // Free space in MB
    if (avail < req)
    {
        sprintf(namebuf,lang_str(LANG_AVERAGE_NO_CARD_SPACE),req,avail);
        gui_mbox_init((int)"RAW OP", (int)namebuf, MBOX_BTN_OK|MBOX_TEXT_CENTER, NULL);
        return 0;
    }

    raw_action = action;
    raw_count = 0;
    row = malloc(camera_sensor.raw_rowpix*sizeof(unsigned short));
    if (!row)
        return 0;
    rawrow = malloc(camera_sensor.raw_rowlen);
    if (!rawrow)
    {
        free(row);
        return 0;
    }
    running = 1;
    return 1;
}

// ---------------------------------------------------------------- CanonMod paste
// Copy a rectangle of a CHDK raw file (.CRW, same packed layout as the sensor
// buffer) straight into the raw buffer of the shot being processed. Used from
// the script raw hook to join half frames: shot B pastes A's half into itself,
// so B's own JPEG is the finished print (no merge files, no develop shot).
//
// Reached through the existing Lua API (no change to lua.flt):
//   raw_merge_start(0)
//   raw_merge_add_file("*PASTE*|A/DCIM/125CANON/CRW_0045.CRW|x|y|w|h")
//   raw_merge_end()
//   raw_merge_add_file("*PASTE*?")   -> true only with this build (feature test)
// x and w must be multiples of the packing group (8 pixels for 10/14 bit,
// 4 for 12 bit); y/h are whole rows. Only call it inside the raw hook.
#define PASTE_TAG     "*PASTE*"
#define PASTE_TAG_LEN 7
#define PASTE_CHUNK   16                    // rows per read() (16 x 4170 = 66KB on the A590)

static int paste_uint(const char **p, unsigned *out)
{
    const char *s = *p;
    unsigned v = 0;
    int n = 0;
    while (*s >= '0' && *s <= '9' && n < 9) { v = v * 10 + (unsigned)(*s - '0'); s++; n++; }
    if (n == 0) return 0;
    *out = v;
    *p = s;
    return 1;
}

static int raw_paste(const char *spec)           // spec = "|path|x|y|w|h"
{
    char path[100];
    const char *s = spec, *bar;
    unsigned x, y, w, h;

    if (*s++ != '|') return 0;
    bar = strchr(s, '|');
    if (!bar || bar == s || (bar - s) >= (int)sizeof(path)) return 0;
    memcpy(path, s, bar - s);
    path[bar - s] = 0;
    s = bar + 1;
    if (!paste_uint(&s, &x) || *s++ != '|' || !paste_uint(&s, &y) || *s++ != '|' ||
        !paste_uint(&s, &w) || *s++ != '|' || !paste_uint(&s, &h) || *s != 0)
        return 0;

    unsigned bpp    = camera_sensor.bits_per_pixel;
    unsigned group  = (bpp == 12) ? 4 : 8;      // pixels per packed group
    unsigned gbytes = group * bpp / 8;          // 10, 6 or 14 bytes per group
    unsigned rowlen = camera_sensor.raw_rowlen;
    if (bpp != 10 && bpp != 12 && bpp != 14) return 0;
    if (w == 0 || h == 0 || (x % group) || (w % group)) return 0;
    if (x + w > (unsigned)camera_sensor.raw_rowpix || y + h > (unsigned)camera_sensor.raw_rows) return 0;

    // CRW only: exactly one sensor buffer. DNG has a header and reversed bytes.
    struct stat st;
    if (stat(path, &st) != 0 || st.st_size != camera_sensor.raw_size) return 0;

    char *dst = get_raw_image_addr();           // same buffer rawop.set_pixel paints
    if (!dst) return 0;

    unsigned xoff = (x / group) * gbytes;
    unsigned xlen = (w / group) * gbytes;
    unsigned chunk = PASTE_CHUNK;
    unsigned char *tmp = malloc(rowlen * chunk);
    if (!tmp) { chunk = 1; tmp = malloc(rowlen); }
    if (!tmp) return 0;

    // open/lseek/read: the same calls CHDK's own RAW develop uses inside the shot
    int fd = open(path, O_RDONLY, 0777);
    if (fd < 0) { free(tmp); return 0; }

    int ok = (lseek(fd, (long)(y * rowlen), SEEK_SET) == (int)(y * rowlen));
    unsigned done = 0, k;
    started();
    while (ok && done < h) {
        unsigned n = h - done;
        if (n > chunk) n = chunk;
        if (read(fd, tmp, n * rowlen) != (int)(n * rowlen)) { ok = 0; break; }
        for (k = 0; k < n; k++)
            memcpy(dst + (y + done + k) * rowlen + xoff, tmp + k * rowlen + xoff, xlen);
        done += n;
    }
    finished();
    close(fd);
    free(tmp);
    return ok;
}

// ---------------------------------------------------------------- CanonMod shrink into a slot
// PHOTO STRIP: each photo is shrunk into its slot (a wide middle part of the frame,
// not a 1:1 crop). Shot B shrinks itself in place, then A's CRW is shrunk in:
//   raw_merge_add_file("*SCALE*|-|dx|dy|dw|dh|sx|sy|sw|sh")          this shot's own raw
//   raw_merge_add_file("*SCALE*|A/DCIM/.../CRW_0045.CRW|dx|...|sh")  an earlier shot's CRW
//   raw_merge_add_file("*SCALE*?")   -> true only with this build
// Raw pixels, all even; shrinks 1x to 4x (raw_scale.h). 10-bit sensors only.
#define SCALE_TAG     "*SCALE*"
#define SCALE_TAG_LEN 7

static const unsigned char *scale_self_rows(void *ctx, unsigned y, unsigned n)
{
    (void)n;
    return (const unsigned char *)ctx + y * camera_sensor.raw_rowlen;
}

static int raw_scale(const char *spec)           // spec = "|path|dx|dy|dw|dh|sx|sy|sw|sh"
{
    char path[100];
    const char *s = spec, *bar;
    unsigned v[8], k;

    if (*s++ != '|') return 0;
    bar = strchr(s, '|');
    if (!bar || bar == s || (bar - s) >= (int)sizeof(path)) return 0;
    memcpy(path, s, bar - s);
    path[bar - s] = 0;
    s = bar;
    for (k = 0; k < 8; k++)
        if (*s++ != '|' || !paste_uint(&s, &v[k])) return 0;
    if (*s != 0) return 0;
    if (camera_sensor.bits_per_pixel != 10) return 0;
    if (v[0] + v[2] > (unsigned)camera_sensor.raw_rowpix || v[1] + v[3] > (unsigned)camera_sensor.raw_rows ||
        v[4] + v[6] > (unsigned)camera_sensor.raw_rowpix || v[5] + v[7] > (unsigned)camera_sensor.raw_rows)
        return 0;

    unsigned char *dst = (unsigned char *)get_raw_image_addr();
    if (!dst) return 0;
    unsigned rowlen = camera_sensor.raw_rowlen;
    int ok;
    if (path[0] == '-' && path[1] == 0) {
        started();
        ok = scale10(dst, rowlen, v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], 1, scale_self_rows, dst);
        finished();
        return ok;
    }
    struct stat st;                              // CRW only: exactly one sensor buffer
    if (stat(path, &st) != 0 || st.st_size != camera_sensor.raw_size) return 0;
    scale_file f;
    if (!scale_file_open(&f, path, rowlen, camera_sensor.raw_rows, SCALE_WIN)) return 0;
    started();
    ok = scale10(dst, rowlen, v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], 0, scale_file_rows, &f);
    finished();
    scale_file_close(&f);
    return ok;
}

// ---------------------------------------------------------------- CanonMod double exposure
// Blend an earlier shot (its CRW file) into the raw buffer of the shot being
// processed in the raw hook. Same row-chunked read as raw_paste, whole frame:
//   raw_merge_start(0)
//   raw_merge_add_file("*BLEND*|A/DCIM/125CANON/CRW_0045.CRW|mode")
//   raw_merge_end()
//   raw_merge_add_file("*BLEND*?")   -> true only with this build (feature test)
// mode 0 = lighten (per-pixel maximum), 1 = average. 10-bit sensors only
// (the A590); anything else returns 0 and the Lua side falls back.
#define BLEND_TAG     "*BLEND*"
#define BLEND_TAG_LEN 7
#define BLEND_CHUNK   16

static int raw_blend(const char *spec)           // spec = "|path|mode"
{
    char path[100];
    const char *s = spec, *bar;
    unsigned mode;

    if (*s++ != '|') return 0;
    bar = strchr(s, '|');
    if (!bar || bar == s || (bar - s) >= (int)sizeof(path)) return 0;
    memcpy(path, s, bar - s);
    path[bar - s] = 0;
    s = bar + 1;
    if (!paste_uint(&s, &mode) || *s != 0 || mode > 1) return 0;

    if (camera_sensor.bits_per_pixel != 10) return 0;
    unsigned rowlen = camera_sensor.raw_rowlen;
    unsigned rows   = camera_sensor.raw_rows;
    unsigned groups = camera_sensor.raw_rowpix / 8;

    struct stat st;
    if (stat(path, &st) != 0 || st.st_size != camera_sensor.raw_size) return 0;   // CRW only

    unsigned char *dst = (unsigned char *)get_raw_image_addr();
    if (!dst) return 0;

    unsigned chunk = BLEND_CHUNK;
    unsigned char *tmp = malloc(rowlen * chunk);
    if (!tmp) { chunk = 1; tmp = malloc(rowlen); }
    if (!tmp) return 0;

    int fd = open(path, O_RDONLY, 0777);
    if (fd < 0) { free(tmp); return 0; }

    int ok = 1;
    unsigned done = 0, k, g, i;
    started();
    while (ok && done < rows) {
        unsigned n = rows - done;
        if (n > chunk) n = chunk;
        if (read(fd, tmp, n * rowlen) != (int)(n * rowlen)) { ok = 0; break; }
        for (k = 0; k < n; k++) {
            unsigned char *a = tmp + k * rowlen;
            unsigned char *b = dst + (done + k) * rowlen;
            for (g = 0; g < groups; g++, a += 10, b += 10) {
                unsigned va[8], vb[8];
                // unpack 8 x 10 bit (same layout as get_raw_pixel)
                va[0] = ((a[1] << 2) & 0x3fc) | (a[0] >> 6);   vb[0] = ((b[1] << 2) & 0x3fc) | (b[0] >> 6);
                va[1] = ((a[0] << 4) & 0x3f0) | (a[3] >> 4);   vb[1] = ((b[0] << 4) & 0x3f0) | (b[3] >> 4);
                va[2] = ((a[3] << 6) & 0x3c0) | (a[2] >> 2);   vb[2] = ((b[3] << 6) & 0x3c0) | (b[2] >> 2);
                va[3] = ((a[2] << 8) & 0x300) | a[5];          vb[3] = ((b[2] << 8) & 0x300) | b[5];
                va[4] = ((a[4] << 2) & 0x3fc) | (a[7] >> 6);   vb[4] = ((b[4] << 2) & 0x3fc) | (b[7] >> 6);
                va[5] = ((a[7] << 4) & 0x3f0) | (a[6] >> 4);   vb[5] = ((b[7] << 4) & 0x3f0) | (b[6] >> 4);
                va[6] = ((a[6] << 6) & 0x3c0) | (a[9] >> 2);   vb[6] = ((b[6] << 6) & 0x3c0) | (b[9] >> 2);
                va[7] = ((a[9] << 8) & 0x300) | a[8];          vb[7] = ((b[9] << 8) & 0x300) | b[8];
                for (i = 0; i < 8; i++) {
                    if (mode == 0) { if (va[i] > vb[i]) vb[i] = va[i]; }
                    else vb[i] = (va[i] + vb[i]) >> 1;
                }
                // repack (every bit of the 10 bytes is written)
                b[0] = (unsigned char)((vb[0] << 6) | (vb[1] >> 4));
                b[1] = (unsigned char)(vb[0] >> 2);
                b[2] = (unsigned char)((vb[2] << 2) | (vb[3] >> 8));
                b[3] = (unsigned char)((vb[1] << 4) | (vb[2] >> 6));
                b[4] = (unsigned char)(vb[4] >> 2);
                b[5] = (unsigned char)vb[3];
                b[6] = (unsigned char)((vb[5] << 4) | (vb[6] >> 6));
                b[7] = (unsigned char)((vb[4] << 6) | (vb[5] >> 4));
                b[8] = (unsigned char)vb[7];
                b[9] = (unsigned char)((vb[6] << 2) | (vb[7] >> 8));
            }
        }
        done += n;
    }
    finished();
    close(fd);
    free(tmp);
    return ok;
}

// ---------------------------------------------------------------- CanonMod screen picture
// Draw a full-screen picture on the CHDK overlay in one go (the boot screen):
//   raw_merge_add_file("*SCREEN*|A/CHDK/DATA/BOOT.BIN")  -> true when drawn
//   raw_merge_add_file("*SCREEN*?")                       -> true only with this build
// The file is width x height bytes, row by row, each byte a palette entry of
// the camera's screen (0 = leave the pixel alone). Rows are drawn as runs of
// one colour with draw_hline (both screen buffers, clipped to the screen).
#define SCREEN_TAG     "*SCREEN*"
#define SCREEN_TAG_LEN 8
#define SCREEN_MAXW    720

static int screen_picture(const char *spec)      // spec = "|path"
{
    if (*spec++ != '|' || !*spec) return 0;
    int w = camera_screen.width, h = camera_screen.height;
    if (w <= 0 || w > SCREEN_MAXW || h <= 0) return 0;
    struct stat st;
    if (stat(spec, &st) != 0 || st.st_size != w * h) return 0;
    unsigned char *row = malloc(w);
    if (!row) return 0;
    int fd = open(spec, O_RDONLY, 0777);
    if (fd < 0) { free(row); return 0; }
    int y, ok = 1;
    for (y = 0; y < h && ok; y++) {
        if (read(fd, row, w) != w) { ok = 0; break; }
        int x = 0;
        while (x < w) {
            int s = x;
            unsigned char c = row[x];
            while (x < w && row[x] == c) x++;
            if (c) draw_hline(s, y, x - s, c);
        }
    }
    close(fd);
    free(row);
    return ok;
}

// ---------------------------------------------------------------- CanonMod overlay
// Paint a pre-rendered overlay (tools/cinestill_strip.py, *.OVL) into the raw
// buffer of the shot being processed: the realistic CineStill film strip.
//   raw_merge_add_file("*OVERLAY*|A/CHDK/DATA/CS/CS.OVL|jl|jt|rx|ry|g1x|g1y|bx|by|g2x|g2y|black|white")
//   raw_merge_add_file("*OVERLAY*?")   -> true only with this build
// jl/jt = JPEG area origin, then the CFA offsets (rawop.get_cfa_offsets) and the
// black/white levels. File (little endian):
//   "OVL1", u16 ncol, ncol x (u16 r, g, b: raw fractions x1000),
//   u16 nchunks, per chunk: u16 bx, by, bw, bh (2x2 blocks from jl/jt), u32 nruns,
//   nruns x (u16 count, u8 colour) row by row; colour 255 = leave the photo alone.
// Only call it inside the raw hook (between raw_merge_start and raw_merge_end).
#define OVL_TAG     "*OVERLAY*"
#define OVL_TAG_LEN 9
#define OVA_TAG     "*OVERADD*"
#define OVA_TAG_LEN 9
// *TINT*: the same file, but each palette entry (a, b, c) is a MIX of three colours
// given in the call (paper, bite, ink: raw fractions x1000), with a + b + c <= 1000.
// One template file then serves every frame colour (FRAME COLOUR) without rewriting it:
//   raw_merge_add_file("*TINT*|A/CHDK/DATA/FRM/STAMP.OVL|jl|jt|cfa x8|black|white|pr|pg|pb|br|bg|bb|ir|ig|ib")
//   raw_merge_add_file("*TINT*?")   -> true only with this build
#define TINT_TAG     "*TINT*"
#define TINT_TAG_LEN 6
#define OVL_MAXCOL  255
#define OVL_BUF     4096

typedef struct { int fd; unsigned char buf[OVL_BUF]; int len, pos; } ovl_reader;

static int ovl_byte(ovl_reader *r)
{
    if (r->pos >= r->len) {
        r->len = read(r->fd, r->buf, OVL_BUF);
        r->pos = 0;
        if (r->len <= 0) return -1;
    }
    return r->buf[r->pos++];
}

static int ovl_u16(ovl_reader *r, unsigned *out)
{
    int a = ovl_byte(r), b = ovl_byte(r);
    if (a < 0 || b < 0) return 0;
    *out = (unsigned)a | ((unsigned)b << 8);
    return 1;
}

// 10-bit packed sensor data: 8 pixels in 10 bytes (same packing as core set_raw_pixel)
static void ovl_put10(unsigned char *a, unsigned i, unsigned v)
{
    switch (i) {
        case 0: a[0] = (a[0] & 0x3F) | (v << 6); a[1] = v >> 2;                  break;
        case 1: a[0] = (a[0] & 0xC0) | (v >> 4); a[3] = (a[3] & 0x0F) | (v << 4); break;
        case 2: a[2] = (a[2] & 0x03) | (v << 2); a[3] = (a[3] & 0xF0) | (v >> 6); break;
        case 3: a[2] = (a[2] & 0xFC) | (v >> 8); a[5] = v;                       break;
        case 4: a[4] = v >> 2;                   a[7] = (a[7] & 0x3F) | (v << 6); break;
        case 5: a[6] = (a[6] & 0x0F) | (v << 4); a[7] = (a[7] & 0xC0) | (v >> 4); break;
        case 6: a[6] = (a[6] & 0xF0) | (v >> 6); a[9] = (a[9] & 0x03) | (v << 2); break;
        case 7: a[8] = v;                        a[9] = (a[9] & 0xFC) | (v >> 8); break;
    }
}

// fill pixels x0..x1-1 of sensor row y (raw_scale.h rs_fill_span: kept pattern, big copies)
static void ovl_span(unsigned char *raw, unsigned rowlen, unsigned y, unsigned x0, unsigned x1,
                     unsigned v_even, unsigned v_odd)
{
    rs_fill_span(raw + y * rowlen, x0, x1, v_even, v_odd);
}

// add = 0: paint the palette colours (*OVERLAY*); add = 1: ADD them as light on top of
// the photo, capped at white (*OVERADD*: the film date back's LEDs expose onto the film);
// add = 2: paint, the palette being mixes of the three colours given in the spec (*TINT*)
static int raw_overlay(const char *spec, int add)  // spec = "|path|jl|jt|rx|ry|g1x|g1y|bx|by|g2x|g2y|black|white[|9 tint values]"
{
    char path[100];
    const char *s = spec, *bar;
    unsigned v[12], tint[9];
    int i, tinted = (add == 2);
    if (tinted) add = 0;

    if (*s++ != '|') return 0;
    bar = strchr(s, '|');
    if (!bar || bar == s || (bar - s) >= (int)sizeof(path)) return 0;
    memcpy(path, s, bar - s);
    path[bar - s] = 0;
    s = bar;
    for (i = 0; i < 12; i++) {
        if (*s++ != '|' || !paste_uint(&s, &v[i])) return 0;
    }
    if (tinted) {
        for (i = 0; i < 9; i++) {
            if (*s++ != '|' || !paste_uint(&s, &tint[i]) || tint[i] > 1000) return 0;
        }
    }
    if (*s != 0) return 0;
    unsigned jl = v[0], jt = v[1], black = v[10], white = v[11];
    unsigned ox[4] = { v[2], v[4], v[6], v[8] }, oy[4] = { v[3], v[5], v[7], v[9] };   // r, g1, b, g2
    if (white <= black || (jl & 1) || (jt & 1)) return 0;
    for (i = 0; i < 4; i++) if (ox[i] > 1 || oy[i] > 1) return 0;
    unsigned char *raw = (unsigned char *)get_raw_image_addr();
    if (!raw) return 0;
    unsigned rowlen = camera_sensor.raw_rowlen;
    int fast = (camera_sensor.bits_per_pixel == 10);   // packed-group copy; other sensors: per pixel

    ovl_reader *r = malloc(sizeof(ovl_reader));
    unsigned short (*pal)[3] = malloc(sizeof(unsigned short) * 3 * OVL_MAXCOL);
    if (!r || !pal) { if (r) free(r); if (pal) free(pal); return 0; }
    r->fd = open(path, O_RDONLY, 0777);
    r->len = r->pos = 0;
    int ok = (r->fd >= 0);
    unsigned ncol = 0, nchunks = 0, k, span = white - black;

    if (ok) ok = (ovl_byte(r) == 'O' && ovl_byte(r) == 'V' && ovl_byte(r) == 'L' && ovl_byte(r) == '1');
    if (ok) ok = ovl_u16(r, &ncol) && ncol > 0 && ncol <= OVL_MAXCOL;
    for (k = 0; ok && k < ncol; k++) {
        unsigned c, j, w[3];
        for (j = 0; j < 3 && ok; j++) {
            ok = ovl_u16(r, &c) && c <= 1000;
            if (ok) { w[j] = c; pal[k][j] = (unsigned short)((add ? 0 : black) + span * c / 1000); }
        }
        if (ok && tinted) {                               // (a, b, c) = weights of paper, bite, ink
            ok = (w[0] + w[1] + w[2] <= 1000);
            for (j = 0; j < 3 && ok; j++) {               // span * (<= 1000 * 1000) fits 32 bits
                unsigned mix = w[0] * tint[j] + w[1] * tint[3 + j] + w[2] * tint[6 + j];
                pal[k][j] = (unsigned short)(black + span * (mix / 1000) / 1000);
            }
        }
    }
    if (ok) ok = ovl_u16(r, &nchunks);
    started();
    while (ok && nchunks--) {
        unsigned bx, by, bw, bh, lo, hi, nruns, n = 0, total;
        ok = ovl_u16(r, &bx) && ovl_u16(r, &by) && ovl_u16(r, &bw) && ovl_u16(r, &bh) &&
             ovl_u16(r, &lo) && ovl_u16(r, &hi);
        if (!ok) break;
        nruns = lo | (hi << 16);
        total = bw * bh;
        if (jl + 2 * (bx + bw) > (unsigned)camera_sensor.raw_rowpix ||
            jt + 2 * (by + bh) > (unsigned)camera_sensor.raw_rows) { ok = 0; break; }
        while (ok && nruns--) {
            unsigned count; int col;
            ok = ovl_u16(r, &count);
            col = ovl_byte(r);
            if (!ok || col < 0 || n + count > total) { ok = 0; break; }
            if (col != 255) {
                if ((unsigned)col >= ncol) { ok = 0; break; }
                unsigned m;
                if (add) {                                       // small areas (the date): per pixel
                    for (m = n; m < n + count; m++) {
                        unsigned x = jl + 2 * (bx + m % bw), y = jt + 2 * (by + m / bw), q;
                        for (q = 0; q < 4; q++) {
                            unsigned px = x + ox[q], py = y + oy[q];
                            unsigned v = get_raw_pixel(px, py) + pal[col][q == 3 ? 1 : q];
                            set_raw_pixel(px, py, (unsigned short)(v > white ? white : v));
                        }
                    }
                } else if (fast) {
                    // value per pixel parity inside a 2x2 block: val[row][col]
                    unsigned val[2][2];
                    val[oy[0]][ox[0]] = pal[col][0]; val[oy[1]][ox[1]] = pal[col][1];
                    val[oy[2]][ox[2]] = pal[col][2]; val[oy[3]][ox[3]] = pal[col][1];
                    m = n;
                    while (m < n + count) {                          // split the run at block-row ends
                        unsigned cb = m % bw, seg = bw - cb;
                        if (seg > n + count - m) seg = n + count - m;
                        unsigned X0 = jl + 2 * (bx + cb), X1 = X0 + 2 * seg, Y = jt + 2 * (by + m / bw);
                        ovl_span(raw, rowlen, Y, X0, X1, val[0][0], val[0][1]);
                        ovl_span(raw, rowlen, Y + 1, X0, X1, val[1][0], val[1][1]);
                        m += seg;
                    }
                } else {
                    for (m = n; m < n + count; m++) {
                        unsigned x = jl + 2 * (bx + m % bw), y = jt + 2 * (by + m / bw);
                        set_raw_pixel(x + ox[0], y + oy[0], pal[col][0]);
                        set_raw_pixel(x + ox[1], y + oy[1], pal[col][1]);
                        set_raw_pixel(x + ox[2], y + oy[2], pal[col][2]);
                        set_raw_pixel(x + ox[3], y + oy[3], pal[col][1]);
                    }
                }
            }
            n += count;
        }
    }
    finished();
    if (r->fd >= 0) close(r->fd);
    free(pal);
    free(r);
    return ok;
}

int raw_merge_add_file(const char * filename)
{
    if (filename && strncmp(filename, BLEND_TAG, BLEND_TAG_LEN) == 0)
    {
        const char *spec = filename + BLEND_TAG_LEN;
        if (spec[0] == '?' && spec[1] == 0) return 1;      // feature test
        if (!running) return 0;                           // only between start and end
        return raw_blend(spec);
    }
    if (filename && strncmp(filename, OVL_TAG, OVL_TAG_LEN) == 0)
    {
        const char *spec = filename + OVL_TAG_LEN;
        if (spec[0] == '?' && spec[1] == 0) return 1;      // feature test
        if (!running) return 0;                           // only between start and end (raw hook)
        return raw_overlay(spec, 0);
    }
    if (filename && strncmp(filename, OVA_TAG, OVA_TAG_LEN) == 0)
    {
        const char *spec = filename + OVA_TAG_LEN;
        if (spec[0] == '?' && spec[1] == 0) return 1;      // feature test
        if (!running) return 0;
        return raw_overlay(spec, 1);
    }
    if (filename && strncmp(filename, TINT_TAG, TINT_TAG_LEN) == 0)
    {
        const char *spec = filename + TINT_TAG_LEN;
        if (spec[0] == '?' && spec[1] == 0) return 1;      // feature test
        if (!running) return 0;
        return raw_overlay(spec, 2);
    }
    if (filename && strncmp(filename, SCREEN_TAG, SCREEN_TAG_LEN) == 0)
    {
        const char *spec = filename + SCREEN_TAG_LEN;
        if (spec[0] == '?' && spec[1] == 0) return 1;      // feature test
        return screen_picture(spec);
    }
    if (filename && strncmp(filename, SCALE_TAG, SCALE_TAG_LEN) == 0)
    {
        const char *spec = filename + SCALE_TAG_LEN;
        if (spec[0] == '?' && spec[1] == 0) return 1;      // feature test
        if (!running) return 0;                           // only between start and end (raw hook)
        return raw_scale(spec);
    }
    if (filename && strncmp(filename, PASTE_TAG, PASTE_TAG_LEN) == 0)
    {
        const char *spec = filename + PASTE_TAG_LEN;
        if (spec[0] == '?' && spec[1] == 0) return 1;      // feature test
        if (!running) return 0;                           // only between start and end
        return raw_paste(spec);
    }

    unsigned src,i,j;
    FILE *fbrawin=NULL,*fbrawout,*fcraw;
    struct stat st;

    if (!filename)
    {
        // TODO: error popup?
        return 0;
    }

    if (stat(filename,&st) != 0 || st.st_size < camera_sensor.raw_size)
    {
        // TODO: error popup
        return 0;
    }
    int fcrawDNG = st.st_size - camera_sensor.raw_size;

    started();

    fcraw = fopen(filename,"rb");
    if (fcraw)
    {
        if (raw_count)
            fbrawin = fopen(TEMP_FILE_NAME,"rb");

        if (!raw_count || fbrawin)
        {
            fbrawout = fopen(TEMP_FILE_NAME_1,"wb");
            if (fbrawout)
            {
                if (fcrawDNG)
                    fseek(fcraw, fcrawDNG, SEEK_SET);

                for (j=0; j<camera_sensor.raw_rows; j++)
                {
                    if (raw_count)
                        fread(row, 1, camera_sensor.raw_rowpix*sizeof(unsigned short), fbrawin);
                    else
                        memset(row, 0, camera_sensor.raw_rowpix*sizeof(unsigned short));

                    fread(rawrow, 1, camera_sensor.raw_rowlen, fcraw);
                    if (fcrawDNG) reverse_bytes_order2((char*)rawrow, (char*)rawrow, camera_sensor.raw_rowlen);

                    if (camera_sensor.bits_per_pixel == 10)
                    {
                        for (i=0, src=0; i<camera_sensor.raw_rowpix; i+=8, src+=10)
                        {
                            row[i+0] += ((0x3fc&(((unsigned short)rawrow[src+1])<<2)) | (rawrow[src+0] >> 6));
                            row[i+1] += ((0x3f0&(((unsigned short)rawrow[src+0])<<4)) | (rawrow[src+3] >> 4));
                            row[i+2] += ((0x3c0&(((unsigned short)rawrow[src+3])<<6)) | (rawrow[src+2] >> 2));
                            row[i+3] += ((0x300&(((unsigned short)rawrow[src+2])<<8)) | (rawrow[src+5])); 
                            row[i+4] += ((0x3fc&(((unsigned short)rawrow[src+4])<<2)) | (rawrow[src+7] >> 6)); 
                            row[i+5] += ((0x3f0&(((unsigned short)rawrow[src+7])<<4)) | (rawrow[src+6] >> 4)); 
                            row[i+6] += ((0x3c0&(((unsigned short)rawrow[src+6])<<6)) | (rawrow[src+9] >> 2)); 
                            row[i+7] += ((0x300&(((unsigned short)rawrow[src+9])<<8)) | (rawrow[src+8])); 
                        }
                    }
                    else if (camera_sensor.bits_per_pixel == 12)
                    {
                        for (i=0, src=0; i<camera_sensor.raw_rowpix; i+=4, src+=6)
                        {
                            row[i+0] += ((0xFF0&(((unsigned short)rawrow[src+1])<<4)) | (rawrow[src+0] >> 4));
                            row[i+1] += ((0xF00&(((unsigned short)rawrow[src+0])<<8)) | (rawrow[src+3]     ));
                            row[i+2] += ((0xFF0&(((unsigned short)rawrow[src+2])<<4)) | (rawrow[src+5] >> 4));
                            row[i+3] += ((0xF00&(((unsigned short)rawrow[src+5])<<8)) | (rawrow[src+4]     ));
                        }
                    }
                    else if (camera_sensor.bits_per_pixel == 14)
                    {
                        for (i=0, src=0; i<camera_sensor.raw_rowpix; i+=8, src+=14)
                        {
                            row[i+0] += ((unsigned short)(rawrow[src+ 1])        <<  6) | (rawrow[src+ 0] >> 2);
                            row[i+1] += ((unsigned short)(rawrow[src+ 0] & 0x03) << 12) | (rawrow[src+ 3] << 4) | (rawrow[src+ 2] >> 4);
                            row[i+2] += ((unsigned short)(rawrow[src+ 2] & 0x0F) << 10) | (rawrow[src+ 5] << 2) | (rawrow[src+ 4] >> 6);
                            row[i+3] += ((unsigned short)(rawrow[src+ 4] & 0x3F) <<  8) | (rawrow[src+ 7]);
                            row[i+4] += ((unsigned short)(rawrow[src+ 6])        <<  6) | (rawrow[src+ 9] >> 2);
                            row[i+5] += ((unsigned short)(rawrow[src+ 9] & 0x03) << 12) | (rawrow[src+ 8] << 4) | (rawrow[src+11] >> 4);
                            row[i+6] += ((unsigned short)(rawrow[src+11] & 0x0F) << 10) | (rawrow[src+10] << 2) | (rawrow[src+13] >> 6);
                            row[i+7] += ((unsigned short)(rawrow[src+13] & 0x3F) <<  8) | (rawrow[src+12]);
                        }
                    }

                    fwrite(row, 1, camera_sensor.raw_rowpix*sizeof(unsigned short), fbrawout);
                    if ((j & 0x1F) == 0)
                        draw_progress_bar(filename, j*100/camera_sensor.raw_rows);
                }
                raw_count++;
                strcpy(namebuf,filename);
                fclose(fbrawout);
            }
            if (fbrawin)
                fclose(fbrawin);
        }
        fclose(fcraw);
    }

    remove(TEMP_FILE_NAME);
    rename(TEMP_FILE_NAME_1,TEMP_FILE_NAME);

    finished();
    return 1;
}

void raw_merge_end(void)
{
    unsigned src,i,j;
    FILE *fbraw, *fcraw, *fdng = 0;
    char dest[100];

    if (!raw_count)
    {
        free(rawrow);
        free(row);
        running = 0;                    // CanonMod: paste-only sessions end here too
        return;
    } 

    struct stat st;
    if (stat(namebuf,&st) != 0 || st.st_size < camera_sensor.raw_size)
    {
        // TODO: error popup
        return;
    }
    int destDNG = st.st_size - camera_sensor.raw_size;

    if (destDNG)
        fdng = fopen(namebuf,"rb");

    strcpy(dest, namebuf);
    char *n = strrchr(dest, '/');
    if (n == 0) n = dest;
    else n++;

    strncpy(n, img_prefixes[conf.sub_batch_prefix], 4);
    strcpy(dest + strlen(dest) - 4, (destDNG && conf.raw_dng_ext) ? ".DNG" : img_exts[conf.sub_batch_ext]);

    // Check if overwriting input file
    if (strcmp(namebuf, dest) == 0)
    {
        if (strncmp(n, "IMG", 3) == 0)
            memcpy(n, "CRW", 3);
        else
            memcpy(n, "IMG", 3);
    }

    started();

    fbraw = fopen(TEMP_FILE_NAME,"rb");
    if (fbraw)
    {
        fcraw = fopen(dest,"wb");
        if (fcraw)
        {
            if (destDNG)
            {
                // Copy DNG header to output file
                int len = destDNG;
                while (len > 0)
                {
                    unsigned l = len;
                    if (l > camera_sensor.raw_rowlen) l = camera_sensor.raw_rowlen;
                    fread(rawrow, 1, l, fdng);
                    fwrite(rawrow, 1, l, fcraw);
                    len -= l;
                }
            }

            for (j=0; j<camera_sensor.raw_rows; j++)
            {
                fread(row, 1, camera_sensor.raw_rowpix*sizeof(unsigned short), fbraw);

                if (raw_count > 1)
                {
                    for (i=0; i<camera_sensor.raw_rowpix; i++)
                    {
                        if (raw_action == RAW_OPERATION_AVERAGE)
                            row[i] /= raw_count;
                        else
                        {
                            if (row[i] > camera_sensor.black_level*(raw_count-1))
                                row[i] -= camera_sensor.black_level*(raw_count-1);
                            else
                                row[i] = 0;
                            if (row[i] > camera_sensor.white_level)
                                row[i] = camera_sensor.white_level;
                        }
                    }  
                }
                if (camera_sensor.bits_per_pixel == 10)
                {
                    for (i=0,src=0; i<camera_sensor.raw_rowpix; i+=8, src+=10)
                    {
                        rawrow[src+0] = (row[i+0]<<6)|(row[i+1]>>4);
                        rawrow[src+1] = (row[i+0]>>2);
                        rawrow[src+2] = (row[i+2]<<2)|(row[i+3]>>8);
                        rawrow[src+3] = (row[i+1]<<4)|(row[i+2]>>6);
                        rawrow[src+4] = (row[i+4]>>2);
                        rawrow[src+5] = (row[i+3]);
                        rawrow[src+6] = (row[i+5]<<4)|(row[i+6]>>6);
                        rawrow[src+7] = (row[i+4]<<6)|(row[i+5]>>4);
                        rawrow[src+8] = (row[i+7]);
                        rawrow[src+9] = (row[i+6]<<2)|(row[i+7]>>8);
                    }
                }
                else if (camera_sensor.bits_per_pixel == 12)
                {
                    for (i=0,src=0; i<camera_sensor.raw_rowpix; i+=4, src+=6)
                    {
                        rawrow[src+0] = (row[i+0]<<4)|(row[i+1]>>8);
                        rawrow[src+1] = (row[i+0]>>4);
                        rawrow[src+2] = (row[i+2]>>4);
                        rawrow[src+3] = (row[i+1]);
                        rawrow[src+4] = (row[i+3]);
                        rawrow[src+5] = (row[i+2]<<4)|(row[i+3]>>8);
                    }
                }
                else if (camera_sensor.bits_per_pixel == 14)
                {
                    for (i=0,src=0; i<camera_sensor.raw_rowpix; i+=8, src+=14)
                    {
                        rawrow[src+ 0] = (row[i+0]<<2)|(row[i+1]>>12);
                        rawrow[src+ 1] = (row[i+0]>>6);
                        rawrow[src+ 2] = (row[i+1]<<4)|(row[i+2]>>10);
                        rawrow[src+ 3] = (row[i+1]>>4);
                        rawrow[src+ 4] = (row[i+2]<<6)|(row[i+3]>>8);
                        rawrow[src+ 5] = (row[i+2]>>2);
                        rawrow[src+ 6] = (row[i+4]>>6);
                        rawrow[src+ 7] = (row[i+3]);
                        rawrow[src+ 8] = (row[i+5]>>4);
                        rawrow[src+ 9] = (row[i+4]<<2)|(row[i+5]>>12);
                        rawrow[src+10] = (row[i+6]>>2);
                        rawrow[src+11] = (row[i+5]<<4)|(row[i+6]>>10);
                        rawrow[src+12] = (row[i+7]);
                        rawrow[src+13] = (row[i+6]<<6)|(row[i+7]>>8);
                    }
                }

                if (destDNG) reverse_bytes_order2((char*)rawrow, (char*)rawrow, camera_sensor.raw_rowlen);
                fwrite(rawrow, 1, camera_sensor.raw_rowlen, fcraw);
                if ((j & 0x1F) == 0)
                    draw_progress_bar(dest, j*100/camera_sensor.raw_rows);
            }
            fclose(fcraw);
        }
        fclose(fbraw);
    }

    if (fdng) fclose(fdng);

    struct utimbuf t;
    t.actime = t.modtime = time(NULL);
    utime(namebuf, &t);
    remove(TEMP_FILE_NAME);

    finished();
    free(rawrow);
    free(row);

    running = 0;
}


// =========  MODULE INIT =================

/***************** BEGIN OF AUXILARY PART *********************
  ATTENTION: DO NOT REMOVE OR CHANGE SIGNATURES IN THIS SECTION
 **************************************************************/

int _module_can_unload()
{
    return running == 0;
}

/******************** Module Information structure ******************/

librawop_sym _librawop = 
{
    {
        0, 0, _module_can_unload, 0, 0
    },

    raw_merge_start,
    raw_merge_add_file,
    raw_merge_end,
    raw_subtract
};

ModuleInfo _module_info =
{
    MODULEINFO_V1_MAGICNUM,
    sizeof(ModuleInfo),
    RAW_MERGE_VERSION,			// Module version

    ANY_CHDK_BRANCH, 0, OPT_ARCHITECTURE,			// Requirements of CHDK version
    ANY_PLATFORM_ALLOWED,		// Specify platform dependency

    (int32_t)"RAW operations (dll)",
    MTYPE_EXTENSION,            //Implementation of RAW operations\n(Avg, Sum, Sub)

    &_librawop.base,

    ANY_VERSION,                // CONF version
    ANY_VERSION,                // CAM SCREEN version
    CAM_SENSOR_VERSION,         // CAM SENSOR version
    ANY_VERSION,                // CAM INFO version

    0,
};

/*************** END OF AUXILARY PART *******************/

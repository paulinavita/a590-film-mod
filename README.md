# CanonMod

A FujiMod-style mod for the **Canon PowerShot A590 IS**: film recipes, disposable
"rolls", a custom boot screen, and an INSTAX-Pal-style phone app that develops the
photos with a film look, frame and date stamp.

```
 ┌──────────── CAMERA (CHDK + Lua) ────────────┐        ┌──────── PHONE (JS web app) ────────┐
 │ boot screen → recipe menu → shoot normally  │  USB / │ add photos + ROLL.CSV               │
 │ sets EV + flash, shows settings checklist   │  card  │ film engine: curve, colour, split   │
 │ logs every photo and its film in ROLL.CSV   │ ─────► │ tone, halation, leak, vignette,     │
 │ (experimental) raw-hook border + date       │ reader │ grain → frame + date → save/share   │
 └─────────────────────────────────────────────┘        └─────────────────────────────────────┘
                     ▲                                                ▲
                     └──── recipes/recipes.json (one source of truth) ┘
                           python3 tools/build_recipes.py copies it to both
```

## Stack

| Layer | Tech | Why |
|---|---|---|
| Camera firmware add-on | **CHDK 1.6.1** (runs from SD card, nothing is flashed) | Already reverse-engineered for the A590; gives Lua scripting, key/screen access, raw hook |
| Camera mod | **Lua 5.1** (CHDK flavour): `sdcard/CHDK/SCRIPTS/CANONMOD.LUA` | Boot screen, recipe menu, shot log |
| Recipes | **JSON** (`recipes/recipes.json`) | One file, read by the app, compiled to Lua for the camera |
| Build tool | **Python 3** (`tools/build_recipes.py`, no dependencies) | JSON → `app/recipes.json` + `CHDK/LUALIB/CMRECIPE.LUA` |
| Phone app | **Vanilla JS (ES modules) + HTML Canvas**, no framework, no build step | Runs in Chrome on Android, Safari on iPhone, any laptop |
| Film engine | Pure JS on `ImageData` (`app/js/film.js`) | Same code runs in the browser and in Node tests |
| Offline | **PWA** (manifest + service worker) | "Add to home screen", works with no signal at the venue |
| Tests | **`node --test`** + a camera simulator that runs the real `CANONMOD.LUA` in a Lua VM (fengari) | `npm test` |

Later / optional: WebUSB + PTP in JS to pull photos straight from the camera without
the Android import step; Python `rawpy` for working with CHDK DNG raws.

## Folder layout

```
recipes/recipes.json          ← edit recipes here
tools/build_recipes.py        ← run after editing recipes
app/                          ← the phone web app (serve this folder)
  index.html, css/, js/{main,render,film,exif,roll}.js, sw.js, recipes.json (generated)
sdcard/CHDK/                  ← copy onto the camera's SD card (on top of CHDK)
  LUALIB/CMFRAME.LUA          ← in-camera frames (film strip / white) + date digits
  SCRIPTS/CANONMOD.LUA        ← the mod
  SCRIPTS/BOOTH.LUA           ← photobooth loop (optional)
  LUALIB/CMRECIPE.LUA         ← generated recipes
test/app.test.mjs
```

## Run the phone app

```sh
python3 tools/build_recipes.py
cd app && python3 -m http.server 8000      # laptop: open http://localhost:8000
```

On the phone it needs **https** (for "add to home screen" + offline): put the `app/`
folder on GitHub Pages / Netlify, open it in Chrome, menu → *Add to Home screen*.

Using it: shoot → plug the camera (or SD card reader) into the phone → **Add photos**
→ pick the JPEGs from `DCIM/` **and** `CHDK/LOGS/ROLL.CSV` → each photo is developed
with the recipe chosen on the camera → **Save all** → share sheet → save to gallery.

## Over the USB cable (no need to take the card out)

```sh
python3 tools/camera_usb.py info     # check the connection
python3 tools/camera_usb.py push     # copy the latest CanonMod build + clock to the card
python3 tools/camera_usb.py reboot   # restart the camera so it loads the new build
python3 tools/camera_usb.py pull     # download new photos + ROLL.CSV into backups/
```

Plug the camera in with its USB cable and switch it on (CHDK running, card locked as usual).
Setup once: `brew install libusb` and `python3 -m pip install pyusb==1.2.1`.
The tool stops macOS's `ptpcamerad` (it grabs cameras for Photos/Image Capture) and
verifies every uploaded file by reading it back.

## SD card in one command (`tools/sdcard.sh`)

```sh
tools/sdcard.sh list                         # find the card, e.g. /Volumes/NO NAME
tools/sdcard.sh ver     "/Volumes/NO NAME"   # firmware check file
tools/sdcard.sh install "/Volumes/NO NAME"   # CHDK zip from ~/Downloads + CanonMod
tools/sdcard.sh update  "/Volumes/NO NAME"   # after editing scripts/recipes
tools/sdcard.sh backup  "/Volumes/NO NAME"   # ROLL.CSV + settings -> backups/
tools/sdcard.sh eject   "/Volumes/NO NAME"
```

Only writes to a FAT card under `/Volumes`, asks first, never formats. Moving to a
better card later = format it in the camera, run `install` again, copy `backups/` if wanted.

## Install the mod on the camera (manual steps)

1. Check firmware: playback mode, hold **FUNC.SET** and press **DISP** → must show
   `1.00E` or `1.01B` (if not, tell me what it shows).
2. Download the matching **A590 CHDK 1.6.1 "complete"** zip from
   <https://mighty-hoernsche.de/> and unzip it onto an SD card (≤32 GB, FAT32).
3. Copy this repo's `sdcard/CHDK/` folder onto the card, merging with the CHDK folder.
4. Make the card bootable: CHDK menu → *Miscellaneous* → *SD Card* → *Make Card
   Bootable*, then lock the card's write-protect switch (CHDK still writes photos).
5. In CHDK: *Scripting* → *Load script* → `CANONMOD.LUA`; set *Autostart* = **On**
   so the boot screen + recipe menu appear at every power-on.

## Using the mod on the camera

### For the guest (the whole manual)

> **Turn it on. Wait 5 seconds. Shoot.**
> Change the look? Press **PRINT** → **◀ ▶** film · **ZOOM** jump group · **▲ ▼** frame → **SET** (or the shutter).

```
 ┌ WARM  VIVID  MUTED  COOL  B&W ┐   group tabs (ZOOM lever jumps between them)
 │ ◀      GOLDEN PORTRAIT      ▶ │   film name, ◀ ▶ to change
 │              3 / 8            │
 │      ▲ [mini frame]  INSTAX    │   ▲ ▼ frame design (picture shows the look)
 │      ▼               BLUSH + HEART + DATE
 │          SET = SHOOT          │
 │     ZOOM group   MENU more    │
 └───────────────────────────────┘
 MENU → MORE: frame colour · sticker · date · film tone · half frame · double exposure · flash strength · quit
```

- 24 films in 5 groups. Each film brings its own frame; ▲ ▼ overrides it.
- **One mode:** the mod owns every button the whole time. It takes the photo itself
  (half-press = focus, full press = shoot), so Canon's own menu never pops up by accident;
  MENU / SET / PRINT while shooting always return to the film screen. Zoom still zooms.
  If anything knocks it out of control, it takes the buttons back immediately.
- **One press = one photo.** A full press counts even if you let go straight away. Auto-flash
  films only wait for the flash when the camera wants it (dark scenes); in good light they shoot
  at once. Presses that gave no photo are listed, with the reason, in `CHDK/LOGS/CMHALF.LOG` ("missed ...").
- **MORE > FLASH STRENGTH:** AUTO (the camera measures it) / LOW / MEDIUM / HIGH. It sets how strong
  the flash is when it fires; the film still decides if it fires. Locked looks stay on AUTO.
  Not confirmed on the camera yet (`SCRIPTS/FLASHTST.LUA` tests it).
- The shutter can't accidentally stop the mod (only MORE → QUIT does).
- Every shot is logged to `CHDK/LOGS/ROLL.CSV` → the phone app uses it to pick the film.
- Screen mock-ups (rendered from the real script): `previews/screens/all_screens.png`
  — regenerate with `python3 tools/screen_mock.py`.

### Date & time (the A590's clock battery is flat)

Canon forgets the date at every power-off and asks for it again. CanonMod handles it:

1. `tools/sdcard.sh update` writes the Mac's date/time to `CHDK/DATA/CMCLOCK.TXT`.
2. At power-on, if Canon has lost the clock, the mod **stays hidden** while Canon's
   "set date/time" question is up (no more flicker). Answer it, or press MENU to skip.
3. Skipped → the mod puts the saved time back into the camera (`set_clock`). Typed a real
   date → the mod adopts yours.
4. While running it saves the time every minute and on every shot, so it carries on
   from there next time. (Time while switched off isn't counted.)

### One-time setup (you, not the guest)

1. `tools/sdcard.sh install` then `tools/sdcard.sh bootable` (card starts CHDK when locked).
2. Lock the card, power on, **PRINT** → **MENU** → *Scripting parameters* →
   *Load script from file* → `CANONMOD.LUA`, and set **Autostart = On**.
3. Optional framing guide: CHDK menu → *Visual settings* → *Grid* → *Load grid* →
   `CANONMOD.GRD` and *Show grid lines = On*. The box shows what stays visible
   inside every frame (Instax covers the most).
4. Set the camera clock (Canon MENU → spanner → Date/Time).

Script parameters (CHDK → Scripting → Script parameters):

| Param | Meaning |
|---|---|
| Boot screen | 0/1 |
| Auto-set WB/MyColors | 1 = script sets WB + My Colors (Vivid/Neutral/B&W/Sepia only); 0 = checklist only |
| In-camera border+date | 1 = burn frame + date into the JPEG (bar test passed 2026-11-25) |
| White border size | % of photo height (White frame only) |
| Date stamp | Off / On: the starting default. Change it in MENU > options (remembered) |
| Starting frame | **Recipe** (each film's own frame) / Film / Instax / Cinema / Stamp / Rounded / Border / None |
| Auto-start shooting (sec) | countdown on the first film screen; 0 = wait for SET |

### Frames (▲ ▼ on the film screen) and colours (MENU > Frame colour)

See `previews/frames_sheet.jpg` for all of them.

| Frame | Look |
|---|---|
| Film | 35mm strip: film base, 8 sprocket holes, edge print (`CANONMOD GOLDEN`, frame numbers) |
| Instax | Instax WIDE proportions: thin sides/top, thick bottom strip with film name + date |
| Cinema | 2.39:1 letterbox, film name as a subtitle, date in the top bar |
| Stamp | postage-stamp border with perforation bites and a UK-style "1ST" |
| Rounded | thin border, soft rounded picture corners |
| Border | plain border |
| **Half** | half-frame camera mode: each exposure is a portrait half (A, B, A, B…), sides blanked, edge print `12A`/`12B`, yellow guide lines while shooting, roll counts double. The phone app joins each A+B into one print |
| None | date only (if on) |

Colours (`recipes/colors.json`): WHITE, BLACK, CREAM, BLUSH, SAGE, SKY, LAVENDER, BUTTER,
CORAL, MUSTARD, FOREST, NAVY, BURGUNDY. "DEFAULT" = the design's own (film/cinema black,
others white). Text switches to black/white automatically to stay readable.

**How colours work:** the frame is painted into raw sensor data, *before* Canon's
white balance + colour processing. `tools/colors.py` works out which raw values come
out as each colour. Out of the box that uses a generic Canon-like estimate; for exact
colours, calibrate once per white-balance setting you use:

1. Camera: load `CALTEST.LUA`, set its parameter to the white balance (e.g. Daylight), run, take one photo.
2. Mac: `python3 tools/colors.py calibrate IMG_xxxx.JPG --wb 1` → then `tools/sdcard.sh update`.

With **Auto** white balance the camera changes its processing per scene, so colours
can drift a little shot to shot; black and white never drift.

### First thing to do when the camera arrives: the bar test

Load `RAWTEST.LUA`, run it, take one photo, look at it on a computer.
White bar top + black bar bottom = in-camera border/date works → turn param 4 on
(useful for the gift camera, which has no phone app). No bars = keep frames in the app.

## Tested on the real A590 (fw 1.01B, CHDK 1.6.1-6355)

- ✅ Raw-hook painting reaches the JPEG: white level → 255,255,255 and black level → 0,0,0,
  no tint. Raw 3336x2480, JPEG area at 24,21 size 3264x2448, white=1023, black=31, 10-bit.
- ⚠️ Must be in a **shooting mode (P)** when the script starts. In playback `get_raw_support()` is false.

## Not verified on real hardware yet

- `set_prop` for flash / WB / My Colors actually sticking on the A590 (CHDK propset 2
  indexes taken from CHDK source). If something doesn't change, set it by hand.
- Text drawn outside ALT mode may flicker or get covered by Canon's screen.

## Preview the in-camera frame on the Mac

Runs the real camera code (`CMFRAME.LUA`) in a Lua VM, draws it on any photo:

```sh
npm install                      # once
python3 tools/preview_frame.py some.jpg --style film --frame 12 --label "CANONMOD GOLDEN" --date "26 11 25"
python3 tools/preview_frame.py some.jpg --style instax --caption "JUST MARRIED!" --date "25.11.26"
python3 tools/preview_frame.py some.jpg --style stamp --colour SKY
python3 tools/preview_frame.py some.jpg --sheet          # every frame + some colours
```

Note: the frame is painted *over* the photo (it doesn't shrink it), so the film
style covers ~14% at the top and bottom. Leave a little headroom when framing.

## Recipes

24 recipes in `recipes/recipes.json`, grouped Warm / Vivid / Muted / Cool / Black & White.

- 5 hand-made (Golden Hour, Party Disposable, Moody Green, Classic B&W, Expired Film).
- 19 converted from **[Fuji X Weekly](https://fujixweekly.com/fujifilm-x-trans-iii-recipes/)**'s
  X-Trans III recipes by Ritchie Roesch (settings in `recipes/sources/`), renamed with our
  own names (e.g. *Golden Portrait* ← Portra 400, *Night Tram* ← CineStill 800T,
  *Pastel Wedding* ← Pro 400H). Each keeps an `inspired_by` link. Go support the site.

`python3 tools/import_recipes.py` converts them: Fuji highlight/shadow → A590 Custom Color
contrast, colour → saturation, WB shift → red/blue, film simulation → base look; the phone
app gets matching film-engine settings (warmth, fade, split tone, grain, halation).
It's an approximation — the A590 has no film simulations — tune by eye.

Each recipe has two halves:

- **camera**: EV, flash, white balance, My Colors and the 7 Custom Color sliders
  (contrast, saturation, sharpness, red, green, blue, skin; −2..+2) are set
  automatically by the script.
- **film**: the look the app adds. All values are 0–1 unless noted:
  `fade`, `contrast` (−1..1), `warmth` (−1..1), `tint` (−1..1, + = magenta),
  `saturation` (0 = B&W, 1 = unchanged), `shadowTint`/`highlightTint` RGB + `split`,
  `halation`, `grain`, `vignette`, `leak` (`none|left|right|top|corner`), `bw`.

Plus `frame` (`none|thin-white|polaroid|black-film|rounded|cinema`) and `date`.

## Half frame — joined IN THE CAMERA

Like an Olympus Pen: two portrait pictures on one 35mm frame, finished on the card.

1. Film screen → ▲ ▼ to **HALF FRAME** → shoot.
2. **A:** the screen blacks out the right half — frame your shot in the left window.
   **B:** the left half goes black — frame the second shot in the right window.
3. After B the camera shows **"HALF FRAME — joining A + B…"**, then **"developing the print…"**
   (expect ~20–40 s; the A590 is slow at writing 10 MB RAW files). Hold the camera still.
4. Result: **one JPEG** with both pictures on a film strip (sprocket holes, `12A`/`12B`
   edge print, date on B's side, sticker on A's side). Preview: `previews/half_print_incamera.jpg`.

How it works (all CHDK, no phone): each exposure paints the other half black in the raw
hook and is saved as RAW (`set_raw`). After B, `raw_merge` (SUM) adds the two RAW files —
black + picture = picture, CHDK subtracts the extra black level — and `set_raw_develop`
plus one more (flash-off) shot sends the sum through Canon's own JPEG engine. The RAW
files are deleted afterwards. An A still waiting for its B survives power-off
(`CHDK/DATA/CMHALFA.TXT`). Needs ~60 MB free while joining.

- MORE → **HALF PRINT: IN CAMERA / PHONE APP**. With PHONE APP (or if joining fails) the
  app joins A's left half + B's right half the same way. With ROLL.CSV the app shows the
  camera's print (`P` row) and hides its A and B.

## Wedding looks: Receipt, Photo Strip and Viewfinder

Three finished **looks** on their own shelf tab, **WED** (ZOOM to it, ◀ ▶ to pick). A look is
a recipe like any film, but **locked** like CineStill 800T: its frame, colour and camera
settings are fixed, and MORE offers only QUIT (so no frame colour, sticker,
half frame or double exposure). The film screen draws the look's frame style instead of a
canister. Guests choose one thing; nothing combines behind their back.

How it fits together (top down, one source of truth each):

| Layer | Where | What it holds |
|---|---|---|
| Shelf | `recipes/recipes.json` → `tools/looks.py` | every film / look; a look names `"base": "party"` and overrides only what differs (`camera.mycolors`, `film` tone); `locked`, `frame`, `icon` |
| Built | `tools/build_recipes.py`, `tools/build_curves.py` | both read the shelf through `looks.load_recipes()` (base resolved): `CMRECIPE.LUA`, `app/recipes.json`, one tone curve per entry |
| Frame art | `tools/wedding_frames.py` → `DATA/FRM/` | drawing only: smooth `*.OVL`, pixel `*.STK` fallbacks with the slot geometry (`S n x1 y1 x2 y2`) |
| Camera | `CMFRAME.LUA` (`ART2`, `pickable`), `CANONMOD.LUA` | a locked recipe fixes the frame; a frame with two slots (`ART2`) shoots A + B; `pickable()` = what ▲ ▼ offers |

The looks (all on Party Disposable's direct flash, exposure and ISO):

- **Receipt**: a cream till receipt on black with **two photos stacked** (4:3 each),
  written as a late-night reception bill: TAX INVOICE,
  "billed to: <names> (too late now)", DATE / TILL: 01, a typewriter item list between
  dotted rules (1 SENSIBLE BEDTIME, 2 ANOTHER ROUND, 4 HOURS PAST CURFEW), rounded slots,
  "*** KEEP RECEIPT FOR ALIBI ***" and a barcode captioned `<ddmmyy>-<initials>-01`
  (`--tagline` replaces the billed-to line). Both dates are the date the photo is taken.
  Shot A fills the top slot, shot B the bottom one (the screen blacks out the rest and
  says "slot 1 of 2" / "slot 2 of 2"). With the module, B pastes A's slot from A's RAW
  inside the raw hook (no extra shot), then paints the receipt and the shot's date on the
  DATE line and in the caption (six number patches each, `RD/RD*` and `RD/RC*`); with the
  stock module the two RAWs are added up and developed, like HALF FRAME. The roll counts
  each slot. Party Disposable's colour.
- **Photo Strip**: an off-white photo-booth strip with **two photos stacked**, deep,
  contrasty black and white like a flash photobooth: the recipe overrides Party's colour
  with Canon B/W (My Colors) and its own strong tone curve (crushed blacks), built like
  every film's curve. Film-edge marks down the sides (→ 13, 13 A … / FILM NEGATIVE), the
  names in small print along the edge and "The Wedding" in a flourished script (Zapfino)
  at the bottom. Shot A / shot B exactly like Receipt; no date on the strip.
- **Viewfinder**: one photo in a dark phone-style viewfinder: thin thirds grid, small
  edge print with the names, FILM FRAME 400 down the sides, a mode bar with WEDDING
  picked, a thin shutter ring, LED date. Party Disposable's colour.

To add a look: one entry in `recipes.json` with `base`, `locked`, `frame`, `icon`
(and only the settings that differ), then `python3 tools/build_recipes.py` and
`tools/build_curves.py`.

Frame art:

```sh
python3 tools/wedding_frames.py --names "ANA & JO" [--photo IMG.JPG]   # -> DATA/FRM/*.OVL, RD/, *.STK + previews/frames/
tools/sdcard.sh update "/Volumes/NO NAME"                               # copies DATA/FRM/ to the card
```

Names: 12 characters fit the pixel fallback. The files stay out of git (personal).
Colours come from the estimated camera model (like the frame colours), so the cream can
shift a little with the film and white balance. The `.STK` files carry the geometry the
camera reads as `S n x1 y1 x2 y2` lines (16-px cells): window, slots, fallback date line.

## Stickers (SVG/PNG → in-camera)

Put art in `stickers/` (`.svg`, or `.png` — a PNG on plain white gets its white background
cut out), then `tools/sdcard.sh update` (it runs `python3 tools/stickers.py`). Set:
blob, burst, comet, daisy, heart, rings, smiley, sparkles, star, swirl, weights. Preview: `previews/stickers_sheet.png`.

- SVG is rendered by headless Chrome, scaled to 64 px tall, each pixel drawn as a 4×4
  block (~10% of the photo height), stuck on the picture's bottom-left corner.
- Colours snap to `recipes/colors.json` (an SVG uses exactly the colours it names).
  Bold shapes + black outlines work best; avoid thin lines and gradients.
- Try one on a photo: `python3 tools/preview_frame.py photo.jpg --style instax --colour BLUSH --sticker HEART`

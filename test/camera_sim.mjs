// Runs the REAL CANONMOD.LUA in a Lua VM with a fake CHDK camera, and drives it
// through a scripted user session with physical button presses. Catches runtime
// errors and flow bugs that a syntax check can't.
//
//   node test/camera_sim.mjs            (exit code 0 = all checks passed)
import fengari from 'fengari';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const { lua, lauxlib, lualib, to_luastring } = fengari;
const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const read = (p) => readFileSync(here(p), 'utf8');

// ---------------------------------------------------------------- the user's session
// Film screen visits: keys clicked in order ([] = let the countdown run out).
const filmVisits = [
  [],
  // next film, ZOOM -> next group, frame down x1 (Instax: the film strip is skipped), MENU -> MORE:
  // colour right x3 (CREAM), down, sticker right (the first sticker, STICKER1), down, SET (date off), MENU back, SET shoot
  ['right', 'zoom_in', 'down', 'menu', 'right', 'right', 'right', 'down', 'right', 'down', 'set', 'menu', 'set'],
  // MORE: down x4 to HALF FRAME, SET (yes), MENU back, SET shoot
  ['menu', 'down', 'down', 'down', 'down', 'set', 'menu', 'set'],
  ['menu', 'up', 'set'],                // MENU -> MORE, up (wraps to QUIT), SET
];
// Shooting sessions: physical actions while shooting.
//   shoot   = full press of the shutter
//   dropalt = something knocks the camera out of ALT mode (e.g. PRINT)
//   menu    = press MENU (must open the film screen, never Canon's menu)
//   playback = user slides the mode switch to playback, then back to camera
const shootVisits = [
  ['shoot', 'dropalt', 'shoot', 'playback', 'shoot', 'menu'],
  ['shoot', 'shoot', 'menu'],           // 2 shots -> roll count is ODD (5) when half frame starts
  ['shoot', 'shoot', 'shoot', 'menu'],  // three half-frame exposures: must still be A, B, A
];
// CM_CINE=1: the CineStill film locks its look. From the boot film (party) go right
// to CineStill, try to change the frame (down x2) and the MORE options (right on the
// first row), shoot twice, then quit (MORE has only NEW ROLL + QUIT: up wraps to QUIT).
const CINE = process.env.CM_CINE === '1';
if (CINE) {
  const steps = JSON.parse(readFileSync(here('../app/recipes.json'), 'utf8')).recipes.map((r) => r.id);
  const n = steps.indexOf('cinestill') - steps.indexOf('party');
  filmVisits.splice(0, filmVisits.length, [], [...Array(n).fill('right'), 'down', 'down', 'menu', 'right', 'right', 'menu', 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ['menu'], ['shoot', 'shoot', 'menu']);
}

// CM_FRAMEFILM=1: a frame picked with up/down is for that film only. Boot film, down
// (a frame of the guest's own), shoot; then down again, RIGHT to the next film, shoot:
// that shot must have the next film's OWN frame, not the one picked for the film before.
const FRAMEFILM = process.env.CM_FRAMEFILM === '1';
if (FRAMEFILM) {
  filmVisits.splice(0, filmVisits.length, [], ['down', 'set'], ['down', 'right', 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ['menu'], ['shoot', 'menu'], ['shoot', 'menu']);
}

// CM_RECEIPT=1: the Receipt look (two shots stacked on one receipt), a locked look on the
// WED shelf: ZOOM back twice from the boot film (VIVID -> WARM -> wraps to WED), SET; shoot A
// and B; then quit. CM_RECEIPT=strip: the Photo Strip look (one more RIGHT), deep B/W.
// CM_RECEIPT=viewfinder: the Viewfinder look (two RIGHTs), one photo per press.
// Every run first turns DOUBLE EXPOSURE ON in MORE: the wedding frames must lock it off.
// Run with and without CM_PASTE=1 (module paste vs. RAW join + develop).
const RECEIPT = ['1', 'strip', 'viewfinder'].includes(process.env.CM_RECEIPT);
const STRIP = process.env.CM_RECEIPT === 'strip';
const VIEWF = process.env.CM_RECEIPT === 'viewfinder';
// CM_NEUTRAL=1: a card made with tools/sdcard.sh NEUTRAL=1 (no Wedding looks, no boot
// picture), with the Boot screen parameter ON: no WED tab, and no boot screen.
const NEUTRAL = process.env.CM_NEUTRAL === '1';
let recipeLua = read('../sdcard/CHDK/LUALIB/CMRECIPE.LUA');
if (NEUTRAL) {
  const { execFileSync } = await import('node:child_process');
  const { mkdtempSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const out = mkdtempSync(tmpdir() + '/cm-neutral-') + '/CMRECIPE.LUA';
  execFileSync('python3', [here('../tools/build_recipes.py'), '--neutral', out], { stdio: 'ignore' });
  recipeLua = readFileSync(out, 'utf8');
}

let frmDir = null;
if (RECEIPT) {
  const { execFileSync } = await import('node:child_process');
  const { mkdtempSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  frmDir = mkdtempSync(tmpdir() + '/cm-frm-');
  execFileSync('python3', [here('../tools/wedding_frames.py'), '--out', frmDir, '--no-preview'], { stdio: 'ignore' });
  const dblOn = ['menu', 'down', 'down', 'down', 'down', 'down', 'right', 'menu'];   // MORE > DOUBLE EXPOSURE: ON
  const pick = ['zoom_out', 'zoom_out', ...(STRIP ? ['right'] : VIEWF ? ['right', 'right'] : [])];
  filmVisits.splice(0, filmVisits.length, [], [...dblOn, ...pick, 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ['menu'], ['shoot', 'shoot', 'menu']);
}

// CM_PRESS=1: one normal press always takes the picture. The guest's finger goes through
// half-press first (as on the real button) and lets go while the camera is still busy.
//   tap = half, then full, then let go    half = half-press only, let go (no photo)
// Films: an auto-flash one in the sun, the same in the dark, one with no focus lock, and
// the forced-flash boot film (party) in the sun: always waits for its flash.
const PRESS = process.env.CM_PRESS === '1';
if (PRESS) {
  filmVisits.splice(0, filmVisits.length, [], ['right', 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ['sun', 'tap', 'menu'],
    ['sun', 'tap', 'half', 'dark', 'tap', 'noflash', 'tap', 'nofocus', 'tap', 'half', 'menu']);
}

// CM_FLASH=1: FLASH STRENGTH in MORE (6 rows down). One shot on AUTO, LOW, MEDIUM, HIGH, one on
// the locked CineStill look (stays AUTO), then quit. CM_FLASH=saved: HIGH was saved by an
// earlier session: it is used again, and LEFT x3 brings it back to AUTO.
const FLASH = process.env.CM_FLASH === '1' || process.env.CM_FLASH === 'saved';
const FSAVED = process.env.CM_FLASH === 'saved';
if (FLASH) {
  const steps = JSON.parse(readFileSync(here('../app/recipes.json'), 'utf8')).recipes.map((r) => r.id);
  const toCine = Array(steps.indexOf('cinestill') - steps.indexOf('party')).fill('right');
  const row = ['menu', ...Array(6).fill('down')];
  const level = (...k) => [...row, ...k, 'menu', 'set'];
  if (FSAVED) filmVisits.splice(0, filmVisits.length, [], level('left', 'left', 'left'), ['menu', 'up', 'set']);
  else filmVisits.splice(0, filmVisits.length, [], level('right'), level('right'), level('set'), [...toCine, 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ...Array(FSAVED ? 2 : 5).fill(0).map(() => ['shoot', 'menu']));
}

// CM_STAMP=1: the STAMP frame. DOWN x3 from the film's own frame (film strip skipped:
// INSTAX, CINEMA, STAMP), SET; shoot twice; quit. With CM_PASTE=1 (the CanonMod module) the
// stamp is one smooth *TINT* overlay per shot; without it, the Lua rectangle stamp.
// CM_STAMP=rounded: the ROUNDED frame instead (DOWN x4), the same tinted path.
const STAMP = process.env.CM_STAMP === '1' || process.env.CM_STAMP === 'rounded';
const TSTYLE = process.env.CM_STAMP === 'rounded' ? 'rounded' : 'stamp';
if (STAMP) {
  const { execFileSync } = await import('node:child_process');
  const { mkdtempSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  frmDir = mkdtempSync(tmpdir() + '/cm-frm-');
  execFileSync('python3', [here('../tools/frame_overlays.py'), '--out', frmDir], { stdio: 'ignore' });
  filmVisits.splice(0, filmVisits.length, [], [...Array(TSTYLE === 'rounded' ? 4 : 3).fill('down'), 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ['menu'], ['shoot', 'shoot', 'menu']);
}

// CM_DOUBLE=1: double exposure. Turn DOUBLE EXPOSURE on in MORE (5 rows down), shoot twice
// (with a playback visit in between) -> ONE blended photo; shoot a third shot 1 and
// switch the option off again (the waiting shot is dropped); then one normal shot.
const DOUBLE_CINE = process.env.CM_DOUBLE === 'cine';   // double exposure ON, then switch to CineStill: must be ignored
const DOUBLE = process.env.CM_DOUBLE === '1' || DOUBLE_CINE || process.env.CM_DOUBLE === 'fail';
if (DOUBLE_CINE) {
  const steps = JSON.parse(readFileSync(here('../app/recipes.json'), 'utf8')).recipes.map((r) => r.id);
  const n = steps.indexOf('cinestill') - steps.indexOf('party');
  filmVisits.splice(0, filmVisits.length, [], ['menu', 'down', 'down', 'down', 'down', 'down', 'right', 'menu', ...Array(n).fill('right'), 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ['menu'], ['shoot', 'shoot', 'menu']);
} else if (process.env.CM_DOUBLE === 'fail') {
  const toggle = ['menu', 'down', 'down', 'down', 'down', 'down', 'right', 'menu'];
  filmVisits.splice(0, filmVisits.length, [], [...toggle, 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ['menu'], ['shoot', 'shoot', 'menu']);
} else if (DOUBLE) {
  const toggle = ['menu', 'down', 'down', 'down', 'down', 'down', 'right', 'menu'];
  filmVisits.splice(0, filmVisits.length, [], [...toggle, 'set'], [...toggle, 'set'], ['menu', 'up', 'set']);
  shootVisits.splice(0, shootVisits.length, ['menu'], ['shoot', 'playback', 'shoot', 'shoot', 'menu'], ['shoot', 'menu']);
}

// ---------------------------------------------------------------- fake camera state
const files = { 'A/CHDK/DATA/CMCLOCK.TXT': '2026 12 12 14 30 0\n' };   // time saved earlier
// CM_SAVED=1: a card used before (state file from an older build, no names file yet)
const SAVED = process.env.CM_SAVED === '1';
// CM_STKFAIL=1 (with CM_PASTE=1): the module cannot paint stickers (low memory on the camera)
const STKFAIL = process.env.CM_STKFAIL === '1';
// the walk below picks the FIRST sticker in the list (DATA/STK/INDEX.TXT, A-Z)
const STICKER1 = readFileSync(here('../sdcard/CHDK/DATA/STK/INDEX.TXT'), 'utf8').split(/\r?\n/)[0].trim();
if (FSAVED) files['A/CHDK/DATA/CANONMOD.TXT'] = '1\n1\n0\n1\n0\n0\n0\n1\n0\n0\n1\n0\n3\n';
if (SAVED) files['A/CHDK/DATA/CANONMOD.TXT'] = '3\n5\n4\n1\n0\n2\n1\n0\n0\n0\n1\n0\n';
let clock = { Y: 1980, M: 1, D: 1, h: 0, m: 0, s: 0 };                   // flat clock battery
let setClockArgs = null, hidDuringClock = false;
// fake card folder for RAW files + CHDK raw merge / develop
const DIR = 'A/DCIM/125CANON';
const jpgs = new Set();               // JPEGs on the card (listed too, so the mod can find / delete them)
const card = new Set();               // file names in DIR (RAW files only; JPEGs aren't listed here)
let rawOn = 0, mergeFiles = [], mergeOpen = false, developPath = null, developShots = 0;
const flashHistory = [];
let light = 'dark', finger = [];      // CM_PRESS: metered light; how the finger moves, one step per sleep
const log = [];
let alt = true, exp = 4;
let clicks = [], lastKey = 'no_key';
let phys = new Set();                 // physically held buttons
let physSeen = false;                 // script has looked at the held button
let plan = null;                      // current shooting plan
const virt = new Set();               // buttons pressed by the script (press/release)
let hookArmed = false, hookReady = false, rectsThisShot = 0, colourRects = 0;
let enterAltCalls = 0, idle = 0;
// CM_BOOT=camera: switched on in CAMERA mode with the clock lost (Canon's date question is open)
const BOOT_CAMERA = process.env.CM_BOOT === 'camera';
let mode = BOOT_CAMERA, playbackSleeps = 40;     // default: the camera is SWITCHED ON IN PLAYBACK
let autoSkips = 0;
let flashCharge = 20, flashChecks = [];   // after playback the flash needs ~20 polls to charge
let setRecordCalls = 0, recipeApplied = 0, stepAsideCalls = 0;
const propsSet = {};

function nextShootAction() {
  if (!plan || phys.size) return;
  const a = plan.shift();
  if (a === 'shoot') { phys = new Set(['shoot_half', 'shoot_full']); log.push('user presses shutter'); }
  else if (a === 'tap' || a === 'half') {
    // seen first at half-press; the full press comes 60 ms later and lasts 100 ms
    phys = new Set(['shoot_half']); log.push(`user ${a === 'tap' ? 'taps the shutter' : 'half-presses and lets go'} (${light})`);
    finger = a === 'tap' ? [{ at: tick + 60, down: ['shoot_half', 'shoot_full'] }, { at: tick + 160, down: [] }] : [{ at: tick + 160, down: [] }];
  }
  else if (['sun', 'dark', 'noflash', 'nofocus'].includes(a)) { light = a; flashCharge = a === 'dark' ? 20 : 0; nextShootAction(); }
  else if (a === 'dropalt') { alt = false; log.push('camera drops out of ALT mode'); nextShootAction(); }
  else if (a === 'menu') { phys = new Set(['menu']); log.push('user presses MENU while shooting'); }
  else if (a === 'playback') { mode = false; playbackSleeps = 40; log.push('user slides to PLAYBACK'); }
}

const L = lauxlib.luaL_newstate();
lualib.luaL_openlibs(L);
const fn = (name, f) => { lua.lua_pushjsfunction(L, f); lua.lua_setglobal(L, to_luastring(name)); };
const str = (i) => (lua.lua_isstring(L, i) ? lua.lua_tojsstring(L, i) : null);
const num = (i) => lua.lua_tonumber(L, i);
const ret = (v) => {
  if (typeof v === 'boolean') lua.lua_pushboolean(L, v);
  else if (typeof v === 'number') lua.lua_pushinteger(L, Math.trunc(v));
  else if (typeof v === 'string') lua.lua_pushstring(L, to_luastring(v));
  else lua.lua_pushnil(L);
  return 1;
};
const bail = (msg) => { lua.lua_pushstring(L, to_luastring(msg)); return lua.lua_error(L); };

for (const n of ['draw_rect', 'draw_rect_filled', 'draw_ellipse_filled', 'draw_line', 'draw_pixel', 'draw_clear', 'cls', 'play_sound', 'set_ev', 'set_zoom_rel', 'set_draw_title_line']) fn(n, () => 0);
// text the guest can read: only the double-exposure prompts are logged (see CM_DOUBLE=1)
fn('draw_string', () => { const t = str(3); if (t && /^(DOUBLE|BLEND|shoot again|RECEIPT|PHOTO STRIP|slot [12] of 2)/.test(t.trim())) log.push('screen: ' + t.trim()); return 0; });
fn('set_prop', () => {
  propsSet[num(1)] = num(2);
  if (num(1) === 184) { recipeApplied += 1; log.push('recipe applied'); }
  if (num(1) === 143) flashHistory.push(num(2));
  return 0;
});
fn('get_raw', () => ret(rawOn));
const config = { 1036: 1, 2001: 1 };   // dng_raw: the real card has DNG switched on; CHDK display on
const osdAtFilm = [];
const dngHistory = [];
fn('get_config_value', () => ret(config[num(1)] ?? 0));
fn('set_config_value', () => { config[num(1)] = num(2); if (num(1) === 1036) dngHistory.push(num(2)); return 0; });
fn('set_raw', () => { rawOn = num(1) ? 1 : 0; return 0; });
fn('get_image_dir', () => ret(DIR));
// CM_LATEJPG=1: like the real A590, a shot's JPEG shows up in the folder listing only a
// little later (the camera test logged "path unknown" because it wasn't listed yet)
const LATE_JPG = process.env.CM_LATEJPG === '1';
let lateJpg = null, lateLists = 0;
fn('__listdir', () => {
  if (lateJpg && ++lateLists > 2) { jpgs.add(lateJpg); lateJpg = null; }
  return ret(lua.lua_tojsstring(L, 1) === DIR ? [...card, ...jpgs].join(',') : '');
});
fn('__rm', () => { const p = str(1); card.delete(p.split('/').pop()); jpgs.delete(p.split('/').pop()); log.push('deleted ' + p.split('/').pop()); return 0; });
fn('raw_merge_start', () => { mergeOpen = num(1) === 0 || num(1) === 1; mergeFiles = []; return ret(mergeOpen); });
// CM_PASTE=1: the CanonMod build of _rawop.flt (tools/chdk) is on the card
const PASTE = process.env.CM_PASTE === '1';
const pastes = [];
const scales = [];
const blends = [];
const DOUBLE_FAIL = process.env.CM_DOUBLE === 'fail' && PASTE;   // the module's blend fails
fn('raw_merge_add_file', () => {
  const p = str(1);
  if (!mergeOpen) return ret(false);                         // CHDK stand-in before raw_merge_start
  if (p.startsWith('*OVERADD*')) {                             // LED date digits added as light: CanonMod module only
    if (!PASTE) return ret(false);
    if (p === '*OVERADD*?') return ret(true);
    const parts = p.slice(9).split('|');
    const nums = parts.slice(2).map(Number);
    const ok = hookReady && parts.length === 14 && nums.every(Number.isInteger) && nums[0] % 2 === 0 && nums[1] % 2 === 0 &&
      existsSync(here('../sdcard/CHDK/' + parts[1].replace('A/CHDK/', '')));
    log.push(`led ${parts[1].split('/').pop()}${ok ? '' : ' FAILED'}`);
    return ret(ok);
  }
  if (p.startsWith('*OVERLAY*')) {                             // CineStill strip / wedding art: CanonMod module only, inside the hook
    if (!PASTE) return ret(false);
    if (p === '*OVERLAY*?') return ret(true);
    const parts = p.slice(9).split('|');                      // '', path, jl, jt, 8 cfa numbers, black, white
    const nums = parts.slice(2).map(Number);
    const onCard = frmDir && parts[1].startsWith('A/CHDK/DATA/FRM/') ? frmDir + '/' + parts[1].slice(16)
      : here('../sdcard/CHDK/' + parts[1].replace('A/CHDK/', ''));
    const ok = hookReady && parts.length === 14 && nums.every(Number.isInteger) && nums[0] % 2 === 0 && nums[1] % 2 === 0 &&
      existsSync(onCard) && !(STKFAIL && parts[1].includes('/DATA/STK/'));
    log.push(`overlay ${parts[1].split('/').pop()}${ok ? '' : ' FAILED'}`);
    return ret(ok);
  }
  if (p.startsWith('*TINT*')) {                                // tinted template (smooth stamp): CanonMod module only
    if (!PASTE) return ret(false);
    if (p === '*TINT*?') return ret(true);
    const parts = p.slice(6).split('|');                      // '', path, jl, jt, 8 cfa, black, white, 9 tint values
    const nums = parts.slice(2).map(Number);
    const onCard = frmDir && parts[1].startsWith('A/CHDK/DATA/FRM/') ? frmDir + '/' + parts[1].slice(16)
      : here('../sdcard/CHDK/' + parts[1].replace('A/CHDK/', ''));
    const ok = hookReady && parts.length === 23 && nums.every(Number.isInteger) && nums[0] % 2 === 0 && nums[1] % 2 === 0 &&
      nums.slice(12).every((v) => v >= 0 && v <= 1000) && existsSync(onCard);
    log.push(`tint ${parts[1].split('/').pop()} ${nums.slice(12).join(',')}${ok ? '' : ' FAILED'}`);
    return ret(ok);
  }
  if (p.startsWith('*SCREEN*')) {                              // boot picture: CanonMod module only
    if (!PASTE) return ret(false);
    if (p !== '*SCREEN*?') log.push('boot picture drawn: ' + p.slice(9));
    return ret(true);
  }
  if (p.startsWith('*BLEND*')) {                               // double exposure: CanonMod module only, inside the hook
    if (!PASTE) return ret(false);
    if (p === '*BLEND*?') return ret(mergeOpen);
    const [, path, mode] = p.slice(7).split('|');
    const name = path.split('/').pop();
    const ok = !DOUBLE_FAIL && mergeOpen && hookReady && card.has(name) && (mode === '0' || mode === '1');
    blends.push({ name, mode: +mode, ok, inHook: hookReady, into: exp + 1 });
    log.push(`blended ${name} mode ${mode} into shot ${exp + 1}${ok ? '' : ' FAILED'}`);
    return ret(ok);
  }
  if (p.startsWith('*SCALE*')) {                               // shrink into a slot (PHOTO STRIP): CanonMod module only
    if (!PASTE) return ret(false);
    if (p === '*SCALE*?') return ret(mergeOpen);
    const [, path, ...nums] = p.slice(7).split('|');
    const v = nums.map(Number);
    const name = path === '-' ? '-' : path.split('/').pop();
    const ok = mergeOpen && hookReady && (name === '-' || card.has(name)) && v.length === 8 &&
      v.every((n) => Number.isInteger(n) && n % 2 === 0) && v[6] >= v[2] && v[7] >= v[3];
    scales.push({ name, d: v.slice(0, 4), s: v.slice(4), ok });
    log.push(`scaled ${name} into ${v.slice(0, 4).join(',')}${ok ? '' : ' FAILED'}`);
    return ret(ok);
  }
  if (p.startsWith('*PASTE*')) {
    if (!PASTE) return ret(false);                         // stock module: no such file
    if (p === '*PASTE*?') return ret(mergeOpen);              // like CHDK: module only loaded inside start..end
    const [, path, x, y, w, h] = p.slice(7).split('|');
    const name = path.split('/').pop();
    const ok = mergeOpen && hookReady && card.has(name) && +x % 8 === 0 && +w % 8 === 0;
    pastes.push({ name, x: +x, y: +y, w: +w, h: +h, ok, inHook: hookReady });
    log.push(`pasted ${name} x=${x} w=${w} into shot ${exp + 1}${ok ? '' : ' FAILED'}`);
    return ret(ok);
  }
  const ok = card.has(p.split('/').pop()); if (ok) mergeFiles.push(p.split('/').pop()); return ret(ok);
});
fn('raw_merge_end', () => {
  if (mergeOpen && mergeFiles.length) { const last = mergeFiles[mergeFiles.length - 1]; const out = 'SND_' + last.slice(4); card.add(out); log.push(`merged ${mergeFiles.join(' + ')} -> ${out}`); }
  mergeOpen = false; return 0;
});
let isoMode = null;
fn('set_iso_mode', () => { isoMode = num(1); log.push('iso mode ' + isoMode); return 0; });
fn('set_raw_develop', () => { developPath = str(1); log.push('develop armed: ' + developPath.split('/').pop()); return 0; });
// 262 = the metered shutter speed (APEX, 96 per stop): 1/500 s in the sun, 1/60 s when it wants flash
const flashShots = [];                 // CM_FLASH: [flash mode, adjust mode, manual output] at each shot
const CAM_ADJ = 0, CAM_OUT = 1;        // the camera's own settings before the mod
fn('get_prop', () => ret(num(1) === 121 ? (propsSet[121] ?? CAM_ADJ) : num(1) === 141 ? (propsSet[141] ?? CAM_OUT) : num(1) === 262 ? (light === 'sun' ? 861 : 567) : 1));
// like the A590 (tested over USB): only reports ready while half-pressed
fn('get_flash_ready', () => ret(!virt.has('shoot_half') || (PRESS && light !== 'dark' && propsSet[143] === 0) ? 0 : flashCharge > 0 ? (flashCharge--, 0) : 1));
fn('print', () => { const t = str(1); log.push(t.startsWith('half label') || t.startsWith('date stamp') ? t : 'print: ' + t); return 0; });
let tick = 0;
let gap = 0;                          // a human needs a moment between presses
fn('sleep', () => {
  tick += num(1) || 0;                          // time passes
  if (PRESS && finger.length) {
    physSeen = false;
    while (finger.length && tick >= finger[0].at) phys = new Set(finger.shift().down);
    if (!finger.length) gap = 25;
  }
  if (physSeen) { phys.clear(); physSeen = false; gap = 25; }   // the user lets go
  if (!mode) {                                  // in playback: user slides back after a while
    if (--playbackSleeps <= 0) { mode = true; flashCharge = 20; gap = 25; log.push('user slides to CAMERA'); }   // then a human pause
    return 0;
  }
  if (gap > 0) gap -= 1;
  else if (plan && !phys.size && !virt.has('shoot_half')) nextShootAction();   // (waits for the shot to finish)
  if (++idle > 200000) return bail('simulation stuck (endless loop?)');
  return 0;
});
fn('get_vbatt', () => ret(2450));
// CHDK curves (film tone): user had curves OFF with some old file before CanonMod
let curveState = 0, curveFile = 'A/CHDK/CURVES/MINE.CVF';
const curveHistory = [];
fn('get_curve_state', () => ret(curveState));
fn('get_curve_file', () => ret(curveFile));
fn('set_curve_state', () => { curveState = num(1); curveHistory.push('state ' + curveState); return 0; });
fn('set_curve_file', () => { curveFile = str(1); curveHistory.push('file ' + curveFile.split('/').pop()); return 0; });
fn('get_tick_count', () => ret(tick += 7));
fn('get_gui_screen_width', () => ret(360));
fn('get_gui_screen_height', () => ret(240));
fn('get_mode', () => ret(mode));
fn('get_raw_support', () => ret(mode));        // no sensor data in playback
fn('set_record', () => { setRecordCalls += 1; return 0; });
fn('get_exp_count', () => ret(exp));
fn('get_alt_mode', () => ret(alt));
fn('enter_alt', () => { alt = true; enterAltCalls += 1; return 0; });
fn('exit_alt', () => {
  alt = false;
  if (!mode) { stepAsideCalls += 1; log.push('mod steps aside for Canon playback'); }
  else if (clock.Y < 2025) { hidDuringClock = true; log.push("mod hides for Canon's date question"); }
  return 0;
});
fn('set_exit_key', () => { log.push('exit key = ' + str(1)); return 0; });
fn('wait_click', () => {
  const t = num(1) || 0;
  if (t === 1) { lastKey = 'no_key'; return 0; }          // settle(): drain only
  lastKey = clicks.length ? clicks.shift() : 'no_key';
  if (lastKey === 'no_key' && ++idle > 200000) return bail('simulation stuck waiting for keys');
  return 0;
});
fn('click', () => {
  const k = str(1);
  if ((k === 'menu' || k === 'set') && clock.Y < 2025 && !alt) { autoSkips += 1; log.push("mod skips Canon's date question (MENU)"); }
  return 0;
});
fn('is_key', () => ret(str(1) === lastKey));
fn('is_pressed', () => {
  const k = str(1);
  const down = phys.has(k);
  if (down) physSeen = true;
  return ret(down);
});
fn('press', () => {
  const k = str(1); virt.add(k);
  if (k === 'shoot_full_only') flashShots.push([propsSet[143], propsSet[121] ?? CAM_ADJ, propsSet[141] ?? CAM_OUT].join());
  if (k === 'shoot_full_only' && hookArmed) hookReady = true;
  return 0;
});
fn('release', () => {
  const k = str(1); virt.delete(k);
  if (k === 'shoot_full_only') {
    exp += 1;
    const tag = developPath ? ` (developed from ${developPath.split('/').pop()})` : '';
    if (developPath) { developShots += 1; developPath = null; }
    if (rawOn) card.add(`CRW_${String(exp).padStart(4, '0')}.${config[1036] ? 'DNG' : 'CRW'}`);
    if (lateJpg) jpgs.add(lateJpg);                          // an older one is written by now
    if (LATE_JPG) { lateJpg = `IMG_${String(exp).padStart(4, '0')}.JPG`; lateLists = 0; }
    else jpgs.add(`IMG_${String(exp).padStart(4, '0')}.JPG`);
    log.push(`shot IMG_${String(exp).padStart(4, '0')}${tag}`); physSeen = true;
  }
  return 0;
});
fn('get_shooting', () => ret(light !== 'nofocus' && virt.has('shoot_half')));
fn('get_time', () => ret(clock[str(1)] ?? 0));
fn('set_clock', () => {
  setClockArgs = [1, 2, 3, 4, 5, 6].map(num);
  if (!alt) hidDuringClock = true;               // the mod was NOT holding the screen/buttons
  const [Y, M, D, h, m, s2] = setClockArgs; clock = { Y, M, D, h, m, s: s2 };
  log.push(`clock restored to ${Y}-${M}-${D} ${h}:${m}`);
  return 0;
});
fn('__rect', () => {
  const v = [1, 2, 3, 4].map(num);
  if (v.some((x) => x % 2)) return bail('odd rect ' + v);
  rectsThisShot += 1; return 0;
});
fn('__rgbg', () => {
  const v = [1, 2, 3, 4, 5, 6, 7].map(num);
  if (v.slice(4).some((x) => x < 31 || x > 1023 || !Number.isInteger(x))) return bail('bad raw colour ' + v);
  rectsThisShot += 1; colourRects += 1; return 0;
});
fn('__hook_set', () => { hookArmed = num(1) > 0; if (!hookArmed) hookReady = false; return 0; });
fn('__hook_ready', () => ret(hookReady));
fn('__hook_continue', () => {
  log.push(`frame painted (${rectsThisShot} rects, ${colourRects} in colour)`);
  rectsThisShot = 0; colourRects = 0; hookReady = false; return 0;
});
fn('__file_read', () => {
  const p = str(1);
  if (p in files) return ret(files[p]);
  if (frmDir && p.startsWith('A/CHDK/DATA/FRM/')) {
    try { return ret(readFileSync(frmDir + '/' + p.slice(16), 'utf8')); } catch { return ret(null); }
  }
  if (p.startsWith('A/CHDK/DATA/STK/')) {
    try { return ret(readFileSync(here('../sdcard/CHDK/DATA/STK/' + p.slice(16)), 'utf8')); } catch { return ret(null); }
  }
  if (p === 'A/CHDK/DATA/DATE/DATE.TXT') {                    // LED date digit metrics (only with the module's files)
    try { return ret(readFileSync(here('../sdcard/CHDK/DATA/DATE/DATE.TXT'), 'utf8')); } catch { return ret(null); }
  }
  return ret(null);
});
fn('__file_write', () => { files[str(1)] = str(2); return 0; });
fn('__film_screen', () => {
  osdAtFilm.push(config[2001]);
  clicks = [...(filmVisits.shift() || ['menu', 'up', 'set'])];
  plan = null; phys.clear();
  log.push('film screen');
  return 0;
});
fn('__shooting', () => {
  if (!(plan && plan.length)) plan = [...(shootVisits.shift() || ['menu'])];   // resume after playback
  log.push('shooting');
  return 0;
});

const prelude = `
${NEUTRAL ? 'a = 1                                       -- Boot screen parameter ON' : ''}
local real_format = string.format
string.format = function(f, ...)            -- CHDK numbers are integers: mimic %d on floats
  local a = {...}
  for i = 1, #a do if type(a[i]) == "number" then a[i] = math.floor(a[i]) end end
  return real_format(f, table.unpack(a))
end
hook_raw = { set = __hook_set, is_ready = __hook_ready, continue = __hook_continue, count = function() return 1 end }
rawop = {
  get_jpeg_left=function() return 24 end, get_jpeg_top=function() return 21 end,
  get_jpeg_width=function() return 3264 end, get_jpeg_height=function() return 2448 end,
  get_white_level=function() return 1023 end, get_black_level=function() return 31 end,
  get_cfa_offsets=function() return { r = { x = 0, y = 1 }, g1 = { x = 0, y = 0 }, b = { x = 1, y = 0 }, g2 = { x = 1, y = 1 } } end,
  fill_rect=function(x,y,w,h,v) __rect(x,y,w,h,v) end,
  fill_rect_rgbg=function(x,y,w,h,r,g,b,g2) __rgbg(x,y,w,h,math.floor(r),math.floor(g),math.floor(b)) end,
}
os.mkdir = function() return true end
os.listdir = function(dir) local t = {} for n in string.gmatch(__listdir(dir), "[^,]+") do t[#t + 1] = n end return t end
os.remove = function(p) __rm(p) return true end
io = { open = function(path, mode)
  if type(path) ~= "string" then error("bad argument #1 to 'open' (string expected, got " .. type(path) .. ")", 2) end
  local data = __file_read(path)
  if mode == "r" and data == nil then return nil end
  if mode == "w" then data = "" end
  data = data or ""
  local pos = 1
  local h = {}
  function h:write(...) for _, v in ipairs({...}) do data = data .. tostring(v) end; __file_write(path, data); return h end
  function h:read(...)
    local out = {}
    for _ in ipairs({...}) do
      local s, e = string.find(data, "%-?%d+", pos)
      if not s then break end
      out[#out + 1] = tonumber(string.sub(data, s, e)); pos = e + 1
    end
    return table.unpack(out)
  end
  function h:lines() return string.gmatch(data, "([^\\r\\n]+)") end
  function h:close() end
  return h
end }
package.preload["cmrecipe"] = function() return (function() ${recipeLua} end)() end
package.preload["cmframe"]  = function()
  local M = (function() ${read('../sdcard/CHDK/LUALIB/CMFRAME.LUA')} end)()
  local real = M.stamp
  M.stamp = function(o)
    if o.style == "half" then print("half label " .. string.format("%d", o.frame_no) .. tostring(o.half_letter)) end
    if o.date then print("date stamp " .. o.date) end
    print(string.format("stamp style=%s sticker=%s paper=%s", o.style, tostring(o.sticker ~= nil), tostring(o.paper ~= nil)))
    return real(o)
  end
  return M
end
package.preload["cmcolor"]  = function() return (function() ${read('../sdcard/CHDK/LUALIB/CMCOLOR.LUA')} end)() end
package.preload["propcase"] = function() return { FLASH_MODE = 143, TV = 262, FLASH_ADJUST_MODE = 121, FLASH_MANUAL_OUTPUT = 141, WB_MODE = 268, MY_COLORS = 184,
  CUSTOM_CONTRAST = 59, CUSTOM_SATURATION = 55, CUSTOM_SHARPNESS = 225, CUSTOM_RED = 177,
  CUSTOM_GREEN = 176, CUSTOM_BLUE = 175, CUSTOM_SKIN_TONE = 178 } end
a, b, c, d, e, f, g, h = 1, 2, 1, 1, 3, 1, 0, 5   -- b: the old Disposable roll (27): must do nothing
-- like CHDK: sleep, wait_click, shoot, press... pause the script (a Lua yield), and Lua 5.1
-- cannot yield inside pcall -> the script stops. Make that an error here too.
do
  local depth = 0
  local real_pcall = pcall
  pcall = function(f, ...)
    depth = depth + 1
    local r = { real_pcall(f, ...) }
    depth = depth - 1
    return table.unpack(r)
  end
  for _, name in ipairs({ "sleep", "wait_click", "shoot", "press", "release", "click" }) do
    local f = rawget(_G, name)
    if f then
      _G[name] = function(...)
        if depth > 0 then error("attempt to yield across metamethod/C-call boundary (" .. name .. " inside pcall)") end
        return f(...)
      end
    end
  end
end
get_meminfo = function() return { free_size = 512 * 1024, free_block_max_size = 300 * 1024 } end
-- report any read of a global that does not exist (a local used before it is declared)
do
  local seen = {}
  setmetatable(_G, { __index = function(_, k)
    if not seen[k] then seen[k] = true; print("undefined global " .. tostring(k)) end
    return nil
  end })
end
`;

// Instrument the two screens so the sim knows where the user is.
let script = read('../sdcard/CHDK/SCRIPTS/CANONMOD.LUA');
for (const [marker, call] of [
  ['film_screen_body = function(auto_secs)\n', '  __film_screen()\n'],
  ['local function shooting_loop()\n', '  __shooting()\n'],
]) {
  if (!script.includes(marker)) throw new Error('marker not found: ' + marker);
  script = script.replace(marker, marker + call);
}

const status = lauxlib.luaL_dostring(L, to_luastring(prelude + script));
const err = status !== 0 ? lua.lua_tojsstring(L, -1) : null;

// ---------------------------------------------------------------- checks
let failed = 0;
if (lateJpg) { jpgs.add(lateJpg); lateJpg = null; }        // CM_LATEJPG: the last JPEG lands after the run
const check = (ok, msg) => { console.log(`${ok ? '✔' : '✖'} ${msg}`); if (!ok) failed += 1; };
console.log(log.map((l) => '   ' + l).join('\n'));
check(!err, 'script ran to the end without a Lua error' + (err ? `: ${err}` : ''));
check(!log.some((l) => /^screen: .*\d+ left/.test(l) || l.includes('NEW ROLL')) && !/@param b Disposable roll/.test(read('../sdcard/CHDK/SCRIPTS/CANONMOD.LUA')),
  'no roll counter: no "N left", no NEW ROLL, no Disposable roll setting');
check(osdAtFilm.length > 0 && osdAtFilm.every((v) => v === 0) && config[2001] === 1,
  `CHDK's own display is off on every film screen (${JSON.stringify(osdAtFilm)}) and back on after (${config[2001]})`);
{
  const OPTIONAL = new Set(['raw_merge_start', 'raw_merge_add_file', 'raw_merge_end']);   // probed CHDK extras
  const undef = log.filter((l) => l.startsWith('print: undefined global ')).map((l) => l.slice(24)).filter((n) => !OPTIONAL.has(n));
  check(undef.length === 0, `no undefined globals read (${undef.join(', ') || 'none'})`);
}
if (SAVED) {
  const nm = files['A/CHDK/DATA/CMNAMES.TXT'] || '';
  check(/^FILM=\S+/m.test(nm), `card used before: starts, and writes the names file (${JSON.stringify(nm)})`);
}
if (FLASH) {
  const levels = (files['A/CHDK/LOGS/CMHALF.LOG'] || '').split('\n').filter((l) => l.startsWith('flash ')).map((l) => (/level=(\S+)/.exec(l) || [])[1]);
  const saved = (files['A/CHDK/DATA/CANONMOD.TXT'] || '').trim().split('\n').pop();
  if (FSAVED) {
    check(flashShots.join(' ') === '1,1,2 1,0,2', `saved HIGH is used after a restart, then back to AUTO (${flashShots.join(' ')})`);
    check(levels.join() === 'HIGH,AUTO' && saved === '0', `log and saved setting agree (${levels.join()}; saved ${saved})`);
  } else {
    check(flashShots.join(' ') === '1,0,1 1,1,0 1,1,1 1,1,2 1,0,2', `AUTO, LOW, MEDIUM, HIGH each reach the camera; CineStill stays AUTO (${flashShots.join(' ')})`);
    check(levels.join() === 'AUTO,LOW,MEDIUM,HIGH,AUTO' && saved === '3', `log and saved setting agree (${levels.join()}; saved ${saved})`);
  }
  check((propsSet[121] ?? CAM_ADJ) === CAM_ADJ && (propsSet[141] ?? CAM_OUT) === CAM_OUT, "QUIT puts the camera's own flash settings back");
  check(log.includes('print: CanonMod stopped.'), 'QUIT works');
  console.log(failed ? `\n${failed} check(s) failed` : '\nall flash-strength checks passed');
  process.exit(failed ? 1 : 0);
}
if (PRESS) {
  const hl = (files['A/CHDK/LOGS/CMHALF.LOG'] || '').split('\n');
  const fl = hl.filter((l) => l.startsWith('flash '));
  const missed = hl.filter((l) => l.startsWith('missed '));
  const taps = log.filter((l) => l.startsWith('user taps')).length, shots = log.filter((l) => l.startsWith('shot ')).length;
  const wait = (l) => +(/wait=(\d+)ms/.exec(l) || [])[1];
  const after = (l) => log.slice(log.indexOf(l) + 1).find((x) => x.startsWith('shot ') || x.startsWith('user '));
  check(taps === 5 && shots === 5, `one press = one photo, in any light (${taps} taps, ${shots} photos)`);
  check(log.filter((l) => l.startsWith('user half-presses')).every((l) => !(after(l) || '').startsWith('shot ')) && missed.length === 2 &&
    missed.some((l) => /let go at half-press .*full=false/.test(l)) && missed.some((l) => l.includes('no focus or exposure')),
    `half-press alone: no photo, and the log says why (${JSON.stringify(missed)})`);
  check(fl[0].includes('film=party level=AUTO ') && /ready=true/.test(fl[0]) && wait(fl[0]) > 0, `forced flash in the sun still waits for its flash (${fl[0]})`);
  check(/ready=not-needed wait=0ms tv=861/.test(fl[1]), `auto flash in the sun: no flash wait at all (${fl[1]})`);
  check(/ready=true/.test(fl[3]) && wait(fl[3]) > 0, `auto flash in the dark: waits until charged (${fl[3]})`);
  check(/ready=false/.test(fl[4]) && wait(fl[4]) >= 8000, `flash never ready: gives up after 8 s and still shoots (${fl[4]})`);
  check(hl.some((l) => l.startsWith('no focus or exposure after 3 s: shooting anyway')), 'no focus lock: a full press shoots anyway');
  check(log.includes('print: CanonMod stopped.'), 'QUIT works');
  console.log(failed ? `\n${failed} check(s) failed` : '\nall one-press checks passed');
  process.exit(failed ? 1 : 0);
}
if (DOUBLE_CINE) {
  const stamps = log.filter((l) => l.startsWith('print: stamp style='));
  check(stamps.length === 2 && stamps.every((l) => l.includes('style=cinestill')), `CineStill (with DOUBLE EXPOSURE on): both presses are normal CineStill photos (${JSON.stringify(stamps)})`);
  check(!log.some((l) => /^screen: (DOUBLE [12]|DOUBLE: |shoot again|BLEND)/.test(l)),
    'CineStill: no "DOUBLE 1 of 2" HUD or prompt');
  check(!log.some((l) => l.startsWith('blended ')) && developShots === 0 && !log.some((l) => l.startsWith('merged ')), 'CineStill: no blend, merge or develop');
  check([...card].length === 0 && rawOn === 0 && log.filter((l) => l.startsWith('shot ')).length === 2, 'CineStill: no RAW saved, two plain photos');
  check(!/\nA\//.test(files['A/CHDK/DATA/CMDOUBLE.TXT'] || ''), 'CineStill: nothing left waiting');
  check(log.includes('print: CanonMod stopped.'), 'QUIT works');
  console.log(failed ? `\n${failed} check(s) failed` : '\nall double-on-CineStill checks passed');
  process.exit(failed ? 1 : 0);
}
if (process.env.CM_DOUBLE === 'fail') {
  check(DOUBLE_FAIL, 'scenario needs CM_PASTE=1');
  const dels = log.filter((l) => l.startsWith('deleted ')).map((l) => l.slice(8));
  check(log.includes('blended CRW_0005.CRW mode 0 into shot 6 FAILED'), 'the module blend failed');
  check(jpgs.has('IMG_0005.JPG') && jpgs.has('IMG_0006.JPG') && !dels.some((d) => d.endsWith('.JPG')), `blend failed: shot 1's JPEG is KEPT (${[...jpgs].join(', ')})`);
  check(dels.join() === 'CRW_0005.CRW', `blend failed: only shot 1's RAW cleaned up (${dels.join(', ')})`);
  const csvF = (files['A/CHDK/LOGS/ROLL.CSV'] || '').trim().split('\n').slice(1).map((l) => l.split(',')[4]);
  check(JSON.stringify(csvF) === JSON.stringify(['', 'D1']) || JSON.stringify(csvF) === JSON.stringify(['D1', '']), `blend failed: both photos have a ROLL.CSV row (${JSON.stringify(csvF)})`);
  check(log.some((l) => l === 'screen: BLEND FAILED') && !(files['A/CHDK/LOGS/CMHALF.LOG'] || '').includes('double: removed'), 'blend failed: guest told, nothing removed');
  check(!/\nA\//.test(files['A/CHDK/DATA/CMDOUBLE.TXT'] || '') && !(files['A/CHDK/DATA/CMDOUBLE.TXT'] || '').includes('JPG='), 'blend failed: nothing left waiting');
  console.log(failed ? `\n${failed} check(s) failed` : '\nall blend-failure checks passed');
  process.exit(failed ? 1 : 0);
}
if (DOUBLE) {
  const hasBlend = PASTE;
  // cross process on doubles: recipes.json grades.doubleExposure.curve is the file the camera loads
  const grade = JSON.parse(read('../recipes/recipes.json')).grades.doubleExposure;
  const partyCurve = 'file ' + read('../sdcard/CHDK/LUALIB/CMRECIPE.LUA').match(/id = "party"[\s\S]*?curve = "(\w+\.CVF)"/)[1];
  const loaded = curveHistory.filter((l) => l.startsWith('file '));
  const lastX = loaded.lastIndexOf('file ' + grade.curve);
  check(read('../sdcard/CHDK/SCRIPTS/CANONMOD.LUA').includes(`local DOUBLE_CURVE = "${grade.curve}"`) &&
    existsSync(here(`../sdcard/CHDK/CURVES/${grade.curve}`)) &&
    lastX >= 0 && loaded.indexOf(partyCurve, lastX) > lastX,
    `doubles get the ${grade.name} curve (${grade.curve}); DOUBLE off -> the film's own again (${loaded.join(', ')})`);
  const shotLines = log.filter((l) => l.startsWith('shot '));
  const frames = log.filter((l) => l.startsWith('frame painted'));
  const framed = frames.filter((l) => !l.startsWith('frame painted (0 rects'));
  check(shotLines.length === (hasBlend ? 4 : 5), `shutter presses: 4 photos taken${hasBlend ? '' : ' + 1 develop shot'} (${shotLines.length})`);
  const sc = log.filter((l) => l.startsWith('screen: '));
  const idx = (t) => log.indexOf('screen: ' + t);
  check(idx('DOUBLE: 1 OF 2') > 0 && log.indexOf('screen: shoot again') > 0, 'after shot 1 the screen says DOUBLE: 1 OF 2 / shoot again');
  check(sc.some((l) => l.startsWith('screen: DOUBLE 1 of 2')) && sc.some((l) => l.startsWith('screen: DOUBLE 2 of 2')), 'the shooting HUD shows DOUBLE 1 of 2, then DOUBLE 2 of 2');
  check(log.some((l) => l === 'shot IMG_0005') && log.indexOf('user slides to PLAYBACK') > log.indexOf('shot IMG_0005') &&
    log.indexOf('user slides to PLAYBACK') < log.indexOf('shot IMG_0006'), 'playback visit between shot 1 and shot 2: the waiting shot 1 survived');
  const csvD = (files['A/CHDK/LOGS/ROLL.CSV'] || '').trim().split('\n').slice(1).map((l) => l.split(','));
  const st = (files['A/CHDK/DATA/CANONMOD.TXT'] || '').split('\n');
  if (hasBlend) {
    check(blends.length === 1 && blends[0].ok && blends[0].inHook && blends[0].name === 'CRW_0005.CRW' && blends[0].mode === 0 && blends[0].into === 6,
      `shot 2 blended shot 1's RAW (lighten) inside the raw hook (${JSON.stringify(blends[0])})`);
  }
  check(!log.includes('blended CRW_0007.CRW mode 0 into shot 8') , 'the dropped shot 1 was never blended into the next normal shot');
  if (hasBlend) {
    check(blends.length === 1, `exactly one blend happened (${blends.length})`);
    check(framed.length === 2, `only the blended photo and the normal photo got a frame; shot 1 stayed clean (${framed.length} framed of ${frames.length})`);
    check(developShots === 0 && !log.some((l) => l.startsWith('merged ')), 'no merge/develop shot needed with the CanonMod module');
    check(log.includes('deleted CRW_0005.CRW'), "shot 1's RAW was deleted after the blend");
  } else {
    check(!log.some((l) => l.startsWith('blended ')), 'stock module: no in-hook blend attempted');
    check(log.includes('merged CRW_0005.CRW + CRW_0006.CRW -> SND_0006.CRW') && developShots === 1 &&
      log.includes('shot IMG_0007 (developed from SND_0006.CRW)'), 'stock module: shot 1 + shot 2 RAW merged (average) and developed into ONE photo');
    check(framed.length === 1, `stock module: only the later normal photo is framed (${framed.length})`);
    check(['CRW_0005.CRW', 'CRW_0006.CRW', 'SND_0006.CRW'].every((f) => !card.has(f)), 'stock module: joined RAW files cleaned up');
  }
  check(log.includes('deleted ' + (hasBlend ? 'CRW_0007.CRW' : 'CRW_0008.CRW')), 'switching DOUBLE EXPOSURE off dropped the waiting shot 1 RAW');
  check([...card].length === 0 && rawOn === 0, `card clean and RAW saving back off (${[...card].join(', ') || 'no RAW left'})`);
  check(/^OFF\n\n?$/.test(files['A/CHDK/DATA/CMDOUBLE.TXT'] || ''), `double state saved: option off, nothing waiting (${JSON.stringify(files['A/CHDK/DATA/CMDOUBLE.TXT'])})`);
  check(st[2] === '2', `roll counted ONE exposure for the double + one normal photo (shot ${st[2]})`);
  check(JSON.stringify(csvD.map((r) => r[4])) === JSON.stringify(hasBlend ? ['D', 'D1', ''] : ['', 'D', 'D1', '']),
    `ROLL.CSV: no row for the removed shot 1 JPEG; D = the blend, D1 = the dropped shot 3 (its JPEG stays), then a normal photo: ${JSON.stringify(csvD.map((r) => r[4]))}`);
  // shot 1's JPEG: removed exactly once, only after the blended photo exists; nothing else but the known RAW files
  const dels = log.filter((l) => l.startsWith('deleted '));
  const j1 = dels.filter((l) => l === 'deleted IMG_0005.JPG');
  const afterBlend = log.indexOf('deleted IMG_0005.JPG') > log.indexOf('shot IMG_0006') && (hasBlend || log.indexOf('deleted IMG_0005.JPG') > log.indexOf('shot IMG_0007 (developed from SND_0006.CRW)'));
  check(j1.length === 1 && afterBlend, `shot 1's JPEG (IMG_0005.JPG) removed exactly once, after the blended photo was saved`);
  const expectDel = hasBlend ? ['CRW_0005.CRW', 'IMG_0005.JPG', 'CRW_0007.CRW'] : ['CRW_0005.CRW', 'CRW_0006.CRW', 'SND_0006.CRW', 'IMG_0005.JPG', 'CRW_0008.CRW'];
  check(dels.map((l) => l.slice(8)).sort().join() === expectDel.sort().join(), `no other files deleted (${dels.map((l) => l.slice(8)).join(', ')})`);
  check(jpgs.has('IMG_0006.JPG') && jpgs.has('IMG_0007.JPG') && [...jpgs].length === (hasBlend ? 4 : 5) - 1, `the blended photo and the dropped shot's JPEG are still there (${[...jpgs].join(', ')})`);
  check((files['A/CHDK/LOGS/CMHALF.LOG'] || '').includes('double: removed IMG_0005.JPG'), 'removal logged to CMHALF.LOG');
  const stamps = log.filter((l) => l.startsWith('date stamp'));
  check(stamps.length === 1 && log.indexOf(stamps[0]) > log.indexOf('deleted ' + (hasBlend ? 'CRW_0007.CRW' : 'CRW_0008.CRW')),
    `no date on the double exposure; only the later normal photo is dated (${stamps.length} date stamp)`);
  check(log.includes('print: CanonMod stopped.'), 'QUIT works after double exposure use');
  console.log(failed ? `\n${failed} check(s) failed` : '\nall double-exposure checks passed');
  process.exit(failed ? 1 : 0);
}
if (FRAMEFILM) {
  const order = JSON.parse(readFileSync(here('../app/recipes.json'), 'utf8')).recipes;
  const next = order[order.findIndex((r) => r.id === 'party') + 1];
  const own = read('../sdcard/CHDK/LUALIB/CMRECIPE.LUA').match(new RegExp(`id = "${next.id}"[\\s\\S]*?frame = "(\\w+)"`))[1];
  const styles = log.filter((l) => l.startsWith('print: stamp style=')).map((l) => l.split('style=')[1].split(' ')[0]);
  check(styles.length === 2 && styles[0] !== own && styles[1] === own,
    `a picked frame stays with its film: shot 1 ${styles[0]} (picked), then ${next.name} shows its own ${own} (${JSON.stringify(styles)})`);
  console.log(failed ? `\n${failed} check(s) failed` : '\nall frame-per-film checks passed');
  process.exit(failed ? 1 : 0);
}
if (CINE) {
  const stamps = log.filter((l) => l.startsWith('print: stamp style='));
  check(stamps.length === 2 && stamps.every((l) => l.includes('style=cinestill sticker=false paper=false')),
    `CineStill: both shots got the fixed CineStill frame, no sticker or paper colour (${JSON.stringify(stamps)})`);
  const state = (files['A/CHDK/DATA/CANONMOD.TXT'] || '').split('\n');
  check(state[4] === '0' && state[5] === '0', `CineStill: DOWN and MORE could not change frame or colour (design ${state[4]}, paper ${state[5]})`);
  check(log.includes('print: CanonMod stopped.'), 'CineStill: MORE had only NEW ROLL + QUIT (UP wrapped to QUIT)');
  const cineIdx = JSON.parse(readFileSync(here('../app/recipes.json'), 'utf8')).recipes.findIndex((r) => r.id === 'cinestill') + 1;
  const cineCurve = `file CM${String(cineIdx).padStart(2, '0')}.CVF`;
  check(curveHistory.includes(cineCurve), `CineStill: its own curve loaded (${[...new Set(curveHistory)].join(', ')})`);
  if (PASTE) {
    const ov = log.filter((l) => l.startsWith('overlay '));
    check(ov.length === 4 && ov.every((l) => !l.includes('FAILED')) && ov.filter((l) => l === 'overlay CS.OVL').length === 2 &&
      ov.some((l) => /^overlay CSN0\d\d\.OVL$/.test(l)),
      `CineStill: realistic strip + frame-number patch painted by the module for each shot (${JSON.stringify(ov)})`);
  } else {
    check(!log.some((l) => l.startsWith('overlay ')), 'CineStill without the CanonMod module: falls back to the painted strip');
  }
  process.exit(failed ? 1 : 0);
}
if (RECEIPT) {
  const stamps = log.filter((l) => l.startsWith('print: stamp style='));
  const want = STRIP ? 'strip' : VIEWF ? 'viewfinder' : 'receipt';
  const firstStamp = log.findIndex((l) => l.startsWith('print: stamp style='));
  check(log.some((l, i) => i < firstStamp && l === 'screen: DOUBLE EXPOSURE'), 'MORE offered DOUBLE EXPOSURE on the film\'s own frame (and it was switched on)');
  check(!log.some((l, i) => i > firstStamp && /^screen: (DOUBLE|BLEND|shoot again)/.test(l)) && blends.length === 0,
    `${want}: double exposure locked off: no DOUBLE prompts, no blend, and MORE no longer lists it`);
  if (VIEWF) {
    const st2 = log.filter((l) => l.startsWith('print: stamp style='));
    check(st2.length === 2 && st2.every((l) => l.includes('style=viewfinder')), `both presses are single viewfinder photos (${JSON.stringify(st2)})`);
    check(!log.some((l) => l.startsWith('pasted ') || l.startsWith('merged ')), 'viewfinder: no paste, no join');
    if (PASTE) {
      const ovv = log.filter((l) => l.startsWith('overlay '));
      check(ovv.length === 2 && ovv.every((l) => l === 'overlay VIEWFIND.OVL'), `viewfinder: smooth art painted on each photo (${JSON.stringify(ovv)})`);
    }
    process.exit(failed ? 1 : 0);
  }
  check(stamps.length === 2 && stamps.every((l) => l.includes('style=' + want)), `${want} look picked on the WED shelf: both presses stamped as ${want} (${JSON.stringify(stamps)})`);
  if (STRIP) {
    check(propsSet[184] === 3, `PHOTO STRIP shoots in Canon's black and white (My Colors ${propsSet[184]})`);
    const hl = (files['A/CHDK/LOGS/CMHALF.LOG'] || '').split('\n').filter((l) => l.startsWith('flash '));
    check(propsSet[143] === 1 && hl.length >= 2 && hl.every((l) => l.startsWith('flash film=photostrip ')),
      `Photo Strip look inherits Party Disposable's direct flash (mode ${propsSet[143]}) (${hl[0] || 'no flash log'})`);
    const ids = JSON.parse(readFileSync(here('../app/recipes.json'), 'utf8')).recipes.map((r) => r.id);
    const own = `file CM${String(ids.indexOf('photostrip') + 1).padStart(2, '0')}.CVF`;
    const ci = curveHistory.lastIndexOf(own);
    check(ci >= 0 && curveHistory[ci + 1] === 'state 1',
      `deep photobooth B/W: the strip's own tone curve loaded and switched on while shooting (${curveHistory.slice(Math.max(0, ci - 1), ci + 2).join(', ')})`);
  }
  else check(propsSet[184] !== 3, `RECEIPT keeps the film's own colour (My Colors ${propsSet[184]})`);
  const csvR = (files['A/CHDK/LOGS/ROLL.CSV'] || '').trim().split('\n').slice(1).map((l) => l.split(',')[4]);
  if (PASTE) {
    const p = pastes[0] || {};
    // slot 1 in 16-px cells, JPEG area at (24, 21): receipt 70..134 x 36..84 (1024 x 768), strip 68..136 x 4..62 (1088 x 928)
    const s1 = STRIP ? [68, 4, 136, 62] : [70, 36, 134, 84];
    if (STRIP) {
      // the middle 60% of the frame (1720 x 1468 at 772, 490), shrunk into each slot;
      // JPEG at (24, 21) -> even raw origin (24, 20). B into itself first, then A's RAW.
      const src = [24 + 772, 20 + 490, 1720, 1468];
      const [b, a] = scales;
      check(scales.length === 2 && pastes.length === 0 && b.ok && a.ok && b.name === '-' && /^CRW_\d+\.CRW$/.test(a.name) &&
        JSON.stringify(b.d) === JSON.stringify([24 + 1088, 20 + 1040, 1088, 928]) && JSON.stringify(a.d) === JSON.stringify([24 + 1088, 20 + 64, 1088, 928]) &&
        JSON.stringify(b.s) === JSON.stringify(src) && JSON.stringify(a.s) === JSON.stringify(src),
        `B: its own middle, then A's, shrunk into slots 2 and 1 (not a 1:1 crop) (${JSON.stringify(scales)})`);
    } else check(pastes.length === 1 && p.ok && p.inHook && p.x % 8 === 0 && p.w % 8 === 0 && p.x <= 24 + s1[0] * 16 && p.x + p.w >= 24 + s1[2] * 16 &&
      p.y === 21 + s1[1] * 16 && p.h === (s1[3] - s1[1]) * 16,
      `B pasted exactly A's slot 1 inside the raw hook, x/w on 8-pixel groups (${JSON.stringify(p)})`);
    check(!log.some((l) => l.startsWith('merged ')) && developShots === 0, 'module paste: no merge, no extra develop shot');
    const ov = log.filter((l) => l.startsWith('overlay '));
    const pi = log.findIndex((l) => l.startsWith(STRIP ? 'scaled CRW_' : 'pasted ')), oi = log.indexOf(STRIP ? 'overlay STRIP.OVL' : 'overlay RECEIPT.OVL');
    if (STRIP) check(ov.length === 1 && oi > pi && pi >= 0, `B: smooth strip art painted AFTER the paste, no date patches (${JSON.stringify(ov)})`);
    else check(ov.length === 13 && ov.every((l) => !l.includes('FAILED')) && oi > pi && pi >= 0 &&
      ov.slice(1).map((l) => l.slice(8, 12)).join(',') === 'RD01,RD12,RD21,RD32,RD42,RD56,RC01,RC12,RC21,RC32,RC42,RC56',
      `B: smooth receipt art painted AFTER the paste, then the SHOT's date 12.12.26 on the DATE line and in the barcode caption (${JSON.stringify(ov)})`);
    check(JSON.stringify(csvR) === JSON.stringify(['A', 'P']), `ROLL.CSV: A, then the finished receipt (P) (${JSON.stringify(csvR)})`);
  } else {
    check(log.some((l) => /^merged CRW_\d+\.CRW \+ CRW_\d+\.CRW -> SND_/.test(l)) && developShots === 1,
      `stock module: A and B RAWs added up and developed into one receipt (${developShots} develop shot)`);
    check(csvR.slice(0, 2).join() === 'A,B' && csvR.includes('P'), `ROLL.CSV: A, B, then the receipt print (P) (${JSON.stringify(csvR)})`);
  }
  const g1 = log.indexOf('screen: slot 1 of 2'), g2 = log.indexOf('screen: slot 2 of 2');
  check(g1 > 0 && g2 > g1, 'shooting screen guides the guest: slot 1 of 2 (top), then slot 2 of 2 (bottom)');
  if (!PASTE) check(log.includes(STRIP ? 'screen: PHOTO STRIP' : 'screen: RECEIPT'), 'join path: the guest is told the print is ready');
  check(!(files['A/CHDK/DATA/CMHALFA.TXT'] || '').trim(), 'nothing left waiting after B');
  process.exit(failed ? 1 : 0);
}
if (STAMP) {
  const stamps = log.filter((l) => l.startsWith('print: stamp style='));
  check(stamps.length === 2 && stamps.every((l) => l.includes('style=' + TSTYLE)), `${TSTYLE} picked with DOWN: both photos framed (${JSON.stringify(stamps)})`);
  const painted = log.filter((l) => l.startsWith('frame painted')).map((l) => +l.match(/\((\d+) rects/)[1]);
  const tints = log.filter((l) => l.startsWith('tint '));
  if (PASTE) {
    check(tints.length === 2 && tints.every((l) => l === `tint ${TSTYLE.toUpperCase()}.OVL 1000,1000,1000,0,0,0,1000,1000,1000`),
      `module: each ${TSTYLE} frame is ONE smooth tinted overlay - white paper (${JSON.stringify(tints)})`);
    check(painted.length === 2 && painted.every((n) => n < 100), `module: the Lua paints almost nothing (only the date): ${painted.join(', ')} rects`);
  } else {
    check(tints.length === 0 && painted.length === 2 && painted.every((n) => n > (TSTYLE === 'rounded' ? 300 : 1000)),
      `stock module: the rectangle ${TSTYLE} as before (${painted.join(', ')} rects)`);
  }
  process.exit(failed ? 1 : 0);
}
if (BOOT_CAMERA) check(autoSkips === 1, `switched on in CAMERA with the clock lost: mod skipped Canon's date question once by itself (${autoSkips}x)`);
else check(log.indexOf('user slides to CAMERA') < log.indexOf('film screen'), 'switched on in PLAYBACK: mod waited for camera mode before showing anything');
const restoredAt = log.findIndex((l) => l.startsWith('clock restored'));
check(hidDuringClock && restoredAt >= 0 && restoredAt < log.indexOf('film screen'),
  `clock reset at boot: mod stayed out of Canon's date question (not holding screen/buttons), restored the saved time, THEN showed the film screen (${log[restoredAt] || 'not restored'})`);
check(JSON.stringify(setClockArgs) === JSON.stringify([2026, 12, 12, 14, 30, 0]), `restored exactly the saved time (${setClockArgs})`);
const firstDate = log.find((l) => l.startsWith('date stamp'));
check(firstDate === 'date stamp 26 12 12', `photos are dated again after the restore, film date-back order (${firstDate || 'no date'})`);
if (PASTE) {
  const leds = log.filter((l) => l.startsWith('led '));
  check(leds.length >= 6 && leds.every((l) => !l.includes('FAILED')) && leds.slice(0, 6).join(',') === 'led D2.OVL,led D6.OVL,led D1.OVL,led D2.OVL,led D1.OVL,led D2.OVL',
    `with the module, the date is the subtle LED overlay (first date: ${leds.slice(0, 6).map((l) => l.slice(5, 6)).join('')})`);
}
check(/^2026 12 12 /.test(files['A/CHDK/DATA/CMCLOCK.TXT'] || ''), `time keeps being saved for next power-on (${(files['A/CHDK/DATA/CMCLOCK.TXT'] || '').trim()})`);
check(setRecordCalls === 0, `mod never forces the mode slider (set_record calls: ${setRecordCalls})`);
check(stepAsideCalls >= (BOOT_CAMERA ? 1 : 2), `in playback the mod hands the buttons to Canon's viewer (${stepAsideCalls}x)`);
const pb = log.indexOf('user slides to PLAYBACK');
const back = log.indexOf('user slides to CAMERA', pb);
const applyAfter = log.indexOf('recipe applied', back);
const shotAfter = log.findIndex((l, i) => i > back && l.startsWith('frame painted'));
check(pb > 0 && back > pb && applyAfter > back && applyAfter < shotAfter,
  'back from playback: recipe re-applied BEFORE the next shot, and that shot still got its frame');
check(log.includes('exit key = no_key'), 'shutter can never kill the script (exit key = no_key)');
check(log.indexOf('shooting') > log.indexOf('film screen'), 'first film screen auto-started shooting with no key pressed');
const painted = log.filter((l) => l.startsWith('frame painted')).length;
const shots = log.filter((l) => l.startsWith('shot ')).length;
if (PASTE) {
  check(shots === 8 && painted === 8 && developShots === 0, `custom module: every press = ONE framed photo, no extra develop shot (${painted} framed / ${shots} files)`);
  const p = pastes[0] || {};
  check(pastes.length === 1 && p.ok && p.inHook && p.name === 'CRW_0010.CRW' && p.x === 24 && p.w === 1608 && p.y === 21 && p.h === 2448,
    `B (shot 11) pasted A's half from CRW_0010 inside the raw hook, x/w on 8-pixel groups (${JSON.stringify(p)})`);
  check(!log.some((l) => l.startsWith('merged ')) && ![...card].some((f) => f.startsWith('SND_')), 'no slow merge files');
  const st = log.filter((l) => l.startsWith(`overlay ${STICKER1}`));
  if (!STKFAIL) check(st.length >= 1 && st.every((l) => l === `overlay ${STICKER1}.OVL`), `module: the ${STICKER1} sticker is painted smooth from ${STICKER1}.OVL (${st.length}x), not as pixel blocks`);
  check([...card].join() === 'CRW_0012.CRW', `A's RAW deleted after the paste, B saved no RAW; only the waiting A remains (${[...card].join(', ')})`);
  check(rawOn === 0, 'RAW saving switched back off');
  const csvP = (files['A/CHDK/LOGS/ROLL.CSV'] || '').trim().split('\n');
  check(csvP.length === 9 && csvP.slice(6).map((l) => l.split(',')[4]).join('') === 'APA', `ROLL.CSV: A, then B logged as the print (P), then A: ${JSON.stringify(csvP.slice(5))}`);
  const hl = (files['A/CHDK/LOGS/CMHALF.LOG'] || '');
  check(/shot 11 B \d+ms paint \d+ms \(.*\) paste \d+ms ok/.test(hl), 'paste time logged for the field test');
{
  const fl = (files['A/CHDK/LOGS/CMHALF.LOG'] || '').split('\n').filter((l) => l.startsWith('flash '));
  const waited = fl.filter((l) => !/wait=0ms/.test(l));
  check(fl.length > 0 && fl.every((l) => /ready=true/.test(l)) && waited.length > 0,
    `flash: every shot waited until the flash was charged (${fl.length} shots, ${waited.length} had to wait; first: ${fl[0] || 'none'})`);
}
  if (STKFAIL) {
    const hl = files['A/CHDK/LOGS/CMHALF.LOG'] || '';
    const runs = readFileSync(here(`../sdcard/CHDK/DATA/STK/${STICKER1}.STK`), 'utf8').split(/\r?\n/)
      .filter((l) => /^\d+:/.test(l)).reduce((n, l) => n + l.split(';').length, 0);
    const lastPaint = log.filter((l) => l.startsWith('frame painted')).pop() || '';
    const rects = +((/\((\d+) rects/.exec(lastPaint) || [])[1] || 0);
    check(hl.includes('sticker: smooth failed, drew blocks') && rects >= runs,
      `smooth sticker failed: the block ${STICKER1} was drawn instead, not nothing (${rects} rects >= ${runs} runs)`);
  }
  console.log(failed ? `\n${failed} check(s) failed` : '\nall paste-mode checks passed');
  process.exit(failed ? 1 : 0);
}
check(shots === 9 && painted === 8, `every shutter press took ONE photo with a frame; plus 1 developed print without painting (${painted} framed / ${shots} files)`);
const mergeLine = log.find((l) => l.startsWith('merged '));
check(mergeLine === 'merged CRW_0010.CRW + CRW_0011.CRW -> SND_0011.CRW', `after B: RAW of A + RAW of B merged in that order (${mergeLine || 'no merge'})`);
check(log.includes('shot IMG_0012 (developed from SND_0011.CRW)') && developShots === 1, 'the merged RAW was developed into ONE new JPEG (IMG_0012)');
check(['CRW_0010.CRW', 'CRW_0011.CRW', 'SND_0011.CRW'].every((f) => !card.has(f)) && [...card].join() === 'CRW_0013.CRW',
  `joined RAW files removed; only the waiting A remains (${[...card].join(', ') || 'none'})`);
check(flashHistory.includes(2) && flashHistory[flashHistory.length - 1] !== 2, `flash off for the develop shot, then restored (${flashHistory.join(' -> ')})`);
check(rawOn === 0, 'RAW saving switched back off');
check(enterAltCalls >= 1, `mod took the buttons back after being knocked out of ALT (${enterAltCalls}x)`);
check(log.filter((l) => l === 'film screen').length === 4, 'MENU while shooting opened the mod film screen every time (never Canon)');
check(dngHistory.length >= 2 && dngHistory.every((v, i) => v === (i % 2 ? 1 : 0)) && config[1036] === 1,
  `half shots save fast CRW, the user's DNG setting is put back after each (${dngHistory.join(',')})`);
const halfLog = (files['A/CHDK/LOGS/CMHALF.LOG'] || '').trim().split('\n').filter(Boolean);
check(halfLog.some((l) => /^print \d+ join \d+ms develop \d+ms total \d+ms \| batt \d+mV( mem \d+K\/\d+K)?$/.test(l)) && halfLog.some((l) => /^shot \d+ [AB] \d+ms paint \d+ms \(frame \d+ sticker \d+ date \d+\) \| batt \d+mV( mem \d+K\/\d+K)?$/.test(l)),
  `timings logged for the field test (${halfLog.slice(-2).join(' | ')})`);
const csv = (files['A/CHDK/LOGS/ROLL.CSV'] || '').trim().split('\n');
check(csv[0] === 'file_no,recipe,roll,shot,half' && csv.length === 10, `ROLL.CSV has header + 8 shots + 1 print: ${JSON.stringify(csv)}`);
check(csv.slice(1, 6).every((l) => l.endsWith(',')) && csv.slice(6).map((l) => l.split(',')[4]).join('') === 'ABPA',
  `switched to half frame after an ODD shot count, still logged A, B, print (P), A: ${JSON.stringify(csv.slice(5))}`);
check(log.some((l) => /^half label 1A$/.test(l)) && log.some((l) => /^half label 1B$/.test(l)) && log.some((l) => /^half label 2A$/.test(l)),
  `half-frame edge print numbered by pairs 1A, 1B, 2A: ${JSON.stringify(log.filter((l) => l.startsWith('half label')))}`);
const order = JSON.parse(readFileSync(here('../app/recipes.json'), 'utf8')).recipes;
// every boot starts on the party film (BOOT_RECIPE); ZOOM jumps to the next group's first film
const bootFilm = order.find((r) => r.id === 'party');
const groups = [...new Set(order.map((r) => r.group))];
const nextGroup = groups[(groups.indexOf(bootFilm.group) + 1) % groups.length];
const firstVivid = order.find((r) => r.group === nextGroup);
check(csv[1]?.startsWith(`5,${bootFilm.id}`), `starts on the party film (${bootFilm.name})`);
check(csv[4]?.startsWith(`8,${firstVivid.id}`), `ZOOM jumped to the next group, ${nextGroup.toUpperCase()} (${firstVivid.name})`);
check(log.includes('print: CanonMod stopped.'), 'MORE > QUIT stops CanonMod cleanly');
const state = files['A/CHDK/DATA/CANONMOD.TXT'] || '';
const vi = order.indexOf(firstVivid) + 1;
if (!SAVED) check(state === `${vi}\n1\n8\n0\n2\n3\n1\n1\n1\n2\n1\n1\n0\n`, `state saved (film ${vi}, roll 1, 8 shots, date off, Instax, CREAM, ${STICKER1}, half print in camera, A waiting, pair 2, film tone on, HALF FRAME yes, flash AUTO): ${JSON.stringify(state)}`);
const names = (files['A/CHDK/DATA/CMNAMES.TXT'] || '').trim().split('\n');
if (!SAVED) check(names.includes('PAPER=CREAM') && names.includes(`STICKER=${STICKER1}`) && names.some((l) => /^FILM=\w+$/.test(l)),
  `film, frame colour and sticker are also saved by NAME, so a changed list can't shift them (${JSON.stringify(names)})`);
check((files['A/CHDK/DATA/CMHALFA.TXT'] || '').trim() === 'A/DCIM/125CANON/CRW_0013.CRW',
  `the waiting A (no B yet) is remembered across power-off: ${JSON.stringify((files['A/CHDK/DATA/CMHALFA.TXT'] || '').trim())}`);
const last = log.filter((l) => l.startsWith('frame painted'))[4] || '';
const lastColour = Number((/(\d+) in colour/.exec(last) || [])[1] || 0);
const lastTotal = Number((/\((\d+) rects/.exec(last) || [])[1] || 0);
const daisyRuns = readFileSync(here(`../sdcard/CHDK/DATA/STK/${STICKER1}.STK`), 'utf8').split(/\r?\n/)
  .filter((l) => /^\d+:/.test(l)).reduce((n, l) => n + l.split(';').length, 0);
if (!SAVED) check(lastTotal >= daisyRuns + 4 && lastTotal < daisyRuns + 30 && lastColour >= 5,   // frame + sticker, no caption text
  `last shot: CREAM Instax frame + all ${daisyRuns} ${STICKER1} sticker runs painted (${last})`);
check(propsSet[184] === 11 && 59 in propsSet, `recipe Custom Color applied (MY_COLORS=${propsSet[184]}, contrast=${propsSet[59]})`);
const curveFiles = curveHistory.filter((h) => h.startsWith('file CM'));
check(curveFiles.length >= 2 && curveHistory.includes('state 1') && new Set(curveFiles).size >= 2,
  `film tone: each film loads its own curve file and curves are switched on (${[...new Set(curveFiles)].join(', ')})`);
check(curveState === 0 && curveFile === 'A/CHDK/CURVES/MINE.CVF',
  `QUIT puts the user's own CHDK curve setting back (state ${curveState}, ${curveFile.split('/').pop()})`);
{
  const fl = (files['A/CHDK/LOGS/CMHALF.LOG'] || '').split('\n').filter((l) => l.startsWith('flash '));
  const waited = fl.filter((l) => !/wait=0ms/.test(l));
  check(fl.length > 0 && fl.every((l) => /ready=true/.test(l)) && waited.length > 0,
    `flash: every shot waited until the flash was charged (${fl.length} shots, ${waited.length} had to wait; first: ${fl[0] || 'none'})`);
}
{
  const hl = files['A/CHDK/LOGS/CMHALF.LOG'] || '';
  const tabs = (/shelf tabs (\S+)/.exec(hl) || [])[1];
  if (NEUTRAL) {
    check(tabs === 'WARM,VIVID,MUTED,COOL,B&W' && !/id = "(receipt|photostrip|viewfinder)"/.test(recipeLua),
      `neutral card: no Wedding looks and no WED tab (${tabs})`);
    check(hl.includes('boot screen skipped: no boot picture on the card') && !hl.includes('boot screen drawn'),
      'neutral card: Boot screen ON, but no boot picture on the card, so no boot screen');
    check(recipeLua.includes('"Direct flash, party film"') && !/wedding/i.test(recipeLua),
      'neutral card: no film description mentions a wedding');
  } else {
    check(tabs === 'WARM,VIVID,MUTED,COOL,B&W,WED', `full card: the shelf has the WED tab (${tabs})`);
  }
}
process.exit(failed ? 1 : 0);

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
  // next film, ZOOM -> VIVID group, frame down x2 (Instax), MENU -> MORE:
  // colour right x3 (CREAM), down, sticker right (DAISY), down, SET (date off), MENU back, SET shoot
  ['right', 'zoom_in', 'down', 'down', 'menu', 'right', 'right', 'right', 'down', 'right', 'down', 'set', 'menu', 'set'],
  ['down', 'down', 'down', 'down', 'down', 'set'],   // frame Instax -> ... -> HALF FRAME, shoot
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

// ---------------------------------------------------------------- fake camera state
const files = { 'A/CHDK/DATA/CMCLOCK.TXT': '2026 12 12 14 30 0\n' };   // time saved earlier
let clock = { Y: 1980, M: 1, D: 1, h: 0, m: 0, s: 0 };                   // flat clock battery
let setClockArgs = null, hidDuringClock = false;
// fake card folder for RAW files + CHDK raw merge / develop
const DIR = 'A/DCIM/125CANON';
const card = new Set();               // file names in DIR (RAW files only; JPEGs aren't listed here)
let rawOn = 0, mergeFiles = [], mergeOpen = false, developPath = null, developShots = 0;
const flashHistory = [];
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

for (const n of ['draw_rect', 'draw_rect_filled', 'draw_ellipse_filled', 'draw_string', 'draw_line', 'draw_pixel', 'draw_clear', 'cls', 'play_sound', 'set_ev', 'set_zoom_rel', 'set_draw_title_line']) fn(n, () => 0);
fn('set_prop', () => {
  propsSet[num(1)] = num(2);
  if (num(1) === 184) { recipeApplied += 1; log.push('recipe applied'); }
  if (num(1) === 143) flashHistory.push(num(2));
  return 0;
});
fn('get_raw', () => ret(rawOn));
const config = { 1036: 1 };            // dng_raw: the real card has DNG switched on
const dngHistory = [];
fn('get_config_value', () => ret(config[num(1)] ?? 0));
fn('set_config_value', () => { config[num(1)] = num(2); if (num(1) === 1036) dngHistory.push(num(2)); return 0; });
fn('set_raw', () => { rawOn = num(1) ? 1 : 0; return 0; });
fn('get_image_dir', () => ret(DIR));
fn('__listdir', () => ret(lua.lua_tojsstring(L, 1) === DIR ? [...card].join(',') : ''));
fn('__rm', () => { const p = str(1); card.delete(p.split('/').pop()); log.push('deleted ' + p.split('/').pop()); return 0; });
fn('raw_merge_start', () => { mergeOpen = num(1) === 0; mergeFiles = []; return ret(mergeOpen); });
// CM_PASTE=1: the CanonMod build of _rawop.flt (tools/chdk) is on the card
const PASTE = process.env.CM_PASTE === '1';
const pastes = [];
fn('raw_merge_add_file', () => {
  const p = str(1);
  if (!mergeOpen) return ret(false);                         // CHDK stand-in before raw_merge_start
  if (p.startsWith('*OVERLAY*')) {                             // CineStill strip: CanonMod module only, inside the hook
    if (!PASTE) return ret(false);
    if (p === '*OVERLAY*?') return ret(true);
    const parts = p.slice(9).split('|');                      // '', path, jl, jt, 8 cfa numbers, black, white
    const nums = parts.slice(2).map(Number);
    const ok = hookReady && parts.length === 14 && nums.every(Number.isInteger) && nums[0] % 2 === 0 && nums[1] % 2 === 0 &&
      existsSync(here('../sdcard/CHDK/' + parts[1].replace('A/CHDK/', '')));
    log.push(`overlay ${parts[1].split('/').pop()}${ok ? '' : ' FAILED'}`);
    return ret(ok);
  }
  if (p.startsWith('*SCREEN*')) {                              // boot picture: CanonMod module only
    if (!PASTE) return ret(false);
    if (p !== '*SCREEN*?') log.push('boot picture drawn: ' + p.slice(9));
    return ret(true);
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
fn('get_prop', () => ret(1));
// like the A590 (tested over USB): only reports ready while half-pressed
fn('get_flash_ready', () => ret(!virt.has('shoot_half') ? 0 : flashCharge > 0 ? (flashCharge--, 0) : 1));
fn('print', () => { const t = str(1); log.push(t.startsWith('half label') || t.startsWith('date stamp') ? t : 'print: ' + t); return 0; });
let gap = 0;                          // a human needs a moment between presses
fn('sleep', () => {
  if (physSeen) { phys.clear(); physSeen = false; gap = 25; }   // the user lets go
  if (!mode) {                                  // in playback: user slides back after a while
    if (--playbackSleeps <= 0) { mode = true; flashCharge = 20; gap = 25; log.push('user slides to CAMERA'); }   // then a human pause
    return 0;
  }
  if (gap > 0) gap -= 1;
  else if (plan && !phys.size) nextShootAction();
  if (++idle > 200000) return bail('simulation stuck (endless loop?)');
  return 0;
});
let tick = 0;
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
    log.push(`shot IMG_${String(exp).padStart(4, '0')}${tag}`); physSeen = true;
  }
  return 0;
});
fn('get_shooting', () => ret(virt.has('shoot_half')));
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
  if (p.startsWith('A/CHDK/DATA/STK/')) {
    try { return ret(readFileSync(here('../sdcard/CHDK/DATA/STK/' + p.slice(16)), 'utf8')); } catch { return ret(null); }
  }
  return ret(null);
});
fn('__file_write', () => { files[str(1)] = str(2); return 0; });
fn('__film_screen', () => {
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
package.preload["cmrecipe"] = function() return (function() ${read('../sdcard/CHDK/LUALIB/CMRECIPE.LUA')} end)() end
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
package.preload["propcase"] = function() return { FLASH_MODE = 143, WB_MODE = 268, MY_COLORS = 184,
  CUSTOM_CONTRAST = 59, CUSTOM_SATURATION = 55, CUSTOM_SHARPNESS = 225, CUSTOM_RED = 177,
  CUSTOM_GREEN = 176, CUSTOM_BLUE = 175, CUSTOM_SKIN_TONE = 178 } end
a, b, c, d, e, f, g, h = 1, 1, 1, 1, 3, 1, 0, 5
`;

// Instrument the two screens so the sim knows where the user is.
let script = read('../sdcard/CHDK/SCRIPTS/CANONMOD.LUA');
for (const [marker, call] of [
  ['local function film_screen(auto_secs)\n', '  __film_screen()\n'],
  ['local function shooting_loop()\n', '  __shooting()\n'],
]) {
  if (!script.includes(marker)) throw new Error('marker not found: ' + marker);
  script = script.replace(marker, marker + call);
}

const status = lauxlib.luaL_dostring(L, to_luastring(prelude + script));
const err = status !== 0 ? lua.lua_tojsstring(L, -1) : null;

// ---------------------------------------------------------------- checks
let failed = 0;
const check = (ok, msg) => { console.log(`${ok ? '✔' : '✖'} ${msg}`); if (!ok) failed += 1; };
console.log(log.map((l) => '   ' + l).join('\n'));
check(!err, 'script ran to the end without a Lua error' + (err ? `: ${err}` : ''));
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
if (BOOT_CAMERA) check(autoSkips === 1, `switched on in CAMERA with the clock lost: mod skipped Canon's date question once by itself (${autoSkips}x)`);
else check(log.indexOf('user slides to CAMERA') < log.indexOf('film screen'), 'switched on in PLAYBACK: mod waited for camera mode before showing anything');
const restoredAt = log.findIndex((l) => l.startsWith('clock restored'));
check(hidDuringClock && restoredAt >= 0 && restoredAt < log.indexOf('film screen'),
  `clock reset at boot: mod stayed out of Canon's date question (not holding screen/buttons), restored the saved time, THEN showed the film screen (${log[restoredAt] || 'not restored'})`);
check(JSON.stringify(setClockArgs) === JSON.stringify([2026, 12, 12, 14, 30, 0]), `restored exactly the saved time (${setClockArgs})`);
const firstDate = log.find((l) => l.startsWith('date stamp'));
check(firstDate === 'date stamp 12.12.26', `photos are dated again after the restore (${firstDate || 'no date'})`);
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
check(halfLog.some((l) => /^print \d+ join \d+ms develop \d+ms total \d+ms \| batt \d+mV$/.test(l)) && halfLog.some((l) => /^shot \d+ [AB] \d+ms paint \d+ms \(frame \d+ sticker \d+ date \d+\) \| batt \d+mV$/.test(l)),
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
check(state === `${vi}\n1\n8\n0\n7\n3\n1\n1\n1\n2\n1\n`, `state saved (film ${vi}, roll 1, 8 shots, date off, HALF, CREAM, DAISY, half print in camera, A waiting, pair 2, film tone on): ${JSON.stringify(state)}`);
check((files['A/CHDK/DATA/CMHALFA.TXT'] || '').trim() === 'A/DCIM/125CANON/CRW_0013.CRW',
  `the waiting A (no B yet) is remembered across power-off: ${JSON.stringify((files['A/CHDK/DATA/CMHALFA.TXT'] || '').trim())}`);
const last = log.filter((l) => l.startsWith('frame painted'))[4] || '';
const lastColour = Number((/(\d+) in colour/.exec(last) || [])[1] || 0);
const lastTotal = Number((/\((\d+) rects/.exec(last) || [])[1] || 0);
const daisyRuns = readFileSync(here('../sdcard/CHDK/DATA/STK/DAISY.STK'), 'utf8').split(/\r?\n/)
  .filter((l) => /^\d+:/.test(l)).reduce((n, l) => n + l.split(';').length, 0);
check(lastTotal >= daisyRuns + 4 && lastTotal < daisyRuns + 30 && lastColour >= 5,   // frame + sticker, no caption text
  `last shot: CREAM Instax frame + all ${daisyRuns} DAISY sticker runs painted (${last})`);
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
process.exit(failed ? 1 : 0);

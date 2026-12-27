// Renders what CANONMOD.LUA draws on the camera screen, without a camera.
// Runs the real script in a Lua VM, records every draw_* call, and writes one
// JSON "screenshot" per screen. tools/screen_mock.py turns them into PNGs.
//
//   node tools/screen_mock.mjs > /tmp/screens.json
import fengari from 'fengari';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const { lua, lauxlib, lualib, to_luastring } = fengari;
const here = (p) => fileURLToPath(new URL(p, import.meta.url));
const read = (p) => readFileSync(here(p), 'utf8');

// what to press, and when to take a screenshot (before each wait_click)
const steps = [
  { shot: 'film', key: 'right' },
  { shot: 'film_next', key: 'zoom_in' },
  { shot: 'film_group', key: 'down' },
  { shot: 'film_frame', key: 'menu' },
  { shot: 'more', key: 'down' },
  { shot: 'more_sticker', key: 'right' },
  { shot: 'more_sticker_set', key: 'menu' },
  { shot: null, key: 'zoom_out' },          // MUTED -> VIVID
  { shot: null, key: 'zoom_out' },          // -> WARM
  { shot: null, key: 'zoom_out' },          // -> wraps to WED: the Wedding looks
  { shot: 'look_receipt', key: 'right' },
  { shot: 'look_strip', key: 'right' },
  { shot: 'look_viewfinder', key: 'menu' },
  { shot: 'more_locked', key: 'menu' },     // a locked look: MORE has no frame/colour/double options
  { shot: null, key: 'set' },               // -> shooting; HUD captured on first button poll
  { shot: null, key: '__stop__' },
];
let ops = [];
const shots = {};
let lastKey = 'no_key';

const L = lauxlib.luaL_newstate();
lualib.luaL_openlibs(L);
const fn = (name, f) => { lua.lua_pushjsfunction(L, f); lua.lua_setglobal(L, to_luastring(name)); };
const n = (i) => lua.lua_tonumber(L, i);
const s = (i) => (lua.lua_isstring(L, i) ? lua.lua_tojsstring(L, i) : null);
const ret = (v) => {
  if (typeof v === 'boolean') lua.lua_pushboolean(L, v);
  else if (typeof v === 'number') lua.lua_pushinteger(L, Math.trunc(v));
  else if (typeof v === 'string') lua.lua_pushstring(L, to_luastring(v));
  else lua.lua_pushnil(L);
  return 1;
};

fn('draw_rect_filled', () => { ops.push(['rectf', n(1), n(2), n(3), n(4), n(5)]); return 0; });
fn('draw_rect', () => { ops.push(['rect', n(1), n(2), n(3), n(4), n(5)]); return 0; });
fn('draw_ellipse_filled', () => { ops.push(['ellipsef', n(1), n(2), n(3), n(4), n(5)]); return 0; });
fn('draw_line', () => { ops.push(['line', n(1), n(2), n(3), n(4), n(5)]); return 0; });
fn('draw_pixel', () => { ops.push(['pixel', n(1), n(2), n(3)]); return 0; });
fn('draw_string', () => { ops.push(['text', n(1), n(2), s(3), n(4), n(5), n(6) || 1]); return 0; });
fn('draw_clear', () => {
  if (!shots.boot && ops.length) shots.boot = JSON.parse(JSON.stringify(ops));   // boot screen, right before clear_all() wipes it
  ops = []; return 0;
});
for (const f of ['cls', 'play_sound', 'set_record', 'set_ev', 'set_prop', 'print']) fn(f, () => 0);
fn('sleep', () => 0);
fn('get_tick_count', () => ret(2));
fn('get_gui_screen_width', () => ret(360));
fn('get_gui_screen_height', () => ret(240));
fn('get_mode', () => ret(true));
fn('get_raw_support', () => ret(true));
fn('get_exp_count', () => ret(1));
fn('get_alt_mode', () => ret(true));
fn('enter_alt', () => 0);
fn('exit_alt', () => 0);
fn('set_exit_key', () => 0);
fn('get_prop', () => ret(1));
fn('get_time', () => ret({ Y: 2026, M: 11, D: 25 }[s(1)] ?? 0));
fn('wait_click', () => {
  if (n(1) === 1) {                                         // settle(): drain only
    if (!shots.boot && ops.length) shots.boot = JSON.parse(JSON.stringify(ops));   // boot screen, before the shelf paints over it
    lastKey = 'no_key'; return 0;
  }
  const st = steps.shift();
  if (!st || st.key === '__stop__') { lua.lua_pushstring(L, to_luastring('__stop__')); return lua.lua_error(L); }
  if (st.shot) shots[st.shot] = JSON.parse(JSON.stringify(ops));
  lastKey = st.key;
  return 0;
});
fn('is_key', () => ret(s(1) === lastKey));
let polls = 0;
fn('is_pressed', () => {
  if (steps.length === 1 && ++polls > 20) {                // in the shooting loop: snapshot + stop
    shots.shooting_hud = JSON.parse(JSON.stringify(ops));
    lua.lua_pushstring(L, to_luastring('__stop__')); return lua.lua_error(L);
  }
  return ret(false);
});
for (const f of ['press', 'release', 'set_zoom_rel']) fn(f, () => 0);
fn('get_shooting', () => ret(false));
fn('__read', () => {
  const p = s(1);
  if (p.startsWith('A/CHDK/DATA/STK/')) {
    try { return ret(readFileSync(here('../sdcard/CHDK/DATA/STK/' + p.slice(16)), 'utf8')); } catch { return ret(null); }
  }
  return ret(null);
});

const prelude = `
local real_format = string.format
string.format = function(f, ...)
  local a = {...}
  for i = 1, #a do if type(a[i]) == "number" then a[i] = math.floor(a[i]) end end
  return real_format(f, table.unpack(a))
end
os.mkdir = function() return true end
io = { open = function(path, mode)
  if mode ~= "r" then return { write = function(self) return self end, close = function() end } end
  local data = __read(path); if not data then return nil end
  return { lines = function() return string.gmatch(data, "([^\\r\\n]+)") end,
           read = function() return nil end, close = function() end }
end }
local real_ds = draw_string
draw_string = function(x, y, t, a, b, sc) real_ds(math.floor(x), math.floor(y), t, a, b, sc) end
package.preload["cmrecipe"] = function() return (function() ${read('../sdcard/CHDK/LUALIB/CMRECIPE.LUA')} end)() end
package.preload["cmframe"]  = function() return (function() ${read('../sdcard/CHDK/LUALIB/CMFRAME.LUA')} end)() end
package.preload["cmcolor"]  = function() return (function() ${read('../sdcard/CHDK/LUALIB/CMCOLOR.LUA')} end)() end
package.preload["propcase"] = function() return { WB_MODE = 268 } end
a, b, c, d, e, f, g, h = 1, 1, 1, 1, 3, 1, 0, 0
`;
lauxlib.luaL_dostring(L, to_luastring(prelude + read('../sdcard/CHDK/SCRIPTS/CANONMOD.LUA')));
console.log(JSON.stringify(shots));

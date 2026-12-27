// Runs the REAL camera code (sdcard/CHDK/LUALIB/CMFRAME.LUA) in a Lua VM on the
// Mac, with a fake `rawop` that records every rectangle instead of painting
// sensor data. Prints JSON: {jpeg:{w,h}, rects:[[x,y,w,h,"white"|"black"],...]}
// (coordinates relative to the JPEG). Used by tools/preview_frame.py.
//
//   node tools/frame_rects.mjs '{"style":"film","frame_no":12,"label":"CANONMOD GOLDEN","date":"26 11 25"}'
import fengari from 'fengari';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const { lua, lauxlib, lualib, to_luastring } = fengari;
const opts = JSON.parse(process.argv[2] || '{}');

// A590 values measured by the bar test (CHDK/LOGS/RAWTEST.TXT, 2026-11-25)
const CAM = { jl: 24, jt: 21, jw: 3264, jh: 2448, white: 1023, black: 31 };

const L = lauxlib.luaL_newstate();
lualib.luaL_openlibs(L);
const rects = [];

const src = readFileSync(fileURLToPath(new URL('../sdcard/CHDK/LUALIB/CMFRAME.LUA', import.meta.url)), 'utf8');
const prelude = `
rawop = {
  get_jpeg_left=function() return ${CAM.jl} end, get_jpeg_top=function() return ${CAM.jt} end,
  get_jpeg_width=function() return ${CAM.jw} end, get_jpeg_height=function() return ${CAM.jh} end,
  get_white_level=function() return ${CAM.white} end, get_black_level=function() return ${CAM.black} end,
  fill_rect=function(x,y,w,h,v) __rect(x,y,w,h,v) end,
  fill_rect_rgbg=function(x,y,w,h,r,g,b,g2) __rgbg(x,y,w,h,r,g,b) end,
}
`;

lua.lua_pushjsfunction(L, (L) => {
  const n = [1, 2, 3, 4, 5].map((i) => lua.lua_tonumber(L, i));
  const [x, y, w, h, v] = n;
  if (x % 2 || y % 2 || w % 2 || h % 2) {
    process.stderr.write(`WARN odd rect (breaks Bayer alignment): ${n}\n`);
  }
  rects.push([x - CAM.jl, y - CAM.jt, w, h, v === CAM.white ? 'white' : v === CAM.black ? 'black' : String(v)]);
  return 0;
});
lua.lua_setglobal(L, to_luastring('__rect'));
lua.lua_pushjsfunction(L, (L) => {
  const [x, y, w, h, r, g, b] = [1, 2, 3, 4, 5, 6, 7].map((i) => lua.lua_tonumber(L, i));
  const f = (v) => Math.round(((v - CAM.black) / (CAM.white - CAM.black)) * 1000);
  rects.push([Math.floor(x / 2) * 2 - CAM.jl, Math.floor(y / 2) * 2 - CAM.jt, Math.floor(w / 2) * 2, Math.floor(h / 2) * 2, `raw:${f(r)},${f(g)},${f(b)}`]);
  return 0;
});
lua.lua_setglobal(L, to_luastring('__rgbg'));

const toLuaTable = (o) => '{' + Object.entries(o).map(([k, v]) =>
  `${k}=${typeof v === 'string' ? JSON.stringify(v) : typeof v === 'object' ? toLuaTable(v) : v}`).join(',') + '}';

// optional sticker: opts.sticker = "DAISY" -> loaded from sdcard/CHDK/DATA/STK/DAISY.STK
const stickerName = opts.sticker; delete opts.sticker;
let stkText = 'nil';
if (stickerName) {
  const t = readFileSync(fileURLToPath(new URL(`../sdcard/CHDK/DATA/STK/${stickerName}.STK`, import.meta.url)), 'utf8');
  stkText = JSON.stringify(t);
}
// art frames: the file the camera streams (sdcard/CHDK/DATA/FRM/*.STK)
let artText = 'nil';
// art frames: the file the camera streams (sdcard/CHDK/DATA/FRM/*.STK)
const ART_FILE = { receipt: 'RECEIPT.STK', viewfinder: 'VIEWFIND.STK', strip: 'STRIP.STK' }[opts.style];
if (ART_FILE) {
  artText = JSON.stringify(readFileSync(fileURLToPath(new URL(`../sdcard/CHDK/DATA/FRM/${ART_FILE}`, import.meta.url)), 'utf8'));
}
const colorsSrc = readFileSync(fileURLToPath(new URL('../sdcard/CHDK/LUALIB/CMCOLOR.LUA', import.meta.url)), 'utf8');
const chunk = `${prelude}
local STK = ${stkText}
local ART = ${artText}
io = { open = function(path)
  local text = STK
  if string.find(path, "FRM/", 1, true) then text = ART end
  if not text then return nil end
  local it = string.gmatch(text, "([^\\r\\n]+)")
  return { lines = function() return it end, read = function() return it() end, close = function() end } end }
local M = (function() ${src} end)()
local colours = (function() ${colorsSrc} end)().model
local o = ${toLuaTable(opts)}
if STK then o.sticker = M.load_sticker("x") end
if STK or ART or o.style == "cinestill" then
  o.sticker_lookup = function(n)
    if n == "WHITE" then return "W" end
    if n == "BLACK" then return "K" end
    for i = 1, #colours do if colours[i].name == n then return colours[i].c end end
    return "W"
  end
end
M.stamp(o)`;

if (lauxlib.luaL_dostring(L, to_luastring(chunk)) !== 0) {
  console.error('Lua error:', lua.lua_tojsstring(L, -1));
  process.exit(1);
}
console.log(JSON.stringify({ jpeg: { w: CAM.jw, h: CAM.jh }, rects }));

--[[
@title Colour calibration
@chdk_version 1.4
@param a White balance to measure
@default a 1
@values a Auto Daylight Cloudy Tungsten
]]

-- COLOUR CALIBRATION for CanonMod frame colours.
-- Paints a 216-patch colour chart into ONE photo. On the Mac:
--   python3 tools/colors.py calibrate IMG_xxxx.JPG --wb <same WB as here>
-- Layout MUST match tools/colors.py (LEVELS, 18x13 cells, inset 20).
-- Point the camera at anything (the chart covers the whole photo), P mode.

local LEVELS = { 0, 80, 200, 350, 550, 1000 }
local COLS, ROWS, INSET = 18, 13, 20
local WB = ({ [0] = 0, 1, 2, 3 })[a] or 1
local LOG = "A/CHDK/LOGS/CALTEST.TXT"
pcall(os.mkdir, "A/CHDK/LOGS")
local function log(m)
  print(m)
  local f = io.open(LOG, "a"); if f then f:write(m, "\n"); f:close() end
end

local props = require "propcase"
if not get_mode() then
  set_record(true)
  local t = 0
  while not get_mode() and t < 5000 do sleep(100); t = t + 100 end
end
if not get_raw_support() then log("STOP: no raw data. Use P mode."); return end

local old_wb, old_mc = get_prop(props.WB_MODE), get_prop(props.MY_COLORS)
set_prop(props.WB_MODE, WB)
set_prop(props.MY_COLORS, 0)            -- My Colors off: measure the plain pipeline
log("---- caltest wb=" .. WB .. " (was " .. old_wb .. "), exp=" .. get_exp_count())

hook_raw.set(30000)
log("Armed. Press the shutter...")
exit_alt()
local t = 0
while not hook_raw.is_ready() do
  sleep(10); t = t + 10
  if t > 120000 then log("STOP: timed out"); hook_raw.set(0); return end
end

local ok, err = pcall(function()
  require "rawoplib"
  local jl, jt = rawop.get_jpeg_left(), rawop.get_jpeg_top()
  local jw, jh = rawop.get_jpeg_width(), rawop.get_jpeg_height()
  local wl, bl = rawop.get_white_level(), rawop.get_black_level()
  local span = wl - bl
  local cw, ch = jw / COLS, jh / ROWS
  local function cell(i, r, g, b)
    local c, row = i % COLS, i / COLS
    local x, y = jl + c * cw + INSET, jt + row * ch + INSET
    rawop.fill_rect_rgbg(x, y, cw - 2 * INSET, ch - 2 * INSET, r, g, b, g)
  end
  local n = #LEVELS
  for ri = 1, n do for gi = 1, n do for bi = 1, n do
    local i = ((ri - 1) * n + (gi - 1)) * n + (bi - 1)
    cell(i, bl + span * LEVELS[ri] / 1000, bl + span * LEVELS[gi] / 1000, bl + span * LEVELS[bi] / 1000)
  end end end
  cell(n * n * n, wl, wl, wl)           -- white reference
  cell(n * n * n + 1, bl, bl, bl)       -- black reference
  log("painted " .. (n * n * n + 2) .. " patches, jpeg " .. jw .. "x" .. jh .. " white=" .. wl .. " black=" .. bl)
end)
if not ok then log("ERROR: " .. tostring(err)) end
hook_raw.continue()
hook_raw.set(0)
sleep(3000)
set_prop(props.WB_MODE, old_wb)
set_prop(props.MY_COLORS, old_mc)
log("done. photo number " .. get_exp_count() .. ". Run: python3 tools/colors.py calibrate IMG_" ..
    string.format("%04d", get_exp_count()) .. ".JPG --wb " .. WB)

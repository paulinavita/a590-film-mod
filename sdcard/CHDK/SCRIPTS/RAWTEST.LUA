--[[
@title Raw bar test
@chdk_version 1.4
]]

-- THE BAR TEST: does painting into the raw buffer show up in the A590's JPEG?
-- Run it, take ONE photo of anything, then open the JPEG on a computer.
--   White bar top + black bar bottom -> in-camera borders/date work
--   Photo looks normal               -> keep border/date in the phone app
--
-- Every step is written to A/CHDK/LOGS/RAWTEST.TXT so we can see what happened.

local LOG = "A/CHDK/LOGS/RAWTEST.TXT"
pcall(os.mkdir, "A/CHDK/LOGS")

local function log(msg)
  print(msg)
  local f = io.open(LOG, "a")
  if f then f:write(get_tick_count(), " ", msg, "\n"); f:close() end
end

log("---- bar test start, exp_count=" .. get_exp_count())
log("mode record=" .. tostring(get_mode()) .. " alt=" .. tostring(get_alt_mode()))

local rs = get_raw_support()
log("raw_support=" .. tostring(rs))
if not rs then
  log("STOP: no raw data in this mode. Use P mode, no digital zoom.")
  return
end

hook_raw.set(30000)
log("hook armed. Press shutter now...")
exit_alt()

local t = 0
while not hook_raw.is_ready() do
  sleep(10); t = t + 10
  if t > 120000 then
    log("STOP: timed out, hook never fired (hook count=" .. hook_raw.count() .. ")")
    hook_raw.set(0)
    return
  end
end
log("hook fired after " .. t .. "ms, count=" .. hook_raw.count())

local ok, err = pcall(function()
  local jl, jt = rawop.get_jpeg_left(), rawop.get_jpeg_top()
  local jw, jh = rawop.get_jpeg_width(), rawop.get_jpeg_height()
  local wl, bl = rawop.get_white_level(), rawop.get_black_level()
  log("raw " .. rawop.get_raw_width() .. "x" .. rawop.get_raw_height() ..
      " jpeg area " .. jl .. "," .. jt .. " " .. jw .. "x" .. jh ..
      " white=" .. wl .. " black=" .. bl .. " bpp=" .. rawop.get_bits_per_pixel())
  local cx, cy = jl + jw / 2, jt + jh / 2
  log("centre pixel before=" .. rawop.get_pixel(cx, cy))
  local bar = jh / 6; bar = bar - bar % 2
  rawop.fill_rect(jl, jt, jw, bar, wl)                 -- white bar top
  rawop.fill_rect(jl, jt + jh - bar, jw, bar, bl)      -- black bar bottom
  rawop.fill_rect(cx - 200, cy - 200, 400, 400, wl)    -- white square centre
  log("centre pixel after=" .. rawop.get_pixel(cx, cy) .. " (should be " .. wl .. ")")
end)
if not ok then log("ERROR while painting: " .. tostring(err)) end

hook_raw.continue()
hook_raw.set(0)

local n0 = get_exp_count()
sleep(3000)
log("done. exp_count now=" .. get_exp_count() .. " (was " .. n0 .. ")")
log("Check the newest photo for bars + centre square.")

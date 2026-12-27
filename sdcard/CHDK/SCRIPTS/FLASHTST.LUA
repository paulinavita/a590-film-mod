--[[
@title Flash level test
@chdk_version 1.4
]]

-- FLASH LEVEL TEST: does the A590 follow a flash strength set by a script, in P mode?
-- Point the camera at the same thing, 1.5 to 2 m away, in a dim room. Run it once:
-- it takes 5 photos by itself, changing only the flash:
--   1 = automatic (today)   2 = low   3 = medium   4 = high   5 = automatic, 2 stops weaker
-- Every step is written to A/CHDK/LOGS/FLASHTST.TXT. All settings are put back at the end.

local props = require "propcase"
local LOG = "A/CHDK/LOGS/FLASHTST.TXT"
pcall(os.mkdir, "A/CHDK/LOGS")

local function log(msg)
  print(msg)
  local f = io.open(LOG, "a")
  if f then f:write(get_tick_count(), " ", msg, "\n"); f:close() end
end

local P_MODE, P_ADJ, P_OUT = props.FLASH_MODE, props.FLASH_ADJUST_MODE, props.FLASH_MANUAL_OUTPUT
local P_COMP = 127                       -- flash compensation, 96 per stop (not named by CHDK: checked below)

log("---- flash test start, exp_count=" .. get_exp_count() .. " batt=" .. get_vbatt())
if not get_mode() then log("STOP: slide the switch to camera mode first."); return end
if not (P_MODE and P_ADJ and P_OUT) then log("STOP: this CHDK has no names for the flash settings."); return end

local old = { mode = get_prop(P_MODE), adj = get_prop(P_ADJ), out = get_prop(P_OUT), comp = get_prop(P_COMP) }
log("before: shooting mode=" .. get_prop(props.SHOOTING_MODE) .. " flash=" .. old.mode .. " adj=" .. old.adj ..
    " out=" .. old.out .. " comp=" .. old.comp)
local comp_ok = old.comp >= -192 and old.comp <= 192     -- anything else is not a compensation value: leave it

local function wait_for(cond, ms)
  local t0 = get_tick_count()
  while not cond() and get_tick_count() - t0 < ms do sleep(20) end
  return cond()
end

local function shoot_one(name, adj, out, comp)
  set_prop(P_MODE, 1)                    -- flash always on
  set_prop(P_ADJ, adj)
  if out then set_prop(P_OUT, out) end
  if comp_ok then set_prop(P_COMP, comp or 0) end
  sleep(200)
  local before = get_exp_count()
  press("shoot_half")
  wait_for(get_shooting, 3000)
  -- the A590 only reports "flash ready" while half-pressed
  local ready = wait_for(function() local r = get_flash_ready(); return r == true or r == 1 end, 12000)
  sleep(4000)                            -- "ready" comes on a partial charge: give every shot the same full one
  local now = " adj=" .. get_prop(P_ADJ) .. " out=" .. get_prop(P_OUT) .. " comp=" .. get_prop(P_COMP) ..
              " tv=" .. get_prop(props.TV)
  press("shoot_full_only")
  sleep(200)
  release("shoot_full_only")
  release("shoot_half")
  local done = wait_for(function() return get_exp_count() ~= before end, 10000)
  wait_for(function() return not get_shooting() end, 5000)
  sleep(1500)
  log(name .. ": photo=" .. (done and get_exp_count() or "NONE") .. " ready=" .. tostring(ready) .. now ..
      " batt=" .. get_vbatt())
end

shoot_one("1 automatic", 0)
shoot_one("2 low", 1, 0)
shoot_one("3 medium", 1, 1)
shoot_one("4 high", 1, 2)
if comp_ok then shoot_one("5 automatic -2 stops", 0, nil, -192) else log("5 skipped: setting 127 is not compensation") end

set_prop(P_MODE, old.mode)
set_prop(P_ADJ, old.adj)
set_prop(P_OUT, old.out)
if comp_ok then set_prop(P_COMP, old.comp) end
log("done, settings put back. Load CANONMOD.LUA again.")

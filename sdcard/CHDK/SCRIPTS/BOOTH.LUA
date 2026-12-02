--[[
@title Wedding Booth
@param a Countdown seconds
@default a 3
@range a 1 10
@param b Shots per press
@default b 3
@range b 1 6
@param c Gap between shots (x100ms)
@default c 10
@range c 3 50
@param d Lock focus at start (0/1)
@default d 1
@range d 0 1
@param e Countdown LED (-1 = off)
@default e -1
@range e -1 15
@param f SET key also triggers (0/1)
@default f 1
@range f 0 1
@param g Low battery warn (mV)
@default g 2300
@range g 0 5000
]]

-- Wedding photobooth loop for Canon PowerShot A550 + CHDK.
--
-- Trigger: the big arcade button closes +5V onto the camera's USB port
-- (CHDK menu > Remote parameters > Enable Remote = ON). The SET key works
-- too (param f) so you can test without the button.
--
-- Per press: beep countdown -> N shots -> "ready" beep.
-- To exit: press the camera's own shutter button (CHDK stops the script).
--
-- Not done here on purpose (set them in the Canon menus instead, they stick):
--   * Auto Power Down OFF   (Setup menu)  -- otherwise the camera sleeps
--   * Flash ON (forced)     (flash button, in P mode)
--   * My Colors recipe      (FUNC menu)   -- see README "Recipes"
--   * Review OFF            (Rec menu)    -- faster turnaround

countdown   = a
shots       = b
gap_ms      = c * 100
lock_focus  = (d == 1)
led         = e
allow_set   = (f == 1)
low_batt_mv = g

-- Sound ids (CHDK play_sound): 0 startup, 1 shutter, 2 button, 3 self-timer, 4 short, 5 AF, 6 error
SND_TICK  = 3
SND_GO    = 4
SND_READY = 0
SND_ERR   = 6

function led_set(on)
  if led >= 0 then set_led(led, on and 1 or 0) end
end

-- USB remote pressed? get_usb_power(1) = current USB power state on CHDK 1.4+.
-- If your build behaves differently, see README > Troubleshooting.
function usb_pressed()
  local ok, v = pcall(get_usb_power, 1)
  return ok and v ~= nil and v > 0
end

function wait_release()
  local t = 0
  while usb_pressed() and t < 5000 do sleep(20); t = t + 20 end
end

function battery_ok()
  if low_batt_mv <= 0 then return true end
  local mv = get_vbatt()
  if mv > 0 and mv < low_batt_mv then
    print("LOW BATTERY " .. mv .. "mV - swap AAs!")
    play_sound(SND_ERR)
    return false
  end
  return true
end

function status()
  cls()
  print("== TIL DEATH DO US PART ==")
  print("Press the button!")
  print("Shots so far: " .. get_exp_count())
end

function wait_trigger()
  status()
  local idle = 0
  while true do
    wait_click(50)
    if allow_set and is_key("set") then return end
    if usb_pressed() then return end
    idle = idle + 50
    if idle >= 60000 then            -- once a minute: battery check
      idle = 0
      if battery_ok() then status() end
    end
  end
end

function do_countdown()
  for i = countdown, 1, -1 do
    cls()
    print("")
    print("        " .. i .. " ...")
    play_sound(SND_TICK)
    led_set(true);  sleep(500)
    led_set(false); sleep(500)
  end
  cls()
  print("        SMILE!")
  play_sound(SND_GO)
end

function shoot_one()
  shoot()                          -- blocks until the shot is taken
  local t = 0                      -- then wait until it's fully done
  while get_shooting() and t < 10000 do sleep(20); t = t + 20 end
end

function do_session()
  do_countdown()
  for n = 1, shots do
    shoot_one()
    if n < shots then
      cls(); print("  " .. (n + 1) .. " of " .. shots .. " - hold it!")
      sleep(gap_ms)
    end
  end
  play_sound(SND_READY)
end

-- ---------------------------------------------------------------- main
if get_mode() ~= true then
  -- get_mode(): true = record mode. Switch out of playback if needed.
  set_record(true)
  local t = 0
  while get_mode() ~= true and t < 5000 do sleep(100); t = t + 100 end
end

if lock_focus then
  -- Put someone (or a sign) on the tape mark ~1.5 m away when starting.
  cls(); print("Focusing on the tape mark...")
  press("shoot_half")
  local t = 0
  repeat sleep(20); t = t + 20 until get_shooting() or t > 3000
  set_aflock(1)
  release("shoot_half")
  sleep(300)
end

battery_ok()

while true do
  wait_trigger()
  do_session()
  wait_release()
end

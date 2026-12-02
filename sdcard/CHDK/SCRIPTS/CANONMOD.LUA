--[[
@title CanonMod
@chdk_version 1.4
@param a Boot screen
@default a 1
@range a 0 1
@param b Disposable roll
@default b 0
@values b Off 24 27 36
@param c Auto-set camera colours
@default c 1
@range c 0 1
@param d In-camera frame+date
@default d 1
@range d 0 1
@param e Border frame size (%)
@default e 3
@range e 1 10
@param f Date stamp
@default f 1
@values f Off On
@param g Starting frame
@default g 0
@values g Recipe Film Instax Cinema Stamp Rounded Border Half None Wedding Bars
@param h Auto-start shooting (sec)
@default h 5
@range h 0 30
]]

-- CanonMod for Canon PowerShot A590 IS (CHDK 1.6.x, propset 2)
--
--  GUEST FLOW
--    power on -> boot screen -> film screen -> shooting starts by itself
--    after a few seconds (or SET / shutter). Then just shoot.
--    MENU / SET / PRINT while shooting = back to the film screen.
--
--  PLAYBACK SLIDER: in playback the mod steps aside (Canon's photo viewer works
--  normally). Sliding back to camera re-applies the recipe and resumes.
--  The mod never forces the slider (no set_record): it reads it and follows.
--
--  ONE MODE: in camera mode the script keeps every button (CHDK ALT mode).
--  It takes the photos itself (half-press = focus, full = shoot), so Canon's
--  own menu can never pop up by accident. Zoom lever still zooms.
--
--  FILM SCREEN            < >  film      ZOOM  jump group
--                         ^ v  frame     SET/shutter  shoot    MENU  more
--  MORE (MENU)            colour, sticker, date, new roll, quit
--
--  UI rules (from testing on the camera):
--    * redraw only the part that changed (full redraws are slow -> missed keys)
--    * no beeps while navigating (play_sound blocks the script)
--    * every on-screen message is cleared again (no leftover junk)
--
--  NOTE: CHDK Lua numbers are integers only. No decimals anywhere.

local recipes = require "cmrecipe"
local frame   = require "cmframe"
local colors  = require "cmcolor"
local props   = require "propcase"

local SHOW_BOOT    = (a == 1)
local ROLL_LEN     = ({ [0] = 0, 24, 27, 36 })[b] or 0
local AUTO_COLOR   = (c == 1)
local RAW_STAMP    = (d == 1)
local BORDER_PCT   = e
local DATE_DEFAULT = f
local DESIGN_DEFAULT = g or 0
local AUTO_SECS    = h

-- CHDK script colours (256 + index): see core/gui_draw.h
local TRANSP, BLACK, WHITE, RED, GREEN, GREY, YELLOW = 256, 257, 258, 259, 262, 268, 271
local RED_DK, GREY_DK, GREY_LT, YELLOW_DK = 260, 269, 270, 272

local STATE_FILE = "A/CHDK/DATA/CANONMOD.TXT"
local LOG_FILE   = "A/CHDK/LOGS/ROLL.CSV"
local STK_DIR    = "A/CHDK/DATA/STK/"
local CLOCK_FILE = "A/CHDK/DATA/CMCLOCK.TXT"   -- "Y M D h m s": last known good time

local SW, SH = 360, 240
pcall(function() SW = get_gui_screen_width(); SH = get_gui_screen_height() end)

-- ------------------------------------------------------------ groups
local GROUPS = { "Warm", "Vivid", "Muted", "Cool", "Black & White" }
local GROUP_TAB = { Warm = "WARM", Vivid = "VIVID", Muted = "MUTED", Cool = "COOL", ["Black & White"] = "B&W" }

local function group_of(i) return recipes[i].group or "Warm" end
local function group_index(name)
  for i = 1, #GROUPS do if GROUPS[i] == name then return i end end
  return 1
end
-- position of recipe i inside its group: n, total
local function pos_in_group(i)
  local g, n, total = group_of(i), 0, 0
  for k = 1, #recipes do
    if recipes[k].group == g then
      total = total + 1
      if k <= i then n = n + 1 end
    end
  end
  return n, total
end
local function first_of_group(gi)
  for k = 1, #recipes do if recipes[k].group == GROUPS[gi] then return k end end
  return nil
end

-- ------------------------------------------------------------ stickers
local STICKERS = { }                 -- names from DATA/STK/INDEX.TXT
do
  local fi = io.open(STK_DIR .. "INDEX.TXT", "r")
  if fi then
    for line in fi:lines() do
      local n = string.match(line, "^(%u[%u%d]*)")
      if n then STICKERS[#STICKERS + 1] = n end
    end
    fi:close()
  end
end
local sticker_cache = { name = nil, data = nil }

-- ------------------------------------------------------------ state
local BOOT_RECIPE = "party"                      -- film selected at every power-on
local st = { recipe = 1, roll = 1, shot = 0, date = DATE_DEFAULT, design = DESIGN_DEFAULT, paper = 0, sticker = 0,
             halfprint = 1, hwait = 0, hpair = 0,    -- hwait: an A is waiting for its B
             curves = 1 }                            -- film tone curve (CHDK custom RGB curve) on/off

local function load_state()
  local fh = io.open(STATE_FILE, "r")
  if not fh then return end
  local r, roll, shot, dt, ds, pp, sk, hp = fh:read("*n", "*n", "*n", "*n", "*n", "*n", "*n", "*n")
  if hp == 0 or hp == 1 then st.halfprint = hp end
  local hw, hn = fh:read("*n", "*n")
  if hw == 0 or hw == 1 then st.hwait = hw end
  if hn and hn >= 0 then st.hpair = hn end
  local cv = fh:read("*n")
  if cv == 0 or cv == 1 then st.curves = cv end
  fh:close()
  if r and r >= 1 and r <= #recipes then st.recipe = r end
  if roll then st.roll = roll end
  if shot then st.shot = shot end
  if dt == 0 or dt == 1 then st.date = dt end
  if ds and ds >= 0 and ds <= #frame.DESIGNS then st.design = ds end
  if pp and pp >= 0 then st.paper = pp end
  if sk and sk >= 0 and sk <= #STICKERS then st.sticker = sk end
end

local function save_state()
  pcall(os.mkdir, "A/CHDK/DATA")
  local fh = io.open(STATE_FILE, "w")
  if fh then
    fh:write(st.recipe, "\n", st.roll, "\n", st.shot, "\n", st.date, "\n",
             st.design, "\n", st.paper, "\n", st.sticker, "\n", st.halfprint, "\n",
             st.hwait, "\n", st.hpair, "\n", st.curves, "\n")
    fh:close()
  end
end

-- Film tone: CHDK applies a custom RGB curve (A/CHDK/CURVES/CMnn.CVF, made by
-- tools/build_curves.py) to the raw data of every shot, in C, after our frame
-- painting. The user's own CHDK curve setting is put back on QUIT.
local CURVE_DIR = "A/CHDK/CURVES/"
local curve_prev = nil
local function apply_curve()
  if not curve_prev then
    local ok1, state = pcall(get_curve_state)
    local ok2, file = pcall(get_curve_file)
    curve_prev = { state = ok1 and state or 0, file = ok2 and file or "" }
  end
  local r = recipes[st.recipe]
  if (st.curves == 1 or r.locked) and r.curve then
    pcall(set_curve_file, CURVE_DIR .. r.curve)
    pcall(set_curve_state, 1)                      -- 1 = custom curve
  else
    pcall(set_curve_state, 0)
  end
end
local function restore_curve()
  if not curve_prev then return end
  if curve_prev.file and curve_prev.file ~= "" then pcall(set_curve_file, curve_prev.file) end
  pcall(set_curve_state, curve_prev.state or 0)
end

local function log_shot(file_no, half)
  pcall(os.mkdir, "A/CHDK/LOGS")
  local exists = io.open(LOG_FILE, "r")
  if exists then exists:close() end
  local fh = io.open(LOG_FILE, "a")
  if not fh then return end
  if not exists then fh:write("file_no,recipe,roll,shot,half\n") end
  fh:write(string.format("%d,%s,%d,%d,%s\n", file_no, recipes[st.recipe].id, st.roll, st.shot, half or ""))
  fh:close()
end

-- timings for field tests: A/CHDK/LOGS/CMHALF.LOG
local function half_log(line)
  local ok, mv = pcall(get_vbatt)               -- battery voltage (mV) with every line
  local fh = io.open("A/CHDK/LOGS/CMHALF.LOG", "a")
  if fh then fh:write(line, string.format(" | batt %dmV", ok and mv or 0), "\n"); fh:close() end
end

-- ------------------------------------------------------------ helpers
local function clock_ok() return get_time("Y") >= 2025 end

-- ------------------------------------------------------------ clock keeping
-- The A590's clock battery is flat, so Canon forgets the date at power-off.
-- The mod remembers the last good time on the card (set from the Mac by
-- tools/sdcard.sh, or from Canon's own date screen) and puts it back.
local last_clock_save = 0

local function save_clock()
  if not clock_ok() then return end
  local fh = io.open(CLOCK_FILE, "w")
  if fh then
    fh:write(get_time("Y"), " ", get_time("M"), " ", get_time("D"), " ",
             get_time("h"), " ", get_time("m"), " ", get_time("s"), "\n")
    fh:close()
  end
  last_clock_save = get_tick_count()
end

local function restore_clock()
  if clock_ok() then return false end
  local fh = io.open(CLOCK_FILE, "r")
  if not fh then return false end
  local Y, M, D, hh, mm, ss = fh:read("*n", "*n", "*n", "*n", "*n", "*n")
  fh:close()
  if not (Y and Y >= 2025 and M and D and hh and mm and ss) then return false end
  pcall(set_clock, Y, M, D, hh, mm, ss)
  return clock_ok()
end

local function tick_clock()                      -- call often; saves once a minute
  if get_tick_count() - last_clock_save > 60000 then save_clock() end
end

local function locked() return recipes[st.recipe].locked end   -- film with a fixed look (CineStill)

local function frame_style()
  if locked() then return recipes[st.recipe].frame end
  if st.design > 0 then return frame.DESIGNS[st.design] end
  return recipes[st.recipe].frame or "film"
end

local function palette()
  local wb = props.WB_MODE and get_prop(props.WB_MODE)
  return (wb and colors.by_wb[wb]) or colors.model
end

local function paper_count()                     -- frame-only colours (hidden) are last: not offered
  local pal, n = palette(), 0
  for i = 1, #pal do if not pal[i].hidden then n = i end end
  return n
end

local function paper_entry()
  local pal = palette()
  if st.paper < 1 or st.paper > paper_count() then st.paper = 0; return nil end
  return pal[st.paper]
end

local function colour_lookup(name)
  if name == "WHITE" then return "W" end
  if name == "BLACK" then return "K" end
  local pal = palette()
  for i = 1, #pal do if pal[i].name == name then return pal[i].c end end
  return "W"
end

local function sticker_name()
  if st.sticker < 1 or st.sticker > #STICKERS then return nil end
  return STICKERS[st.sticker]
end

local function sticker_data()
  local n = sticker_name()
  if not n then return nil end
  if sticker_cache.name ~= n then
    sticker_cache.name = n
    sticker_cache.data = frame.load_sticker(STK_DIR .. n .. ".STK")
  end
  return sticker_cache.data
end

local FRAME_NAMES = { film = "FILM STRIP", instax = "INSTAX", cinema = "CINEMA", stamp = "STAMP",
                      rounded = "ROUNDED", border = "BORDER", half = "HALF FRAME", none = "NO FRAME",
                      wedding = "WEDDING", bars = "WHITE BARS", cinestill = "CINESTILL (FIXED)" }

-- HALF FRAME: every exposure is one portrait half (A, B, A, B...). Two halves
-- make one frame, so a roll holds twice as many exposures.
local function is_half() return frame_style() == "half" end
local function roll_len() if is_half() then return ROLL_LEN * 2 end return ROLL_LEN end
-- frame number + letter of the NEXT exposure in this roll
-- Half frames have their OWN counter: the first half frame is always A, the
-- next always B, whatever the roll count was when you switched to half frame.
local function half_pos()
  if st.hwait == 1 then return st.hpair, "B" end
  return st.hpair + 1, "A"
end

-- ------------------------------------------------------------ drawing primitives
local function fill(x1, y1, x2, y2, col) draw_rect_filled(x1, y1, x2, y2, col, col) end

local function text_c(y, s, fg, bg, scale)       -- centred text
  scale = scale or 1
  local x = (SW - string.len(s) * 8 * scale) / 2
  if x < 0 then x = 0 end
  draw_string(x, y, s, fg, bg or BLACK, scale)
end

-- little filled triangles instead of "<" ">" text (clearer, language-free)
local function tri(x, y, dir, col)               -- dir: "l" "r" "u" "d", size 10
  for i = 0, 5 do
    if dir == "l" then draw_line(x + i, y + 5 - i, x + i, y + 5 + i, col)
    elseif dir == "r" then draw_line(x + 5 - i, y + 5 - i, x + 5 - i, y + 5 + i, col)
    elseif dir == "u" then draw_line(x + 5 - i, y + i, x + 5 + i, y + i, col)
    else draw_line(x + 5 - i, y + 5 - i, x + 5 + i, y + 5 - i, col) end
  end
end

local function clear_all()                       -- leave no junk behind
  -- draw_* paints straight into the screen buffers and draw_clear only asks Canon
  -- to redraw its own bits: the boot rings stayed in a buffer and came back in
  -- playback. Wipe the whole screen see-through (twice: the A590 swaps buffers).
  fill(0, 0, SW, SH, TRANSP)
  sleep(60)
  fill(0, 0, SW, SH, TRANSP)
  draw_clear()
  sleep(30)
  draw_clear()
end

-- mini picture of the frame design (48x36 at x,y): what the photo will look like
local function frame_icon(x, y, style, paper_dark)
  local pc = paper_dark and BLACK or WHITE
  local hole = paper_dark and WHITE or BLACK
  draw_rect(x - 2, y - 2, x + 50, y + 38, GREY_DK) -- outline: visible even for black frames
  fill(x, y, x + 48, y + 36, GREY)               -- "the photo"
  fill(x + 14, y + 12, x + 34, y + 26, GREY_LT)
  if style == "film" then
    fill(x, y, x + 48, y + 6, pc); fill(x, y + 30, x + 48, y + 36, pc)
    for k = 0, 3 do fill(x + 4 + k * 12, y + 2, x + 8 + k * 12, y + 4, hole); fill(x + 4 + k * 12, y + 32, x + 8 + k * 12, y + 34, hole) end
  elseif style == "instax" then
    fill(x, y, x + 48, y + 3, pc); fill(x, y + 27, x + 48, y + 36, pc)
    fill(x, y, x + 3, y + 36, pc); fill(x + 45, y, x + 48, y + 36, pc)
  elseif style == "cinema" then
    fill(x, y, x + 48, y + 7, pc); fill(x, y + 29, x + 48, y + 36, pc)
  elseif style == "cinestill" then                 -- black film strip, dark holes, yellow edge print
    fill(x, y, x + 48, y + 7, BLACK); fill(x, y + 29, x + 48, y + 36, BLACK)
    for k = 0, 3 do draw_rect(x + 3 + k * 12, y + 3, x + 9 + k * 12, y + 6, RED_DK); draw_rect(x + 3 + k * 12, y + 30, x + 9 + k * 12, y + 33, RED_DK) end
    fill(x + 30, y, x + 46, y + 1, YELLOW); fill(x + 4, y + 35, x + 10, y + 36, YELLOW)
  elseif style == "bars" then                      -- white bars top and bottom
    fill(x, y, x + 48, y + 3, pc); fill(x, y + 33, x + 48, y + 36, pc)
  elseif style == "half" then
    fill(x, y, x + 10, y + 36, pc); fill(x + 38, y, x + 48, y + 36, pc)
    draw_line(x + 24, y, x + 24, y + 36, pc)
  elseif style == "wedding" then                   -- red / green / blue ribbons + gold title
    fill(x, y, x + 48, y + 5, WHITE); fill(x, y + 31, x + 48, y + 36, WHITE)
    fill(x, y, x + 5, y + 36, RED); fill(x + 43, y, x + 48, y + 36, GREEN)
    fill(x + 14, y + 1, x + 34, y + 5, YELLOW)
    for k = 0, 4 do fill(x + 12 + k * 6, y + 30, x + 14 + k * 6, y + 34, BLACK) end
  elseif style == "stamp" or style == "rounded" or style == "border" then
    fill(x, y, x + 48, y + 3, pc); fill(x, y + 33, x + 48, y + 36, pc)
    fill(x, y, x + 3, y + 36, pc); fill(x + 45, y, x + 48, y + 36, pc)
    if style == "stamp" then
      for k = 0, 5 do draw_pixel(x + 4 + k * 8, y, hole); draw_pixel(x + 4 + k * 8, y + 36, hole) end
    end
  end
end

-- ------------------------------------------------------------ boot screen
local TAGLINES = {
  "loading film... stretch first", "no pain, no grain", "shoot now, physio later",
  "warm up complete. say cheese", "every frame a PR", "rest, ice, compress, expose",
}

-- sticker art (CHDK/DATA/STK/*.STK, run-length rows) drawn on the SCREEN:
-- photo colour names -> nearest CHDK screen colour
local SCREEN_COL = { BLACK = BLACK, WHITE = WHITE, MUSTARD = YELLOW, CREAM = YELLOW_LT, GOLD = YELLOW }
local function draw_stk_screen(stk, x, y, cell)
  -- runs that repeat on the next rows are drawn as one tall block (fewer fills)
  local r, at = stk.runs, {}
  for k = 1, #r, 4 do at[r[k] .. "," .. r[k + 1] .. "," .. r[k + 2] .. "," .. r[k + 3]] = true end
  for k = 1, #r, 4 do
    local row, cx, w, ci = r[k], r[k + 1], r[k + 2], r[k + 3]
    local tail = "," .. cx .. "," .. w .. "," .. ci
    if not at[(row - 1) .. tail] then
      local rows = 1
      while at[(row + rows) .. tail] do rows = rows + 1 end
      local c = SCREEN_COL[stk.cols[ci]] or YELLOW
      local x1, y1 = x + cx * cell, y + row * cell
      fill(x1, y1, x1 + w * cell - 1, y1 + rows * cell - 1, c)
    end
  end
end

-- the boot picture (DATA/BOOT.BIN, made by tools/boot_image.py from
-- frame/bootscreen/final.jpeg): drawn in one go by the CanonMod build of
-- _rawop.flt (tools/chdk/raw_merge.c "*SCREEN*"). CHDK only loads that module
-- inside raw_merge_start, hence start / draw / end. False with the stock module.
-- Canon swaps palette entries between playback and shooting mode, so each mode
-- has its own file; in shooting mode without BOOTR.BIN: no picture (rings instead).
local function boot_picture()
  local path = get_mode() and "A/CHDK/DATA/BOOTR.BIN" or "A/CHDK/DATA/BOOT.BIN"
  local f = io.open(path, "rb")
  if not f then return false end
  f:close()
  local ok, r = pcall(function()
    if not raw_merge_start(0) then return false end
    local yes = raw_merge_add_file("*SCREEN*?") and raw_merge_add_file("*SCREEN*|" .. path)
    raw_merge_end()
    return yes
  end)
  return ok and r == true
end

local KEYS = { "menu", "set", "print", "display", "left", "right", "up", "down",
               "zoom_in", "zoom_out", "shoot_half", "shoot_full" }
local function any_pressed()
  for i = 1, #KEYS do if is_pressed(KEYS[i]) then return KEYS[i] end end
  return nil
end

local function settle()
  local t = 0
  while any_pressed() and t < 3000 do sleep(10); t = t + 10 end
  sleep(60)
  for _ = 1, 10 do
    wait_click(1)
    if is_key("no_key") then break end
  end
end

-- boot: the wedding rings, CANONMOD, a joke line, a gold loading bar
local function boot_screen()
  -- wait for Canon to finish its own power-on repaint (it wiped a screen drawn
  -- earlier), then draw once; only the gold bar animates.
  settle()
  sleep(300)
  local t0 = get_tick_count()
  local tag = TAGLINES[(get_tick_count() % #TAGLINES) + 1]
  local bx1, bx2, by, bar_bg, bar_fg = 110, SW - 110, 222, GREY_DK, YELLOW
  local steps, step_ms = 8, 150
  local pic = boot_picture()
  if pic then                                        -- the wedding picture, full screen
    bx1, bx2, by, bar_bg, bar_fg = 140, SW - 140, 234, GREY_LT, RED
    steps, step_ms = 6, 80                           -- + one picture redraw (~320 ms) per step
  else                                               -- fallback: the gold rings
    local rings = frame.load_sticker(STK_DIR .. "RINGS.STK")
    fill(0, 0, SW, SH, BLACK)
    if rings then
      local cell = 2
      draw_stk_screen(rings, (SW - rings.w * cell) / 2, 12, cell)
    end
    text_c(148, "CANONMOD", WHITE, BLACK, 2)
    fill(SW / 2 - 10, 183, SW / 2 + 10, 185, YELLOW)
    text_c(192, tag, GREY_LT, BLACK, 1)
  end
  fill(bx1, by, bx2, by + 2, bar_bg)
  local drawn = get_tick_count() - t0
  for i = 1, steps do
    if pic and i > 1 then                            -- Canon keeps repainting bits of the screen
      boot_picture()                                 -- while it starts (live view, icons, the date
      fill(bx1, by, bx2, by + 2, bar_bg)             -- question): put the picture back every step
    end
    fill(bx1, by, bx1 + (bx2 - bx1) * i / steps, by + 2, bar_fg)
    sleep(step_ms)
  end
  half_log(string.format("boot screen draw %dms%s", drawn, pic and " (picture)" or ""))
end

-- ------------------------------------------------------------ FILM SCREEN: the film shelf
-- layout (360x240):  0-24 tabs | 28-124 canisters | 128 dots | 134 group
--                    150 film name | 184 description | 204 frame/date | 224 button hints
-- Each part has its own redraw so a key press only repaints what changed.
local Y_TABS, Y_CANS, Y_DOTS, Y_GROUP, Y_NAME, Y_DESC, Y_STATS, Y_HINT = 0, 28, 128, 134, 150, 184, 204, 224

local CAN_COL = { black = 257, white = 258, red = 259, red_dk = 260, red_lt = 261, green = 262,
  green_dk = 263, green_lt = 264, blue = 265, blue_dk = 266, blue_lt = 267, grey = 268,
  grey_dk = 269, grey_lt = 270, yellow = 271, yellow_dk = 272, yellow_lt = 273, magenta = 275 }

local function spaced(t)                          -- "WARM" -> "W A R M"
  return (string.gsub(string.upper(t), "(.)", "%1 "))
end

local function wrap_recipe(i)
  local n = #recipes
  while i < 1 do i = i + n end
  while i > n do i = i - n end
  return i
end

-- a film canister: centre x, top y, width, height; dim = a neighbour on the shelf
local function draw_can(cx, top, w, h, r, dim, notext)
  local hw = w / 2
  local band = CAN_COL[r.can] or YELLOW
  local body = GREY_LT
  if dim then body = GREY end                                         -- neighbours: own colour, duller metal
  fill(cx - w / 6, top - 4, cx + w / 6, top, GREY_DK)                  -- spool end
  fill(cx - hw + 2, top, cx + hw - 2, top + 4, GREY)                   -- top lip
  fill(cx - hw, top + 4, cx + hw, top + h - 4, body)                   -- metal body
  fill(cx - hw, top + 8, cx + hw, top + 8 + h / 6, band)               -- top label band
  fill(cx - hw, top + h - 8 - h / 8, cx + hw, top + h - 8, band)       -- bottom band
  fill(cx - hw + 2, top + h - 4, cx + hw - 2, top + h, GREY)           -- bottom lip
  if not dim and not notext then
    fill(cx - hw + 3, top + 6, cx - hw + 5, top + h - 6, WHITE)        -- shine
    local iso = string.format("%d", r.iso or 200)
    local sc = (string.len(iso) * 16 <= w - 8) and 2 or 1
    local tw = string.len(iso) * 8 * sc
    draw_string(cx - tw / 2, top + h / 2 - 8 * sc + 4, iso, BLACK, body, sc)
  end
end

local function draw_tabs()
  fill(0, Y_TABS, SW, Y_TABS + 25, BLACK)
  local cur = group_index(group_of(st.recipe))
  local labels, w = {}, 0
  for i = 1, #GROUPS do labels[i] = GROUP_TAB[GROUPS[i]]; w = w + string.len(labels[i]) * 8 + 18 end
  local x = (SW - w) / 2 + 9
  for i = 1, #GROUPS do
    local lw = string.len(labels[i]) * 8
    if i == cur then
      draw_string(x, Y_TABS + 3, labels[i], YELLOW, BLACK, 1)
      fill(x + lw / 2 - 6, Y_TABS + 21, x + lw / 2 + 6, Y_TABS + 23, YELLOW)   -- underline
    else
      draw_string(x, Y_TABS + 3, labels[i], GREY, BLACK, 1)
    end
    x = x + lw + 18
  end
end

local function draw_film()
  fill(0, Y_CANS - 6, SW, Y_STATS - 1, BLACK)
  local i = st.recipe
  -- the shelf: far neighbours, near neighbours, then the chosen film in front
  draw_can(30, Y_CANS + 40, 22, 40, recipes[wrap_recipe(i - 2)], true)
  draw_can(SW - 30, Y_CANS + 40, 22, 40, recipes[wrap_recipe(i + 2)], true)
  draw_can(98, Y_CANS + 24, 34, 60, recipes[wrap_recipe(i - 1)], true)
  draw_can(SW - 98, Y_CANS + 24, 34, 60, recipes[wrap_recipe(i + 1)], true)
  draw_can(SW / 2, Y_CANS + 4, 56, 88, recipes[i], false)
  tri(6, Y_CANS + 42, "l", GREY_LT)
  tri(SW - 12, Y_CANS + 42, "r", GREY_LT)
  -- position dots within the group
  local n, total = pos_in_group(st.recipe)
  local x = SW / 2 - (total * 10) / 2
  for k = 1, total do
    if k == n then fill(x, Y_DOTS, x + 8, Y_DOTS + 2, YELLOW)
    else fill(x + 3, Y_DOTS, x + 5, Y_DOTS + 2, GREY_DK) end
    x = x + 10
  end
  local r = recipes[i]
  text_c(Y_GROUP, spaced(GROUP_TAB[group_of(i)] or ""), YELLOW_DK, BLACK, 1)
  text_c(Y_NAME, r.name, WHITE, BLACK, 2)
  text_c(Y_DESC, r.tagline or "", GREY_LT, BLACK, 1)
end

local function draw_frame_row()
  fill(0, Y_STATS, SW, Y_HINT - 2, BLACK)
  local style = frame_style()
  local parts = {}
  local pe = (not locked()) and paper_entry() or nil
  if pe then parts[#parts + 1] = pe.name end
  if sticker_name() and not locked() then parts[#parts + 1] = sticker_name() end
  local frame_txt = FRAME_NAMES[style] or style
  if #parts > 0 then frame_txt = frame_txt .. " + " .. table.concat(parts, " + ") end
  local date_txt = (st.date == 1) and (clock_ok() and "ON" or "SET CLOCK") or "OFF"
  if locked() then date_txt = recipes[st.recipe].date and "ON" or "OFF" end
  local line = "FRAME " .. frame_txt .. "   DATE " .. date_txt
  if string.len(line) * 8 > SW - 8 then line = "FRAME " .. frame_txt end
  local x = (SW - string.len(line) * 8) / 2
  draw_string(x, Y_STATS, "FRAME", GREY, BLACK, 1)
  draw_string(x + 48, Y_STATS, string.sub(line, 7), WHITE, BLACK, 1)
end

-- one button hint: [KEY] label
local function hint(x, key, label, col, y)
  y = y or Y_HINT
  local kw = string.len(key) * 8 + 6
  draw_rect(x, y, x + kw, y + 15, GREY)
  draw_string(x + 3, y, key, GREY_LT, BLACK, 1)
  draw_string(x + kw + 4, y, label, col or GREY, BLACK, 1)
  return x + kw + 4 + string.len(label) * 8 + 10
end

local function hint_width(key, label) return string.len(key) * 8 + 6 + 4 + string.len(label) * 8 + 10 end
local function hints_c(list, y)                 -- { {key, label, col}, ... } centred on one row
  local w = -10
  for _, h in ipairs(list) do w = w + hint_width(h[1], h[2]) end
  local x = (SW - w) / 2
  for _, h in ipairs(list) do x = hint(x, h[1], h[2], h[3], y) end
end

local function draw_hint(countdown)
  fill(0, Y_HINT, SW, SH, BLACK)
  local shoot = "Shoot"
  if countdown and countdown > 0 then shoot = "Shoot " .. countdown end
  local x = 4
  x = hint(x, "ZOOM", "Shelf")
  if not locked() then x = hint(x, "UP", "Frame") end
  x = hint(x, "SET", shoot, YELLOW)
  hint(x, "MENU", "More")
end

local function draw_film_screen(countdown)
  fill(0, 0, SW, SH, BLACK)
  draw_tabs(); draw_film(); draw_frame_row(); draw_hint(countdown)
end

-- ------------------------------------------------------------ input helpers


-- wait until every button is let go, then throw away queued clicks, so one
-- press can never count twice (e.g. MENU opening the film screen AND MORE)
local function keep_alt()        -- PRINT or anything else must not drop us out
  if not get_alt_mode() then enter_alt(); sleep(60) end
end

-- ------------------------------------------------------------ MORE (options) screen
local ALL_OPTS = { "colour", "sticker", "date", "tone", "halfprint", "roll", "quit" }
local LOCKED_OPTS = { roll = true, quit = true }  -- a locked film (CineStill) can't be changed
local OPTS = {}
local function build_opts()                      -- refilled each time MORE opens
  for k = #OPTS, 1, -1 do OPTS[k] = nil end
  for _, o in ipairs(ALL_OPTS) do
    if not (o == "roll" and ROLL_LEN == 0) and (LOCKED_OPTS[o] or not locked()) then OPTS[#OPTS + 1] = o end
  end
end
build_opts()

local function opt_value(item)
  if item == "colour" then local pe = paper_entry(); return pe and pe.name or "DEFAULT" end
  if item == "sticker" then return sticker_name() or "NONE" end
  if item == "halfprint" then return (st.halfprint == 1) and "IN CAMERA" or "PHONE APP" end
  if item == "tone" then return (st.curves == 1) and "ON" or "OFF" end
  if item == "date" then
    if st.date == 0 then return "OFF" end
    return clock_ok() and "ON" or "SET CLOCK"
  end
  return nil
end

local OPT_LABEL = { colour = "FRAME COLOUR", sticker = "STICKER", date = "DATE", halfprint = "HALF PRINT",
                    tone = "FILM TONE",
                    roll = "NEW ROLL", quit = "QUIT CANONMOD" }

-- MORE: same look as the film shelf (spaced title, yellow accent, key hints)
local function draw_opt_row(i, sel)
  local step = 30                                   -- shrink rows so they always end above the key hints
  if 34 + #OPTS * step > Y_HINT then step = (Y_HINT - 38) / #OPTS end
  local y = 34 + (i - 1) * step
  local on = (i == sel)
  fill(8, y - 3, SW - 8, y + step - 8, BLACK)
  if on then fill(10, y - 2, 13, y + step - 9, YELLOW) end          -- accent bar (inside the row's own area)
  draw_string(24, y + 1, OPT_LABEL[OPTS[i]], on and WHITE or GREY, BLACK, 1)
  local v = opt_value(OPTS[i])
  if v then
    local vx = SW - 40 - string.len(v) * 8
    if on then tri(vx - 16, y + 4, "l", YELLOW); tri(SW - 32, y + 4, "r", YELLOW) end
    draw_string(vx, y + 1, v, on and YELLOW or GREY_LT, BLACK, 1)
  elseif on then
    draw_string(SW - 32 - 3 * 8, y + 1, "SET", YELLOW, BLACK, 1)
  end
  if i < #OPTS then draw_line(24, y + step - 7, SW - 24, y + step - 7, GREY_DK) end
end

local function draw_options(sel)
  fill(0, 0, SW, SH, BLACK)
  text_c(4, spaced("More"), YELLOW_DK, BLACK, 1)
  fill(SW / 2 - 6, 21, SW / 2 + 6, 23, YELLOW)
  for i = 1, #OPTS do draw_opt_row(i, sel) end
  hints_c({ { "UP", "Move" }, { "<>", "Change" }, { "MENU", "Back", YELLOW } }, Y_HINT)
end

local function cycle(v, n, dir)                  -- 0..n wrap-around
  v = v + dir
  if v > n then v = 0 end
  if v < 0 then v = n end
  return v
end

-- returns "back" or "quit"
local function options_page()
  local sel = 1
  build_opts()
  settle()
  draw_options(sel)
  while true do
    keep_alt()
    wait_click(250)
    local item = OPTS[sel]
    local dir = 0
    if is_key("right") then dir = 1 elseif is_key("left") then dir = -1 end
    if is_key("no_key") then
      -- idle tick (lets keep_alt() run): nothing pressed
    elseif is_key("up") or is_key("down") then
      local old = sel
      if is_key("up") then sel = sel - 1 else sel = sel + 1 end
      if sel < 1 then sel = #OPTS end
      if sel > #OPTS then sel = 1 end
      draw_opt_row(old, sel); draw_opt_row(sel, sel)
    elseif is_key("menu") then
      return "back"
    elseif item == "colour" and (dir ~= 0 or is_key("set")) then
      st.paper = cycle(st.paper, paper_count(), (dir == 0) and 1 or dir); draw_opt_row(sel, sel)
    elseif item == "sticker" and (dir ~= 0 or is_key("set")) then
      st.sticker = cycle(st.sticker, #STICKERS, (dir == 0) and 1 or dir); draw_opt_row(sel, sel)
    elseif item == "tone" and (dir ~= 0 or is_key("set")) then
      st.curves = 1 - st.curves; apply_curve(); draw_opt_row(sel, sel)
    elseif item == "halfprint" and (dir ~= 0 or is_key("set")) then
      st.halfprint = 1 - st.halfprint; draw_opt_row(sel, sel)
    elseif item == "date" and (dir ~= 0 or is_key("set")) then
      st.date = 1 - st.date; draw_opt_row(sel, sel)
    elseif item == "roll" and is_key("set") then
      st.roll = st.roll + 1; st.shot = 0; st.hwait = 0; st.hpair = 0
      save_state()
      return "back"
    elseif item == "quit" and is_key("set") then
      return "quit"
    end
  end
end

-- ------------------------------------------------------------ start-up clock check
-- If Canon lost the clock it shows its own "set date/time" question at power-on.
-- Drawing over it made the screen flicker and stole its buttons, so: stay out of
-- the way until the guest has answered or skipped it, then fix the clock.
local function boot_clock()
  half_log(string.format("boot clock_ok=%s year=%d", tostring(clock_ok()), get_time("Y")))
  if clock_ok() then save_clock(); return end
  clear_all()
  if get_alt_mode() then exit_alt() end
  -- a good saved time on the card: skip Canon's question ourselves (MENU) and put
  -- that time back, so guests never see it. No saved time: let the guest answer.
  local saved = false
  local fh = io.open(CLOCK_FILE, "r")
  if fh then local Y = fh:read("*n"); fh:close(); saved = (Y ~= nil and Y >= 2025) end
  local t, idle, pressed, skipped = 0, 0, false, false
  while t < 90000 do
    if clock_ok() then break end                 -- they set a real date
    if any_pressed() then pressed = true; idle = 0 else idle = idle + 50 end
    if saved and not pressed and not skipped and t >= 1500 then
      click("menu"); skipped = true; pressed = true; idle = 0
      half_log(string.format("boot sent MENU at %dms", t))
    end
    -- (no early exit when nobody presses: Canon ALWAYS asks after the clock was lost,
    --  and drawing the mod over its open Date/Time screen mixed the two up)
    if pressed and idle >= 2500 then break end       -- answered/skipped, buttons quiet again
    sleep(50); t = t + 50
  end
  half_log(string.format("boot date loop ended t=%dms saved=%s skipped=%s pressed=%s clock_ok=%s",
    t, tostring(saved), tostring(skipped), tostring(pressed), tostring(clock_ok())))
  sleep(300)
  if not restore_clock() then save_clock() end   -- skipped: put the saved time back
  save_clock()
  half_log(string.format("boot clock now %d-%d-%d", get_time("Y"), get_time("M"), get_time("D")))
end

-- ------------------------------------------------------------ film screen loop
-- returns "shoot" or "quit". auto_secs > 0: start by itself unless a key is pressed.
local function film_screen(auto_secs)
  keep_alt()
  settle()
  local left = auto_secs or 0
  draw_film_screen(left)
  while true do
    if not get_mode() then return "playback" end
    keep_alt()
    tick_clock()
    if left > 0 then wait_click(1000) else wait_click(250) end
    if is_key("no_key") and left <= 0 then
      -- idle tick: nothing to do
    elseif is_key("no_key") then                 -- countdown tick, nothing pressed
      left = left - 1
      if left <= 0 then save_state(); return "shoot" end
      draw_hint(left)
    else
      if left > 0 then left = 0; draw_hint(0) end  -- any key stops the countdown
      local old_group = group_of(st.recipe)
      if is_key("left") or is_key("right") then
        if is_key("right") then st.recipe = st.recipe + 1 else st.recipe = st.recipe - 1 end
        if st.recipe > #recipes then st.recipe = 1 end
        if st.recipe < 1 then st.recipe = #recipes end
        if group_of(st.recipe) ~= old_group then draw_tabs() end
        draw_film(); draw_frame_row(); draw_hint(0)
      elseif is_key("zoom_in") or is_key("zoom_out") then
        local gi = group_index(old_group)
        repeat
          if is_key("zoom_in") then gi = gi + 1 else gi = gi - 1 end
          if gi > #GROUPS then gi = 1 end
          if gi < 1 then gi = #GROUPS end
        until first_of_group(gi)
        st.recipe = first_of_group(gi)
        draw_tabs(); draw_film(); draw_frame_row(); draw_hint(0)
      elseif (is_key("up") or is_key("down")) and not locked() then
        st.design = cycle(st.design, #frame.DESIGNS, is_key("down") and 1 or -1)
        draw_frame_row()
      elseif is_key("set") or is_key("print") or is_key("shoot_half") or is_key("shoot_full") then
        save_state(); return "shoot"
      elseif is_key("menu") then
        local o = options_page()
        save_state()
        if o == "quit" then return "quit" end
        draw_film_screen(0)
      end
    end
  end
end

-- ------------------------------------------------------------ apply camera half of recipe
local function setp(id, v)
  if id and v and v >= 0 then pcall(set_prop, id, v) end
end

local shoot_since = 0                         -- when shooting (re)started: the flash is still filling up
local function apply_recipe()
  shoot_since = get_tick_count()
  local r = recipes[st.recipe]
  apply_curve()
  pcall(set_ev, r.ev96)
  setp(props.FLASH_MODE, r.flash_i)
  if r.iso_i and set_iso_mode then pcall(set_iso_mode, r.iso_i) end   -- 0 = Auto (resets after a fixed-ISO film)
  if AUTO_COLOR then
    setp(props.WB_MODE, r.wb_i)
    setp(props.MY_COLORS, r.mycol_i)
    local cu = r.custom
    if cu then
      setp(props.CUSTOM_CONTRAST, cu.contrast)
      setp(props.CUSTOM_SATURATION, cu.saturation)
      setp(props.CUSTOM_SHARPNESS, cu.sharpness)
      setp(props.CUSTOM_RED, cu.red)
      setp(props.CUSTOM_GREEN, cu.green)
      setp(props.CUSTOM_BLUE, cu.blue)
      setp(props.CUSTOM_SKIN_TONE, cu.skin)
    end
  end
end

-- ------------------------------------------------------------ raw hook: frame + date + sticker
-- Fast half print (needs the CanonMod build of CHDK/MODULES/_rawop.flt, see
-- tools/chdk): while B is being processed, A's half is copied from A's RAW file
-- straight into B's sensor data, so B's own JPEG is the finished print.
-- With the stock module the feature test fails and the slower
-- merge + develop path below is used instead.
local PASTE_OK = false
local PASTE_TEST = "?"
do
  -- CHDK only loads _rawop.flt inside raw_merge_start; before that, add_file is
  -- a stand-in that always says no (core/modules.c). So: start, test, end.
  local ok, r = pcall(function()
    if not raw_merge_start(0) then return "start failed" end
    local yes = raw_merge_add_file("*PASTE*?")
    raw_merge_end()
    return yes
  end)
  PASTE_OK = ok and r == true
  PASTE_TEST = string.format("pcall=%s result=%s", tostring(ok), tostring(r))
end
local paste_job = nil      -- { path = RAW of A } while shooting B; .ok / .ms filled in the hook
local half_other = nil     -- how CMFRAME treats the other half: nil = black, "keep", "gap"

-- inside the raw hook: copy A's kept half (whole 8-pixel groups) into this shot
local function paste_half_a()
  local jl, jt = rawop.get_jpeg_left(), rawop.get_jpeg_top()
  local jw, jh = rawop.get_jpeg_width(), rawop.get_jpeg_height()
  local _, pw = frame.half_slice(jw, jh, "A")
  local x = jl - jl % 8
  local w = jl + pw - x
  w = w + (8 - w % 8) % 8                 -- the few extra columns land in the gap, painted black after
  local t0 = get_tick_count()
  local ok = raw_merge_start(0)
  if ok then
    ok = raw_merge_add_file(string.format("*PASTE*|%s|%d|%d|%d|%d", paste_job.path, x, jt, w, jh))
    raw_merge_end()
  end
  paste_job.ok = ok and true or false
  paste_job.ms = get_tick_count() - t0
  return paste_job.ok
end

-- CineStill film strip: pre-rendered overlay (tools/cinestill_strip.py --camera,
-- DATA/CS/*.OVL) painted by the CanonMod _rawop.flt in one go: the strip, then
-- the patch with this frame's numbers. False (old module, missing file...) ->
-- CMFRAME paints its simple rectangle strip instead.
local CS_DIR = "A/CHDK/DATA/CS/"
local function cinestill_overlay(n)
  if not (raw_merge_start and rawop.get_cfa_offsets) then return false end
  local t0 = get_tick_count()
  local ok, r = pcall(function()
    local jl, jt = rawop.get_jpeg_left(), rawop.get_jpeg_top()
    jl, jt = jl - jl % 2, jt - jt % 2               -- whole 2x2 Bayer blocks (CFA offsets are for even x, y)
    local c = rawop.get_cfa_offsets()
    local tail = string.format("|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d", jl, jt, c.r.x, c.r.y, c.g1.x, c.g1.y,
      c.b.x, c.b.y, c.g2.x, c.g2.y, rawop.get_black_level(), rawop.get_white_level())
    if not raw_merge_start(0) then return false end
    local a = raw_merge_add_file("*OVERLAY*|" .. CS_DIR .. "CS.OVL" .. tail)
    local b = a and raw_merge_add_file(string.format("*OVERLAY*|%sCSN%03d.OVL%s", CS_DIR, (n - 1) % 100 + 1, tail))
    raw_merge_end()
    return (a and b) and true or false
  end)
  half_log(string.format("cinestill overlay ok=%s %s %dms", tostring(ok and r), ok and "" or tostring(r), get_tick_count() - t0))
  return ok and r == true
end

local function raw_stamp()
  local style = frame_style()
  local pe = (not locked()) and paper_entry() or nil
  local date = nil
  if (st.date == 1 or locked()) and recipes[st.recipe].date and clock_ok() then
    local Y, M, D = get_time("Y") % 100, get_time("M"), get_time("D")
    if style == "instax" or style == "cinema" or style == "bars" then   -- printed as text
      date = string.format("%02d.%02d.%02d", D, M, Y)
    else
      date = string.format("%02d %02d %02d", Y, M, D)
    end
  end
  local n = st.shot + 1
  if ROLL_LEN == 0 then n = get_exp_count() % 100 + 1 end
  local letter = nil
  local other = nil
  if style == "half" then
    n, letter = half_pos()
    if letter == "B" and paste_job then
      if paste_half_a() then other = "gap" end   -- failed: B stays a normal half (phone app joins)
    else
      other = half_other
    end
  end
  local overlay_done = (style == "cinestill") and cinestill_overlay(n) or nil
  frame.stamp({
    style = style, border_pct = BORDER_PCT, frame_no = n, overlay_done = overlay_done,
    -- no film name on the picture (looked tacky): edge print keeps only the frame number
    label = "", date = date, caption = nil,
    paper = pe and pe.c or nil, dark = pe and pe.dark or nil,
    sticker = (not locked()) and sticker_data() or nil, sticker_lookup = colour_lookup, half_letter = letter,
    half_other = other,
  })
end

-- ------------------------------------------------------------ shooting
local function popup(line1, line2, col, ms)      -- shows, waits, and CLEARS again
  fill(30, 80, SW - 30, 150, BLACK)
  draw_rect(30, 80, SW - 30, 150, col, 2)
  text_c(92, line1, col, BLACK, 2)
  if line2 then text_c(124, line2, WHITE, BLACK, 1) end
  sleep(ms)
  clear_all()
end

-- small heads-up display while shooting (top + bottom strips only, live view stays visible)
local function draw_hud()
  clear_all()
  local r = recipes[st.recipe]
  -- top-left chip: mini canister in the film's colour + film name
  local nw = string.len(r.name) * 8
  fill(2, 2, 30 + nw + 6, 25, BLACK)
  draw_can(14, 6, 12, 17, r, false, true)
  draw_string(28, 5, r.name, WHITE, BLACK, 1)
  local t = ""
  if is_half() then
    local n, letter = half_pos()
    t = "next " .. n .. letter
    -- half-frame viewfinder: black out the half that is NOT being exposed
    if letter == "A" then fill(SW / 2, 22, SW, SH - 24, BLACK); draw_string(SW / 2 + 12, SH / 2 - 8, "B next", GREY_DK, BLACK, 1)
    else fill(0, 22, SW / 2, SH - 24, BLACK); draw_string(12, SH / 2 - 8, "A done", GREY_DK, BLACK, 1) end
    draw_line(SW / 2, 22, SW / 2, SH - 24, YELLOW)
  end
  if ROLL_LEN > 0 then
    t = t .. ((t ~= "") and "  " or "") .. (roll_len() - st.shot) .. " left"
  end
  if t ~= "" then
    local tw = string.len(t) * 8
    fill(SW - 10 - tw, 2, SW - 2, 25, BLACK)
    draw_string(SW - 6 - tw, 5, t, YELLOW, BLACK, 1)
  end
  local fw = hint_width("MENU", "Film") - 10
  fill((SW - fw) / 2 - 4, SH - 20, (SW + fw) / 2 + 4, SH - 2, BLACK)
  hints_c({ { "MENU", "Film" } }, SH - 19)
end

local function on_shot(file_no, log_as)
  save_clock()
  local letter = nil
  if is_half() then local _; _, letter = half_pos() end
  st.shot = st.shot + 1
  if letter == "A" then st.hwait = 1; st.hpair = st.hpair + 1
  elseif letter == "B" then st.hwait = 0 end
  log_shot(file_no, log_as or letter)
  local len = roll_len()
  if len > 0 and st.shot >= len then
    play_sound(0)                               -- just a beep: never block the next shot
    st.roll = st.roll + 1; st.shot = 0
    if st.hwait == 0 then st.hpair = 0 end     -- half pairs restart at 1A (a waiting A still gets its B)
  end
  save_state()
end

local function wait_until(cond, ms)
  local t = 0
  while not cond() and t < ms do sleep(10); t = t + 10 end
  return cond()
end

-- ------------------------------------------------------------ in-camera half print
-- A keeps the left half, B the right half (CMFRAME paints the rest black).
-- Both are saved as RAW too; then CHDK adds the two RAW files together
-- (raw_merge SUM: black + picture = picture) and develops the sum into one JPEG
-- through Canon's own pipeline (set_raw_develop + one more shot).
local HALF_A_FILE = "A/CHDK/DATA/CMHALFA.TXT"   -- survives power-off between A and B
local half_a = nil                       -- RAW path of the waiting A exposure
do
  local fh = io.open(HALF_A_FILE, "r")
  if fh then
    for line in fh:lines() do
      if string.sub(line, 1, 2) == "A/" then half_a = line end
    end
    fh:close()
  end
end
local function remember_half_a(path)
  half_a = path
  local fh = io.open(HALF_A_FILE, "w")
  if fh then fh:write(path or "", "\n"); fh:close() end
end

-- Speed: CHDK's own CRW format saves, joins and develops faster than DNG
-- (DNG needs an extra pass over all 8 million pixels each time). Half shots
-- switch to CRW and put the user's own setting back straight after.
local CONF_DNG = 1036                     -- dng_raw (CHDK/LUALIB/GEN/cnf_core.lua)
local function raw_for_half(on, keep)
  if on then
    set_raw(1)
    local ok, dng = pcall(get_config_value, CONF_DNG)
    if ok and dng and dng ~= 0 then pcall(set_config_value, CONF_DNG, 0); return { raw = keep, dng = dng } end
    return { raw = keep }
  end
end
local function raw_restore(saved, old_raw)
  set_raw(old_raw)
  if saved and saved.dng then pcall(set_config_value, CONF_DNG, saved.dng) end
end


local function find_raw(num, prefix)
  local want = string.format("%04d", num)
  local dirs = { get_image_dir(), "A/DCIM/100CANON" }
  for _, dir in ipairs(dirs) do
    local ok, names = pcall(os.listdir, dir)
    if ok and names then
      for _, name in ipairs(names) do
        local up = string.upper(name)
        local ext = string.sub(up, -4)
        if string.find(up, want, 1, true) and ext ~= ".JPG" and ext ~= ".THM" then
          local is_snd = string.sub(up, 1, 4) == "SND_"
          if (prefix == "SND_") == is_snd then return dir .. "/" .. name end
        end
      end
    end
  end
  return nil
end

local function working(line1, line2)
  fill(0, 0, SW, SH, BLACK)
  text_c(80, line1, YELLOW, BLACK, 2)
  text_c(120, line2, WHITE, BLACK, 1)
  text_c(150, "please hold the camera still", GREY, BLACK, 1)
end

-- one plain shot for the develop step: no frame painting, no RAW, no flash
local function shoot_plain(timeout)
  local before = get_exp_count()
  press("shoot_half")
  wait_until(get_shooting, 3000)
  press("shoot_full_only")
  sleep(100)
  release("shoot_full_only")
  release("shoot_half")
  wait_until(function() return get_exp_count() ~= before end, timeout)
  wait_until(function() return not get_shooting() end, 5000)
  return get_exp_count() ~= before
end

local function develop_half_print(apath, bpath)
  local t0 = get_tick_count()
  local ok_d, dng = pcall(get_config_value, CONF_DNG)
  if not ok_d then dng = 0 end
  if dng ~= 0 then pcall(set_config_value, CONF_DNG, 0) end   -- merged file as fast CRW too
  working("HALF FRAME", "joining A + B ...")
  local merged = nil
  local ok = raw_merge_start(0)                        -- 0 = SUM
  if ok then
    ok = raw_merge_add_file(apath) and raw_merge_add_file(bpath)
    raw_merge_end()
    local bnum = tonumber(string.match(bpath, "(%d%d%d%d)%.%a+$"))
    if ok and bnum then merged = find_raw(bnum, "SND_") end
  end
  if not merged then
    if dng ~= 0 then pcall(set_config_value, CONF_DNG, dng) end
    popup("JOIN FAILED", "phone app can still join A+B", RED, 2500)
    return false
  end
  local t1 = get_tick_count()
  working("HALF FRAME", "developing the print ...")
  local flash = props.FLASH_MODE and get_prop(props.FLASH_MODE)
  setp(props.FLASH_MODE, 2)                            -- the develop shot needs no light
  set_raw_develop(merged)
  local done = shoot_plain(30000)
  if flash then setp(props.FLASH_MODE, flash) end
  pcall(os.remove, apath); pcall(os.remove, bpath); pcall(os.remove, merged)
  if dng ~= 0 then pcall(set_config_value, CONF_DNG, dng) end
  local t2 = get_tick_count()
  half_log(string.format("print %d join %dms develop %dms total %dms", get_exp_count(), t1 - t0, t2 - t1, t2 - t0))
  if done then
    log_shot(get_exp_count(), "P")                     -- the finished print
    play_sound(0)
    popup("HALF PRINT", "ready on the card", YELLOW, 600)
  else
    popup("DEVELOP FAILED", "phone app can still join A+B", RED, 2500)
  end
  return done
end

-- The script presses the shutter itself (keys are ours in ALT mode).
-- half-press -> focus; full press -> shoot; the raw hook paints the frame.
local function take_photo()
  local raw_ok = RAW_STAMP and get_raw_support()
  local before = get_exp_count()
  local in_cam_half = raw_ok and is_half() and st.halfprint == 1
  local letter = nil
  if is_half() then local _; _, letter = half_pos() end
  local old_raw = get_raw()
  local pasting = in_cam_half and PASTE_OK and letter == "B" and half_a ~= nil
  local need_raw = in_cam_half and not pasting           -- pasting: B needs no RAW of its own
  local saved = need_raw and raw_for_half(true, old_raw) or nil
  paste_job = pasting and { path = half_a } or nil
  if in_cam_half then
    half_log(string.format("decide %s paste_ok=%s half_a=%s -> %s", letter or "?", tostring(PASTE_OK),
      tostring(half_a), pasting and "PASTE" or (need_raw and "RAW" or "plain")))
  end
  half_other = (in_cam_half and PASTE_OK and letter == "A") and "keep" or nil   -- B pastes over it anyway
  -- flash: set the film's mode again (Canon may still have been loading its own
  -- settings when we came back from playback), then wait until the flash has
  -- charged - the mod presses the shutter itself, so Canon would not wait for it.
  local committed = is_pressed("shoot_full")         -- a full press is a shot, even if let go while the flash charges
  local fm = recipes[st.recipe].flash_i
  setp(props.FLASH_MODE, fm)
  press("shoot_half")
  if not wait_until(get_shooting, 3000) then          -- focus/exposure failed
    release("shoot_half"); raw_restore(saved, old_raw); return false
  end
  -- the A590 only reports "flash ready" while half-pressed (tested over USB 2026-11-29)
  local fwait, fready = 0, true
  if fm ~= 2 then
    local okr, r = pcall(get_flash_ready)
    fready = okr and (r == true or r == 1)
    if okr and not fready then
      text_c(SH - 22, " FLASH CHARGING... ", BLACK, YELLOW, 1)
      local t0 = get_tick_count()
      while get_tick_count() - t0 < 8000 do
        local _, rr = pcall(get_flash_ready)
        if rr == true or rr == 1 then fready = true; break end
        sleep(50)
      end
      fwait = get_tick_count() - t0
    end
    -- the A590 says "ready" on a partial charge: the first flash right after switching
    -- into camera mode came out weak (field test 2026-11-29), so give it 4 s in all
    local left = 4000 - (get_tick_count() - shoot_since)
    if left > 0 then
      text_c(SH - 22, " FLASH CHARGING... ", BLACK, YELLOW, 1)
      sleep(left); fwait = fwait + left
    end
  end
  half_log(string.format("flash film=%s mode=%s ready=%s wait=%dms", recipes[st.recipe].id,
    tostring(props.FLASH_MODE and get_prop(props.FLASH_MODE)), tostring(fready), fwait))
  -- user may still be holding half-press to frame the shot
  while not committed and is_pressed("shoot_half") and not is_pressed("shoot_full") do sleep(10) end
  if not committed and not is_pressed("shoot_full") then   -- let go without shooting
    release("shoot_half"); raw_restore(saved, old_raw); return false
  end
  if raw_ok then hook_raw.set((paste_job or frame_style() == "wedding") and 30000 or 10000) end
  local t_press = get_tick_count()
  local paint_ms = 0
  press("shoot_full_only")
  if raw_ok then
    if wait_until(hook_raw.is_ready, 8000) then
      local tp = get_tick_count()
      pcall(raw_stamp)                                 -- never block a shot on a drawing error
      paint_ms = get_tick_count() - tp
      hook_raw.continue()
    end
  end
  release("shoot_full_only")
  release("shoot_half")
  wait_until(function() return get_exp_count() ~= before end, 8000)
  wait_until(function() return not get_shooting() end, 3000)
  if raw_ok then hook_raw.set(0) end
  raw_restore(saved, old_raw)
  local job = paste_job
  paste_job, half_other = nil, nil
  if get_exp_count() == before then return false end
  local n = get_exp_count()
  if job then
    on_shot(n, job.ok and "P" or nil)                   -- pasted: this JPEG IS the print
    half_log(string.format("shot %d B %dms paint %dms (%s) paste %dms %s", n, get_tick_count() - t_press,
      paint_ms, frame.timing or "", job.ms or 0, job.ok and "ok" or "FAILED"))
    if job.ok then
      pcall(os.remove, job.path); remember_half_a(nil)
      play_sound(0)
    else
      popup("JOIN FAILED", "phone app can still join A+B", RED, 2500)
    end
    return true
  end
  on_shot(n)
  if in_cam_half then
    local raw = find_raw(n)
    half_log(string.format("shot %d %s %dms paint %dms (%s)", n, letter or "?", get_tick_count() - t_press, paint_ms, frame.timing or ""))
    if letter == "A" then
      if half_a and half_a ~= raw then pcall(os.remove, half_a) end   -- an older A that never got its B
      remember_half_a(raw)
    elseif letter == "B" and half_a and raw then
      develop_half_print(half_a, raw)
      remember_half_a(nil)
    end
  end
  return true
end

-- returns when the user wants the film screen
local function shooting_loop()
  settle()
  draw_hud()
  while true do
    if not get_mode() then return "playback" end
    keep_alt()
    tick_clock()
    if is_pressed("shoot_half") or is_pressed("shoot_full") then
      take_photo()
      while is_pressed("shoot_half") or is_pressed("shoot_full") do sleep(10) end
      draw_hud()
    elseif is_pressed("menu") or is_pressed("set") or is_pressed("print") then
      return "menu"
    elseif is_pressed("zoom_in") then
      pcall(set_zoom_rel, 1); sleep(180)
    elseif is_pressed("zoom_out") then
      pcall(set_zoom_rel, -1); sleep(180)
    else
      sleep(20)
    end
  end
end

-- Playback slider: step aside so Canon's viewer gets the buttons, and wait for
-- camera mode. Never forces the slider (set_record fights the A590's switch).
local playback_fill_done = false
local function wait_for_camera_mode()
  if get_mode() then return false end
  clear_all()
  if get_alt_mode() then exit_alt() end
  -- switched on in playback with the clock lost: Canon's date question ignores
  -- script key presses there (tested 2026-11-29), but putting the saved time back
  -- fills it in, so the guest's one SET press confirms the right date.
  -- (In camera mode boot_clock closes it with MENU.)
  if not clock_ok() and not playback_fill_done then
    playback_fill_done = true
    sleep(1500)
    if restore_clock() then
      half_log(string.format("boot playback: date screen filled with %d-%d-%d", get_time("Y"), get_time("M"), get_time("D")))
    end
  end
  while not get_mode() do sleep(150) end
  sleep(500)                    -- let Canon finish switching (lens out, settings loaded)
  restore_clock()               -- the clock can reset when the camera changes mode
  return true
end

-- ------------------------------------------------------------ main
pcall(set_exit_key, "no_key")      -- the shutter must NOT kill the mod; quit is in MENU > more
pcall(set_draw_title_line, 0)      -- hide CHDK's flickering script-title line
load_state()
for i = 1, #recipes do                             -- every boot starts on the party film
  if recipes[i].id == BOOT_RECIPE then st.recipe = i end
end
half_log(string.format("start paste_ok=%s (%s) half_a=%s", tostring(PASTE_OK), PASTE_TEST, tostring(half_a)))

-- state machine: read the slider first, then act on it
--   screen = "film" (film screen) | "shoot" (shooting); playback is handled on top
local screen, first, booted = "film", true, false
while true do
  wait_for_camera_mode()                 -- started (or switched) in playback: wait here
  if not booted then
    boot_clock()                         -- Canon's date question first, never drawn over
  end
  keep_alt()
  if not booted then
    booted = true
    half_log(string.format("boot screen param a=%s alt=%s", tostring(a), tostring(get_alt_mode())))
    if SHOW_BOOT then boot_screen(); clear_all(); half_log("boot screen drawn") end
  end
  if screen == "film" then
    local choice = film_screen(first and AUTO_SECS or 0)
    first = false
    if choice == "quit" then
      hook_raw.set(0)
      clear_all(); cls()
      pcall(set_draw_title_line, 1)
      exit_alt()
      restore_curve()                    -- the user's own CHDK curve setting
      print("CanonMod stopped.")
      break
    elseif choice == "shoot" then
      screen = "shoot"
    end                                  -- "playback": loop around and wait
  else
    apply_recipe()                       -- every time shooting (re)starts, incl. after playback
    if RAW_STAMP and not get_raw_support() then popup("USE P MODE", "frames need P mode", RED, 1500) end
    if shooting_loop() == "menu" then screen = "film" end
  end
end

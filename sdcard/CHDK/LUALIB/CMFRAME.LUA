-- CMFRAME: in-camera frames for CanonMod, drawn into the raw sensor data
-- (inside hook_raw) so they end up in the JPEG.
--
-- Colours: "W" / "K" = pure white / black (proven neutral by the bar test).
-- Any other colour is a table {r=, g=, b=} of raw fractions x1000 (0..1000),
-- made by tools/colors.py (estimated, or measured by the CALTEST calibration).
--
-- Works on CHDK Lua (integers only) and on standard Lua 5.3 (for the Mac
-- preview + simulator), so every division goes through div().

local M = {}

local function div(a, b) local q = a / b; return q - q % 1 end
local function even(n) n = n - n % 1; return n - n % 2 end
local function isqrt(n)                      -- integer square root (no floats on CHDK)
  if n <= 0 then return 0 end
  local x = n
  local y = div(x + 1, 2)
  while y < x do x = y; y = div(x + div(n, x), 2) end
  return x
end

local WL, BL = 1023, 31                      -- set from rawop in M.stamp()
local rgbg = nil                             -- rawop.fill_rect_rgbg, loaded on first colour

local function rect(x, y, w, h, col)
  -- even coordinates + sizes = whole 2x2 Bayer blocks
  x, y, w, h = even(x), even(y), even(w + 1), even(h + 1)
  if w <= 0 or h <= 0 then return end
  if col == "W" then rawop.fill_rect(x, y, w, h, WL)
  elseif col == "K" then rawop.fill_rect(x, y, w, h, BL)
  else
    if not rgbg then
      if not rawop.fill_rect_rgbg then require "rawoplib" end
      rgbg = rawop.fill_rect_rgbg
    end
    local span = WL - BL
    local r = BL + div(span * col.r, 1000)
    local g = BL + div(span * col.g, 1000)
    local b = BL + div(span * col.b, 1000)
    rgbg(x, y, w, h, r, g, b, g)
  end
end

-- filled circle (rows of rects)
local function disc(cx, cy, r, col)
  for dy = -r, r - 2, 2 do
    local yy = dy + 1
    local dx = isqrt(r * r - yy * yy)
    rect(cx - dx, cy + dy, 2 * dx, 2, col)
  end
end

-- ------------------------------------------------------------------ 5x7 font
local FONT = {
  ["0"]={".###.","#...#","#..##","#.#.#","##..#","#...#",".###."},
  ["1"]={"..#..",".##..","..#..","..#..","..#..","..#..",".###."},
  ["2"]={".###.","#...#","....#","...#.","..#..",".#...","#####"},
  ["3"]={"####.","....#","....#",".###.","....#","....#","####."},
  ["4"]={"...#.","..##.",".#.#.","#..#.","#####","...#.","...#."},
  ["5"]={"#####","#....","####.","....#","....#","#...#",".###."},
  ["6"]={".###.","#....","#....","####.","#...#","#...#",".###."},
  ["7"]={"#####","....#","...#.","..#..",".#...",".#...",".#..."},
  ["8"]={".###.","#...#","#...#",".###.","#...#","#...#",".###."},
  ["9"]={".###.","#...#","#...#",".####","....#","....#",".###."},
  A={".###.","#...#","#...#","#####","#...#","#...#","#...#"},
  B={"####.","#...#","#...#","####.","#...#","#...#","####."},
  C={".###.","#...#","#....","#....","#....","#...#",".###."},
  D={"####.","#...#","#...#","#...#","#...#","#...#","####."},
  E={"#####","#....","#....","####.","#....","#....","#####"},
  F={"#####","#....","#....","####.","#....","#....","#...."},
  G={".###.","#...#","#....","#.###","#...#","#...#",".###."},
  H={"#...#","#...#","#...#","#####","#...#","#...#","#...#"},
  I={".###.","..#..","..#..","..#..","..#..","..#..",".###."},
  J={"..###","...#.","...#.","...#.","...#.","#..#.",".##.."},
  K={"#...#","#..#.","#.#..","##...","#.#..","#..#.","#...#"},
  L={"#....","#....","#....","#....","#....","#....","#####"},
  M={"#...#","##.##","#.#.#","#.#.#","#...#","#...#","#...#"},
  N={"#...#","##..#","#.#.#","#..##","#...#","#...#","#...#"},
  O={".###.","#...#","#...#","#...#","#...#","#...#",".###."},
  P={"####.","#...#","#...#","####.","#....","#....","#...."},
  Q={".###.","#...#","#...#","#...#","#.#.#","#..#.",".##.#"},
  R={"####.","#...#","#...#","####.","#.#..","#..#.","#...#"},
  S={".####","#....","#....",".###.","....#","....#","####."},
  T={"#####","..#..","..#..","..#..","..#..","..#..","..#.."},
  U={"#...#","#...#","#...#","#...#","#...#","#...#",".###."},
  V={"#...#","#...#","#...#","#...#","#...#",".#.#.","..#.."},
  W={"#...#","#...#","#...#","#.#.#","#.#.#","##.##","#...#"},
  X={"#...#","#...#",".#.#.","..#..",".#.#.","#...#","#...#"},
  Y={"#...#","#...#",".#.#.","..#..","..#..","..#..","..#.."},
  Z={"#####","....#","...#.","..#..",".#...","#....","#####"},
  [">"]={"#....","##...","###..","####.","###..","##...","#...."},
  ["-"]={".....",".....",".....","#####",".....",".....","....."},
  ["&"]={".##..","#..#.","#.#..",".#...","#.#.#","#..#.",".##.#"},
  ["'"]={"..#..","..#..",".#...",".....",".....",".....","....."},
  ["."]={".....",".....",".....",".....",".....",".##..",".##.."},
  ["/"]={"....#","....#","...#.","..#..",".#...","#....","#...."},
  [":"]={".....",".##..",".##..",".....",".##..",".##..","....."},
  ["!"]={"..#..","..#..","..#..","..#..","..#..",".....","..#.."},
}

function M.text_width(str, p) return string.len(str) * 6 * p - p end

function M.text(x, y, str, p, col)
  str = string.upper(str)
  for i = 1, string.len(str) do
    local g = FONT[string.sub(str, i, i)]
    if g then
      for row = 1, 7 do
        local line, c = g[row], 1
        while c <= 5 do                       -- merge runs of '#' into one rect
          if string.sub(line, c, c) == "#" then
            local run = c
            while run < 5 and string.sub(line, run + 1, run + 1) == "#" do run = run + 1 end
            rect(x + (c - 1) * p, y + (row - 1) * p, (run - c + 1) * p, p, col)
            c = run + 1
          else
            c = c + 1
          end
        end
      end
    end
    x = x + 6 * p
  end
end

-- ------------------------------------------------------------------ 7-segment date
local SEG = { ["0"]="abcdef", ["1"]="bc", ["2"]="abdeg", ["3"]="abcdg", ["4"]="bcfg",
              ["5"]="acdfg", ["6"]="acdefg", ["7"]="abc", ["8"]="abcdefg", ["9"]="abcdfg" }

local function digit(ch, x, y, w, h, s, col)
  local segs = SEG[ch]
  if not segs then return end
  local hh = div(h, 2)
  local R = {
    a = { x, y, w, s },               b = { x + w - s, y, s, hh },
    c = { x + w - s, y + hh, s, hh }, d = { x, y + h - s, w, s },
    e = { x, y + hh, s, hh },         f = { x, y, s, hh },
    g = { x, y + hh - div(s, 2), w, s },
  }
  for i = 1, string.len(segs) do
    local q = R[string.sub(segs, i, i)]
    rect(q[1], q[2], q[3], q[4], col)
  end
end

-- date like "26 11 25" on the picture, bottom-right (white digits, black shadow)
-- Fallback when the module's LED date cannot be added: the same small orange date,
-- painted as thin 7-segment digits (same height as the LED digits, no shadow).
-- h = the caller's spacing unit (picture height / 22); the digits are half of it.
local DATE_ORANGE = { r = 620, g = 270, b = 40 }   -- raw fractions: LED orange after Canon's WB
local function date7(txt, right, bottom, h)
  local ch = even(div(h, 2))
  local w = even(div(ch * 55, 100))
  local s = even(div(ch, 8)); if s < 4 then s = 4 end
  local gap = even(div(w, 3))
  local space = div(w, 2)
  local width = 0
  for i = 1, string.len(txt) do
    width = width + ((string.sub(txt, i, i) == " ") and space or (w + gap))
  end
  local xx, y = right - width, bottom - ch
  for i = 1, string.len(txt) do
    local c = string.sub(txt, i, i)
    if c == " " then xx = xx + space
    else digit(c, xx, y, w, ch, s, DATE_ORANGE); xx = xx + w + gap end
  end
end

-- Subtle film-camera date: thin orange LED digits ADDED as light onto the photo by the
-- CanonMod raw module ("*OVERADD*", files from tools/date_glyphs.py in DATA/DATE).
-- txt like "24 11 04"; right/bottom = the date's bottom-right corner. False when the
-- module or files are missing (then the old 7-segment stamp is drawn instead).
local LED = nil
local function led_info()
  if LED == nil then
    LED = false
    local f = io.open("A/CHDK/DATA/DATE/DATE.TXT", "r")
    if f then
      local w, h, adv, pad = f:read("*n", "*n", "*n", "*n")
      f:close()
      if w and h and adv and pad then LED = { w = w, h = h, adv = adv, pad = pad } end
    end
  end
  return LED
end

function M.led_date(txt, right, bottom)
  local L = led_info()
  if not L or not raw_merge_start or not rawop.get_cfa_offsets then return false end
  local cap, space = L.h - 2 * L.pad, div(L.adv * 6, 10)
  local width = 0
  for i = 1, string.len(txt) do
    width = width + ((string.sub(txt, i, i) == " ") and space or L.adv)
  end
  local x, y = right - width, bottom - cap
  local ok, r = pcall(function()
    local c = rawop.get_cfa_offsets()
    if not raw_merge_start(0) then return false end
    local good, xx = true, x
    for i = 1, string.len(txt) do
      local ch = string.sub(txt, i, i)
      if ch == " " then
        xx = xx + space
      else
        if string.find(ch, "%d") then
          local spec = string.format("*OVERADD*|A/CHDK/DATA/DATE/D%s.OVL|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d|%d",
            ch, even(xx - L.pad), even(y - L.pad), c.r.x, c.r.y, c.g1.x, c.g1.y, c.b.x, c.b.y, c.g2.x, c.g2.y, BL, WL)
          good = raw_merge_add_file(spec) and good
        end
        xx = xx + L.adv
      end
    end
    raw_merge_end()
    return good
  end)
  return ok and r == true
end

-- ------------------------------------------------------------------ stickers
-- .STK files are made by tools/stickers.py (run-length rows, see there).
-- Returns { w=, h=, cols={[i]=colour name}, runs={y,x,len,i, y,x,len,i, ...} } or nil.
function M.load_sticker(path)
  local f = io.open(path, "r")
  if not f then return nil end
  local stk = { cols = {}, runs = {} }
  local runs = stk.runs
  for line in f:lines() do
    if not stk.w then
      local w, h = string.match(line, "^STK1 (%d+) (%d+)")
      if not w then f:close(); return nil end
      stk.w, stk.h = tonumber(w), tonumber(h)
    elseif string.sub(line, 1, 2) == "L " then      -- lift: raise it by n sticker pixels
      stk.lift = tonumber(string.match(line, "^L (%d+)")) or 0
    elseif string.sub(line, 1, 2) == "C " then
      local i, name = string.match(line, "^C (%d+) (%u+)")
      if i then stk.cols[tonumber(i)] = name end
    else
      local y, rest = string.match(line, "^(%d+):(.*)")
      if y then
        y = tonumber(y)
        for x, n, i in string.gmatch(rest, "(%d+),(%d+),(%d+)") do
          runs[#runs + 1] = y; runs[#runs + 1] = tonumber(x)
          runs[#runs + 1] = tonumber(n); runs[#runs + 1] = tonumber(i)
        end
      end
    end
  end
  f:close()
  return stk
end

-- lookup(name) -> "W" | "K" | {r,g,b}  (colour names from recipes/colors.json)
function M.draw_sticker(stk, x, y, cell, lookup)
  local col = {}
  for i, name in pairs(stk.cols) do col[i] = lookup(name) end
  local r = stk.runs
  for k = 1, #r, 4 do
    local c = col[r[k + 3]]
    if c then rect(x + r[k + 1] * cell, y + r[k] * cell, r[k + 2] * cell, cell, c) end
  end
end

-- a whole-picture art frame (tools/frame_art.py): same STK1 rows, but drawn while
-- reading the file, so the ~5000 runs never sit in the camera's small memory.
-- Returns true if drawn.
function M.draw_art_file(path, x, y, w, lookup)
  local f = io.open(path, "r")
  if not f then return false end
  local head = f:read("*l")
  local aw = head and tonumber(string.match(head, "^STK1 (%d+) %d+"))
  if not aw then f:close(); return false end
  local cell = even(div(w, aw)); if cell < 2 then cell = 2 end
  local col = {}
  for line in f:lines() do
    if string.sub(line, 1, 2) == "C " then
      local i, name = string.match(line, "^C (%d+) (%u+)")
      if i then col[tonumber(i)] = lookup(name) end
    else
      local yy, rest = string.match(line, "^(%d+):(.*)")
      if yy then
        local ry = y + tonumber(yy) * cell
        for rx, n, i in string.gmatch(rest, "(%d+),(%d+),(%d+)") do
          local c = col[tonumber(i)]
          if c then rect(x + tonumber(rx) * cell, ry, tonumber(n) * cell, cell, c) end
        end
      end
    end
  end
  f:close()
  return true
end

-- a normal sticker (64 pixels tall) is 210 per mille of the picture height = 512 px on
-- the A590 (64 x 8). Every sticker pixel is drawn that size, so a taller sticker file
-- (stickers/sizes.json "size") comes out bigger. stickers.py renders the smooth .OVL
-- at the same size (STICKER_PX x size).
M.STICKER_PERMILLE = 210
M.STICKER_BASE_H = 64

-- stuck on the bottom-left corner of the picture, overlapping the frame a bit
local function place_sticker(opts, pl, pb, bottom_edge, jh, inside)
  local stk = opts.sticker
  if not stk then return end
  local cell = even(div(div(jh * M.STICKER_PERMILLE, 1000), M.STICKER_BASE_H)); if cell < 2 then cell = 2 end
  local sh = stk.h * cell
  local tb = bottom_edge - pb                    -- frame thickness below the picture
  local over = div(sh * 4, 10)
  if div(tb * 8, 10) < over then over = div(tb * 8, 10) end
  local x = pl + div(jh, 40)
  local y = pb - sh + over
  if tb <= 0 or inside then y = pb - sh - div(jh, 40) end  -- keep it inside the photo
  y = y - (stk.lift or 0) * cell                 -- sizes.json "lift": a bit higher
  if y < 0 then y = 0 end
  if opts.sticker_smooth then                    -- the module paints the smooth .OVL here
    M.sticker_at = { x = even(x), y = even(y), cell = cell, stk = stk }
    return
  end
  M.draw_sticker(stk, x, y, cell, opts.sticker_lookup or function(n)
    if n == "BLACK" then return "K" end
    return "W"
  end)
end

-- ------------------------------------------------------------------ frame designs
M.DESIGNS = { "film", "instax", "cinema", "stamp", "rounded", "border", "half", "none", "wedding", "bars", "receipt", "viewfinder", "strip" }
-- frames a guest can pick with up/down. The others come with something else: the
-- film strip and the couple's art frame (wedding) are retired (their slots stay so
-- saved choices keep their numbers), HALF FRAME is a MORE option, and RECEIPT / STRIP /
-- VIEWFINDER (like CineStill's strip) belong to a locked look on the film shelf.
local NOT_PICKABLE = { film = true, wedding = true, half = true, cinestill = true,
                       receipt = true, strip = true, viewfinder = true }
function M.pickable(style) return style == nil or not NOT_PICKABLE[style] end   -- nil = the film's own frame
M.DEFAULT_PAPER = { film = "K", instax = "W", cinema = "K", stamp = "W", rounded = "W", border = "W", half = "K", wedding = "W", bars = "W", cinestill = "K",
                    receipt = "K", viewfinder = "K", strip = "W" }

-- art frames made on the cell grid (tools/wedding_frames.py) carry their geometry:
-- "S n x1 y1 x2 y2" in cells, x2/y2 exclusive. n: 0 = photo window, 1/2 = receipt
-- slots (shot A / shot B), 3 = the receipt's date line.
M.RECEIPT = "A/CHDK/DATA/FRM/RECEIPT.STK"
M.VIEWFINDER = "A/CHDK/DATA/FRM/VIEWFIND.STK"
M.RECEIPT_OVL = "A/CHDK/DATA/FRM/RECEIPT.OVL"     -- smooth art, painted by the CanonMod module
M.STAMP_OVL = "A/CHDK/DATA/FRM/STAMP.OVL"         -- tinted template (tools/frame_overlays.py, *TINT*)
-- frames the module paints in C from a tinted template (paper, bite, ink colours passed
-- at shot time); the Lua drawing in M.stamp stays as the stock-module fallback
M.TINTED = { stamp = M.STAMP_OVL, rounded = "A/CHDK/DATA/FRM/ROUNDED.OVL" }
M.VIEWFINDER_OVL = "A/CHDK/DATA/FRM/VIEWFIND.OVL"
M.RECEIPT_DATE = "A/CHDK/DATA/FRM/RD/RD"          -- + position 0-5 + digit + ".OVL": the DATE line
M.RECEIPT_CAPTION = "A/CHDK/DATA/FRM/RD/RC"       -- same, the barcode caption's ddmmyy
M.STRIP = "A/CHDK/DATA/FRM/STRIP.STK"
M.STRIP_OVL = "A/CHDK/DATA/FRM/STRIP.OVL"
-- two-photo art frames: shot A fills slot 1, shot B slot 2, joined in the camera
-- (paste with the module, RAW sum + develop without). date = the receipt's printed date.
M.ART2 = {
  receipt = { stk = M.RECEIPT, ovl = M.RECEIPT_OVL, date = true },
  -- photo-booth strip, black and white. fit: each slot shows the middle 60% of the
  -- frame's height, shrunk in (CanonMod module, *SCALE*), not a 1:1 crop of the middle
  strip   = { stk = M.STRIP, ovl = M.STRIP_OVL, fit = 60 },
}
local slot_cache = {}
function M.art_slots(path)
  if slot_cache[path] then return slot_cache[path] end
  local f = io.open(path, "r")
  if not f then return nil end
  local t = {}
  for line in f:lines() do
    local aw, ah = string.match(line, "^STK1 (%d+) (%d+)")
    local n, x1, y1, x2, y2 = string.match(line, "^S (%d+) (%d+) (%d+) (%d+) (%d+)")
    if aw then t.aw, t.ah = tonumber(aw), tonumber(ah)
    elseif n then t[tonumber(n)] = { tonumber(x1), tonumber(y1), tonumber(x2), tonumber(y2) }
    elseif string.match(line, "^%d+:") then break end      -- runs start: no more S lines
  end
  f:close()
  if not t.aw then return nil end
  slot_cache[path] = t
  return t
end

-- one slot in JPEG pixels (relative to the JPEG area): x, y, w, h
function M.slot_px(sl, n, jw)
  local s = sl and sl[n]
  if not s then return nil end
  local cell = even(div(jw, sl.aw))
  return s[1] * cell, s[2] * cell, (s[3] - s[1]) * cell, (s[4] - s[2]) * cell
end

-- two-photo art frame, shot B: the rectangle of shot A's RAW to paste (slot 1), in
-- raw pixels, x and w on whole 8-pixel packing groups (the module's rule). The few
-- extra columns land on the paper, which B paints after the paste.
function M.two_paste_rect(style, jl, jt, jw, jh)
  local s1 = M.two_slots(style, jw, jh)
  if not s1 then return nil end
  local x, y, w, h = s1[1], s1[2], s1[3], s1[4]
  local ax = jl + x
  local px = ax - ax % 8
  local pw = ax + w - px
  pw = pw + (8 - pw % 8) % 8
  return px, jt + y, pw, h
end

-- a two-photo frame with `fit`: the part of every photo that is shrunk into its
-- slot, in JPEG pixels {x, y, w, h}: the middle of the frame, fit % of its height,
-- the slot's shape, all even. nil = the slot is a 1:1 crop (no fit set)
function M.two_source(style, jw, jh)
  local art = M.ART2[style]
  if not (art and art.fit) then return nil end
  local s1 = M.two_slots(style, jw, jh)
  if not s1 then return nil end
  local h = even(div(jh * art.fit, 100))
  local w = even(div(h * s1[3], s1[4]))
  if w > jw then w = even(jw); h = even(div(w * s1[4], s1[3])) end
  if w < s1[3] or h < s1[4] then return nil end
  return { even(div(jw - w, 2)), even(div(jh - h, 2)), w, h }
end

-- every two-photo frame's slots, in JPEG pixels {x, y, w, h}: slot 1 = shot A,
-- slot 2 = shot B. HALF FRAME: the two halves side by side (half_slice below);
-- RECEIPT / STRIP: stacked, read from their art file. One place for the paste,
-- the shooting-screen guide and anything else that needs to know where A and B go.
function M.two_slots(style, jw, jh)
  if style == "half" then
    local ao, aw = M.half_slice(jw, jh, "A")
    local bo, bw = M.half_slice(jw, jh, "B")
    return { ao, 0, aw, jh }, { bo, 0, bw, jh }
  end
  local art = M.ART2[style]
  local sl = art and M.art_slots(art.stk)
  local x1, y1, w1, h1 = M.slot_px(sl, 1, jw)
  local x2, y2, w2, h2 = M.slot_px(sl, 2, jw)
  if not (x1 and x2) then return nil end
  return { x1, y1, w1, h1 }, { x2, y2, w2, h2 }
end

-- HALF FRAME (like an Olympus Pen): exposure A keeps the LEFT half of the
-- sensor, exposure B the RIGHT half; the other half is painted black. The
-- camera then adds the two raw files together (black + picture = picture) and
-- develops them into ONE print: two portrait frames on one 35mm strip.
-- Each half paints its own share of the film strip, so the merge is seamless.
-- Returns x offset + width of the kept half (JPEG pixels) for letter A or B.
function M.half_slice(jw, jh, letter)
  local half = even(div(jw, 2))
  local gap = even(div(jw, 60))               -- black gap between the two frames
  if letter == "B" then return half + div(gap, 2), jw - half - div(gap, 2) end
  return 0, half - div(gap, 2)
end

-- ink = text colour that reads on the paper
local function ink_for(paper, dark)
  if paper == "K" then return "W" end
  if paper == "W" then return "K" end
  if dark then return "W" end
  return "K"
end

-- opts: style, paper (nil = design default, "W", "K" or {r,g,b}), dark (paper is dark),
--       border_pct, frame_no, label, date, caption
-- per-step paint times (ms) of the last stamp, for the field-test log
M.timing = ""
local function now() if get_tick_count then return get_tick_count() end return 0 end

function M.stamp(opts)
  local t0 = now()
  local jl, jt = rawop.get_jpeg_left(), rawop.get_jpeg_top()
  local jw, jh = rawop.get_jpeg_width(), rawop.get_jpeg_height()
  WL, BL = rawop.get_white_level(), rawop.get_black_level()
  local style = opts.style or "film"
  if style == "none" then
    if opts.date then
      local h = even(div(jh, 22))
      if not M.led_date(opts.date, jl + jw - h, jt + jh - div(h, 2)) then date7(opts.date, jl + jw - h, jt + jh - div(h, 2), h) end
    end
    place_sticker(opts, jl, jt + jh, jt + jh, jh)
    return
  end
  local paper = opts.paper or M.DEFAULT_PAPER[style] or "W"
  local dark = opts.dark
  if paper == "K" then dark = true elseif paper == "W" then dark = false end
  local ink = ink_for(paper, dark)
  local pr, pb = jl + jw, jt + jh             -- picture's bottom-right (for the date)
  local pl = jl                               -- picture's left edge (for the sticker)
  local date_done = false

  if style == "film" then
    -- 35mm negative: film base, 8 sprocket holes per side, edge print
    local B = even(div(jh * 14, 100))
    local side = even(div(jw * 15, 1000))
    rect(jl, jt, jw, B, paper)
    rect(jl, jt + jh - B, jw, B, paper)
    rect(jl, jt, side, jh, paper)
    rect(jl + jw - side, jt, side, jh, paper)
    local hole = dark and "W" or "K"
    local pitch = div(jw, 8)
    local hw = even(div(pitch * 36, 100))
    local hh = even(div(B * 48, 100))
    local r = even(div(hh, 5))
    local r2 = even(div(r, 2))
    local m = even(div(B * 9, 100))
    for i = 0, 7 do
      local x = jl + pitch * i + div(pitch - hw, 2)
      for _, y in ipairs({ jt + m, jt + jh - m - hh }) do
        rect(x, y + r, hw, hh - 2 * r, hole)
        rect(x + r, y, hw - 2 * r, hh, hole)
        rect(x + r2, y + r2, hw - 2 * r2, hh - 2 * r2, hole)
      end
    end
    local p = even(div(div(B * 22, 100), 7)); if p < 4 then p = 4 end
    local th = 7 * p
    local ty_top = jt + B - m - th
    local ty_bot = jt + jh - B + m
    local n = opts.frame_no or 1
    M.text(jl + side + div(pitch, 2), ty_top, opts.label or "CANONMOD 400", p, ink)
    local nt = string.format("%d", n)
    M.text(jl + jw - side - div(pitch, 2) - M.text_width(nt, p), ty_top, nt, p, ink)
    M.text(jl + side + div(pitch, 2), ty_bot, ">" .. nt .. "A", p, ink)
    M.text(jl + div(jw, 2), ty_bot, string.format("%d", n + 1), p, ink)
    pr, pb, pl = jl + jw - side, jt + jh - B, jl + side

  elseif style == "instax" then
    -- Instax WIDE proportions (108x86mm film, 99x62mm picture)
    local side = even(div(jw * 42, 1000))
    local top = even(div(jh * 75, 1000))
    local bot = even(div(jh * 200, 1000))
    rect(jl, jt, jw, top, paper)
    rect(jl, jt + jh - bot, jw, bot, paper)
    rect(jl, jt, side, jh, paper)
    rect(jl + jw - side, jt, side, jh, paper)
    local p = even(div(bot, 34)); if p < 4 then p = 4 end
    local ty = jt + jh - bot + div(bot - 7 * p, 2)
    if opts.caption and opts.caption ~= "" then M.text(jl + side + 2 * p, ty, opts.caption, p, ink) end
    pr, pb, pl = jl + jw - side, jt + jh - bot, jl + side      -- date: LED, in the picture (below)

  elseif style == "cinema" then
    -- 2.39:1 letterbox, caption like a subtitle in the bottom bar
    local bar = even(div(jh - div(jw * 100, 239), 2))
    rect(jl, jt, jw, bar, paper)
    rect(jl, jt + jh - bar, jw, bar, paper)
    local p = even(div(bar, 22)); if p < 4 then p = 4 end
    if opts.caption and opts.caption ~= "" then
      M.text(jl + div(jw - M.text_width(opts.caption, p), 2), jt + jh - bar + div(bar - 7 * p, 2), opts.caption, p, ink)
    end
    pb = jt + jh - bar                                         -- date: LED, in the picture (below)

  elseif style == "stamp" then
    -- postage stamp: border with perforation bites + "1ST" like a UK stamp. With the
    -- CanonMod module it is painted smooth in C (*TINT*, opts.overlay_done); these
    -- rectangles are the fallback for the stock module.
    local t = even(div(jh * 6, 100))
    if not opts.overlay_done then
    rect(jl, jt, jw, t, paper)
    rect(jl, jt + jh - t, jw, t, paper)
    rect(jl, jt, t, jh, paper)
    rect(jl + jw - t, jt, t, jh, paper)
    local bite = dark and "W" or "K"
    local rr = even(div(t * 38, 100))
    local pitch = even(rr * 3)
    local nx = div(jw, pitch)
    local ox = jl + div(jw - (nx - 1) * pitch, 2)
    for i = 0, nx - 1 do
      disc(ox + i * pitch, jt, rr, bite)
      disc(ox + i * pitch, jt + jh, rr, bite)
    end
    local ny = div(jh, pitch)
    local oy = jt + div(jh - (ny - 1) * pitch, 2)
    for i = 0, ny - 1 do
      disc(jl, oy + i * pitch, rr, bite)
      disc(jl + jw, oy + i * pitch, rr, bite)
    end
    local p = even(div(t, 9)); if p < 4 then p = 4 end
    M.text(jl + jw - 2 * t - M.text_width("1ST", 2 * p), jt + 2 * t, "1ST", 2 * p, "W")
    end
    pr, pb, pl = jl + jw - t, jt + jh - t, jl + t

  elseif style == "rounded" then
    -- thin border + soft rounded picture corners (module: painted in C, *TINT*)
    local t = even(div(jh * 25, 1000))
    local R = even(div(jh * 7, 100))
    local x0, y0, x1, y1 = jl + t, jt + t, jl + jw - t, jt + jh - t
    if not opts.overlay_done then
    rect(jl, jt, jw, t, paper)
    rect(jl, jt + jh - t, jw, t, paper)
    rect(jl, jt, t, jh, paper)
    rect(jl + jw - t, jt, t, jh, paper)
    for yy = 0, R - 2, 2 do
      local dy = R - yy - 1
      local cut = R - isqrt(R * R - dy * dy)
      if cut > 0 then
        rect(x0, y0 + yy, cut, 2, paper)                -- top-left
        rect(x1 - cut, y0 + yy, cut, 2, paper)          -- top-right
        rect(x0, y1 - yy - 2, cut, 2, paper)            -- bottom-left
        rect(x1 - cut, y1 - yy - 2, cut, 2, paper)      -- bottom-right
      end
    end
    end
    pr, pb, pl = x1, y1, x0

  elseif style == "half" then
    local letter = opts.half_letter or "A"
    local off, pw = M.half_slice(jw, jh, letter)
    local x0 = jl + off                         -- this exposure's half
    -- 1. the other half: black (default), "keep" (A whose B will paste it
    --    anyway: saves ~2 s), or "gap" (B after A was pasted in: only the gap)
    local other = opts.half_other
    if letter == "A" then
      if other ~= "keep" then rect(x0 + pw, jt, jw - pw, jh, "K") end
    elseif other == "gap" then
      local _, apw = M.half_slice(jw, jh, "A")
      rect(jl + apw, jt, off - apw, jh, "K")
    else
      rect(jl, jt, off, jh, "K")
    end
    -- 2. no film-strip decoration (the painted sprocket strip looked pixelated):
    --    just the two pictures and the black gap between them
    pr, pb, pl = x0 + pw, jt + jh, x0
    -- date only on B (bottom-right of the print), sticker only on A (bottom-left)
    if letter == "A" then opts.date = nil else opts.sticker = nil end

  elseif style == "viewfinder" then
    -- dark film viewfinder (tools/wedding_frames.py -> DATA/FRM/VIEWFIND.STK)
    local look = opts.sticker_lookup or function(n) if n == "BLACK" then return "K" end return "W" end
    if not opts.overlay_done then M.draw_art_file(M.VIEWFINDER, jl, jt, jw, look) end   -- pixel fallback
    opts.sticker = nil
    local x, y, w, h = M.slot_px(M.art_slots(M.VIEWFINDER), 0, jw)
    if x then pr, pb = jl + x + w, jt + y + h end      -- LED date inside the window's corner

  elseif M.ART2[style] then
    -- RECEIPT / STRIP (two shots stacked, like a photo-booth strip):
    -- A keeps slot 1, B slot 2. With the CanonMod module B pastes A's slot 1 in
    -- the raw hook (half_other "gap"); otherwise the two RAWs are added up later,
    -- so A must be black outside slot 1 and B black inside it (black + picture = picture).
    local art = M.ART2[style]
    local sl = M.art_slots(art.stk)
    local letter = opts.half_letter or "A"
    local other = opts.half_other
    local look = opts.sticker_lookup or function(n) if n == "BLACK" then return "K" end return "W" end
    opts.sticker = nil
    date_done = true
    if not sl then
      -- art missing on the card: plain black frame so the shot is still usable
      local t = even(div(jh * 3, 100))
      rect(jl, jt, jw, t, "K"); rect(jl, jt + jh - t, jw, t, "K")
      rect(jl, jt, t, jh, "K"); rect(jl + jw - t, jt, t, jh, "K")
    elseif letter == "A" and other == "keep" then
      -- B pastes this slot into the receipt: A stays a plain photo (nothing to paint)
    elseif letter == "A" then
      local x, y, w, h = M.slot_px(sl, 1, jw)
      rect(jl, jt, jw, y, "K")                                -- above slot 1
      rect(jl, jt + y + h, jw, jh - y - h, "K")               -- below
      rect(jl, jt + y, x, h, "K")                             -- left
      rect(jl + x + w, jt + y, jw - x - w, h, "K")            -- right
    else
      if not opts.overlay_done then M.draw_art_file(art.stk, jl, jt, jw, look) end   -- pixel fallback
      if letter == "B" and other ~= "gap" then                -- not pasted: slot 1 comes from A's RAW
        local x, y, w, h = M.slot_px(sl, 1, jw)
        rect(jl + x, jt + y, w, h, "K")
      end
      if letter == "B" and art.date and opts.date and not opts.overlay_done then   -- fallback: pixel font
        local x, y, w, h = M.slot_px(sl, 3, jw)
        if x then
          local p = even(div(jw, sl.aw))
          M.text(jl + x + div(w - M.text_width(opts.date, p), 2), jt + y, opts.date, p, "K")
        end
      end
    end

  elseif style == "cinestill" then
    -- CineStill 800T film strip (only on the CineStill film, which locks it):
    -- black film base, 8 dark sprocket holes with a thin umber rim, lemon edge print
    -- along the outer edges: "8100-n   CINESTILL 800T" on top, "n   >nA" below
    -- (only a fallback: normally the realistic pre-rendered strip is already in
    -- the raw data, painted by the CanonMod module -> opts.overlay_done)
    if opts.overlay_done then
      M.timing = "cinestill overlay"
      return
    end
    local look = opts.sticker_lookup or function() return "W" end
    -- CSEDGE / CSRIM are painted brighter + redder: the CineStill curve and Canon's
    -- colour crush them (measured on the camera) to lemon text and a dark rust rim
    local inkc, rim = look("CSEDGE"), look("CSRIM")
    local B = even(div(jh * 16, 100))
    rect(jl, jt, jw, B, "K")
    rect(jl, jt + jh - B, jw, B, "K")
    rect(jl, jt, even(div(jw, 100)), jh, "K")
    rect(jl + jw - even(div(jw, 100)), jt, even(div(jw, 100)), jh, "K")
    local pitch = div(jw, 8)
    local hw, hh = even(div(pitch * 52, 100)), even(div(B * 50, 100))
    local r = even(div(hw, 6))
    local t = even(div(jw, 250)); if t < 2 then t = 2 end
    local p = even(div(B, 26)); if p < 4 then p = 4 end
    local th = 7 * p
    local holes = { jt + B - div(B * 4, 100) - hh, jt + jh - B + div(B * 4, 100) }
    for i = 0, 7 do
      local x = jl + pitch * i + div(pitch - hw, 2)
      for _, y in ipairs(holes) do
        rect(x, y + r, hw, hh - 2 * r, rim)                 -- rounded rim
        rect(x + r, y, hw - 2 * r, hh, rim)
        rect(x + t, y + r, hw - 2 * t, hh - 2 * r, "K")     -- dark hole inside
        rect(x + r, y + t, hw - 2 * r, hh - 2 * t, "K")
      end
    end
    local n = opts.frame_no or 1
    local nt = string.format("%d", n)
    local ty_top = jt + div(holes[1] - jt - th, 2)
    local ty_bot = holes[2] + hh + div(jt + jh - holes[2] - hh - th, 2)
    M.text(jl + div(jw * 22, 100), ty_top, "8100-" .. nt, p, inkc)
    local title = "CINESTILL 800T"
    M.text(jl + jw - div(jw * 6, 100) - M.text_width(title, p), ty_top, title, p, inkc)
    M.text(jl + div(jw * 38, 100), ty_bot, nt, p, inkc)
    local na = ">" .. nt .. "A"
    M.text(jl + jw - div(jw * 14, 100) - M.text_width(na, p), ty_bot, na, p, inkc)
    if opts.date then
      M.text(jl + div(jw * 6, 100), ty_bot, opts.date, p, inkc)
    end
    opts.sticker = nil
    date_done = true
    pb = jt + jh - B

  elseif style == "bars" then
    -- plain paper bars top and bottom, full-width picture (like a post on white)
    local bar = even(div(jh * 8, 100))
    rect(jl, jt, jw, bar, paper)
    rect(jl, jt + jh - bar, jw, bar, paper)
    pb = jt + jh - bar                                         -- date: LED, in the picture (below)

  elseif style == "border" then
    local t = even(div(jh * (opts.border_pct or 3), 100))
    rect(jl, jt, jw, t, paper)
    rect(jl, jt + jh - t, jw, t, paper)
    rect(jl, jt, t, jh, paper)
    rect(jl + jw - t, jt, t, jh, paper)
    pr, pb, pl = jl + jw - t, jt + jh - t, jl + t
  end

  local t1 = now()
  place_sticker(opts, pl, pb, jt + jh, jh, style == "film")   -- film: don't cover the edge print
  local t2 = now()

  if opts.date and not date_done then
    -- subtle orange LED date inside the picture's bottom-right; old stamp if no module
    local h = even(div(jh, 22))
    if not M.led_date(opts.date, pr - h, pb - div(h, 2)) then
      date7(opts.date, pr - h, pb - div(h, 2), h)
    end
  end
  M.timing = string.format("frame %d sticker %d date %d", t1 - t0, t2 - t1, now() - t2)
end

return M

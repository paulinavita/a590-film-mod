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
local function date7(txt, right, bottom, h)
  local w = even(div(h * 55, 100))
  local s = even(div(h, 7)); if s < 4 then s = 4 end
  local gap = even(div(w, 3))
  local x = right - string.len(txt) * (w + gap)
  local y = bottom - h
  for pass = 1, 2 do
    local col, off = "K", s
    if pass == 2 then col, off = "W", 0 end
    local xx = x
    for i = 1, string.len(txt) do
      digit(string.sub(txt, i, i), xx + off, y + off, w, h, s, col)
      xx = xx + w + gap
    end
  end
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

-- stuck on the bottom-left corner of the picture, overlapping the frame a bit
local function place_sticker(opts, pl, pb, bottom_edge, jh, inside)
  local stk = opts.sticker
  if not stk then return end
  local cell = even(div(div(jh * 105, 1000), stk.h)); if cell < 2 then cell = 2 end
  local sh = stk.h * cell
  local tb = bottom_edge - pb                    -- frame thickness below the picture
  local over = div(sh * 4, 10)
  if div(tb * 8, 10) < over then over = div(tb * 8, 10) end
  local x = pl + div(jh, 40)
  local y = pb - sh + over
  if tb <= 0 or inside then y = pb - sh - div(jh, 40) end  -- keep it inside the photo
  M.draw_sticker(stk, x, y, cell, opts.sticker_lookup or function(n)
    if n == "BLACK" then return "K" end
    return "W"
  end)
end

-- ------------------------------------------------------------------ frame designs
M.DESIGNS = { "film", "instax", "cinema", "stamp", "rounded", "border", "half", "none", "wedding", "bars" }
M.DEFAULT_PAPER = { film = "K", instax = "W", cinema = "K", stamp = "W", rounded = "W", border = "W", half = "K", wedding = "W", bars = "W", cinestill = "K" }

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
    if opts.date then date7(opts.date, jl + jw - div(jh, 22), jt + jh - div(jh, 44), even(div(jh, 22))) end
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
    if opts.date then
      local dp = even(div(p * 2, 3)); if dp < 4 then dp = 4 end
      M.text(jl + jw - side - 2 * p - M.text_width(opts.date, dp), ty + 7 * p - 7 * dp, opts.date, dp, ink)
    end
    date_done = true
    pr, pb, pl = jl + jw - side, jt + jh - bot, jl + side

  elseif style == "cinema" then
    -- 2.39:1 letterbox, caption like a subtitle in the bottom bar
    local bar = even(div(jh - div(jw * 100, 239), 2))
    rect(jl, jt, jw, bar, paper)
    rect(jl, jt + jh - bar, jw, bar, paper)
    local p = even(div(bar, 22)); if p < 4 then p = 4 end
    if opts.caption and opts.caption ~= "" then
      M.text(jl + div(jw - M.text_width(opts.caption, p), 2), jt + jh - bar + div(bar - 7 * p, 2), opts.caption, p, ink)
    end
    if opts.date then
      local dp = even(div(p * 2, 3)); if dp < 4 then dp = 4 end
      M.text(jl + jw - 3 * p - M.text_width(opts.date, dp), jt + div(bar - 7 * dp, 2), opts.date, dp, ink)
    end
    date_done = true
    pb = jt + jh - bar

  elseif style == "stamp" then
    -- postage stamp: border with perforation bites + "1ST" like a UK stamp
    local t = even(div(jh * 6, 100))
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
    pr, pb, pl = jl + jw - t, jt + jh - t, jl + t

  elseif style == "rounded" then
    -- thin border + soft rounded picture corners
    local t = even(div(jh * 25, 1000))
    rect(jl, jt, jw, t, paper)
    rect(jl, jt + jh - t, jw, t, paper)
    rect(jl, jt, t, jh, paper)
    rect(jl + jw - t, jt, t, jh, paper)
    local R = even(div(jh * 7, 100))
    local x0, y0, x1, y1 = jl + t, jt + t, jl + jw - t, jt + jh - t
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
    -- 2. this half's share of the film strip: bands, sprocket holes, edge print
    local B = even(div(jh * 12, 100))
    local hole = dark and "W" or "K"
    rect(x0, jt, pw, B, paper)
    rect(x0, jt + jh - B, pw, B, paper)
    local pitch = div(pw, 4)
    local hw = even(div(pitch * 36, 100))
    local hh = even(div(B * 46, 100))
    local r = even(div(hh, 5))
    local m = even(div(B * 10, 100))
    for i = 0, 3 do
      local x = x0 + pitch * i + div(pitch - hw, 2)
      for _, y in ipairs({ jt + m, jt + jh - m - hh }) do
        rect(x, y + r, hw, hh - 2 * r, hole)
        rect(x + r, y, hw - 2 * r, hh, hole)
      end
    end
    local p = even(div(div(B * 22, 100), 7)); if p < 4 then p = 4 end
    local label = string.format("%d", opts.frame_no or 1) .. letter
    M.text(x0 + div(pitch, 2), jt + B - 7 * p - div(m, 2), (letter == "A") and (opts.label or "CANONMOD HALF") or "", p, ink)
    M.text(x0 + pw - div(pitch, 2) - M.text_width(label, p), jt + B - 7 * p - div(m, 2), label, p, ink)
    pr, pb, pl = x0 + pw, jt + jh - B, x0
    -- date only on B (bottom-right of the print), sticker only on A (bottom-left)
    if letter == "A" then opts.date = nil else opts.sticker = nil end

  elseif style == "wedding" then
    -- the couple's art frame (frame/ -> tools/frame_art.py -> DATA/FRM/WEDDING.STK)
    M.draw_art_file(opts.art_path or "A/CHDK/DATA/FRM/WEDDING.STK", jl, jt, jw, opts.sticker_lookup or function(n)
      if n == "BLACK" then return "K" end
      return "W"
    end)
    opts.sticker = nil                          -- the art is busy enough
    -- date: inside the photo window, top right under the drums
    if opts.date then
      local h = even(div(jh, 26))
      date7(opts.date, jl + div(jw * 89, 100), jt + div(jh * 24, 100) + h, h)
    end
    date_done = true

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
    if opts.date then
      local dp = even(div(bar, 18)); if dp < 4 then dp = 4 end
      M.text(jl + jw - 3 * dp - M.text_width(opts.date, dp), jt + jh - bar + div(bar - 7 * dp, 2), opts.date, dp, ink)
    end
    date_done = true
    pb = jt + jh - bar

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
    local h = even(div(jh, 22))
    date7(opts.date, pr - h, pb - div(h, 2), h)
  end
  M.timing = string.format("frame %d sticker %d date %d", t1 - t0, t2 - t1, now() - t2)
end

return M

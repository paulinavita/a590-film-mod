-- CMFX: in-camera film effects, painted into the raw sensor data inside the
-- raw hook (before Canon makes the JPEG). EXPERIMENTAL.
--
-- A filter over all 8 million pixels is far too slow in camera Lua, so this
-- works STOCHASTICALLY: it visits as many random spots as it can within a
-- time budget and changes a small clump of pixels at each. Canon's own
-- processing (demosaic, JPEG, downscaling on screens) blends them together.
--
--   grain      random 4x4 clumps darkened/brightened a little, mostly in the
--              mid-tones. Scaling keeps each clump's own colour = neutral grain.
--   edges      dark specks, denser towards the corners (vignette / burnt edges)
--   leak       warm specks, denser towards one edge (light leak glow)
--
-- Integers only (CHDK Lua). Every division goes through div(); the same file
-- runs on the Mac (tools/fx_preview.mjs) for previews.

local M = {}

local function div(a, b) local q = a / b; return q - q % 1 end
local function abs(a) if a < 0 then return -a end return a end

-- small LCG pair (no 32-bit overflow: values stay below 2^31)
local s1, s2 = 12345, 6789
local function rnd(n)                      -- 0 .. n-1
  s1 = (s1 * 1103 + 12345) % 32768
  s2 = (s2 * 1301 + 4021) % 32749
  return (s1 * 32749 + s2) % n
end

function M.seed(a) s1 = a % 32768; s2 = (a * 7) % 32749 end

-- opts: grain, edges (0..1000), leak ("none"|"left"|"right"|"top"|"corner"),
--       leak_amt (0..1000), budget_ms
-- returns spots visited, spots changed, time used (ms)
function M.apply(o)
  local jl, jt = rawop.get_jpeg_left(), rawop.get_jpeg_top()
  local jw, jh = rawop.get_jpeg_width(), rawop.get_jpeg_height()
  local bl, wl = rawop.get_black_level(), rawop.get_white_level()
  local span = wl - bl
  local cfa = rawop.get_cfa_offsets()
  local rx, ry = cfa.r.x, cfa.r.y
  local g1x, g1y = cfa.g1.x, cfa.g1.y
  local g2x, g2y = cfa.g2.x, cfa.g2.y
  local bx, by = cfa.b.x, cfa.b.y

  local grain = o.grain or 0
  local edges = o.edges or 0
  local leak = o.leak or "none"
  local leak_amt = o.leak_amt or 0
  local budget = o.budget_ms or 1500

  local cx, cy = jl + div(jw, 2), jt + div(jh, 2)
  local rnorm = div(div(jw, 2) * div(jw, 2) + div(jh, 2) * div(jh, 2), 1000)   -- r^2 -> 0..1000
  local hw, hh = div(jw, 4), div(jh, 4)      -- random grid of 4x4 clumps (2x2 Bayer blocks x4)

  -- scale one 2x2 Bayer block towards black (f < 1000) or up (f > 1000)
  local function scale_block(x, y, f)
    for _, d in ipairs({ { rx, ry }, { g1x, g1y }, { g2x, g2y }, { bx, by } }) do
      local px, py = x + d[1], y + d[2]
      local v = rawop.get_pixel(px, py) - bl
      v = div(v * f, 1000)
      if v > span then v = span end
      if v < 0 then v = 0 end
      rawop.set_pixel(px, py, bl + v)
    end
  end

  local t0 = get_tick_count()
  local visited, changed = 0, 0
  while get_tick_count() - t0 < budget do
    for _ = 1, 32 do                        -- check the clock every 32 spots
      local x = jl + rnd(hw) * 4
      local y = jt + rnd(hh) * 4
      visited = visited + 1
      local dx, dy = x - cx, y - cy
      local r = div(dx * dx, rnorm) + div(dy * dy, rnorm)          -- 0 (centre) .. ~1000 (corner)

      -- 1. dark edges: speck probability rises from r=350 outwards
      if edges > 0 and r > 350 and rnd(1000) < div(edges * (r - 350), 650) then
        rawop.fill_rect(x, y, 4, 4, bl + div(span, 40))
        changed = changed + 1

      -- 2. light leak: warm speck, denser near the chosen edge
      elseif leak ~= "none" and leak_amt > 0 then
        local d = 1000
        if leak == "left" then d = div((x - jl) * 1000, jw)
        elseif leak == "right" then d = div((jl + jw - x) * 1000, jw)
        elseif leak == "top" then d = div((y - jt) * 1000, jh)
        elseif leak == "corner" then d = div(((x - jl) + (y - jt)) * 500, jw) end
        if d < 300 and rnd(1000) < div(leak_amt * (300 - d), 300) then
          -- push red hard, green a little: reads as an orange glow after processing
          for yy = 0, 2, 2 do for xx = 0, 2, 2 do
            local px, py = x + xx + rx, y + yy + ry
            rawop.set_pixel(px, py, wl)
            px, py = x + xx + g1x, y + yy + g1y
            local g = rawop.get_pixel(px, py)
            rawop.set_pixel(px, py, g + div((wl - g) * 45, 100))
          end end
          changed = changed + 1
        end
      end

      -- 3. grain: mid-tones get the most
      if grain > 0 then
        local g = rawop.get_pixel(x + g1x, y + g1y) - bl
        local lum = div(g * 1000, span)
        local mid = 1000 - div(abs(2 * lum - 1000) * 7, 10)
        if rnd(1000) < div(grain * mid, 1000) then
          local f
          if rnd(2) == 0 then f = 1000 - 90 - rnd(160) else f = 1000 + 80 + rnd(140) end
          scale_block(x, y, f); scale_block(x + 2, y, f)
          scale_block(x, y + 2, f); scale_block(x + 2, y + 2, f)
          changed = changed + 1
        end
      end
    end
  end
  return visited, changed, get_tick_count() - t0
end

return M

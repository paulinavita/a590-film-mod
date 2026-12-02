# Fast in-camera half print ("paste")

Field log 2026-11-26 (stock CHDK): A 11.1 s, B 10.8 s, join 45.4 s, develop 5.4 s
→ about 61 s from pressing B to the print. Goal: a few seconds.

## Idea
While B is in the raw hook, copy A's kept half from A's RAW file straight into
B's sensor buffer. Canon then makes B's JPEG from the joined data: B **is** the
print. No raw_merge temp files, no develop shot, no RAW for B.

## Checked against CHDK 1.6 source (Anda2012/CHDK @ 09a9a48, release-1_6)
| Question | Answer | Where |
|---|---|---|
| Can the join run in the background? | No: `raw_merge_add_file` reads/writes whole files in one blocking call; scripts have no threads | `modules/raw_merge.c` |
| Can develop be folded into B? | No: script hook runs first, then develop reads the file over the whole buffer and returns | `core/raw.c raw_process()` |
| Can a module reach the live buffer? | Yes: `get_raw_image_addr` (same pointer `set_raw_pixel` paints) is exported | `modules/module_exportlist.c` |
| File access from a module? | `open/lseek/read/close`, `malloc`, `stat` exported; CHDK's own develop reads files with these inside the shot | `platform/generic/wrappers.c`, `core/raw.c` |
| CRW layout = buffer layout? | Yes: CRW is written straight from the buffer; same 10-bit packing (8 px = 10 bytes) | `core/raw.c raw_savefile`, `set_raw_pixel` |
| Module loads on our 6355 core? | `_rawop.flt` asks for ANY branch, build ≥ 0, ANY platform, only the cam-sensor API version; imports bound by name hash | `modules/raw_merge.c _module_info`, `module_load.c` |
| Lua change needed? | No: Lua passes the filename string straight to the module, so `raw_merge_add_file("*PASTE*|…")` reaches new code. `lua.flt` untouched | `modules/luascript.c` |

A590: 3336×2480 raw, 10 bit, 4170 bytes/row, CRW 10,346,400 bytes, JPEG area 24,21 3264×2448.

## Pieces
- `tools/chdk/raw_merge.c` (+ `raw_merge_paste.patch`): stock file + paste mode
  (`*PASTE*?` feature test; `*PASTE*|path|x|y|w|h` copies whole 8-pixel groups,
  16 rows per read). CRW only. Any failure returns false, nothing else changes.
- `tools/chdk/build_rawop.sh`: pinned source + xPack GCC 10.3.1 (sha256 checked; CHDK 1.6 refuses GCC 11+),
  builds the **stock** module first and compares with the official zip, then the
  patched one → `sdcard/CHDK/MODULES/_rawop.flt`.
- `tools/sdcard.sh update`: copies it; keeps the card's stock copy as `MODULES/_rawop.stk`.
- `CANONMOD.LUA`: feature test at start. With the module: A saves CRW and skips the
  black-out (~2 s saved); B saves no RAW, pastes A in the hook (timeout 30 s),
  paints only the gap + its own strip, is logged as `P`; A's RAW deleted.
  Without it: exactly the old merge + develop path.
- App `roll.js`: hides an A whose print row (`P`) follows, with or without a B.
- Simulator: `node test/camera_sim.mjs` (stock) and `CM_PASTE=1 node test/camera_sim.mjs`.

## Risks still open (only the camera can answer)
1. Reading a file from the script while Canon waits in the raw hook: CHDK's develop
   does the same reads from the capture task; ours runs in the script task. If it
   fails, the paste returns false → "JOIN FAILED", B stays a normal half (phone app joins).
2. Speed: reads ~10 MB (whole rows) inside the hook. Estimate 2–5 s on the 1 GB card;
   logged as `paste NNNNms` in `CHDK/LOGS/CMHALF.LOG`.
3. Source snapshot may be a few revisions newer than 6355 → the stock-build
   comparison in the build script is the gate.
4. With the module, A's own JPEG keeps its right half (no black); harmless, the
   app hides A once the print exists.

Undo: copy `MODULES/_rawop.stk` back over `MODULES/_rawop.flt` on the card.

---
name: verify
description: How to verify CanonMod changes at their real surfaces (SD-card CLI, phone web app in Chrome; the camera itself is only on the user's desk).
---

# Verifying CanonMod

Surfaces:
1. **Camera (CHDK Lua on the A590)** — only the user can run it. Put the build on the card
   (`tools/sdcard.sh update /Volumes/CANONMOD`, card unlocked), have them use the camera +
   the checklist artifact https://claude.ai/artifact/78cZ4ssSAgv4yCge4yfmNu, then read their
   results with ArtifactData (`list`, collection `results`) and check photos with
   `python3 tools/check_photos.py <folder with IMG_*.JPG + ROLL.CSV>` (copy photos off the card
   first; never Quick Look files on the card — it blocks eject).
2. **SD card CLI** — run against a scratch folder: `CANONMOD_TEST=1 tools/sdcard.sh update /tmp/x`
   (test mode skips the /Volumes + FAT checks; `format` refuses in test mode).
3. **Phone web app** — serve `app/` (`cd app && python3 -m http.server 8767`) and drive real
   Chrome with puppeteer-core (`executablePath` = /Applications/Google Chrome.app/...).
   Upload via the hidden `#files` input (`elementHandle.uploadFile(...)`), wait until every
   `#grid figure` has a `<canvas>`, read `figcaption`s, screenshot at 430 px wide (phone).
   Plain `chrome --headless --screenshot` exits before images decode: use puppeteer.

Gotchas:
- puppeteer-core is not a project dependency; install it in a temp dir.
- Test photos with a reset camera clock carry EXIF dates of 1980 — useful for date probes.

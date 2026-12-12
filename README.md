# AEGIS Top 100

Rankings for the AEGIS MIR4 private server, read from in-game screens.
Live site (once Pages is on): https://itsme1tan.github.io/aegis-rankings/

Pages: `index.html` (rankings), `leaders.html` (server leaders), `player.html?p=<slug>` (player), `me.html` (enzoya).
Plain HTML, CSS and JS. No build step.

## Add a scan

1. The scanner writes a folder like `/workspace/aegis-inbox/2026-12-11_2307/` with `aegis_top50.json` (or `aegis_top100.json`),
   optional `players/<slug>.json` history files and `<slug>_{character,equip,equip_set2,train}.png` screenshots.
2. Run `python3 scripts/ingest.py /workspace/aegis-inbox/<folder>` (needs Pillow).
   It copies the scan to `data/scans/<id>.json`, updates `data/latest.json` and `data/index.json`,
   rebuilds `data/players/<slug>.json` across all scans and writes `img/<slug>/<tab>.webp`.
   Rerunning the same folder replaces that scan. `python3 scripts/ingest.py --rebuild` rebuilds from `data/` only.
3. Preview locally (`python3 -m http.server 8770`), get Juan's ok, then commit and push.

Only the newest screenshots per player are kept to keep the repo small.

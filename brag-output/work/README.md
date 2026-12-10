# Demo video source: reuse this before re-capturing anything

This folder holds everything `../brag.mp4` is built from: real screenshots of the running app (the framed triage board: theatre-green band, gauge clocks, sentence-case copy), the Power BI feed it was cut with, and the scripts that composite and render it. **To change the video (copy, timing, colours, a scene), edit `comp.html` and re-render.** You only need the running app again for a screen or state that isn't in `shots/`.

## What's here

- `shots/`: Playwright captures at 2× pixel density, 1600px-wide CSS viewport, from `capture.js`:
  - `type/000.png`–`032.png`: James Wilson (Viewer) filling in "Raise a ticket" for TKT000033 (1200px viewport, so the form never scrolls).
  - `triage/0.png`–`3.png`: Alex Thompson (Admin) triaging it: empty → High → Priya Nair → hovering "Approve and assign" (1200px viewport: the form is taller than 900px).
  - `tickets.png`, `dashboard.png`, `viewer_dash.png`, `email_ticket.png`, `inbox.png`, `transfer.png`, `users.png`, `detail7.png`, `after_submit.png`, `triaged.png`: full pages.
  - `boxes.json`: positions (CSS px) of the rows, columns, panels and buttons the camera frames. `render.js` injects it into `comp.html`, so after a re-capture the camera, rings, clicks and capability crops follow the new layout with no hand-edited coordinates.
- `feed.json`: the `/api/v1/powerbi/tickets/` payload at capture time (33 tickets).
- `pbi_data.py` → `pbi_data.json`: the Power BI measures recomputed from `feed.json` with the semantic model's DAX logic.
- `comp.html`: the video itself, a pure-function-of-time HTML/JS composition (scene timings are in `../brag-plan.md`). It uses the app's own font file and the colour tokens from `DESIGN.md`; the stage is the theatre-green frame.
- `render.js`: the headless-Chromium renderer. `node render.js stills "1.2,5.4"` writes preview JPEGs; `node render.js video` writes `video_noaudio.mp4`.
- `music.py`: synthesizes the soundtrack and the two UI clicks to `music.wav` (numpy, no samples).
- `sheet.py`: builds a contact sheet from rendered stills, for checking a change.

## Rebuild the video from what's here (no app needed)

```bash
cd brag-output/work
ln -sf "$(python3 -c 'import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())')" /usr/local/bin/ffmpeg
(cd ../.. && python3 -m http.server 8123 --bind 127.0.0.1 &)   # serve the repo root (comp.html loads static/fonts)
python3 music.py                                                # -> music.wav
NODE_PATH=$(npm root -g) node render.js video                   # -> video_noaudio.mp4 (918 frames)
ffmpeg -y -i video_noaudio.mp4 -i music.wav \
  -filter_complex "[1:a]loudnorm=I=-14:TP=-1.5:LRA=7,aresample=48000[a]" \
  -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 192k -movflags +faststart -shortest ../brag.mp4
ffmpeg -y -i ../brag.mp4 -frames:v 1 -q:v 2 ../brag.jpg          # poster = frame 0, a settled frame
```

## Re-capturing (new screen, new data, new flow)

1. Seed and start the app with mail printed to the console instead of sent. `EMAIL_BACKEND` is fixed in `tickit/settings.py`, so override it with a throwaway settings module kept outside the repo rather than an environment variable:
   ```bash
   mkdir -p /tmp/capture && cat > /tmp/capture/capture_settings.py <<'PY'
   from tickit.settings import *  # noqa
   EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
   POWERBI_API_KEY = 'capture-only-local-key'   # only for fetching feed.json locally
   PY
   export PYTHONPATH=/tmp/capture DJANGO_SETTINGS_MODULE=capture_settings
   python manage.py migrate && python manage.py seed_data && python manage.py seed_data --retime
   python manage.py runserver 127.0.0.1:8000
   ```
   Use a fresh database for a capture; never re-seed someone's shared demo database.
2. For the email scenes, pass two raw messages to `vats.inbound.process_message` in `python manage.py shell`: one from a seeded employee (it becomes TKT000032, the ticket the "Tickets by email" card shows) and one from an outside address (it is held in Emails to review).
3. Run `node capture.js`. It raises TKT000033, triages it, captures every screen, and rewrites `shots/boxes.json`.
4. Re-fetch `feed.json` from `/api/v1/powerbi/tickets/?key=capture-only-local-key` (save it as one compact JSON line, as committed), run `python3 pbi_data.py`, check the insight copy in `comp.html` (93.9%, both breaches in one queue) still matches, then render stills with `node render.js stills` and look at them before rendering the video.

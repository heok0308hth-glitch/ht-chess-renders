---
name: "chess-shorts"
description: "Make a high-quality vertical chess highlight Short (25–40 s, 1080×1920) of a famous game in the HT halftone-comic style, 2D↔3D, with engine-checked !!/?? annotations and an original synced score. Use for any \"체스 쇼츠\", chess Shorts, chess highlight or brilliant-move video request."
---

# Chess Shorts (HT style)

One command turns a PGN into a finished Short: engine analysis → automatic annotations → beat-synced
timeline → calm camera plan → halftone 3D/2D render → original score → MP4 + QA sheets.
Reply to the user in Korean. Start each reply with the marker their preferences ask for.

## The look (do not drift from it)
- Printed comic: cream paper `#efe8da`, ink `#141210`, two riso spot inks only: red `#e2412f` (mistakes, checks,
  checkmate) and teal `#12a5a0` (great / brilliant). Halftone dots, ink outlines, paper grain.
- **Black pieces always carry a white rim plus a thin outer ink line** (the user asked for this; never remove it).
- 2D = top-down diagram whose tokens are the true silhouettes of the 3D pieces; 3D = the same board. The video
  moves between them: hook (3D) → fast-forward (2D) → key moves (3D) → puzzle (2D) → climax (3D) → end card (2D).
- Fonts: Anton (display), IBM Plex Mono (labels), Archivo Narrow (strips) — in `assets/fonts` (OFL).

## Beat sheet (auto-built by `plan.mjs`, 120 BPM, every move lands on the 16th grid)
0–1.45 s hook: the climax piece lifts, 2–3 stacked headline cards → REWIND · fast-forward 0.375 s/move in 2D with
`MOVES a–b` chip, inaccuracies/mistakes get short holds · 3D annotated moves 1.5 s, others 0.75 s · 4 s puzzle
("WHITE/BLACK TO MOVE · MATE IN N / FIND THE WIN", 3-2-1 under the board, music stripped + riser) · drop:
climax flight in slow motion, impact, BRILLIANT card · reply/mate (CHECKMATE stamp, king topples) · end card
(result, title, CTA question) → rewind into the first frame so the Short loops. A long tail after the climax plays
as a 1.2 s time-lapse, then the last moves at 0.625 s each.

## Pacing (EP02 feedback: "특정 부분이 너무 빠르다")
Readable speed comes first. `plan.mjs` lays out with `PACE0` (ff 0.375, normal 0.75, card 1.5, tail 1.5/0.625) on the
0.125 s grid and only squeezes (fixed order) when the total would pass `maxDur` (40 s). Never faster than ff 0.375 s /
card 1.125 s; trim the story instead (`startState`, `first3D`). `qa.py check` enforces this and `make.py` stops on FAIL.
Per-episode override: `"pace": {"ff": 0.5}`.

## Nothing covers the board (EP02 feedback: puzzle cards covered it)
Top band y 218–420 is for the title/eval or the compact puzzle header (`TO MOVE` strip + 104 px line); in 2D the board
starts ≈ y 450. Fast-forward chip sits top-right in place of the move counter; fast-forward annotations sit under
the board; the countdown sits under the board. Check this on every `qa_stills.jpg`.

## Anti-dizziness rules (EP01 feedback: "살짝 어지럽다") — enforced by the planner, keep them
- Camera stays on the winner's side within ±30° yaw; shots hold ≥1 s; slow push-in only.
- A big framing change is a **hard cut on a beat**, never a whip pan. Planner prints `max yaw speed`; keep < 35°/s.
- Shake only at the climax (0.07) and mate (0.05). No colour inversion, no flicker faster than 4 Hz.
- One focal element at a time: move card OR puzzle OR stamp. Piece badges only in 2D. Speed lines only at climax.
- Board halftone is anchored to the board surface with octave LOD (no moiré swim); keep it that way.

## Growth layer (always)
If the `youtube-shorts-growth` skill is listed, load it before step 2 and apply its 8 rules to the hook lines,
first frame, CTA, title, hashtags and description. Concretely for this format: frame 1 = the climax piece already
in motion (never a still); hook line 1 is a ≤10-word question or contradiction; the puzzle beat doubles as the
comment prompt (pin it); target 30–38 s; titles name the famous player when there is one; 2–3 hashtags.
Run the week's single experiment variable and log a 1-line verdict per episode.

## Workflow
1. **Pick and verify the game.** Search the web for the game and confirm the PGN from two sources. List
   `episodes/` to avoid repeats. Favour games with a sacrifice + clean finish (Opera Game, Game of the Century,
   Immortal, Evergreen, Kasparov–Topalov 1999, Réti–Tartakower, Lasker double-bishop, Fischer–Byrne 1963).
2. **Create `episodes/epNN_slug/`** with `game.pgn` and `episode.json`:
   ```json
   { "pgn": "game.pgn", "file": "HT_Chess_EP03_Slug", "title": "THE IMMORTAL GAME",
     "sub": "ANDERSSEN vs KIESERITZKY · LONDON 1851", "credit": "HT CHESS · HEO TAEHYEOK",
     "climax": 0, "ann": { "25": { "cls": "great", "note": "EXCHANGE SACRIFICE" } },
     "hook": { "lines": ["LINE 1", "LINE 2", "...LINE 3."] }, "cta": "WOULD YOU TAKE IT?",
     "pov": "w", "first3D": 0, "startState": 0, "puzzle": true, "pace": { "ff": 0.375 }, "maxDur": 40 }
   ```
   Only `pgn`, `file`, `title`, `sub` are needed; everything else is optional override (omit zeros).
   `climax` = ply number of the hero move when the detector misses it (e.g. a quiet move that leaves the queen
   hanging, like 17…Be6). `ann` overrides a ply's `cls` (brilliant|great|best|inaccuracy|mistake|blunder|check|
   forced|mate|none) and `note`. Headline lines ≤ 18 characters each.
3. **Plan first:** `python3 scripts/make.py episodes/epNN --stage plan` → prints duration, climax, every tagged
   move and the camera audit. Fix wrong tags with `ann`, a missed hero move with `climax`, length with
   `startState`/`first3D` (target 28–38 s).
4. **Stills:** `--stage stills` → `build/qa_stills.jpg`. Open it and check: text not clipped, nothing under the
   Shorts UI (keep text in y 220–1470, x 60–1010), action below the HUD, black pieces rimmed, 2D tokens legible.
5. **Full build:** `python3 scripts/make.py episodes/epNN --backend phone --base <BASE> --key <KEY>` (or `--backend
   local`). Output `build/<file>.mp4` (CRF 18 slow, AAC 256k, −13 LUFS) + `build/qa_video.jpg`.
6. **Verify** the QA sheet + loudness line, then self-score (below). Send the MP4 with SendUserFile; suggest a title
   (≤ 60 chars, hook-first) and 3–5 hashtags.

## Backends
- **Phone (preferred by the user):** the Ht 3D AI Studio app exposes `BASE` + `KEY` (they change; the user pastes
  them). Check `GET BASE/v1/scene?key=KEY` first. `phone.py` installs the director into the app with `/v1/eval`,
  then pulls 1080×1920 JPEG frames (~0.7 s/frame). The app's own `/v1/render/video` and WebCodecs **stall when
  the phone screen is off** — don't use them. A tunnel 502/503 means the app slept: `make.py` falls back to local.
- **Local:** `render_local.mjs` runs the same `director.js` in headless Chromium (SwiftShader) with the app's own
  piece meshes from `assets/pieces.bin.gz` (~0.5–0.7 s/frame at 1080×1920 with the turbo path below, ≈11 min per
  36 s Short; run it in the background).

## Readable 2D (director.js `draw2D`, since EP06)
Viewer feedback: the 2D board was hard to read (top-down halftone tokens on dotted squares). In flat mode (M > 0.9)
the overlay now redraws the board crisply on top of the WebGL frame:
- squares: light = paper, dark = warm grey `#a39c8f` with a faint print-dot screen; thick ink frame;
- pieces: our own atlas silhouettes (same shapes as the 3D set), widened ×1.3, height by type (pawn .70 … king .96 of
  a square); white = paper fill + ink line, black = ink fill + paper ring + ink line; offset print shadow;
- last move: teal (red for ?!/?/??) from/to squares, red ring on a checked king, and a teal ink-outlined arrow for the
  first 0.55 s of each move (fast-forward stays followable);
- badges, coordinates, cards and the post-pass paper grain stay on top, so the comic identity is intact.
Do not go back to halftone tokens for 2D, and do not swap in a generic chess font set: the silhouettes are the brand.

## Turbo render path (director.js, since EP03)
The post shader was ~95 % of frame time (33 neighbour taps per pixel for ink edges and black-piece rims). Two tiny
passes at 1/4 resolution (`M1Mat` cell flags → `M2Mat` dilation by ⌈(⌈6.4·uS⌉+4)/4⌉ cells) mark the 4×4 cells where an
edge or rim *can* occur; the post shader skips both loops everywhere else. Output is pixel-identical (verified max diff 0
on 6 stills of EP03); frame time 1050 → 500 ms. Do not "fix" it into running the loops everywhere. Parallel Chromium
workers do not help on the 2-core cloud box (SwiftShader already saturates both cores). If you change the edge/rim taps
(radius, offsets, conditions), update the dilation radius and re-check pixel identity against a copy of the old shader.

## Setup (once per session)
```bash
cd scripts && npm install && npx playwright install chromium   # three@0.170 chess.js stockfish@16 playwright
pip install --break-system-packages numpy scipy pillow         # ffmpeg must exist
```
`analyze.mjs` runs Stockfish 16 NNUE from npm (`stockfish-nnue-16.js` over stdin). Don't download engine binaries.

## Files
- `scripts/analyze.mjs` PGN → `analysis.json` (cp/mate per ply, best alternative SAN, legal-move count, captures)
- `scripts/plan.mjs` classification (expected-points loss: ≥.20 blunder, ≥.10 mistake, ≥.05 inaccuracy; allowing a
  mate = blunder; sacrifice = static-exchange net ≤ −1 with the engine approving → great, queen or mating sac →
  brilliant; one legal move → forced) + timeline + camera + texts → `spec.json`
- `scripts/director.js` renderer (two-pass ID/normal buffers → halftone, ink, white rim, overlay); host-agnostic
- `scripts/score.py` original 120 BPM dark drift-phonk from `spec.sections` + ply events; key picked from the title
- `scripts/phone.py`, `scripts/render_local.mjs`, `scripts/make.py`, `scripts/qa.py`
- `references/research.md` what top chess Shorts do (pacing, hooks, colours, safe zones) — read when changing the format
- `episodes/ep01_opera`, `episodes/ep02_century` worked examples

## Self-score before delivering (user's rubric; redo anything under 80)
Creativity/originality 50 · planning 30 · design 20. Be honest; say what cost points and what the next fix is.

## Known limits / knobs
- Detector can't see "quiet" sacrifices (moving another piece and leaving the queen en prise) → set `climax` + `ann`.
- Very long tails after the climax are fast-forwarded in 2D (`ff2`), the last move shown full size.
- Under-promotion/promotion spawns the new piece at landing; castling moves both pieces.
- Tune pacing in `plan.mjs` (`normal`, `cardDur`, puzzle length), look in `director.js` post shader, mix in `score.py`.
#!/usr/bin/env python3
"""QA helpers.
  check spec.json      -> hard quality gates (exit 1 on failure): length, pacing, calm camera, text lengths
  sheet DIR out.jpg    -> contact sheet of stills
  video file.mp4 out   -> 16 evenly spaced frames + loudness"""
import sys, os, glob, subprocess, json, tempfile
from PIL import Image, ImageDraw
def sheet(paths, out, cols=8, w=270):
    ims = [Image.open(p).convert('RGB') for p in paths]; h = int(w * 16 / 9); rows = (len(ims) + cols - 1) // cols
    S = Image.new('RGB', (cols * w, rows * h), 'white'); d = ImageDraw.Draw(S)
    for i, (im, p) in enumerate(zip(ims, paths)):
        S.paste(im.resize((w, h)), ((i % cols) * w, (i // cols) * h)); d.text(((i % cols) * w + 6, (i // cols) * h + 6), os.path.basename(p), fill=(220, 0, 0))
    S.save(out, quality=88); print('sheet', out, len(ims))
def check(spec_path):
    S = json.load(open(spec_path)); fails, warns = [], []
    d = S['duration']
    if not 25 <= d <= 40.5: fails.append(f'duration {d:.1f}s outside 25-40s')
    P = [p for p in S['plies'] if p['t'] > 0]; ff2 = S.get('ff2')
    def in_jump(p): return ff2 and ff2['t0'] < p['t'] < ff2['t1'] and p['d'] < 0.3 and not p.get('card')
    seq = [p for p in P if not in_jump(p)]
    for a, b in zip(seq, seq[1:]):
        gap = b['t'] - a['t']
        if a.get('card') and gap < 1.05 and b['ply'] != S.get('climax'): fails.append(f"annotated {a['label']} on screen only {gap:.2f}s (min 1.1)")
        elif gap < 0.29 and not in_jump(b): fails.append(f"{a['label']} -> {b['label']} only {gap:.2f}s apart (min 0.3)")
    K = S['cam']; vmax = 0; last_cut = 0
    for a, b in zip(K, K[1:]):
        if b.get('cut'):
            if b['t'] - last_cut < 0.9 and last_cut > 0: warns.append(f"cuts {last_cut:.2f}s and {b['t']:.2f}s are close")
            last_cut = b['t']; continue
        dt = b['t'] - a['t']
        if dt > 0 and a['pitch'] < 80 and b['pitch'] < 80: vmax = max(vmax, abs(b['yaw'] - a['yaw']) / dt)
    if vmax > 35: fails.append(f'camera yaw speed {vmax:.1f} deg/s > 35 (dizzy)')
    for i, l in enumerate(S['hook'].get('lines', [])):
        if len(l) > 20: fails.append(f'hook line {i+1} "{l}" longer than 20 chars')
    if len(S['meta'].get('cta', '')) > 30: warns.append('CTA longer than 30 chars will shrink')
    if not S.get('climax'): warns.append('no climax move found - set "climax" in episode.json')
    print(f'check: duration {d:.1f}s, max yaw {vmax:.1f} deg/s, {len(P)} moves on screen')
    for w in warns: print('  warn:', w)
    for f in fails: print('  FAIL:', f)
    print('PASS' if not fails else 'FAILED'); return not fails
if sys.argv[1] == 'check':
    sys.exit(0 if check(sys.argv[2]) else 1)
elif sys.argv[1] == 'sheet':
    sheet(sorted(glob.glob(os.path.join(sys.argv[2], '*.jpg'))), sys.argv[3])
else:
    f, out = sys.argv[2], sys.argv[3]
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout)
    tmp = tempfile.mkdtemp(); ps = []
    for i in range(16):
        t = dur * (i + 0.5) / 16; p = os.path.join(tmp, f't{t:05.2f}.jpg'); subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(t), '-i', f, '-frames:v', '1', '-vf', 'scale=270:480', p]); ps.append(p)
    sheet(ps, out)
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-i', f, '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    print('\n'.join(l.strip() for l in r.splitlines()[-12:] if any(k in l for k in ('I:', 'LRA:', 'Peak:'))), f'| duration {dur:.2f}s')

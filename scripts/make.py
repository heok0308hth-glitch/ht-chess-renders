#!/usr/bin/env python3
"""One-command chess Short: PGN -> engine analysis -> plan -> score -> QA stills -> frames -> MP4 -> QA sheet.
usage:
  python3 make.py EPISODE_DIR [--backend local|phone] [--base URL --key KEY] [--stage plan|stills|full] [--movetime 1500]
EPISODE_DIR holds game.pgn + episode.json. Outputs go to EPISODE_DIR/build/."""
import argparse, json, os, subprocess, sys, glob
HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser(); ap.add_argument('ep'); ap.add_argument('--backend', default='local'); ap.add_argument('--base'); ap.add_argument('--key')
ap.add_argument('--stage', default='full'); ap.add_argument('--force', action='store_true'); ap.add_argument('--movetime', default='1500'); a = ap.parse_args()
EP = os.path.abspath(a.ep); B = os.path.join(EP, 'build'); os.makedirs(B, exist_ok=True)
epj = json.load(open(os.path.join(EP, 'episode.json'))); pgn = os.path.join(EP, epj.get('pgn', 'game.pgn'))
def run(cmd, **kw): print('»', ' '.join(cmd), flush=True); subprocess.run(cmd, check=True, cwd=HERE, **kw)
def phone_ok():
    if a.backend != 'phone': return False
    import urllib.request
    try:
        r = urllib.request.urlopen(urllib.request.Request(a.base.rstrip('/') + '/v1/scene?key=' + a.key, headers={'bypass-tunnel-reminder': '1'}), timeout=20); return r.status == 200
    except Exception as e:
        print('phone backend unreachable (%s) -> falling back to local render' % e); return False
ana, spec, wav = os.path.join(B, 'analysis.json'), os.path.join(B, 'spec.json'), os.path.join(B, 'score.wav')
if not os.path.exists(ana): run(['node', 'analyze.mjs', pgn, ana, a.movetime])
run(['node', 'plan.mjs', ana, os.path.join(EP, 'episode.json'), spec])
S = json.load(open(spec))
if subprocess.run([sys.executable, 'qa.py', 'check', spec], cwd=HERE).returncode and not a.force:
    sys.exit('quality gate failed: fix episode.json (startState / first3D / climax / pace / hook lines) or pass --force')
if a.stage == 'plan': sys.exit(0)
run([sys.executable, 'score.py', spec, wav])
# QA stills at the moments with the most on screen
keys = [0.6, 1.8]; keys += [p['t'] + 0.15 for p in S['plies'] if p['t'] > 0 and p.get('card')][:12]
if S.get('puzzle'): keys.append(S['puzzle']['t0'] + 2.0)
keys += [S['endCard']['t0'] + 1.4]; keys = sorted(set(round(k, 2) for k in keys if k < S['duration']))
pv = os.path.join(B, 'stills')
USE_PHONE = phone_ok()
if USE_PHONE: run([sys.executable, 'phone.py', a.base, a.key, 'stills', spec, pv, ','.join(map(str, keys))])
else: run(['node', 'render_local.mjs', spec, pv, ','.join(map(str, keys)), '1080'])
run([sys.executable, 'qa.py', 'sheet', pv, os.path.join(B, 'qa_stills.jpg')])
if a.stage == 'stills': sys.exit(0)
fr = os.path.join(B, 'frames')
if USE_PHONE and phone_ok(): run([sys.executable, 'phone.py', a.base, a.key, 'frames', spec, fr])
else: run(['node', 'render_local.mjs', spec, fr, 'all', '1080'])
name = epj.get('file', 'chess_short') + '.mp4'; out = os.path.join(B, name); tmp = os.path.join(B, 'tmp_render.mp4')
run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-framerate', '30', '-i', os.path.join(fr, '%04d.jpg'), '-i', wav, '-map', '0:v', '-map', '1:a',
     '-c:v', 'libx264', '-preset', 'slow', '-crf', '18', '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-movflags', '+faststart',
     '-af', 'loudnorm=I=-13:TP=-1.5:LRA=9,alimiter=limit=0.82:level=false', '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-shortest', tmp])
os.replace(tmp, out)
run([sys.executable, 'qa.py', 'video', out, os.path.join(B, 'qa_video.jpg')])
print('DONE', out)

#!/usr/bin/env python3
"""Original score generator for chess Shorts — dark drift-phonk at 120 BPM, fully synced to spec.json.
usage: python3 score.py spec.json score.wav
Sections come from spec['sections']; every ply landing gets a piece click, captures a thud, checks a clap,
great moves a chime, blunders a sting, the climax a drop + impact, mate a hit + king-fall thud."""
import json, sys, hashlib, numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from scipy.io import wavfile

spec = json.load(open(sys.argv[1])); OUT = sys.argv[2] if len(sys.argv) > 2 else 'score.wav'
SR = 48000; DUR = spec['duration']; N = int(SR * (DUR + 2)); BEAT = 0.5; S16 = BEAT / 4
seed = int(hashlib.md5(spec['meta']['title'].encode()).hexdigest()[:8], 16); rng = np.random.default_rng(seed)
DRY = np.zeros((N, 2)); WET = np.zeros((N, 2)); BASS = np.zeros((N, 2)); KICKENV = np.zeros(N)

def t_(n): return np.arange(n) / SR
def bp(x, lo, hi, o=2): return sosfilt(butter(o, [lo, min(hi, SR / 2 - 100)], 'band', fs=SR, output='sos'), x)
def lp(x, f, o=2): return sosfilt(butter(o, f, 'low', fs=SR, output='sos'), x, axis=0)
def hp(x, f, o=2): return sosfilt(butter(o, f, 'high', fs=SR, output='sos'), x, axis=0)
def nf(m): return 440.0 * 2 ** ((m - 69) / 12)
def put(buf, x, t0, g=1.0, pan=0.0):
    i = int(t0 * SR)
    if i >= N or t0 < -1: return
    if i < 0: x = x[-i:]; i = 0
    x = x[:N - i] * g
    buf[i:i + len(x), 0] += x * np.sqrt((1 - pan) / 2) * 1.414; buf[i:i + len(x), 1] += x * np.sqrt((1 + pan) / 2) * 1.414
def add(x, t0, g=1.0, pan=0.0, wet=0.0, bus=None):
    put(bus if bus is not None else DRY, x, t0, g, pan)
    if wet: put(WET, x, t0, g * wet, pan)

# ---- instruments
def kick(dec=0.36, drive=2.0):
    n = int(SR * dec * 1.6); t = t_(n); f = 48 + 105 * np.exp(-t * 34)
    x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / dec * 2.2); x[:160] += np.linspace(.5, 0, 160) * rng.standard_normal(160)
    return np.tanh(x * drive) * .9
def b808(m, dur=0.6, glide=None):
    n = int(SR * (dur + .15)); t = t_(n); f0 = nf(m); f = np.full(n, f0)
    if glide is not None: f = f0 * (2 ** ((glide - m) / 12)) ** np.clip(t / .1, 0, 1)
    ph = 2 * np.pi * np.cumsum(f) / SR; env = np.minimum(1, t / .004) * np.exp(-t / dur * 2.2)
    return np.tanh((np.sin(ph) + .2 * np.sin(2 * ph)) * env * 2.2) * .5
def clap():
    n = int(SR * .3); t = t_(n); nz = rng.standard_normal(n)
    env = np.exp(-t * 20) + .5 * np.exp(-((t - .011) % .01) * 300) * (t < .032)
    return np.tanh((bp(nz, 900, 5200) * env + .3 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 32)) * 1.5) * .45
def hat(op=False, v=1.0):
    d = .16 if op else .03; n = int(SR * d * 3); t = t_(n); return hp(rng.standard_normal(n), 7500) * np.exp(-t / d) * v * .18
def cowbell(m, dur=.2, v=1.0):
    n = int(SR * dur * 2.2); t = t_(n); f = nf(m); sq = lambda fr: np.sign(np.sin(2 * np.pi * fr * t))
    return np.tanh(bp((sq(f) + .8 * sq(f * 1.4836)) * np.exp(-t / dur * 2), f * .9, f * 6) * 2) * .14 * v
def pad(notes, dur, cut=1400, g=.045):
    n = int(SR * dur); t = t_(n); x = np.zeros(n)
    for m in notes:
        for d in (-.1, 0, .12): f = nf(m) * 2 ** (d / 12); x += 2 * ((t * f + rng.random()) % 1) - 1
    x = sosfilt(butter(2, [170, cut], 'band', fs=SR, output='sos'), x)
    return x * g * np.minimum(1, t / .3) * np.minimum(1, (dur - t) / .35)
def wood(v=1.0, f=950):
    n = int(SR * .09); t = t_(n)
    x = bp(rng.standard_normal(n), 1800, 5200) * np.exp(-t * 95) * .55 + np.sin(2 * np.pi * f * t) * np.exp(-t * 60) + .45 * np.sin(2 * np.pi * f * 2.3 * t) * np.exp(-t * 85)
    return x * .3 * v
def impact(big=1.0):
    n = int(SR * 2.2); t = t_(n); f = 30 + 70 * np.exp(-t * 7)
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 1.7); nz = sosfilt(butter(2, 2400, 'low', fs=SR, output='sos'), rng.standard_normal(n)) * np.exp(-t * 6)
    return np.tanh((sub * 1.5 + nz * .6 + hp(rng.standard_normal(n), 4000) * np.exp(-t * 2.4) * .22) * 1.7) * .7 * big
def chime(m=88, dur=1.4):
    n = int(SR * dur); t = t_(n); f = nf(m); x = np.zeros(n)
    for k, a, d in ((1, 1, 1), (2.756, .45, .6), (5.404, .25, .35), (8.93, .12, .2)): x += a * np.sin(2 * np.pi * f * k * t) * np.exp(-t / (dur * d) * 3)
    return x * .14
def sting():
    n = int(SR * .7); t = t_(n); x = np.zeros(n)
    for d in (0, .18, -.2): f = nf(45 + d) * 2 ** (-t * 2.2); x += 2 * ((np.cumsum(f) / SR) % 1) - 1
    x = np.tanh(sosfilt(butter(2, 1100, 'low', fs=SR, output='sos'), x) * np.exp(-t * 3.4) * 2.3) * .25
    return x + np.concatenate([np.zeros(int(SR * .17)), x[:n - int(SR * .17)] * .7])
def sweep(dur, f0, f1, g=.45):
    n = int(SR * dur); u = t_(n) / dur; nz = rng.standard_normal(n); out = np.zeros(n); seg = 1200
    for i in range(0, n, seg): f = f0 * (f1 / f0) ** u[i]; out[i:i + seg] = bp(nz[i:i + seg + 1500], f, f * 1.8)[:len(out[i:i + seg])]
    return out * np.sin(np.pi * np.clip(u, 0, 1)) ** 2 * g
def riser(dur):
    n = int(SR * dur); u = t_(n) / dur; tone = np.sin(2 * np.pi * np.cumsum(170 * 2 ** (u * 3)) / SR) * .3
    return (sweep(dur, 300, 9000, .6) + tone) * u ** 2 * .55
def rewind(dur=.55):
    n = int(SR * dur); u = t_(n) / dur; ch = np.sin(2 * np.pi * np.cumsum(180 * 2 ** (u * 4)) / SR)
    am = .5 + .5 * np.sign(np.sin(2 * np.pi * np.cumsum(8 + 40 * u) / SR))
    return (ch * .22 + bp(rng.standard_normal(n), 1500, 7000) * .28) * am * np.minimum(1, (1 - u) * 8) * .6
def tick():
    n = int(SR * .06); t = t_(n); return (np.sin(2 * np.pi * 2600 * t) * np.exp(-t * 120) + hp(rng.standard_normal(n), 5000) * np.exp(-t * 200) * .4) * .32

# ---- harmony (minor key picked from the title so episodes differ)
ROOT = [41, 43, 45, 38, 40][seed % 5]; prog = [0, 0, -4, -5]
CH = lambda r: [[r + 12, r + 15, r + 19], [r + 12, r + 15, r + 19], [r + 8, r + 12, r + 15], [r + 7, r + 11, r + 14]]
chords = CH(ROOT); top = ROOT + 36
riffA = [0, None, 0, 3, None, 0, None, 7, 5, None, 3, None, 0, None, -2, None]
riffB = [0, None, 0, 3, None, 0, None, 7, 8, None, 7, None, 3, None, 5, 3]
def groove(t0, t1, e=1.0, cow=True, bass=True, hats=True, oct_=0, full=True):
    b = t0
    while b < t1 - 1e-6:
        bi = int(round((b - t0) / 2)); r = ROOT + prog[bi % 4]
        for k in ((0.0, .75, 1.25) if full else (0.0, 1.0)):
            if b + k < t1: add(kick(), b + k, .9 * e, bus=DRY); KICKENV[int((b + k) * SR):int((b + k + .18) * SR)] = 1
        for c in (.5, 1.5):
            if b + c < t1: add(clap(), b + c, .7 * e, .05, wet=.25)
        if bass: add(b808(r + 12, .42), b, .75 * e, bus=BASS); add(b808(r + 12, .25, glide=r + 19), b + 1.25, .45 * e, bus=BASS)
        if hats:
            for s in range(16):
                if b + s * S16 < t1: add(hat(v=.5 + .5 * (s % 2 == 0)), b + s * S16, e, .3 if s % 2 else -.2)
        if cow:
            rf = riffA if bi % 2 == 0 else riffB
            for s, m in enumerate(rf):
                if m is not None and b + s * S16 < t1: add(cowbell(top + m + 12 * oct_ + (prog[bi % 4] if bi % 4 >= 2 else 0)), b + s * S16, .85 * e, -.15 if s % 2 else .15, wet=.18)
        add(pad(chords[bi % 4], min(2.0, t1 - b), 1300 + 500 * e), b, .8, wet=.5)
        b += 2.0

S = spec['sections']; P = spec['plies']; cl = next((p for p in P if p['ply'] == spec.get('climax')), None)
# hook
add(impact(1.0), 0.0); add(clap(), .05, .8, wet=.4); add(clap(), .28, .8, wet=.4); add(pad(chords[0], 1.6, 900), 0, 1, wet=.6)
for s, m in enumerate(riffA[:10]):
    if m is not None: add(cowbell(top + m, .18, .7), .5 + s * S16, .75, wet=.3)
add(rewind(.55), 1.45); add(sweep(.5, 3000, 300, .4), 1.5)
# fast-forward: lighter groove (no 808 in its first bar)
if S.get('ff'):
    a, b = S['ff']; groove(2.0, min(4.0, b), .75, bass=False); groove(4.0, b, .85) if b > 4.0 else None
# main
a, b = S['main']; add(sweep(.8, 400, 6000, .6), a); add(riser(.8), a + .1, .35)
groove(2.0 * round(a / 2.0 + .49), b, 1.0) if b - a > 1 else None
# puzzle: strip to pad + heartbeat + ticks + riser + breath
if S.get('puzzle'):
    a, b = S['puzzle']; add(pad(chords[2], b - a, 650), a, 1.1, wet=.7)
    for k in range(int((b - a) / .5)): add(kick(.28, 1.3), a + k * .5, .45 + .04 * k)
    for c in spec['puzzle']['count']: add(tick(), c); add(chime(top + 19 - 2 * spec['puzzle']['count'].index(c), .5), c, .45, wet=.5)
    add(riser(b - a - 2.2), a + 2.0, .9); add(sweep(.25, 300, 4000, .5), b - .27)
# drop → climax
a, b = S['drop']; add(impact(1.25), a); groove(a, b, 1.1, oct_=1)
if cl:
    add(sweep(cl['d'], 300, 8000, .6), cl['t'] - cl['d']); add(impact(1.2), cl['t']); add(chime(top + 12, 2.0), cl['t'], 1.1, wet=.8); add(chime(top + 19, 1.6), cl['t'] + .06, .5, wet=.8)
    add(hp(rng.standard_normal(int(SR * 1.2)), 6000) * np.exp(-t_(int(SR * 1.2)) * 3) * .22, cl['t'])
# ply events
for p in P:
    if p['t'] <= 0 or (cl and p['ply'] == cl['ply']): continue
    pan = -.3 if p['color'] == 'w' else .3; ff = S.get('ff') and p['t'] <= S['ff'][1]
    add(wood(.85 if ff else 1.1, 820 + 110 * (p['ply'] % 4)), p['t'], .9 if ff else 1.0, pan, wet=.15)
    if p['capture'] and not ff: add(impact(.3), p['t'], .55)
    if p['check'] and not p['mate']: add(clap(), p['t'], .8, wet=.3)
    if p['cls'] == 'great': add(chime(top + 7, 1.2), p['t'], .9, wet=.7); add(impact(.4), p['t'], .5)
    if p['cls'] in ('blunder', 'mistake'): add(sting(), p['t'], .8 if p['cls'] == 'blunder' else .5, wet=.3)
    if p['cls'] == 'inaccuracy': add(sting(), p['t'], .3)
    if len(p['moves']) > 1: add(wood(1.0, 700), p['t'] - .08, .9)
# mate
if spec.get('mate'):
    m = spec['mate']; add(sweep(.6, 400, 7000, .5), m['t'] - .6); add(impact(1.4), m['t']); add(clap(), m['t'], 1.0, wet=.6); add(chime(ROOT + 36, 2.5), m['t'], 1.0, wet=.9)
    add(pad([ROOT, ROOT + 12, ROOT + 15, ROOT + 19], 2.0, 700), m['t'], 1.0, wet=.8)
    add(wood(1.4, 420), m['topple'][1] - .12, 1.2); add(wood(.6, 520), m['topple'][1] + .05, .8); add(kick(.25, 1.2), m['topple'][1] - .12, .55)
# end card: filtered groove; end rewind into the loop
a, b = S['end']; tmpD, tmpB = DRY.copy(), BASS.copy(); DRY[:] = 0; BASS[:] = 0
groove(a, b + .2, .75); seg = slice(int(a * SR), int((b + .4) * SR)); DRY[seg] = lp(DRY[seg], 900) * 1.3; BASS[seg] = lp(BASS[seg], 300)
DRY += tmpD; BASS += tmpB
add(clap(), a, .6, wet=.5); add(chime(top + 7, 1.0), a + .9, .55, wet=.7)
a, b = S['endRewind']; add(rewind(b - a), a, 1.1); add(riser(b - a), a, .45)

# ---- mix: reverb send, sidechain duck, glue, limiter-ish
ir_n = int(SR * 1.7); ir = rng.standard_normal((ir_n, 2)) * np.exp(-t_(ir_n) / .45)[:, None]; ir = hp(lp(ir, 6000), 250)
wet = np.stack([fftconvolve(WET[:, c], ir[:, c])[:N] for c in range(2)], 1) * .09
duck = sosfilt(butter(1, 12, 'low', fs=SR, output='sos'), KICKENV); g_duck = 1 - .45 * np.clip(duck, 0, 1)
mix = DRY + BASS * g_duck[:, None] + wet * g_duck[:, None]
mix = mix[:int(SR * DUR)]
env = sosfilt(butter(1, 7, 'low', fs=SR, output='sos'), np.abs(mix).max(1)); mix = mix / (np.maximum(1, env / .5) ** .55)[:, None]
mix = np.tanh(mix * 1.2) / np.tanh(1.2); mix = mix / np.abs(mix).max() * .93; mix[:200] *= np.linspace(0, 1, 200)[:, None]
wavfile.write(OUT, SR, (mix * 32767).astype(np.int16)); print('score', OUT, f'{DUR:.2f}s', 'root', ROOT)

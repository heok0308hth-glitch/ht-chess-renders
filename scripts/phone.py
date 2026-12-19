#!/usr/bin/env python3
"""Phone backend: drive the director inside the user's Ht 3D AI Studio app through its tunnel API.
usage:
  python3 phone.py BASE KEY install spec.json
  python3 phone.py BASE KEY stills spec.json OUTDIR t1,t2,...      (also installs)
  python3 phone.py BASE KEY frames spec.json OUTDIR                (also installs; resumable)
Notes: the app's own /v1/render/video and WebCodecs stall while the phone screen is off, so frames are pulled
as JPEGs over /v1/eval (≈0.7 s/frame at 1080x1920), which works with the app in the background."""
import base64, json, os, sys, time, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ASSETS = os.path.join(HERE, '..', 'assets')
BASE, KEY, CMD = sys.argv[1].rstrip('/'), sys.argv[2], sys.argv[3]

def ev(code, timeout=180):
    req = urllib.request.Request(BASE + '/v1/eval', data=json.dumps({'code': code}).encode(),
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + KEY, 'bypass-tunnel-reminder': '1'})
    r = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    if not r.get('ok'): raise RuntimeError(str(r)[:400])
    return r.get('value')

def install(spec_path):
    print(ev(open(os.path.join(HERE, 'director.js')).read()))
    for fam, f in (('HTAnton', 'anton-latin-400-normal.woff2'), ('HTPlex', 'ibm-plex-mono-latin-500-normal.woff2'), ('HTArchivo', 'archivo-narrow-latin-700-normal.woff2')):
        b = base64.b64encode(open(os.path.join(ASSETS, 'fonts', f), 'rb').read()).decode()
        ev("if([...document.fonts].some(f=>f.family===%s&&f.status==='loaded')) return 'have'; const s=atob(%s); const u=new Uint8Array(s.length); for(let i=0;i<s.length;i++)u[i]=s.charCodeAt(i); const ff=new FontFace(%s,u.buffer); await ff.load(); document.fonts.add(ff); return ff.status" % (json.dumps(fam), json.dumps(b), json.dumps(fam)))
    b = base64.b64encode(open(os.path.join(ASSETS, 'pieces.bin.gz'), 'rb').read()).decode(); CH = 350000
    ev("window.__pc='';return 1")
    for i in range(0, len(b), CH): ev("window.__pc+=%s;return window.__pc.length" % json.dumps(b[i:i + CH]))
    print('pieces', ev("const n=await HTCD.loadPieces(window.__pc); window.__pc=''; return n"))
    print(ev("try{ return await HTCD.load(%s) }catch(e){ return 'ERR '+e.message+' '+e.stack }" % open(spec_path).read()))

def stills(out, ts, w=1080):
    os.makedirs(out, exist_ok=True); h = w * 16 // 9
    for t in ts:
        v = ev("return HTCD.preview(%f,%d,%d,0.9)" % (t, w, h)); open(os.path.join(out, 'pv_%05.2f.jpg' % t), 'wb').write(base64.b64decode(v.split(',')[1])); print('still', t)

def frames(out, duration, step=6):
    os.makedirs(out, exist_ok=True); n = int(round(duration * 30)); ev("return HTCD.grabBegin(1080,1920)"); t0 = time.time(); i = 0
    while i < n:
        idx = range(i, min(n, i + step))
        if all(os.path.exists(os.path.join(out, '%04d.jpg' % k)) for k in idx): i += step; continue
        for attempt in range(8):
            try:
                arr = ev("return HTCD.grab(%d,%d,30,0.92)" % (i, min(n, i + step)), timeout=150)
                for k, b in zip(idx, arr): open(os.path.join(out, '%04d.jpg' % k), 'wb').write(base64.b64decode(b))
                break
            except Exception as e:
                print('retry', i, str(e)[:120], flush=True); time.sleep(4)
                try: ev("return HTCD.grabBegin(1080,1920)")
                except Exception: pass
        else: sys.exit('failed at frame %d' % i)
        i += step
        if i % 90 == 0: print(f'{i}/{n} {time.time() - t0:.0f}s', flush=True)
    print(ev("return HTCD.grabEnd()"), f'{time.time() - t0:.0f}s')

if __name__ == '__main__':
    spec_path = sys.argv[4]; install(spec_path); spec = json.load(open(spec_path))
    if CMD == 'stills': stills(sys.argv[5], [float(x) for x in sys.argv[6].split(',')])
    elif CMD == 'frames': frames(sys.argv[5], spec['duration'])

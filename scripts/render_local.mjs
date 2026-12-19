// Local backend: renders spec.json frames in headless Chromium (WebGL via SwiftShader/GPU) with the same director.js.
// usage: node render_local.mjs spec.json OUTDIR [all | t1,t2,...] [width=1080]
//   all      -> OUTDIR/0000.jpg ... (30 fps, full duration), resumable
//   t1,t2    -> OUTDIR/pv_<t>.jpg preview stills
import http from 'http'; import fs from 'fs'; import path from 'path'; import { fileURLToPath } from 'url';
import { createRequire } from 'module'; import { chromium } from 'playwright';
const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url)); const ASSETS = path.join(HERE, '..', 'assets');
const [, , specFile, outDir = 'frames', which = 'all', wArg = '1080'] = process.argv;
const W = +wArg, H = Math.round(W * 16 / 9);
fs.mkdirSync(outDir, { recursive: true });
const threePath = path.join(path.dirname(require.resolve('three')), 'three.module.js');
const files = {
  '/three.module.js': [threePath, 'text/javascript'], '/director.js': [path.join(HERE, 'director.js'), 'text/javascript'],
  '/fonts/a.woff2': [path.join(ASSETS, 'fonts', 'anton-latin-400-normal.woff2'), 'font/woff2'], '/fonts/m.woff2': [path.join(ASSETS, 'fonts', 'ibm-plex-mono-latin-500-normal.woff2'), 'font/woff2'],
  '/fonts/n.woff2': [path.join(ASSETS, 'fonts', 'archivo-narrow-latin-700-normal.woff2'), 'font/woff2'], '/pieces.bin.gz': [path.join(ASSETS, 'pieces.bin.gz'), 'application/octet-stream'],
  '/spec.json': [path.resolve(specFile), 'application/json'],
  '/': [null, 'text/html'],
};
const PAGE = `<!doctype html><html><body style="margin:0;background:#000"><script type="module">
import * as THREE from '/three.module.js'; window.THREE = THREE;
const cv = document.createElement('canvas'); cv.width = ${W}; cv.height = ${H}; document.body.appendChild(cv);
const R = new THREE.WebGLRenderer({ canvas: cv, antialias: false, preserveDrawingBuffer: true }); R.setPixelRatio(1); R.setSize(${W}, ${H}, false);
window.HTHOST = { R, kind: 'local', setOut(w, h) { R.setPixelRatio(1); R.setSize(w, h, false); }, restore() { }, setTime() { } };
for (const [f, u] of [['HTAnton', '/fonts/a.woff2'], ['HTPlex', '/fonts/m.woff2'], ['HTArchivo', '/fonts/n.woff2']]) { const ff = new FontFace(f, 'url(' + u + ')'); await ff.load(); document.fonts.add(ff); }
const code = await (await fetch('/director.js')).text(); const AF = Object.getPrototypeOf(async function () { }).constructor;
await new AF('THREE', code)(THREE);
const gz = new Uint8Array(await (await fetch('/pieces.bin.gz')).arrayBuffer()); let bin = ''; for (let i = 0; i < gz.length; i += 0x8000) bin += String.fromCharCode.apply(null, gz.subarray(i, i + 0x8000));
await HTCD.loadPieces(btoa(bin)); window.__info = await HTCD.load(await (await fetch('/spec.json')).json()); window.__ready = true;
</script></body></html>`;
const srv = http.createServer((req, res) => { const f = files[req.url.split('?')[0]]; if (!f) { res.writeHead(404); return res.end(); } res.writeHead(200, { 'Content-Type': f[1] }); res.end(f[0] ? fs.readFileSync(f[0]) : PAGE); });
await new Promise(r => srv.listen(0, r)); const port = srv.address().port;
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--enable-webgl'] });
const page = await browser.newPage({ viewport: { width: 400, height: 700 } });
page.on('console', m => { if (m.type() === 'error') console.log('[page]', m.text()); }); page.on('pageerror', e => console.log('[pageerror]', e.message));
await page.goto(`http://127.0.0.1:${port}/`); await page.waitForFunction(() => window.__ready === true, null, { timeout: 180000 });
const info = await page.evaluate(() => window.__info); console.log('loaded', JSON.stringify(info));
await page.evaluate(([w, h]) => HTCD.grabBegin(w, h), [W, H]);
const save = (p, b64) => fs.writeFileSync(p, Buffer.from(b64, 'base64'));
const t0 = Date.now();
if (which === 'all') {
  const n = Math.round(info.duration * 30);
  for (let i = 0; i < n; i += 4) {
    if ([0, 1, 2, 3].every(k => i + k >= n || fs.existsSync(path.join(outDir, String(i + k).padStart(4, '0') + '.jpg')))) continue;
    const arr = await page.evaluate(([a, b]) => HTCD.grab(a, b, 30, 0.92), [i, Math.min(n, i + 4)]);
    arr.forEach((b, k) => save(path.join(outDir, String(i + k).padStart(4, '0') + '.jpg'), b));
    if (i % 60 === 0) console.log(i, '/', n, ((Date.now() - t0) / 1000).toFixed(0) + 's');
  }
} else {
  for (const t of which.split(',').map(Number)) { const arr = await page.evaluate(tt => HTCD.grab(Math.round(tt * 30), Math.round(tt * 30) + 1, 30, 0.9), t); save(path.join(outDir, `pv_${t.toFixed(2).padStart(5, '0')}.jpg`), arr[0]); console.log('still', t); }
}
console.log('done', ((Date.now() - t0) / 1000).toFixed(1) + 's');
await browser.close(); srv.close();

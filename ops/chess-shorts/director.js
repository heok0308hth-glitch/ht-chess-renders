// HT CHESS DIRECTOR v2 — halftone-comic chess Shorts renderer (three r170).
// Runs inside the Ht 3D AI Studio app (via /v1/eval) or in a local headless page (render_local.mjs).
// Globals expected: THREE, and either `app` (phone) or `window.HTHOST` (local shim).
const T = THREE;
const D = window.HTCD = window.HTCD || {};
D.version = 'htcd-2.0'; D._built = false;
const FW = 1080, FH = 1920;
const PAPER = '#efe8da', INKC = '#141210', REDC = '#e2412f', TEALC = '#12a5a0', WHITE = '#fbf8f1';

// ---------------------------------------------------------------- host abstraction
const HOST = (typeof window !== 'undefined' && window.HTHOST) ? window.HTHOST : (() => {
  const E = app.E, R = E.renderer;
  return {
    R, kind: 'phone',
    setOut(w, h) { if (!this._pr0) this._pr0 = E.size.pr; R.setPixelRatio(1); E.composer.setPixelRatio(1); E.size.pr = 1; E.setSize(w, h); },
    restore() { if (this._pr0) { R.setPixelRatio(this._pr0); E.composer.setPixelRatio(this._pr0); E.size.pr = this._pr0; this._pr0 = 0; app.resize(); app.dirty = true; } },
    setTime(t) { app.time = t; }
  };
})();
const R = HOST.R;

// ---------------------------------------------------------------- math
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, t) => a + (b - a) * t;
const sstep = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };
const eio = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const esine = t => 0.5 - 0.5 * Math.cos(Math.PI * t);
const eout = t => 1 - Math.pow(1 - t, 3);
const ein = t => t * t * t;
const eback = t => { const c1 = 1.2, c3 = c1 + 1; return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2); };
const hash = n => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
const sqXZ = sq => [('abcdefgh'.indexOf(sq[0])) - 3.5, 3.5 - (+sq[1] - 1)];
const BOARD_Y = 0.35;
const tmpV = new T.Vector3();

// ---------------------------------------------------------------- materials (one shader, two passes)
const UP = { value: 0 };
const VS = `varying vec3 vNw; varying vec3 vNv; varying vec3 vVP; varying vec3 vWP; varying vec2 vUv;
void main(){ vUv=uv; vec4 lp=vec4(position,1.);
#ifdef USE_INSTANCING
 lp=instanceMatrix*lp; vec3 nn=mat3(instanceMatrix)*normal;
#else
 vec3 nn=normal;
#endif
 vec4 wp=modelMatrix*lp; vWP=wp.xyz; vNw=normalize(mat3(modelMatrix)*nn); vNv=normalize(mat3(viewMatrix)*vNw);
 vec4 vp=viewMatrix*wp; vVP=vp.xyz; gl_Position=projectionMatrix*vp; }`;
const FS = `uniform float uPass, uKind, uObj, uTone, uUseMap, uFlat; uniform sampler2D uMap; uniform vec4 uUV;
varying vec3 vNw; varying vec3 vNv; varying vec3 vVP; varying vec3 vWP; varying vec2 vUv;
void main(){
 if(uUseMap>.5){ vec4 m=texture2D(uMap, uUV.xy+vUv*uUV.zw); if(m.a<.5) discard; }
 vec3 n=normalize(vNw); if(!gl_FrontFacing) n=-n;
 vec3 nv=normalize(vNv); if(!gl_FrontFacing) nv=-nv;
 bool surf = (uKind>.5&&uKind<2.5)||(uKind>5.5&&uKind<7.5);
 if(uPass<.5){
  vec3 L=normalize(vec3(-.5,.9,.45)); float d=max(dot(n,L),0.);
  vec3 V=normalize(-vVP); vec3 Lv=normalize((viewMatrix*vec4(L,0.)).xyz);
  float spec=pow(max(dot(reflect(-Lv,nv),V),0.),18.);
  float rim=pow(1.-max(dot(nv,V),0.),3.);
  float lum = uFlat>.5 ? uTone : uTone*(.30+.70*d) + rim*.12;
  if(uKind>3.5&&uKind<4.5) lum = clamp(spec*1.15 + rim*.30, 0., 1.);
  gl_FragColor=vec4(lum, uKind/16., uObj/128., 1.);
 } else {
  if(surf) gl_FragColor=vec4(vWP.x, vWP.z, 7., -vVP.z);
  else gl_FragColor=vec4(nv*.5+.5, -vVP.z);
 }
}`;
let OBJ = 3;
function mat(kind, tone = 1, opts = {}) {
  return new T.ShaderMaterial({
    uniforms: {
      uPass: UP, uKind: { value: kind }, uObj: { value: opts.obj ?? OBJ++ }, uTone: { value: tone },
      uUseMap: { value: opts.map ? 1 : 0 }, uMap: { value: opts.map || null }, uUV: { value: new T.Vector4(0, 0, 1, 1) }, uFlat: { value: opts.flat ? 1 : 0 }
    }, vertexShader: VS, fragmentShader: FS, side: opts.side ?? T.FrontSide
  });
}
const shadowMat = new T.ShaderMaterial({
  uniforms: { uPass: UP, uK: { value: 0.5 } }, transparent: true, depthWrite: false,
  blending: T.CustomBlending, blendEquation: T.AddEquation, blendSrc: T.ZeroFactor, blendDst: T.SrcColorFactor,
  vertexShader: `varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
  fragmentShader: `uniform float uPass,uK; varying vec2 vUv; void main(){ if(uPass>.5) discard; float r=length(vUv-.5)*2.; float s=1.-uK*(1.-smoothstep(.3,1.,r)); gl_FragColor=vec4(s,1.,1.,1.); }`
});

// ---------------------------------------------------------------- scene
let S = new T.Scene(); D.S = S;
const cam = new T.PerspectiveCamera(36, FW / FH, 0.1, 300); D.cam = cam;
function buildBoard() {
  const g = new T.Group(); S.add(g);
  const sq = new T.PlaneGeometry(1, 1); sq.rotateX(-Math.PI / 2);
  const mL = mat(1, 1, { obj: 1 }), mD = mat(2, 1, { obj: 1 });
  for (let f = 0; f < 8; f++) for (let r = 0; r < 8; r++) { const m = new T.Mesh(sq, ((f + r) % 2 === 0) ? mD : mL); m.position.set(f - 3.5, BOARD_Y, 3.5 - r); g.add(m); }
  const fr = new T.Mesh(new T.BoxGeometry(8.7, 0.34, 8.7), mat(5, .85, { obj: 2 })); fr.position.y = BOARD_Y - 0.172; g.add(fr);
}
// piece geometry: decoded from assets/pieces.bin.gz (same meshes as the Ht 3D app)
D.geo = D.geo || {};
D.loadPieces = async function (b64gz) {
  const bin = Uint8Array.from(atob(b64gz), c => c.charCodeAt(0));
  const ds = new Blob([bin]).stream().pipeThrough(new DecompressionStream('gzip'));
  const buf = await new Response(ds).arrayBuffer(); const dv = new DataView(buf); let o = 4;
  for (const ty of ['pawn', 'knight', 'bishop', 'rook', 'queen', 'king']) {
    const nv = dv.getUint32(o, true), ni = dv.getUint32(o + 4, true); o += 8;
    const p = new Int16Array(buf.slice(o, o + nv * 6)); o += nv * 6; const n = new Int16Array(buf.slice(o, o + nv * 6)); o += nv * 6;
    const idx = new Uint32Array(buf.slice(o, o + ni * 4)); o += ni * 4;
    const pos = new Float32Array(nv * 3), nor = new Float32Array(nv * 3); for (let i = 0; i < nv * 3; i++) { pos[i] = p[i] / 12000; nor[i] = n[i] / 32000; }
    const g = new T.BufferGeometry(); g.setAttribute('position', new T.BufferAttribute(pos, 3)); g.setAttribute('normal', new T.BufferAttribute(nor, 3));
    g.setAttribute('uv', new T.BufferAttribute(new Float32Array(nv * 2), 2)); g.setIndex(new T.BufferAttribute(idx, 1)); g.computeBoundingBox(); D.geo[ty] = g;
  }
  return Object.keys(D.geo).length;
};
const TYPES = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' };

// token atlas — 2D glyphs are the true side silhouettes of the 3D pieces
let atlasTex = null; const ATL = { cw: 160, ch: 320 };
function buildAtlas() {
  const order = ['pawn', 'knight', 'bishop', 'rook', 'queen', 'king'];
  const rt = new T.WebGLRenderTarget(ATL.cw, ATL.ch);
  const oc = new T.OrthographicCamera(-0.5, 0.5, 1.92, -0.08, -10, 10); oc.position.set(4, 0, 0); oc.lookAt(0, 0, 0);
  const sc = new T.Scene(); const mm = new T.MeshBasicMaterial({ color: 0xffffff, side: T.DoubleSide });
  const cv = document.createElement('canvas'); cv.width = ATL.cw * 6; cv.height = ATL.ch; const cx = cv.getContext('2d');
  const buf = new Uint8Array(ATL.cw * ATL.ch * 4);
  const prevRT = R.getRenderTarget(); const pc = new T.Color(); R.getClearColor(pc); const pa = R.getClearAlpha();
  order.forEach((ty, i) => {
    sc.clear(); sc.add(new T.Mesh(D.geo[ty], mm));
    R.setRenderTarget(rt); R.setClearColor(0x000000, 0); R.clear(); R.render(sc, oc);
    R.readRenderTargetPixels(rt, 0, 0, ATL.cw, ATL.ch, buf);
    const id = cx.createImageData(ATL.cw, ATL.ch);
    for (let y = 0; y < ATL.ch; y++) for (let x = 0; x < ATL.cw; x++) { const s = ((ATL.ch - 1 - y) * ATL.cw + x) * 4, d = (y * ATL.cw + x) * 4; id.data[d] = id.data[d + 1] = id.data[d + 2] = 255; id.data[d + 3] = buf[s + 3] > 10 ? 255 : 0; }
    cx.putImageData(id, i * ATL.cw, 0);
  });
  R.setRenderTarget(prevRT); R.setClearColor(pc, pa); rt.dispose(); D.atlasCanvas = cv; D.sprites = null;
  atlasTex = new T.CanvasTexture(cv); atlasTex.flipY = true; atlasTex.needsUpdate = true;
}
const ATL_IDX = { pawn: 0, knight: 1, bishop: 2, rook: 3, queen: 4, king: 5 };

D.P = {};
function buildPieces(spec) {
  D.P = {};
  const tokGeo = new T.PlaneGeometry(0.5, 1.0); tokGeo.translate(0, 0.5, 0);
  const shGeo = new T.PlaneGeometry(1.25, 1.25); shGeo.rotateX(-Math.PI / 2);
  for (const pc of spec.pieces) {
    const ty = TYPES[pc.type]; const kind = pc.color === 'w' ? 3 : 4;
    const root = new T.Group(); S.add(root);
    const g3 = new T.Group(); root.add(g3);
    const mm = mat(kind, 1); const mesh = new T.Mesh(D.geo[ty], mm); g3.add(mesh);
    if (pc.type === 'n' && pc.color === 'b') mesh.rotation.y = Math.PI; // geometry faces -z (toward black)
    const tokM = mat(kind, kind === 3 ? 0.72 : 1, { map: atlasTex, flat: true, side: T.DoubleSide, obj: mm.uniforms.uObj.value });
    tokM.uniforms.uUV.value.set(ATL_IDX[ty] / 6, 0, 1 / 6, 1);
    const tok = new T.Mesh(tokGeo, tokM); const tokG = new T.Group(); tokG.add(tok); const tokW = new T.Group(); tokW.add(tokG); tokW.rotation.y = spec.pov === 'b' ? Math.PI : 0; root.add(tokW);
    const sh = new T.Mesh(shGeo, shadowMat); sh.renderOrder = 1; sh.layers.set(1); root.add(sh);
    D.P[pc.id] = { id: pc.id, ty, color: pc.color, kind, root, g3, mesh, tokG, sh, h: D.geo[ty].boundingBox.max.y, delay: hash(OBJ * 1.3) };
  }
}
const ghosts = [];
function buildFX() {
  const gm = mat(9, 1, { obj: 120 });
  ghosts.length = 0; for (let i = 0; i < 4; i++) { const m = new T.Mesh(D.geo.queen, gm); m.visible = false; S.add(m); ghosts.push(m); }
  const tri = new T.BufferGeometry(); tri.setAttribute('position', new T.Float32BufferAttribute([0, 0.16, 0, -0.13, -0.09, 0, 0.13, -0.09, 0], 3));
  tri.setAttribute('normal', new T.Float32BufferAttribute([0, 0, 1, 0, 0, 1, 0, 0, 1], 3)); tri.setAttribute('uv', new T.Float32BufferAttribute([0, 0, 0, 0, 0, 0], 2));
  D.shardMeshes = [[8, 0.95], [6, 1], [7, 1]].map(([k, tone], i) => { const im = new T.InstancedMesh(tri, mat(k, tone, { side: T.DoubleSide, obj: 121 + i, flat: true }), 120); im.count = 0; im.frustumCulled = false; S.add(im); return im; });
  D.marks = []; const mg = new T.PlaneGeometry(1, 1); mg.rotateX(-Math.PI / 2);
  for (let i = 0; i < 3; i++) { const m = new T.Mesh(mg, mat(7, .4, { obj: 1, flat: true })); m.visible = false; S.add(m); D.marks.push(m); }
}
function arrowMesh(from, to, kind, idx) {
  const [x0, z0] = sqXZ(from), [x1, z1] = sqXZ(to); const dx = x1 - x0, dz = z1 - z0; const len = Math.hypot(dx, dz);
  const s = new T.Shape(); const w = 0.1, hw = 0.28, hl = 0.4, L = len - 0.1;
  s.moveTo(0.22, -w); s.lineTo(L - hl, -w); s.lineTo(L - hl, -hw); s.lineTo(L, 0); s.lineTo(L - hl, hw); s.lineTo(L - hl, w); s.lineTo(0.22, w); s.closePath();
  const g = new T.ShapeGeometry(s); g.rotateX(-Math.PI / 2);
  const m = new T.Mesh(g, mat(kind, 1, { obj: 125 + (idx % 3), flat: true, side: T.DoubleSide }));
  m.position.set(x0, BOARD_Y + 0.02, z0); m.rotation.y = Math.atan2(-dz, dx); m.visible = false; S.add(m); return m;
}

// ---------------------------------------------------------------- state logic
let SPEC = null, STATES = [], CAP_T = {};
function buildStates(spec) {
  const cur = {}; spec.pieces.forEach(p => cur[p.id] = p.sq); STATES = [{ ...cur }]; CAP_T = {};
  for (const pl of spec.plies) { if (pl.capture) { cur[pl.capture] = null; CAP_T[pl.capture] = pl; } for (const mv of pl.moves) cur[mv.id] = mv.to; if (pl.spawn) { cur[pl.spawn.id] = pl.spawn.sq; cur[pl.vanish] = null; } STATES.push({ ...cur }); }
}
D.states = () => STATES;
function capturedFlight(id, t) {
  const pl = CAP_T[id]; const [x, z] = sqXZ(pl.moves[0].to);
  const u = clamp((t - pl.t) / 0.6); const side = (D.P[id].color === 'w') ? 1 : -1;
  return { p: [x + side * u * 2.6, BOARD_Y + Math.sin(u * Math.PI) * 1.2 + u * 0.4, z - side * u * 1.0], s: 1 - eout(u), rot: u * 4 * side, u };
}
function slowmo(u) { if (u < 0.18) return 0.3 * eout(u / 0.18); if (u < 0.8) return 0.3 + 0.35 * ((u - 0.18) / 0.62); return 0.65 + 0.35 * ein((u - 0.8) / 0.2); }
function hookPiece(t) {
  const h = SPEC.hook; const [x0, z0] = sqXZ(h.from), [x1, z1] = sqXZ(h.to);
  const e = 0.4 * eout(clamp(t / h.until)); return [lerp(x0, x1, e), BOARD_Y + 0.95 * eout(clamp(t / 0.55)), lerp(z0, z1, e)];
}
function kingTopple(t) { const m = SPEC.mate; if (!m) return 0; const [a, b] = m.topple; const u = clamp((t - a) / (b - a)); if (u <= 0) return 0; const e = u < 0.75 ? ein(u / 0.75) : 1 - Math.sin((u - 0.75) / 0.25 * Math.PI) * 0.05; return -1.45 * e; }
const sqPos = sq => { const [x, z] = sqXZ(sq); return [x, BOARD_Y, z]; };
function placePieces(t, M) {
  const sp = SPEC, hk = sp.hook, rw = sp.rewind;
  let mode = 'play', A = null, B = null, ru = 0;
  if (t < hk.until) mode = 'hook';
  else if (t < rw[0].t1) { mode = 'rewind'; A = 'hook'; B = STATES[rw[0].toState]; ru = eio(clamp((t - rw[0].t0) / (rw[0].t1 - rw[0].t0))); }
  else if (t >= rw[1].t0) { mode = 'rewind'; A = STATES[rw[1].fromState]; B = STATES[rw[1].toState]; ru = eio(clamp((t - rw[1].t0) / (rw[1].t1 - rw[1].t0))); }
  const hookState = STATES[hk.state]; const hq = hookPiece(Math.min(t, hk.until));
  D.flying = [];
  for (const id in D.P) {
    const P = D.P[id]; let pos = null, vis = true, scl = 1, rz = 0, ry = 0;
    if (mode === 'hook' || A === 'hook') {
      const sqA = hookState[id]; const pA = id === hk.piece ? hq : (sqA ? sqPos(sqA) : null);
      if (mode === 'hook') { if (!pA) vis = false; else pos = pA; }
      else { const sqB = B[id]; if (!sqB) { if (pA) { pos = pA; scl = 1 - ru; } else vis = false; } else { const pB = sqPos(sqB); if (!pA) { pos = [pB[0], BOARD_Y + (1 - ru) * 3, pB[2]]; scl = ru; } else pos = [lerp(pA[0], pB[0], ru), lerp(pA[1], pB[1], ru) + Math.sin(ru * Math.PI) * 0.5, lerp(pA[2], pB[2], ru)]; } }
    } else if (mode === 'rewind') {
      const pA = A[id] ? sqPos(A[id]) : null, pB = B[id] ? sqPos(B[id]) : null;
      if (!pA && !pB) vis = false; else if (!pA) { pos = [pB[0], BOARD_Y + (1 - ru) * 3, pB[2]]; scl = ru; } else if (!pB) { pos = pA; scl = 1 - ru; }
      else pos = [lerp(pA[0], pB[0], ru), BOARD_Y + Math.sin(ru * Math.PI) * 0.45, lerp(pA[2], pB[2], ru)];
      if (sp.mate && id === sp.mate.king) rz = (1 - ru) * kingTopple(sp.rewind[1].t0);
    } else {
      let sq = STATES[sp.startState || 0][id]; let p = null;
      for (const pl of sp.plies) {
        if (pl.ply <= (sp.startState || 0)) continue;
        const t0 = pl.t - pl.d;
        if (pl.vanish === id && t >= pl.t) { vis = false; sq = null; break; }
        if (pl.spawn && pl.spawn.id === id && t >= pl.t) { sq = pl.spawn.sq; continue; }
        if (pl.capture === id && t >= pl.t) { const f = capturedFlight(id, t); p = f.p; scl = f.s; ry = f.rot; if (f.u >= 1) vis = false; sq = null; break; }
        if (t < t0) break;
        const mv = pl.moves.find(m => m.id === id);
        if (mv) {
          if (t >= pl.t) sq = mv.to;
          else {
            const u = (t - t0) / pl.d; const [x0, z0] = sqXZ(mv.from), [x1, z1] = sqXZ(mv.to); const dist = Math.hypot(x1 - x0, z1 - z0);
            let e = eio(u), hgt = (P.ty === 'knight' ? 0.8 : 0.22 + 0.06 * dist) * 4 * u * (1 - u);
            if (pl.cls === 'brilliant' && pl.ply === sp.climax) { e = slowmo(u); hgt = 1.05 * Math.sin(Math.PI * Math.pow(u, 0.8)); D.flying.push({ id, u, pl }); }
            hgt *= (1 - 0.8 * M); p = [lerp(x0, x1, e), BOARD_Y + hgt, lerp(z0, z1, e)]; sq = undefined; break;
          }
        }
      }
      if (vis && !p) { if (!sq) vis = false; else p = sqPos(sq); }
      pos = p; if (sp.mate && id === sp.mate.king) rz = kingTopple(t);
    }
    P.root.visible = vis && scl > 0.01; if (!P.root.visible) continue;
    P.root.position.set(pos[0], 0, pos[2]); const lift = pos[1] - BOARD_Y;
    const wave = clamp(M * 1.6 - (P.delay * 0.25 + (pos[2] + 4) / 8 * 0.35)); const m2 = sstep(0, 1, wave), s3 = 1 - m2;
    P.g3.visible = s3 > 0.02; P.g3.position.y = BOARD_Y + lift; P.g3.scale.set(scl * (1 + 0.1 * m2), scl * s3, scl * (1 + 0.1 * m2)); P.g3.rotation.set(0, ry, rz);
    P.tokG.visible = m2 > 0.02; const ts = scl * (m2 < 1 ? eback(m2) : 1);
    P.tokG.position.set(0, BOARD_Y + 0.12 + lift * 0.3, 0.5 * ts); P.tokG.rotation.set(-Math.PI / 2, 0, 0); P.tokG.scale.set(ts, ts, ts);
    P.sh.visible = s3 > 0.05; P.sh.scale.setScalar((0.6 + 0.4 * s3) * scl / (1 + lift * 0.6)); P.sh.position.set(0.18 + lift * 0.25, BOARD_Y + 0.004, 0.12 + lift * 0.15);
  }
}

// ---------------------------------------------------------------- camera (calm: keys may be hard cuts)
function camAt(t) {
  const K = SPEC.cam; let i = 0; while (i < K.length - 1 && K[i + 1].t <= t) i++;
  const a = K[i], b = K[Math.min(i + 1, K.length - 1)];
  let u = 0; if (b !== a && !b.cut) u = (b.e === 'lin' ? (x => x) : esine)(clamp((t - a.t) / (b.t - a.t)));
  let tgt = a.tgt.map((v, j) => lerp(v, b.tgt[j], u));
  const c = { tgt, yaw: lerp(a.yaw, b.yaw, u), pitch: lerp(a.pitch, b.pitch, u), fov: lerp(a.fov, b.fov, u), size: Math.exp(lerp(Math.log(a.size), Math.log(b.size), u)) };
  if (t < SPEC.hook.until) { const q = hookPiece(t); c.tgt = [q[0], q[1] + 0.2, q[2]]; }
  if (D.flying && D.flying.length) { const f = D.flying[0]; const P = D.P[f.id]; const w = sstep(0, 0.15, f.u) * (1 - sstep(0.85, 1, f.u)) * 0.7; const p = P.root.position; c.tgt = [lerp(c.tgt[0], p.x, w), lerp(c.tgt[1], P.g3.position.y + 0.5, w), lerp(c.tgt[2], p.z, w)]; }
  return c;
}
function modeAt(t) { const M = SPEC.mode; let i = 0; while (i < M.length - 1 && M[i + 1][0] <= t) i++; const a = M[i], b = M[Math.min(i + 1, M.length - 1)]; if (a === b) return a[1]; return lerp(a[1], b[1], eio(clamp((t - a[0]) / (b[0] - a[0])))); }
function shakeAt(t) { let a = 0; for (const s of D.shakes) { const u = (t - s.t) / s.d; if (u >= 0 && u < 1) a += s.a * (1 - u) * (1 - u); } return [Math.sin(t * 61.7) * a, Math.cos(t * 47.3) * a * 0.6]; }
function applyCam(t, M) {
  const c = camAt(t); const dist = c.size / Math.tan(c.fov * Math.PI / 360);
  const yr = c.yaw * Math.PI / 180, pr = c.pitch * Math.PI / 180; const sh = shakeAt(t);
  cam.fov = c.fov; cam.aspect = FW / FH; cam.near = Math.max(0.05, dist * 0.05); cam.far = dist * 4 + 40;
  cam.position.set(c.tgt[0] + Math.sin(yr) * Math.cos(pr) * dist + sh[0], c.tgt[1] + Math.sin(pr) * dist + sh[1], c.tgt[2] + Math.cos(yr) * Math.cos(pr) * dist);
  cam.up.set(0, 1, 0); cam.lookAt(c.tgt[0], c.tgt[1], c.tgt[2]);
  cam.setViewOffset(FW, FH, 0, -0.1 * FH * (1 - M), FW, FH); cam.updateProjectionMatrix(); cam.updateMatrixWorld();
}

// ---------------------------------------------------------------- FX
function fxUpdate(t, M) {
  const counts = [0, 0, 0]; const mtx = new T.Matrix4(), q = new T.Quaternion(), e = new T.Euler(), sc = new T.Vector3(), ps = new T.Vector3();
  for (const b of D.bursts) {
    const u = t - b.t; if (u < 0 || u > 1.4) continue;
    for (let i = 0; i < b.n; i++) {
      const r1 = hash(b.seed + i), r2 = hash(b.seed + i * 3.1), r3 = hash(b.seed + i * 7.7), r4 = hash(b.seed + i * 11.3);
      const which = b.colors[Math.floor(r4 * b.colors.length)]; if (counts[which] >= 120) continue;
      const ang = r1 * Math.PI * 2, sp = (1.0 + r2 * 2.6) * b.power, up = 1.8 + r3 * 3.0 * b.power;
      const x = b.p[0] + Math.cos(ang) * sp * u, z = b.p[2] + Math.sin(ang) * sp * u, y = b.p[1] + up * u - 4.9 * u * u; if (y < BOARD_Y) continue;
      e.set(r1 * 9 + u * (3 + r2 * 6), r2 * 9 + u * 4, r3 * 9); q.setFromEuler(e); const s = (0.5 + r3 * 0.8) * (1 - sstep(0.9, 1.4, u)) * b.size;
      sc.set(s, s, s); ps.set(x, y, z); mtx.compose(ps, q, sc); D.shardMeshes[which].setMatrixAt(counts[which]++, mtx);
    }
  }
  D.shardMeshes.forEach((im, i) => { im.count = counts[i]; im.instanceMatrix.needsUpdate = true; });
  ghosts.forEach(g => g.visible = false);
  if (D.flying.length && M < 0.5) {
    const f = D.flying[0]; const P = D.P[f.id]; const mv = f.pl.moves[0]; const [x0, z0] = sqXZ(mv.from), [x1, z1] = sqXZ(mv.to);
    for (let k = 0; k < ghosts.length; k++) {
      const uu = f.u - (k + 1) * 0.04; if (uu <= 0) continue; const e2 = slowmo(uu), hgt = 1.05 * Math.sin(Math.PI * Math.pow(uu, 0.8));
      const g = ghosts[k]; g.geometry = D.geo[P.ty]; g.position.set(lerp(x0, x1, e2), BOARD_Y + hgt, lerp(z0, z1, e2)); const s = 1 - k * 0.1; g.scale.set(s, s, s);
      const qp = P.root.position; g.visible = Math.hypot(g.position.x - qp.x, g.position.y - P.g3.position.y, g.position.z - qp.z) > 0.5 * (k + 1);
    }
  }
  D.marks.forEach(m => m.visible = false);
  let last = null; for (const pl of SPEC.plies) if (pl.t > 0 && t >= pl.t && t < SPEC.rewind[1].t0) last = pl;
  if (last && t >= SPEC.rewind[0].t1) {
    const bad = ['blunder', 'mistake', 'inaccuracy'].includes(last.cls); const kind = bad ? 6 : 7; const tone = last.cls === 'blunder' ? 0.42 : 0.3;
    [last.moves[0].from, last.moves[0].to].forEach((s, i) => { const m = D.marks[i]; const [x, z] = sqXZ(s); m.position.set(x, BOARD_Y + 0.006, z); m.visible = true; m.material.uniforms.uKind.value = kind; m.material.uniforms.uTone.value = tone * (i ? 1 : 0.6); });
    if (last.checkSq) { const m = D.marks[2]; const [x, z] = sqXZ(last.checkSq); m.position.set(x, BOARD_Y + 0.006, z); m.visible = true; m.material.uniforms.uKind.value = 6; m.material.uniforms.uTone.value = 0.6; }
  }
  for (const a of D.arrowDefs) a.mesh.visible = t >= a.t0 && t < a.t1 && M < 0.6;
}

// ---------------------------------------------------------------- render targets + post
let rtA = null, rtB = null, rtW = 0, rtH = 0;
function ensureRT(w, h) {
  if (rtA && rtW === w && rtH === h) return; if (rtA) { rtA.dispose(); rtB.dispose(); }
  rtA = new T.WebGLRenderTarget(w, h, { type: T.UnsignedByteType, minFilter: T.NearestFilter, magFilter: T.NearestFilter, depthBuffer: true });
  rtB = new T.WebGLRenderTarget(w, h, { type: T.FloatType, minFilter: T.NearestFilter, magFilter: T.NearestFilter, depthBuffer: true }); rtW = w; rtH = h;
  // FAST: tile masks (4x4 px cells) — skip neighbour loops where they cannot change the pixel
  if (rtM1) { rtM1.dispose(); rtM2.dispose(); } const cw = Math.ceil(w / 4), ch = Math.ceil(h / 4);
  const o = { type: T.UnsignedByteType, minFilter: T.NearestFilter, magFilter: T.NearestFilter, depthBuffer: false };
  rtM1 = new T.WebGLRenderTarget(cw, ch, o); rtM2 = new T.WebGLRenderTarget(cw, ch, o);
}
let rtM1 = null, rtM2 = null;
const M1Mat = new T.ShaderMaterial({ uniforms: { tA: { value: null }, uRes: { value: new T.Vector2() } },
  vertexShader: `void main(){ gl_Position=vec4(position.xy,0.,1.); }`,
  fragmentShader: `precision highp float; uniform sampler2D tA; uniform vec2 uRes;
float idOf(vec4 a){ if(a.a<.5) return 255.; float k=floor(a.g*16.+.5); if(k==1.||k==2.) return 250.; return floor(a.b*128.+.5); }
void main(){ vec2 c0=floor(gl_FragCoord.xy)*4.; float blk=0., ns=0., multi=0., id0=-1.;
  for(int j=0;j<4;j++) for(int i=0;i<4;i++){ vec2 p=min(c0+vec2(float(i),float(j)),uRes-1.)+.5; vec4 a=texture2D(tA,p/uRes);
    bool bg=a.a<.5; float k=floor(a.g*16.+.5); float id=idOf(a);
    if(!bg&&k==4.) blk=1.; if(!bg&&!(k==1.||k==2.||k==6.||k==7.)) ns=1.;
    if(id0<0.) id0=id; else if(id!=id0) multi=1.; }
  gl_FragColor=vec4(blk,ns,multi,id0/255.); }`, depthTest: false, depthWrite: false });
const M2Mat = new T.ShaderMaterial({ uniforms: { tM: { value: null }, uC: { value: new T.Vector2() }, uD: { value: 3 } },
  vertexShader: `void main(){ gl_Position=vec4(position.xy,0.,1.); }`,
  fragmentShader: `precision highp float; uniform sampler2D tM; uniform vec2 uC; uniform float uD;
void main(){ vec2 c=floor(gl_FragCoord.xy); float rim=0., edge=0.; float idc=floor(texture2D(tM,(c+.5)/uC).a*255.+.5);
  for(int j=-4;j<=4;j++) for(int i=-4;i<=4;i++){ if(abs(float(i))>uD||abs(float(j))>uD) continue;
    vec2 q=clamp(c+vec2(float(i),float(j)),vec2(0.),uC-1.); vec4 m=texture2D(tM,(q+.5)/uC);
    if(m.r>.5) rim=1.; if(m.g>.5||m.b>.5||floor(m.a*255.+.5)!=idc) edge=1.; }
  gl_FragColor=vec4(rim,edge,0.,1.); }`, depthTest: false, depthWrite: false });
const mScene = new T.Scene(); const mQuad = new T.Mesh(new T.PlaneGeometry(2, 2), M1Mat); mQuad.frustumCulled = false; mScene.add(mQuad);
const postMat = new T.ShaderMaterial({
  uniforms: { tA: { value: null }, tB: { value: null }, tOv: { value: null }, tM: { value: null }, uMC: { value: new T.Vector2(1, 1) }, uRes: { value: new T.Vector2(FW, FH) }, uS: { value: 1 }, uBoil: { value: 0 }, uFlash: { value: 0 } },
  vertexShader: `varying vec2 vUv; void main(){ vUv=uv; gl_Position=vec4(position.xy,0.,1.); }`,
  fragmentShader: `precision highp float;
uniform sampler2D tA,tB,tOv,tM; uniform vec2 uMC; uniform vec2 uRes; uniform float uS,uBoil,uFlash; varying vec2 vUv;
const vec3 PAPER=vec3(.937,.910,.855); const vec3 INK=vec3(.078,.071,.063); const vec3 RED=vec3(.886,.255,.184); const vec3 TEAL=vec3(.071,.647,.627);
float h21(vec2 p){ p=fract(p*vec2(123.34,456.21)); p+=dot(p,p+45.32); return fract(p.x*p.y); }
float vn(vec2 p){ vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f); return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y); }
float fbm(vec2 p){ float a=.5,s=0.; for(int i=0;i<4;i++){ s+=a*vn(p); p*=2.03; a*=.5; } return s; }
// q: coords in cell units, aa: cell-units per pixel
float dotc(vec2 q,float dens,float aa){ vec2 f=fract(q)-.5; float d=length(f); float r=sqrt(clamp(dens,0.,1.))*.72; float a=max(aa,.02)*.9; float v=1.-smoothstep(r-a,r+a,d);
  float lod=smoothstep(.22,.42,aa); return mix(v, clamp(dens,0.,1.), lod); }
// board dots: octave LOD keeps on-screen cells ~10-20px whether near or far
float dotsB(vec2 q,float dens,float aa){ float L=max(log2(1./max(aa,1e-4)/10.),0.); float l0=floor(L), f=fract(L); float s0=exp2(l0), s1=exp2(l0+1.); return mix(dotc(q*s0,dens,aa*s0), dotc(q*s1,dens,aa*s1), smoothstep(.35,.65,f)); }
float dotsS(vec2 p,float ang,float cell,float dens){ float c=cos(ang),s=sin(ang); vec2 q=mat2(c,-s,s,c)*p/cell; return dotc(q,dens,1./cell); }
void samp(vec2 uv, out float k, out float o, out float d, out vec4 b, out float L, out bool bg){ vec4 a=texture2D(tA,uv); b=texture2D(tB,uv); bg=a.a<.5; k=floor(a.g*16.+.5); o=floor(a.b*128.+.5); d=bg?1e5:b.w; L=a.r; }
bool isSurf(float k){ return k==1.||k==2.||k==6.||k==7.; }
void main(){
  vec2 uv=vUv; vec2 px=1./uRes; vec2 sp=gl_FragCoord.xy/uS;
  float k0,o0,d0,L0; vec4 b0; bool bg0; samp(uv,k0,o0,d0,b0,L0,bg0); vec3 n0=b0.xyz*2.-1.;
  vec4 msk=texture2D(tM,(floor(floor(vUv*uRes)/4.)+.5)/uMC);
  float edge=0., crease=0.; float w=2.0*uS;
  if(msk.g>.5) for(int i=0;i<8;i++){ float an=float(i)*.785398; vec2 off=vec2(cos(an),sin(an))*w*px;
    float k1,o1,d1,L1; vec4 b1; bool bg1; samp(uv+off,k1,o1,d1,b1,L1,bg1);
    bool sq0=(k0==1.||k0==2.), sq1=(k1==1.||k1==2.);
    if(o1!=o0 && !(sq0&&sq1)){ if(d0<=d1+.0005) edge=1.; }
    else if(!bg0 && o1==o0 && !isSurf(k0) && !isSurf(k1)){ if(abs(d1-d0)>.045*d0) edge=1.; vec3 n1=b1.xyz*2.-1.; if(dot(n0,n1)<.55) crease=1.; } }
  float rimIn=0., rimOut=0.;
  if(msk.r>.5) for(int j=0;j<2;j++){ float rr=(j==0?4.0:6.4)*uS;
    for(int i=0;i<12;i++){ float an=float(i)*.5236+float(j)*.26; vec2 off=vec2(cos(an),sin(an))*rr*px;
      float k1,o1,d1,L1; vec4 b1; bool bg1; samp(uv+off,k1,o1,d1,b1,L1,bg1);
      bool under=bg0||k0==1.||k0==2.||k0==5.||k0==6.||k0==7.;
      if(k1==4.&&!bg1&&o1!=o0&&(under||d1<d0-.004*d0)){ if(j==0) rimIn=1.; else rimOut=1.; } } }
  float cell=8.0; vec3 col;
  // board surface: dots live ON the board (world space) -> no moire swim; LOD fades sub-pixel dots to tone
  vec2 wq = b0.xy/0.11; vec2 wqr = mat2(.7071,-.7071,.7071,.7071)*wq; float aaw = length(fwidth(wqr));
  if(bg0){ vec2 c=(uv-vec2(.5,.47))*vec2(.5625,1.); float dens=.03+.15*smoothstep(.25,.85,length(c)*1.9); col=mix(PAPER,INK,dotsS(sp,.785,cell,dens)*.9); }
  else if(k0==1.){ float dens=.015+pow(1.-L0,1.8)*.75; col=mix(PAPER,INK,dotsB(wqr,dens,aaw)); }
  else if(k0==2.){ float dens=.80+(1.-L0)*.18; col=mix(PAPER,INK,dotsB(wqr,dens,aaw)); }
  else if(k0==3.){ float dens=pow(clamp(1.-L0,0.,1.),1.35)*.95; col=mix(PAPER*1.02,INK,dotsS(sp,.785,cell,dens)); }
  else if(k0==4.){ col=mix(INK,PAPER,dotsS(sp,.785,cell*.85,L0*.5)); }
  else if(k0==5.){ col=mix(PAPER,INK,dotsS(sp,.785,cell,.86)); }
  else if(k0==6.){ vec3 base=mix(PAPER,INK,dotc(wqr,.05,aaw)); vec2 q2=mat2(.966,-.259,.259,.966)*wq*1.08; col=mix(base,RED,dotc(q2,L0,length(fwidth(q2)))); }
  else if(k0==7.){ vec3 base=mix(PAPER,INK,dotc(wqr,.05,aaw)); vec2 q2=mat2(.259,-.966,.966,.259)*wq*1.08; col=mix(base,TEAL,dotc(q2,L0,length(fwidth(q2)))); }
  else if(k0==8.){ col=PAPER*(.92+.08*L0); }
  else if(k0==9.){ float s=step(.55,fract((sp.x-sp.y)/9.)); col=mix(PAPER,INK,s*.8); }
  else col=INK;
  if(k0==4.&&crease>.5) col=mix(col,PAPER,.8);
  if(rimIn>.5) col=vec3(.995,.99,.975); else if(rimOut>.5) col=INK;
  if(edge>.5 && k0!=4. && k0!=9.) col=INK;
  vec4 ov=texture2D(tOv,uv); col=mix(col,ov.rgb,ov.a);
  float pn=fbm(sp*.012+vec2(uBoil*3.1,uBoil*1.7)); float fib=vn(vec2(sp.x*.004,sp.y*.08)+uBoil*.3);
  col*=.965+.045*pn; col*=1.-.03*smoothstep(.6,.95,fib);
  float sk=h21(floor(sp/2.)+floor(uBoil*7.)); col=mix(col,INK,step(.9994,sk)*.6);
  vec2 c2=uv-.5; col*=1.-.16*smoothstep(.35,.85,length(c2*vec2(.75,1.)));
  col=mix(col,PAPER*1.04,uFlash);
  gl_FragColor=vec4(col,1.);
}`, depthTest: false, depthWrite: false
});
const postScene = new T.Scene(); const postQuad = new T.Mesh(new T.PlaneGeometry(2, 2), postMat); postQuad.frustumCulled = false; postScene.add(postQuad);
const postCam = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1);

// ---------------------------------------------------------------- overlay (Canvas2D). Rule: one focal element at a time.
const ov = document.createElement('canvas'); ov.width = FW; ov.height = FH; const g = ov.getContext('2d');
const ovTex = new T.CanvasTexture(ov); ovTex.minFilter = T.LinearFilter; ovTex.generateMipmaps = false; postMat.uniforms.tOv.value = ovTex;
const F = { d: 'HTAnton', m: 'HTPlex', n: 'HTArchivo' };
function spacing(px) { try { g.letterSpacing = px + 'px'; } catch (e) { } }
function txt(s, x, y, size, font, color, align = 'left', base = 'alphabetic', track = 0) { g.font = `${size}px ${font}`; g.fillStyle = color; g.textAlign = align; g.textBaseline = base; spacing(track); g.fillText(s, x, y); spacing(0); }
function tw(s, size, font, track = 0) { g.font = `${size}px ${font}`; spacing(track); const w = g.measureText(s).width; spacing(0); return w; }
function card(x, y, w, h, fill = PAPER, sh = 10, lw = 5) { if (sh) { g.fillStyle = INKC; g.fillRect(x + sh, y + sh, w, h); } g.fillStyle = fill; g.fillRect(x, y, w, h); if (lw) { g.lineWidth = lw; g.strokeStyle = INKC; g.strokeRect(x, y, w, h); } }
function tcard(s, x, y, size, fill, col, sh = 10, track = 0, maxW = 940) { let sz = size; while (tw(s, sz, F.d, track) + sz * 0.36 > maxW && sz > 30) sz -= 4; const w = tw(s, sz, F.d, track) + sz * 0.36, h = sz * 1.18; card(x, y, w, h, fill, sh, sh ? 5 : 0); txt(s, x + sz * 0.18, y + h * 0.84, sz, F.d, col, 'left', 'alphabetic', track); return [w, h]; }
const CLS = {
  brilliant: { c: TEALC, fill: true, label: 'BRILLIANT' }, great: { c: TEALC, fill: false, label: 'GREAT MOVE' }, best: { c: INKC, fill: false, label: 'BEST' },
  inaccuracy: { c: REDC, fill: false, label: 'INACCURACY' }, mistake: { c: REDC, fill: false, label: 'MISTAKE' }, blunder: { c: REDC, fill: true, label: 'BLUNDER' },
  check: { c: INKC, fill: false, label: 'CHECK' }, forced: { c: INKC, fill: false, label: 'FORCED' }, mate: { c: REDC, fill: true, label: 'CHECKMATE' }, none: { c: INKC, fill: false, label: '' }
};
function badge(x, y, r, sym, cls, k = 1) { const C = CLS[cls]; if (!sym || k <= 0) return; g.save(); g.translate(x, y); g.scale(k, k); g.beginPath(); g.arc(5, 5, r, 0, 7); g.fillStyle = INKC; g.fill(); g.beginPath(); g.arc(0, 0, r, 0, 7); g.fillStyle = C.fill ? C.c : PAPER; g.fill(); g.lineWidth = 4; g.strokeStyle = INKC; g.stroke(); txt(sym, 0, r * 0.06, r * 1.15, F.d, C.fill ? PAPER : C.c, 'center', 'middle'); g.restore(); }
function project(x, y, z) { tmpV.set(x, y, z).project(cam); return [(tmpV.x * .5 + .5) * FW, (1 - (tmpV.y * .5 + .5)) * FH, tmpV.z]; }
function chev(x, y, s, dir, col) { g.fillStyle = col; for (let i = 0; i < 2; i++) { const ox = x + i * s * 1.15; g.beginPath(); if (dir > 0) { g.moveTo(ox, y - s); g.lineTo(ox + s * 1.2, y); g.lineTo(ox, y + s); } else { g.moveTo(ox + s * 1.2, y - s); g.lineTo(ox, y); g.lineTo(ox + s * 1.2, y + s); } g.closePath(); g.fill(); } }
function wp(v) { if (Math.abs(v) >= 50) return v > 0 ? 1 : 0; return 1 / (1 + Math.exp(-0.42 * v)); }
function evalAt(t) { let v = SPEC.eval0, lbl = SPEC.evalLabel0, prev = v, tt = 0; for (const pl of SPEC.plies) { if (pl.t > 0 && t >= pl.t) { prev = v; v = pl.eval; lbl = pl.evalLabel; tt = pl.t; } } const u = clamp((t - tt) / 0.35); return { v: lerp(prev, v, eout(u)), lbl }; }
function speedLines(cx, cy, amt, seed) { g.save(); g.strokeStyle = INKC; g.lineCap = 'round'; for (let i = 0; i < 48; i++) { const a = hash(seed + i) * Math.PI * 2; const r0 = 360 + hash(seed + i * 2) * 240; const len = (300 + hash(i * 5 + seed) * 520) * amt; g.lineWidth = 2 + hash(i * 9) * 5; g.beginPath(); g.moveTo(cx + Math.cos(a) * r0, cy + Math.sin(a) * r0); g.lineTo(cx + Math.cos(a) * (r0 + len), cy + Math.sin(a) * (r0 + len)); g.stroke(); } g.restore(); }
function stamp(s, x, y, size, color, rot, k) { g.save(); g.translate(x, y); g.rotate(rot); g.scale(k, k); const w = tw(s, size, F.d) + size * 0.5, h = size * 1.12; g.fillStyle = INKC; g.fillRect(-w / 2 + 12, -h / 2 + 12, w, h); g.fillStyle = color; g.fillRect(-w / 2, -h / 2, w, h); g.lineWidth = 7; g.strokeStyle = INKC; g.strokeRect(-w / 2, -h / 2, w, h); txt(s, 0, size * 0.36, size, F.d, PAPER, 'center'); g.restore(); }
// EP15: plain moves in the 3D main section get their own plain card, so an annotated card never stays up over later moves
function isPlain3D(pl) { const S = SPEC; return !pl.card && pl.cls === 'none' && pl.t > (S.ff ? S.ff.t1 : 0) && pl.t < (S.ff2 ? S.ff2.t0 : S.endCard.t0); }
function isCardPly(pl) { return pl.card || pl.cls === 'inaccuracy' || pl.cls === 'mistake' || isPlain3D(pl); }
function cardNote(pl) { return isPlain3D(pl) ? '' : pl.note; }
function cardStart(pl) { return pl.ply === SPEC.climax ? pl.t - pl.d : pl.t; }

// ---------------------------------------------------------------- READABLE 2D (since EP06)
// In flat mode the board + pieces are redrawn crisp on the overlay: flat squares (paper / warm grey with a light
// print-dot screen), our own piece silhouettes from the atlas with comic outlines (white = paper + ink line,
// black = ink + paper ring + ink line) and an offset print shadow, plus a teal last-move arrow. Identity kept:
// palette, silhouettes, ink frame, paper grain from the post pass; readability fixed: no halftone on pieces/squares.
const SQ_DARK = '#a39c8f', SQ_LIGHT = PAPER;
const GLYPH_H = { pawn: .70, knight: .86, bishop: .88, rook: .78, queen: .92, king: .96 }; const GLYPH_WX = 1.3; // chunkier icon read, same silhouettes
function buildSprites() {
  const A = D.atlasCanvas; if (!A) return null; const out = {}; const SH = 240, PAD = 16;
  ['pawn', 'knight', 'bishop', 'rook', 'queen', 'king'].forEach((ty, i) => {
    const sx = i * ATL.cw; const id = A.getContext('2d').getImageData(sx, 0, ATL.cw, ATL.ch).data;
    let x0 = ATL.cw, x1 = 0, y0 = ATL.ch, y1 = 0;
    for (let y = 0; y < ATL.ch; y++) for (let x = 0; x < ATL.cw; x++) if (id[(y * ATL.cw + x) * 4 + 3] > 0) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    const bw = x1 - x0 + 1, bh = y1 - y0 + 1; const k = (SH - 2 * PAD) / bh; const W = Math.ceil(bw * k) + 2 * PAD;
    const mask = document.createElement('canvas'); mask.width = W; mask.height = SH; const mc = mask.getContext('2d');
    mc.imageSmoothingEnabled = true; mc.drawImage(A, sx + x0, y0, bw, bh, PAD, PAD, bw * k, bh * k);
    const tint = (c) => { const t = document.createElement('canvas'); t.width = W; t.height = SH; const tc = t.getContext('2d'); tc.drawImage(mask, 0, 0); tc.globalCompositeOperation = 'source-in'; tc.fillStyle = c; tc.fillRect(0, 0, W, SH); return t; };
    const stamp = (cx, img, r) => { for (let a = 0; a < 16; a++) { const an = a / 16 * Math.PI * 2; cx.drawImage(img, Math.cos(an) * r, Math.sin(an) * r); } cx.drawImage(img, 0, 0); };
    const mk = (layers) => { const c = document.createElement('canvas'); c.width = W; c.height = SH; const cx = c.getContext('2d'); for (const [col, r] of layers) { const t = tint(col); r > 0 ? stamp(cx, t, r) : cx.drawImage(t, 0, 0); } return c; };
    out[ty] = { w: mk([[INKC, 7], [WHITE, 0]]), b: mk([[INKC, 10], [PAPER, 6.5], [INKC, 0]]), sh: tint(INKC), W, H: SH, pad: PAD };
  });
  return out;
}
let dotPat = null;
function dotPattern() { if (dotPat) return dotPat; const c = document.createElement('canvas'); c.width = c.height = 9; const x = c.getContext('2d'); x.fillStyle = SQ_DARK; x.fillRect(0, 0, 9, 9); x.fillStyle = 'rgba(20,18,16,.20)'; x.beginPath(); x.arc(2.5, 2.5, 1.5, 0, 7); x.arc(7, 7, 1.5, 0, 7); x.fill(); dotPat = g.createPattern(c, 'repeat'); return dotPat; }
function quad(x, z, h) { return [[x - h, z - h], [x + h, z - h], [x + h, z + h], [x - h, z + h]].map(([a, b]) => project(a, BOARD_Y, b)); }
function poly(pts) { g.beginPath(); pts.forEach(([x, y], i) => i ? g.lineTo(x, y) : g.moveTo(x, y)); g.closePath(); }
function draw2D(t, M) {
  const a2 = sstep(0.9, 1, M); if (a2 <= 0) return; if (!D.sprites) D.sprites = buildSprites(); const SP = D.sprites; if (!SP) return;
  g.save(); g.globalAlpha = a2;
  const fr = quad(0, 0, 4.12); poly(fr); g.fillStyle = INKC; g.fill();
  for (let f = 0; f < 8; f++) for (let r = 0; r < 8; r++) { const [x, z] = sqXZ('abcdefgh'[f] + (r + 1)); poly(quad(x, z, 0.5)); g.fillStyle = (f + r) % 2 === 0 ? dotPattern() : SQ_LIGHT; g.fill(); }
  // last move squares (same rule as the 3D marks)
  let last = null; for (const pl of SPEC.plies) if (pl.t > 0 && t >= pl.t && t < SPEC.rewind[1].t0) last = pl;
  if (last && t >= SPEC.rewind[0].t1) {
    const bad = ['blunder', 'mistake', 'inaccuracy'].includes(last.cls); const col = bad ? REDC : TEALC;
    [last.moves[0].from, last.moves[0].to].forEach((s, i) => { const [x, z] = sqXZ(s); poly(quad(x, z, 0.5)); g.globalAlpha = a2 * (i ? 0.62 : 0.38); g.fillStyle = col; g.fill(); });
    if (last.checkSq) { const [x, z] = sqXZ(last.checkSq); poly(quad(x, z, 0.44)); g.globalAlpha = a2; g.lineWidth = 7; g.strokeStyle = REDC; g.stroke(); }
    g.globalAlpha = a2;
  }
  // pieces
  const [ux0, uy0] = project(0, BOARD_Y, 0), [ux1] = project(1, BOARD_Y, 0); const sqPx = Math.abs(ux1 - ux0);
  const list = Object.values(D.P).filter(P => P.root.visible && P.tokG.visible).sort((a, b) => a.root.position.z - b.root.position.z);
  for (const P of list) {
    const s = SP[P.ty]; const sc = P.tokG.scale.x; if (sc < 0.02) continue; const lift = Math.max(0, P.tokG.position.y - BOARD_Y - 0.12) / 0.3;
    const [cx, cy] = project(P.root.position.x, BOARD_Y, P.root.position.z); const hPx = sqPx * GLYPH_H[P.ty] * sc * (1 + 0.12 * Math.min(lift, 1));
    const k = hPx / (s.H - 2 * s.pad); const w = s.W * k * GLYPH_WX, h = s.H * k; const x = cx - w / 2, y = cy + sqPx * 0.47 - h + s.pad * k;
    g.globalAlpha = a2 * 0.32; g.drawImage(s.sh, x + 5 + lift * 8, y + 5 + lift * 8, w, h); g.globalAlpha = a2;
    g.drawImage(P.color === 'w' ? s.w : s.b, x, y - lift * 10, w, h);
  }
  // last-move arrow while the move is fresh (fast-forward readability)
  if (last && t - last.t < 0.55 && t >= SPEC.rewind[0].t1) {
    const [x0, z0] = sqXZ(last.moves[0].from), [x1, z1] = sqXZ(last.moves[0].to); const [ax, ay] = project(x0, BOARD_Y, z0), [bx, by] = project(x1, BOARD_Y, z1);
    const ang = Math.atan2(by - ay, bx - ax), L = Math.hypot(bx - ax, by - ay); const fade = 1 - sstep(0.35, 0.55, t - last.t);
    g.save(); g.translate(ax, ay); g.rotate(ang); g.globalAlpha = a2 * 0.9 * fade; const w = sqPx * 0.13, hw = sqPx * 0.3, hl = sqPx * 0.36, s0 = sqPx * 0.18, e = L - sqPx * 0.08;
    const shape = () => { g.beginPath(); g.moveTo(s0, -w); g.lineTo(e - hl, -w); g.lineTo(e - hl, -hw); g.lineTo(e, 0); g.lineTo(e - hl, hw); g.lineTo(e - hl, w); g.lineTo(s0, w); g.closePath(); };
    shape(); g.lineWidth = 6; g.strokeStyle = INKC; g.lineJoin = 'round'; g.stroke(); g.fillStyle = TEALC; g.fill(); g.restore();
  }
  g.restore();
}
function drawOverlay(t, M) {
  g.clearRect(0, 0, FW, FH); const sp = SPEC;
  draw2D(t, M);
  g.lineWidth = 8; g.strokeStyle = INKC; g.strokeRect(30, 30, FW - 60, FH - 60);
  const inPz = sp.puzzle && t >= sp.puzzle.t0 + 0.5 && t < sp.puzzle.t1;
  const showHUD = t >= sp.rewind[0].t1 - 0.05 && t < sp.endCard.t0;
  const flatMate = !!(sp.mate && t >= sp.mate.t - 0.02 && M > 0.9); // EP09: a 2D mate must not hide the mating pieces
  if (showHUD && !inPz && !flatMate) {
    g.globalAlpha = sstep(sp.rewind[0].t1 - 0.05, sp.rewind[0].t1 + 0.3, t);
    const [hw] = tcard(sp.meta.title, 70, 222, 40, INKC, PAPER, 0, 3, 640);
    let last = sp.startState || 0; for (const pl of sp.plies) if (pl.t > 0 && t >= pl.t) last = pl.ply; const mv = Math.max(1, Math.ceil(last / 2));
    const ffNow = [sp.ff, sp.ff2].find(f => f && t >= f.t0 && t < f.t1 + 0.3);
    if (!ffNow) txt(`MOVE ${String(mv).padStart(2, '0')}/${sp.meta.moves}`, 1010, 266, 32, F.m, INKC, 'right', 'alphabetic', 2);
    const ev = evalAt(t); const x0 = 70, y0 = 304, bw = 940, bh = 26; const f = wp(ev.v);
    g.fillStyle = INKC; g.fillRect(x0 + 5, y0 + 5, bw, bh); g.fillRect(x0, y0, bw, bh); g.fillStyle = WHITE; g.fillRect(x0, y0, bw * f, bh);
    g.lineWidth = 4; g.strokeStyle = INKC; g.strokeRect(x0, y0, bw, bh); g.fillStyle = REDC; g.fillRect(x0 + bw / 2 - 2, y0 - 5, 4, bh + 10);
    const lx = clamp(x0 + bw * f, x0 + 80, x0 + bw - 80); const lw = tw(ev.lbl, 32, F.m) + 28; g.fillStyle = INKC; g.fillRect(lx - lw / 2, y0 + bh + 8, lw, 42); txt(ev.lbl, lx, y0 + bh + 40, 32, F.m, PAPER, 'center');
    g.globalAlpha = 1;
  }
  // fast-forward chip + ticker
  for (const ffx of [sp.ff, sp.ff2]) if (ffx && t >= ffx.t0 && t < ffx.t1 + 0.3 && !flatMate) {
    g.globalAlpha = sstep(ffx.t0, ffx.t0 + .25, t) * (1 - sstep(ffx.t1, ffx.t1 + .3, t));
    const cw = tw(ffx.label, 40, F.d, 2) + 104; card(1010 - cw, 218, cw, 60, PAPER, 6, 4); chev(1010 - cw + 18, 248, 16, 1, REDC); txt(ffx.label, 1010 - cw + 76, 264, 40, F.d, INKC, 'left', 'alphabetic', 2);
    let last = null; for (const pl of sp.plies) if (pl.t > 0 && t >= pl.t && pl.t >= ffx.t0 && pl.t <= ffx.t1) last = pl;
    const annNow = last && last.sym && t - last.t < 0.95;
    if (last && !annNow) txt(last.label, 540, 1462, 56, F.d, INKC, 'center', 'alphabetic', 2);
    g.globalAlpha = 1;
  }
  // 2D coordinates (only when flat)
  if (M > 0.95) { const zs = sp.pov === 'b' ? -1 : 1; g.globalAlpha = sstep(0.95, 1, M) * 0.85; for (let i = 0; i < 8; i++) { const [x1, y1] = project(i - 3.5, BOARD_Y, 4.55 * zs); txt('abcdefgh'[i], x1, y1 + 14, 26, F.m, INKC, 'center', 'middle'); const [x2, y2] = project(-4.55 * zs, BOARD_Y, 3.5 - i); txt(String(i + 1), x2 - 4 * zs, y2, 26, F.m, INKC, 'center', 'middle'); } g.globalAlpha = 1; }
  // climax impact: speed lines (only here)
  if (sp.climax) { const pl = sp.plies.find(p => p.ply === sp.climax); if (pl) { const age = t - pl.t; if (age >= 0 && age < 0.45) { const [x, z] = sqXZ(pl.moves[0].to); const [sx, sy] = project(x, BOARD_Y + 0.8, z); speedLines(sx, sy, 1 - age / 0.45, pl.ply); } } }
  // move card
  let cur = null; for (const pl of sp.plies) if (pl.t > 0 && t >= cardStart(pl) - 0.02 && isCardPly(pl)) cur = pl;
  const cardOK = showHUD && !inPz;
  let cardRect = null;
  if (cur && cardOK) {
    const next = sp.plies.find(p => p.ply > cur.ply && p.t > 0 && isCardPly(p));
    const inFF = (sp.ff && cur.t <= sp.ff.t1) || (sp.ff2 && cur.t >= sp.ff2.t0 && !cur.mate); const endT = Math.min(next ? cardStart(next) - 0.02 : 99, inFF ? cur.t + 0.95 : 99, (sp.ff2 && cur.t < sp.ff2.t0) ? sp.ff2.t0 + 0.2 : 99);
    if (t < endT) {
      const age = t - cardStart(cur); const C = CLS[cur.cls] || CLS.none; const fm = flatMate && cur.mate; const k = fm ? 0.55 : inFF ? 0.6 : 1; const pop = eback(clamp(age / 0.2)); const y = fm ? 1394 : inFF ? 1388 : 404;
      let xk = 70; if (inFF || fm) { const lab0 = [C.label, cardNote(cur)].filter(Boolean).join('  ·  '); xk = 540 - Math.max(tw(cur.label, 150, F.d) + (cur.sym ? tw(cur.sym, 150, F.d) + 26 : 0) + 64, tw(lab0, 38, F.n, 2) + 44) * k / 2; }
      g.save(); g.translate(xk, y); g.scale(k * (0.75 + 0.25 * pop), k * (0.75 + 0.25 * pop)); g.globalAlpha = clamp(age / 0.08);
      let sz = 150; const symW = s => s ? tw(cur.sym, s, F.d) + 26 : 0; while (tw(cur.label, sz, F.d) + symW(sz) + 64 > 940 / k && sz > 90) sz -= 6;
      const sanW = tw(cur.label, sz, F.d); const w = sanW + symW(sz) + 64; card(0, 0, w, sz * 1.24); txt(cur.label, 30, sz * 1.07, sz, F.d, INKC); if (cur.sym) txt(cur.sym, 30 + sanW + 22, sz * 1.07, sz, F.d, C.c);
      const lab = [C.label, cardNote(cur)].filter(Boolean).join('  ·  ');
      if (lab && !fm) { const lw = tw(lab, 38, F.n, 2) + 44; g.fillStyle = C.fill ? C.c : INKC; g.fillRect(0, sz * 1.24 + 14, lw, 56); txt(lab, 22, sz * 1.24 + 56, 38, F.n, PAPER, 'left', 'alphabetic', 2); }
      g.restore(); cardRect = [xk, y, xk + w * k, y + (sz * 1.24 + 74) * k];
    }
  }
  // piece badge: only in 2D fast-forward (in 3D the card + square tint carry it)
  for (const pl of sp.plies) {
    if (!pl.sym || pl.t <= 0 || M < 0.9) continue; const age = t - pl.t; if (age < 0 || age > 0.95) continue; if (inPz) continue;
    const P = D.P[pl.moves[0].id]; if (!P || !P.root.visible) continue; const [x, z] = sqXZ(pl.moves[0].to); const [sx, sy] = project(x + 0.36, BOARD_Y, z - 0.36);
    badge(sx, sy, 34, pl.sym, pl.cls, eback(clamp(age / 0.2)) * (1 - sstep(0.8, 0.95, age)));
  }
  // hook
  if (t < sp.hook.until + 0.1) {
    const out = 1 - sstep(sp.hook.until - 0.12, sp.hook.until, t); const L = sp.hook.lines;
    g.save(); g.globalAlpha = out;
    const a1 = eback(clamp((t - 0.05) / 0.2)); g.save(); g.translate(70, 250); g.scale(a1, a1); tcard(L[0], 0, 0, 170, PAPER, INKC); g.restore();
    if (L[1]) { const a2 = eback(clamp((t - 0.28) / 0.2)); g.save(); g.translate(70, 480); g.rotate(-0.022); g.scale(a2, a2); tcard(L[1], 0, 0, 170, REDC, PAPER); g.restore(); }
    if (L[2]) { g.globalAlpha = out * sstep(0.62, 0.8, t); tcard(L[2], 70, 720, 56, INKC, PAPER, 0, 3); }
    g.restore();
  }
  for (const rw of sp.rewind) if (t >= rw.t0 && t < rw.t1) { const a = sstep(rw.t0, rw.t0 + 0.1, t) * (1 - sstep(rw.t1 - 0.1, rw.t1, t)); g.globalAlpha = a; card(70, 900, 340, 104, INKC, 0, 0); chev(96, 952, 22, -1, REDC); txt('REWIND', 168, 978, 62, F.d, PAPER, 'left', 'alphabetic', 3); g.globalAlpha = 1; }
  // puzzle
  const pz = sp.puzzle;
  if (pz && t >= pz.t0 + 0.6 && t < pz.t1) {
    const a = eback(clamp((t - pz.t0 - 0.6) / 0.22));
    g.save(); g.translate(70, 218); g.scale(a, a); tcard(pz.line1, 0, 0, 46, INKC, PAPER, 0, 3); g.restore();
    g.save(); g.translate(70, 290); g.scale(a, a); tcard(pz.line2, 0, 0, 104, REDC, PAPER, 8); g.restore();
    let n = 0; pz.count.forEach((c, i) => { if (t >= c) n = i + 1; });
    if (n) { const age = t - pz.count[n - 1]; const k = 1 + 0.35 * (1 - eout(clamp(age / 0.25))); // EP10: countdown lives in the top band beside the red line (never over the 2D board); falls back under the board if line2 is too wide
      const w2 = tw(pz.line2, 104, F.d) + 37, top = 70 + w2 + 20 + 72 * 2 <= 1000; const cx = top ? 928 : 540, cy = top ? 351 : 1482, r = top ? 72 : 60;
      g.save(); g.translate(cx, cy); g.scale(k, k); g.beginPath(); g.arc(6, 6, r, 0, 7); g.fillStyle = INKC; g.fill(); g.beginPath(); g.arc(0, 0, r, 0, 7); g.fillStyle = PAPER; g.fill(); g.lineWidth = 6; g.stroke(); txt(String(pz.count.length + 1 - n), 0, 5, r * 1.4, F.d, INKC, 'center', 'middle'); g.restore(); }
    if (t > pz.t0 + 0.6 && t < pz.count[0]) txt('PAUSE AND FIND IT', 540, 1468, 40, F.m, INKC, 'center', 'alphabetic', 6);
  }
  // mate stamp
  if (sp.mate && t >= sp.mate.t + 0.05 && t < sp.endCard.t0) { const age = t - sp.mate.t - 0.05; stamp('CHECKMATE', 540, flatMate ? 322 : 1190, flatMate ? 132 : 150, REDC, -0.05, 1 + 0.9 * (1 - eout(clamp(age / 0.16)))); }
  // end card
  const ec = sp.endCard;
  if (t >= ec.t0 && t < sp.rewind[1].t1) {
    const a = eback(clamp((t - ec.t0) / 0.28)); g.save(); g.globalAlpha = 1 - sstep(sp.rewind[1].t0, sp.rewind[1].t0 + 0.25, t);
    g.save(); g.translate(70, 228); g.scale(a, a); card(0, 0, 940, 230); txt(sp.meta.result, 30, 196, 200, F.d, INKC);
    const rx = 60 + tw(sp.meta.result, 200, F.d); let tsz = 74; while (tw(sp.meta.title, tsz, F.d, 2) > 900 - rx && tsz > 40) tsz -= 4; txt(sp.meta.title, rx, 112, tsz, F.d, INKC, 'left', 'alphabetic', 2);
    let ssz = 36; while (tw(sp.meta.sub, ssz, F.m, 2) > 900 - rx && ssz > 22) ssz -= 2; txt(sp.meta.sub, rx + 2, 176, ssz, F.m, INKC, 'left', 'alphabetic', 2); g.restore();
    const b = eback(clamp((t - ec.t0 - 0.9) / 0.28)); if (b > 0) { g.save(); g.translate(70, 1388); g.scale(b, b); tcard(sp.meta.cta, 0, 0, 80, TEALC, PAPER, 10, 0, 940); g.restore(); }
    // EP17 (12-21): credit = byline inside the end-card header (bottom row is the CTA's; y1486 sat under the CTA card)
    if (sp.meta.credit) { g.save(); g.translate(70, 228); g.scale(a, a); txt(sp.meta.credit, 912, 214, 22, F.m, INKC, 'right', 'alphabetic', 4); g.restore(); }
    g.restore();
  }
  ovTex.needsUpdate = true;
}

// ---------------------------------------------------------------- events
D.shakes = []; D.bursts = []; D.arrowDefs = [];
function buildEvents(spec) {
  D.shakes = []; D.bursts = []; D.arrowDefs = []; let ai = 0;
  for (const pl of spec.plies) {
    if (pl.t <= 0) continue; const [x, z] = sqXZ(pl.moves[0].to); const in3D = (!spec.ff || pl.t > spec.ff.t1) && !(spec.ff2 && pl.t >= spec.ff2.t0);
    if (pl.capture && in3D && pl.ply !== spec.climax) D.bursts.push({ t: pl.t, p: [x, BOARD_Y + 0.5, z], n: 14, power: 0.7, size: 0.55, colors: [0], seed: pl.ply * 17 });
    if (pl.ply === spec.climax) { D.bursts.push({ t: pl.t, p: [x, BOARD_Y + 0.5, z], n: 60, power: 1.4, size: 0.6, colors: [0, 2, 0], seed: 999 }); D.shakes.push({ t: pl.t, d: 0.4, a: 0.07 }); }
    if (pl.cls === 'mate') { D.shakes.push({ t: pl.t, d: 0.35, a: 0.05 }); D.bursts.push({ t: pl.t, p: [x, BOARD_Y + 0.5, z], n: 50, power: 1.2, size: 0.55, colors: [0, 1, 0], seed: 4242 }); }
    if (pl.arrow) D.arrowDefs.push({ mesh: arrowMesh(pl.arrow[0], pl.arrow[1], 6, ai++), t0: pl.t - pl.d - 0.05, t1: pl.t + 0.9 });
    if (pl.best && in3D) D.arrowDefs.push({ mesh: arrowMesh(pl.best[0], pl.best[1], 7, ai++), t0: pl.t + 0.15, t1: Math.min(pl.t + 1.1, (spec.plies.find(p => p.ply > pl.ply && p.t > 0) || { t: 99 }).t - pl.d) });
  }
}

// ---------------------------------------------------------------- draw
D.draw = function (t) {
  const pr = R.getPixelRatio(); const db = R.getDrawingBufferSize(new T.Vector2());
  let vw = db.x, vh = db.y; if (vw / vh > 9 / 16) vw = Math.round(vh * 9 / 16); else vh = Math.round(vw * 16 / 9);
  const vx = Math.round((db.x - vw) / 2), vy = Math.round((db.y - vh) / 2); ensureRT(vw, vh);
  const M = modeAt(t); D._M = M;
  placePieces(t, M); fxUpdate(t, M); applyCam(t, M); drawOverlay(t, M);
  const pTM = R.toneMapping, pAC = R.autoClear, pc = new T.Color(); R.getClearColor(pc); const pa = R.getClearAlpha();
  R.toneMapping = T.NoToneMapping; R.autoClear = true; R.setClearColor(0x000000, 0);
  UP.value = 0; cam.layers.enable(1); R.setRenderTarget(rtA); R.clear(); R.render(S, cam);
  UP.value = 1; cam.layers.disable(1); R.setRenderTarget(rtB); R.clear(); R.render(S, cam);
  { const cw = Math.ceil(vw / 4), ch = Math.ceil(vh / 4); const D4 = Math.min(4, Math.ceil((Math.ceil(6.4 * vw / FW) + 1 + 3) / 4));
    mQuad.material = M1Mat; M1Mat.uniforms.tA.value = rtA.texture; M1Mat.uniforms.uRes.value.set(vw, vh); R.setRenderTarget(rtM1); R.render(mScene, postCam);
    mQuad.material = M2Mat; M2Mat.uniforms.tM.value = rtM1.texture; M2Mat.uniforms.uC.value.set(cw, ch); M2Mat.uniforms.uD.value = D4; R.setRenderTarget(rtM2); R.render(mScene, postCam);
    postMat.uniforms.tM.value = rtM2.texture; postMat.uniforms.uMC.value.set(cw, ch); }
  const u = postMat.uniforms; u.tA.value = rtA.texture; u.tB.value = rtB.texture; u.uRes.value.set(vw, vh); u.uS.value = vw / FW; u.uBoil.value = Math.floor(t * 6) * 0.137;
  let fl = 0; if (SPEC.puzzle) { const a = t - SPEC.puzzle.t1; if (a >= 0 && a < 0.1) fl = 0.7 * (1 - a / 0.1); }
  if (SPEC.climax) { const pl = SPEC.plies.find(p => p.ply === SPEC.climax); const a = t - pl.t; if (a >= 0 && a < 0.067) fl = Math.max(fl, 0.55); }
  u.uFlash.value = fl;
  R.setRenderTarget(null); R.setViewport(0, 0, db.x / pr, db.y / pr); R.setScissorTest(false); R.setClearColor(0x0b0a09, 1); R.clear();
  R.setViewport(vx / pr, vy / pr, vw / pr, vh / pr); R.render(postScene, postCam); R.setViewport(0, 0, db.x / pr, db.y / pr);
  R.toneMapping = pTM; R.autoClear = pAC; R.setClearColor(pc, pa);
};

// ---------------------------------------------------------------- load / grab
D.load = async function (spec) {
  SPEC = spec; D.spec = spec;
  if (!D.geo.king) throw new Error('call HTCD.loadPieces(b64) first');
  S = new T.Scene(); D.S = S; OBJ = 3; atlasTex = null;
  buildAtlas(); buildBoard(); buildFX(); buildPieces(spec); buildStates(spec); buildEvents(spec);
  if (HOST.kind === 'phone' && app.E.renderView && !D._origRV) { D._origRV = app.E.renderView; app.E.renderView = function (c, m) { if (D.active && m === 'render') return D.draw(app.time); return D._origRV.call(app.E, c, m); }; }
  if (HOST.kind === 'phone') { app.film.setDuration(spec.duration); app.dirty = true; }
  D.active = true; return { ok: true, pieces: Object.keys(D.P).length, plies: spec.plies.length, duration: spec.duration };
};
D.grabBegin = function (w = 1080, h = 1920) { HOST.setOut(w, h); D._gw = w; D._gh = h; return 'ok'; };
D.grab = function (i0, i1, fps = 30, q = 0.92) {
  if (R.domElement.width !== D._gw || R.domElement.height !== D._gh) HOST.setOut(D._gw, D._gh);
  const out = []; for (let i = i0; i < i1; i++) { const t = i / fps; HOST.setTime && HOST.setTime(t); D.draw(t); out.push(R.domElement.toDataURL('image/jpeg', q).slice(23)); } return out;
};
D.grabEnd = function () { HOST.restore(); return 'restored'; };
D.preview = function (t, w = 540, h = 960, q = 0.88) { HOST.setOut(w, h); D.draw(t); const url = R.domElement.toDataURL('image/jpeg', q); HOST.restore(); return url; };
return { installed: D.version };

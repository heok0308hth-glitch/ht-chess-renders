// Episode planner: analysis.json + episode.json -> spec.json
// Auto: move classification (engine), highlight timeline on a 120 BPM grid, calm camera plan, overlay texts.
// usage: node plan.mjs analysis.json episode.json spec.json
import fs from 'fs';
import { Chess } from 'chess.js';
const [, , aFile, eFile, outFile = 'spec.json'] = process.argv;
const A = JSON.parse(fs.readFileSync(aFile)); const EP = JSON.parse(fs.readFileSync(eFile));
const VAL = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 }; const PNAME = { p: 'PAWN', n: 'KNIGHT', b: 'BISHOP', r: 'ROOK', q: 'QUEEN', k: 'KING' };
const q4 = x => Math.round(x * 4) / 4, q2 = x => Math.ceil(x * 2 - 1e-6) / 2, q8 = x => Math.round(x * 8) / 8; // 16th-note grid = 0.125 s
const sqXZ = sq => [('abcdefgh'.indexOf(sq[0])) - 3.5, 3.5 - (+sq[1] - 1)];
const Ex = cp => 1 / (1 + Math.exp(-0.00368208 * cp));
// static exchange evaluation: material the side `side` nets by starting captures on `sq` (x-rays included via board updates)
const SV = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 100 };
const vCapOf = p => p.captured ? SV[p.captured] : 0;
function see(fen, sq, side) {
  const c = new Chess(fen); const gains = []; let tgt = c.get(sq); if (!tgt) return 0; let target = SV[tgt.type]; let s = side;
  for (let d = 0; d < 32; d++) {
    const atk = c.attackers(sq, s).map(a => ({ sq: a, p: c.get(a) })).sort((a, b) => SV[a.p.type] - SV[b.p.type]);
    if (!atk.length) break; const a = atk[0]; gains.push(target - (d ? gains[d - 1] : 0)); target = SV[a.p.type];
    c.remove(a.sq); c.remove(sq); c.put(a.p, sq); s = s === 'w' ? 'b' : 'w';
  }
  for (let d = gains.length - 1; d > 0; d--) gains[d - 1] = -Math.max(-gains[d - 1], gains[d]);
  return gains.length ? gains[0] : 0;
}

// ---------------- 1. piece tracking
const pieces = [], at = {};
for (const r of [1, 2, 7, 8]) for (const f of 'abcdefgh') { const sq = f + r; const type = r === 1 || r === 8 ? 'rnbqkbnr'['abcdefgh'.indexOf(f)] : 'p'; const color = r <= 2 ? 'w' : 'b'; const id = color + type.toUpperCase() + sq; pieces.push({ id, type, color, sq }); at[sq] = id; }
const kingSq = { w: 'e1', b: 'e8' };
const plies = A.plies.map(m => {
  const moves = [{ id: at[m.from], from: m.from, to: m.to }]; let capture = null;
  if (m.captured) { const csq = m.flags.includes('e') ? m.to[0] + m.from[1] : m.to; capture = at[csq]; delete at[csq]; }
  at[m.to] = at[m.from]; delete at[m.from]; if (m.piece === 'k') kingSq[m.color] = m.to;
  if (m.flags.includes('k') || m.flags.includes('q')) { const r = m.from[1]; const [rf, rt] = m.flags.includes('k') ? ['h' + r, 'f' + r] : ['a' + r, 'd' + r]; moves.push({ id: at[rf], from: rf, to: rt }); at[rt] = at[rf]; delete at[rf]; }
  let spawn = null, vanish = null;
  if (m.promotion) { const nid = `${m.color}${m.promotion.toUpperCase()}promo${m.ply}`; pieces.push({ id: nid, type: m.promotion, color: m.color, sq: null }); vanish = at[m.to]; spawn = { id: nid, sq: m.to }; at[m.to] = nid; }
  const opp = m.color === 'w' ? 'b' : 'w';
  return { ...m, moves, capture, spawn, vanish, checkSq: m.check ? kingSq[opp] : null };
});

// ---------------- 2. classification (expected-points model + sacrifice detection)
const fmtEval = (cp, mate) => mate !== null && mate !== undefined ? (mate === 0 ? '#' : (mate > 0 ? 'M' : '-M') + Math.abs(mate)) : ((cp >= 0 ? '+' : '') + (cp / 100).toFixed(1));
for (const p of plies) {
  const s = p.color === 'w' ? 1 : -1; const loss = Ex(s * p.cpBefore) - Ex(s * p.cp);
  const opp = p.color === 'w' ? 'b' : 'w'; const seeOpp = p.oppCanTake.length ? see(p.fenAfter, p.to, opp) : 0;
  const net = vCapOf(p) - seeOpp; // material the mover nets after the exchange on the destination square
  const sac = net <= -1 && p.piece !== 'p' && seeOpp >= 2;
  const mateFor = p.mate !== null && s * p.mate > 0; const allowsMate = p.mate !== null && s * p.mate < 0 && !(p.mateBefore !== null && s * p.mateBefore < 0);
  let cls = 'none', note = '';
  if (p.checkmate) { cls = 'mate'; note = 'NO ESCAPE'; }
  else if (sac && loss < 0.03 && ((p.piece === 'q' && seeOpp >= 5) || (mateFor && net <= -3))) { cls = 'brilliant'; note = `${PNAME[p.piece]} SACRIFICE`; }
  else if (sac && loss < 0.04) { cls = 'great'; note = p.piece === 'r' && net >= -2 ? 'EXCHANGE SACRIFICE' : `${PNAME[p.piece]} SACRIFICE`; }
  else if ((loss >= 0.2 || allowsMate) && p.ply > 4) cls = 'blunder';
  else if (loss >= 0.1 && p.ply > 4) cls = 'mistake';
  else if (loss >= 0.05 && p.ply > 6) cls = 'inaccuracy';
  else if (p.nLegal === 1) { cls = 'forced'; note = 'ONLY MOVE'; }
  else if (p.check) { cls = 'check'; note = p.captured ? 'TAKES WITH CHECK' : ''; }
  if (['blunder', 'mistake'].includes(cls)) note = (p.mate !== null && s * p.mate < 0) ? `ALLOWS MATE IN ${Math.abs(p.mate)}` : (p.bestSan ? `BEST WAS ${p.color === 'b' ? '…' : ''}${p.bestSan}` : '');
  if (cls === 'inaccuracy') note = `${fmtEval(p.cpBefore, p.mateBefore)} → ${fmtEval(p.cp, p.mate)}`;
  p.cls = cls; p.note = note; p.loss = +loss.toFixed(3);
  p.best = ['blunder', 'mistake'].includes(cls) && p.bestBefore ? [p.bestBefore.slice(0, 2), p.bestBefore.slice(2, 4)] : null;
  const ov = (EP.ann || {})[p.ply]; if (ov) Object.assign(p, ov);
  p.sym = { brilliant: '!!', great: '!', blunder: '??', mistake: '?', inaccuracy: '?!' }[p.cls] || '';
  p.eval = p.mate !== null ? (p.mate === 0 ? (s > 0 ? 100 : -100) : (p.mate > 0 ? 100 : -100)) : Math.max(-20, Math.min(20, p.cp / 100));
  p.evalLabel = fmtEval(p.cp, p.mate);
  const n = Math.ceil(p.ply / 2); p.label = p.color === 'w' ? `${n}.${p.san}` : `${n}…${p.san}`;
}
const N = plies.length;
// ---------------- 3. story beats
let climax = EP.climax || [...plies].reverse().find(p => p.cls === 'brilliant')?.ply || [...plies].reverse().find(p => p.cls === 'great')?.ply || (plies[N - 1].checkmate ? N : null) || N;
const C = plies[climax - 1];
let first3D = plies.find(p => p.ply >= 9 && p.ply < climax && ['great', 'brilliant', 'blunder'].includes(p.cls))?.ply || Math.max(1, climax - 6);
first3D = Math.min(first3D, Math.max(1, climax - 4));
if (EP.first3D) first3D = EP.first3D;
const mateAfter = plies[N - 1].checkmate ? N - climax : null;
const sideTo = C.color === 'w' ? 'WHITE' : 'BLACK';
const mateBefore = C.mateBefore !== null && (C.color === 'w' ? C.mateBefore > 0 : C.mateBefore < 0) ? Math.abs(C.mateBefore) : null;
const hookLines = EP.hook?.lines || (C.cls === 'brilliant' ? ['HE GAVE UP', `HIS ${PNAME[C.piece]}`, mateAfter !== null ? `...AND MATED IN ${Math.floor(mateAfter / 2) + 1}.` : '...AND WON.'] : ['ONE MOVE', 'ENDED IT', `${Math.ceil(N / 2)} MOVES. WATCH.`]);

// ---------------- 4. timeline (120 BPM, 16th grid) with a pacing budget
// Readability first: FF 0.35 s/move, 3D moves 0.75 s, annotated moves 1.5 s; long tails become a 1.2 s time-lapse.
const isCard = p => ['great', 'brilliant', 'blunder', 'mistake', 'inaccuracy', 'check'].includes(p.cls);
const usePuzzle = EP.puzzle !== false && (C.cls === 'brilliant' || C.cls === 'great' || mateBefore);
const PACE0 = { ff: 0.375, ffMax: 18, holdI: 0.6, holdM: 0.9, normal: 0.75, card: 1.5, tailEach: 1.5, tailKeep: 6, tailLast: 0.625, jump: 1.2, endHold: 3.0, ...(EP.pace || {}) };
const mateP = plies[N - 1].checkmate ? plies[N - 1] : null;
function layout(P) {
  for (const p of plies) { p.t = -1; p.d = 0.2; p.card = 0; }
  const ss = EP.startState !== undefined ? EP.startState : Math.max(0, first3D - 1 - P.ffMax);
  let t = 2.0; const ffPlies = plies.filter(p => p.ply > ss && p.ply < first3D);
  for (const p of ffPlies) { t = q8(t + P.ff); p.t = t; p.d = Math.min(0.3, P.ff * 0.8); if (p.cls === 'inaccuracy') t += P.holdI; if (['mistake', 'blunder', 'great', 'brilliant'].includes(p.cls)) t += P.holdM; }
  const ffEnd = ffPlies.length ? q2(t + 0.5) : 2.0;
  let t3 = ffEnd + (ffPlies.length ? 1.0 : 0.25); const mid = plies.filter(p => p.ply >= first3D && p.ply < climax);
  for (const p of mid) { p.t = q2(t3); p.d = isCard(p) ? 0.45 : 0.4; t3 = p.t + (isCard(p) ? P.card : P.normal); if (isCard(p) && p.cls !== 'inaccuracy') p.card = 1; }
  const pz = usePuzzle ? { t0: q2(t3 + 0.25) } : null;
  if (pz) { pz.t1 = pz.t0 + 4; pz.count = [pz.t0 + 1, pz.t0 + 2, pz.t0 + 3]; pz.line1 = `${sideTo} TO MOVE`; pz.line2 = mateBefore ? `MATE IN ${mateBefore}` : 'FIND THE WIN'; }
  const drop = pz ? pz.t1 : q2(t3 + 0.5);
  C.t = drop + 1.0; C.d = 1.0; C.card = 1; if (!C.arrow) C.arrow = [C.from, C.to];
  let tl = C.t; const tail = plies.filter(p => p.ply > climax); let ff2 = null;
  if (tail.length <= 4) { for (const p of tail) { p.t = tl + P.tailEach; p.d = p.checkmate ? 0.55 : 0.45; tl = p.t; p.card = 1; if (p.checkmate) p.arrow = [p.from, p.to]; } }
  else {
    const head = tail.slice(0, 2), rest = tail.slice(2); for (const p of head) { p.t = tl + P.tailEach; p.d = 0.45; tl = p.t; p.card = 1; }
    const keep = rest.slice(-P.tailKeep), skip = rest.slice(0, rest.length - keep.length);
    const f0 = q2(tl + 1.0); let tt = f0 + 0.9;
    if (skip.length) { const st = P.jump / skip.length; skip.forEach((p, i) => { p.t = +(tt + (i + 1) * st).toFixed(3); p.d = Math.min(0.3, st * 2); }); tt += P.jump + 0.4; }
    for (const p of keep) { tt = q8(tt + P.tailLast); p.t = tt; p.d = 0.35; }
    const lastP = rest[rest.length - 1]; lastP.card = 1; if (lastP.checkmate) { lastP.t = q2(tt + 0.6); lastP.d = 0.35; }
    tl = lastP.t; ff2 = { t0: f0, t1: tl, label: `MOVES ${Math.ceil(rest[0].ply / 2)}–${Math.ceil(lastP.ply / 2)}` };
  }
  const ecT0 = q2(tl + (mateP ? 2.2 : 1.5)); const rw1 = { t0: ecT0 + P.endHold, t1: ecT0 + P.endHold + 0.8 };
  return { startState: ss, ffPlies, ffEnd, mid, pz, drop, tail, ff2, lastT: tl, ecT0, rw1, duration: rw1.t1 };
}
const PACE = { ...PACE0 }; let L = layout(PACE);
const squeeze = [['tailKeep', 4], ['ffMax', 12], ['normal', 0.625], ['card', 1.25], ['ffMax', 8], ['tailKeep', 2], ['card', 1.125], ['tailEach', 1.25], ['endHold', 2.5], ['ffMax', 4]]; // never faster than ff 0.375 / card 1.125
for (const [k, v] of squeeze) { if (L.duration <= (EP.maxDur || 40)) break; if (EP.pace && k in EP.pace) continue; PACE[k] = v; L = layout(PACE); }
const { startState, ffPlies, ffEnd, mid, pz, drop, tail, ff2, lastT, ecT0, rw1, duration } = L;

// ---------------- 5. calm camera plan
const POV = EP.pov || ((A.result || '').startsWith('0-1') ? 'b' : 'w'); const YB = POV === 'b' ? 180 : 0, ZS = POV === 'b' ? -1 : 1;
const TOP = (tt, size = 8.6, cut = false) => ({ t: +tt.toFixed(3), tgt: [0, 0.35, 0.38 * ZS], yaw: YB, pitch: 89.5, fov: 22, size, cut });
const K = (tt, tgt, yaw, pitch, fov, size, cut = false) => ({ t: +tt.toFixed(3), tgt: tgt.map(v => +v.toFixed(3)), yaw: +yaw.toFixed(2), pitch, fov, size: +size.toFixed(3), cut });
function frame(sqs, opts = {}) {
  const pts = sqs.filter(Boolean).map(sqXZ); const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length, cz = pts.reduce((s, p) => s + p[1], 0) / pts.length;
  const r = Math.max(...pts.map(p => Math.hypot(p[0] - cx, p[1] - cz)));
  return { tgt: [cx, 0.5, cz - 0.05 * ZS], yaw: opts.yaw ?? (YB + Math.max(-26, Math.min(26, cx * 5 * ZS))), pitch: opts.pitch ?? 44, fov: 34, size: Math.max(3.0, Math.min(5.0, 2.8 + r * 0.8)) };
}
function heroYaw(from, to, lim = 60) { const [x0, z0] = sqXZ(from), [x1, z1] = sqXZ(to); let dx = x1 - x0, dz = z1 - z0; const c1 = [dz, -dx], c2 = [-dz, dx]; const p = (c1[1] * ZS >= c2[1] * ZS) ? c1 : c2; let y = Math.atan2(p[0], p[1]) * 180 / Math.PI; if (!isFinite(y) || (dx === 0 && dz === 0)) y = YB; let d = ((y - YB + 540) % 360) - 180; return YB + Math.max(-lim, Math.min(lim, d)); }
const cam = [];
const hookF = frame([C.from]); const hy = heroYaw(C.from, C.to, 70);
cam.push(K(0, [hookF.tgt[0], 0.5, hookF.tgt[2]], hy, 18, 30, 2.0), K(1.3, hookF.tgt, hy, 20, 32, 2.6), K(1.45, hookF.tgt, hy, 20, 32, 2.6));
cam.push(TOP(2.05, 8.9)); if (ffPlies.length) cam.push(TOP(ffEnd, 8.6));
// group mid + tail plies into shots
const shotPlies = [...mid, C, ...tail.filter(p => !ff2 || p.t < ff2.t0)]; const shots = [];
for (const p of shotPlies) {
  const sqs = [p.from, p.to, p.checkSq]; const last = shots[shots.length - 1];
  if (p.ply === climax || (last && last.climax) || !last) { shots.push({ plies: [p], sqs: [...sqs], climax: p.ply === climax }); continue; }
  const f = frame([...last.sqs, ...sqs]); const dur = p.t - last.plies[0].t;
  if (f.size <= 4.6 && dur < 2.6 && !(p.cls === 'mate')) { last.plies.push(p); last.sqs.push(...sqs); } else shots.push({ plies: [p], sqs: [...sqs] });
}
let prevKey = cam[cam.length - 1]; let first = true;
for (let i = 0; i < shots.length; i++) {
  const sh = shots[i], p0 = sh.plies[0], pl = sh.plies[sh.plies.length - 1]; const nextStart = shots[i + 1] ? shots[i + 1].plies[0].t - shots[i + 1].plies[0].d - 0.5 : Infinity;
  if (sh.climax) {
    const y0 = heroYaw(C.from, C.to, 55); const f0 = frame([C.from], { yaw: y0, pitch: 18 }); const f1 = frame([C.to, C.checkSq], { yaw: YB + Math.max(-40, Math.min(40, (y0 - YB) * 0.6)), pitch: 22 });
    cam.push(K(drop, f0.tgt, y0, 18, 30, 2.1, true)); cam.push(K(C.t, f1.tgt, f1.yaw, 22, 32, Math.min(f1.size, 3.0))); cam.push(K(Math.min(C.t + 0.9, nextStart), f1.tgt, f1.yaw, 24, 32, Math.min(f1.size, 3.0) * 0.95));
    prevKey = cam[cam.length - 1]; continue;
  }
  const f = frame(sh.sqs); let ts = q4(p0.t - p0.d - 0.35); const te = Math.min(pl.t + (pl.checkmate ? 0.4 : 0.6), nextStart);
  if (first) { cam.push(K(ffEnd + 0.9, f.tgt, f.yaw, f.pitch, f.fov, f.size * 1.04)); first = false; }
  else {
    const dy = Math.abs(f.yaw - prevKey.yaw), dd = Math.hypot(f.tgt[0] - prevKey.tgt[0], f.tgt[2] - prevKey.tgt[2]);
    const smooth = dy <= 14 && dd <= 2.2 && prevKey.pitch < 80;
    if (smooth) cam.push(K(Math.max(ts, prevKey.t + 0.5), f.tgt, f.yaw, f.pitch, f.fov, f.size * 1.03));
    else cam.push(K(Math.max(ts, prevKey.t + 0.01), f.tgt, f.yaw, f.pitch, f.fov, f.size * 1.03, prevKey.pitch < 80));
  }
  cam.push(K(Math.max(te, cam[cam.length - 1].t + 0.3), f.tgt, f.yaw, f.pitch, f.fov, f.size * 0.95));
  if (pl.checkmate) { const kf = frame([pl.checkSq], { yaw: YB + (f.yaw - YB) * 0.7, pitch: 32 }); cam.push(K(pl.t + 0.6, kf.tgt, kf.yaw, 32, 32, 2.5)); cam.push(K(ecT0 - 0.7, kf.tgt, kf.yaw, 30, 32, 2.35)); }
  prevKey = cam[cam.length - 1];
  if (i < shots.length - 1 && shots[i + 1].climax && pz) { cam.push(K(pz.t0, prevKey.tgt, prevKey.yaw, prevKey.pitch, prevKey.fov, prevKey.size)); cam.push(TOP(pz.t0 + 0.85, 8.9)); cam.push(TOP(pz.t1 - 0.02, 8.5)); prevKey = cam[cam.length - 1]; }
}
if (ff2) { const pk = cam[cam.length - 1]; cam.push(K(ff2.t0, pk.tgt, pk.yaw, pk.pitch, pk.fov, pk.size)); cam.push(TOP(ff2.t0 + 0.85, 8.9)); cam.push(TOP(ecT0 - 0.02, 8.6)); }
cam.sort((a, b) => a.t - b.t);
cam.push(TOP(ecT0 + 0.25, 8.9)); cam.push(TOP(rw1.t0, 8.6)); cam.push(K(rw1.t1, [hookF.tgt[0], 0.5, hookF.tgt[2]], hy, 18, 30, 2.0));
for (let i = 1; i < cam.length; i++) if (cam[i].t <= cam[i - 1].t) cam[i].t = +(cam[i - 1].t + 0.02).toFixed(3);
const mode = [[0, 0], [1.45, 0], [2.0, 1]];
if (ffPlies.length) mode.push([ffEnd, 1], [ffEnd + 0.85, 0]); else mode.push([2.1, 1], [2.9, 0]);
if (pz) mode.push([pz.t0, 0], [pz.t0 + 0.85, 1], [pz.t1 - 0.05, 1], [pz.t1 + 0.15, 0]);
if (ff2) mode.push([ff2.t0, 0], [ff2.t0 + 0.85, 1], [rw1.t0, 1], [rw1.t1, 0]); else mode.push([ecT0 - 0.5, 0], [ecT0 + 0.3, 1], [rw1.t0, 1], [rw1.t1, 0]);

// ---------------- 6. spec
const res = (A.result || '*').replace('-', '–'); const W = A.headers || {};
const spec = {
  v: 2, duration, bpm: 120, pov: POV,
  meta: { title: EP.title || `${W.White || 'WHITE'} vs ${W.Black || 'BLACK'}`.toUpperCase(), sub: EP.sub || `${W.Site || ''} ${W.Date ? W.Date.slice(0, 4) : ''}`.trim().toUpperCase(), result: res === '1/2–1/2' ? '½–½' : res, moves: Math.ceil(N / 2), cta: EP.cta || (C.cls === 'brilliant' ? `WOULD YOU TAKE THE ${PNAME[C.piece]}?` : 'WOULD YOU HAVE SEEN IT?'), credit: EP.credit || '' },
  pieces, plies: plies.map(p => ({ ply: p.ply, spawn: p.spawn, vanish: p.vanish, san: p.san, label: p.label, color: p.color, moves: p.moves, capture: p.capture, check: p.check, checkSq: p.checkSq, mate: p.checkmate, eval: p.eval, evalLabel: p.evalLabel, t: p.t, d: p.d, cls: p.cls, sym: p.sym, note: p.note, card: p.card || 0, arrow: p.arrow || null, best: p.best || null })),
  eval0: A.start.cp / 100, evalLabel0: fmtEval(A.start.cp, A.start.mate), startState, climax,
  hook: { state: climax - 1, until: 1.45, piece: plies[climax - 1].moves[0].id, from: C.from, to: C.to, lines: hookLines },
  rewind: [{ t0: 1.45, t1: 2.0, toState: startState }, { t0: rw1.t0, t1: rw1.t1, fromState: N, toState: climax - 1 }],
  ff: ffPlies.length ? { t0: 2.0, t1: ffEnd, label: `MOVES ${Math.ceil((startState + 1) / 2)}–${Math.ceil((first3D - 1) / 2)}` } : null,
  ff2, puzzle: pz, mate: mateP ? { t: mateP.t, king: (() => { const losing = mateP.color === 'w' ? 'b' : 'w'; return losing === 'w' ? 'wKe1' : 'bKe8'; })(), topple: [mateP.t + 0.55, mateP.t + 1.4] } : null,
  endCard: { t0: ecT0 }, cam, mode,
  sections: { hook: [0, 1.45], ff: ffPlies.length ? [2.0, ffEnd] : null, main: [ffEnd, pz ? pz.t0 : drop], puzzle: pz ? [pz.t0, pz.t1] : null, drop: [drop, mateP ? mateP.t : lastT + 0.5], end: [ecT0, rw1.t0], endRewind: [rw1.t0, rw1.t1] }
};
fs.writeFileSync(outFile, JSON.stringify(spec));
const tagged = plies.filter(p => p.cls !== 'none').map(p => `${p.label}${p.sym}(${p.cls}${p.note ? ': ' + p.note : ''})`).join('  ');
console.log(`pace ${JSON.stringify(PACE)}`);
console.log(`duration ${duration.toFixed(2)}s | climax ${C.label} | 3D from ply ${first3D} | start state ${startState}\n${tagged}`);
{ let maxV = 0, cuts = 0; for (let i = 1; i < cam.length; i++) { const a = cam[i - 1], b = cam[i]; if (b.cut) { cuts++; continue; } const dt = b.t - a.t; if (dt > 0 && a.pitch < 80 && b.pitch < 80) maxV = Math.max(maxV, Math.abs(b.yaw - a.yaw) / dt); } console.log(`camera: ${cam.length} keys, ${cuts} cuts, max yaw speed ${maxV.toFixed(1)}°/s (calm limit 35)`); }
if (duration > (EP.maxDur || 40)) console.log('WARNING: over max duration — set episode.startState / first3D or trim');

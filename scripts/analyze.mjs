// Engine analysis: PGN -> analysis.json (Stockfish 16 NNUE via npm `stockfish`, UCI over a child process)
// usage: node analyze.mjs game.pgn analysis.json [movetime_ms=1500]
import { Chess } from 'chess.js';
import { spawn } from 'child_process';
import fs from 'fs';
import path from 'path';
import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const [, , pgnFile, outFile = 'analysis.json', mtArg = '1500'] = process.argv;
const movetime = +mtArg;
const pgn = fs.readFileSync(pgnFile, 'utf8');
const g = new Chess(); g.loadPgn(pgn);
const hist = g.history({ verbose: true }); const headers = g.header();
const sfPath = path.join(path.dirname(require.resolve('stockfish/package.json')), 'src', 'stockfish-nnue-16.js');
const sf = spawn('node', [sfPath]);
let buf = [], waiter = null, part = '';
sf.stdout.on('data', d => { part += d.toString(); const ls = part.split('\n'); part = ls.pop(); for (const l of ls) { buf.push(l); if (waiter && waiter.re.test(l)) { const w = waiter; waiter = null; w.res(buf); buf = []; } } });
const send = c => sf.stdin.write(c + '\n');
const until = re => new Promise(res => { waiter = { re, res }; });
send('uci'); await until(/uciok/); send('setoption name Threads value 2'); send('isready'); await until(/readyok/);
async function evalFen(fen) {
  send('ucinewgame'); send('position fen ' + fen); send('go movetime ' + movetime); const lines = await until(/^bestmove/);
  let sc = null; for (const l of lines) { const m = l.match(/score (cp|mate) (-?\d+)/); if (m) sc = m; }
  const best = lines[lines.length - 1].split(' ')[1]; const stm = fen.split(' ')[1];
  let cp = 0, mate = null; if (sc) { if (sc[1] === 'cp') cp = +sc[2]; else { mate = +sc[2]; cp = mate > 0 ? 10000 - mate : -10000 - mate; } }
  if (stm === 'b') { cp = -cp; if (mate !== null) mate = -mate; }
  return { cp, mate, best: best === '(none)' ? null : best };
}
const b = new Chess(); const plies = [];
let prev = await evalFen(b.fen());
const start = { fen: b.fen(), ...prev };
for (let i = 0; i < hist.length; i++) {
  const m = hist[i]; const fenBefore = b.fen(); const nLegal = b.moves().length;
  let bestSan = null; if (prev.best) { const t = new Chess(fenBefore); try { bestSan = t.move({ from: prev.best.slice(0, 2), to: prev.best.slice(2, 4), promotion: prev.best[4] || 'q' }).san; } catch (e) { } }
  b.move(m.san);
  const after = b.isCheckmate() ? { cp: m.color === 'w' ? 10000 : -10000, mate: 0, best: null } : (b.isDraw() || b.isStalemate()) ? { cp: 0, mate: null, best: null } : await evalFen(b.fen());
  const oppCanTake = b.moves({ verbose: true }).filter(x => x.to === m.to && x.flags.includes('c')).map(x => x.piece);
  plies.push({ ply: i + 1, san: m.san, color: m.color, piece: m.piece, from: m.from, to: m.to, captured: m.captured || null, flags: m.flags, promotion: m.promotion || null,
    fenBefore, fenAfter: b.fen(), check: b.inCheck(), checkmate: b.isCheckmate(), nLegal, bestBefore: prev.best, bestSan, cpBefore: prev.cp, mateBefore: prev.mate, cp: after.cp, mate: after.mate, oppCanTake });
  process.stdout.write(`${i + 1} ${m.san} ${after.mate !== null ? '#' + after.mate : (after.cp / 100).toFixed(2)}\n`);
  prev = after;
}
fs.writeFileSync(outFile, JSON.stringify({ headers, start, plies, result: headers.Result || g.header().Result || '*' }, null, 1));
sf.kill(); process.exit(0);

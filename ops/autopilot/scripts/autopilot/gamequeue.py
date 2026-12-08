"""HT QUEUE — the game warehouse. Verifying a PGN takes two web lookups; doing it on light days
(the daily dispatcher verifies 1–2 games ahead) keeps the weekly batch pure rendering.

verify compares two PGNs move by move with python-chess: same legal mainline → PASS; different move
order that reaches the same final position at the same length → PASS (transposition, noted);
anything else → FAIL with the first ply where they split."""
import difflib
import logging
import io
import re
import unicodedata

from . import util

logging.getLogger("chess.pgn").setLevel(logging.CRITICAL)


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s).split()


STOP = {"vs", "the", "game", "and", "world", "ch", "wijk", "aan", "zee", "candidates", "championship", "chinese", "league",
        "double", "bishop", "sacrifice", "king", "hunt", "walk", "gold", "coins", "windmill", "immortal"}
YEAR = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")


def sig(name):
    toks = [t for t in norm(name) if len(t) >= 3 and not t.isdigit()]
    return {t for t in toks if t not in STOP}, set(YEAR.findall(name)), " ".join(norm(name))


def same_game(a, b):
    """Strict match: different years never match; same year needs shared names; no year needs most names shared
    (or one title fully inside the other, e.g. 'Immortal Game' ⊂ 'Immortal Game (Anderssen–Kieseritzky, London 1851)')."""
    ta, ya, fa = sig(a)
    tb, yb, fb = sig(b)
    if ya and yb and not (ya & yb):
        return 0.0
    j = len(ta & tb) / max(1, len(ta | tb))
    if ya & yb:
        return j if j >= 0.25 else 0.0
    short, long_ = sorted([fa, fb], key=len)
    if short and short in long_:
        return 0.9
    return j if j >= 0.5 else 0.0


def find(led, name):
    best, score = None, 0.0
    for g in led["queue"]:
        r = max(same_game(name, g["game"]), same_game(name, g.get("cache_name", "")) if g.get("cache_name") else 0)
        if r > score:
            best, score = g, r
    return best


def import_list(led, text):
    """Lines like '5 Em. Lasker vs Bauer, Amsterdam 1889 (double bishop sacrifice)' or '1 Immortal Game (EP03 완료)'."""
    added = 0
    for line in text.splitlines():
        m = re.match(r"\s*(\d+)[.)]?\s+(.+?)\s*$", line)
        if not m:
            continue
        n, rest = int(m.group(1)), m.group(2)
        done = re.search(r"\((EP\d+)\s*완료\)", rest)
        name = re.sub(r"\s*\(EP\d+\s*완료\)", "", rest).strip()
        g = find(led, name)
        if not g:
            g = {"n": n, "game": name, "status": "todo"}
            led["queue"].append(g); added += 1
        if done:
            g["status"], g["ep"] = "used", done.group(1)
    led["queue"].sort(key=lambda g: g["n"])
    return added


def import_cache(led, text):
    """Drive 'HT CHESS PGN cache.md' lines: name | sources | SAN [| notes]."""
    hit = 0
    for line in text.splitlines():
        if line.startswith("#") or line.count("|") < 2:
            continue
        parts = [p.strip() for p in line.split("|")]
        name, srcs, san = parts[0], parts[1], parts[2]
        notes = " | ".join(parts[3:])
        g = find(led, name) or find(led, re.sub(r"\(.*?\)", "", name))
        if not g:
            g = {"n": max([x["n"] for x in led["queue"]] + [0]) + 1, "game": name, "status": "verified"}
            led["queue"].append(g)
        g.update({"pgn": san.replace("\\#", "#"), "sources": [s.strip() for s in srcs.split(",")][:2], "cache_name": name})
        if notes:
            g["notes"] = notes
        if g.get("status") != "used":
            g["status"] = "verified"
        hit += 1
    return hit


def mainline(pgn_text):
    import chess.pgn
    g = chess.pgn.read_game(io.StringIO(pgn_text if "[" in pgn_text or "." in pgn_text else pgn_text))
    if g is None:
        raise ValueError("unreadable PGN")
    if g.errors:
        raise ValueError(f"illegal or unparsable move: {g.errors[0]}")
    b = g.board()
    sans = []
    for mv in g.mainline_moves():
        sans.append(b.san(mv)); b.push(mv)
    return sans, b, g.headers.get("Result", "*")


def verify(text_a, text_b):
    sa, ba, ra = mainline(text_a)
    sb, bb, rb = mainline(text_b)
    if sa == sb:
        return {"ok": True, "plies": len(sa), "san": san_line(sa), "note": ""}
    same_end = ba.board_fen() == bb.board_fen() and len(sa) == len(sb)
    if same_end:
        return {"ok": True, "plies": len(sa), "san": san_line(sa), "note": "transposition: same final position"}
    k = next((i for i, (x, y) in enumerate(zip(sa, sb)) if x != y), min(len(sa), len(sb)))
    mv = f"{k // 2 + 1}{'.' if k % 2 == 0 else '...'}"
    return {"ok": False, "plies": (len(sa), len(sb)),
            "split": f"ply {k + 1} ({mv}): {sa[k] if k < len(sa) else 'end'} vs {sb[k] if k < len(sb) else 'end'}"}


def san_line(sans):
    out = []
    for i, s in enumerate(sans):
        out.append(f"{i // 2 + 1}. {s}" if i % 2 == 0 else s)
    return " ".join(out)


def nxt(led, n=7, need_pgn=False):
    rows = [g for g in led["queue"] if g.get("status") in ("todo", "verified")]
    if need_pgn:
        rows = [g for g in rows if g.get("status") == "todo"]
    return rows[:n]


def cache_lines(led):
    out = ["# HT CHESS PGN cache — 두 출처로 검증된 기보만", "# 형식: 경기명 | 출처1, 출처2 | SAN 한 줄 | 메모",
           "# 이 파일에 있는 경기는 웹 검색 없이 바로 쓴다. 갱신은 ap.py queue cache 출력으로 새 파일 생성 후 이전 파일 휴지통.", ""]
    for g in led["queue"]:
        if g.get("pgn"):
            line = f"{g.get('cache_name') or g['game']} | {', '.join(g.get('sources', []))} | {g['pgn']}"
            if g.get("notes"):
                line += f" | {g['notes']}"
            out.append(line)
    return "\n".join(out)

#!/usr/bin/env python3
"""HT AUTOPILOT — gate · ledger · dispatch · relay · pulse · queue (one CLI, stdlib + numpy/PIL/python-chess).

  ap.py doctor
  ap.py ledger show [EP] | board | free [N] | can EP STATE | config [k=v …]
  ap.py ledger add EP --date YYYY-MM-DD --file NAME.mp4 [--game G] [--exp var=value] [--hook H] [--cta C]
  ap.py ledger set EP STATE [--id k=v …] [--note N] [--score N] [--warn-ok] [--block WHY | --unblock] [--force]
  ap.py ledger meta EP meta.json            # title, description, tags, categoryId[, keyword]
  ap.py ledger publish EP --via vidiq|windsor --video ID [--scheduled]
  ap.py gate FILE.mp4 [--ep EP] [--kind chess|general] [--meta meta.json] [--spec spec.json] [--no-ocr] [--record]
  ap.py dispatch [--json] [--apply-moves]
  ap.py relay push FILE… | relay clean      # keeps every file an unpublished episode still needs
  ap.py pulse ingest FILE [--src windsor|vidiq|scope] | report | judge [--close] | arm DATE | next
  ap.py queue import LIST.txt | cache CACHE.md | next [--n 7] [--need-pgn] | verify NAME A.pgn B.pgn --src URL1,URL2
            | use NAME EP | cache-out
Every write goes through the ledger on the relay repo's main branch (AP_NOGIT=1 = local only)."""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from autopilot import dispatch as D        # noqa: E402
from autopilot import gamequeue as Q       # noqa: E402
from autopilot import gate as G            # noqa: E402
from autopilot import ledger as L          # noqa: E402
from autopilot import pulse as P           # noqa: E402
from autopilot import util                 # noqa: E402


def kv(pairs):
    out = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        out[k.strip()] = v.strip()
    return out


# ---------------- doctor ----------------
def c_doctor(a):
    ok = True
    for tool in ("ffmpeg", "ffprobe", "tesseract", "git"):
        found = shutil.which(tool)
        print(f"{tool:10} {'ok' if found else 'MISSING'}")
        ok &= bool(found) or tool == "tesseract"
    for mod in ("numpy", "PIL", "chess"):
        try:
            __import__(mod); print(f"{mod:10} ok")
        except ImportError:
            print(f"{mod:10} MISSING → pip install --break-system-packages {'pillow' if mod == 'PIL' else 'python-chess' if mod == 'chess' else mod}")
            ok = False
    print(f"repo       {L.REPO} {'(git)' if not L.nogit() else '(local only)'}")
    led = L.read()
    n = len(led["episodes"])
    print(f"ledger     {n} episodes · {len(led['queue'])} games queued · approval={led['config']['approval']}")
    for s in ("chess-shorts", "ht-scope", "ht-control-room"):
        print(f"skill      {s:16} {'ok' if util.skill_dir(s) else 'not found'}")
    sys.exit(0 if ok else 1)


# ---------------- ledger ----------------
def c_ledger(a):
    op = a.op
    if op == "show":
        led = L.read()
        obj = led["episodes"].get(a.args[0]) if a.args else {k: {"state": e.get("state"), "date": e.get("publish_date"),
                                                                    "video": e.get("ids", {}).get("video"), "gate": (e.get("gate") or {}).get("verdict")}
                                                                for k, e in sorted(led["episodes"].items())}
        print(json.dumps(obj, ensure_ascii=False, indent=1)); return
    if op == "board":
        print(L.board_lines(L.read())); return
    if op == "free":
        print(" ".join(L.free_days(L.read(), int(a.args[0]) if a.args else 7))); return
    if op == "can":
        ok, why = L.can(L.read(), a.args[0], a.args[1])
        print("yes" if ok else f"no: {why}"); sys.exit(0 if ok else 1)
    if op == "config":
        def f(led):
            for k, v in kv(a.args).items():
                cur = led["config"]
                *path, last = k.split(".")
                for p in path:
                    cur = cur.setdefault(p, {})
                cur[last] = int(v) if v.isdigit() else v
            return led["config"]
        print(json.dumps(L.mutate(f, "config " + " ".join(a.args)) if a.args else L.read()["config"], ensure_ascii=False, indent=1)); return
    key = a.args[0]
    if op == "add":
        def f(led):
            if key in led["episodes"]:
                raise SystemExit(f"{key} exists")
            day = a.date
            if day in L.taken_days(led):
                raise SystemExit(f"{day} already taken")
            e = {"ep": key, "game": a.game, "publish_date": day, "file": a.file, "ids": {},
                 "exp": kv(a.exp) or (P.arm(led, day) and {P.arm(led, day)["var"]: P.arm(led, day)["value"]}) or {}}
            if a.hook: e["hook"] = a.hook
            if a.cta: e["cta"] = a.cta
            led["episodes"][key] = e
            L.stamp(e, "built" if a.file else "queued")
            return e
        e = L.mutate(f, f"add {key}")
        print(f"{key} added · {e['publish_date']} · exp {e['exp']}"); return
    if op == "set":
        state = a.args[1] if len(a.args) > 1 else None
        def f(led):
            e = L.ep(led, key)
            e.setdefault("ids", {}).update(kv(a.id))
            if a.score: e["score"] = int(a.score)
            if a.warn_ok: e["warn_ok"] = True
            if a.block: e["blocked"] = a.block
            if a.unblock: e.pop("blocked", None)
            if a.note: e["note"] = a.note
            if state: L.advance(led, key, state, a.note or "", force=a.force)
            return e
        e = L.mutate(f, f"{key} {state or 'update'}")
        print(f"{key} → {e['state']} {e.get('ids') or ''}"); return
    if op == "meta":
        meta = util.load(a.args[1])
        def f(led):
            e = L.ep(led, key); e["meta"] = meta
            return e
        L.mutate(f, f"{key} meta"); print(f"{key} meta: “{meta.get('title')}”"); return
    if op == "publish":
        def f(led):
            ok, why = L.can(led, key, "published")
            if not ok:
                raise SystemExit(f"refused: {why}")
            e = L.ep(led, key)
            e["ids"]["video"] = a.video
            L.event(led, "publish" if a.via == "vidiq" else "upload", a.via, key, {"video": a.video})
            L.stamp(e, "scheduled" if a.scheduled else "published")
            return e
        e = L.mutate(f, f"{key} published {a.video}")
        print(f"{key} → {e['state']} · {a.video} · via {a.via}"); return
    raise SystemExit(f"unknown ledger op {op}")


# ---------------- gate ----------------
def c_gate(a):
    led = L.read() if a.ep or a.record else None
    meta = util.load(a.meta) if a.meta else (led["episodes"].get(a.ep, {}).get("meta") if led and a.ep else None)
    if meta is not None and led and a.ep:
        e = led["episodes"].get(a.ep, {})
        meta = {**meta, "ep": a.ep}
        if e.get("publish_date") and not meta.get("publishAt"):
            meta["publishAt"] = util.publish_iso_kst(e["publish_date"], led["config"]["publish_hour_kst"])
    spec = a.spec
    if not spec:
        cand = os.path.join(os.path.dirname(os.path.abspath(a.file)), "spec.json")
        spec = cand if os.path.exists(cand) else None
    cur = None
    if led and a.ep and a.ep in led["episodes"]:
        e = led["episodes"][a.ep]
        cur = {"title": (meta or {}).get("title"), "hook": e.get("hook"), "cta": e.get("cta")}
    rep = G.gate(a.file, a.kind, meta, spec, led, a.ep, cur, ocr=not a.no_ocr)
    print(G.summary(rep))
    if a.record and a.ep:
        def f(led):
            e = L.ep(led, a.ep)
            e["gate"] = {"verdict": rep["verdict"], "at": rep["at"],
                         "fails": [x["msg"] for x in rep["findings"] if x["level"] == "FAIL"][:5],
                         "warns": [x["msg"] for x in rep["findings"] if x["level"] == "WARN"][:5]}
            e.pop("warn_ok", None)
            if rep["verdict"] != "FAIL" and L.STATES.index(e.get("state", "queued")) < L.STATES.index("gated"):
                L.stamp(e, "gated", rep["verdict"])
            if rep["verdict"] == "PASS" and led["config"]["approval"] == "auto":
                L.stamp(e, "approved", "auto: gate PASS")
            return e
        e = L.mutate(f, f"{a.ep} gate {rep['verdict']}")
        print(f"recorded · {a.ep} → {e['state']}")
    sys.exit({"PASS": 0, "WARN": 3, "FAIL": 1}[rep["verdict"]])


# ---------------- dispatch ----------------
def c_dispatch(a):
    if a.apply_moves:
        p = L.mutate(lambda led: D.plan(led, apply_moves=True), "dispatch moves")
    else:
        p = D.plan(L.read())
    print(json.dumps(p, ensure_ascii=False, indent=1) if a.json else D.summary(p))


# ---------------- relay ----------------
def remote_url():
    r = subprocess.run(["git", "-C", L.REPO, "remote", "get-url", "origin"], capture_output=True, text=True)
    return r.stdout.strip() or "https://github.com/heok0308hth-glitch/ht-chess-renders"


def needed_files(led):
    """Relay files still waiting for an import: unpublished episodes from built to drafted."""
    keep = set()
    for e in led["episodes"].values():
        if e.get("file") and not e.get("ids", {}).get("video") and e.get("state") in L.STATES[2:8] and not e.get("blocked"):
            keep.add(e["file"])
    return keep


def relay_commit(new_files, keep_names, msg):
    """Rebuild the relay branch as ONE orphan commit = RELAY.md + new files + still-needed old files.
    Old files are fetched from the current relay branch, so a session without local MP4s can still clean."""
    tmp = tempfile.mkdtemp(prefix="relay_")
    old = tempfile.mkdtemp(prefix="relay_old_")
    try:
        g = lambda d, *x: subprocess.run(["git", "-C", d, *x], capture_output=True, text=True, check=True)
        new_names = {os.path.basename(p) for p in new_files}
        carry = sorted(set(keep_names) - new_names)
        if carry:
            r = subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "relay", "--single-branch", remote_url(), old],
                               capture_output=True, text=True)
            if r.returncode:
                print(f"warn: relay branch not readable ({r.stderr.strip()[-120:]}) — nothing carried over")
                carry = []
        g(tmp, "init", "-q"); g(tmp, "checkout", "-q", "--orphan", "relay")
        with open(os.path.join(tmp, "RELAY.md"), "w") as f:
            f.write("# relay\nTemporary MP4 hand-off for vidIQ/Windsor imports. Rebuilt and cleaned by HT AUTOPILOT.\n")
        kept = []
        for name in carry:
            src = os.path.join(old, name)
            if os.path.exists(src):
                shutil.copy2(src, tmp); kept.append(name)
            else:
                print(f"warn: {name} expected on relay but missing — re-push it from Drive renders/")
        for p in new_files:
            mb = os.path.getsize(p) / 1e6
            if mb > G.RELAY_LIMIT_MB:
                raise SystemExit(f"{os.path.basename(p)} is {mb:.0f} MB > {G.RELAY_LIMIT_MB} MB")
            shutil.copy2(p, tmp)
        g(tmp, "add", "-A")
        g(tmp, "-c", "user.name=HT AUTOPILOT", "-c", "user.email=autopilot@users.noreply.github.com",
          "commit", "-q", "-m", f"{msg}\n\n{L.COAUTHOR}")
        r = subprocess.run(["git", "-C", tmp, "push", "-q", "--force", remote_url(), "HEAD:relay"], capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"relay push failed: {r.stderr.strip()[-300:]}")
        return sorted(new_names), kept
    finally:
        shutil.rmtree(tmp, ignore_errors=True); shutil.rmtree(old, ignore_errors=True)


def c_relay(a):
    led = L.read()
    base = led["config"]["relay_raw"]
    keep = needed_files(led) | set(a.keep or [])
    if a.op == "push":
        new, kept = relay_commit(a.files, keep, f"relay: +{len(a.files)} file(s)")
        for n in new:
            print(base + n)
        if kept:
            print(f"carried {len(kept)}: {', '.join(kept)}")
    elif a.op == "clean":
        _, kept = relay_commit([], keep, "relay: clean")
        print("relay cleaned" + (f" · kept {len(kept)}: {', '.join(kept)}" if kept else " · RELAY.md only"))


# ---------------- pulse ----------------
def c_pulse(a):
    if a.op == "ingest":
        obj = util.load(a.args[0])
        touched = L.mutate(lambda led: P.ingest(led, obj, a.src), f"pulse ingest {a.src}")
        print(f"ingested {len(touched)} episodes: {', '.join(touched) or '-'}")
        print(P.report(L.read()))
    elif a.op == "report":
        print(P.report(L.read()))
    elif a.op == "judge":
        led = L.read()
        v = P.judge(led)
        print(v["line"])
        if a.close and v["verdict"] in ("KEEP", "REVERT", "NO-EFFECT"):
            nv = L.mutate(lambda led: P.close_and_rotate(led, v), f"experiment {v['verdict']}")
            print(f"next experiment: {nv['var']} = {nv['value']} vs {nv['control']} ({nv['why']})" if nv else "bank exhausted — design a new variable")
    elif a.op == "arm":
        print(json.dumps(P.arm(L.read(), a.args[0]), ensure_ascii=False))
    elif a.op == "next":
        print(json.dumps(P.next_var(L.read()), ensure_ascii=False))


# ---------------- queue ----------------
def c_queue(a):
    if a.op == "import":
        text = open(a.args[0], encoding="utf8").read()
        n = L.mutate(lambda led: Q.import_list(led, text), "queue import")
        print(f"queue +{n}")
    elif a.op == "cache":
        text = open(a.args[0], encoding="utf8").read()
        n = L.mutate(lambda led: Q.import_cache(led, text), "queue cache import")
        print(f"cache matched {n}")
    elif a.op == "next":
        for g in Q.nxt(L.read(), a.n, a.need_pgn):
            print(f"{g['n']:>3} {g['status']:8} {g['game']}")
    elif a.op == "verify":
        name, fa, fb = a.args
        r = Q.verify(open(fa).read(), open(fb).read())
        if not r["ok"]:
            print(f"FAIL {name}: {r['split']}"); sys.exit(1)
        srcs = [s.strip() for s in (a.src or "").split(",") if s.strip()]
        if len(srcs) < 2:
            raise SystemExit("verify needs --src URL1,URL2 (two independent sources)")
        def f(led):
            g = Q.find(led, name)
            if not g:
                g = {"n": max([x["n"] for x in led["queue"]] + [0]) + 1, "game": name}
                led["queue"].append(g)
            g.update({"status": "verified" if g.get("status") != "used" else "used", "pgn": r["san"], "sources": srcs[:2]})
            if r["note"]: g["notes"] = r["note"]
            return g
        g = L.mutate(f, f"queue verify {name}")
        print(f"PASS {g['game']} · {r['plies']} plies {('· ' + r['note']) if r['note'] else ''}")
    elif a.op == "use":
        name, ep = a.args
        def f(led):
            g = Q.find(led, name)
            if not g: raise SystemExit(f"{name} not in queue")
            g["status"], g["ep"] = "used", ep
            return g
        g = L.mutate(f, f"queue use {name}")
        print(f"{g['game']} → {ep}")
    elif a.op == "cache-out":
        print(Q.cache_lines(L.read()))


def build():
    ap = argparse.ArgumentParser(prog="ap.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("doctor").set_defaults(f=c_doctor)
    s = sp.add_parser("ledger"); s.add_argument("op"); s.add_argument("args", nargs="*")
    s.add_argument("--date"); s.add_argument("--file"); s.add_argument("--game"); s.add_argument("--exp", nargs="*")
    s.add_argument("--hook"); s.add_argument("--cta"); s.add_argument("--id", nargs="*", action="extend"); s.add_argument("--note")
    s.add_argument("--score"); s.add_argument("--warn-ok", action="store_true"); s.add_argument("--block"); s.add_argument("--unblock", action="store_true")
    s.add_argument("--force", action="store_true"); s.add_argument("--via", choices=["vidiq", "windsor"]); s.add_argument("--video")
    s.add_argument("--scheduled", action="store_true"); s.set_defaults(f=c_ledger)
    s = sp.add_parser("gate"); s.add_argument("file"); s.add_argument("--ep"); s.add_argument("--kind", default="chess", choices=list(G.PROFILES))
    s.add_argument("--meta"); s.add_argument("--spec"); s.add_argument("--no-ocr", action="store_true"); s.add_argument("--record", action="store_true")
    s.set_defaults(f=c_gate)
    s = sp.add_parser("dispatch"); s.add_argument("--json", action="store_true"); s.add_argument("--apply-moves", action="store_true"); s.set_defaults(f=c_dispatch)
    s = sp.add_parser("relay"); s.add_argument("op", choices=["push", "clean"]); s.add_argument("files", nargs="*"); s.add_argument("--keep", nargs="*")
    s.set_defaults(f=c_relay)
    s = sp.add_parser("pulse"); s.add_argument("op", choices=["ingest", "report", "judge", "arm", "next"]); s.add_argument("args", nargs="*")
    s.add_argument("--src", default="windsor"); s.add_argument("--close", action="store_true"); s.set_defaults(f=c_pulse)
    s = sp.add_parser("queue"); s.add_argument("op", choices=["import", "cache", "next", "verify", "use", "cache-out"]); s.add_argument("args", nargs="*")
    s.add_argument("--n", type=int, default=7); s.add_argument("--need-pgn", action="store_true"); s.add_argument("--src"); s.set_defaults(f=c_queue)
    return ap


if __name__ == "__main__":
    a = build().parse_args()
    try:
        a.f(a)
    except (KeyError, ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr); sys.exit(2)

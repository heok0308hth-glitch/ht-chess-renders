"""Offline tests: ledger guards, dispatch quotas/moves, pulse ingest/judge, queue verify, skeletons.
run:  python3 tests/test_autopilot.py      (no network, no git: AP_NOGIT=1, temp ledger)"""
import json
import os
import sys
import tempfile

TMP = tempfile.mkdtemp()
os.environ.update({"AP_NOGIT": "1", "AP_REPO": TMP, "AP_NOW": "2026-12-10T08:30:00+00:00"})   # 17:30 KST Thu
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from autopilot import dispatch as D, gamequeue as Q, ledger as L, pulse as P, util  # noqa: E402

fails = 0


def ok(cond, msg):
    global fails
    print(("  ok  " if cond else "  FAIL") + " " + msg)
    fails += 0 if cond else 1


META = {"title": "T", "description": "d? #shorts #chess", "tags": ["a"] * 8, "categoryId": "20"}


def add(led, k, day, state="built", gate="PASS"):
    e = {"ep": k, "publish_date": day, "file": f"{k}.mp4", "ids": {}, "meta": dict(META, title=f"Title {k}"),
         "gate": {"verdict": gate}, "exp": {}}
    led["episodes"][k] = e
    L.stamp(e, state)
    return e


print("ledger guards")
led = L.read()
add(led, "EP07", "2026-12-14")
ok(not L.can(led, "EP07", "published")[0], "cannot publish before approval")
L.advance(led, "EP07", "gated")
ok(L.can(led, "EP07", "approved")[0], "gate PASS → approvable")
led["episodes"]["EP07"]["gate"]["verdict"] = "WARN"
ok(not L.can(led, "EP07", "approved")[0], "gate WARN needs --warn-ok")
led["episodes"]["EP07"]["warn_ok"] = True
L.advance(led, "EP07", "approved")
ok(L.can(led, "EP07", "published")[0], "approved → publishable")
led["episodes"]["EP07"]["ids"]["video"] = "abc"
ok(not L.can(led, "EP07", "published")[0], "never publish twice")
try:
    L.advance(led, "EP07", "built"); ok(False, "backwards move refused")
except ValueError:
    ok(True, "backwards move refused")

print("dispatch")
led = L.read()
for i, d in enumerate(["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]):
    add(led, f"EP{7 + i:02d}", d, "approved")
add(led, "EP12", "2026-12-11", "approved")            # slot tomorrow 09:00 — still fine (15.5 h away)
add(led, "EP13", "2026-12-10", "approved")            # slot passed this morning → must move
add(led, "EP14", "2026-12-20", "gated")               # not approved, manual mode → skipped
L.event(led, "publish", "vidiq", "EP06")              # one vidIQ publish already today (PT day 12-10)
p = D.plan(led)
ok(p["quota_left"] == {"vidiq": 2, "windsor": 1}, f"quota left {p['quota_left']}")
ok([a["ep"] for a in p["actions"]] == ["EP12", "EP13", "EP07"], f"order {[a['ep'] for a in p['actions']]} (EP13 moved into the first free day)")
ok([a["via"] for a in p["actions"]] == ["vidiq", "vidiq", "windsor"], "vidIQ first, then Windsor")
ok(any(m["ep"] == "EP13" for m in p["moves"]), "missed slot moved")
mv = next(m for m in p["moves"] if m["ep"] == "EP13")
ok(mv["to"] not in {"2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-20"}, f"moved to a free day {mv['to']}")
ok("EP14" not in [a["ep"] for a in p["actions"]] + p["deferred"], "unapproved never dispatched")
ok(p["actions"][2]["steps"][0]["args"]["params"]["publish_at"] == "2026-12-14T09:00:00+09:00", "Windsor gets 09:00 KST publish_at")
ok(p["actions"][0]["steps"][1]["args"]["destinations"][0]["categoryId"] == 20, "vidIQ draft categoryId int 20")
led["config"]["windsor_expires"] = "2026-12-10"
p2 = D.plan(led)
ok(p2["quota_left"]["windsor"] == 0 and all(a["via"] == "vidiq" for a in p2["actions"]), "after Windsor trial: vidIQ only")
ok(not any("Windsor" in st["tool"] for a in p2["actions"] for st in a["steps"]), "after Windsor trial: no Windsor steps")
led["config"].pop("windsor_expires")
led["config"]["approval"] = "auto"
led["episodes"]["EP14"]["gate"]["verdict"] = "PASS"
ok("EP14" in [a["ep"] for a in D.plan(led)["actions"]] + D.plan(led)["deferred"], "auto mode: gate PASS is approval")
os.environ["AP_NOW"] = "2026-12-11T01:30:00+00:00"   # 10:30 KST next day = still PT 12-10 → same quota day
ok(L.used_today(led, "vidiq", "publish") == 1, "quota day is Pacific (KST 10:30 next day still counts)")
os.environ["AP_NOW"] = "2026-12-11T08:30:00+00:00"   # after 17:00 KST → new PT day
ok(L.used_today(led, "vidiq", "publish") == 0, "quota resets at 17:00 KST")

print("pulse")
os.environ["AP_NOW"] = "2026-12-16T00:00:00+00:00"
led = L.read()
led["config"]["experiment"] = {"var": "hook", "value": "number-contrast", "control": "question", "since": "2026-12-01"}
vals = {"2026-12-10": 62, "2026-12-11": 50, "2026-12-12": 66, "2026-12-13": 48, "2026-12-14": 64, "2026-12-09": 51}
rows = []
for i, (d, eng) in enumerate(sorted(vals.items())):
    e = add(led, f"E{i}", d, "scheduled")
    e["ids"]["video"] = f"v{i}"
    e["exp"] = {"hook": P.arm(led, d)["value"]}
    rows.append({"video": f"v{i}", "views": 1000, "engaged_views": eng * 10, "average_view_percentage": 70})
os.environ["AP_NOW"] = "2026-12-12T06:00:00+00:00"    # only some are ~48 h old
P.ingest(led, {"data": rows}, "windsor")
have = sorted(k for k, e in led["episodes"].items() if e.get("m48"))
ok(have == ["E0", "E1"], f"m48 only for 36–80 h old videos: {have}")
os.environ["AP_NOW"] = "2026-12-16T09:00:00+00:00"
for e in led["episodes"].values():
    e["metrics"] = [dict(m, age_h=48) for m in e.get("metrics", [])] or [{"age_h": 48, "views": 1000, "engaged": vals[e["publish_date"]] * 10}]
    P.fix_m48(e)
arms = {e["publish_date"]: e["exp"]["hook"] for e in led["episodes"].values()}
ok(len(set(arms.values())) == 2, f"alternating arms {arms}")
v = P.judge(led)
ok(v["verdict"] in ("KEEP", "REVERT", "WAIT", "NO-EFFECT"), v["line"])
for e in led["episodes"].values():                     # Windsor gone: only public numbers left
    e["metrics"] = [{"age_h": 48, "views": 1000 + (500 if e["exp"]["hook"] == "number-contrast" else 0), "likes": 40}]
    e.pop("m48", None); P.fix_m48(e)
v2 = P.judge(led)
ok(v2.get("metric") == "like_pct", f"falls back to a public metric: {v2['line']}")
nv = P.close_and_rotate(led, {"verdict": "KEEP", "line": "x"})
ok(nv and nv["var"] == "first_frame", f"next variable {nv and nv['var']}")

print("queue")
led = L.read()
Q.import_list(led, "1 Immortal Game (EP03 완료)\n5 Em. Lasker vs Bauer, Amsterdam 1889 (double bishop sacrifice)\n6 R. Byrne vs Fischer, US Championship 1963")
ok(led["queue"][0]["status"] == "used" and len(led["queue"]) == 3, "list import with 완료 marks")
Q.import_cache(led, "Immortal Game (Anderssen–Kieseritzky, London 1851) | a.org, b.com | 1. e4 e5 2. f4 exf4 | ann: 35 none")
ok(led["queue"][0].get("pgn", "").startswith("1. e4"), "cache attaches PGN to the queued game")
A = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 *"
B = "1. e4 e5 2. Bc4 Nf6 3. Nf3 Nc6 *"
r = Q.verify(A, B)
ok(r["ok"] and "transposition" in r["note"], "transposition accepted")
r = Q.verify(A, "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 *")
ok(not r["ok"] and "ply 5" in r["split"], f"split found: {r.get('split')}")
try:
    Q.verify("1. e4 e5 2. Ke3 *", A); ok(False, "illegal move rejected")
except ValueError:
    ok(True, "illegal move rejected")

ok(Q.same_game("Karpov vs Kasparov, World Ch. Game 16, 1985", "Kasparov vs Topalov 1999") == 0, "different games with a shared player never merge")
ok(Q.same_game("Kasparov's Immortal (Kasparov–Topalov, Wijk aan Zee 1999)", "Kasparov vs Topalov 1999") > 0, "cache alias matches its queue entry")
ok(Q.same_game("Immortal Game (Anderssen–Kieseritzky, London 1851)", "Immortal Game") > 0, "short title inside long title matches")

print("skeletons")
s1 = util.skeleton("Why Kasparov Gave Away His Rook (Immortal, 1999)")
s2 = util.skeleton("Why Fischer Gave Away His Queen (1956)")
ok(util.similar(s1, s2) >= 0.8, f"templated titles caught: “{s1}” ~ “{s2}”")
ok(util.similar(util.skeleton("11 MOVES. 1 QUEEN SAC. GAME OVER."), util.skeleton("DOWN 2 ROOKS AND A QUEEN ...STILL MATES.")) < 0.75, "different hooks pass")

print("FAILED" if fails else "ALL PASS", fails)
sys.exit(1 if fails else 0)

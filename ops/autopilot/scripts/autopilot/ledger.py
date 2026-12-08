"""The ledger: one JSON file holding every episode's state, every quota-spending event,
experiments and the game queue. It lives on the `main` branch of the relay repo
(ops/ledger.json), so every scheduled run sees the same truth and can't double-publish.

Every write is pull → apply → commit → push, retried on a race, so two runs that overlap
(the weekly batch and the daily dispatcher) merge instead of overwriting each other.
AP_NOGIT=1 keeps everything local (tests, dry runs)."""
import os
import subprocess
import time

from . import util

REPO = os.environ.get("AP_REPO", "/home/claude/ht-chess-renders")
REL = "ops/ledger.json"
BRANCH = "main"
COAUTHOR = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"

# forward-only pipeline. 'blocked' is a flag, not a state.
STATES = ["queued", "verified", "built", "gated", "approved", "relayed", "uploaded", "drafted",
          "published", "scheduled", "live", "measured"]

DEFAULT = {
    "version": 1,
    "config": {
        "approval": "manual",            # manual | auto  (auto = gate PASS is the approval)
        "publish_hour_kst": 9,
        "quota": {"vidiq": 3, "windsor": 1},   # per Pacific day, reset 17:00 KST
        "channel_id": "UCJFcmaq2XG_lt-oOj8uWDzA",
        "windsor_account": "166354",
        "relay_raw": "https://raw.githubusercontent.com/heok0308hth-glitch/ht-chess-renders/relay/",
        "category_id": "20",
        "experiment": {"var": "hook", "value": "number-contrast", "since": "2026-12-10"},
    },
    "episodes": {},
    "events": [],
    "experiments": [],
    "queue": [],
}


def path():
    return os.path.join(REPO, REL)


def _git(*args, check=True):
    r = subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[-300:]}")
    return r


def nogit():
    return os.environ.get("AP_NOGIT") == "1" or not os.path.isdir(os.path.join(REPO, ".git"))


def pull():
    if nogit():
        return
    _git("fetch", "--depth=1", "origin", BRANCH, check=False)
    cur = _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if cur != BRANCH:
        _git("checkout", "-q", BRANCH)
    _git("reset", "-q", "--hard", f"origin/{BRANCH}", check=False)


def read():
    pull()
    led = util.load(path())
    if led is None:
        led = {k: (v.copy() if isinstance(v, (dict, list)) else v) for k, v in DEFAULT.items()}
        led["config"] = dict(DEFAULT["config"])
    for k, v in DEFAULT.items():               # forward-compatible defaults
        led.setdefault(k, v if not isinstance(v, (dict, list)) else type(v)())
    for k, v in DEFAULT["config"].items():
        led["config"].setdefault(k, v)
    return led


def mutate(fn, msg):
    """Apply fn(ledger) under pull/commit/push; retry if someone else pushed in between."""
    for attempt in range(4):
        led = read()
        result = fn(led)
        util.save(path(), led)
        if nogit():
            return result
        _git("add", REL)
        if not _git("diff", "--cached", "--quiet", check=False).returncode:
            return result                       # nothing changed
        _git("-c", "user.name=HT AUTOPILOT", "-c", "user.email=autopilot@users.noreply.github.com",
             "commit", "-q", "-m", f"ledger: {msg}\n\n{COAUTHOR}")
        r = _git("-c", "push.negotiate=true", "push", "-q", "origin", f"HEAD:{BRANCH}", check=False)
        if r.returncode == 0:
            return result
        time.sleep(2 + attempt * 3)             # lost a race: re-read and re-apply
    raise RuntimeError("ledger push failed 4 times — check repo access (add_repo push)")


# ---------- episode helpers ----------
def ep(led, key):
    e = led["episodes"].get(key)
    if not e:
        raise KeyError(f"{key} not in ledger (ap.py ledger add {key} …)")
    return e


def stamp(e, state, note=""):
    e["state"] = state
    e.setdefault("history", []).append({"at": util.iso(util.now()), "state": state, **({"note": note} if note else {})})
    e["history"] = e["history"][-12:]


def advance(led, key, state, note="", force=False):
    e = ep(led, key)
    if state not in STATES:
        raise ValueError(f"unknown state {state}; one of {STATES}")
    cur = e.get("state", "queued")
    if not force and STATES.index(state) < STATES.index(cur):
        raise ValueError(f"{key}: {cur} → {state} goes backwards (use --force to rewind)")
    ok, why = can(led, key, state)
    if not ok and not force:
        raise ValueError(f"{key}: cannot enter {state}: {why}")
    stamp(e, state, note)
    return e


def can(led, key, target):
    """Pre-conditions. This is what keeps an unattended run from shipping something unchecked."""
    e = led["episodes"].get(key)
    if not e:
        return False, "not in ledger"
    st = e.get("state", "queued")
    g = (e.get("gate") or {}).get("verdict")
    if e.get("blocked") and target in ("approved", "relayed", "uploaded", "drafted", "published"):
        return False, f"blocked: {e['blocked']}"
    if target == "approved":
        if g not in ("PASS", "WARN"):
            return False, f"gate is {g or 'missing'} (run ap.py gate)"
        if g == "WARN" and not e.get("warn_ok"):
            return False, "gate WARN not acknowledged (ledger set --warn-ok after looking)"
    if target in ("relayed", "uploaded", "drafted", "published"):
        if STATES.index(st) < STATES.index("approved"):
            return False, f"not approved (state {st})"
        if e.get("ids", {}).get("video") and target != "published":
            return False, "already has a videoId"
    if target == "published":
        if e.get("ids", {}).get("video"):
            return False, f"already published as {e['ids']['video']}"
        if not e.get("meta", {}).get("title"):
            return False, "no metadata (ledger meta)"
    return True, ""


def event(led, kind, via, key, extra=None):
    led["events"].append({"at": util.iso(util.now()), "kind": kind, "via": via, "ep": key, **(extra or {})})
    cutoff = util.now().timestamp() - 40 * 86400
    led["events"] = [x for x in led["events"] if util.parse_dt(x["at"]).timestamp() >= cutoff]


def used_today(led, via, kind):
    today = util.pt_day(util.now())
    return sum(1 for x in led["events"] if x["via"] == via and x["kind"] == kind
               and util.pt_day(util.parse_dt(x["at"])) == today)


def taken_days(led):
    return {e["publish_date"] for e in led["episodes"].values() if e.get("publish_date")}


def free_days(led, n=7, start=None):
    """Next n publish dates (KST) with no episode on them, from tomorrow on."""
    d = start or (util.kst_day(util.now()) + util.timedelta(days=1))
    taken, out = taken_days(led), []
    while len(out) < n:
        if d.isoformat() not in taken:
            out.append(d.isoformat())
        d += util.timedelta(days=1)
    return out


def board_lines(led, last=8):
    """Episode table rows for the Drive board (same columns the board already uses)."""
    rows = sorted(led["episodes"].values(), key=lambda e: (e.get("publish_date") or "9", e["ep"]))[-last:]
    out = ["| EP | 날짜 | 제목 | videoId | views48h | engaged% | avg% | subs | 판정 |", "|---|---|---|---|---|---|---|---|---|"]
    for e in rows:
        m = e.get("m48") or {}
        f = lambda k, fmt="{}": fmt.format(m[k]) if m.get(k) is not None else "-"
        verdict = " · ".join(x for x in [e.get("state", ""), (e.get("gate") or {}).get("verdict", ""),
                                          e.get("score") and f"{e['score']}점", e.get("note", "")] if x)
        out.append(f"| {e['ep']} | {(e.get('publish_date') or '-')[5:]} | {e.get('meta', {}).get('title') or e.get('game', '-')} | "
                   f"{e.get('ids', {}).get('video', '-')} | {f('views')} | {f('engaged_pct', '{:.0f}')} | "
                   f"{f('avg_pct', '{:.0f}')} | {f('subs')} | {verdict} |")
    return "\n".join(out)

"""HT PULSE — the feedback half of the loop.

ingest   take any numbers source (Windsor get_data rows, vidIQ channel_analytics rows, HT SCOPE
         `video --json`) saved to a file, match rows to episodes by videoId, keep a time-stamped
         snapshot, and fix the 48-hour reading (m48) once the video is old enough
judge    the week's single experiment: variant vs control on engaged% (the swipe proxy), avg% second
assign   which arm a publish date belongs to — experiments alternate by day, so both arms see the
         same week, the same channel size and the same algorithm mood (week-vs-week is confounded)
next     the next variable to test from the bank, never one already settled

Numbers are only ever what a source returned; missing cells stay empty."""
import random
from datetime import date

from . import util

BANK = [  # variable, variant (what we test), control (what we do now), why it matters
    ("hook", "number-contrast", "question", "first 1.5 s decides the swipe"),
    ("first_frame", "piece-mid-flight", "board-overview", "rule 1: frame 1 must already move"),
    ("length", "28-32s", "34-40s", "shorter loops re-watch more"),
    ("cta", "choose-A-or-B", "open-question", "comment rate feeds distribution"),
    ("title", "player-name-first", "outcome-first", "search + browse recognition"),
    ("puzzle", "on", "off", "a pause can stop the swipe or cause it"),
    ("end", "seamless-rewind", "end-card-hold", "rule 5: loop seam"),
]
KEYS = {
    "video": ["video", "video_id", "videoId", "id"],
    "views": ["views", "viewCount"],
    "engaged": ["engaged_views", "engagedViews"],
    "avg_pct": ["average_view_percentage", "averageViewPercentage", "avg_view_pct"],
    "subs": ["subscribers_gained", "subscribersGained"],
    "likes": ["likes", "likeCount"],
    "comments": ["comments", "commentCount"],
    "shares": ["shares"],
}


def pick(row, k):
    for c in KEYS[k]:
        if c in row and row[c] not in (None, ""):
            return row[c]
    return None


def rows_of(obj):
    if isinstance(obj, list):
        return obj
    for k in ("data", "rows", "items", "result", "videos"):
        if isinstance(obj, dict) and isinstance(obj.get(k), list):
            return obj[k]
    return [obj] if isinstance(obj, dict) else []


def ingest(led, obj, src="file"):
    by_vid = {e["ids"]["video"]: e for e in led["episodes"].values() if e.get("ids", {}).get("video")}
    agg = {}
    for r in rows_of(obj):
        vid = pick(r, "video")
        if vid not in by_vid:
            continue
        a = agg.setdefault(vid, {})
        for k in ("views", "engaged", "subs", "likes", "comments", "shares"):   # daily rows → sum
            v = pick(r, k)
            if v is not None:
                a[k] = a.get(k, 0) + float(v)
        v = pick(r, "avg_pct")
        if v is not None:                                                      # weighted later by views
            a.setdefault("_avg", []).append((float(v), float(pick(r, "views") or 1)))
    now, hour = util.now(), led["config"]["publish_hour_kst"]
    touched = []
    for vid, a in agg.items():
        e = by_vid[vid]
        if "_avg" in a:
            w = sum(x[1] for x in a["_avg"]) or 1
            a["avg_pct"] = round(sum(x[0] * x[1] for x in a.pop("_avg")) / w, 1)
        age = (now - util.publish_at(e["publish_date"], hour)).total_seconds() / 3600 if e.get("publish_date") else None
        snap = {"at": util.iso(now), "age_h": round(age, 1) if age is not None else None, "src": src,
                **{k: (int(v) if k != "avg_pct" else v) for k, v in a.items()}}
        e.setdefault("metrics", []).append(snap)
        e["metrics"] = e["metrics"][-10:]
        fix_m48(e)
        if age is not None and age > 0 and e.get("state") in ("published", "scheduled"):
            e["state"] = "live"
        if e.get("m48") and e.get("state") == "live":
            e["state"] = "measured"
        touched.append(e["ep"])
    return touched


def fix_m48(e):
    best = None
    for s in e.get("metrics", []):
        if s.get("age_h") is None or not 36 <= s["age_h"] <= 80:
            continue
        if best is None or abs(s["age_h"] - 48) < abs(best["age_h"] - 48):
            best = s
    if best:
        m = {"views": best.get("views"), "avg_pct": best.get("avg_pct"), "subs": best.get("subs"), "age_h": best["age_h"]}
        if best.get("engaged") is not None and best.get("views"):
            m["engaged_pct"] = round(100 * best["engaged"] / best["views"], 1)
        if best.get("likes") is not None and best.get("views"):
            m["like_pct"] = round(100 * best["likes"] / best["views"], 2)
        e["m48"] = m


def arm(led, day):
    """Alternate by calendar day: even ordinal = variant, odd = control (stable, no state needed)."""
    x = led["config"].get("experiment") or {}
    if not x.get("var"):
        return None
    d = date.fromisoformat(day) if isinstance(day, str) else day
    return {"var": x["var"], "value": x["value"] if d.toordinal() % 2 == 0 else control_of(x["var"], x.get("control"))}


def control_of(var, explicit=None):
    if explicit:
        return explicit
    return next((c for v, _, c, _ in BANK if v == var), "control")


def boot(a, b, n=4000, seed=7):
    rnd = random.Random(seed)
    diffs = sorted(sum(rnd.choice(a) for _ in a) / len(a) - sum(rnd.choice(b) for _ in b) / len(b) for _ in range(n))
    return diffs[int(0.05 * n)], diffs[int(0.95 * n)]


def judge(led):
    x = led["config"].get("experiment") or {}
    var, val = x.get("var"), x.get("value")
    if not var:
        return {"verdict": "NONE", "line": "no experiment set (ap.py pulse next)"}
    since = x.get("since", "0000")
    eps = [e for e in led["episodes"].values() if e.get("m48") and (e.get("publish_date") or "") >= since]
    # best metric that BOTH arms have for 3+ episodes: engaged% (Windsor) → avg view % → like rate → 48h views.
    # After the Windsor trial (no paid plan) only public numbers remain, and alternating days keep views comparable.
    va = [e for e in eps if e.get("exp", {}).get(var) == val]
    vb = [e for e in eps if e.get("exp", {}).get(var) not in (None, val)]
    key = next((k for k in ("engaged_pct", "avg_pct", "like_pct", "views")
                if sum(e["m48"].get(k) is not None for e in va) >= 3 and sum(e["m48"].get(k) is not None for e in vb) >= 3), None)
    A = [e["m48"][key] for e in va if key and e["m48"].get(key) is not None]
    B = [e["m48"][key] for e in vb if key and e["m48"].get(key) is not None]
    base = {"var": var, "value": val, "nA": len(va), "nB": len(vb), "metric": key}
    if not key:
        return {**base, "verdict": "WAIT", "line": f"{var}={val}: WAIT (variant {len(va)} / control {len(vb)}, need 3+3 with a shared metric)"}
    mA, mB = sum(A) / len(A), sum(B) / len(B)
    lo, hi = boot(A, B)
    d = mA - mB
    thr = {"engaged_pct": 2, "avg_pct": 2, "like_pct": 0.3}.get(key, 0.15 * max(1.0, (mA + mB) / 2))
    if lo > 0 and d >= thr:
        v = "KEEP"
    elif hi < 0 and d <= -thr:
        v = "REVERT"
    elif len(A) + len(B) >= 14:
        v = "NO-EFFECT"
    else:
        v = "WAIT"
    return {**base, "verdict": v, "diff": round(d, 1), "ci90": [round(lo, 1), round(hi, 1)],
            "line": f"{var}={val}: {v} · {key} {mA:.1f} vs {mB:.1f} (Δ{d:+.1f}, 90% CI {lo:+.1f}…{hi:+.1f}, n={len(A)}+{len(B)})"}


def next_var(led):
    done = {x["var"] for x in led.get("experiments", []) if x.get("verdict") in ("KEEP", "REVERT", "NO-EFFECT")}
    cur = (led["config"].get("experiment") or {}).get("var")
    for v, variant, control, why in BANK:
        if v not in done and v != cur:
            return {"var": v, "value": variant, "control": control, "why": why}
    return None


def close_and_rotate(led, verdict):
    """Record the finished experiment and start the next one from tomorrow."""
    x = dict(led["config"].get("experiment") or {})
    x.update({"verdict": verdict["verdict"], "line": verdict["line"], "closed": util.kst_day(util.now()).isoformat()})
    led.setdefault("experiments", []).append(x)
    nv = next_var(led)
    if nv:
        led["config"]["experiment"] = {"var": nv["var"], "value": nv["value"], "control": nv["control"],
                                       "since": (util.kst_day(util.now())).isoformat()}
    return nv


def report(led):
    rows = sorted([e for e in led["episodes"].values() if e.get("ids", {}).get("video")], key=lambda e: e.get("publish_date") or "")
    out = []
    for e in rows[-8:]:
        m = e.get("m48") or {}
        last = (e.get("metrics") or [{}])[-1]
        out.append(f"{e['ep']} {e.get('publish_date', '')[5:]} · views48 {m.get('views', '-')} · engaged {m.get('engaged_pct', '-')}% · "
                   f"avg {m.get('avg_pct', '-')}% · subs {m.get('subs', '-')} · now {last.get('views', '-')}@{last.get('age_h', '-')}h · "
                   f"{', '.join(f'{k}={v}' for k, v in (e.get('exp') or {}).items()) or '-'}")
    return "\n".join(out) or "no published episodes yet"

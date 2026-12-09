"""HT DISPATCH — turns the ledger into today's exact list of tool calls.

The scripts can't call vidIQ or Windsor (those are MCP tools only Claude has), so dispatch
does the thinking instead: who goes out today, through which route, with which parameters,
in which order — and the session just executes the list and records each result.

Rules
- Only approved episodes (or gate PASS when config.approval == 'auto') are eligible.
- Earliest publish date first. One Short per KST day, at config publish_hour_kst (08:00 KST since 2026-12-10).
- Quota per Pacific day (resets 17:00 KST): vidIQ publish × config.quota.vidiq, Windsor upload × config.quota.windsor.
- An episode whose publish slot is less than 45 min away (or passed) is moved to the next free day — never published late
  on top of another day's Short.
- vidIQ route needs: relay URL → vidiq_video_upload → draft → publish → Windsor update_video_details (pins publish_at).
- Windsor route: relay URL → execute_action upload_video (private + publish_at in one call)."""
from datetime import timedelta

from . import ledger as L
from . import util

ELIGIBLE = ("gated", "approved", "relayed", "uploaded", "drafted")


def eligible(led, e):
    st = e.get("state")
    if st not in ELIGIBLE or e.get("ids", {}).get("video") or e.get("blocked"):
        return False
    if st == "gated":
        g = (e.get("gate") or {}).get("verdict")
        return led["config"]["approval"] == "auto" and g == "PASS"
    return True


def meta_args(led, e, day):
    m = e.get("meta", {})
    return {"title": m.get("title"), "description": m.get("description"), "tags": m.get("tags", []),
            "categoryId": str(m.get("categoryId") or led["config"]["category_id"]),
            "publishAt": util.publish_iso_kst(day, led["config"]["publish_hour_kst"])}


def plan(led, apply_moves=False):
    cfg = led["config"]
    now = util.now()
    left = {"vidiq": cfg["quota"]["vidiq"] - L.used_today(led, "vidiq", "publish"),
            "windsor": cfg["quota"]["windsor"] - L.used_today(led, "windsor", "upload")}
    if windsor_expired(cfg, now):
        left["windsor"] = 0                      # trial over: vidIQ only, and no Windsor schedule-pin step
    start = dict(left)
    taken = L.taken_days(led)
    actions, moves, deferred, needs_relay = [], [], [], []
    cands = [e for e in led["episodes"].values() if eligible(led, e)]
    day_of = {}
    for e in sorted(cands, key=lambda e: (e.get("publish_date") or "9999", e["ep"])):
        day = e.get("publish_date")
        if not day or util.publish_at(day, cfg["publish_hour_kst"]) - now < timedelta(minutes=45):
            new = next(d for d in L.free_days(led, 60) if d not in taken)
            moves.append({"ep": e["ep"], "from": day, "to": new})
            taken.add(new)
            if apply_moves:
                e["publish_date"] = new
            day = new
        day_of[e["ep"]] = day
    cands.sort(key=lambda e: (day_of[e["ep"]], e["ep"]))
    for e in cands:
        day = day_of[e["ep"]]
        via = "vidiq" if left["vidiq"] > 0 else "windsor" if left["windsor"] > 0 else None
        if not via:
            deferred.append(e["ep"])
            continue
        left[via] -= 1
        url = cfg["relay_raw"] + e["file"] if e.get("file") else None
        if e.get("state") in ("gated", "approved"):
            needs_relay.append(e["file"])
        a = {"ep": e["ep"], "via": via, "day": day, "relay_url": url, "meta": meta_args(led, e, day), "steps": []}
        ids = e.get("ids", {})
        if via == "vidiq":
            m = a["meta"]
            if not ids.get("upload"):
                a["steps"].append({"tool": "mcp__vidIQ__vidiq_video_upload", "args": {"url": url, "title": e["file"]},
                                   "record": "ap.py ledger set {ep} uploaded --id upload=<uploadId>"})
            if not ids.get("draft"):
                a["steps"].append({"tool": "mcp__vidIQ__vidiq_social_post_draft_create",
                                   "args": {"media": [{"type": "video", "id": ids.get("upload", "<uploadId>")}],
                                            "text": m["description"], "publishAt": m["publishAt"],
                                            "destinations": [{"platform": "YOUTUBE", "platformAccountId": cfg["channel_id"],
                                                              "title": m["title"], "privacyStatus": "public",
                                                              "categoryId": int(m["categoryId"]), "tags": m["tags"],
                                                              "publishAt": m["publishAt"]}]},
                                   "record": "ap.py ledger set {ep} drafted --id draft=<postId> --id revision=<revision>"})
            a["steps"].append({"tool": "mcp__vidIQ__vidiq_social_post_publish",
                               "args": {"postId": ids.get("draft", "<postId>"), "revision": ids.get("revision", "<revision>")},
                               "before": "vidiq_social_post_draft_get → if the YouTube destination's publishAt is empty, "
                                         "vidiq_social_post_draft_update {postId, publishAt} and use the new revision",
                               "record": "ap.py ledger publish {ep} --via vidiq --video <videoId>"})
            if not windsor_expired(cfg, now):
                a["steps"].append({"tool": "mcp__Windsor_ai_for_Social_Media__execute_action",
                               "args": {"connector": "youtube", "account": cfg["windsor_account"], "action": "update_video_details",
                                        "params": {"video_id": "<videoId>", "privacy_status": "private", "publish_at": a["meta"]["publishAt"]}},
                               "record": "ap.py ledger set {ep} scheduled --note confirmed"})
        else:
            a["steps"].append({"tool": "mcp__Windsor_ai_for_Social_Media__execute_action",
                               "args": {"connector": "youtube", "account": cfg["windsor_account"], "action": "upload_video",
                                        "params": {"video_url": url, "title": a["meta"]["title"], "description": a["meta"]["description"],
                                                   "tags": a["meta"]["tags"], "category_id": a["meta"]["categoryId"],
                                                   "made_for_kids": False, "privacy_status": "private",
                                                   "publish_at": a["meta"]["publishAt"]}},
                               "record": "ap.py ledger publish {ep} --via windsor --video <videoId> --scheduled"})
        for s in a["steps"]:
            s["record"] = s["record"].format(ep=e["ep"])
        actions.append(a)
    # measurement due: live for ≥ 44 h and no 48 h reading yet
    due = []
    for e in led["episodes"].values():
        if e.get("ids", {}).get("video") and e.get("publish_date") and not e.get("m48"):
            age = (now - util.publish_at(e["publish_date"], cfg["publish_hour_kst"])).total_seconds() / 3600
            if age >= 44:
                due.append(e["ep"])
    relay_after = sorted({x for x in needs_relay if x})
    still_waiting = [e["file"] for e in cands if e["ep"] in deferred and e.get("file")]
    return {"now_kst": now.astimezone(util.KST).strftime("%Y-%m-%d %H:%M"), "quota_left": start, "quota_after": left,
            "approval": cfg["approval"], "windsor_expires": cfg.get("windsor_expires"), "actions": actions, "moves": moves, "deferred": deferred,
            "relay_push": relay_after, "relay_keep_after": still_waiting, "pulse_due": sorted(due),
            "next_reset_kst": next_reset(now)}


def windsor_expired(cfg, now):
    exp = cfg.get("windsor_expires")
    return bool(exp) and util.kst_day(now).isoformat() >= exp


def next_reset(now):
    pt = now.astimezone(util.PT)
    nxt = (pt + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt.astimezone(util.KST).strftime("%m-%d %H:%M KST")


def summary(p):
    L1 = [f"DISPATCH {p['now_kst']} KST · approval={p['approval']} · quota vidIQ {p['quota_left']['vidiq']} / Windsor {p['quota_left']['windsor']} · reset {p['next_reset_kst']}"]
    if p["relay_push"]:
        L1.append(f"  relay push: {', '.join(p['relay_push'])}")
    for a in p["actions"]:
        L1.append(f"  {a['ep']} → {a['via']} · {a['day']} {a['meta']['publishAt'][11:16]} KST · {len(a['steps'])} steps · “{a['meta']['title']}”")
    for m in p["moves"]:
        L1.append(f"  MOVE {m['ep']} {m['from']} → {m['to']} (slot passed or too close)")
    if p["deferred"]:
        L1.append(f"  deferred (quota): {', '.join(p['deferred'])}")
    if p.get("windsor_expires"):
        L1.append(f"  Windsor trial ends {p['windsor_expires']} (after that: vidIQ only, pulse via HT SCOPE/vidIQ)")
    if p["pulse_due"]:
        L1.append(f"  pulse due (48h): {', '.join(p['pulse_due'])}")
    if not (p["actions"] or p["deferred"] or p["pulse_due"]):
        L1.append("  nothing to do")
    L1.append(f"  relay after run: {'keep ' + ', '.join(p['relay_keep_after']) if p['relay_keep_after'] else 'clean (RELAY.md only)'}")
    return "\n".join(L1)

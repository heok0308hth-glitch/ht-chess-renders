"""Shared helpers: time zones, JSON I/O, skill lookup, compact printing."""
import glob
import json
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
PT = ZoneInfo("America/Los_Angeles")
UTC = timezone.utc


def now():
    """Current time (UTC). AP_NOW=2026-12-10T08:30:00+00:00 overrides it for tests."""
    o = os.environ.get("AP_NOW")
    return datetime.fromisoformat(o).astimezone(UTC) if o else datetime.now(UTC)


def iso(dt):
    return dt.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def publish_at(day, hour=9):
    """'2026-12-14' → aware datetime at hour:00 KST."""
    d = day if isinstance(day, date) else date.fromisoformat(day)
    return datetime.combine(d, time(hour, 0), KST)


def publish_iso_kst(day, hour=9):
    return publish_at(day, hour).isoformat()          # 2026-12-14T09:00:00+09:00


def pt_day(dt):
    """Pacific calendar day of an instant — the quota day of vidIQ/Windsor/YouTube."""
    return dt.astimezone(PT).date()


def kst_day(dt):
    return dt.astimezone(KST).date()


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf8") as f:
        return json.load(f)


def save(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    os.replace(tmp, path)


def skill_dir(name):
    """Find another installed skill's folder (synced copies first)."""
    pats = [os.environ.get("HT_SKILLS", ""), os.path.expanduser("~/.claude/skills/synced/*"),
            os.path.expanduser("~/.claude/skills"), "/mnt/skills/user", "/mnt/skills/public",
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))]
    for p in pats:
        for r in glob.glob(p) if p else []:
            d = os.path.join(r, name)
            if os.path.isfile(os.path.join(d, "SKILL.md")):
                return d
    return None


def skeleton(text):
    """Pattern of a line with its specifics removed, for sameness checks.
    'Why Kasparov Gave Away His Rook (1999)' → 'why X gave away his X (#)'"""
    t = text.lower()
    t = re.sub(r"\d+", "#", t)
    t = re.sub(r"[\"'“”‘’!?.…:,()\-–—|/]+", " ", t)
    keep = {"why", "how", "he", "his", "her", "she", "the", "a", "an", "and", "in", "of", "to", "vs",
            "gave", "away", "move", "moves", "sac", "sacrifice", "sacrificed", "game",
            "mate", "mates", "trap", "still", "everything", "would", "you", "this", "#", "x"}
    pieces = {"queen", "queens", "rook", "rooks", "bishop", "bishops", "knight", "knights", "pawn", "pawns", "king", "kings"}
    words = ["piece" if w in pieces else w if w in keep else "X" for w in t.split()]
    out = []
    for w in words:                      # collapse runs of proper nouns
        if w == "X" and out and out[-1] == "X":
            continue
        out.append(w)
    return " ".join(out).lower()


def similar(a, b):
    """Token Jaccard of two skeletons."""
    A, B = set(a.split()), set(b.split())
    return len(A & B) / max(1, len(A | B))

"""HT GATE — the machine replacement for "I looked at the QA stills".

Four inspectors, each returning findings (level FAIL | WARN | INFO):
  format   container, codec, size limit of the relay, duration window
  sound    integrated loudness and true peak (ffmpeg ebur128)
  motion   moving first frame, longest still stretch, flicker, hard-cut rate, loop seam, black frames
  safe     OCR every second; text under the Shorts UI (bottom strip, right action rail) fails
plus two that read text, not pixels:
  meta     title/description/tags/category/publishAt rules from the growth pocket card
  same     sameness against earlier episodes (title/hook/CTA skeletons) — YouTube's
           "inauthentic content" policy targets templated repeats, so we keep variation measurable
and, for chess episodes with a spec.json, the chess skill's own `qa.py check`.

Verdict: any FAIL → FAIL; else any WARN → WARN; else PASS."""
import json
import os
import re
import shutil
import subprocess
import tempfile

import numpy as np

from . import util

W, H = 1080, 1920
# Shorts overlay geometry on a 1080×1920 frame (measured from the player; generous on purpose)
ZONES = {
    "bottom-ui": (0, 1500, 1080, 1920, "FAIL"),    # title, channel row, caption, progress bar
    "right-rail": (960, 980, 1080, 1760, "FAIL"),  # like / dislike / comment / share / remix
    "top-bar": (0, 0, 1080, 150, "WARN"),          # search + menu icons
    "left-edge": (0, 150, 40, 1500, "WARN"),
}
PROFILES = {
    "chess": {"dur": (25, 40.5), "lufs": (-15.5, -11.5), "tp": -1.0, "static": (4.0, 7.0)},
    "general": {"dur": (15, 60.5), "lufs": (-16.5, -11.0), "tp": -1.0, "static": (4.5, 8.0)},
}
RELAY_LIMIT_MB = 95


def F(level, check, msg, **kw):
    return {"level": level, "check": check, "msg": msg, **kw}


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


# ---------------- format ----------------
def probe(path):
    r = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path])
    j = json.loads(r.stdout or "{}")
    v = next((s for s in j.get("streams", []) if s["codec_type"] == "video"), {})
    a = next((s for s in j.get("streams", []) if s["codec_type"] == "audio"), {})
    num, den = (v.get("r_frame_rate", "0/1").split("/") + ["1"])[:2]
    return {"w": v.get("width"), "h": v.get("height"), "fps": round(float(num) / float(den or 1), 3) if den else 0,
            "vcodec": v.get("codec_name"), "pix_fmt": v.get("pix_fmt"), "acodec": a.get("codec_name"),
            "ar": int(a.get("sample_rate", 0) or 0), "dur": float(j.get("format", {}).get("duration", 0)),
            "mb": int(j.get("format", {}).get("size", 0)) / 1e6}


def check_format(p, prof):
    out = []
    if (p["w"], p["h"]) != (W, H):
        out.append(F("FAIL", "format", f"resolution {p['w']}x{p['h']}, need 1080x1920"))
    if p["vcodec"] != "h264" or p["pix_fmt"] != "yuv420p":
        out.append(F("FAIL", "format", f"video {p['vcodec']}/{p['pix_fmt']}, need h264/yuv420p"))
    if not p["acodec"]:
        out.append(F("FAIL", "format", "no audio track"))
    if not 23.9 <= p["fps"] <= 60.1:
        out.append(F("WARN", "format", f"fps {p['fps']}"))
    lo, hi = prof["dur"]
    if not lo <= p["dur"] <= hi:
        out.append(F("FAIL", "format", f"duration {p['dur']:.1f}s outside {lo:g}–{hi:g}s"))
    elif not 28 <= p["dur"] <= 40.5:
        out.append(F("INFO", "format", f"duration {p['dur']:.1f}s (pocket card sweet spot 28–40s)"))
    if p["mb"] > RELAY_LIMIT_MB:
        out.append(F("FAIL", "format", f"{p['mb']:.0f} MB > {RELAY_LIMIT_MB} MB relay limit (lower maxrate)"))
    return out


# ---------------- sound ----------------
def loudness(path):
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"])
    tail = r.stderr[-1500:]
    I = re.findall(r"I:\s+(-?[\d.]+) LUFS", tail)
    P = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail)
    return (float(I[-1]) if I else None), (float(P[-1]) if P and P[-1] != "-inf" else None)


def check_sound(path, prof):
    I, tp = loudness(path)
    out = []
    if I is None:
        return [F("FAIL", "sound", "could not measure loudness")], {}
    lo, hi = prof["lufs"]
    if not lo <= I <= hi:
        out.append(F("FAIL" if abs(I - (lo + hi) / 2) > 4 else "WARN", "sound", f"integrated {I:.1f} LUFS outside {lo}…{hi}"))
    if tp is not None and tp > prof["tp"]:
        out.append(F("FAIL", "sound", f"true peak {tp:+.1f} dBFS > {prof['tp']} (re-encode audio with alimiter)"))
    return out, {"lufs": I, "true_peak": tp}


# ---------------- motion ----------------
def frames(path, fps=30, w=135, h=240):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"fps={fps},scale={w}:{h}:flags=area,format=gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    a = np.frombuffer(r.stdout, np.uint8)
    n = len(a) // (w * h)
    return a[: n * w * h].reshape(n, h, w).astype(np.float32)


def runs(mask):
    """(start, length) of True runs."""
    out, s = [], None
    for i, m in enumerate(list(mask) + [False]):
        if m and s is None:
            s = i
        elif not m and s is not None:
            out.append((s, i - s)); s = None
    return out


def check_motion(path, prof, fps=30):
    fr = frames(path, fps)
    if len(fr) < fps * 3:
        return [F("FAIL", "motion", "could not decode frames")], {}
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))          # 0..255 per frame step
    luma = fr.mean(axis=(1, 2))
    out, st = [], {}
    # 1. first frame must already move (pocket card rule 1)
    first = float(d[: fps // 2].max())
    st["first_motion"] = round(first, 2)
    if first < 0.35:
        out.append(F("FAIL", "motion", f"first 0.5 s is still (max Δ {first:.2f}) — open on the move in motion", t=0.1))
    # 2. visual change every 3–4 s (rule 4): longest stretch whose 1-s window never moves
    win = np.array([d[max(0, i - fps // 2): i + fps // 2].max() for i in range(len(d))])
    still = runs(win < 0.25)
    longest = max([n for _, n in still], default=0) / fps
    st["longest_still_s"] = round(longest, 2)
    warn_s, fail_s = prof["static"]
    if longest > fail_s:
        out.append(F("FAIL", "motion", f"{longest:.1f}s with nothing moving"))
    elif longest > warn_s:
        s0 = max(still, key=lambda x: x[1])[0] / fps
        out.append(F("WARN", "motion", f"{longest:.1f}s still from {s0:.1f}s (rule 4: change every 3–4 s)", t=round(s0, 2)))
    # 3. flicker: big luma swings that reverse faster than 4 Hz (anti-dizziness / photosensitivity)
    dl = np.diff(luma)
    big = np.where(np.abs(dl) > 18)[0]
    flick = 0
    for i in big:
        j = big[(big > i) & (big <= i + fps // 8)]           # reversal within 1/8 s
        if any(np.sign(dl[k]) != np.sign(dl[i]) for k in j):
            flick += 1
    worst = 0
    for s in range(0, len(dl), fps):
        seg = big[(big >= s) & (big < s + fps)]
        worst = max(worst, len(seg))
    st["flash_per_s"] = worst
    if worst > 6 and flick > 3:
        out.append(F("FAIL", "motion", f"{worst} large luminance flashes in one second (>3 Hz flashing)"))
    # 4. hard cuts per 10 s (too choppy reads as noise)
    # a cut is an isolated spike: big change in one step while its neighbours are calm.
    # (continuous camera moves / rewinds are high for many frames in a row and are not cuts)
    spikes = []
    for i in np.where(d > 28)[0]:
        nb = np.concatenate([d[max(0, i - 3): i], d[i + 1: i + 4]])
        if len(nb) and np.median(nb) * 4 < d[i]:
            spikes.append(i)
    cuts = np.array(spikes, dtype=float) / fps
    st["hard_cuts"] = int(len(cuts))
    dense = max((int(((cuts >= t) & (cuts < t + 10)).sum()) for t in np.arange(0, max(1, len(d) / fps - 9), 1.0)), default=0)
    if dense > 8:
        out.append(F("WARN", "motion", f"{dense} hard cuts in a 10 s window (reads as noise; rule: one framing change per beat)"))
    # 5. loop seam (rule 5): last frame should lead back into the first
    a, b = fr[0] - fr[0].mean(), fr[-1] - fr[-1].mean()
    corr = float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))
    st["loop_corr"] = round(corr, 3)
    if corr < 0.55:
        out.append(F("WARN", "motion", f"loop seam weak (first/last frame corr {corr:.2f}) — end should rewind into frame 1"))
    # 6. black frames
    dark = [n for _, n in runs(luma < 12)]
    if dark and max(dark) / fps > 0.3:
        out.append(F("WARN", "motion", f"{max(dark) / fps:.1f}s black"))
    return out, st


# ---------------- safe zones (OCR) ----------------
def ocr_boxes(img_path, scale):
    r = run(["tesseract", img_path, "stdout", "--psm", "11", "tsv"])
    boxes = []
    for line in r.stdout.splitlines()[1:]:
        c = line.split("\t")
        if len(c) < 12:
            continue
        txt, conf = c[11].strip(), float(c[10] or -1)
        if conf < 70 or len(re.sub(r"[^A-Za-z0-9]", "", txt)) < 3:
            continue
        x, y, w, h = (int(v) * scale for v in c[6:10])
        if h < 14:                                        # specks / halftone noise
            continue
        boxes.append({"text": txt, "conf": conf, "box": [x, y, x + w, y + h]})
    return boxes


def overlap(b, z):
    x0, y0, x1, y1 = b
    zx0, zy0, zx1, zy1 = z[:4]
    ix, iy = max(0, min(x1, zx1) - max(x0, zx0)), max(0, min(y1, zy1) - max(y0, zy0))
    return ix * iy / max(1, (x1 - x0) * (y1 - y0))


def check_safe(path, dur, every=1.0, keep=None):
    tmp = tempfile.mkdtemp()
    out, hits, n = [], {}, 0
    try:
        t = 0.25
        while t < dur:
            p = os.path.join(tmp, f"{t:06.2f}.png")
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf", "scale=540:960", p])
            if os.path.exists(p):
                n += 1
                for b in ocr_boxes(p, 2):
                    for name, z in ZONES.items():
                        if overlap(b["box"], z) > 0.5:
                            hits.setdefault(name, []).append({"t": round(t, 2), **b})
            t += every
        for name, lst in hits.items():
            lvl = ZONES[name][4]
            words = sorted({h["text"] for h in lst})[:6]
            ts = sorted({h["t"] for h in lst})
            out.append(F(lvl, "safe", f"text in {name} at {ts[0]:.1f}–{ts[-1]:.1f}s: {' '.join(words)}", t=ts[0], zone=name))
        if keep:
            shutil.copytree(tmp, keep, dirs_exist_ok=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out, {"ocr_frames": n, "zone_hits": {k: len(v) for k, v in hits.items()}}


# ---------------- metadata ----------------
def check_meta(meta, led=None):
    out = []
    if not meta:
        return [F("WARN", "meta", "no metadata given (gate --meta meta.json)")]
    t = meta.get("title", "")
    if not t:
        out.append(F("FAIL", "meta", "title missing"))
    elif len(t) > 60:
        out.append(F("FAIL", "meta", f"title {len(t)} chars > 60"))
    if re.search(r"#\w", t):
        out.append(F("WARN", "meta", "hashtag in title wastes title space"))
    desc = meta.get("description", "")
    tags_in_desc = re.findall(r"#\w+", desc)
    if "#shorts" not in [x.lower() for x in tags_in_desc]:
        out.append(F("WARN", "meta", "description lacks #shorts"))
    if not 2 <= len(tags_in_desc) <= 4:
        out.append(F("WARN", "meta", f"{len(tags_in_desc)} hashtags in description (rule: 2–3 + #shorts)"))
    if not (re.search(r"\bvs\b", desc) and re.search(r"\b1[5-9]\d\d|20\d\d\b", desc) and "Opening:" in desc):
        out.append(F("WARN", "meta", "description lacks the game card (Name: White vs Black / Date: … / Opening: …)"))
    if "?" not in desc:
        out.append(F("WARN", "meta", "description has no comment question (rule 6)"))
    tags = meta.get("tags", [])
    if not 5 <= len(tags) <= 15:
        out.append(F("WARN", "meta", f"{len(tags)} tags (aim 8–10)"))
    if sum(len(x) + 2 for x in tags) > 480:
        out.append(F("FAIL", "meta", "tags exceed YouTube's 500-char limit"))
    if str(meta.get("categoryId", "")) not in ("20",) and led and led["config"]["category_id"] == "20":
        out.append(F("WARN", "meta", f"categoryId {meta.get('categoryId')} (channel standard 20 Gaming)"))
    if meta.get("publishAt"):
        try:
            pa = util.parse_dt(meta["publishAt"])
            if pa <= util.now():
                out.append(F("FAIL", "meta", f"publishAt {meta['publishAt']} is in the past"))
            loc = pa.astimezone(util.KST)
            hour = led["config"]["publish_hour_kst"] if led else 9
            if (loc.hour, loc.minute) != (hour, 0):
                out.append(F("WARN", "meta", f"publishAt {loc:%H:%M} KST, channel slot is {hour:02d}:00"))
        except ValueError:
            out.append(F("FAIL", "meta", f"publishAt not ISO-8601: {meta['publishAt']}"))
    if led and meta.get("publishAt"):
        day = util.parse_dt(meta["publishAt"]).astimezone(util.KST).date().isoformat()
        clash = [e["ep"] for e in led["episodes"].values() if e.get("publish_date") == day and e["ep"] != meta.get("ep")]
        if clash:
            out.append(F("FAIL", "meta", f"{day} already taken by {', '.join(clash)} (one Short a day)"))
    out += title_score(t, meta.get("keyword"))
    return out


def title_score(title, kw):
    sd = util.skill_dir("ht-scope")
    if not (sd and title):
        return []
    cmd = ["python3", os.path.join(sd, "scripts", "scope.py"), "--json", "title", title] + (["--kw", kw] if kw else ["--offline"])
    r = run(cmd, timeout=60)
    try:
        j = json.loads(r.stdout)
        row = j[0] if isinstance(j, list) else j
        s = row.get("score")
        if s is not None and s < 90:
            return [F("WARN", "meta", f"HT SCOPE title score {s} < 90: {'; '.join(row.get('issues', [])[:3])}")]
        return [F("INFO", "meta", f"HT SCOPE title score {s}")] if s is not None else []
    except Exception:
        return []


# ---------------- sameness ----------------
def check_same(cur, led, key):
    """cur = {'title','hook','cta'}; compares with the most recent episodes."""
    out = []
    if not led:
        return out
    prev = sorted([e for k, e in led["episodes"].items() if k != key and e.get("publish_date")],
                  key=lambda e: e["publish_date"])
    def skel(e, f):
        v = e.get("meta", {}).get("title") if f == "title" else e.get(f)
        return util.skeleton(v) if v else None
    for field, window, thr in (("title", 6, 0.8), ("hook", 3, 0.75), ("cta", 2, 0.99)):
        s = util.skeleton(cur.get(field) or "")
        if not s:
            continue
        for e in prev[-window:]:
            o = skel(e, field)
            if o and util.similar(s, o) >= thr:
                out.append(F("WARN", "same", f"{field} pattern repeats {e['ep']} (“{s}”) — vary it", other=e["ep"]))
                break
    return out


# ---------------- chess spec ----------------
def check_spec(spec_path):
    sd = util.skill_dir("chess-shorts")
    qa = os.path.join(sd, "scripts", "qa.py") if sd else None
    if not (qa and os.path.exists(qa) and os.path.exists(spec_path)):
        return []
    r = run(["python3", qa, "check", spec_path])
    fails = [l.strip()[6:] for l in r.stdout.splitlines() if l.strip().startswith("FAIL:")]
    return [F("FAIL", "spec", f) for f in fails] or [F("INFO", "spec", "chess qa.py check PASS")]


# ---------------- sheet ----------------
def sheet(path, findings, out_jpg, dur):
    """One image: 8 frames incl. every flagged moment, Shorts UI zones shaded."""
    from PIL import Image, ImageDraw
    ts = sorted({f["t"] for f in findings if "t" in f})[:4]
    ts += [dur * (i + 0.5) / 8 for i in range(8 - len(ts))]
    ts = sorted(ts)[:8]
    tw, th = 270, 480
    S = Image.new("RGB", (tw * 4, th * 2), "white")
    tmp = tempfile.mkdtemp()
    for i, t in enumerate(ts):
        p = os.path.join(tmp, f"{i}.png")
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf", f"scale={tw}:{th}", p])
        if not os.path.exists(p):
            continue
        im = Image.open(p).convert("RGBA")
        ov = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
        for name, z in ZONES.items():
            col = (226, 65, 47, 70) if z[4] == "FAIL" else (18, 165, 160, 50)
            d.rectangle([z[0] / 4, z[1] / 4, z[2] / 4, z[3] / 4], fill=col)
        im = Image.alpha_composite(im, ov).convert("RGB")
        dr = ImageDraw.Draw(im)
        tags = sorted({f"{f['level']} {f['check']}" for f in findings if abs(f.get("t", -9) - t) < 0.05})
        label = f"{t:.1f}s" + (" · " + ", ".join(tags) if tags else "")
        dr.rectangle([0, 0, tw, 18], fill=(20, 18, 16) if tags else (60, 60, 60))
        dr.text((5, 3), label, fill=(239, 232, 218))
        S.paste(im, ((i % 4) * tw, (i // 4) * th))
    shutil.rmtree(tmp, ignore_errors=True)
    S.save(out_jpg, quality=85)
    return out_jpg


# ---------------- main ----------------
def gate(path, kind="chess", meta=None, spec=None, led=None, key=None, cur=None, ocr=True, out_dir=None):
    prof = PROFILES[kind]
    p = probe(path)
    findings = check_format(p, prof)
    s, sstat = check_sound(path, prof)
    findings += s
    m, mstat = check_motion(path, prof)
    findings += m
    ostat = {}
    if ocr and shutil.which("tesseract"):
        o, ostat = check_safe(path, p["dur"])
        findings += o
    elif ocr:
        findings.append(F("WARN", "safe", "tesseract missing — safe zones not checked"))
    if spec:
        findings += check_spec(spec)
    if meta is not None:
        findings += check_meta(meta, led)
    if cur:
        findings += check_same(cur, led, key)
    lv = [f["level"] for f in findings]
    verdict = "FAIL" if "FAIL" in lv else "WARN" if "WARN" in lv else "PASS"
    rep = {"verdict": verdict, "file": os.path.basename(path), "at": util.iso(util.now()),
           "probe": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in p.items()},
           "stats": {**sstat, **mstat, **ostat}, "findings": findings}
    out_dir = out_dir or os.path.dirname(os.path.abspath(path))
    util.save(os.path.join(out_dir, "gate.json"), rep)
    if verdict != "PASS":
        rep["sheet"] = sheet(path, findings, os.path.join(out_dir, "gate_sheet.jpg"), p["dur"])
    return rep


def summary(rep):
    st = rep["stats"]
    head = (f"GATE {rep['verdict']} · {rep['file']} · {rep['probe']['dur']:.1f}s · {rep['probe']['mb']:.0f}MB · "
            f"{st.get('lufs', 0):.1f} LUFS / TP {st.get('true_peak') if st.get('true_peak') is not None else '?'} · "
            f"still≤{st.get('longest_still_s')}s · loop {st.get('loop_corr')}")
    lines = [head] + [f"  {f['level']:4} {f['check']:6} {f['msg']}" for f in rep["findings"] if f["level"] != "INFO"]
    if rep.get("sheet"):
        lines.append(f"  sheet: {rep['sheet']}")
    return "\n".join(lines)

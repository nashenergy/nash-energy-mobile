"""Nash Energy mobile app (runs on Render).

The dashboard on the master PC sends the Pack-1 production numbers here every 5 minutes (POST /api/push, with the
secret key in the X-Push-Key header). Phones open the page and read /api/summary. Nothing here reads the factory
network, and nothing here can change anything on the master PC.

Settings (Render -> Environment):
    PUSH_KEY   the secret key; the same text as "key" in C:\\QualityDashboardData\\cloud.json on the master PC
"""
import os, json, gzip, hmac, time, tempfile
from datetime import datetime, timedelta
from collections import Counter
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE = os.path.dirname(os.path.abspath(__file__))
KEY = os.environ.get("PUSH_KEY", "").strip()
SAVE = os.environ.get("DATA_FILE") or os.path.join(tempfile.gettempdir(), "nash_latest.json")
MAX_BYTES = 40 * 1024 * 1024
LATE_MIN = 15          # older than this = "the master PC has not sent data"

DATA = {"snap": None, "got": None}
try:                    # after a restart, use the last data until the master PC sends again (at most 5 minutes)
    with open(SAVE, encoding="utf-8") as f:
        _s = json.load(f)
    DATA.update(snap=_s["snap"], got=_s["got"])
except Exception:
    pass

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=os.path.join(BASE, "static")), name="static")


@app.get("/")
def index():
    return FileResponse(os.path.join(BASE, "static", "index.html"), headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(os.path.join(BASE, "static", "manifest.webmanifest"), media_type="application/manifest+json")


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.post("/api/push")
async def push(req: Request):
    if not KEY:
        raise HTTPException(503, "PUSH_KEY is not set on the server.")
    if not hmac.compare_digest(req.headers.get("x-push-key", "").encode(), KEY.encode()):
        raise HTTPException(403, "Wrong key.")
    raw = await req.body()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Too big.")
    try:
        if req.headers.get("content-encoding", "").lower() == "gzip":
            raw = gzip.decompress(raw)
        snap = json.loads(raw)
        assert snap.get("v") == 1 and isinstance(snap.get("hours"), list) and isinstance(snap.get("stages"), list)
    except Exception:
        raise HTTPException(400, "Not valid data.")
    DATA.update(snap=snap, got=time.time())
    try:
        with open(SAVE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(DATA, f)
        os.replace(SAVE + ".tmp", SAVE)
    except Exception:
        pass
    return {"ok": True, "hours": len(snap["hours"])}


def hour(x, name):
    try:
        return datetime.strptime(x, "%Y-%m-%dT%H")
    except (TypeError, ValueError):
        raise HTTPException(400, f"Bad {name} time.")


@app.get("/api/summary")
def summary(start: str, end: str, customer: str = "all"):
    """Stage | OK | NG | Total / Planned | Efficiency for start <= hour < end (whole hours), like the dashboard's Home.
    Planned = the plan rows of every date the range touches."""
    snap = DATA["snap"]
    if not snap:
        return {"ready": False}
    s, e = hour(start, "start"), hour(end, "end")
    if e <= s:
        raise HTTPException(400, "The end must be after the start.")
    hs, he = s.strftime("%Y-%m-%dT%H"), e.strftime("%Y-%m-%dT%H")
    all_ = customer in ("", "all")
    cnt, left = Counter(), 0
    for h, c, pk, st, n in snap["hours"]:
        if not (hs <= h < he):
            continue
        if c is None:
            left += n
            if not (all_ and snap.get("count_unassigned")):
                continue
        elif not all_ and c != customer:
            continue
        cnt[(pk, st)] += n
    first, last = s.date().isoformat(), (e - timedelta(minutes=1)).date().isoformat()
    prow = [p for p in snap["plans"] if first <= p["date"] <= last and (all_ or p["customer"] == customer)]
    plan = round(sum(p["plan"] or 0 for p in prow)) or None
    rows = []
    for st in snap["stages"]:
        k, ok = st["key"], cnt[(st["key"], "OK")]
        rows.append({**st, "OK": ok, "NG": cnt[(k, "NG")], "pending": cnt[(k, "PENDING")], "unset": cnt[(k, "UNSET")],
                     "plan": plan, "pct": round(100 * ok / plan, 1) if plan else None,
                     "offline": snap["offline"].get(k, [])})
    models = sorted({p["model"] for p in prow if p.get("model")}) if not all_ else []
    return {"ready": True, "rows": rows, "left_out": left if not snap["no_projects"] else 0,
            "no_projects": snap["no_projects"], "days": (date_of(last) - date_of(first)).days + 1,
            "models": models, **meta(snap)}


COLORS = {"module": "#2a6fdb", "pack": "#e08a1e", "testing": "#1f9d63", "pdi": "#8e44ad"}   # as in the daily mails


@app.get("/api/day")
def day(date: str):
    """One production day (date 06:00 to the next day 06:00), all customers, like the two 6:10 AM daily mails:
    OK in each hour per stage, the plan per hour (the day's plan / 24), and per hour the minutes lost
    (60 - OK x 60 / Jobs per hour, only on days with plan rows) with the loss codes whose From time is in that hour."""
    snap = DATA["snap"]
    if not snap:
        return {"ready": False}
    try:
        d = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "Bad date.")
    start = d.replace(hour=6)
    keys = [(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H") for i in range(24)]
    idx = {k: i for i, k in enumerate(keys)}
    pks = [s["key"] for s in snap["stages"]]
    ok = {pk: [0] * 24 for pk in pks}
    for h, c, pk, st, n in snap["hours"]:
        i = idx.get(h)
        if i is None or st != "OK" or pk not in ok:
            continue
        if c is None and pk != "pdi" and not snap.get("count_unassigned"):
            continue        # the same rule as the dashboard's graph: a barcode of no customer counts only if set so
        ok[pk][i] += n
    ds = d.date().isoformat()
    plan = {pk: round(sum((p.get("by_stage") or {"module": p["plan"]}).get(pk, 0) or 0
                          for p in snap["plans"] if p["date"] == ds), 3) for pk in pks}
    made = datetime.fromisoformat(snap["made"])
    now_i = int((made - start).total_seconds() // 3600)         # the hour running now; <0 = not begun, >=24 = finished
    out = {"ready": True, "date": ds, "hours": [k[-2:] for k in keys], "now_i": now_i,
           "stages": [{**s, "color": COLORS.get(s["key"], "#5d6b78")} for s in snap["stages"]],
           "ok": ok, "plan_day": plan, **meta(snap)}
    t = snap.get("tracker")
    if t:
        jph, k2s = t["jph"], {v: k for k, v in t["stage_key"].items()}
        planned = ds in t["plan_days"]
        rows = {}
        for pk in pks:
            st = k2s.get(pk)
            j = jph.get(st) or 0
            cells = []
            for i in range(24):
                h0 = start + timedelta(hours=i)
                codes = []
                for r in t["loss"]:
                    if r.get("stage") != st or not r.get("date") or not r.get("from"):
                        continue
                    try:
                        t0 = datetime.strptime(r["date"] + " " + r["from"], "%Y-%m-%d %H:%M")
                    except ValueError:
                        continue
                    c = r.get("code") or "(no code)"
                    if h0 <= t0 < h0 + timedelta(hours=1) and c not in codes:
                        codes.append(c)
                mins = round(max(0.0, 60 - ok[pk][i] * 60 / j)) if (planned and j > 0) else 0
                cells.append({"min": mins if i < now_i else None, "codes": codes})
            rows[pk] = {"short": st, "jph": j, "cells": cells}
        out["loss"] = {"planned": planned, "rows": rows, "incomplete": made < start + timedelta(hours=30),
                       "codes": {c["code"]: c for c in t["codes"]}}
    return out


def date_of(x):
    return datetime.strptime(x, "%Y-%m-%d").date()


def meta(snap):
    made = datetime.fromisoformat(snap["made"])
    age = int(time.time() - DATA["got"])
    return {"made": snap["made"], "age_s": age, "late": age > LATE_MIN * 60, "line": snap.get("line", "Pack-1"),
            "customers": sorted({p["customer"] for p in snap["plans"] if p.get("customer")}),
            "first_day": (made.date() - timedelta(days=snap.get("days", 31) - 1)).isoformat(),
            "last_day": made.date().isoformat()}


@app.get("/api/status")
def status():
    return {"ready": False} if not DATA["snap"] else {"ready": True, **meta(DATA["snap"])}

"""Nash Energy mobile app (runs on Render).

The dashboard on the master PC sends the Pack-1 production numbers here every 5 minutes (POST /api/push, with the
secret key in the X-Push-Key header). Phones open the page and read /api/summary. Nothing here reads the factory
network, and nothing here can change anything on the master PC.

Pack 2 and Pack 3 Noida work by hand: their staff upload Excel files here (excel.py reads them, store.py keeps them,
lines.py turns them into the same snapshot Pack 1 sends). Every read endpoint takes line=pack1 | pack2 | noida and needs a signed-in ID that may see it.

Settings (Render -> Environment):
    PUSH_KEY          the secret key; the same text as "key" in C:\\QualityDashboardData\\cloud.json on the master PC
    DATABASE_URL      Postgres address, where the Pack 2 / Noida uploads are kept
    ADMIN_PASSWORD    the admin's first password (auth.py); the admin sets the others in the app
    TENANT_ID, CLIENT_ID, CLIENT_SECRET, SENDER_EMAIL, MAIL_TO    the Aftersales ticket mails (mailer.py)
"""
import os, json, gzip, hmac, time, tempfile
from datetime import datetime, timedelta
from collections import Counter
from fastapi import FastAPI, Request, Response, HTTPException, Body
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import aftersales, auth, excel, lines, store

BASE = os.path.dirname(os.path.abspath(__file__))
KEY = os.environ.get("PUSH_KEY", "").strip()
SAVE = os.environ.get("DATA_FILE") or os.path.join(tempfile.gettempdir(), "nash_latest.json")
MAX_BYTES = 40 * 1024 * 1024
DAY_H = 6              # a production day starts at 6 AM and ends at the next 6 AM
LATE_MIN = 15        # older than this = "the master PC has not sent data"

DATA = {"snap": None, "got": None}
try:                    # after a restart, use the last data until the master PC sends again (at most 5 minutes)
    with open(SAVE, encoding="utf-8") as f:
        _s = json.load(f)
    DATA.update(snap=_s["snap"], got=_s["got"])
except Exception:
    pass

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=os.path.join(BASE, "static")), name="static")
app.include_router(aftersales.router)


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


# ---------------------------------------------------------------- Pack 2 / Pack 3 Noida: built from their uploads
MAX_UPLOAD = 10 * 1024 * 1024
BUILT = {}                  # line -> ((minute, upload ids), snapshot)


def get_snap(line):
    if line == "pack1":
        return DATA["snap"]
    plant(line)
    try:
        ups = store.uploads(line)
    except Exception as e:
        print("database:", e)
        raise HTTPException(503, "Cannot reach the database. Try again in a minute.")
    key = (int(time.time() // 60), tuple(u["id"] for u in ups))
    if BUILT.get(line, (None,))[0] != key:
        BUILT[line] = (key, lines.snapshot(line, ups))
    return BUILT[line][1]


def plant(line):
    if line not in excel.PLANTS:
        raise HTTPException(404, "No such plant.")


def check_upload(req, line):
    plant(line)
    auth.need_upload(req, line)


# ---------------------------------------------------------------- sign-in
@app.post("/api/login")
def login(response: Response, body: dict = Body(...)):
    user = str(body.get("id", "")).strip().lower()
    token = auth.login(user, str(body.get("password", "")))
    response.set_cookie(auth.COOKIE, token, max_age=auth.DAYS * 86400, httponly=True, samesite="lax",
                        secure=bool(os.environ.get("RENDER")))
    return {"ok": True}


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(req: Request):
    return auth.current(req)


@app.get("/api/users")
def users(req: Request):
    auth.need_admin(req)
    return [{"id": k, "label": v["label"], "set": bool(store.user(k))} for k, v in auth.USERS.items()]


@app.post("/api/users/{user}/password")
def user_password(user: str, req: Request, response: Response, body: dict = Body(...)):
    auth.need_admin(req)
    pw = str(body.get("password", ""))
    if user not in auth.USERS:
        raise HTTPException(404, "No such ID.")
    if len(pw) < auth.MIN_LEN or pw != pw.strip():
        raise HTTPException(400, f"The password needs at least {auth.MIN_LEN} characters, with no space at the start or end.")
    auth.set_password(user, pw)
    if user == "admin":                            # keep the admin who did this signed in
        token = auth.login(user, pw)
        response.set_cookie(auth.COOKIE, token, max_age=auth.DAYS * 86400, httponly=True, samesite="lax",
                            secure=bool(os.environ.get("RENDER")))
    return {"ok": True}


@app.post("/api/lines/{line}/upload")
async def upload(line: str, req: Request, kind: str, name: str = "file.xlsx"):
    check_upload(req, line)
    parse = {"data": lambda b: excel.parse_data(b, line), "tracker": excel.parse_tracker, "iqc": excel.parse_iqc}.get(kind)
    if not parse:
        raise HTTPException(400, "Unknown kind of file.")
    raw = await req.body()
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "The file is too big (over 10 MB).")
    try:
        body, errors = parse(raw)
    except Exception as e:
        print("upload:", type(e).__name__, e)
        raise HTTPException(400, "The file could not be read. Use the template from this page.")
    if errors:
        return {"ok": False, "errors": list(errors), "more": len(errors) >= excel.MAX_ERRORS}
    store.add(line, kind, name[:120], excel.now_ist().isoformat(timespec="seconds"), body)
    count = {"data": lambda: {k: len(v) for k, v in body.items() if v},
             "tracker": lambda: {"plan rows": len(body["plan"]), "loss entries": len(body["loss"])},
             "iqc": lambda: {"cells": len(body["rows"])}}[kind]()
    return {"ok": True, "count": count}


@app.get("/api/lines/{line}/uploads")
def upload_list(line: str, req: Request):
    check_upload(req, line)
    ups = store.uploads(line)
    limits = next((u["body"] for u in reversed(ups) if u["kind"] == "limits"), {"min": None, "max": None})
    return {"uploads": [{k: u[k] for k in ("id", "kind", "name", "at")} for u in reversed(ups) if u["kind"] != "limits"][:100],
            "limits": limits}


@app.post("/api/lines/{line}/uploads/{ident}/delete")
def upload_delete(line: str, ident: int, req: Request):
    check_upload(req, line)
    if not store.delete(line, ident):
        raise HTTPException(404, "That upload is not there any more.")
    return {"ok": True}


@app.post("/api/lines/{line}/limits")
def set_limits(line: str, req: Request, min: float, max: float):
    check_upload(req, line)
    if not 0 < min < max < 100000:
        raise HTTPException(400, "The minimum Ah must be above 0 and below the maximum.")
    store.add(line, "limits", "Ah limits", excel.now_ist().isoformat(timespec="seconds"), {"min": min, "max": max})
    return {"ok": True}


def hour(x, name):
    try:
        return datetime.strptime(x, "%Y-%m-%dT%H")
    except (TypeError, ValueError):
        raise HTTPException(400, f"Bad {name} time.")


@app.get("/api/summary")
def summary(req: Request, start: str, end: str, customer: str = "all", line: str = "pack1"):
    """Stage | OK | NG | Total / Planned | Efficiency for start <= hour < end (whole hours), like the dashboard's Home.
    Planned = the plan rows of every date the range touches."""
    auth.need_view(req, line)
    snap = get_snap(line)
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
    # A production day runs 6 AM to the next 6 AM and belongs to the date it starts on (like the dashboard's pday()),
    # so yesterday 6 AM to today 6 AM is ONE day (one plan row), not two calendar dates.
    first = (s - timedelta(hours=DAY_H)).date().isoformat()
    last = (e - timedelta(minutes=1) - timedelta(hours=DAY_H)).date().isoformat()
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


GRAPH_PLAN_DAY = 240   # plan line of "Output so far, hour by hour", whatever the Planner says (= 10 per hour)
COLORS = {"module": "#2a6fdb", "pack": "#e08a1e", "testing": "#1f9d63", "pdi": "#8e44ad"}   # as in the daily mails


@app.get("/api/day")
def day(req: Request, date: str, line: str = "pack1"):
    """One production day (date 06:00 to the next day 06:00), all customers: OK in each hour per stage, for the
    "Output so far, hour by hour" graph, and its plan: always GRAPH_PLAN_DAY a day (10 an hour), not the Planner's."""
    auth.need_view(req, line)
    snap = get_snap(line)
    if not snap:
        return {"ready": False}
    try:
        d = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(400, "Bad date.")
    start = d.replace(hour=6)
    ok = ok_hours(snap, start)
    ds = d.date().isoformat()
    plan = {pk: GRAPH_PLAN_DAY for pk in ok}        # the graph's plan line: always 240 a day (10 an hour), every stage
    if snap.get("manual"):                          # Pack 2 / Noida: Jobs / hour x Hours / day of their own tracker
        target = (snap.get("tracker") or {}).get("day_target") or {}
        k2s = {v: k for k, v in (snap.get("tracker") or {}).get("stage_key", {}).items()}
        plan = {pk: target.get(k2s.get(pk), 0) for pk in ok}
    made = datetime.fromisoformat(snap["made"])
    now_i = int((made - start).total_seconds() // 3600)         # the hour running now; <0 = not begun, >=24 = finished
    return {"ready": True, "date": ds, "hours": [(start + timedelta(hours=i)).strftime("%H") for i in range(24)],
            "now_i": now_i, "stages": stage_list(snap), "ok": ok, "plan_day": plan, **meta(snap)}


def ok_hours(snap, start):
    """OK per stage in each of the 24 hours from start, all customers (the dashboard graph's rule: a barcode of no
    customer counts only when the dashboard is set to count those; PDI scans always count)."""
    keys = {(start + timedelta(hours=i)).strftime("%Y-%m-%dT%H"): i for i in range(24)}
    ok = {s["key"]: [0] * 24 for s in snap["stages"]}
    for h, c, pk, st, n in snap["hours"]:
        i = keys.get(h)
        if i is None or st != "OK" or pk not in ok:
            continue
        if c is None and pk != "pdi" and not snap.get("count_unassigned"):
            continue
        ok[pk][i] += n
    return ok


def stage_list(snap):
    k2s = {v: k for k, v in (snap.get("tracker") or {}).get("stage_key", {}).items()}
    return [{**s, "color": COLORS.get(s["key"], "#5d6b78"), "short": k2s.get(s["key"], s["name"])} for s in snap["stages"]]


BLOCK_H = 4             # the mail's blocks: 6-10 AM, 10 AM-2 PM, 2-6 PM, 6-10 PM, 10 PM-2 AM, 2-6 AM


@app.get("/api/lossreport")
def lossreport(req: Request, line: str = "pack1"):
    """The Daily Loss Report, like the 6:10 AM mail: the two production days before the last 6 AM (by the master PC's
    clock), oldest first. Each day: OK per hour per stage (for the chart), Jobs / hour, whether the day has plan rows,
    and per stage and 4-hour block the minutes lost (4 x 60 - OK x 60 / Jobs per hour, never below 0, only on days with
    plan rows) with the loss codes whose From time is in the block."""
    auth.need_view(req, line)
    snap = get_snap(line)
    if not snap:
        return {"ready": False}
    t = snap.get("tracker")
    if not t:
        return {"ready": True, "old_pc": True, **meta(snap)}
    made = datetime.fromisoformat(snap["made"])
    last6 = made.replace(hour=6, minute=0, second=0, microsecond=0)
    if made < last6:
        last6 -= timedelta(days=1)
    stages, k2s = stage_list(snap), {v: k for k, v in t["stage_key"].items()}
    loss = []
    for r in t["loss"]:
        try:
            loss.append((r.get("stage"), datetime.strptime(r["date"] + " " + r["from"], "%Y-%m-%d %H:%M"), r.get("code") or "(no code)"))
        except (KeyError, TypeError, ValueError):
            pass
    days = []
    for back in (2, 1):
        start = last6 - timedelta(days=back)
        ds = start.date().isoformat()
        ok, planned = ok_hours(snap, start), ds in t["plan_days"]
        rows = {}
        for s in stages:
            st, pk = k2s.get(s["key"]), s["key"]
            jph = t["jph"].get(st) or 0
            blocks = []
            for b in range(24 // BLOCK_H):
                b0 = start + timedelta(hours=b * BLOCK_H)
                made_b = sum(ok[pk][b * BLOCK_H:(b + 1) * BLOCK_H])
                mins = max(0.0, BLOCK_H * 60 - made_b * 60 / jph) if (planned and jph > 0) else 0.0
                codes = []
                for lst, t0, c in loss:
                    if lst == st and b0 <= t0 < b0 + timedelta(hours=BLOCK_H) and c not in codes:
                        codes.append(c)
                blocks.append({"min": round(mins), "codes": codes})
            rows[pk] = {"jph": jph, "blocks": blocks}
        days.append({"date": ds, "start": start.isoformat(timespec="minutes"), "planned": planned, "ok": ok, "rows": rows,
                     "incomplete": made < start + timedelta(hours=30)})
    return {"ready": True, "days": days, "stages": stages, "codes": t["codes"], **meta(snap)}


@app.get("/api/qc")
def qc_analysis(req: Request, start: str, end: str, kind: str = "cells", q: str = "", page: int = 1, size: int = 200, line: str = "pack1"):
    """In-process QC Analysis like the PC (Pack-1 -> Quality -> Analysis), for start <= time < end (whole hours):
    kind=cells: Cell analysis, cells by their Sorting test time, with K avg / min / max and the count of sorted cells
    that have no Incoming QC data. kind=modules: Module analysis, modules by first seen. Oldest first, 'size' rows a page.
    q = part of a Cell No. (cells) or of a Module ID, PWO, model or one of its cells (modules), like the PC's search."""
    auth.need_view(req, line)
    snap = get_snap(line)
    if not snap:
        return {"ready": False}
    qd = snap.get("qc")
    if not qd:
        return {"ready": True, "old_pc": True, **meta(snap)}
    if qd.get("error"):
        return {"ready": True, "error": qd["error"], **meta(snap)}
    s, e = hour(start, "start"), hour(end, "end")
    if e <= s:
        raise HTTPException(400, "The end must be after the start.")
    a, b = s.isoformat(timespec="seconds"), e.isoformat(timespec="seconds")
    q = (q or "").strip().upper()
    size = max(1, min(size, 1000))
    out = {"ready": True, "days": qd["days"], "from": qd["from"], "built": qd.get("built"), "plant": qd.get("plant", ""),
           "sorted": qd.get("sorted", True), **meta(snap)}
    if kind == "modules":
        rows = [m for m in qd["modules"] if a <= m[0] < b and (not q or q in m[10])]
        keys = ("first", "module", "time", "vmax", "vmin", "dv", "d_acir", "d_acir_note", "d_eol", "d_eol_note")
        conv = lambda m: dict(zip(keys, m[:10]))
    else:
        rows = [c for c in qd["cells"] if a <= c[0] < b and (not q or q in c[1].upper())]
        ks = [c[2] for c in rows if c[2] is not None]
        out["stats"] = {"n": len(ks), **({"avg": round(sum(ks) / len(ks), 4), "min": round(min(ks), 4), "max": round(max(ks), 4)} if ks else {})}
        a16, b16 = a[:16], b[:16]
        out["missing"] = None if q else sum(n for t, n in qd["missing"].items() if a16 <= t < b16)
        keys = ("time", "cell", "k", "note", "dir", "dir_note")
        conv = lambda c: dict(zip(keys, c))
    pages = max(1, -(-len(rows) // size))
    page = max(1, min(page, pages))
    out.update(kind=kind, total=len(rows), page=page, pages=pages, rows=[conv(r) for r in rows[(page - 1) * size: page * size]])
    return out


WIP_ORDER = ["MA", "ACIR", "EOL", "TEST", "PDI"]


@app.get("/api/wip")
def wip(req: Request, start: str, end: str, customer: str = "all", gap: str = "", page: int = 1, size: int = 50, line: str = "pack1"):
    """WIP like the PC's Pack-1 -> WIP page, for packs that STARTED (first seen at any station) in start <= t < end
    (whole hours): how many reached each stage, and the WIP (and NG / Hold) in each gap between two stages.
    gap = 'MA' / 'ACIR' / 'EOL' / 'TEST': also the packs waiting in the gap after that stage, longest waiting first.
    Waiting = from the pack's last record at its stage to the time the master PC sent the data."""
    auth.need_view(req, line)
    snap = get_snap(line)
    if not snap:
        return {"ready": False}
    w = snap.get("wip")
    if not w:
        return {"ready": True, "old_pc": True, **meta(snap)}
    if w.get("error"):
        return {"ready": True, "error": w["error"], **meta(snap)}
    s, e = hour(start, "start"), hour(end, "end")
    if e <= s:
        raise HTTPException(400, "The end must be after the start.")
    a, b = s.isoformat(timespec="seconds"), e.isoformat(timespec="seconds")
    all_ = customer in ("", "all")
    made = datetime.fromisoformat(snap["made"])
    rows = [p for p in w["packs"] if a <= p[3] < b and (all_ or p[2] == customer)]
    pos = {k: i for i, k in enumerate(WIP_ORDER)}
    reached = {k: sum(1 for p in rows if pos[p[4]] >= i) for i, k in enumerate(WIP_ORDER)}
    gaps = [{"from": f, "to": t, "wip": sum(1 for p in rows if p[4] == f), "hold": sum(1 for p in rows if p[4] == f and p[5])}
            for f, t in w["gaps"]]
    out = {"ready": True, "stages": w["stages"], "from": w["from"], "reached": reached, "gaps": gaps,
           "wip": sum(g["wip"] for g in gaps), "hold": sum(g["hold"] for g in gaps), "offline": w.get("offline", []),
           "customers": sorted({p[2] for p in w["packs"] if p[2]}), **meta(snap)}
    if gap in pos and gap != "PDI":
        hrs = lambda p: round((made - datetime.fromisoformat(p[6])).total_seconds() / 3600, 1)
        ps = sorted((p for p in rows if p[4] == gap), key=lambda p: (-hrs(p), p[0]))
        size = max(1, min(size, 500))
        pages = max(1, -(-len(ps) // size))
        page = max(1, min(page, pages))
        keys = ("id", "pwo", "customer", "start", "at", "hold", "since", "acir", "eol", "test", "ah", "missed")
        out.update(gap=gap, total=len(ps), page=page, pages=pages,
                   packs=[{**dict(zip(keys, p)), "hours": hrs(p)} for p in ps[(page - 1) * size: page * size]])
    return out


def date_of(x):
    return datetime.strptime(x, "%Y-%m-%d").date()


def meta(snap):
    made = datetime.fromisoformat(snap["made"])
    if snap.get("manual"):                       # uploaded by hand: age = since the last upload, never "late"
        age, late = int((excel.now_ist() - datetime.fromisoformat(snap["uploaded"])).total_seconds()), False
    else:
        age = int(time.time() - DATA["got"])
        late = age > LATE_MIN * 60
    return {"made": snap["made"], "age_s": age, "late": late, "line": snap.get("line", "Pack-1"),
            "manual": bool(snap.get("manual")), "uploaded": snap.get("uploaded"),
            "customers": sorted({p["customer"] for p in snap["plans"] if p.get("customer")}),
            "first_day": (made.date() - timedelta(days=snap.get("days", 31) - 1)).isoformat(),
            "last_day": made.date().isoformat()}


@app.get("/api/status")
def status(req: Request, line: str = "pack1"):
    auth.need_view(req, line)
    snap = get_snap(line)
    return {"ready": False} if not snap else {"ready": True, **meta(snap)}

"""Turns the uploads of Pack 2 / Pack 3 Noida into the same snapshot the Pack-1 master PC sends, so the same screens and
endpoints work for all three. The rules are the office dashboard's (app.py: finals, projects, plan, WIP; qc.py: K, ΔV).
"""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, date
import excel

DAYS, QC_DAYS = 31, 7
RETEST_DAYS, PACK_RETEST_DAYS, PACK_MAX_TESTS = 2, 3, 5      # config.default.json of the office dashboard
SUMMARY = [("module", "Module Assembly", "counted at ACIR", "acir"), ("pack", "Pack Assembly", "EOL tester", "eol"),
           ("testing", "Testing", "all pack testers", "testing"), ("pdi", "PDI", "packs checked OK at PDI", "pdi")]
K2S = {"module": "MA", "pack": "PA", "testing": "TEST", "pdi": "PDI"}
WIP_STAGES = [("MA", "Module Assembly"), ("ACIR", "ACIR"), ("EOL", "EOL"), ("TEST", "Testing"), ("PDI", "PDI")]
WIP_GAPS = [("MA", "ACIR"), ("ACIR", "EOL"), ("EOL", "TEST"), ("TEST", "PDI")]
T = datetime.fromisoformat


def merge(uploads):
    """Later uploads replace rows with the same sheet, number, date and time. Plan: the newest tracker file."""
    data = {k: {} for k in excel.KEYS.values()}
    tracker, iqc, limits = None, {}, {"min": None, "max": None}
    for u in uploads:
        b = u["body"]
        if u["kind"] == "data":
            for sheet, rows in b.items():
                for r in rows:
                    data[sheet][(r.get("id") or r.get("cell"), r.get("station"), r["t"])] = r
        elif u["kind"] == "tracker":
            tracker = b
        elif u["kind"] == "iqc":
            for r in b["rows"]:
                iqc[r[2].upper()] = r
        elif u["kind"] == "limits":
            limits = b
    return {k: sorted(v.values(), key=lambda r: r["t"]) for k, v in data.items()}, tracker, iqc, limits


# ---------------------------------------------------------------- rules
def latest_wins(rows):
    """ACIR / EOL: the latest result wins within 2 production days (days that have data)."""
    idx = {d: i for i, d in enumerate(sorted({r["t"][:10] for r in rows}))}
    by, out = defaultdict(list), []
    for r in rows:
        by[r["id"]].append(r)
    for rs in by.values():
        ref = None
        for r in sorted(rs, key=lambda r: r["t"], reverse=True):
            if ref is None or idx[ref["t"][:10]] - idx[r["t"][:10]] > RETEST_DAYS - 1:
                out.append({**r, "s": r["res"]})
                ref = r
    return out


def pack_finals(rows, limits):
    """Testing: one result per pack, from its last test and the Ah limits; NG only after the 5th test."""
    lo, hi = limits.get("min"), limits.get("max")
    by, out = defaultdict(list), []
    for r in rows:
        by[r["id"]].append(r)
    for rs in by.values():
        rs.sort(key=lambda r: r["t"])
        last = rs[-1]
        n = sum(1 for r in rs if T(last["t"]) - T(r["t"]) <= timedelta(days=PACK_RETEST_DAYS))
        if lo is None or hi is None:
            s = "UNSET"
        elif lo <= last["ah"] <= hi:
            s = "OK"
        else:
            s = "NG" if n >= PACK_MAX_TESTS else "PENDING"
        out.append({**last, "s": s, "n": n, "runs": len(rs)})
    return out


def pdi_finals(rows):
    """A pack counts once at PDI: its first OK check. A pack never passed counts its last NG."""
    ok, ng = {}, {}
    for r in rows:
        if r["res"] == "OK":
            ok.setdefault(r["id"], {**r, "s": "OK"})
        else:
            ng[r["id"]] = {**r, "s": "NG"}
    return list(ok.values()) + [r for k, r in ng.items() if k not in ok]


def projects(tracker):
    """Plan rows become projects: customer = project name, PWO number = barcode start. A blank MA gets what is still free
    of that date's daily target (eff_ma in the office dashboard)."""
    if not tracker:
        return []
    s = tracker["settings"]["MA"]
    cap, used, out = s["jph"] * s["hours"], defaultdict(float), {}
    for r in tracker["plan"]:
        v = r["ma"] if r["ma"] is not None else max(0, cap - used[r["date"]])
        used[r["date"]] += v
        e = out.setdefault(r["so"], {"name": r["customer"] or r["so"], "pwo": r["so"], "plans": {}, "models": {}})
        e["plans"][r["date"]] = v
        e["models"][r["date"]] = r["product"]
    return list(out.values())


def customer_finder(ents):
    pl = sorted(((e["pwo"], e["name"]) for e in ents), key=lambda x: -len(x[0]))

    def find(bc):
        if not pl:
            return "All customers"
        return next((n for s, n in pl if bc.startswith(s)), None)
    return find, pl


# ---------------------------------------------------------------- the snapshot
def snapshot(line, uploads, now=None):
    """None when the plant has uploaded nothing yet."""
    real = [u for u in uploads if u["kind"] != "limits"]
    if not real:
        return None
    now = (now or excel.now_ist()).replace(microsecond=0)
    data, tracker, iqc, limits = merge(uploads)
    ents = projects(tracker)
    cust, pl = customer_finder(ents)
    lo = datetime.combine(now.date() - timedelta(days=DAYS - 1), datetime.min.time())
    finals = {"acir": latest_wins(data["acir"]), "eol": latest_wins(data["eol"]),
              "testing": pack_finals(data["testing"], limits), "pdi": pdi_finals(data["pdi"])}
    cnt = Counter()
    for pk, name, basis, src in SUMMARY:
        for r in finals[src]:
            if T(r["t"]) >= lo:
                cnt[(r["t"][:13], cust(r["id"]), pk, r["s"])] += 1
    first, last = lo.date().isoformat(), (now.date() + timedelta(days=14)).isoformat()
    plans = [{"date": d, "customer": e["name"], "pwo": e["pwo"], "model": e["models"].get(d, ""), "plan": v,
              "by_stage": {pk: v for pk in K2S}} for e in ents for d, v in sorted(e["plans"].items()) if first <= d <= last]
    trk = None
    if tracker:
        lfirst = (lo.date() - timedelta(days=1)).isoformat()
        trk = {"jph": {st: tracker["settings"][st]["jph"] for st in excel.STAGES},
               "day_target": {st: tracker["settings"][st]["jph"] * tracker["settings"][st]["hours"] for st in excel.STAGES},
               "stage_key": {v: k for k, v in K2S.items()},
               "plan_days": sorted({r["date"] for r in tracker["plan"] if r["date"] >= lfirst}),
               "loss": [{k: r[k] for k in ("date", "from", "to", "stage", "code")} for r in tracker["loss"] if r["date"] >= lfirst],
               "codes": tracker["codes"]}
    got = datetime.fromisoformat(max(u["at"] for u in real))
    return {"v": 1, "line": excel.PLANTS[line], "made": now.isoformat(), "days": DAYS, "manual": True, "uploaded": got.isoformat(),
            "stages": [{"key": pk, "name": name, "basis": basis} for pk, name, basis, _ in SUMMARY],
            "offline": {pk: [] for pk in K2S}, "plans": plans, "no_projects": not ents, "count_unassigned": False,
            "tracker": trk, "qc": qc(line, data, iqc, ents, now), "wip": wip(data, limits, cust, pl, now),
            "hours": [[h, c, pk, st, n] for (h, c, pk, st), n in sorted(cnt.items(), key=lambda x: (x[0][0], str(x[0][1]), x[0][2:]))]}


def wip(data, limits, cust, pl, now):
    """Where every pack is: the furthest stage it has a record of (office dashboard: wip_data)."""
    P = {}

    def add(b, st, t, s=None, **extra):
        x = P.setdefault(b, {k: None for k, _ in WIP_STAGES}).get(st)
        if x is None:
            P[b][st] = {"first": t, "last": t, "s": s, **extra}
        else:
            x["first"] = min(x["first"], t)
            if t >= x["last"]:
                x.update(last=t, s=s, **extra)

    for sheet in ("assembly", "welding"):
        for r in data[sheet]:
            add(r["id"], "MA", r["t"], "OK")
    for sheet, st in (("acir", "ACIR"), ("eol", "EOL")):
        for r in data[sheet]:
            add(r["id"], st, r["t"], r["res"])
    for r in pack_finals(data["testing"], limits):
        first = min(x["t"] for x in data["testing"] if x["id"] == r["id"])
        add(r["id"], "TEST", first, r["s"], ah=round(r["ah"], 2))
        add(r["id"], "TEST", r["t"], r["s"], ah=round(r["ah"], 2))
    pdi_ng = {}
    for r in pdi_finals(data["pdi"]):
        if r["s"] == "OK":
            add(r["id"], "PDI", r["t"], "OK")
        else:                                    # failed PDI: still waiting in front of PDI, on hold
            pdi_ng[r["id"]] = r["t"]
            P.setdefault(r["id"], {k: None for k, _ in WIP_STAGES})
    order = [k for k, _ in WIP_STAGES]
    lo = datetime.combine(now.date() - timedelta(days=DAYS - 1), datetime.min.time()).isoformat()
    sos = [s for s, _ in pl]
    packs, left = [], 0
    for b, x in P.items():
        seen = [k for k in order if x[k]]
        if b in pdi_ng and "TEST" not in seen:
            x["TEST"] = {"first": pdi_ng[b], "last": pdi_ng[b], "s": None}
            seen = [k for k in order if x[k]]
        t0 = min(x[k]["first"] for k in seen)
        if t0 < lo:
            continue
        c = cust(b)
        if c is None:
            left += 1
            continue
        top = max(order.index(k) for k in seen)
        at = order[top]
        hold = (at in ("ACIR", "EOL", "TEST") and x[at]["s"] in ("NG", "PENDING")) or (at == "TEST" and b in pdi_ng)
        since = max(x[at]["last"], pdi_ng.get(b, "")) if at == "TEST" else x[at]["last"]
        g = lambda k, f: (x[k] or {}).get(f)
        pwo = next((s for s in sos if b.startswith(s)), b[:-4])
        packs.append([b, pwo, c, t0, at, hold, since, g("ACIR", "s"), g("EOL", "s"), g("TEST", "s"), g("TEST", "ah"),
                      [order[i] for i in range(top) if not x[order[i]]]])
    return {"from": lo[:16], "stages": [{"key": k, "name": n} for k, n in WIP_STAGES],
            "gaps": [list(g) for g in WIP_GAPS], "left_out": left, "offline": [], "packs": packs}


def qc(line, data, iqc, ents, now):
    """Cell analysis: K = (Supplier OCV - Sorting OCV) / days (mV/day), ΔIR = Sorting IR - Supplier IR, from each cell's
    last Sorting test. Module analysis: ΔV of its cells, ACIR - sum of cell IR, EOL - ACIR."""
    lo = datetime.combine(now.date() - timedelta(days=QC_DAYS - 1), datetime.min.time()).isoformat()
    sorted_ = {r["cell"]: r for r in data["sorting"]}                  # rows are in time order: the last one stays
    mv = lambda v: v if abs(v) > 100 else v * 1000
    cells, missing = [], Counter()
    for c, r in sorted(sorted_.items(), key=lambda x: x[1]["t"]):
        if r["t"] < lo:
            continue
        s = iqc.get(c)
        if not s:
            missing[r["t"][:16]] += 1
            continue
        days = (T(r["t"]).date() - excel.to_date(s[3])).days
        k, note = None, ""
        if days == 0:
            note = "Same day, cannot divide by 0"
        elif days < 0:
            note = "Sorting date is before the supplier date"
        else:
            k = round((mv(float(s[4])) - mv(r["ocv"])) / days, 4)
        cells.append([r["t"], c, k, note, round(r["ir"] - float(s[5]), 4), ""])
    mods = {}
    for r in data["assembly"]:                                          # first seen = first time; cells = latest row
        m = mods.setdefault(r["id"], {"first": r["t"]})
        m["cells"] = r["cells"]
    acir = {r["id"]: r for r in data["acir"]}                           # last run of each
    eol = {r["id"]: r for r in data["eol"]}
    rows = []
    for b, m in sorted(mods.items(), key=lambda x: x[1]["first"]):
        if m["first"] < lo:
            continue
        got = [sorted_[c] for c in m["cells"] if c in sorted_]
        v = [x["ocv"] for x in got]
        miss = len(m["cells"]) - len(got)
        a, e = acir.get(b), eol.get(b)
        d1 = round(a["r"] - sum(x["ir"] for x in got), 4) if a and not miss else None
        d2 = round(e["r"] - a["r"], 4) if a and e else None
        e1 = "" if d1 is not None else "No ACIR test" if not a else f"IR missing for {miss} of {len(m['cells'])} cells"
        e2 = "" if d2 is not None else "No ACIR test" if not a else "No EOL ACR test"
        pwo = next((x for x in ents if b.startswith(x["pwo"])), None)
        model = pwo["models"].get(m["first"][:10], "") if pwo else ""
        rows.append([m["first"], b, m["first"], max(v) if v else None, min(v) if v else None,
                     round(mv(max(v)) - mv(min(v)), 1) if v else None, d1, e1, d2, e2,
                     " ".join([b, pwo["pwo"] if pwo else "", model] + m["cells"]).upper()])
    return {"days": QC_DAYS, "from": lo[:16], "plant": excel.PLANTS[line], "built": None, "sorted": bool(data["sorting"]),
            "cells": cells, "missing": dict(missing), "modules": rows}

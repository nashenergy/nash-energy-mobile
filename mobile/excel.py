"""Reads and checks the three Excel files Pack 2 / Pack 3 Noida upload. Each parser returns (content, errors); errors are
{"sheet", "row", "problem"}. If there is any error nothing is saved.
  data    Plant_Data_Template.xlsx (one shift)
  tracker the Production Tracker workbook (plan, loss entries, loss codes), read like the Pack-1 dashboard reads it
  iqc     Incoming cell QC (supplier OCV / IR)
"""
import io, re
from datetime import datetime, date, time, timedelta

PLANTS = {"pack2": "Pack 2", "noida": "Pack 3 Noida"}
CELLS, POLES, LAST_ROW = 20, 40, 5001
STATIONS = ("Polarity Checking", "Laser Cleaning", "Laser Welding")
SHEETS = {
    "Cell Sorting": ["Date", "Time", "Cell No", "OCV (V)", "IR (mΩ)", "Result"],
    "Module Assembly": ["Date", "Time", "Module No"] + [f"Cell {i}" for i in range(1, CELLS + 1)],
    "Welding": ["Date", "Time", "Module No", "Station", "Result", "NG pole numbers"],
    "ACIR": ["Date", "Time", "Module No", "Voltage (V)", "Resistance (mΩ)", "Result"],
    "EOL": ["Date", "Time", "Module No", "Voltage (V)", "ACR (mΩ)", "Result"],
    "Testing": ["Date", "Time", "Pack No", "Tester", "Channel", "Discharge Ah"],
    "PDI": ["Date", "Time", "Pack No", "Result", "NG reason"],
}
KEYS = dict(zip(SHEETS, ("sorting", "assembly", "welding", "acir", "eol", "testing", "pdi")))
# pack barcodes, as on the Pack-1 line: BE00326J0049 or J26H0216
BARCODE = [re.compile(r"^BE[A-Z0-9]{10}$"), re.compile(r"^[A-Z]\d{2}[A-Z]\d{4}$")]
IQC_HDR = ["Plant Name", "Supplier Name", "Cell Serial No", "Date of data", "Supplier OCV", "Supplier IR", "Supplier Capacity"]
STAGES = ("MA", "PA", "TEST", "PDI")
MAX_ERRORS = 50


def valid_barcode(b):
    return any(r.match(b) for r in BARCODE)


def now_ist():
    """Indian time, whatever the server's clock is set to."""
    return datetime.utcnow() + timedelta(hours=5, minutes=30)


def norm(h):
    return " ".join(str(h or "").split()).lower()


def text(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%d-%m-%Y") if v.time() == time.min else v.strftime("%d-%m-%Y %H:%M:%S")
    if isinstance(v, date):
        return v.strftime("%d-%m-%Y")
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return str(int(v))
    return str(v).strip()


def to_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 20000 < v < 80000:
        return date(1899, 12, 30) + timedelta(days=int(v))
    s = str(v or "").strip()
    for f in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass


def to_time(v):
    if isinstance(v, datetime):
        return v.time()
    if isinstance(v, time):
        return v
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1:
        m = round(v * 1440) % 1440
        return time(m // 60, m % 60)
    s = str(v or "").strip().upper()
    for f in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p", "%I:%M:%S %p"):
        try:
            return datetime.strptime(s, f).time()
        except ValueError:
            pass


def to_num(v):
    if isinstance(v, bool):
        return None
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return x if 0 < x < 1e9 else None


class Errors(list):
    def add(self, sheet, row, problem):
        if len(self) < MAX_ERRORS:
            self.append({"sheet": sheet, "row": row, "problem": problem})


def open_book(data, errs):
    from openpyxl import load_workbook
    try:
        return load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        errs.add("", "", "This is not an Excel (.xlsx) file, or the file is damaged.")


# ---------------------------------------------------------------- the shift data file
def parse_data(data, line):
    errs, out = Errors(), {k: [] for k in KEYS.values()}
    wb = open_book(data, errs)
    if not wb:
        return out, errs
    sheets = {norm(n): n for n in wb.sheetnames}
    if "file info" not in sheets:
        errs.add("", "", "This file has no 'File Info' sheet. Download the new template from this page and use that.")
        return out, errs
    info = {norm(r[0]): (r[1] if len(r) > 1 else None)
            for r in wb[sheets["file info"]].iter_rows(values_only=True) if r and r[0]}
    plant = text(info.get("plant"))
    if norm(plant) != norm(PLANTS[line]):
        errs.add("File Info", 2, f"This file is for '{plant or 'no plant'}' but you are uploading to {PLANTS[line]}.")
        return out, errs
    shift, sdate, by = text(info.get("shift")).upper(), to_date(info.get("shift date")), text(info.get("filled by"))
    if shift not in ("A", "B", "C"):
        errs.add("File Info", 3, "Shift must be A, B or C.")
    if not sdate:
        errs.add("File Info", 4, "Shift date is missing or not a date.")
    if not by:
        errs.add("File Info", 5, "Filled by is empty.")
    latest = now_ist() + timedelta(hours=1)
    used_cells = {}
    for sheet, cols in SHEETS.items():
        if norm(sheet) not in sheets:
            errs.add(sheet, "", "This sheet is missing.")
            continue
        it = wb[sheets[norm(sheet)]].iter_rows(values_only=True)
        hdr = list(next(it, None) or [])
        extra = [norm(h) for h in hdr[len(cols):] if norm(h) not in ("", "cells entered")]
        if [norm(h) for h in hdr[:len(cols)]] != [norm(c) for c in cols] or extra:
            errs.add(sheet, 1, "The columns do not match the template. Expected: " + ", ".join(cols[:6]) +
                     (" ..." if len(cols) > 6 else ""))
            continue
        for n, raw in enumerate(it, start=2):
            v = list(raw[:len(cols)]) + [None] * (len(cols) - len(raw))
            if not any(text(x) for x in v):
                continue
            row = read_row(sheet, v, n, errs, latest, used_cells)
            if row:
                out[KEYS[sheet]].append(row)
    if not errs and not any(out.values()):
        errs.add("", "", "The file has no data rows.")
    return out, errs


def read_row(sheet, v, n, errs, latest, used_cells):
    before = len(errs)
    bad = lambda problem: errs.add(sheet, n, problem)
    d, t = to_date(v[0]), to_time(v[1])
    if not d or d.year < 2025:
        bad("Date is missing or not valid (use dd-mm-yyyy).")
    if t is None:
        bad("Time is missing or not valid (use 06:30).")
    when = datetime.combine(d, t.replace(microsecond=0)) if d and t is not None else None
    if when and when > latest:
        bad(f"{when:%d-%m-%Y %H:%M} is in the future.")
    row = {"t": when.isoformat() if when else ""}
    ident = text(v[2]).upper()

    def result(x):
        r = text(x).upper()
        if r not in ("OK", "NG"):
            bad("Result must be OK or NG.")
        return r

    def number(x, label):
        y = to_num(x)
        if y is None:
            bad(f"{label} is missing or not a number.")
        return y

    if sheet == "Cell Sorting":
        if not ident:
            bad("Cell No is empty.")
        row.update(cell=ident, ocv=number(v[3], "OCV"), ir=number(v[4], "IR"), res=result(v[5]))
        return row if len(errs) == before else None
    if not valid_barcode(ident):
        bad(f"'{ident}' is not a valid module / pack number (like BE00326J0049)." if ident else "Module / pack number is empty.")
    row["id"] = ident
    if sheet == "Module Assembly":
        cells = [text(x).upper() for x in v[3:]]
        filled = [c for c in cells if c]
        if len(filled) != CELLS:
            bad(f"{len(filled)} cell numbers; a module needs {CELLS}.")
        for c in filled:
            if used_cells.get(c, ident) != ident:
                bad(f"Cell {c} is also in module {used_cells[c]}.")
            used_cells[c] = ident
        if len(set(filled)) != len(filled):
            bad("The same cell number is typed twice in this row.")
        row["cells"] = filled
    elif sheet == "Welding":
        station = next((s for s in STATIONS if norm(s) == norm(v[3])), None)
        if not station:
            bad("Station must be " + ", ".join(STATIONS) + ".")
        res, poles = result(v[4]), [p for p in re.split(r"[,;\s]+", text(v[5])) if p]
        if res == "NG" and not poles:
            bad("NG needs the pole numbers.")
        if res == "OK" and poles:
            bad("Result is OK, so NG pole numbers must be empty.")
        if any(not (p.isdigit() and 1 <= int(p) <= POLES) for p in poles):
            bad(f"Pole numbers must be 1 to {POLES}, separated by commas.")
        row.update(station=station, res=res, poles=", ".join(poles))
    elif sheet in ("ACIR", "EOL"):
        row.update(v=number(v[3], "Voltage"), r=number(v[4], "Resistance" if sheet == "ACIR" else "ACR"), res=result(v[5]))
    elif sheet == "Testing":
        tester, ch = text(v[3]), text(v[4])
        if tester not in [str(i) for i in range(1, 11)]:
            bad("Tester must be 1 to 10.")
        if not ch.isdigit() or int(ch) < 1:
            bad("Channel must be a whole number.")
        row.update(tester=tester, ch=ch, ah=number(v[5], "Discharge Ah"))
    elif sheet == "PDI":
        res, why = result(v[3]), text(v[4])[:200]
        if res == "NG" and not why:
            bad("NG needs the reason.")
        row.update(res=res, why=why)
    return row if len(errs) == before else None


# ---------------------------------------------------------------- Production Tracker (plan + loss), as Pack-1 reads it
def parse_tracker(data):
    errs = Errors()
    out = {"plan": [], "loss": [], "codes": [], "settings": {s: {"jph": 10, "hours": 24} for s in STAGES}}
    wb = open_book(data, errs)
    if not wb:
        return out, errs
    sheets = {norm(n): n for n in wb.sheetnames}
    if "planning" not in sheets:
        errs.add("", "", "This file has no 'Planning' sheet. Use the Production Tracker workbook.")
        return out, errs

    def rows(name, width):
        for n, r in enumerate(wb[sheets[name]].iter_rows(values_only=True), start=1):
            yield n, list(r[:width]) + [None] * (width - len(r))

    seen = set()
    for n, r in rows("planning", 13):
        stage = text(r[9]).upper()
        if n > 1 and stage in STAGES:                        # the capacity table beside the plan (J:M)
            for i, k in ((10, "jph"), (11, "hours")):
                if to_num(r[i]) is not None:
                    out["settings"][stage][k] = to_num(r[i])
        if n == 1:
            continue
        d, so = to_date(r[0]), text(r[4]).upper()
        if not d and not so:
            continue
        if not d:
            errs.add("Planning", n, "The date is missing or not valid.")
        elif not so:
            errs.add("Planning", n, "The PWO number is missing.")
        elif (d, so) in seen:
            errs.add("Planning", n, f"{so} is already planned on {d:%d-%m-%Y}.")
        else:
            seen.add((d, so))
            ma = None if text(r[5]).startswith("=") else to_num(r[5])
            out["plan"].append({"date": d.isoformat(), "product": text(r[2])[:100], "customer": text(r[3])[:100], "so": so, "ma": ma})
    if "loss code entry" in sheets:
        for n, r in rows("loss code entry", 11):
            d = to_date(r[0])
            if n == 1 or not d:
                continue
            f, t = to_time(r[4]), to_time(r[5])
            out["loss"].append({"date": d.isoformat(), "so": text(r[1]).upper(), "stage": text(r[2]).upper(),
                                "from": f"{f:%H:%M}" if f is not None else "", "to": f"{t:%H:%M}" if t is not None else "",
                                "code": text(r[7]).upper(), "comment": text(r[10])[:500]})
    if "loss code definition" in sheets:
        for n, r in rows("loss code definition", 5):
            code = text(r[1]).upper()
            if n > 1 and code and code != "TOTAL":
                out["codes"].append({"code": code, "loss": text(r[2])[:100], "owner": text(r[3])[:100], "reasons": text(r[4])[:2000]})
    if not errs and not out["plan"]:
        errs.add("Planning", "", "No plan rows found.")
    return out, errs


# ---------------------------------------------------------------- Incoming cell QC
def parse_iqc(data):
    errs, rows, seen = Errors(), [], {}
    wb = open_book(data, errs)
    if not wb:
        return {"rows": rows}, errs
    it = wb.worksheets[0].iter_rows(values_only=True)
    hdr = list(next(it, None) or [])
    if [norm(h) for h in hdr[:len(IQC_HDR)]] != [norm(h) for h in IQC_HDR] or any(norm(h) for h in hdr[len(IQC_HDR):]):
        errs.add("", 1, "The columns do not match the Incoming QC template. Expected: " + " | ".join(IQC_HDR))
        return {"rows": rows}, errs
    for n, raw in enumerate(it, start=2):
        r = [text(v) for v in raw[:len(IQC_HDR)]]
        r += [""] * (len(IQC_HDR) - len(r))
        if not any(r):
            continue
        sn = r[2].upper()
        if not sn:
            errs.add("", n, "Cell Serial No is empty.")
        elif sn in seen:
            errs.add("", n, f"{sn} is also in row {seen[sn]}.")
        seen.setdefault(sn, n)
        if not to_date(r[3]):
            errs.add("", n, "Date of data is missing or not a date.")
        for i in (4, 5, 6):
            if to_num(r[i]) is None:
                errs.add("", n, f"{IQC_HDR[i]} is missing or not a number.")
        rows.append(r)
    if not rows and not errs:
        errs.add("", "", "The file has no data rows under the header.")
    return {"rows": rows}, errs

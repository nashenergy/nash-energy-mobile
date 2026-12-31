"""Aftersales tickets. The aftersales ID creates them; the entered details are then locked, and only the status, progress
and attachments can change. The admin can correct a locked detail, and the old value stays in the progress. The COO and
the admin can read. A mail goes to the customer and one to the company when a ticket is created (mailer.py).
"""
import re, html, urllib.parse
from fastapi import APIRouter, BackgroundTasks, Body, HTTPException, Request, Response
import auth, excel, mailer, store

router = APIRouter(prefix="/api/tickets")
STATUSES = ["Open", "In progress", "Solved"]
WARRANTY = ["In warranty", "Out of warranty"]
FIELDS = {                  # key: (name, longest, required)
    "customer": ("Customer", 120, True), "email": ("Customer mail ID", 200, True), "pack": ("Pack no.", 80, True),
    "age": ("Age (years)", 6, False), "cycles": ("Cycles", 9, False), "problem": ("Problem", 200, True),
    "details": ("Details", 4000, False), "warranty": ("Warranty", 20, True),
}
MAX_FILE = 5 * 1024 * 1024
SHOW = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "pdf": "application/pdf"}    # opened; others saved


def now():
    return excel.now_ist().isoformat(timespec="seconds")


def clean(key, value):
    name, longest, required = FIELDS[key]
    v = str(value if value is not None else "").strip()
    if key != "details":
        v = " ".join(v.split())
    if not v:
        if required:
            raise HTTPException(400, f"{name} is empty.")
    elif len(v) > longest:
        raise HTTPException(400, f"{name} is too long.")
    elif key == "email" and not re.fullmatch(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[A-Za-z]{2,}", v):
        raise HTTPException(400, "Customer mail ID is not a mail address. Enter one address.")
    elif key == "age" and not re.fullmatch(r"\d{1,2}(\.\d)?", v):
        raise HTTPException(400, "Age is a number of years, such as 2 or 1.5.")
    elif key == "cycles" and not v.isdigit():
        raise HTTPException(400, "Cycles is a whole number.")
    elif key == "warranty" and v not in WARRANTY:
        raise HTTPException(400, "Choose the warranty status.")
    return v


def one(ident):
    found = store.tickets(ident) if 0 < ident < 2**31 else []
    if not found:
        raise HTTPException(404, "No such ticket.")
    return found[0]


def send_mails(ident, which):
    t = one(ident)
    state = t["mail_state"]
    rows = [("Ticket no.", t["no"]), ("Customer", t["customer"]), ("Pack no.", t["pack"]), ("Problem", t["problem"]),
            ("Details", t["details"])]
    for k in which:
        if k == "customer":
            why = mailer.send([t["email"]], f"Your complaint is registered: {t['no']}", mailer.page(
                f"<p>Dear {html.escape(t['customer'])},</p><p>We have registered your complaint. Please quote the ticket "
                "number when you write to us about it.</p>", rows, "<p>Regards,<br>Nash Energy Aftersales</p>"))
        else:
            why = mailer.send(mailer.team(), f"New aftersales ticket {t['no']}: {t['customer']}", mailer.page(
                "<p>A new aftersales ticket has been created.</p>",
                rows + [("Customer mail ID", t["email"]), ("Age (years)", t["age"]), ("Cycles", t["cycles"]),
                        ("Warranty", t["warranty"])], ""))
        state[k] = {"ok": not why, "why": why, "at": now()}
        store.ticket_change(ident, mail=state)


@router.get("")
def ticket_list(req: Request):
    auth.need_tickets(req)
    return {"tickets": store.tickets()}


@router.post("")
def ticket_new(req: Request, later: BackgroundTasks, body: dict = Body(...)):
    me = auth.need_tickets(req, "edit")
    values = {k: clean(k, body.get(k)) for k in FIELDS}
    at = now()
    ident, no = store.ticket_add(f"P-{at[:4]}-{at[5:7]}-", values, at, {})
    store.ticket_change(ident, log=(at, me["id"], "Ticket created."))
    later.add_task(send_mails, ident, ["customer", "team"])
    return {"id": ident, "no": no}


@router.post("/{ident}/status")
def ticket_status(ident: int, req: Request, body: dict = Body(...)):
    me = auth.need_tickets(req, "edit")
    t, status = one(ident), body.get("status")
    if status not in STATUSES:
        raise HTTPException(400, "No such status.")
    if status != t["status"]:
        store.ticket_change(ident, status=status, log=(now(), me["id"], f"Status: {t['status']} → {status}"))
    return one(ident)


@router.post("/{ident}/progress")
def ticket_progress(ident: int, req: Request, body: dict = Body(...)):
    me = auth.need_tickets(req, "edit")
    one(ident)
    text = str(body.get("text", "")).strip()
    if not 0 < len(text) <= 4000:
        raise HTTPException(400, "Write the update (up to 4000 characters).")
    store.ticket_change(ident, log=(now(), me["id"], text))
    return one(ident)


@router.post("/{ident}/correct")
def ticket_correct(ident: int, req: Request, body: dict = Body(...)):
    me = auth.need_tickets(req, "fix")
    t, key = one(ident), body.get("field")
    if key not in FIELDS:
        raise HTTPException(400, "That cannot be corrected.")
    value = clean(key, body.get("value"))
    if value != t[key]:
        store.ticket_change(ident, body={**{k: t[k] for k in FIELDS}, key: value},
                            log=(now(), me["id"], f"Corrected {FIELDS[key][0]}: \"{t[key]}\" → \"{value}\""))
    return one(ident)


@router.post("/{ident}/mail")
def ticket_mail(ident: int, req: Request, later: BackgroundTasks):
    """Send again the mails that did not go."""
    auth.need_tickets(req, "edit")
    state = one(ident)["mail_state"]
    which = [k for k in ("customer", "team") if not state.get(k, {}).get("ok")]
    later.add_task(send_mails, ident, which)
    return {"ok": True}


@router.post("/{ident}/files")
async def ticket_file(ident: int, req: Request, name: str):
    me = auth.need_tickets(req, "edit")
    one(ident)
    name = re.sub(r'[\x00-\x1f\\/:*?"<>|]', "_", name).strip()[-120:] or "file"
    too_big = HTTPException(413, "The file is over 5 MB.")
    if int(req.headers.get("content-length") or 0) > MAX_FILE:
        raise too_big
    data = await req.body()
    if len(data) > MAX_FILE:
        raise too_big
    if not data:
        raise HTTPException(400, "The file is empty.")
    at = now()
    store.file_add(ident, name, at, me["id"], data)
    store.ticket_change(ident, log=(at, me["id"], f"Attached {name}"))
    return one(ident)


@router.get("/files/{ident}")
def ticket_download(ident: int, req: Request):
    auth.need_tickets(req)
    found = store.file_get(ident) if 0 < ident < 2**31 else None
    if not found:
        raise HTTPException(404, "No such file.")
    name, data = found
    kind = SHOW.get(name.rsplit(".", 1)[-1].lower())
    return Response(data, media_type=kind or "application/octet-stream", headers={
        "Content-Disposition": f"{'inline' if kind else 'attachment'}; filename*=UTF-8''{urllib.parse.quote(name)}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})

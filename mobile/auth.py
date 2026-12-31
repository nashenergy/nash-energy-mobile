"""Sign-in: fixed IDs, what each may see and change, passwords and the sign-in cookie.

Passwords are kept only as salted hashes (store.py). The admin's first password is the ADMIN_PASSWORD setting on Render;
the admin sets the others in the app. Changing ADMIN_PASSWORD later sets the admin password again (if it was forgotten).
The cookie holds  id.version.expiry.signature ; a new password raises the version, which signs that ID out everywhere.
"""
import os, hmac, time, hashlib, secrets
from fastapi import Request, HTTPException
import store

PLANTS = ["pack1", "pack2", "noida"]
USERS = {                       # id: what it may see / upload, and whether it manages passwords
    "coo":        {"label": "COO",                "view": PLANTS,    "upload": [],        "pages": [],             "admin": False},
    "admin":      {"label": "Admin",              "view": PLANTS,    "upload": [],        "pages": [],             "admin": True},
    "pack1":      {"label": "Pack 1",             "view": ["pack1"], "upload": [],        "pages": [],             "admin": False},
    "pack2":      {"label": "Pack 2",             "view": ["pack2"], "upload": ["pack2"], "pages": [],             "admin": False},
    "noida":      {"label": "Pack 3 Noida",       "view": ["noida"], "upload": ["noida"], "pages": [],             "admin": False},
    "cell":       {"label": "Cell",               "view": [],        "upload": [],        "pages": ["cell"],       "admin": False},
    "aftersales": {"label": "Aftersales",         "view": [],        "upload": [],        "pages": ["aftersales"], "admin": False},
}
TICKETS = {"aftersales": "edit", "coo": "view", "admin": "fix"}    # Aftersales tickets: fix = correct a locked detail
COOKIE, DAYS = "ne_session", 30
MIN_LEN, MAX_TRIES, LOCK_S = 8, 5, 300
_fails = {}                     # id -> [wrong tries in a row, locked until]


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200000).hex()


def matches(pw, stored):
    return bool(stored) and hmac.compare_digest(hash_pw(pw, stored.split("$")[0]), stored)


def need_database():
    if not store.READY:
        raise HTTPException(503, "No database is set up (DATABASE_URL), so nobody can sign in yet.")


def admin_from_settings():
    """ADMIN_PASSWORD on Render becomes the admin password when it is new or has been changed there."""
    env = os.environ.get("ADMIN_PASSWORD", "").strip()
    if not env or matches(env, store.meta("admin_env")):
        return
    set_password("admin", env)
    store.set_meta("admin_env", hash_pw(env))


def set_password(user, pw):
    old = store.user(user)
    store.save_user(user, hash_pw(pw), (old["ver"] + 1) if old else 1)
    _fails.pop(user, None)


def secret():
    s = store.meta("secret")
    if not s:
        store.set_meta("secret", secrets.token_hex(32))
        s = store.meta("secret")
    return s.encode()


def sign(text):
    return hmac.new(secret(), text.encode(), hashlib.sha256).hexdigest()


def login(user, pw):
    """The cookie value for a right password."""
    need_database()
    admin_from_settings()
    wrong = HTTPException(403, "Wrong ID or password.")
    if user not in USERS:
        time.sleep(0.5)
        raise wrong
    tries = _fails.setdefault(user, [0, 0])
    if time.time() < tries[1]:
        raise HTTPException(429, "Too many wrong passwords. Wait 5 minutes and try again.")
    row = store.user(user)
    if not row or not matches(pw, row["pw"]):
        tries[0] += 1
        if tries[0] >= MAX_TRIES:
            tries[0], tries[1] = 0, time.time() + LOCK_S
        time.sleep(0.5)
        raise wrong
    _fails.pop(user, None)
    text = f"{user}.{row['ver']}.{int(time.time()) + DAYS * 86400}"
    return f"{text}.{sign(text)}"


def current(req: Request):
    """The signed-in ID and its rights, or 401."""
    out = HTTPException(401, "Please sign in.")
    need_database()
    parts = req.cookies.get(COOKIE, "").split(".")
    if len(parts) != 4 or parts[0] not in USERS or not parts[2].isdigit():
        raise out
    user, ver, exp, sig = parts
    if not hmac.compare_digest(sig.encode(), sign(f"{user}.{ver}.{exp}").encode()) or int(exp) < time.time():
        raise out
    row = store.user(user)
    if not row or str(row["ver"]) != ver:
        raise out
    return {"id": user, **USERS[user], "tickets": TICKETS.get(user, "")}


def need_view(req, line):
    if line not in current(req)["view"]:
        raise HTTPException(403, "This ID may not see that plant.")


def need_upload(req, line):
    if line not in current(req)["upload"]:
        raise HTTPException(403, "This ID may not upload or change data for that plant.")


def need_tickets(req, right=None):
    """The signed-in ID, if it may see the tickets (and has the right asked for: "edit" or "fix")."""
    me = current(req)
    if not me["tickets"] or (right and me["tickets"] != right):
        raise HTTPException(403, "This ID may not do that with Aftersales tickets.")
    return me


def need_admin(req):
    if not current(req)["admin"]:
        raise HTTPException(403, "Only the admin can do this.")

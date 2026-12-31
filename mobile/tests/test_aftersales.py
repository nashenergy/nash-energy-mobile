"""Aftersales tickets, end to end, with a pretend mail sender (no real mail).   python tests/test_aftersales.py"""
import os, sys, tempfile, warnings
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
os.environ.update(UPLOAD_DB=os.path.join(TMP, "t.db"), DATA_FILE=os.path.join(TMP, "latest.json"), DATABASE_URL="",
                  ADMIN_PASSWORD="first-admin-pw", TENANT_ID="", CLIENT_ID="", CLIENT_SECRET="",
                  MAIL_TO="one@example.com, two@example.com")
sys.path.insert(0, ROOT)
warnings.filterwarnings("ignore")
from fastapi.testclient import TestClient
import main, auth, excel, mailer

SENT, FAIL = [], set()
real_send = mailer.send


def fake_send(to, subject, page):
    if FAIL & set(to):
        return "Could not reach Microsoft."
    SENT.append((to, subject, page))
    return ""


def client(user, pw=None):
    c = TestClient(main.app)
    r = c.post("/api/login", json={"id": user, "password": pw or user + "-password"})
    assert r.status_code == 200, (user, r.text)
    return c


def test():
    admin = client("admin", "first-admin-pw")
    for u in auth.USERS:
        if u != "admin":
            assert admin.post(f"/api/users/{u}/password", json={"password": u + "-password"}).status_code == 200
    a, coo = client("aftersales"), client("coo")
    new = {"customer": "Acme <b>", "email": "buyer@example.com", "pack": "PK-1", "age": "1.5", "cycles": "300",
           "problem": "Not charging", "details": "line one\nline two", "warranty": "In warranty"}

    # without mail settings the ticket is saved and the row says why no mail went
    mailer.send = real_send
    excel.now_ist = lambda: datetime(2026, 11, 30, 10, 0)
    assert a.post("/api/tickets", json=new).json()["no"] == "P-2026-11-01"
    t = a.get("/api/tickets").json()["tickets"][0]
    assert not t["mail_state"]["customer"]["ok"] and "not set up" in t["mail_state"]["team"]["why"]

    # send again, one mail failing, then only the failed one is sent
    mailer.send = fake_send
    FAIL.add("buyer@example.com")
    assert a.post(f"/api/tickets/{t['id']}/mail").status_code == 200
    assert [s[0] for s in SENT] == [["one@example.com", "two@example.com"]]
    FAIL.clear()
    a.post(f"/api/tickets/{t['id']}/mail")
    assert [s[0] for s in SENT][1:] == [["buyer@example.com"]]
    assert "Acme &lt;b&gt;" in SENT[1][2] and "<b>" not in SENT[1][2] and "P-2026-11-01" in SENT[1][1]

    # numbers count up in a month and start again the next; a new ticket mails both at once
    SENT.clear()
    assert a.post("/api/tickets", json=new).json()["no"] == "P-2026-11-02"
    assert len(SENT) == 2
    excel.now_ist = lambda: datetime(2026, 12, 1, 9, 0)
    made = a.post("/api/tickets", json=new).json()
    assert made["no"] == "P-2026-12-01"
    i = made["id"]

    # what is refused
    for bad in ({"customer": " "}, {"email": "a@b"}, {"email": "a@b.in, c@d.in"}, {"warranty": "maybe"}, {"cycles": "many"},
                {"age": "old"}, {"pack": "x" * 81}):
        assert a.post("/api/tickets", json={**new, **bad}).status_code == 400, bad
    assert len(a.get("/api/tickets").json()["tickets"]) == 3

    # status, progress, files: the details stay; solved can go back
    for status in ("In progress", "Solved", "In progress"):
        assert a.post(f"/api/tickets/{i}/status", json={"status": status}).json()["status"] == status
    assert a.post(f"/api/tickets/{i}/status", json={"status": "Gone"}).status_code == 400
    assert a.post(f"/api/tickets/{i}/progress", json={"text": "Visited site"}).status_code == 200
    assert a.post(f"/api/tickets/{i}/progress", json={"text": " "}).status_code == 400
    r = a.post(f"/api/tickets/{i}/files?name=../reply%20.html", content=b"<script>1</script>")
    f = r.json()["files"][0]
    d = coo.get(f"/api/tickets/files/{f['id']}")
    assert d.content == b"<script>1</script>" and d.headers["content-disposition"].startswith("attachment")
    assert d.headers["content-type"] == "application/octet-stream" and "/" not in f["name"]
    assert a.post(f"/api/tickets/{i}/files?name=big.jpg", content=b"x" * (5 * 1024 * 1024 + 1)).status_code == 413
    assert a.post("/api/tickets/999/progress", json={"text": "x"}).status_code == 404

    # only the admin corrects a detail, and the old value stays written
    fix = {"field": "pack", "value": "PK-9"}
    assert a.post(f"/api/tickets/{i}/correct", json=fix).status_code == 403
    assert coo.post(f"/api/tickets/{i}/correct", json=fix).status_code == 403
    assert admin.post(f"/api/tickets/{i}/correct", json={"field": "status", "value": "Open"}).status_code == 400
    t = admin.post(f"/api/tickets/{i}/correct", json=fix).json()
    assert t["pack"] == "PK-9" and t["customer"] == "Acme <b>" and t["status"] == "In progress"
    assert t["log"][-1]["text"] == 'Corrected Pack no.: "PK-1" → "PK-9"' and t["log"][-1]["who"] == "admin"

    # who may do what
    for c in (coo, admin):
        assert c.get("/api/tickets").status_code == 200
        assert c.post("/api/tickets", json=new).status_code == 403
        for path, body in (("status", {"status": "Open"}), ("progress", {"text": "x"}), ("mail", {})):
            assert c.post(f"/api/tickets/{i}/{path}", json=body).status_code == 403, path
        assert c.post(f"/api/tickets/{i}/files?name=a.txt", content=b"a").status_code == 403
    for u in ("pack1", "pack2", "noida", "cell"):
        assert client(u).get("/api/tickets").status_code == 403, u
    assert TestClient(main.app).get("/api/tickets").status_code == 401
    assert TestClient(main.app).get(f"/api/tickets/files/{f['id']}").status_code == 401
    print("aftersales checks passed")


if __name__ == "__main__":
    test()

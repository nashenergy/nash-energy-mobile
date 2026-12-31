"""Sign-in and the Pack 2 / Pack 3 Noida uploads, end to end, with numbers worked out by hand.   python tests/test_uploads.py [sample-folder]
Uses a throw-away SQLite file. With a folder name it also writes the sample Excel files there.
"""
import io, os, sys, json, gzip, tempfile, warnings
from datetime import timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
os.environ.update(UPLOAD_DB=os.path.join(TMP, "t.db"), DATA_FILE=os.path.join(TMP, "latest.json"), DATABASE_URL="",
                  PUSH_KEY="push", ADMIN_PASSWORD="first-admin-pw")
sys.path.insert(0, ROOT)
warnings.filterwarnings("ignore")
import openpyxl
from fastapi.testclient import TestClient
import main, excel, auth



def client(user=None, pw=None):
    c = TestClient(main.app)
    if user:
        r = c.post("/api/login", json={"id": user, "password": pw or user + "-password"})
        assert r.status_code == 200, (user, r.status_code, r.text)
    return c


def set_up_users():
    admin = client("admin", "first-admin-pw")
    for u in auth.USERS:
        if u != "admin":
            assert admin.post(f"/api/users/{u}/password", json={"password": u + "-password"}).status_code == 200
    return admin


ADMIN = set_up_users()
api, noida = client("pack2"), client("noida")
D = excel.now_ist().date() - timedelta(days=1)                       # the production day used: yesterday
M1, M2 = "BE00326J0001", "BE00326J0002"
CELLS = [f"CELL{i:04d}" for i in range(1, 41)]
at = lambda h, m=0: (D.strftime("%d-%m-%Y"), f"{h:02d}:{m:02d}")


def book(name):
    return openpyxl.load_workbook(os.path.join(ROOT, "static", name))


def raw(wb):
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def fill(ws, rows, start=2):
    for r, row in enumerate(rows, start):
        for c, v in enumerate(row, 1):
            ws.cell(row=r, column=c, value=v)


def data_file(plant="Pack 2", cells_m1=20, testing=((11, 100.0),)):
    wb = book("Plant_Data_Template.xlsx")
    for r, v in enumerate((plant, "A", D.strftime("%d-%m-%Y"), "Tester"), 2):
        wb["File Info"].cell(row=r, column=2, value=v)
    fill(wb["Cell Sorting"], [[*at(7), c, 3.290 if c == "CELL0001" else 3.300, 0.5, "OK"] for c in CELLS])
    fill(wb["Module Assembly"], [[*at(8), M1, *CELLS[:cells_m1]], [*at(8, 5), M2, *CELLS[20:]]])
    fill(wb["Welding"], [[*at(8, 30), M1, "Laser Welding", "OK", None]])
    fill(wb["ACIR"], [[*at(9), M1, 65.8, 12, "OK"], [*at(9), M2, 65.8, 30, "NG"], [*at(9, 30), M2, 65.8, 12, "OK"]])
    fill(wb["EOL"], [[*at(10), M1, 65.8, 12.5, "OK"]])
    fill(wb["Testing"], [[*at(h), M1, "1", 1, ah] for h, ah in testing])
    fill(wb["PDI"], [[*at(12), M1, "NG", "Label damaged"], [*at(13), M1, "OK", None]])
    return raw(wb)


def tracker_file():
    wb = book("Production_Tracker_blank.xlsx")
    fill(wb["Planning"], [[D, None, "PN-1", "Acme", "BE00326J", 4]])
    for c, v in zip("ABCEFH", (D, "BE00326J", "MA", "06:00", "08:00", "LC03")):
        wb["Loss Code Entry"][f"{c}2"] = v
    return raw(wb)


def iqc_file():
    wb = book("Incoming_QC_Template.xlsx")
    d = (D - timedelta(days=10)).strftime("%d-%m-%Y")
    fill(wb.worksheets[0], [["NE002", "Supplier", c, d, 3.310, 0.4, 100] for c in CELLS[:20]])
    return raw(wb)


def send(kind, body, line="pack2", c=None):
    return (c or api).post(f"/api/lines/{line}/upload", params={"kind": kind, "name": kind + ".xlsx"}, content=body)


def get(path, line="pack2", **q):
    r = {"pack2": api, "noida": noida, "pack1": ADMIN}[line].get("/api/" + path, params={"line": line, **q})
    assert r.status_code == 200, (path, r.status_code, r.text)
    return r.json()


DAY = {"start": f"{D}T06", "end": f"{D + timedelta(days=1)}T06"}
counts = lambda: {r["key"]: (r["OK"], r["NG"], r["plan"]) for r in get("summary", **DAY)["rows"]}


def test():
    assert get("summary", **DAY) == {"ready": False}
    for other in (client(), client("coo"), client("pack1"), noida, ADMIN):
        assert send("data", data_file(), c=other).status_code in (401, 403)
    r = send("data", data_file("Pack 3 Noida")).json()
    assert not r["ok"] and "Pack 3 Noida" in r["errors"][0]["problem"], r
    r = send("data", data_file(cells_m1=19)).json()
    assert not r["ok"] and r["errors"][0]["sheet"] == "Module Assembly" and "19 cell" in r["errors"][0]["problem"], r
    assert get("summary", **DAY) == {"ready": False}, "a refused file must save nothing"

    for kind, body in (("data", data_file()), ("tracker", tracker_file()), ("iqc", iqc_file())):
        r = send(kind, body)
        assert r.status_code == 200 and r.json()["ok"], (kind, r.text)
    # limits not set yet: the pack is not classified
    assert counts()["testing"][0] == 0
    assert api.post("/api/lines/pack2/limits", params={"min": 90, "max": 110}).status_code == 200
    want = {"module": (2, 0, 4), "pack": (1, 0, 4), "testing": (1, 0, 4), "pdi": (1, 0, 4)}
    assert counts() == want, counts()
    s = get("summary", **DAY)
    assert s["manual"] and not s["late"] and s["rows"][0]["pct"] == 50.0 and s["customers"] == ["Acme"]

    day = get("day", date=str(D))
    assert day["plan_day"]["module"] == 240 and sum(day["ok"]["module"]) == 2 and day["ok"]["module"][3] == 2

    loss = get("lossreport")
    block = next(d for d in loss["days"] if d["date"] == str(D))["rows"]["module"]["blocks"][0]
    assert block == {"min": 228, "codes": ["LC03"]}, block          # 6-10 AM: 2 made at 10 an hour = 240 - 2 x 6 min
    w = get("wip", start=f"{D}T00", end=f"{D + timedelta(days=1)}T00", gap="ACIR")
    assert w["reached"] == {"MA": 2, "ACIR": 2, "EOL": 1, "TEST": 1, "PDI": 1}, w["reached"]
    assert [p["id"] for p in w["packs"]] == [M2] and w["wip"] == 1 and w["hold"] == 0

    q = get("qc", kind="cells", **DAY)
    assert q["stats"] == {"n": 20, "avg": 1.05, "min": 1.0, "max": 2.0} and q["missing"] == 20, (q["stats"], q["missing"])
    assert q["rows"][0]["dir"] == 0.1
    m = {x["module"]: x for x in get("qc", kind="modules", **DAY)["rows"]}
    assert (m[M1]["dv"], m[M1]["d_acir"], m[M1]["d_eol"]) == (10.0, 2.0, 0.5), m[M1]
    assert m[M2]["dv"] == 0.0 and m[M2]["d_eol"] is None

    # the same file again changes nothing; a later retest outside the limits: NG only at the 5th test
    assert send("data", data_file()).json()["ok"] and counts() == want
    assert send("data", data_file(testing=((11, 100.0), (14, 50.0)))).json()["ok"]
    assert counts()["testing"][:2] == (0, 0) and get("summary", **DAY)["rows"][2]["pending"] == 1
    send("data", data_file(testing=((15, 50.0), (16, 50.0), (17, 50.0))))
    assert counts()["testing"][:2] == (0, 1), counts()

    ups = api.get("/api/lines/pack2/uploads").json()
    newest = [u["id"] for u in ups["uploads"] if u["kind"] == "data"][:2]
    for i in newest:
        assert api.post(f"/api/lines/pack2/uploads/{i}/delete").status_code == 200
    assert counts() == want, "deleting an upload takes its rows out again"

    # plants are separate, and Pack 1 still works from the master PC's push
    assert get("summary", "noida", **DAY) == {"ready": False}
    snap = {"v": 1, "line": "Pack-1", "made": excel.now_ist().isoformat(timespec="seconds"), "days": 31, "offline": {},
            "stages": [{"key": "module", "name": "Module Assembly", "basis": "x"}], "plans": [], "no_projects": True,
            "hours": [[f"{D}T09", "All customers", "module", "OK", 7]]}
    r = api.post("/api/push", content=gzip.compress(json.dumps(snap).encode()),
                 headers={"X-Push-Key": "push", "Content-Encoding": "gzip"})
    assert r.status_code == 200
    s = get("summary", "pack1", **DAY)
    assert s["rows"][0]["OK"] == 7 and not s["manual"]
    print("all checks passed")


def test_sign_in():
    sees = lambda c: [l for l in ("pack1", "pack2", "noida") if c.get("/api/status", params={"line": l}).status_code == 200]
    want = {"coo": 3, "admin": 3, "cell": 0, "aftersales": 0}
    for u in auth.USERS:
        c = ADMIN if u == "admin" else client(u)
        assert sees(c) == (["pack1", "pack2", "noida"] if want.get(u) == 3 else [] if want.get(u) == 0 else [u]), u
        assert c.get("/api/users").status_code == (200 if u == "admin" else 403), u
    assert sees(client()) == []
    for path in ("summary?start=2026-01-01T06&end=2026-01-02T06", "day?date=2026-01-01", "lossreport",
                 "qc?start=2026-01-01T06&end=2026-01-02T06", "wip?start=2026-01-01T06&end=2026-01-02T06"):
        assert client().get("/api/" + path).status_code == 401, path
        assert client("cell").get("/api/" + path).status_code == 403, path
    # a new password signs the ID out; a made-up cookie is refused; short passwords are refused
    old = client("coo")
    assert ADMIN.post("/api/users/coo/password", json={"password": "short"}).status_code == 400
    assert ADMIN.post("/api/users/coo/password", json={"password": "another-password"}).status_code == 200
    assert old.get("/api/me").status_code == 401 and client("coo", "another-password").get("/api/me").json()["id"] == "coo"
    fake = client()
    fake.cookies.set(auth.COOKIE, "admin.1.9999999999.abc")
    assert fake.get("/api/me").status_code == 401
    # the admin's own new password keeps them signed in, and the Render setting does not undo it
    assert ADMIN.post("/api/users/admin/password", json={"password": "my-own-password"}).status_code == 200
    assert ADMIN.get("/api/me").status_code == 200
    assert client().post("/api/login", json={"id": "admin", "password": "first-admin-pw"}).status_code == 403
    os.environ["ADMIN_PASSWORD"] = "changed-on-render"           # forgotten: change the setting
    client("admin", "changed-on-render")
    # five wrong passwords block the ID, even for the right one
    for _ in range(auth.MAX_TRIES):
        assert client().post("/api/login", json={"id": "cell", "password": "nope"}).status_code == 403
    assert client().post("/api/login", json={"id": "cell", "password": "cell-password"}).status_code == 429
    out = client("pack1")
    out.post("/api/logout")
    assert out.get("/api/me").status_code == 401
    print("sign-in checks passed")


if __name__ == "__main__":
    test()
    test_sign_in()
    if len(sys.argv) > 1:
        for name, body in (("sample_data.xlsx", data_file()), ("sample_tracker.xlsx", tracker_file()), ("sample_iqc.xlsx", iqc_file())):
            open(os.path.join(sys.argv[1], name), "wb").write(body)

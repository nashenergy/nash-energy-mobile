# Nash Energy mobile app

A phone-friendly page with Production, WIP and Quality for Pack 1, Pack 2 and Pack 3 Noida, and the Aftersales tickets. It runs on Render.
Pack 1: the dashboard on the master PC sends new numbers every 5 minutes. Pack 2 and Pack 3 Noida: their staff upload
Excel files. Nobody can reach the factory network or the master PC through this app.

## What is in this folder

| File | What it does |
|---|---|
| `main.py` | the app: takes the data from the master PC and answers the phones |
| `auth.py` | the sign-in IDs, what each may see, and passwords |
| `excel.py` | reads and checks the Pack 2 / Noida Excel files |
| `store.py` | keeps the uploads, passwords and tickets in the database |
| `aftersales.py` | the Aftersales tickets |
| `mailer.py` | sends the ticket mails through Microsoft |
| `lines.py` | works out Production, WIP and Quality from the uploads |
| `make_template.py` | rebuilds the blank Excel files in `static/` |
| `tests/` | checks with worked-out numbers: `python tests/test_uploads.py` |
| `static/` | the pages, colours, icons and blank Excel files the phone shows |
| `requirements.txt` | the Python packages Render installs |
| `render.yaml` | Render settings (optional, used by Render "Blueprint") |

## Setup (one time)

### 1. Make a secret key
On any Windows PC, open PowerShell and run:

```powershell
$b = New-Object byte[] 30; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [Convert]::ToBase64String($b) -replace '[+/=]',''
```

Copy the long text it prints. That is your key. Don't send it to anyone else and don't put it on GitHub.

### 2. Put this folder on GitHub
1. Sign in at github.com, then click **+** (top right) and choose **New repository**.
2. Name it `nash-energy-mobile`, choose **Private**, and click **Create repository**.
3. On the next page, click **uploading an existing file**.
4. Drag in everything inside this `mobile` folder: `main.py`, `requirements.txt`, `render.yaml`, `README.md` and the
   whole `static` folder. Then click **Commit changes**.

### 3. Create the app on Render
1. Sign in at render.com (you can use **Sign in with GitHub**).
2. Click **New +** and choose **Web Service**, then connect GitHub and pick `nash-energy-mobile`.
3. Fill in:
   - Name: e.g. `nash-energy` (your link becomes `https://nash-energy.onrender.com`, or similar)
   - Language / Runtime: **Python 3**
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - Instance Type: **Free**
4. Under **Environment Variables**, add `PUSH_KEY` and paste your key as the value.
5. Click **Create Web Service** and wait until it says **Live**. Copy the link at the top of the page.

When you open the link now, Pack 1 > Production says "No data yet". That is expected.

### 4. Tell the master PC where to send
1. Copy the new dashboard files to the master PC, as usual.
2. In `C:\QualityDashboardData`, make a file named `cloud.json` (copy `cloud.example.json` from the program folder).
   It should contain:

   ```json
   {
     "url": "https://nash-energy.onrender.com",
     "key": "the same key as PUSH_KEY on Render"
   }
   ```

   If you use Notepad, set **Save as type: All files** so the file is not saved as `cloud.json.txt`.
3. Restart the dashboard. Within a few minutes the phone page shows "Factory data from hh:mm".

### 5. On the phones
Open the link in Chrome (Android) or Safari (iPhone), then choose **Add to Home screen**. It then opens like an app.

## Database and sign-in (one time)
1. Create a Postgres database at a provider of your choice (for example Neon or Supabase; check the limits and price
   of the plan). Copy its connection address, which starts with `postgresql://`.
2. On Render, under **Environment**, add:
   - `DATABASE_URL`: that address
   - `ADMIN_PASSWORD`: the admin's first password, at least 8 characters
3. Upload this whole folder to GitHub again, so that Render has the new files.
4. Open the app, sign in with ID `admin`, open **Users** and set a password for each of the other IDs.

Without `DATABASE_URL` nobody can sign in on Render, for Pack 1 either, because its free disk is wiped on every restart.

| ID | Sees | Can change |
|---|---|---|
| `coo` | Pack 1, Pack 2, Pack 3 Noida, Aftersales tickets | nothing |
| `admin` | Pack 1, Pack 2, Pack 3 Noida, Aftersales tickets | passwords; corrects a ticket detail |
| `pack1` | Pack 1 | nothing |
| `pack2` | Pack 2 | its uploads and Ah limits |
| `noida` | Pack 3 Noida | its uploads and Ah limits |
| `cell` | Cell (coming soon) | nothing |
| `aftersales` | Aftersales tickets | creates tickets; status, progress, attachments |

A phone stays signed in for 30 days. A new password signs that ID out everywhere. Five wrong passwords in a row block
the ID for 5 minutes. If the admin password is forgotten, change `ADMIN_PASSWORD` on Render to a new one.

### Daily use
Sign in as `pack2` (or `noida`), open the plant > **Upload data**, then:
1. **Shift data**: download the blank data file, fill one per shift (File Info sheet first), upload it.
2. **Plan and loss codes**: the Production Tracker. Upload again whenever the plan or loss entries change.
3. **Incoming cell QC**: supplier OCV and IR, needed for the K value.
4. **Pack testing limits**: set the minimum and maximum Ah once. Until then packs show as not classified.

A file with any mistake is refused as a whole, with the sheet and row of each problem. A wrong upload can be deleted
from **Uploaded files**.

## Aftersales tickets
Sign in as `aftersales`. On a computer the tickets are a sheet, one row each, and the empty bottom row is a new ticket;
on a phone use **+ New ticket**.

- The ticket number is `P-year-month-serial`; the serial starts again at 01 each month.
- After **Save** the details are locked. Status (Open, In progress, Solved), progress updates and attachments (up to
  5 MB each, for example the customer's reply) can still be added. Nothing can be deleted.
- A typing mistake is corrected by `admin` with the pencil button; the old value stays in the progress.
- Attachments are kept in the database, so check its storage size on Render from time to time.

### Ticket mails (one time)
A new ticket sends one mail to the customer and one to the company. Add these on Render under **Environment** (never
put them in GitHub):

| Setting | Value |
|---|---|
| `TENANT_ID`, `CLIENT_ID`, `CLIENT_SECRET` | the Microsoft app that sends mail (from IT) |
| `SENDER_EMAIL` | `aftersales@nashenergy.in` |
| `MAIL_TO` | the company receivers, separated by commas |

IT must allow that app to send as the sender mailbox (Microsoft Graph, application permission `Mail.Send`). Without
these settings tickets are still saved; the row shows that the mail did not go, with **Send again**.

## Good to know
- **Checking it works:** open `http://localhost:8000/api/diag` on the master PC and look at `mobile_app` at the end.
  `last_ok` is the last time a send worked, and `error` says why the last try failed.
- **If the master PC or the internet is off:** the phone shows "Numbers may be old" after 15 minutes. Sending starts
  again on its own when the master PC and the internet are back.
- **Changing the page later:** upload the changed files to the same GitHub repository. Render updates the app on its
  own.
- **Free plan restarts:** Render may restart the app. For up to 5 minutes after a restart, the page may show the last
  saved data or "No data yet", until the next send.
- **Sign-in:** the numbers, names and pack numbers are shown only after signing in. The blank Excel files can be
  downloaded by anyone who has their address.
# Nash Energy mobile app

A phone-friendly page for Pack 1 production numbers. It runs on Render. The dashboard on the master PC sends it new
numbers every 5 minutes. Nobody can reach the factory network or the master PC through this app.

## What is in this folder

| File | What it does |
|---|---|
| `main.py` | the app: takes the data from the master PC and answers the phones |
| `static/` | the pages, colours and icons the phone shows |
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

## Good to know
- **Checking it works:** open `http://localhost:8000/api/diag` on the master PC and look at `mobile_app` at the end.
  `last_ok` is the last time a send worked, and `error` says why the last try failed.
- **If the master PC or the internet is off:** the phone shows "Numbers may be old" after 15 minutes. Sending starts
  again on its own when the master PC and the internet are back.
- **Changing the page later:** upload the changed files to the same GitHub repository. Render updates the app on its
  own.
- **Free plan restarts:** Render may restart the app. For up to 5 minutes after a restart, the page may show the last
  saved data or "No data yet", until the next send.
- **No login:** anyone who has the link can see the numbers.

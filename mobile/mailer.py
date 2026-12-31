"""Sends the Aftersales mails through Microsoft Graph, the same way the office dashboard sends its loss mail.

Settings (Render -> Environment; never in GitHub):
    TENANT_ID, CLIENT_ID, CLIENT_SECRET    the Microsoft app that is allowed to send
    SENDER_EMAIL    the mailbox the mails come from (aftersales@nashenergy.in when not set)
    MAIL_TO         who in the company gets the combined mail, separated by commas
"""
import os, json, html, urllib.request, urllib.parse, urllib.error


def setting(name, default=""):
    return os.environ.get(name, "").strip() or default


def sender():
    return setting("SENDER_EMAIL", "aftersales@nashenergy.in")


def team():
    return [a.strip() for a in setting("MAIL_TO").replace(";", ",").split(",") if a.strip()]


def _post(url, data, headers, timeout):
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout) as r:
        return r.status, r.read()


def send(to, subject, page):
    """'' when Microsoft accepted the mail, otherwise why it was not sent."""
    tenant, client, secret = setting("TENANT_ID"), setting("CLIENT_ID"), setting("CLIENT_SECRET")
    if not (tenant and client and secret):
        return "Mail is not set up in Render yet."
    if not to:
        return "No receiver is set (MAIL_TO in Render)."
    try:
        form = urllib.parse.urlencode({"client_id": client, "client_secret": secret, "grant_type": "client_credentials",
                                       "scope": "https://graph.microsoft.com/.default"}).encode()
        _, raw = _post(f"https://login.microsoftonline.com/{urllib.parse.quote(tenant)}/oauth2/v2.0/token", form,
                       {"Content-Type": "application/x-www-form-urlencoded"}, 30)
        message = {"subject": subject, "body": {"contentType": "HTML", "content": page},
                   "toRecipients": [{"emailAddress": {"address": a}} for a in to]}
        _post(f"https://graph.microsoft.com/v1.0/users/{urllib.parse.quote(sender())}/sendMail",
              json.dumps({"message": message, "saveToSentItems": True}).encode(),
              {"Authorization": "Bearer " + json.loads(raw)["access_token"], "Content-Type": "application/json"}, 60)
        return ""
    except urllib.error.HTTPError as e:
        print("mail:", e.code, e.read()[:500])
        return f"Microsoft refused the mail (error {e.code}). Check the mail settings and permission."
    except Exception as e:
        print("mail:", type(e).__name__, e)
        return "Could not reach Microsoft."


def table(rows):
    cell = "border:1px solid #cdd5dc;padding:6px 10px;text-align:left;vertical-align:top;white-space:pre-wrap"
    return '<table style="border-collapse:collapse">' + "".join(
        f'<tr><th style="{cell};background:#e8eef5">{html.escape(k)}</th><td style="{cell}">{html.escape(v)}</td></tr>'
        for k, v in rows if v) + "</table>"


def page(intro, rows, end):
    return (f'<html><body style="font-family:Arial,sans-serif;color:#14202b">{intro}{table(rows)}{end}</body></html>')

"""Restore from a backup stick on a box that has not been set up yet (the /restore page).

A new box (a Pi 5 replacing a Pi 4, say) takes the old box's backup stick: plug it in, open /restore, pick it and
press Restore. It is the same restore as the Backups page's (backup.py restore, in its own systemd unit), but
reachable before there is anything configured. It lives here, not in modules/backup, because a module's routes
are only served while the module is enabled; this must work on any box that has not been set up.

Only on a box that has not been set up: restoring over a working box from this shortcut is too easy to do by
mistake, so a configured box is sent to the Backups page. The sticks are mounted (one after another) only when
this page is shown, never when the start page or the setup page is.
"""
import html
import os
import subprocess
import sys
import time

import backup as engine  # setup/backup.py
import solar_setup as ss

SETUP_DIR = os.path.dirname(os.path.abspath(__file__))
STALE = 3 * 3600        # a "restoring" status older than this is a restore that died with the box, not one running


def offer():
    """The short second option on the start page's banner and at the top of the setup page."""
    return ("<p>Moving from another box, or reinstalling? <a href='/restore'>Restore from its backup stick</a> "
            "instead of entering everything again.</p>")


def running(stack, now=None):
    st = ss.load_json(engine.status_path(stack), {})
    return st.get("result") == "restoring" and (now or time.time()) - (st.get("started") or 0) < STALE


def status_html(stack):
    st = ss.load_json(engine.status_path(stack), {})
    msg = html.escape(st.get("message") or "")
    if running(stack):
        return (f"<div class='card warn'><b>Restoring</b>: {msg}. This takes a few minutes and the box restarts its "
                "services. Reload this page to see when it's done.</div>")
    if st.get("result") == "restored":
        return f"<div class='card'><b>Restored</b>: {msg}.</div>"
    if st.get("result") == "error" and (st.get("message") or "").startswith("restore failed"):
        return f"<div class='card warn'><b>Failed</b>: {msg}</div>"
    return ""


def verdict(stack, k):
    """version_check for a stick's newest backup: ("same" | "older" | "newer" | "unknown", sentence)."""
    return engine.version_check(k["backups"][-1].get("version", ""), engine.box_version(stack))


def restorable(stack, k):
    """A stick this box can restore from: it has a backup, and not one made by a newer version than this box."""
    return bool(k["backups"]) and verdict(stack, k)[0] != "newer"


def describe(k, stack):
    """One line about a stick and what is on it."""
    name = f"{k['model'].strip() or 'USB stick'}, {k['size']}, {k['fstype']}" + (f", label {k['label']}" if k["label"] else "")
    if k["error"]:
        what = f"<b>can't be read</b>: {html.escape(k['error'])}"
    elif not k["backups"]:
        what = "no backup on this stick"
    else:
        b = k["backups"]
        what = (f"newest backup {html.escape(b[-1]['time'])}, {len(b)} backup{'s' if len(b) != 1 else ''}, "
                + ("with the inverter history" if b[-1]["history"] else "without the inverter history"))
        v, why = verdict(stack, k)
        if v == "newer":
            what += f". <b>Can't be restored here</b>: {html.escape(why)}"
        elif v != "same":
            what += f". <b>Note</b>: {html.escape(why)}"
    return f"{html.escape(name)}: {what}"


def page(stack, msg="", code=200, found=None):
    """(code, html body). found: the sticks from engine.find_backups (given by the POST that just looked)."""
    busy = running(stack)
    if found is None:
        found = [] if busy else engine.find_backups(stack)      # no mounting while a restore uses the stick
    good = [k for k in found if restorable(stack, k)]
    rows = []
    for k in found:
        if restorable(stack, k):
            rows.append(f"<label><input type='radio' name='uuid' value='{html.escape(k['uuid'])}' style='width:auto'"
                        f"{' checked' if len(good) == 1 else ''}> {describe(k, stack)}</label>")
        else:
            rows.append(f"<p>{describe(k, stack)}</p>")
    if busy:
        sticks = ""
    elif not found:
        sticks = ("<p>No USB stick found. Plug in the old box's backup stick (FAT32, exFAT, ext4 or NTFS) and "
                  "<a href='/restore'>reload this page</a>.</p>")
    else:
        sticks = f"<fieldset><legend>USB sticks found</legend>{''.join(rows)}</fieldset>"
    form = ""
    if good and not busy:
        form = f"""<form method="post" action="/restore">{sticks}
<label><input type="checkbox" name="confirm" value="1" style="width:auto"> Yes, replace everything on this box with the backup</label>
<p><button>Restore</button></p></form>"""
    elif not busy:
        form = sticks + ("<p><small>None of them has a backup this box can restore from.</small></p>" if found else "")
    body = f"""<h1>Restore from a backup stick</h1>{('<div class="card">' + html.escape(msg) + '</div>') if msg else ''}{status_html(stack)}
<p>This puts back what the old box had saved on its stick: its settings and passwords, Home Assistant (accounts and
dashboards), the cameras, the Zigbee and Z-Wave networks and, if the backup has it, the inverter history. The box stops and
restarts its services, which takes a few minutes. Anything already on this box is replaced.</p>
{form}<p><small><a href="/">Back to the start page</a> &middot; or <a href="/setup">set it up by hand</a> instead.</small></p>"""
    return code, body


def start(stack, form, run=None):
    """POST /restore on a box that has not been set up: (code, html body). Only a stick that is plugged in right now
    can be named (the uuid is looked up in what was found, never passed on as typed) and the box must be ticked."""
    if form.get("confirm") != "1":
        return page(stack, "Tick the box to confirm the restore.", 400)
    if running(stack):
        return page(stack, "A restore is already running.", 409)
    found = engine.find_backups(stack)
    pick = [k for k in found if restorable(stack, k) and k["uuid"] == form.get("uuid")]
    if not pick:
        return page(stack, "Choose one of the sticks that has a backup this box can restore.", 400, found)
    # Its own unit: the restore restarts the stack, and must outlive this request.
    cmd = ["systemd-run", "--unit=solar-restore", "--collect", "--no-block", sys.executable,
           os.path.join(SETUP_DIR, "backup.py"), "restore", "--stack", stack, "--uuid", pick[0]["uuid"]]
    # Said before it starts, so the restore's own result (it may fail at once) is never written over by this.
    engine.record(stack, result="restoring", message="starting the restore", started=int(time.time()))
    try:
        r = (run or subprocess.run)(cmd, capture_output=True, text=True)
        err = (r.stderr or "").strip()[-200:] if r.returncode else ""
    except OSError as e:
        r, err = None, str(e)
    if r is None or r.returncode:
        engine.record(stack, result="error", message=f"restore failed: could not start it: {err}", last_error=int(time.time()))
        return page(stack, f"Could not start the restore: {err}", 500, found)
    return page(stack, "Restoring: this takes a few minutes. Reload this page to see when it's done.", found=[])

#!/usr/bin/env python3
"""solar-wipe: return this box to how it was when the image was first flashed ("not set up yet").

The software stays (the programs in /opt/solar-monitor, the version, the Docker images). Everything that is this
box's own goes: the site settings, passwords and keys, Home Assistant (accounts, devices, history), the camera and
radio networks, the inverter history, the backup stick choice. Then the first-boot config is made again, the same
way solar-setup.service makes it, and the stack is started, so the box comes back without a reboot.

Meant for a box that is being handed on or rebuilt: back up first (the Backups page), erase, then set it up again
or restore another box's backup from a stick.

  wipe.py plan [--stack DIR]         what an erase would do on this box; changes nothing
  wipe.py run --yes [--stack DIR]    do it (without --yes: the plan, and a non-zero exit)

The web page for it is /wipe (solar_web.py); it starts `wipe.py run --yes` in its own systemd unit, because the erase
restarts the stack and must outlive the request.

Deletion safety, because this removes things for good:
  * Only names in ERASE (below) are removed, each resolved under the stack directory. Nothing is globbed or built
    from user input, and no `rm -rf` runs: files go with os.remove and shutil.rmtree (which never follows a symlink).
  * The stack directory must be an absolute path to a directory with this project's compose.yaml, and not "/", a
    home directory or a system directory. A target whose parent, or the target itself, is a symlink that leaves the
    stack directory stops the whole erase before anything is touched.
  * The files the repository ships under stack/ (KEEP) are never touched, nor the software, the OS, or a USB backup
    stick: the stick is not mounted, and a running backup or restore stops the erase from starting.
  * A step that fails stops the erase; what was and wasn't done is recorded, and the stack is started again.
"""
import argparse
import fcntl
import html
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import solar_setup as ss  # noqa: E402

DEFAULT_STACK = "/opt/solar-monitor/stack"
UNIT = "solar-wipe"
SELF = os.path.abspath(__file__)
SETUP_SCRIPT = os.path.join(os.path.dirname(SELF), "solar_setup.py")
RECENT = 3 * 3600                    # a "running" status older than this is a job that died, not one still going

# Everything under the stack directory that is this box's own, by exact relative path. Paths in .gitignore, the
# bind-mounted directories of compose.yaml and what the modules write there are all accounted for here or in KEEP;
# tests/test_wipe.py fails when a new one appears that is in neither.
ERASE = (
    (".env", "the generated stack settings (Grafana's admin password, the time zone, which optional services run)"),
    ("bridge/config.yml", "the inverter bridge's config (the dongles it talks to, its message broker password)"),
    ("mosquitto/passwd", "the message broker's accounts"),
    ("mosquitto/conf.d/share.conf", "Share this site: the broker's network listener"),
    ("mosquitto/conf.d/share.crt", "Share this site: its certificate"),
    ("mosquitto/conf.d/share.key", "Share this site: the certificate's private key"),
    ("mosquitto/conf.d/acl", "Share this site: who may read what"),
    ("homeassistant", "Home Assistant: accounts, dashboards, devices, automations, phones signed in, its history database"),
    ("go2rtc/go2rtc.yaml", "the camera streams' config (the camera links and passwords)"),
    ("zigbee2mqtt", "the Zigbee network (its network key and every paired device)"),
    ("zwave", "the Z-Wave network (its security keys and every paired device)"),
    ("ecowitt", "the Ecowitt gateway's service config (its message broker password)"),
    ("mirror", "Follow a site: the config of the followed dongles' mirrors"),
    ("ntfy", "the ntfy server's config (notifications on this box)"),
    ("state", "everything the box has been told or has learned: the site and every module's settings, passwords and "
              "keys, the inverter list, forecasts, camera and display settings, the boiler probe board's build "
              "files, the backup stick choice, update settings"),
)

# What is under the stack directory and stays, and why. Directories that hold both (conf.d, go2rtc) are here too:
# the directory itself stays, only the ERASE names inside it go.
KEEP = {
    ".gitignore": "shipped with the software",
    "compose.yaml": "the stack's definition: the software",
    "bridge/config.template.yml": "shipped template",
    "go2rtc": "the folder and its README are shipped; only go2rtc.yaml in it is this box's",
    "grafana/dashboards": "the shipped Grafana dashboards",
    "grafana/provisioning": "shipped Grafana set-up",
    "homeassistant-seed": "the shipped Home Assistant starting config, copied in again by first boot",
    "mosquitto/conf.d": "the folder and its README are shipped; only the Share this site files in it are this box's",
    "mosquitto/mosquitto.conf": "shipped broker config",
    "victoriametrics/scrape.yml": "shipped",
}

# Docker volumes of compose.yaml (named volumes; the real names are <project>_<volume>) and what is in them.
VOLUMES = (
    ("vm-data", "the inverter history (VictoriaMetrics)"),
    ("grafana-data", "Grafana's own data (its admin password change, starred dashboards)"),
    ("mosquitto-data", "the message broker's saved messages"),
    ("ntfy-data", "ntfy's accounts and cache"),
    ("restic-cache", "the backup program's cache for the stick"),
    ("tts-data", "the downloaded text-to-speech voice"),
)
# Every compose profile of compose.yaml, so `down` also removes services the box has turned on.
PROFILES = ("backup", "cameras", "ecowitt", "follow1", "follow2", "follow3", "follow4", "ntfy", "propane", "support", "tts",
            "tunnel", "zigbee", "zwave")

# Units that write into the stack or restart it; paused during the erase, started again after.
UNITS = ("solar-collector.service", "solar-setup.timer", "solar-advisor.timer", "solar-backup.timer",
         "solar-update.timer")
STOP_ALSO = ("solar-setup.service",)  # a scan that is running right now would write files back while they are removed
BUSY_UNITS = ("solar-restore.service", "solar-backup.service", "solar-update.service", UNIT + ".service")

# Each module, and what an erase does about what it keeps outside the stack. A new module must be added here (a
# test checks), so that someone looks at what it leaves on the box.
MODULES = {
    "away": "settings in state/",
    "backup": "settings in state/ (the stick choice); the stick itself is never touched",
    "boiler": "settings in state/; its Home Assistant package goes with Home Assistant",
    "cameras": "settings in state/ and go2rtc.yaml",
    "ecowitt": "settings in state/, ecowitt/",
    "follow": "settings in state/, the mirrors' config in mirror/",
    "freeze": "settings in state/",
    "generator": "settings in state/",
    "hahistory": "settings in state/",
    "notifications": "settings in state/; ntfy on this box: ntfy/ and its volume",
    "probeboard": "settings and build files in state/; the board's own firmware is not touched",
    "propane": "settings in state/",
    "share": "settings in state/, the broker's listener files in mosquitto/conf.d",
    "ssh": "OUTSIDE: its key block in ~solar/.ssh/authorized_keys, sudoers.d and sshd_config.d files: undone with "
           "sshaccess.disable() when it is on",
    "support": "OUTSIDE: the helper's key, sudoers.d and sshd_config.d files and the support tunnel: undone with "
               "support.disable() when it is on",
    "tunnel": "settings in state/; the Cloudflare tunnel and DNS record in the owner's Cloudflare account are not undone",
    "voice": "settings in state/, the voice volume",
    "water": "settings in state/",
    "weather": "settings in state/",
    "zigbee": "settings in state/, zigbee2mqtt/",
    "zwave": "settings in state/, zwave/",
}

STAYS = (
    ("The software", "the programs, their version, the Docker images (the box keeps working, and doesn't download "
                     "everything again)"),
    ("The operating system's settings", "the network and Wi-Fi, the host name, the users, the time zone, the SSH "
                                        "host keys (so computers still recognise the box)"),
    ("Any USB backup stick", "the box doesn't open it during an erase; its backups stay as they are"),
    ("The kiosk screen", "the wall display's sound choice is made again by the screen itself"),
)


class Refused(Exception):
    """The erase won't run (or won't run here); nothing was changed."""


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def _run(cmd, timeout=900):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


# --------------------------------------------------------------------------
# The stack directory
# --------------------------------------------------------------------------
def _homes():
    out = {os.path.realpath(os.path.expanduser("~"))}
    try:
        out |= {os.path.realpath(p.pw_dir) for p in pwd.getpwall()}
    except KeyError:
        pass
    return out


NOT_A_STACK = {"/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/mnt", "/media", "/opt", "/proc", "/root", "/run",
               "/sbin", "/srv", "/sys", "/tmp", "/usr", "/var", "/opt/solar-monitor"}


def check_stack(stack):
    """The stack directory's real path, or Refused. It has to look like this project's stack: an absolute path to a
    directory with a compose.yaml named `solar`, and not a place nobody would mean (/, a home directory, /opt...)."""
    if not isinstance(stack, str) or not stack or "\0" in stack:
        raise Refused("no stack directory given")
    if not os.path.isabs(stack):
        raise Refused(f"the stack directory must be an absolute path, not {stack!r}")
    real = os.path.realpath(stack)
    if real in NOT_A_STACK or real in _homes() or os.path.dirname(real) == "/home" or real.count(os.sep) < 2:
        raise Refused(f"{real} is not a solar monitor stack directory")
    if not os.path.isdir(real):
        raise Refused(f"{stack} is not a directory")
    compose = os.path.join(real, "compose.yaml")
    try:
        with open(compose) as f:
            named = re.search(r"^name:\s*solar\s*$", f.read(), re.M)
    except OSError:
        named = None
    if not named:
        raise Refused(f"{real} has no solar monitor compose.yaml: it doesn't look like the stack directory")
    return real


def _inside(real_stack, path):
    return path == real_stack or path.startswith(real_stack + os.sep)


def project_name(real):
    with open(os.path.join(real, "compose.yaml")) as f:
        return re.search(r"^name:\s*(\S+)", f.read(), re.M).group(1)


def target(real, rel):
    """The absolute path of an ERASE name. The names are fixed, but the check is made anyway."""
    if os.path.isabs(rel) or ".." in rel.split("/") or not rel:
        raise Refused(f"bad name in the erase list: {rel!r}")
    return os.path.join(real, *rel.split("/"))


def preflight(real):
    """Reasons the erase must not start (empty: fine): an ERASE name that leads outside the stack directory, through
    a symlinked folder or as a symlink itself."""
    problems = []
    for rel, _what in ERASE:
        t = target(real, rel)
        parent = os.path.realpath(os.path.dirname(t))
        if not _inside(real, parent):
            problems.append(f"{os.path.dirname(t)} leads outside the stack directory (to {parent})")
        elif os.path.islink(t) and not _inside(real, os.path.realpath(t)):
            problems.append(f"{t} is a link to {os.path.realpath(t)}, outside the stack directory")
    return problems


def remove(real, rel):
    """Remove one ERASE name. True if something was removed. A symlink is removed as the link, never followed."""
    t = target(real, rel)
    parent = os.path.realpath(os.path.dirname(t))
    if not _inside(real, parent):
        raise Refused(f"{t} leads outside the stack directory")
    if os.path.islink(t):
        if not _inside(real, os.path.realpath(t)):
            raise Refused(f"{t} links outside the stack directory")
        os.unlink(t)
        return True
    if not os.path.lexists(t):
        return False
    if os.path.isdir(t):
        shutil.rmtree(t)
    else:
        os.remove(t)
    return True


# --------------------------------------------------------------------------
# Status (outside the stack: state/ is erased)
# --------------------------------------------------------------------------
def status_path(stack):
    """Next to the stack directory (/opt/solar-monitor/wipe-status.json): the one thing that has to survive."""
    return os.path.join(os.path.dirname(os.path.realpath(stack)), "wipe-status.json")


def status(stack):
    return ss.load_json(status_path(stack), {})


def record(stack, **kw):
    st = status(stack)
    st.update(kw)
    try:
        ss.write_if_changed(status_path(stack), json.dumps(st, indent=2) + "\n", 0o644)
    except OSError as e:
        log("could not write", status_path(stack), e)
    return st


# --------------------------------------------------------------------------
# What it will do
# --------------------------------------------------------------------------
def _enabled_raw(stack, module_id):
    """Is the module's own switch (state/modules/<id>.json settings.enabled) on? Reads the file only: unlike
    modules.load() it migrates and writes nothing, so `plan` stays read-only."""
    d = ss.load_json(os.path.join(stack, "state", "modules", f"{module_id}.json"), {})
    return bool((d.get("settings", d) or {}).get("enabled"))


def compose(real, *args, profiles=False):
    cmd = ss.compose_cmd(real)
    if profiles:
        for p in PROFILES:
            cmd += ["--profile", p]
    return cmd + list(args)


def down_cmd(real):
    return compose(real, "down", "--volumes", "--remove-orphans", "--timeout", "30", profiles=True)


def setup_cmd(real):
    """What solar-setup.service runs at boot."""
    return [sys.executable, SETUP_SCRIPT, "--stack", real, "--apply"]


def up_cmd(real):
    """What solar-stack.service runs at boot."""
    return compose(real, "up", "-d", "--remove-orphans")


def volume_names(real):
    project = project_name(real)
    return [(f"{project}_{v}", what) for v, what in VOLUMES]


def plan(stack):
    """The erase as an ordered list of steps: [{"kind", "label", ...}]. Paths that don't exist aren't listed. Changes
    nothing. Raises Refused if the stack directory isn't acceptable."""
    real = check_stack(stack)
    steps = [{"kind": "pause", "label": "Pause the box's background jobs (data collector, hourly scan, updater, "
                                        "nightly backup) until the erase is done"}]
    if _enabled_raw(real, "ssh"):
        steps.append({"kind": "outside", "id": "ssh", "label": "Turn SSH access off: remove its keys from the solar "
                      "user's authorized_keys, its sudo rule and its SSH settings (the box's own SSH setup is left)"})
    if _enabled_raw(real, "support"):
        steps.append({"kind": "outside", "id": "support", "label": "Turn remote support off: stop its tunnel and "
                      "remove the helper's key, sudo rule and SSH settings"})
    steps.append({"kind": "containers", "command": down_cmd(real),
                  "label": "Stop and remove every container of the stack, optional services included"})
    for name, what in volume_names(real):
        steps.append({"kind": "volume", "name": name, "label": f"Delete the Docker volume {name}: {what}"})
    for rel, what in ERASE:
        t = target(real, rel)
        if os.path.lexists(t):
            steps.append({"kind": "path", "rel": rel, "path": t, "label": f"Delete {rel}: {what}"})
    steps.append({"kind": "regenerate", "command": setup_cmd(real),
                  "label": "Make the first-boot config again (new passwords, empty settings), as at first boot"})
    steps.append({"kind": "start", "command": up_cmd(real), "label": "Start the stack again"})
    steps.append({"kind": "resume", "label": "Start the background jobs again and restart the setup page's service"})
    return steps


def describe(steps):
    return "\n".join(f"{i}. {s['label']}" for i, s in enumerate(steps, 1))


# --------------------------------------------------------------------------
# Doing it
# --------------------------------------------------------------------------
def busy(stack, now=None, own=False):
    """Why an erase can't start now (a backup, restore or update is running, or another erase), or "". own: this is
    the erase itself asking, so its own "starting" status and its own unit don't count."""
    now = now or time.time()
    try:
        import backup
        bst = ss.load_json(backup.status_path(stack), {})
    except ImportError:
        bst = {}
    if bst.get("result") in ("running", "restoring") and now - (bst.get("started") or 0) < RECENT:
        return "A backup or restore is running."
    wst = status(stack)
    if not own and wst.get("result") in ("starting", "running") and now - (wst.get("started") or 0) < RECENT:
        return "An erase is already running."
    for unit in BUSY_UNITS:
        if own and unit == UNIT + ".service":
            continue
        if _run(["systemctl", "is-active", unit], timeout=20).stdout.strip() in ("active", "activating", "reloading"):
            return f"{unit.split('.')[0]} is running."
    return ""


class Step:
    """One recorded step of the erase."""

    def __init__(self, stack):
        self.stack = stack
        self.done = []

    def ok(self, text):
        self.done.append({"step": text, "ok": True})
        log("ok:", text)
        record(self.stack, steps=self.done)

    def fail(self, text, why):
        self.done.append({"step": text, "ok": False, "why": why})
        log("FAILED:", text, "-", why)
        record(self.stack, steps=self.done)


def _check_cmd(r, what):
    if r.returncode:
        raise RuntimeError(f"{what} failed: {(r.stderr or r.stdout or '').strip()[-300:] or 'exit ' + str(r.returncode)}")


def _outside(real, module_id):
    """Undo a module's changes outside the stack, with the module's own off function."""
    if not _enabled_raw(real, module_id):
        return None
    if module_id == "ssh":
        import sshaccess
        return "; ".join(sshaccess.disable(real, "erased"))
    import support
    return "; ".join(support.disable(real, "erased"))


def wipe(stack):
    """Erase the box. Returns 0 when it is done, 1 when a step failed (the stack is started again either way) and
    raises Refused when nothing was changed because it must not run."""
    real = check_stack(stack)
    lock = open(os.path.join(os.path.dirname(real), "wipe.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise Refused("another erase is running") from None
    try:
        return _wipe(real)
    finally:
        lock.close()


def _wipe(real):
    problems = preflight(real)
    if problems:
        raise Refused("; ".join(problems))
    why = busy(real, own=True)
    if why:
        raise Refused(why)
    started = int(time.time())
    record(real, result="running", message="erasing this box", started=started, finished=None, steps=[])
    steps = Step(real)
    state = {"removed": False, "regenerated": False, "started_stack": False}
    paused = []
    current = "starting"
    try:
        current = "pausing the background jobs"
        _run(["systemctl", "stop", *STOP_ALSO, *UNITS], timeout=120)
        paused = list(UNITS)
        steps.ok("paused the background jobs")

        for module_id, title in (("ssh", "SSH access"), ("support", "remote support")):
            current = f"turning {title} off"
            msg = _outside(real, module_id)
            if msg is not None:
                steps.ok(f"{title} turned off ({msg})")

        current = "stopping and removing the containers"
        _check_cmd(_run(down_cmd(real), timeout=600), "docker compose down")
        steps.ok("containers removed (every optional service too)")

        for name, _what in volume_names(real):
            current = f"deleting the volume {name}"
            r = _run(["docker", "volume", "rm", "-f", name], timeout=120)
            _check_cmd(r, f"docker volume rm {name}")
        steps.ok("Docker volumes deleted")

        state["removed"] = True
        for rel, _what in ERASE:
            current = f"deleting {rel}"
            if remove(real, rel):
                steps.ok(f"deleted {rel}")

        current = "making the first-boot config"
        _check_cmd(_run(setup_cmd(real), timeout=1500), "solar_setup.py")
        state["regenerated"] = True
        steps.ok("first-boot config made")

        current = "starting the stack"
        _check_cmd(_run(up_cmd(real), timeout=900), "docker compose up")
        state["started_stack"] = True
        steps.ok("stack started")
        result = ("done", "this box was erased and is ready to be set up again")
    except Exception as e:  # noqa: BLE001 - whatever a step raised is reported, and the stack still started
        steps.fail(current, str(e))
        result = ("error", f"The erase stopped while {current}: {e}. {_summary(steps.done)}")
        log(result[1])
        # don't leave the stack down: make the config again if files were already removed, then start it
        if state["removed"] and not state["regenerated"]:
            r = _run(setup_cmd(real), timeout=1500)
            steps.done.append({"step": "recovery: first-boot config", "ok": r.returncode == 0})
        if not state["started_stack"]:
            r = _run(up_cmd(real), timeout=900)
            steps.done.append({"step": "recovery: start the stack", "ok": r.returncode == 0})
            if r.returncode:
                result = ("error", result[1] + " The stack could not be started again: "
                          + ((r.stderr or "").strip()[-200:] or "see the journal") + ".")
    finally:
        if paused:
            _run(["systemctl", "start", *UNITS], timeout=120)
        _run(["systemctl", "restart", "--no-block", "solar-web.service"], timeout=60)
    record(real, result=result[0], message=result[1], finished=int(time.time()), steps=steps.done)
    log(result[1])
    return 0 if result[0] == "done" else 1


def _summary(done):
    ok = [d["step"] for d in done if d["ok"]]
    return ("Done before that: " + "; ".join(ok) + ".") if ok else "Nothing had been changed yet."


def start(stack):
    """The /wipe page's POST: start `wipe.py run --yes` in its own unit. (code, message)."""
    try:
        real = check_stack(stack)
        problems = preflight(real)
    except Refused as e:
        return 400, str(e)
    if problems:
        return 400, "Won't erase: " + "; ".join(problems)
    why = busy(real)
    if why:
        return 409, why + " Try again when it has finished."
    record(real, result="starting", message="starting the erase", started=int(time.time()), finished=None, steps=[])
    r = _run(["systemd-run", f"--unit={UNIT}", "--collect", "--no-block", sys.executable, SELF, "run", "--yes",
              "--stack", real], timeout=60)
    if r.returncode:
        record(real, result="error", message=f"could not start the erase: {(r.stderr or '').strip()[-200:]}")
        return 500, "The erase could not be started. Nothing was changed."
    return 202, "Erasing: the box restarts its services and is back in a few minutes."


# --------------------------------------------------------------------------
# The page (solar_web.py wraps it in the layout)
# --------------------------------------------------------------------------
def confirm_word(stack):
    """What has to be typed to confirm: the site's name, or "erase" while the box has none."""
    name = ss.load_json(os.path.join(stack, "state", "site.json"), {}).get("name")
    return str(name).strip() if isinstance(name, str) and name.strip() else "erase"


def check_confirmation(stack, form):
    """None when the form confirms the erase, else what's missing."""
    if form.get("confirm") != "1":
        return "Tick the box to confirm the erase."
    if form.get("confirm_name", "").strip() != confirm_word(stack):
        return f"Type {confirm_word(stack)} exactly, to confirm the erase."
    return None


def backup_state(stack, now=None):
    """(level, text) for the page: "ok", "warn" or "bad"."""
    import backup
    now = now or time.time()
    cfg = backup.settings(stack)
    st = ss.load_json(backup.status_path(stack), {})
    last = st.get("last_ok")
    if not cfg["uuid"]:
        return "bad", "No backup stick is set up. After the erase, nothing here can be brought back."
    if not last:
        return "bad", "A stick is chosen, but no backup has succeeded yet. After the erase, nothing here can be brought back."
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(last))
    if now - last > 2 * 86400:
        return "warn", f"The newest good backup is from {when}, more than 2 days ago. Anything since then will be lost."
    return "ok", f"The newest good backup is from {when}."


def not_undone(stack):
    """What an erase leaves outside the box, stated for this box (read from the settings, which nothing here changes)."""
    out = []
    tun = ss.load_json(os.path.join(stack, "state", "modules", "tunnel.json"), {})
    t = tun.get("settings", tun) or {}
    if t.get("enabled") or t.get("tunnel_id"):
        out.append("Remote access: the Cloudflare tunnel and its DNS name stay in your Cloudflare account. The box only "
                   "forgets the API token that could remove them, so delete them in Cloudflare if you won't use them again.")
    if _enabled_raw(stack, "support"):
        out.append("Remote support: the box stops the tunnel and removes the helper's key, but the tunnel itself stays in "
                   "the helper's Cloudflare account.")
    out.append("The boiler probe board: its firmware (with the old key and update password) stays on the board. The box "
               "makes new ones, so the board has to be installed again, and Home Assistant's link to it is erased with "
               "Home Assistant.")
    out.append("Phones: the Home Assistant app on each phone is signed out of this box when Home Assistant is erased, and "
               "phones subscribed to this box's ntfy topic stop getting alerts until they subscribe again.")
    out.append("Other boxes: a box following this site loses its feed (the share password is erased).")
    out.append("The router, the inverter dongles and anything the box was told to switch are not changed.")
    return out


def page_body(stack, msg="", now=None):
    """The /wipe page."""
    e = html.escape
    try:
        steps = plan(stack)
        problems = preflight(check_stack(stack))
    except Refused as ex:
        return f"<h1>Erase this box</h1><div class='card warn'>{e(str(ex))}</div><p><a href='/setup'>Back</a></p>"
    st = status(stack)
    note = ""
    if msg:
        note += f"<div class='card warn'>{e(msg)}</div>"
    if st.get("result") in ("starting", "running"):
        note += "<div class='card warn'><b>An erase is running.</b> Reload this page in a few minutes.</div>"
    elif st.get("result") == "error":
        note += f"<div class='card warn'><b>The last erase did not finish.</b> {e(st.get('message', ''))}</div>"
    elif st.get("result") == "done":
        note += f"<div class='card'>This box was erased at {e(_when(st.get('finished')))}.</div>"
    level, btext = backup_state(stack, now)
    cls = "card" if level == "ok" else "card warn"
    backups = (f"<div class='{cls}'><b>Backups</b>: {e(btext)} "
               "<a href='/backup'>Open the Backups page</a> to run one first.</div>")
    erased = "".join(f"<li>{e(s['label'])}</li>" for s in steps if s["kind"] in ("outside", "volume", "path"))
    stays = "".join(f"<li><b>{e(a)}</b>: {e(b)}</li>" for a, b in STAYS)
    beyond = "".join(f"<li>{e(t)}</li>" for t in not_undone(stack))
    blocked = (f"<div class='card warn'>Won't erase: {e('; '.join(problems))}</div>" if problems else "")
    word = confirm_word(stack)
    ask = (f"the site's name, <code>{e(word)}</code>" if word != "erase" else "the word <code>erase</code>")
    return f"""<h1>Erase this box</h1>{note}
<p>This puts the box back to how it was when the image was first flashed: <b>not set up yet</b>. It keeps the software and
its version, and removes everything that is this box's own. Use it before handing the box on, or to start again. The usual
order when replacing a box is: back up, erase this one (if it is going away), then on the new box restore from the stick.</p>
{backups}{blocked}
<h2>What will be erased</h2><ul>{erased}</ul>
<p><small>The containers are stopped and removed too, with every optional service. Then the box makes its first-boot config
again and starts: it takes a few minutes, and the setup page is back as for a new box.</small></p>
<h2>What stays</h2><ul>{stays}</ul>
<h2>What this can't undo</h2><ul>{beyond}</ul>
<form method="post" action="/wipe"><fieldset><legend>Erase this box</legend>
<p><b>This can't be undone.</b> Anyone on this network can open this page, so it asks twice.</p>
<label>Type {ask}<input name="confirm_name" autocomplete="off" style="max-width:300px"></label>
<label><input type="checkbox" name="confirm" value="1" style="width:auto"> Yes, erase everything on this box</label>
<p><button>Erase this box</button> &nbsp;<a href="/setup">Cancel</a></p></fieldset></form>"""


def _when(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "an unknown time"


def banner(stack, configured):
    """A line for the start page: an erase running, one that failed, or (until the box is set up again) the one that
    made it new."""
    st = status(stack)
    r = st.get("result")
    if r in ("starting", "running"):
        return "<div class='card warn'><b>This box is being erased.</b> <a href='/wipe'>Details</a></div>"
    if r == "error" and time.time() - (st.get("finished") or st.get("started") or 0) < 7 * 86400:
        return f"<div class='card warn'><b>The last erase did not finish.</b> <a href='/wipe'>Details</a></div>"
    if r == "done" and not configured:
        return f"<div class='card'>This box was erased at {html.escape(_when(st.get('finished')))}.</div>"
    return ""


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["plan", "run"])
    ap.add_argument("--stack", default=DEFAULT_STACK)
    ap.add_argument("--yes", action="store_true", help="really erase")
    a = ap.parse_args()
    try:
        steps = plan(a.stack)
        if a.action == "plan" or not a.yes:
            print(describe(steps))
            if a.action == "run":
                print("\nNothing was changed. Run again with --yes to erase this box.", file=sys.stderr)
                return 2
            return 0
        print(describe(steps), flush=True)
        return wipe(a.stack)
    except Refused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""solar-backup: nightly backups to a USB stick, and restoring from one.

The stick is any USB stick with a FAT32, exFAT, ext4 or NTFS file system, chosen on the setup page
(state/modules/backup.json {"uuid": ..., "history": true}). The box never formats it. It is only mounted
while a backup or restore runs, so it can be pulled out safely at any other time.

On the stick, in solar-monitor-backup/:
  repo/   a restic repository (deduplicated; 7 daily, 4 weekly and 6 monthly backups are kept)
  key     the repository password. It is on the stick on purpose: a box whose SSD died can be
          restored from the stick alone. The stick therefore holds the box's passwords and camera
          links in readable form for anyone who has it; keep it in the Pi.
  README.txt

What is backed up: state/ (site settings, passwords, inverters, display and camera settings),
Home Assistant's config (its database as a consistent copy), go2rtc's config, the Zigbee and Z-Wave
networks (zigbee2mqtt/, zwave/, when the box has them) and, if "history" is on, a VictoriaMetrics snapshot (all the inverter history).

restic runs in the `backup` compose service (profile "backup"), which mounts the stack directory,
the VictoriaMetrics volume and the stick.

  backup.py run [--stack DIR]        back up now (solar-backup.timer runs this nightly)
  backup.py restore [--stack DIR] [--uuid UUID]
                                     restore the newest backup on the stick (stops and restarts the stack); with
                                     --uuid, from that stick instead of the chosen one (a new box's first-setup page)
  backup.py sticks                   list USB sticks that can be used
  backup.py status                   what is on the configured stick
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import solar_setup as ss  # noqa: E402

VM = os.environ.get("SOLAR_VM", "http://127.0.0.1:8428")
MOUNT = os.environ.get("SOLAR_BACKUP_MOUNT", "/run/solar-backup")
DIR = "solar-monitor-backup"
FILESYSTEMS = ("vfat", "exfat", "ext4", "ext3", "ntfs", "ntfs3")
KEEP = ["--keep-daily", "7", "--keep-weekly", "4", "--keep-monthly", "6"]
STAGING = "backup-staging"              # under state/: consistent copies of live databases
HA_DB = "home-assistant_v2.db"
VM_PARTS = ("small", "big", "indexdb")    # VictoriaMetrics' storage directories under data/
README = """This USB stick holds backups of a solar monitor (github.com/jgulick48/solar-monitor-pi).

To move them to a new box: flash the solar monitor image onto the new SSD, start it, plug this stick
in, and on the first-setup screen choose "Restore from its backup stick". (Or finish the setup, open the
Backups page, choose this stick and press Restore.)

The backups include the box's passwords and camera links, and the key file next to them opens them,
so treat this stick like the box itself.
"""


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def settings(stack):
    """{"uuid", "history", "chosen_at"}: kept by the backup module (state/modules/backup.json)."""
    import modules
    return {"chosen_at": None, **modules.settings(stack, "backup")}


def save_settings(stack, d):
    import modules
    cur = settings(stack)
    if d.get("uuid") != cur["uuid"]:
        d = {**d, "chosen_at": int(time.time()) if d.get("uuid") else None}   # the overdue check counts from here
    modules.save(stack, "backup", d)


def status_path(stack):
    return os.path.join(stack, "state", "backup-status.json")


def record(stack, **kw):
    st = ss.load_json(status_path(stack), {})
    st.update(kw)
    ss.write_if_changed(status_path(stack), json.dumps(st, indent=2) + "\n", 0o644)
    return st


# --------------------------------------------------------------------------
# Sticks
# --------------------------------------------------------------------------
def root_disk(blk):
    """Name of the disk that holds / (the box's own SSD is on USB too, so it must never be offered)."""
    def walk(devs, top):
        for d in devs:
            t = top or d["name"]
            if "/" in (d.get("mountpoints") or []):
                return t
            r = walk(d.get("children") or [], t)
            if r:
                return r
        return None
    return walk(blk.get("blockdevices") or [], None)


def sticks_from(blk):
    """USB file systems that can hold backups, from `lsblk -J -O`-style output."""
    root = root_disk(blk)
    out = []
    for disk in blk.get("blockdevices") or []:
        if disk.get("type") != "disk" or disk["name"] == root or disk.get("tran") != "usb":
            continue
        for part in [disk] + (disk.get("children") or []):
            if part.get("fstype") in FILESYSTEMS and part.get("uuid"):
                mps = [m for m in (part.get("mountpoints") or []) if m]
                out.append({"uuid": part["uuid"], "path": part.get("path") or "/dev/" + part["name"],
                            "label": part.get("label") or "", "fstype": part["fstype"],
                            "size": part.get("size") or disk.get("size") or "",
                            "model": (disk.get("vendor") or "").strip() + " " + (disk.get("model") or "").strip(),
                            "mounted": mps})
    return out


def list_sticks():
    try:
        r = subprocess.run(["lsblk", "-J", "-o", "NAME,PATH,TYPE,TRAN,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINTS,VENDOR,MODEL"],
                           capture_output=True, text=True, timeout=20)
        return sticks_from(json.loads(r.stdout or "{}"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


class InUse(RuntimeError):
    """Another backup, restore or look at the stick has it mounted right now."""


def _lock():
    """The lock that goes with the mount point, held (flock) for as long as a job has the stick mounted. None when
    another job holds it. The caller closes it to let go; it also goes when the process dies, however it dies."""
    f = open(MOUNT.rstrip("/") + ".lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def _unmount():
    """Flush and unmount whatever is at MOUNT. True when nothing is mounted there afterwards."""
    if os.path.ismount(MOUNT):
        subprocess.run(["sync"])
        subprocess.run(["umount", MOUNT], capture_output=True)
    return not os.path.ismount(MOUNT)


class Stick:
    """Mounts the stick with this UUID at MOUNT for the duration of a `with` block, and always unmounts it after.

    One job at a time (the lock): a second one gets InUse instead of sharing the mount, which the first would then
    take away from under it, or which might be a different stick. Something still mounted there when the lock is
    free is left over from a job that was killed before it could unmount: it is unmounted first, so "the stick is
    only in use during a backup" stays true."""

    def __init__(self, uuid):
        self.uuid = uuid
        self.lock = None

    def __enter__(self):
        os.makedirs(MOUNT, exist_ok=True)
        self.lock = _lock()
        if not self.lock:
            raise InUse("the backup stick is in use by another backup or restore; try again when it has finished")
        try:
            if not _unmount():
                raise RuntimeError("the backup stick was left mounted by an earlier job and can't be unmounted")
            dev = f"/dev/disk/by-uuid/{self.uuid}"
            if not os.path.exists(dev):
                raise RuntimeError("the backup stick isn't plugged in")
            r = subprocess.run(["mount", "-o", "noatime", dev, MOUNT], capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(f"could not mount the backup stick: {r.stderr.strip()}")
        except BaseException:
            self.lock.close()
            self.lock = None
            raise
        return os.path.join(MOUNT, DIR)

    def __exit__(self, *exc):
        try:
            if not _unmount():
                log("could not unmount the backup stick; the next backup or restore will try again")
        finally:
            self.lock.close()
            self.lock = None


def in_use():
    """Is a job using the stick right now? (So: is it unsafe to pull out.) A mount left behind by a killed job is
    not use: it is unmounted here, and only counts if that fails."""
    try:
        lock = _lock()
    except OSError:                         # no lock file to be had (not root): go by the mount alone
        return os.path.ismount(MOUNT)
    if not lock:
        return True
    try:
        return not _unmount()
    finally:
        lock.close()


def disk_free(path):
    try:
        u = shutil.disk_usage(path)
        return {"free_gb": round(u.free / 1e9, 1), "total_gb": round(u.total / 1e9, 1)}
    except OSError:
        return {}


# --------------------------------------------------------------------------
# restic in the backup container
# --------------------------------------------------------------------------
def restic(stack, *args, capture=True, entrypoint=None):
    cmd = ss.compose_cmd(stack) + ["--profile", "backup", "run", "--rm", "-T"]
    if entrypoint:
        cmd += ["--entrypoint", entrypoint]
    cmd += ["backup", *args]
    log("$", " ".join(args[:3]), "...")
    r = subprocess.run(cmd, capture_output=capture, text=True)
    if r.returncode:
        raise RuntimeError(f"restic {args[0]} failed: {(r.stderr or r.stdout or '').strip()[-400:]}")
    return r.stdout


def ensure_repo(stack, root):
    os.makedirs(root, exist_ok=True)
    with open(os.path.join(root, "README.txt"), "w") as f:
        f.write(README)
    key = os.path.join(root, "key")
    if not os.path.exists(os.path.join(root, "repo", "config")):
        if not os.path.exists(key):
            with open(key, "w") as f:
                f.write(secrets.token_urlsafe(32) + "\n")
        restic(stack, "init")
        log("backup repository created on the stick")
    elif not os.path.exists(key):
        raise RuntimeError("the stick has backups but no key file; it can't be used")


# --------------------------------------------------------------------------
# Consistent copies of live data
# --------------------------------------------------------------------------
def stage_ha_db(stack):
    """SQLite online backup of Home Assistant's database (safe while HA writes to it)."""
    src = os.path.join(stack, "homeassistant", HA_DB)
    dst_dir = os.path.join(stack, "state", STAGING)
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, HA_DB)
    if not os.path.exists(src):
        return None
    tmp = dst + ".tmp"
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=60)
    d = sqlite3.connect(tmp)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()
    os.replace(tmp, dst)
    return dst


def vm_call(path, timeout=300):
    with urllib.request.urlopen(f"{VM}{path}", timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def vm_snapshot():
    r = vm_call("/snapshot/create")
    if r.get("status") != "ok":
        raise RuntimeError(f"VictoriaMetrics snapshot failed: {r}")
    return r["snapshot"]


def vm_snapshot_delete(name):
    try:
        vm_call(f"/snapshot/delete?snapshot={name}")
    except OSError as e:
        log("could not delete the VictoriaMetrics snapshot", name, e)


# --------------------------------------------------------------------------
def run(stack):
    import modules
    if not modules.load(stack, "backup")["enabled"]:
        record(stack, result="off", message="backups are turned off")
        return 0
    cfg = settings(stack)
    if not cfg["uuid"]:
        record(stack, result="off", message="no backup stick chosen")
        return 0
    started = time.time()
    record(stack, result="running", message="backing up", started=int(started))
    snap = None
    try:
        with Stick(cfg["uuid"]) as root:
            ensure_repo(stack, root)
            stage_ha_db(stack)
            paths = ["/data/stack/state", "/data/stack/homeassistant", "/data/stack/go2rtc"]
            # the radios' networks (Zigbee network key and coordinator backup, Z-Wave security keys and node data):
            # without them every device has to be paired again
            paths += [f"/data/stack/{d}" for d in ("zigbee2mqtt", "zwave") if os.path.isdir(os.path.join(stack, d))]
            if cfg["history"]:
                snap = vm_snapshot()
                # The snapshot directory itself only holds symlinks (which restic stores as links); the
                # files are in each part directory's snapshots/<name>.
                paths += [f"/data/vm/data/{p}/snapshots/{snap}" for p in VM_PARTS] + [f"/data/vm/snapshots/{snap}/metadata"]
            ver = box_version(stack)                # so a restore can tell whether this box is new enough for it
            restic(stack, "backup", "--host", "solar-monitor", "--tag", "nightly", *(["--tag", f"version={ver}"] if ver else []),
                   "--exclude", f"/data/stack/homeassistant/{HA_DB}*", "--exclude", "/data/stack/homeassistant/tts",
                   "--exclude", "/data/stack/homeassistant/backups", "--exclude", "/data/stack/state/restore",
                   *paths)
            restic(stack, "forget", "--host", "solar-monitor", "--prune", *KEEP)
            snaps = json.loads(restic(stack, "snapshots", "--json") or "[]")
            free = disk_free(MOUNT)
        st = record(stack, result="ok", message=f"backed up in {time.time() - started:.0f} s",
                    last_ok=int(time.time()), snapshots=len(snaps), history=cfg["history"], **free)
        log("backup ok:", st["message"], f"{len(snaps)} backups on the stick")
        return 0
    except (RuntimeError, OSError, sqlite3.Error, ValueError) as e:
        record(stack, result="error", message=str(e), last_error=int(time.time()))
        log("backup failed:", e)
        return 1
    finally:
        if snap:
            vm_snapshot_delete(snap)
        shutil.rmtree(os.path.join(stack, "state", STAGING), ignore_errors=True)


def box_version(stack):
    """This box's installed version ("v0.2.77"), or "" when it has none (a source checkout)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(stack)), "VERSION")) as f:
            v = f.read().strip()
    except OSError:
        return ""
    return v if version_key(v) else ""


def version_key(v):
    """"v0.2.77" -> (0, 2, 77), for comparing; None for anything that isn't a release number."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", (v or "").strip())
    return tuple(int(n) for n in m.group(1).split(".")) if m else None


def snapshot_version(snap):
    """The version of the box that made a backup, from the snapshot's "version=" tag ("" for backups made before
    the tag existed)."""
    for t in snap.get("tags") or []:
        if t.startswith("version=") and version_key(t[8:]):
            return t[8:]
    return ""


def version_check(backup_v, box_v):
    """Can a box at box_v restore a backup made at backup_v? ("same" | "older" | "newer" | "unknown", a sentence).
    A newer box can take an older backup: settings are brought up to date as they are read. The other way round
    can't work, because an older box doesn't know what the newer one saved, so "newer" is refused. "unknown" (no
    version on one side) is allowed with a warning."""
    b, x = version_key(backup_v), version_key(box_v)
    if not b:
        return "unknown", "this backup doesn't say which version made it (it is from before backups recorded that)"
    if not x:
        return "unknown", f"this backup was made by {backup_v}, and this box doesn't know its own version"
    if b > x:
        return "newer", (f"this backup was made by {backup_v}, which is newer than this box ({box_v}): update this "
                         "box first, then restore")
    if b < x:
        return "older", (f"this backup was made by {backup_v}, older than this box ({box_v}): that works, the "
                         "settings are brought up to date")
    return "same", f"this backup was made by {backup_v}, the same version as this box"


def stick_status(stack, uuid):
    """Backups on a stick: [{time, id, history, version}], newest last."""
    with Stick(uuid) as root:
        if not os.path.exists(os.path.join(root, "repo", "config")):
            return []
        snaps = json.loads(restic(stack, "snapshots", "--json") or "[]")
        return [{"time": s["time"][:19].replace("T", " "), "id": s["short_id"],
                 "history": any("/data/vm/" in p for p in s.get("paths", [])),
                 "version": snapshot_version(s)} for s in snaps]


def find_backups(stack):
    """Every USB stick that could be restored from, one after another (Stick mounts at one fixed place):
    [{**stick, "backups": [...stick_status] or None, "error": ""}]. "backups" is [] for a stick with no backup
    on it. One stick that can't be mounted or read is reported with its error and doesn't hide the others."""
    out = []
    for k in list_sticks():
        try:
            out.append({**k, "backups": stick_status(stack, k["uuid"]), "error": ""})
        except (RuntimeError, OSError, ValueError, KeyError) as e:
            out.append({**k, "backups": None, "error": str(e)})
    return out


def restore(stack, uuid=None):
    """Replace this box's settings, Home Assistant config, radio networks and history with the newest backup.
    uuid: restore from that stick instead of the chosen one (a new box that has none yet); it is the chosen
    stick afterwards, like the chosen one is."""
    cfg = settings(stack)
    use = uuid or cfg["uuid"]
    if not use:
        raise SystemExit("no backup stick chosen")
    record(stack, result="restoring", message="restoring from the stick", started=int(time.time()))
    target = os.path.join(stack, "state", "restore")
    try:
        with Stick(use) as root:
            if not os.path.exists(os.path.join(root, "key")):
                raise RuntimeError("no backups on this stick")
            # before anything is stopped or replaced: a backup from a newer version than this box is refused
            snaps = [s for s in json.loads(restic(stack, "snapshots", "--json") or "[]") if s.get("hostname") == "solar-monitor"]
            newest = max(snaps, key=lambda s: s.get("time", ""), default={})
            verdict, why = version_check(snapshot_version(newest), box_version(stack))
            if verdict == "newer":
                raise RuntimeError(why)
            log("restore:", why)
            shutil.rmtree(target, ignore_errors=True)
            subprocess.run(ss.compose_cmd(stack) + ["stop"], capture_output=True)
            restic(stack, "restore", "latest", "--host", "solar-monitor", "--target", "/data/stack/state/restore")
        src = os.path.join(target, "data", "stack")
        # the stick in use now, not the one in the backup; with no stick chosen yet, the backup's own history setting
        keep = {"uuid": use, **({"history": cfg["history"]} if cfg["uuid"] else {})}
        # settings, Home Assistant and the radios' networks (only the ones the backup has): replace
        for sub in ("homeassistant", "go2rtc", "zigbee2mqtt", "zwave"):
            if os.path.isdir(os.path.join(src, sub)):
                shutil.rmtree(os.path.join(stack, sub), ignore_errors=True)
                shutil.copytree(os.path.join(src, sub), os.path.join(stack, sub), symlinks=True)
        st_src = os.path.join(src, "state")
        for name in os.listdir(st_src):
            if name in ("restore", "backup-status.json"):
                continue
            s, d = os.path.join(st_src, name), os.path.join(stack, "state", name)
            if os.path.isdir(s):
                if name == STAGING:
                    continue
                shutil.rmtree(d, ignore_errors=True)
                shutil.copytree(s, d, symlinks=True)
            else:
                shutil.copy2(s, d)
        # the broker's accounts are made from the passwords: the bridge and Home Assistant now log in with the
        # backup's, so the password file this box had (made from its own) would refuse them both
        sec = ss.load_json(os.path.join(stack, "state", "secrets.json"), {})
        if sec.get("mqtt_bridge") and sec.get("mqtt_homeassistant"):
            ss.write_mosquitto_passwd(stack, sec)
        # the Ecowitt service's config holds the broker password too and isn't in the backup: made again here
        import modules
        from modules import ecowitt
        if modules.load(stack, "ecowitt")["enabled"] and ecowitt.gateway(stack):
            ecowitt.write_config(stack)
        ha_db = os.path.join(st_src, STAGING, HA_DB)
        if os.path.exists(ha_db):
            for ext in ("", "-wal", "-shm"):
                p = os.path.join(stack, "homeassistant", HA_DB + ext)
                if os.path.exists(p):
                    os.remove(p)
            shutil.copy2(ha_db, os.path.join(stack, "homeassistant", HA_DB))
        save_settings(stack, {**settings(stack), **keep})   # keep using the stick it was restored from
        # history: replace VictoriaMetrics' data with the snapshot's part directories
        vm_src = os.path.join(target, "data", "vm", "snapshots")
        if os.path.isdir(vm_src) and os.listdir(vm_src):
            snap = sorted(os.listdir(vm_src))[-1]
            r = "/data/stack/state/restore/data/vm"
            restic(stack, "-c", "set -e; rm -rf /data/vm/data /data/vm/indexdb /data/vm/snapshots /data/vm/metadata "
                   "/data/vm/cache /data/vm/tmp; mkdir -p /data/vm/data; "
                   + " ".join(f"cp -a {r}/data/{p}/snapshots/{snap} /data/vm/data/{p};" for p in VM_PARTS)
                   + f" cp -a {r}/snapshots/{snap}/metadata /data/vm/metadata", entrypoint="sh")
        shutil.rmtree(target, ignore_errors=True)
        # rebuild the generated config from the restored settings, then start everything
        subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "solar_setup.py"),
                        "--stack", stack, "--no-scan"], capture_output=True)
        r = subprocess.run(ss.compose_cmd(stack) + ["up", "-d"], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"restored, but the stack didn't start: {r.stderr.strip()[-300:]}")
        record(stack, result="restored", message="restored from the newest backup on the stick",
               last_restore=int(time.time()))
        log("restore done")
        return 0
    except (RuntimeError, OSError) as e:
        record(stack, result="error", message=f"restore failed: {e}", last_error=int(time.time()))
        log("restore failed:", e)
        subprocess.run(ss.compose_cmd(stack) + ["up", "-d"], capture_output=True)
        return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["run", "restore", "sticks", "status"])
    ap.add_argument("--stack", default="/opt/solar-monitor/stack")
    ap.add_argument("--uuid", help="restore: the stick to restore from (default: the chosen one)")
    a = ap.parse_args()
    if a.action == "run":
        return run(a.stack)
    if a.action == "restore":
        return restore(a.stack, a.uuid)
    if a.action == "sticks":
        print(json.dumps(list_sticks(), indent=2))
        return 0
    print(json.dumps(stick_status(a.stack, settings(a.stack)["uuid"]), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Tests for USB backups: which disks are offered, the overdue logic and the /backup page.
(The backup and restore themselves were tested against real VictoriaMetrics and restic containers.)
Run: python3 -m unittest discover -s tests -v"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup"))
import backup  # noqa: E402
import firstrestore  # noqa: E402
import modules  # noqa: E402
from modules import backup as backup_module  # noqa: E402

# A Pi booted from a USB SSD (sda, root on sda2) with a USB stick (sdb) and an SD card reader.
LSBLK = {"blockdevices": [
    {"name": "sda", "path": "/dev/sda", "type": "disk", "tran": "usb", "size": "119.2G", "vendor": "Samsung ", "model": "PSSD T7",
     "children": [
         {"name": "sda1", "path": "/dev/sda1", "type": "part", "fstype": "vfat", "label": "bootfs", "uuid": "4B1C-11F2",
          "mountpoints": ["/boot/firmware"]},
         {"name": "sda2", "path": "/dev/sda2", "type": "part", "fstype": "ext4", "label": "rootfs", "uuid": "root-uuid",
          "mountpoints": ["/"]}]},
    {"name": "sdb", "path": "/dev/sdb", "type": "disk", "tran": "usb", "size": "28.9G", "vendor": "SanDisk ", "model": "Ultra Fit",
     "children": [{"name": "sdb1", "path": "/dev/sdb1", "type": "part", "fstype": "exfat", "label": "", "uuid": "62A1-77F0",
                   "mountpoints": [None]}]},
    {"name": "sdc", "path": "/dev/sdc", "type": "disk", "tran": "usb", "size": "8G", "model": "Card reader",
     "children": [{"name": "sdc1", "path": "/dev/sdc1", "type": "part", "fstype": "swap", "uuid": "swap-uuid"}]},
    {"name": "mmcblk0", "path": "/dev/mmcblk0", "type": "disk", "tran": None, "size": "29.7G",
     "children": [{"name": "mmcblk0p1", "type": "part", "fstype": "vfat", "uuid": "SDCARD-1"}]},
]}


class Backup(unittest.TestCase):
    def test_sticks_exclude_the_boot_ssd(self):
        self.assertEqual(backup.root_disk(LSBLK), "sda")
        s = backup.sticks_from(LSBLK)
        self.assertEqual([k["uuid"] for k in s], ["62A1-77F0"])   # not the SSD, swap or the SD card
        self.assertEqual(s[0]["model"], "SanDisk Ultra Fit")
        self.assertEqual(s[0]["mounted"], [])

    def test_overdue(self):
        stack = tempfile.mkdtemp()
        os.makedirs(os.path.join(stack, "state"))
        now = time.time()
        self.assertEqual(backup_module.ha_fields(stack, None, now)["backup_configured"], False)
        backup.save_settings(stack, {"uuid": "62A1-77F0", "history": True})
        self.assertFalse(backup_module.ha_fields(stack, None, now)["backup_overdue"])            # just chosen
        self.assertTrue(backup_module.ha_fields(stack, None, now + 3 * 86400)["backup_overdue"])  # never worked since
        backup.record(stack, result="ok", last_ok=int(now))
        f = backup_module.ha_fields(stack, None, now + 86400)
        self.assertFalse(f["backup_overdue"])
        self.assertTrue(f["backup_last_ok"].endswith("+00:00"))
        self.assertTrue(backup_module.ha_fields(stack, None, now + 2.5 * 86400)["backup_overdue"])

    def test_page_and_settings(self):
        os.environ["SOLAR_COMPOSE"] = "true"
        import solar_web
        stack = tempfile.mkdtemp()
        os.makedirs(os.path.join(stack, "state"))
        solar_web.STACK = stack
        backup.list_sticks = lambda: backup.sticks_from(LSBLK)
        web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), solar_web.Handler)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{web.server_port}"
        page = urllib.request.urlopen(base + "/backup").read().decode()
        self.assertIn("SanDisk Ultra Fit, 28.9G, exfat", page)
        self.assertNotIn("PSSD", page)
        self.assertNotIn("Restore from the stick", page)          # no stick chosen yet
        post = lambda p, f: urllib.request.urlopen(urllib.request.Request(  # noqa: E731
            base + p, data=urllib.parse.urlencode(f).encode(), method="POST"))
        with self.assertRaises(urllib.error.HTTPError) as e:
            post("/backup/settings", {"uuid": "root-uuid"}).read()  # the boot SSD can't be chosen
        e.exception.close()
        page = post("/backup/settings", {"uuid": "62A1-77F0", "history": "1"}).read().decode()
        self.assertIn("Restore from the stick", page)
        cfg = backup.settings(stack)
        self.assertEqual((cfg["uuid"], cfg["history"]), ("62A1-77F0", True))
        self.assertTrue(os.path.exists(modules.path(stack, "backup")))
        with self.assertRaises(urllib.error.HTTPError) as e:
            post("/backup/restore", {}).read()                     # needs the confirmation tick
        e.exception.close()
        self.assertEqual(e.exception.code, 400)
        start = urllib.request.urlopen(base + "/").read().decode()
        self.assertIn("last backup never", start)
        web.shutdown()
        web.server_close()


STICK_A = {"uuid": "AAAA-1111", "path": "/dev/sdb1", "label": "OLDBOX", "fstype": "exfat", "size": "28.9G",
           "model": "SanDisk Ultra Fit", "mounted": []}
STICK_B = {**STICK_A, "uuid": "BBBB-2222", "label": "", "model": "Kingston <b>X</b>"}
SNAPS = [{"time": "2026-12-01 01:30:05", "id": "a1", "history": True}, {"time": "2026-12-02 01:30:07", "id": "b2", "history": True}]


def write(path, text="x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


class FakeStick:
    """Stands in for backup.Stick: records which stick was mounted; the mount holds a key file."""
    mounted = []

    def __init__(self, uuid):
        self.uuid = uuid

    def __enter__(self):
        FakeStick.mounted.append(self.uuid)
        root = tempfile.mkdtemp()
        write(os.path.join(root, "key"))
        return root

    def __exit__(self, *exc):
        pass


class Restore(unittest.TestCase):
    """restore() against fakes: restic 'restores' a prepared tree, subprocess and the stick are faked."""

    def setUp(self):
        self.stack = tempfile.mkdtemp()
        write(os.path.join(self.stack, "state", "marker"))
        FakeStick.mounted = []
        self.patches = [mock.patch.object(backup, "Stick", FakeStick), mock.patch.object(backup, "restic", self.fake_restic),
                        mock.patch.object(backup.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "", "")),
                        mock.patch.object(backup.ss, "compose_cmd", lambda stack: ["true"])]
        for p in self.patches:
            p.start()
        self.backup_has = {"homeassistant", "go2rtc", "zigbee2mqtt", "zwave"}

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def fake_restic(self, stack, *args, **kw):
        if args[0] == "restore":
            src = os.path.join(stack, "state", "restore", "data", "stack")
            for d in self.backup_has:
                write(os.path.join(src, d, "from-backup"), d)
            write(os.path.join(src, "state", "modules", "backup.json"),
                  json.dumps({"version": 1, "enabled": True, "settings": {"uuid": "OLD-BOX-STICK", "history": False}}))
            write(os.path.join(src, "state", "site.json"), "{}")
            if getattr(self, "secrets", None):
                write(os.path.join(src, "state", "secrets.json"), json.dumps(self.secrets))
        return ""

    def test_without_uuid_uses_the_chosen_stick_and_keeps_its_settings(self):
        backup.save_settings(self.stack, {"uuid": "CHOSEN", "history": True})
        self.assertEqual(backup.restore(self.stack), 0)
        self.assertEqual(FakeStick.mounted, ["CHOSEN"])
        cfg = backup.settings(self.stack)
        self.assertEqual((cfg["uuid"], cfg["history"]), ("CHOSEN", True))      # not the backup's stick or history
        self.assertEqual(backup.record(self.stack)["result"], "restored")

    def test_without_uuid_or_chosen_stick_it_refuses(self):
        with self.assertRaises(SystemExit):
            backup.restore(self.stack)

    def test_by_uuid_uses_that_stick_and_keeps_it(self):
        self.assertEqual(backup.restore(self.stack, "NEWSTICK"), 0)
        self.assertEqual(FakeStick.mounted, ["NEWSTICK"])
        cfg = backup.settings(self.stack)
        self.assertEqual(cfg["uuid"], "NEWSTICK")
        self.assertEqual(cfg["history"], False)           # no stick was chosen here: the backup's own setting stays

    def test_by_uuid_keeps_the_history_choice_of_a_box_with_a_stick(self):
        backup.save_settings(self.stack, {"uuid": "CHOSEN", "history": True})
        backup.restore(self.stack, "NEWSTICK")
        cfg = backup.settings(self.stack)
        self.assertEqual((cfg["uuid"], cfg["history"]), ("NEWSTICK", True))

    def test_radio_networks_come_back(self):
        write(os.path.join(self.stack, "zigbee2mqtt", "old-file"))
        backup.restore(self.stack, "NEWSTICK")
        for d in ("zigbee2mqtt", "zwave", "homeassistant", "go2rtc"):
            self.assertTrue(os.path.exists(os.path.join(self.stack, d, "from-backup")), d)
        self.assertFalse(os.path.exists(os.path.join(self.stack, "zigbee2mqtt", "old-file")))   # replaced, not merged

    def test_the_broker_accepts_the_restored_passwords(self):
        """The box had its own passwords and a broker password file made from them; the backup brings other
        passwords, and the broker's file has to follow or the bridge and Home Assistant are refused."""
        mine = {"mqtt_bridge": "mine-b", "mqtt_homeassistant": "mine-h", "grafana_admin": "g"}
        write(os.path.join(self.stack, "state", "secrets.json"), json.dumps(mine))
        backup.ss.write_mosquitto_passwd(self.stack, mine)
        passwd = os.path.join(self.stack, "mosquitto", "passwd")
        before = open(passwd).read()
        self.secrets = {"mqtt_bridge": "theirs-b", "mqtt_homeassistant": "theirs-h", "grafana_admin": "g2", "mqtt_share": "theirs-s"}
        with mock.patch.object(backup.ss, "write_mosquitto_passwd", wraps=backup.ss.write_mosquitto_passwd) as w:
            self.assertEqual(backup.restore(self.stack, "NEWSTICK"), 0)
        w.assert_called_once_with(self.stack, self.secrets)
        after = open(passwd).read()
        self.assertNotEqual(after, before)
        self.assertEqual([line.split(":")[0] for line in after.split()], ["bridge", "homeassistant", "share"])

    def test_the_ecowitt_service_gets_the_restored_password(self):
        """Its config isn't in the backup: with the module on in the restored settings it is written again."""
        self.secrets = {"mqtt_bridge": "theirs-b", "mqtt_homeassistant": "theirs-h", "grafana_admin": "g2"}
        real = self.fake_restic

        def restic(stack, *args, **kw):
            out = real(stack, *args, **kw)
            if args[0] == "restore":
                write(os.path.join(stack, "state", "restore", "data", "stack", "state", "modules", "ecowitt.json"),
                      json.dumps({"version": 1, "enabled": True, "settings": {"host": "192.0.2.7"}}))
            return out
        with mock.patch.object(backup, "restic", restic):
            self.assertEqual(backup.restore(self.stack, "NEWSTICK"), 0)
        cfg = json.load(open(os.path.join(self.stack, "ecowitt", "config.json")))
        self.assertEqual((cfg["host"], cfg["mqtt"]["password"]), ("192.0.2.7", "theirs-h"))

    def test_a_backup_without_passwords_leaves_the_broker_file(self):
        write(os.path.join(self.stack, "mosquitto", "passwd"), "bridge:x\n")
        backup.restore(self.stack, "NEWSTICK")
        self.assertEqual(open(os.path.join(self.stack, "mosquitto", "passwd")).read(), "bridge:x\n")

    def test_radio_networks_not_in_the_backup_are_left_alone(self):
        self.backup_has = {"homeassistant"}
        write(os.path.join(self.stack, "zigbee2mqtt", "mine"))
        write(os.path.join(self.stack, "zwave", "mine"))
        backup.restore(self.stack, "NEWSTICK")
        self.assertTrue(os.path.exists(os.path.join(self.stack, "zigbee2mqtt", "mine")))
        self.assertTrue(os.path.exists(os.path.join(self.stack, "zwave", "mine")))
        self.assertFalse(os.path.exists(os.path.join(self.stack, "go2rtc")))


class StickMount(unittest.TestCase):
    """The real Stick against a fake mount table: one job at a time, always unmounted after, and a mount left by a
    killed job is cleared instead of being reused for ever."""

    def setUp(self):
        self.mount = os.path.join(tempfile.mkdtemp(), "solar-backup")
        self.mounted = None                # the device at the mount point
        self.cmds = []
        self.umount_works = True
        real_exists = os.path.exists
        self.patches = [mock.patch.object(backup, "MOUNT", self.mount),
                        mock.patch.object(backup.os.path, "ismount", lambda p: p == self.mount and self.mounted is not None),
                        mock.patch.object(backup.os.path, "exists",
                                          lambda p: True if str(p).startswith("/dev/disk/by-uuid/") else real_exists(p)),
                        mock.patch.object(backup.subprocess, "run", self.fake_run)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def fake_run(self, cmd, **kw):
        self.cmds.append(cmd[0])
        if cmd[0] == "mount":
            self.mounted = cmd[-2]
        elif cmd[0] == "umount" and self.umount_works:
            self.mounted = None
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def test_mounted_only_inside_the_block(self):
        self.assertFalse(backup.in_use())
        with backup.Stick("AAAA") as root:
            self.assertEqual(self.mounted, "/dev/disk/by-uuid/AAAA")
            self.assertEqual(root, os.path.join(self.mount, backup.DIR))
            self.assertTrue(backup.in_use())                    # and asking doesn't unmount it under the job
            self.assertEqual(self.mounted, "/dev/disk/by-uuid/AAAA")
        self.assertIsNone(self.mounted)
        self.assertEqual(self.cmds[-2:], ["sync", "umount"])
        self.assertFalse(backup.in_use())

    def test_unmounted_when_the_job_fails(self):
        with self.assertRaises(ValueError):
            with backup.Stick("AAAA"):
                raise ValueError("restic fell over")
        self.assertIsNone(self.mounted)
        with backup.Stick("AAAA"):                              # and the lock was let go
            pass

    def test_a_second_job_is_refused_not_given_the_first_ones_mount(self):
        with backup.Stick("AAAA"):
            with self.assertRaises(backup.InUse):
                with backup.Stick("BBBB"):
                    self.fail("shared the mount")
            self.assertEqual(self.mounted, "/dev/disk/by-uuid/AAAA")     # the first job still has its stick
        self.assertIsNone(self.mounted)
        self.assertTrue(issubclass(backup.InUse, RuntimeError))          # so run, restore and the finder report it

    def test_a_mount_left_by_a_killed_job_is_cleared(self):
        self.mounted = "/dev/disk/by-uuid/OLD"                  # mounted, and nobody holds the lock
        with backup.Stick("AAAA"):
            self.assertEqual(self.mounted, "/dev/disk/by-uuid/AAAA")     # not the leftover stick
        self.assertIsNone(self.mounted)                         # and unmounted after, though this job didn't mount "OLD"
        self.mounted = "/dev/disk/by-uuid/OLD"
        self.assertFalse(backup.in_use())                       # the Backups page clears a leftover too
        self.assertIsNone(self.mounted)

    def test_a_leftover_that_will_not_unmount_is_reported(self):
        self.mounted, self.umount_works = "/dev/disk/by-uuid/OLD", False
        self.assertTrue(backup.in_use())
        with self.assertRaises(RuntimeError) as e:
            with backup.Stick("AAAA"):
                self.fail("mounted over it")
        self.assertIn("can't be unmounted", str(e.exception))
        self.assertNotIn("mount", self.cmds)
        self.umount_works = True
        with backup.Stick("AAAA"):                              # the failed try let the lock go
            pass

    def test_a_stick_that_is_not_plugged_in(self):
        self.patches[2].stop()
        self.patches[2] = mock.patch.object(backup.os.path, "exists", lambda p: False)
        self.patches[2].start()
        with self.assertRaises(RuntimeError) as e:
            with backup.Stick("AAAA"):
                pass
        self.assertIn("isn't plugged in", str(e.exception))
        self.assertFalse(backup.in_use())


class StickUseOnThePage(unittest.TestCase):
    """The Backups page says whether the chosen stick can be pulled out."""

    def body(self, uuid, using):
        stack = tempfile.mkdtemp()
        os.makedirs(os.path.join(stack, "state"))
        backup.save_settings(stack, {"uuid": uuid, "history": True})
        with mock.patch.object(backup, "in_use", lambda: using), mock.patch.object(backup, "list_sticks", lambda: []):
            return backup_module.page(stack).body

    def test_in_use_or_safe_to_remove(self):
        self.assertIn("don't pull it out", self.body("62A1-77F0", True))
        self.assertIn("it can be pulled out", self.body("62A1-77F0", False))
        none = self.body("", True)                               # no stick chosen: nothing to say about it
        self.assertNotIn("in use right now", none)
        self.assertNotIn("is not in use", none)


class Versions(unittest.TestCase):
    """A backup says which version made it; a box can restore one from its own version or an older one, not a newer."""

    def test_version_check(self):
        self.assertEqual(backup.version_key("v0.2.77"), (0, 2, 77))
        self.assertLess(backup.version_key("v0.2.9"), backup.version_key("v0.2.10"))     # numbers, not text
        for bad in ("", "unknown", "main", "v1.x", "0.2.77; rm"):
            self.assertIsNone(backup.version_key(bad), bad)
        self.assertEqual(backup.version_check("v0.2.77", "v0.2.77")[0], "same")
        self.assertEqual(backup.version_check("v0.2.70", "v0.2.77")[0], "older")
        v, why = backup.version_check("v0.2.78", "v0.2.77")
        self.assertEqual(v, "newer")
        self.assertIn("v0.2.78", why)
        self.assertIn("update this box first", why)
        self.assertEqual(backup.version_check("", "v0.2.77")[0], "unknown")          # a backup from before the tag
        self.assertEqual(backup.version_check("v0.2.77", "")[0], "unknown")

    def test_box_version_and_the_snapshot_tag(self):
        top = tempfile.mkdtemp()
        stack = os.path.join(top, "stack")
        os.makedirs(stack)
        self.assertEqual(backup.box_version(stack), "")
        write(os.path.join(top, "VERSION"), "v0.2.77\n")
        self.assertEqual(backup.box_version(stack), "v0.2.77")
        write(os.path.join(top, "VERSION"), "unknown\n")
        self.assertEqual(backup.box_version(stack), "")
        self.assertEqual(backup.snapshot_version({"tags": ["nightly", "version=v0.2.77"]}), "v0.2.77")
        self.assertEqual(backup.snapshot_version({"tags": ["nightly"]}), "")
        self.assertEqual(backup.snapshot_version({}), "")
        self.assertEqual(backup.snapshot_version({"tags": ["version=nonsense"]}), "")

    def test_a_backup_is_tagged_with_the_box_version(self):
        with open(backup.__file__) as f:
            src = f.read()
        self.assertIn('*(["--tag", f"version={ver}"] if ver else [])', src)
        self.assertIn('"version": snapshot_version(s)', src)


class RestoreVersion(Restore):
    """restore() looks at the newest backup's version before it stops or replaces anything."""

    def setUp(self):
        super().setUp()
        self.tag, self.calls = "nightly", []        # (the inherited tests run with a backup that has no version)

    def fake_restic(self, stack, *args, **kw):
        if args[0] == "snapshots":
            return json.dumps([{"hostname": "solar-monitor", "time": "2026-12-05T01:30:00", "tags": ["nightly", "version=v0.2.70"]},
                               {"hostname": "solar-monitor", "time": "2026-12-06T01:30:00", "tags": ["nightly", self.tag]},
                               {"hostname": "other", "time": "2026-12-07T01:30:00", "tags": ["version=v9.9.9"]}])
        self.calls.append(args[0])
        return super().fake_restic(stack, *args, **kw)

    def run_restore(self, tag, box):
        self.tag, self.calls = tag, []
        with mock.patch.object(backup, "box_version", lambda stack: box):
            return backup.restore(self.stack, "NEWSTICK")

    def test_newer_backup_is_refused_before_anything_changes(self):
        self.assertEqual(self.run_restore("version=v0.2.78", "v0.2.77"), 1)
        self.assertEqual(self.calls, [])                                        # restic never restored
        self.assertTrue(os.path.exists(os.path.join(self.stack, "state", "marker")))
        self.assertFalse(os.path.exists(os.path.join(self.stack, "homeassistant")))
        st = backup.record(self.stack)
        self.assertEqual(st["result"], "error")
        self.assertIn("newer than this box", st["message"])

    def test_same_older_and_unknown_are_restored(self):
        for tag, box in (("version=v0.2.77", "v0.2.77"), ("version=v0.2.70", "v0.2.77"), ("nightly", "v0.2.77"),
                         ("version=v0.2.78", "")):
            self.assertEqual(self.run_restore(tag, box), 0, (tag, box))
            self.assertEqual(self.calls, ["restore"])


class FindBackups(unittest.TestCase):
    def test_with_without_and_failing_sticks(self):
        third = {**STICK_A, "uuid": "CCCC-3333"}

        def status(stack, uuid):
            if uuid == "AAAA-1111":
                return SNAPS
            if uuid == "BBBB-2222":
                return []
            raise RuntimeError("could not mount the backup stick: wrong fs type")
        with mock.patch.object(backup, "list_sticks", lambda: [STICK_A, STICK_B, third]), \
                mock.patch.object(backup, "stick_status", status):
            found = backup.find_backups("/nowhere")
        self.assertEqual([k["uuid"] for k in found], ["AAAA-1111", "BBBB-2222", "CCCC-3333"])
        self.assertEqual(found[0]["backups"], SNAPS)
        self.assertEqual(found[1]["backups"], [])
        self.assertIsNone(found[2]["backups"])
        self.assertIn("wrong fs type", found[2]["error"])
        self.assertEqual(found[0]["error"], "")


class FirstSetupRestore(unittest.TestCase):
    """/restore, and the option on / and /setup, on a box that is not set up and on one that is."""

    def setUp(self):
        os.environ["SOLAR_COMPOSE"] = "true"
        import solar_web
        self.web_mod = solar_web
        self.stack = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.stack, "state"))
        self.old, solar_web.STACK = solar_web.STACK, self.stack
        self.found = [{**STICK_A, "backups": SNAPS, "error": ""}, {**STICK_B, "backups": [], "error": ""}]
        self.runs = []
        self.scans = []
        self.patches = [mock.patch.object(backup, "find_backups", lambda stack: self.scans.append(1) or self.found),
                        mock.patch.object(firstrestore.subprocess, "run", self.fake_run)]
        for p in self.patches:
            p.start()
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), solar_web.Handler)
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.web.server_port}"

    def tearDown(self):
        self.web.shutdown()
        self.web.server_close()
        for p in self.patches:
            p.stop()
        self.web_mod.STACK = self.old

    def fake_run(self, cmd, **kw):
        if cmd[0] == "systemd-run":                       # (subprocess is shared: other pages run their own commands)
            self.runs.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def get(self, p):
        r = urllib.request.urlopen(self.base + p)
        return r.status, r.read().decode()

    def post(self, p, form):
        req = urllib.request.Request(self.base + p, data=urllib.parse.urlencode(form).encode(), method="POST")
        try:
            r = urllib.request.urlopen(req)
            return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode()

    def configure(self):
        write(os.path.join(self.stack, "state", "site.json"), json.dumps({"name": "Home", "time_zone": "America/Denver"}))

    def test_unconfigured_box_offers_it_without_scanning(self):
        for p in ("/", "/setup"):
            self.assertIn("href='/restore'", self.get(p)[1], p)
        self.assertEqual(self.scans, [])                  # no mounting for a page view of / or /setup

    def test_configured_box_does_not_offer_it(self):
        self.configure()
        for p in ("/", "/setup"):
            self.assertNotIn("/restore", self.get(p)[1], p)

    def test_page_lists_sticks_and_preselects_the_only_one_with_a_backup(self):
        code, page = self.get("/restore")
        self.assertEqual(code, 200)
        self.assertIn("newest backup 2026-12-02 01:30:07, 2 backups, with the inverter history", page)
        self.assertIn("no backup on this stick", page)
        self.assertEqual(page.count("type='radio'"), 1)
        self.assertRegex(page, r"value='AAAA-1111'[^>]*checked")
        self.assertIn("Kingston &lt;b&gt;X&lt;/b&gt;", page)         # from the stick: escaped

    def test_page_with_two_restorable_sticks_preselects_none(self):
        self.found[1]["backups"] = SNAPS[:1]
        page = self.get("/restore")[1]
        self.assertEqual(page.count("type='radio'"), 2)
        self.assertNotIn("checked", page.split("<fieldset>")[1].split("</fieldset>")[0])

    def test_page_shows_a_stick_error_and_no_stick(self):
        self.found = [{**STICK_A, "backups": None, "error": "could not mount <it>"}]
        page = self.get("/restore")[1]
        self.assertIn("can't be read", page)
        self.assertIn("could not mount &lt;it&gt;", page)
        self.assertNotIn("<button>Restore</button>", page)
        self.found = []
        self.assertIn("Plug in the old box's backup stick", self.get("/restore")[1])

    def test_page_shows_progress_and_disables_the_button(self):
        backup.record(self.stack, result="restoring", message="restoring from the stick", started=int(time.time()))
        page = self.get("/restore")[1]
        self.assertIn("<b>Restoring</b>", page)
        self.assertNotIn("<button>Restore</button>", page)
        self.assertEqual(self.scans, [])                  # the stick is in use: not mounted again
        backup.record(self.stack, result="error", message="restore failed: boom", started=int(time.time()))
        page = self.get("/restore")[1]
        self.assertIn("<b>Failed</b>: restore failed: boom", page)
        self.assertIn("<button>Restore</button>", page)

    def test_configured_box_is_sent_to_backups_and_refuses_the_post(self):
        self.configure()
        opener = urllib.request.build_opener(type("NoRedirect", (urllib.request.HTTPRedirectHandler,),
                                                  {"redirect_request": lambda *a, **k: None}))
        with self.assertRaises(urllib.error.HTTPError) as e:
            opener.open(self.base + "/restore")
        e.exception.close()
        self.assertEqual((e.exception.code, e.exception.headers["Location"]), (303, "/backup"))
        code, _ = self.post("/restore", {"uuid": "AAAA-1111", "confirm": "1"})
        self.assertEqual(code, 403)
        self.assertEqual(self.runs, [])

    def test_post_needs_a_known_stick_with_a_backup_and_the_tick(self):
        for form in ({"uuid": "AAAA-1111"},                              # not ticked
                     {"uuid": "ZZZZ-9999; reboot", "confirm": "1"},      # not one of the sticks
                     {"uuid": "BBBB-2222", "confirm": "1"},              # a stick with no backup
                     {"confirm": "1"}):
            self.assertEqual(self.post("/restore", form)[0], 400, form)
        self.assertEqual(self.runs, [])

    def test_valid_post_starts_one_restore_of_that_stick(self):
        code, page = self.post("/restore", {"uuid": "AAAA-1111", "confirm": "1"})
        self.assertEqual(code, 200)
        self.assertIn("Restoring", page)
        self.assertEqual(len(self.runs), 1)
        cmd = self.runs[0]
        self.assertEqual(cmd[0], "systemd-run")
        self.assertIn("--no-block", cmd)
        self.assertEqual(cmd[cmd.index("restore"):], ["restore", "--stack", self.stack, "--uuid", "AAAA-1111"])
        self.assertEqual(backup.record(self.stack)["result"], "restoring")
        # a second press while it runs starts nothing more
        self.assertEqual(self.post("/restore", {"uuid": "AAAA-1111", "confirm": "1"})[0], 409)
        self.assertEqual(len(self.runs), 1)

    def test_a_restore_that_cannot_start_does_not_look_like_one_running(self):
        """If systemd-run refuses, the status says so: "restoring" left behind would lock the button for hours."""
        self.fake_run = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "Unit solar-restore.service exists")
        for p in self.patches:
            p.stop()
        self.patches[1] = mock.patch.object(firstrestore.subprocess, "run", self.fake_run)
        for p in self.patches:
            p.start()
        code, page = self.post("/restore", {"uuid": "AAAA-1111", "confirm": "1"})
        self.assertEqual(code, 500)
        self.assertIn("Could not start the restore", page)
        st = backup.record(self.stack)
        self.assertEqual(st["result"], "error")
        self.assertTrue(st["message"].startswith("restore failed"))
        self.assertFalse(firstrestore.running(self.stack))


    def test_a_backup_from_a_newer_version_cannot_be_picked(self):
        newer = [{**SNAPS[-1], "version": "v0.2.99"}]
        self.found = [{**STICK_A, "backups": newer, "error": ""}]
        with mock.patch.object(backup, "box_version", lambda stack: "v0.2.77"):
            code, page = self.get("/restore")
            self.assertIn("Can't be restored here", page)
            self.assertIn("v0.2.99", page)
            self.assertNotIn("type='radio'", page)
            self.assertNotIn("<button>Restore</button>", page)
            self.assertEqual(self.post("/restore", {"uuid": "AAAA-1111", "confirm": "1"})[0], 400)
        self.assertEqual(self.runs, [])

    def test_an_older_backup_can_be_picked_with_a_note(self):
        self.found = [{**STICK_A, "backups": [{**SNAPS[-1], "version": "v0.2.70"}], "error": ""}]
        with mock.patch.object(backup, "box_version", lambda stack: "v0.2.77"):
            code, page = self.get("/restore")
            self.assertIn("<b>Note</b>", page)
            self.assertIn("older than this box", page)
            self.assertIn("type='radio'", page)
            self.assertEqual(self.post("/restore", {"uuid": "AAAA-1111", "confirm": "1"})[0], 200)
        self.assertEqual(len(self.runs), 1)



if __name__ == "__main__":
    unittest.main()

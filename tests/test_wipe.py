"""Tests for erasing a box (setup/wipe.py and the /wipe page). Nothing here touches a real box: every stack is a
temporary directory (a copy of the repository's stack/ with generated files added) and subprocess.run is faked.
Run: python3 -m unittest discover -s tests -v"""
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

REPO = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(REPO, "setup"))
import backup  # noqa: E402
import modules  # noqa: E402
import sshaccess  # noqa: E402
import support  # noqa: E402
import wipe  # noqa: E402


class Fake:
    """subprocess.run that records every command and can fail some."""

    def __init__(self, fail=None, active=()):
        self.calls = []
        self.fail = fail or (lambda cmd: False)
        self.active = set(active)
        self.hooks = []

    def __call__(self, cmd, *a, **kw):
        cmd = list(cmd)
        self.calls.append(cmd)
        for h in self.hooks:
            h(cmd)
        if cmd[:2] == ["systemctl", "is-active"]:
            on = cmd[-1] in self.active
            return subprocess.CompletedProcess(cmd, 0 if on else 3, "active\n" if on else "inactive\n", "")
        bad = self.fail(cmd)
        return subprocess.CompletedProcess(cmd, 1 if bad else 0, "", "boom" if bad else "")

    def kinds(self):
        out = []
        for c in self.calls:
            if c[:2] == ["systemctl", "is-active"]:
                continue                    # the busy check: asked before and after, not part of the order under test
            if c[:2] == ["docker", "compose"] and "down" in c:
                out.append("down")
            elif c[:2] == ["docker", "compose"] and "up" in c:
                out.append("up")
            elif c[:3] == ["docker", "volume", "rm"]:
                out.append("volume")
            elif any(x.endswith("solar_setup.py") for x in c):
                out.append("setup")
            elif c[0] == "systemctl":
                out.append("systemctl " + c[1])
            elif c[0] == "systemd-run":
                out.append("systemd-run")
            else:
                out.append(" ".join(c[:3]))
        return out

    def of(self, kind):
        return [c for c in self.calls if c[:2] != ["systemctl", "is-active"] and self.kinds_of(c) == kind]

    def kinds_of(self, c):
        keep, self.calls = self.calls, [c]
        try:
            return self.kinds()[0]
        finally:
            self.calls = keep


def tree(root):
    """{relative path: sha256 or 'dir' or 'link:target'} of everything under root."""
    out = {}
    for d, dirs, files in os.walk(root):
        for n in dirs + files:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                out[rel] = "link:" + os.readlink(p)
            elif os.path.isdir(p):
                out[rel] = "dir"
            else:
                out[rel] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return out


def populate(stack, name="Cabin"):
    """A box that has been running: the generated and runtime files wipe.py has to remove."""
    def w(rel, text="x"):
        p = os.path.join(stack, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    w(".env", "GF_SECURITY_ADMIN_PASSWORD=secret\nCOMPOSE_PROFILES=tunnel,zwave\n")
    w("bridge/config.yml")
    w("mosquitto/passwd", "bridge:hash\n")
    for f in ("share.conf", "share.crt", "share.key", "acl"):
        w(f"mosquitto/conf.d/{f}")
    w("homeassistant/configuration.yaml")
    w("homeassistant/.storage/core.config_entries")
    w("homeassistant/home-assistant_v2.db", "db")
    w("go2rtc/go2rtc.yaml", "streams: {}")
    w("zigbee2mqtt/configuration.yaml")
    w("zigbee2mqtt/coordinator_backup.json")
    w("zwave/box-settings.json")
    w("mirror/mirror1.yml")
    w("ntfy/server.yml")
    w("state/site.json", json.dumps({"name": name}))
    w("state/secrets.json", "{}")
    w("state/modules/backup.json", json.dumps({"version": 1, "enabled": True, "settings": {"uuid": "ABCD", "history": True}}))
    w("state/esphome/secrets.yaml")


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.realpath(self.tmp.name)
        self.stack = os.path.join(self.root, "opt", "stack")
        shutil.copytree(os.path.join(REPO, "stack"), self.stack, symlinks=True)
        populate(self.stack)
        self.outside = os.path.join(self.root, "outside")
        os.makedirs(self.outside)
        with open(os.path.join(self.outside, "precious"), "w") as f:
            f.write("keep me")
        self.fake = Fake()
        env = {k: v for k, v in os.environ.items() if k != "SOLAR_COMPOSE"}
        for patch in (mock.patch("subprocess.run", self.fake), mock.patch.dict(os.environ, env, clear=True),
                      mock.patch.object(support, "ROOT", os.path.join(self.root, "sys"))):
            patch.start()
            self.addCleanup(patch.stop)

    def shipped(self):
        """The files the repository ships under stack/ (the copy made in setUp, before populate added to it)."""
        out = {}
        for d, _dirs, files in os.walk(os.path.join(REPO, "stack")):
            for n in files:
                rel = os.path.relpath(os.path.join(d, n), os.path.join(REPO, "stack"))
                out[rel] = hashlib.sha256(open(os.path.join(d, n), "rb").read()).hexdigest()
        return out

    def assert_shipped_intact(self):
        for rel, digest in self.shipped().items():
            p = os.path.join(self.stack, rel)
            self.assertTrue(os.path.exists(p), f"{rel} was removed")
            self.assertEqual(hashlib.sha256(open(p, "rb").read()).hexdigest(), digest, f"{rel} changed")


class Wipe(Case):
    def test_wipe_removes_what_is_the_box_s_own_and_keeps_what_ships(self):
        seen = {}

        def hook(cmd):
            if cmd[:2] == ["docker", "compose"] and "down" in cmd:
                seen["env_at_down"] = os.path.exists(os.path.join(self.stack, ".env"))   # compose needs it to read the file
            if any(x.endswith("solar_setup.py") for x in cmd):
                seen["state_at_setup"] = os.path.exists(os.path.join(self.stack, "state"))
                seen["ha_at_setup"] = os.path.exists(os.path.join(self.stack, "homeassistant"))
        self.fake.hooks.append(hook)
        self.assertEqual(wipe.wipe(self.stack), 0)
        for rel, _what in wipe.ERASE:
            self.assertFalse(os.path.lexists(os.path.join(self.stack, rel)), rel)
        self.assert_shipped_intact()
        self.assertTrue(seen["env_at_down"])
        self.assertFalse(seen["state_at_setup"] or seen["ha_at_setup"])       # first-boot config is made on a clean stack
        k = self.fake.kinds()
        self.assertEqual(k[0], "systemctl stop")
        order = [k.index("down"), k.index("volume"), k.index("setup"), k.index("up"), len(k) - 1 - k[::-1].index("systemctl start")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(k.count("down"), 1)
        self.assertEqual(k.count("setup"), 1)
        self.assertEqual(k.count("up"), 1)
        # the compose commands: every profile named (services that are on go too), volumes removed with the containers
        down = self.fake.of("down")[0]
        self.assertEqual(down[:5], ["docker", "compose", "--project-directory", self.stack, "--profile"])
        self.assertEqual([down[i + 1] for i, a in enumerate(down) if a == "--profile"], list(wipe.PROFILES))
        self.assertIn("--volumes", down)
        self.assertIn("--remove-orphans", down)
        self.assertEqual([c[-1] for c in self.fake.of("volume")], ["solar_" + v for v, _ in wipe.VOLUMES])
        self.assertEqual(self.fake.of("setup")[0][1:], [os.path.join(REPO, "setup", "solar_setup.py"), "--stack", self.stack, "--apply"])
        self.assertEqual(self.fake.of("up")[0], ["docker", "compose", "--project-directory", self.stack, "up", "-d", "--remove-orphans"])
        # the result is outside the stack, so it survives the erase
        st = wipe.status(self.stack)
        self.assertEqual(st["result"], "done")
        self.assertEqual(os.path.dirname(wipe.status_path(self.stack)), os.path.dirname(self.stack))
        self.assertTrue(all(s["ok"] for s in st["steps"]))

    def test_nothing_outside_the_stack_is_touched(self):
        before = tree(self.outside)
        wipe.wipe(self.stack)
        self.assertEqual(tree(self.outside), before)
        # and nothing a mounted backup stick would hold: no mount/umount, no stick path in any command
        for c in self.fake.calls:
            self.assertNotIn(c[0], ("mount", "umount", "rm"))
            if c[0] != "systemctl":                 # (pausing the backup timer and asking whether a backup runs are fine)
                self.assertFalse(any("solar-backup" in x or "disk/by-uuid" in x for x in c), c)

    def test_symlink_inside_a_removed_folder_is_not_followed(self):
        os.symlink(self.outside, os.path.join(self.stack, "homeassistant", "link-out"))
        os.symlink(os.path.join(self.outside, "precious"), os.path.join(self.stack, "state", "file-out"))
        wipe.wipe(self.stack)
        self.assertEqual(open(os.path.join(self.outside, "precious")).read(), "keep me")
        self.assertFalse(os.path.lexists(os.path.join(self.stack, "homeassistant")))

    def test_ssh_and_support_are_turned_off_with_their_own_functions(self):
        home = os.path.join(support.ROOT, "home", "solar", ".ssh")
        os.makedirs(home)
        ak = os.path.join(home, "authorized_keys")
        with open(ak, "w") as f:
            f.write("ssh-ed25519 OWNERKEY owner\n")
        sshaccess.enable.__globals__["support"]._set_keys("ssh-ed25519 HELPER x", sshaccess.MARK_BEGIN, sshaccess.MARK_END)
        for rel in (sshaccess.SUDOERS, sshaccess.SSHD_DROPIN, support.SUDOERS):
            os.makedirs(os.path.dirname(support.p(rel)), exist_ok=True)
            open(support.p(rel), "w").write("x")
        for mid, st in (("ssh", {"enabled": True, "keys": "ssh-ed25519 HELPER x", "sudo": True, "started_ssh": False}),
                        ("support", {"enabled": True, "token": "t", "ssh_key": "", "started_ssh": False})):
            p = os.path.join(self.stack, "state", "modules", f"{mid}.json")
            open(p, "w").write(json.dumps({"version": 1, "enabled": True, "settings": st}))
        plan = wipe.plan(self.stack)
        self.assertEqual([s["id"] for s in plan if s["kind"] == "outside"], ["ssh", "support"])
        self.assertEqual(wipe.wipe(self.stack), 0)
        text = open(ak).read()
        self.assertIn("OWNERKEY", text)                       # the owner's own key stays
        self.assertNotIn("HELPER", text)
        for rel in (sshaccess.SUDOERS, sshaccess.SSHD_DROPIN, support.SUDOERS):
            self.assertFalse(os.path.exists(support.p(rel)), rel)
        # undone before the containers went (the settings that say what to undo are erased with state/)
        k = self.fake.kinds()
        self.assertLess(k.index("systemctl restart"), k.index("down"))
        self.assertTrue(any("cloudflared-support" in c for c in self.fake.calls))

    def test_failure_when_turning_ssh_off_changes_nothing_and_starts_the_stack(self):
        p = os.path.join(self.stack, "state", "modules", "ssh.json")
        open(p, "w").write(json.dumps({"version": 1, "enabled": True, "settings": {"enabled": True, "keys": "k"}}))
        before = tree(self.stack)
        with mock.patch.object(sshaccess, "disable", side_effect=OSError("disk full")):
            self.assertEqual(wipe.wipe(self.stack), 1)
        self.assertNotIn("down", self.fake.kinds())
        self.assertIn("up", self.fake.kinds())
        after = tree(self.stack)
        self.assertEqual({k: v for k, v in after.items() if k != "state/modules/ssh.json"},
                         {k: v for k, v in before.items() if k != "state/modules/ssh.json"})

    def test_a_failing_compose_down_is_reported_and_the_stack_is_started_again(self):
        self.fake.fail = lambda c: c[:2] == ["docker", "compose"] and "down" in c
        before = tree(self.stack)
        self.assertEqual(wipe.wipe(self.stack), 1)
        st = wipe.status(self.stack)
        self.assertEqual(st["result"], "error")
        self.assertIn("docker compose down failed", st["message"])
        self.assertIn("boom", st["message"])
        self.assertIn("Done before that", st["message"])
        self.assertEqual(tree(self.stack), before)                 # nothing was removed
        self.assertEqual(self.fake.kinds().count("up"), 1)
        self.assertNotIn("setup", self.fake.kinds())               # no need to rebuild what is still there
        self.assertEqual(self.fake.kinds()[-2:], ["systemctl start", "systemctl restart"])   # jobs resumed

    def test_a_failure_while_removing_files_regenerates_and_starts(self):
        real = wipe.remove

        def flaky(real_stack, rel):
            if rel == "zwave":
                raise OSError("device busy")
            return real(real_stack, rel)
        with mock.patch.object(wipe, "remove", flaky):
            self.assertEqual(wipe.wipe(self.stack), 1)
        st = wipe.status(self.stack)
        self.assertEqual(st["result"], "error")
        self.assertIn("deleting zwave", st["message"])
        self.assertIn("device busy", st["message"])
        k = self.fake.kinds()
        self.assertLess(k.index("down"), k.index("setup"))
        self.assertLess(k.index("setup"), k.index("up"))
        self.assertTrue(os.path.exists(os.path.join(self.stack, "zwave")))        # what failed is still there, and said so
        self.assertFalse(os.path.exists(os.path.join(self.stack, "homeassistant")))  # what came before it went

    def test_a_failing_start_is_reported_as_such(self):
        self.fake.fail = lambda c: c[:2] == ["docker", "compose"] and "up" in c
        self.assertEqual(wipe.wipe(self.stack), 1)
        st = wipe.status(self.stack)
        self.assertEqual(st["result"], "error")
        self.assertIn("could not be started", st["message"])
        self.assertEqual(self.fake.kinds().count("up"), 2)         # the start, and the recovery attempt

    def test_busy_stops_it_before_anything_is_changed(self):
        backup.record(self.stack, result="running", started=int(time.time()))
        before = tree(self.stack)
        with self.assertRaisesRegex(wipe.Refused, "backup or restore"):
            wipe.wipe(self.stack)
        self.assertEqual(tree(self.stack), before)
        self.assertEqual([k for k in self.fake.kinds() if not k.startswith("systemctl is-active")], [])
        # a status left behind by a job that died long ago doesn't block
        backup.record(self.stack, result="running", started=int(time.time()) - 5 * 3600)
        self.assertEqual(wipe.busy(self.stack), "")
        self.fake.active = {"solar-restore.service"}
        self.assertIn("solar-restore", wipe.busy(self.stack))

    def test_only_one_erase_at_a_time(self):
        import fcntl
        lock = open(os.path.join(os.path.dirname(self.stack), "wipe.lock"), "w")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with self.assertRaisesRegex(wipe.Refused, "another erase"):
            wipe.wipe(self.stack)
        lock.close()
        self.assertEqual(self.fake.calls, [])


class Refusals(Case):
    def refuses(self, stack, pattern=""):
        with self.assertRaisesRegex(wipe.Refused, pattern):
            wipe.wipe(stack)
        self.assertEqual(self.fake.calls, [])

    def test_bad_stack_directories(self):
        self.refuses("/", "not a solar monitor stack")
        self.refuses("relative/stack", "absolute")
        self.refuses("", "no stack")
        self.refuses(os.path.expanduser("~"), "not a solar monitor stack")
        self.refuses("/home", "not a solar monitor stack")
        self.refuses("/opt", "not a solar monitor stack")
        self.refuses(os.path.join(self.root, "does-not-exist"), "compose.yaml|not a directory")
        empty = os.path.join(self.root, "empty")
        os.makedirs(empty)
        self.refuses(empty, "compose.yaml")
        other = os.path.join(self.root, "other")          # some other project's compose file
        os.makedirs(other)
        open(os.path.join(other, "compose.yaml"), "w").write("name: shop\nservices: {}\n")
        self.refuses(other, "compose.yaml")
        self.refuses(self.stack + "/state", "compose.yaml")   # a folder inside the stack

    def test_a_link_to_the_stack_from_a_home_directory_is_resolved(self):
        link = os.path.join(self.root, "link-to-root")
        os.symlink("/", link)
        self.refuses(link, "not a solar monitor stack")

    def test_symlinked_targets_that_leave_the_stack(self):
        shutil.rmtree(os.path.join(self.stack, "state"))
        os.symlink(self.outside, os.path.join(self.stack, "state"))
        before = tree(self.outside)
        self.refuses(self.stack, "outside the stack")
        self.assertEqual(tree(self.outside), before)
        self.assertTrue(os.path.exists(os.path.join(self.stack, "homeassistant")))   # nothing else was touched

    def test_a_symlinked_parent_folder(self):
        shutil.rmtree(os.path.join(self.stack, "mosquitto", "conf.d"))
        os.makedirs(os.path.join(self.outside, "conf.d"))
        open(os.path.join(self.outside, "conf.d", "share.conf"), "w").write("outside")
        os.symlink(os.path.join(self.outside, "conf.d"), os.path.join(self.stack, "mosquitto", "conf.d"))
        self.refuses(self.stack, "outside the stack")
        self.assertEqual(open(os.path.join(self.outside, "conf.d", "share.conf")).read(), "outside")
        with self.assertRaises(wipe.Refused):
            wipe.remove(self.stack, "mosquitto/conf.d/share.conf")

    def test_names_are_fixed_relative_paths(self):
        for bad in ("/etc", "../x", "state/../../x", ""):
            with self.assertRaises(wipe.Refused):
                wipe.remove(self.stack, bad)
        for rel, _ in wipe.ERASE:
            self.assertFalse(os.path.isabs(rel) or ".." in rel.split("/") or any(c in rel for c in "*?[]"), rel)


class PlanAndCli(Case):
    def test_plan_changes_nothing(self):
        before = tree(self.stack)
        steps = wipe.plan(self.stack)
        self.assertEqual(tree(self.stack), before)
        self.assertEqual(self.fake.calls, [])
        kinds = [s["kind"] for s in steps]
        self.assertEqual(kinds[0], "pause")
        self.assertLess(kinds.index("containers"), kinds.index("volume"))
        self.assertLess(kinds.index("volume"), kinds.index("path"))
        self.assertLess(kinds.index("path"), kinds.index("regenerate"))
        self.assertEqual(kinds[-2:], ["start", "resume"])
        self.assertEqual([s["name"] for s in steps if s["kind"] == "volume"], ["solar_" + v for v, _ in wipe.VOLUMES])
        paths = [s["path"] for s in steps if s["kind"] == "path"]
        self.assertIn(os.path.join(self.stack, "homeassistant"), paths)
        self.assertNotIn(os.path.join(self.stack, "compose.yaml"), paths)
        # a path that isn't there isn't listed
        shutil.rmtree(os.path.join(self.stack, "zwave"))
        self.assertNotIn(os.path.join(self.stack, "zwave"), [s["path"] for s in wipe.plan(self.stack) if s["kind"] == "path"])

    def test_plan_reads_a_box_without_module_files_without_creating_them(self):
        shutil.rmtree(os.path.join(self.stack, "state"))
        wipe.plan(self.stack)
        self.assertFalse(os.path.exists(os.path.join(self.stack, "state")))

    def main(self, *args):
        with mock.patch.object(sys, "argv", ["wipe.py", *args]), mock.patch("builtins.print") as pr:
            rc = wipe.main()
        return rc, "\n".join(" ".join(str(x) for x in c.args) for c in pr.call_args_list)

    def test_cli_plan(self):
        before = tree(self.stack)
        rc, out = self.main("plan", "--stack", self.stack)
        self.assertEqual(rc, 0)
        self.assertIn("solar_vm-data", out)
        self.assertEqual(tree(self.stack), before)
        self.assertEqual(self.fake.calls, [])

    def test_cli_run_without_yes_deletes_nothing(self):
        before = tree(self.stack)
        rc, out = self.main("run", "--stack", self.stack)
        self.assertEqual(rc, 2)
        self.assertIn("Nothing was changed", out)
        self.assertEqual(tree(self.stack), before)
        self.assertEqual(self.fake.calls, [])

    def test_cli_refuses_a_bad_stack(self):
        rc, out = self.main("run", "--yes", "--stack", "/")
        self.assertEqual(rc, 3)
        self.assertIn("refused", out)
        self.assertEqual(self.fake.calls, [])

    def test_cli_run_yes(self):
        rc, _ = self.main("run", "--yes", "--stack", self.stack)
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.exists(os.path.join(self.stack, "homeassistant")))


class Page(Case):
    def setUp(self):
        super().setUp()
        import solar_web
        self.web_mod = solar_web
        old, solar_web.STACK = solar_web.STACK, self.stack
        self.addCleanup(setattr, solar_web, "STACK", old)
        self.web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), solar_web.Handler)
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.base = f"http://127.0.0.1:{self.web.server_port}"

    def get(self, path):
        return urllib.request.urlopen(self.base + path).read().decode()

    def post(self, path, fields, headers=None):
        req = urllib.request.Request(self.base + path, data=urllib.parse.urlencode(fields).encode(), method="POST",
                                     headers=headers or {})
        try:
            r = urllib.request.urlopen(req)
        except urllib.error.HTTPError as e:
            self.addCleanup(e.close)
            return e.code, e.read().decode()
        return r.status, r.read().decode()

    def starts(self):
        return self.fake.of("systemd-run")

    def destructive(self):
        """What the page's requests ran that changes the stack (rendering any page can run module migrations, which
        is not the erase)."""
        return [k for k in self.fake.kinds() if k in ("systemd-run", "down", "up", "setup", "volume", "systemctl stop")]

    def test_page_shows_the_plan_and_what_stays(self):
        open(os.path.join(self.stack, "state", "modules", "tunnel.json"), "w").write(
            json.dumps({"version": 1, "enabled": True, "settings": {"enabled": True, "tunnel_id": "t1"}}))
        page = self.get("/wipe")
        self.assertEqual(self.starts(), [])
        self.assertIn("Delete homeassistant:", page)
        self.assertIn("solar_vm-data", page)
        self.assertIn("What stays", page)
        self.assertIn("USB backup stick", page)
        self.assertIn("What this can't undo", page)
        self.assertIn("Cloudflare", page)
        self.assertIn("probe board", page)
        self.assertIn("<code>Cabin</code>", page)
        self.assertNotIn("Delete zwave/box-settings.json", page)         # whole folders are named, not their files
        shutil.rmtree(os.path.join(self.stack, "state"))
        self.assertIn("the word <code>erase</code>", self.get("/wipe"))

    def test_page_warns_about_backups(self):
        shutil.rmtree(os.path.join(self.stack, "state", "modules"))
        page = self.get("/wipe")
        self.assertIn("No backup stick is set up", page)
        self.assertIn("href='/backup'", page)
        backup.save_settings(self.stack, {"uuid": "ABCD", "history": True})
        self.assertIn("no backup has succeeded yet", self.get("/wipe"))
        backup.record(self.stack, result="ok", last_ok=int(time.time()) - 3 * 86400)
        self.assertIn("more than 2 days ago", self.get("/wipe"))
        backup.record(self.stack, result="ok", last_ok=int(time.time()) - 3600)
        page = self.get("/wipe")
        self.assertIn("The newest good backup is from", page)
        self.assertNotIn("2 days ago", page)

    def test_pages_link_to_it(self):
        self.assertIn('href="/wipe"', self.get("/setup"))
        self.assertIn('href="/wipe"', self.get("/backup"))

    def test_unconfirmed_posts_start_nothing(self):
        for fields in ({}, {"confirm": "1"}, {"confirm_name": "Cabin"}, {"confirm": "1", "confirm_name": ""},
                       {"confirm": "1", "confirm_name": "cabin"}, {"confirm": "1", "confirm_name": "Cabin 2"},
                       {"confirm": "yes", "confirm_name": "Cabin"}, {"confirm": "0", "confirm_name": "Cabin"},
                       {"confirm": "1", "confirm_name": "erase"}):
            code, body = self.post("/wipe", fields)
            self.assertEqual(code, 400, fields)
        self.assertEqual(self.destructive(), [])
        self.assertEqual(wipe.status(self.stack), {})
        self.assertTrue(os.path.exists(os.path.join(self.stack, "homeassistant")))

    def test_a_box_without_a_name_needs_the_word_erase(self):
        os.remove(os.path.join(self.stack, "state", "site.json"))
        self.assertEqual(self.post("/wipe", {"confirm": "1", "confirm_name": "Solar"})[0], 400)
        self.assertEqual(self.starts(), [])
        self.assertEqual(self.post("/wipe", {"confirm": "1", "confirm_name": "erase"})[0], 202)
        self.assertEqual(len(self.starts()), 1)

    def test_confirmed_post_starts_exactly_one_unit(self):
        code, body = self.post("/wipe", {"confirm": "1", "confirm_name": " Cabin "})
        self.assertEqual(code, 202)
        runs = self.starts()
        self.assertEqual(len(runs), 1)
        cmd = runs[0]
        self.assertEqual(cmd[:4], ["systemd-run", "--unit=solar-wipe", "--collect", "--no-block"])
        self.assertEqual(cmd[4:], [sys.executable, os.path.join(REPO, "setup", "wipe.py"), "run", "--yes", "--stack", self.stack])
        self.assertEqual(self.destructive(), ["systemd-run"])                              # nothing else ran
        self.assertTrue(os.path.exists(os.path.join(self.stack, "homeassistant")))       # the unit does the work, not the page
        self.assertEqual(wipe.status(self.stack)["result"], "starting")
        # a second post while it's starting is refused, and starts nothing
        code, body = self.post("/wipe", {"confirm": "1", "confirm_name": "Cabin"})
        self.assertEqual(code, 409)
        self.assertIn("already running", body)
        self.assertEqual(len(self.starts()), 1)

    def test_refused_while_a_backup_restore_or_update_runs(self):
        backup.record(self.stack, result="restoring", started=int(time.time()))
        code, body = self.post("/wipe", {"confirm": "1", "confirm_name": "Cabin"})
        self.assertEqual((code, "backup or restore" in body), (409, True))
        backup.record(self.stack, result="ok")
        self.fake.active = {"solar-update.service"}
        self.assertEqual(self.post("/wipe", {"confirm": "1", "confirm_name": "Cabin"})[0], 409)
        self.fake.active = {"solar-wipe.service"}
        self.assertEqual(self.post("/wipe", {"confirm": "1", "confirm_name": "Cabin"})[0], 409)
        self.assertEqual(self.starts(), [])

    def test_a_post_from_another_site_is_refused(self):
        fields = {"confirm": "1", "confirm_name": "Cabin"}
        for origin in ("http://evil.example", "null"):
            self.assertEqual(self.post("/wipe", fields, {"Origin": origin})[0], 403)
        self.assertEqual(self.starts(), [])
        self.assertEqual(self.post("/wipe", fields, {"Origin": self.base})[0], 202)

    def test_a_get_never_starts_anything(self):
        self.get("/wipe?confirm=1&confirm_name=Cabin")
        self.assertEqual(self.starts(), [])
        self.assertEqual(wipe.status(self.stack), {})

    def test_a_failed_start_says_so(self):
        self.fake.fail = lambda c: c[0] == "systemd-run"
        code, body = self.post("/wipe", {"confirm": "1", "confirm_name": "Cabin"})
        self.assertEqual(code, 500)
        self.assertEqual(wipe.status(self.stack)["result"], "error")
        self.assertEqual(self.post("/wipe", {"confirm": "1", "confirm_name": "Cabin"})[0], 500)   # not stuck as "running"

    def test_after_the_erase_the_box_is_not_set_up_yet_and_says_when_it_was_erased(self):
        self.assertEqual(wipe.wipe(self.stack), 0)
        site = self.web_mod.load_site()
        self.assertFalse(site["_configured"])
        start = self.get("/")
        self.assertIn("This box was erased at", start)
        self.assertIn("Finish setup", start)
        self.assertIn("not set up yet", start)
        self.assertIn("This box was erased at", self.get("/wipe"))
        # once the box is set up again the line goes
        os.makedirs(os.path.join(self.stack, "state"), exist_ok=True)
        open(os.path.join(self.stack, "state", "site.json"), "w").write(json.dumps({"name": "New"}))
        self.assertNotIn("This box was erased at", self.get("/"))

    def test_a_running_or_failed_erase_shows_on_the_start_page(self):
        wipe.record(self.stack, result="running", started=int(time.time()))
        self.assertIn("This box is being erased", self.get("/"))
        wipe.record(self.stack, result="error", message="x", finished=int(time.time()))
        self.assertIn("did not finish", self.get("/"))


class Inventory(unittest.TestCase):
    """Fails when something is added that the erase doesn't know about: a volume, a bind mount, a profile, a generated
    file in .gitignore or a module. Add it to wipe.py (ERASE, KEEP, VOLUMES, PROFILES, MODULES) after deciding which."""

    @classmethod
    def setUpClass(cls):
        import yaml
        with open(os.path.join(REPO, "stack", "compose.yaml")) as f:
            cls.compose = yaml.safe_load(f)
        cls.erase = [rel for rel, _ in wipe.ERASE]

    def covered(self, rel):
        return (rel in self.erase or rel in wipe.KEEP or any(rel.startswith(e + "/") for e in self.erase)
                or any(rel.startswith(k + "/") for k in wipe.KEEP))

    def test_named_volumes(self):
        self.assertEqual(sorted(self.compose["volumes"]), sorted(v for v, _ in wipe.VOLUMES))
        used = {v.split(":")[0] for s in self.compose["services"].values() for v in s.get("volumes", [])
                if not v.startswith(("./", "/", "$"))}
        self.assertEqual(used, set(self.compose["volumes"]))
        self.assertEqual(self.compose["name"], "solar")

    def test_profiles(self):
        profiles = {p for s in self.compose["services"].values() for p in s.get("profiles", [])}
        self.assertEqual(profiles, set(wipe.PROFILES))

    def test_bind_mounts_and_env_files(self):
        mounts = set()
        for s in self.compose["services"].values():
            for v in s.get("volumes", []):
                if v.startswith("./"):
                    mounts.add(v.split(":")[0][2:].rstrip("/"))
            env = s.get("env_file", [])
            for e in [env] if isinstance(env, (str, dict)) else env:
                mounts.add((e["path"] if isinstance(e, dict) else e).removeprefix("./"))
        mounts.discard("")                           # "./" (the backup service mounts the whole stack read-write)
        self.assertGreater(len(mounts), 10)
        for m in sorted(mounts):
            self.assertTrue(self.covered(m), f"{m} is bind-mounted by compose.yaml but wipe.py neither erases nor keeps it")

    def test_gitignored_files_are_erased(self):
        for line in open(os.path.join(REPO, "stack", ".gitignore")):
            line = line.strip()
            if line and not line.startswith("#"):
                self.assertIn(line.rstrip("/"), self.erase, f"{line} is generated per box (stack/.gitignore) but isn't erased")

    def test_shipped_files_are_never_in_the_erase_list(self):
        for d, _dirs, files in os.walk(os.path.join(REPO, "stack")):
            for n in files:
                rel = os.path.relpath(os.path.join(d, n), os.path.join(REPO, "stack"))
                for e in self.erase:
                    self.assertFalse(rel == e or rel.startswith(e + "/"), f"{rel} is shipped but would be erased as {e}")

    def test_everything_kept_exists_in_the_repository(self):
        for rel in wipe.KEEP:
            self.assertTrue(os.path.exists(os.path.join(REPO, "stack", rel)), rel)
            self.assertTrue(wipe.KEEP[rel])

    def test_every_module_is_accounted_for(self):
        self.assertEqual(sorted(m.id for m in modules.all_modules()), sorted(wipe.MODULES))
        self.assertTrue(all(wipe.MODULES.values()))

    def test_what_modules_write_in_the_stack_is_covered(self):
        """Paths the setup code builds under the stack directory (os.path.join(stack, "<top>", ...)) are all known."""
        import re
        tops = set()
        for d, _dirs, files in os.walk(os.path.join(REPO, "setup")):
            for n in files:
                if n.endswith(".py"):
                    tops |= set(re.findall(r'os\.path\.join\((?:self\.)?(?:args\.|a\.)?stack, "([A-Za-z0-9_.-]+)"',
                                           open(os.path.join(d, n)).read()))
        known = {r.split("/")[0] for r in self.erase} | {k.split("/")[0] for k in wipe.KEEP} | {"compose.yaml"}
        self.assertEqual(tops - known, set(), "the setup code writes here, and wipe.py has never heard of it")


if __name__ == "__main__":
    unittest.main()

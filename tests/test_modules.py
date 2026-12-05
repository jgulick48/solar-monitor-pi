"""Tests for the module core (setup/modules/): settings files and their migration, and what an enabled or disabled
module contributes to the web pages and /api/ha.
Run: python3 -m unittest discover -s tests -v"""
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup"))
import modules  # noqa: E402
from modules import Module, Response  # noqa: E402


def new_stack():
    stack = tempfile.mkdtemp()
    os.makedirs(os.path.join(stack, "state"))
    return stack


class Modules(unittest.TestCase):
    def setUp(self):
        self.stack = new_stack()
        self.saved = modules._ALL
        modules.all_modules()            # the real ones, then the test's own added below

    def tearDown(self):
        modules._ALL = self.saved

    def add(self, m):
        modules._ALL = modules.all_modules() + [m]
        return m

    def test_backup_is_found(self):
        self.assertIn("backup", [m.id for m in modules.all_modules()])

    def test_backup_settings_move_over_from_the_old_file(self):
        old = os.path.join(self.stack, "state", "backup.json")
        with open(old, "w") as f:
            json.dump({"uuid": "62A1-77F0", "history": False}, f)
        os.utime(old, (1_700_000_000, 1_700_000_000))
        d = modules.settings(self.stack, "backup")
        self.assertEqual((d["uuid"], d["history"], d["chosen_at"]), ("62A1-77F0", False, 1_700_000_000))
        with open(modules.path(self.stack, "backup")) as f:
            stored = json.load(f)
        self.assertEqual((stored["version"], stored["enabled"]), (1, True))
        self.assertTrue(os.path.exists(old))           # left in place: rolling back to an older release still works
        self.assertEqual(oct(os.stat(modules.path(self.stack, "backup")).st_mode & 0o777), "0o600")

    def test_fresh_box(self):
        d = modules.settings(self.stack, "backup")
        self.assertEqual((modules.load(self.stack, "backup")["enabled"], d["uuid"], d["history"]), (True, "", True))

    def test_version_upgrade_keeps_enabled(self):
        seen = []

        def migrate(stack, old, version):
            seen.append((old, version))
            return {**(old or {}), "b": 2}
        self.add(Module(id="demo", title="Demo", version=2, migrate=migrate, defaults={"a": 0, "b": 0}))
        os.makedirs(os.path.dirname(modules.path(self.stack, "demo")))
        with open(modules.path(self.stack, "demo"), "w") as f:
            json.dump({"version": 1, "enabled": True, "settings": {"a": 1}}, f)
        d = modules.load(self.stack, "demo")
        self.assertEqual(seen, [({"a": 1}, 1)])
        self.assertEqual((d["version"], d["enabled"], d["settings"]), (2, True, {"a": 1, "b": 2}))
        modules.load(self.stack, "demo")
        self.assertEqual(len(seen), 1)                  # only once

    def test_save_keeps_enabled_and_version(self):
        modules.set_enabled(self.stack, "backup", False)
        modules.save(self.stack, "backup", {"uuid": "x"})
        d = modules.load(self.stack, "backup")
        self.assertEqual((d["enabled"], d["version"], d["settings"]), (False, 1, {"uuid": "x"}))
        self.assertEqual(modules.settings(self.stack, "backup")["history"], True)      # the default

    def test_disabled_module_contributes_nothing(self):
        modules.set_enabled(self.stack, "generator", False)          # their pages too; this test is about backups
        modules.set_enabled(self.stack, "notifications", False)
        self.assertEqual(modules.nav(self.stack), [("/backup", "Backups", "Backups")])
        self.assertIn("Backups", modules.cards(self.stack))
        self.assertIsNotNone(modules.route(self.stack, "GET", "/backup")[1])
        self.assertIn("backup_configured", modules.ha_fields(self.stack, {}))
        modules.set_enabled(self.stack, "backup", False)
        self.assertEqual(modules.nav(self.stack), [])
        self.assertNotIn("Backups", modules.cards(self.stack))
        self.assertEqual(modules.route(self.stack, "GET", "/backup"), (None, None))
        self.assertNotIn("backup_configured", modules.ha_fields(self.stack, {}))
        modules.set_enabled(self.stack, "backup", True)
        self.assertIsNotNone(modules.route(self.stack, "GET", "/backup")[1])

    def test_display_panels_are_cleaned_and_failures_left_out(self):
        good = Module(id="aa", title="AA", default_enabled=True, display_panel=lambda st, site: {
            "title": "AA", "level": "odd", "tiles": [{"k": "x", "v": 3, "tone": "<script>", "bar": 140}] * 10})
        bad = Module(id="bb", title="BB", default_enabled=True, display_panel=lambda st, site: 1 / 0)
        none = Module(id="cc", title="CC", default_enabled=True, display_panel=lambda st, site: None)
        modules._ALL = [good, bad, none]
        p = modules.display_panels(self.stack, {})
        self.assertEqual([x["id"] for x in p], ["aa"])
        self.assertEqual(p[0]["level"], "")
        self.assertEqual(len(p[0]["tiles"]), 8)
        self.assertEqual(p[0]["tiles"][0], {"k": "x", "v": "3", "s": "", "tone": "fg", "bar": 100})

    def test_ha_fields_need_the_module_prefix(self):
        self.add(Module(id="demo", title="Demo", default_enabled=True, ha_fields=lambda s, site: {"level": 1}))
        with self.assertRaises(ValueError):
            modules.ha_fields(self.stack, {})

    def test_a_failing_module_does_not_break_the_others(self):
        def boom(*a):
            raise RuntimeError("no")
        self.add(Module(id="demo", title="Demo", default_enabled=True, ha_fields=boom, card=boom))
        self.assertIn("backup_configured", modules.ha_fields(self.stack, {}))
        self.assertIn("Demo</b>: couldn't be shown", modules.cards(self.stack))
        with open(modules.path(self.stack, "backup"), "w") as f:
            f.write("{broken")
        self.assertNotIn("backup", [m.id for m in modules.enabled(self.stack)])

    def test_route_response(self):
        self.add(Module(id="demo", title="Demo", default_enabled=True,
                        routes={("POST", "/demo"): lambda stack, form: Response(location="/")}))
        m, fn = modules.route(self.stack, "POST", "/demo")
        self.assertEqual((m.id, fn(self.stack, {}).location), ("demo", "/"))
        self.assertEqual(modules.route(self.stack, "GET", "/demo"), (None, None))

    def test_overdue_counts_from_choosing_the_stick(self):
        import backup
        from modules import backup as bm
        backup.save_settings(self.stack, {"uuid": "62A1-77F0", "history": True})
        t = backup.settings(self.stack)["chosen_at"]
        self.assertAlmostEqual(t, time.time(), delta=5)
        backup.save_settings(self.stack, {**backup.settings(self.stack), "history": False})
        self.assertEqual(backup.settings(self.stack)["chosen_at"], t)   # same stick: still counting
        self.assertTrue(bm.ha_fields(self.stack, None, t + 3 * 86400)["backup_overdue"])

    def test_v0227_flat_file_is_converted(self):
        os.makedirs(os.path.dirname(modules.path(self.stack, "backup")))
        with open(modules.path(self.stack, "backup"), "w") as f:
            json.dump({"version": 1, "enabled": True, "uuid": "CC32-D420", "history": True, "chosen_at": 1795308930}, f)
        self.assertEqual(modules.load(self.stack, "backup"),
                         {"version": 1, "enabled": True, "settings": {"uuid": "CC32-D420", "history": True, "chosen_at": 1795308930}})
        import backup
        self.assertEqual(backup.settings(self.stack)["uuid"], "CC32-D420")

    def test_feature_keys_named_enabled_stay_the_features(self):
        """Remote access and remote support have their own "enabled" (on right now), separate from the module's."""
        with open(os.path.join(self.stack, "state", "support.json"), "w") as f:
            json.dump({"enabled": False, "days": 3}, f)
        with open(os.path.join(self.stack, "state", "tunnel.json"), "w") as f:
            json.dump({"enabled": True, "domain": "example.com", "name": "solar", "api_token": "t"}, f)
        import support
        import tunnel
        self.assertEqual((support.settings(self.stack)["enabled"], support.settings(self.stack)["days"]), (False, 3))
        self.assertTrue(modules.load(self.stack, "support")["enabled"])       # the module is on, support itself is off
        self.assertEqual(tunnel.public_url(self.stack), "https://solar.example.com")
        self.assertEqual(modules.compose_profiles(self.stack), ["tunnel"])
        self.assertEqual(modules.ha_core(self.stack), {"external_url": "https://solar.example.com"})
        self.assertIn("Remote access</b>: Home Assistant at", modules.cards(self.stack, "access"))
        self.assertNotIn("Remote access", modules.cards(self.stack, "top"))

    def test_collector_hooks_run_on_their_schedule(self):
        runs = []
        self.add(Module(id="demo", title="Demo", default_enabled=True,
                        every={60: lambda stack: runs.append("a") or ["did a"], 300: lambda stack: 1 / 0}))
        last = {}
        modules.run_due(self.stack, last, now=1000)
        modules.run_due(self.stack, last, now=1030)
        modules.run_due(self.stack, last, now=1060)
        self.assertEqual(runs, ["a", "a"])                    # the failing 300 s hook doesn't stop it
        self.assertEqual(last[("demo", 300)], 1000)

    def test_turning_support_off_with_its_module_stops_it(self):
        import support
        calls = []
        old = support.disable
        support.disable = lambda stack, reason="": calls.append(reason) or []
        try:
            support.save(self.stack, {**support.DEFAULTS, "enabled": True})
            modules.set_enabled(self.stack, "support", False)
        finally:
            support.disable = old
        self.assertEqual(calls, ["turned off with its module"])
        self.assertNotIn("support", [m.id for m in modules.enabled(self.stack)])
        self.assertEqual(modules.compose_profiles(self.stack), [])

    def test_section_message_goes_to_its_module(self):
        html = modules.setup_sections(self.stack, {"support": "off."})
        self.assertIn('<h2 id="remote">', html)
        self.assertIn("off.</div>", html.split('<h2 id="support">')[1])


    def test_weather_moves_over_from_the_display_settings(self):
        with open(os.path.join(self.stack, "state", "display.json"), "w") as f:
            json.dump({"weather": False, "wx_days": 4, "wx_page": 0}, f)
        self.assertFalse(modules.load(self.stack, "weather")["enabled"])          # it was off: it stays off
        self.assertEqual(modules.settings(self.stack, "weather"), {"days": 4, "page": 0, "radar_on": False, "radar_back": 120, "radar_ahead": 120, "radar_zoom": 7})   # the radar: off
        self.assertEqual(modules.display_data(self.stack, {}, None), {})
        modules.set_enabled(self.stack, "weather", True)
        import wx
        old = wx.view
        wx.view = lambda stack, site, now: {"now": "sunny"}
        try:
            self.assertEqual(modules.display_data(self.stack, {}, None),
                             {"weather": {"now": "sunny"}, "wx_days": 4, "wx_page": 0, "radar": None})
        finally:
            wx.view = old

    def test_weather_radar_setting(self):
        """The radar takes a turn with the cameras on the screen: off by default; its time window is two sliders, how
        long ago (up to 6 hours) and how far ahead (up to 12), 2 hours each to start with; the page gets the window, the zoom and the site's place
        (rounded: a map, not an address), and nothing without a place."""
        import importlib
        import wx
        weather = importlib.import_module("modules.weather")
        modules.set_enabled(self.stack, "weather", True)
        s = modules.settings(self.stack, "weather")
        self.assertEqual((s["radar_on"], s["radar_back"], s["radar_ahead"], s["radar_zoom"]), (False, 120, 120, 7))
        form = weather.form_section(self.stack)
        self.assertIn("<input type='checkbox' name='wx_radar_on' value='1' style='width:auto'>", form)
        self.assertIn('<input type="range" name="wx_radar_back" id="wx_radar_back" dir="rtl" value="120" max="360" min="0" step="15" '
                      'oninput="wxRadarWindow(this.form)">', form)        # right to left: its right end is "now"
        self.assertIn('<input type="range" name="wx_radar_ahead" id="wx_radar_ahead" value="120" max="720" min="0" step="15" '
                      'oninput="wxRadarWindow(this.form)">', form)
        self.assertIn('<b id="wx_radar_window">the past 2 h to 2 h ahead (forecast)</b>', form)
        self.assertNotIn('name="wx_radar"', form)                # the four fixed choices are gone
        for text in ("United States only", "OpenStreetMap", "Iowa Environmental Mesonet",
                     "only while a storm watch, warning or advisory is out or the"):
            self.assertIn(text, form)
        # the window in words, as the page's script says it while a slider moves
        self.assertEqual([weather.window_text(b, a) for b, a in ((0, 0), (120, 0), (0, 120), (45, 90), (60, 15))],
                         ["just now (one still picture)", "the past 2 h to now", "now to 2 h ahead (forecast)",
                          "the past 45 min to 1 h 30 min ahead (forecast)", "the past 1 h to 15 min ahead (forecast)"])
        for words in ('"just now (one still picture)"', '"the past "+span(b)+" to now"', '"now to "+span(a)+" ahead (forecast)"',
                      '"the past "+span(b)+" to "+span(a)+" ahead (forecast)"'):
            self.assertIn(words, form)
        base = {"wx_days": "5", "wx_page": "8"}
        for sent, kept in (({"wx_radar_on": "1", "wx_radar_back": "45", "wx_radar_ahead": "90"}, (True, 45, 90)),
                           ({"wx_radar_on": "1", "wx_radar_back": "0", "wx_radar_ahead": "0"}, (True, 0, 0)),
                           ({"wx_radar_back": "30", "wx_radar_ahead": "15"}, (False, 30, 15)),       # the box unticked
                           ({"wx_radar_on": "1", "wx_radar_back": "360", "wx_radar_ahead": "720"}, (True, 360, 720)),  # the widest
                           ({"wx_radar_on": "1", "wx_radar_back": "50", "wx_radar_ahead": "735"}, (True, 120, 120)),   # not a step; too far
                           ({"wx_radar_on": "1", "wx_radar_back": "375", "wx_radar_ahead": "600"}, (True, 120, 600)),
                           ({"wx_radar_on": "yes", "wx_radar_back": "x"}, (False, 120, 120))):
            weather.form_save(self.stack, {**base, **sent})
            s = modules.settings(self.stack, "weather")
            self.assertEqual((s["radar_on"], s["radar_back"], s["radar_ahead"]), kept, sent)
        weather.form_save(self.stack, {**base, "wx_radar_on": "1", "wx_radar_back": "45", "wx_radar_ahead": "90"})
        form = weather.form_section(self.stack)
        self.assertIn("name='wx_radar_on' value='1' style='width:auto' checked>", form)
        self.assertIn('id="wx_radar_back" dir="rtl" value="45"', form)
        self.assertIn('<b id="wx_radar_window">the past 45 min to 1 h 30 min ahead (forecast)</b>', form)
        site = {"latitude": "39.73921", "longitude": "-104.99025", "units": "us_customary"}
        old, seen = wx.view, {"now": {"icon": "snow"}, "alerts": []}
        wx.view = lambda stack, s, now: seen
        try:
            self.assertEqual(modules.display_data(self.stack, site, None)["radar"],
                             {"back": 45, "ahead": 90, "zoom": 7, "lat": 39.739, "lon": -104.99, "h12": True})
            self.assertIs(modules.display_data(self.stack, dict(site, units="metric"), None)["radar"]["h12"], False)
            # how far out the map is: one of four zoom levels, anything else is the usual one
            self.assertEqual([z for z, _ in weather.RADAR_ZOOMS], [6, 7, 8, 9])
            self.assertIn('<select name="wx_radar_zoom">', weather.form_section(self.stack))
            self.assertIn("<option value='7' selected>Region: about 560 miles (900 km) across</option>", weather.form_section(self.stack))
            on = {**base, "wx_radar_on": "1", "wx_radar_back": "45", "wx_radar_ahead": "90"}
            for sent, kept in (("6", 6), ("9", 9), ("8", 8), ("12", 7), ("x", 7), ("", 7)):
                weather.form_save(self.stack, {**on, "wx_radar_zoom": sent})
                self.assertEqual(modules.settings(self.stack, "weather")["radar_zoom"], kept)
                self.assertEqual(modules.display_data(self.stack, site, None)["radar"]["zoom"], kept)
            self.assertEqual(weather.radar(site, {"radar_on": True, "radar_zoom": 3, "radar_back": 500, "radar_ahead": "x"}),
                             {"back": 120, "ahead": 120, "zoom": 7, "lat": 39.739, "lon": -104.99, "h12": True})
            self.assertEqual(weather.radar(site, {"radar_on": True, "radar_back": 360, "radar_ahead": 720})["ahead"], 720)
            for text in ("(left: 6 h ago, right: now)", "(left: now, right: 12 h ahead)", "more so the\nfurther ahead it looks"):
                self.assertIn(text, weather.form_section(self.stack))
            for bad in ({}, {"latitude": "", "longitude": ""}, {"latitude": "89", "longitude": "10"}, {"latitude": "x", "longitude": "1"}):
                self.assertIsNone(modules.display_data(self.stack, bad, None)["radar"])
            # only in the rotation while there is something to see: rain or snow now, or a storm alert
            for icon, shown in (("rain", True), ("sleet", True), ("thunder", True), ("snow", True),
                                ("clear", False), ("partly", False), ("cloud", False), ("fog", False)):
                seen = {"now": {"icon": icon}, "alerts": []}
                self.assertEqual(modules.display_data(self.stack, site, None)["radar"] is not None, shown, icon)
            for event, shown in (("Winter Storm Watch", True), ("Winter Storm Warning", True), ("Winter Weather Advisory", True),
                                 ("Severe Thunderstorm Watch", True), ("Flash Flood Warning", True), ("Blizzard Warning", True),
                                 ("Tornado Watch", True), ("Freezing Rain Advisory", True),
                                 ("Air Quality Alert", False), ("Red Flag Warning", False), ("Heat Advisory", False)):
                seen = {"now": {"icon": "clear"}, "alerts": [{"event": event}]}
                self.assertEqual(modules.display_data(self.stack, site, None)["radar"] is not None, shown, event)
            seen = None                                  # no weather data: nothing to judge by
            self.assertIsNone(modules.display_data(self.stack, site, None)["radar"])
            seen = {"now": {"icon": "snow"}, "alerts": []}
            weather.form_save(self.stack, {**base, "wx_radar_back": "45", "wx_radar_ahead": "90"})      # unticked: off
            self.assertIsNone(modules.display_data(self.stack, site, None)["radar"])
        finally:
            wx.view = old

    def test_weather_radar_choices_from_before_become_a_window(self):
        """v0.2.74 and v0.2.75 had four fixed time ranges ("radar"): a box keeps what it chose, as the window."""
        import importlib
        weather = importlib.import_module("modules.weather")
        self.assertEqual(weather.MODULE.version, 2)
        for was, now in (("off", (False, 120, 120)), ("next", (True, 0, 120)), ("now", (True, 0, 0)),
                         ("past", (True, 120, 0)), ("both", (True, 120, 120)), ("odd", (False, 120, 120))):
            os.makedirs(os.path.join(self.stack, "state", "modules"), exist_ok=True)
            with open(modules.path(self.stack, "weather"), "w") as f:
                json.dump({"version": 1, "enabled": True, "settings": {"days": 4, "page": 12, "radar": was, "radar_zoom": 8}}, f)
            self.assertEqual(modules.settings(self.stack, "weather"),
                             {"days": 4, "page": 12, "radar_zoom": 8, "radar_on": now[0], "radar_back": now[1], "radar_ahead": now[2]})
            self.assertEqual(modules.load(self.stack, "weather")["version"], 2)
            self.assertNotIn("radar", modules.load(self.stack, "weather")["settings"])

    def test_hook_retries_sooner_after_a_failure(self):
        calls = []
        def hook(stack):
            calls.append(len(calls))
            if len(calls) == 1:
                raise OSError("offline")
        self.add(Module(id="demo", title="Demo", default_enabled=True, every={1800: (hook, 300)}))
        last = {}
        for t in (10_000, 10_100, 10_299, 10_300, 10_600, 12_099, 12_100):
            modules.run_due(self.stack, last, now=t)
            if t in (10_000, 10_300, 12_100):
                self.assertEqual(last[("demo", 1800)], t if t != 10_000 else 10_000 - 1800 + 300)
        self.assertEqual(len(calls), 3)          # 10 000 (failed), 10 300 (5 minutes later), then 30 minutes after that

    def test_backups_turned_off_dont_run(self):
        import backup
        backup.save_settings(self.stack, {"uuid": "62A1-77F0", "history": True})
        modules.set_enabled(self.stack, "backup", False)
        self.assertEqual(backup.run(self.stack), 0)
        with open(backup.status_path(self.stack)) as f:
            self.assertEqual(json.load(f)["message"], "backups are turned off")

    def test_failed_field_check_stops_the_save(self):
        def check(stack, form):
            raise modules.FieldError("demo_x", "Demo: x must be a number")
        self.add(Module(id="demo", title="Demo", default_enabled=True, form_check=check))
        with self.assertRaises(modules.FieldError):
            modules.form_check(self.stack, {"module_demo_shown": "1", "modules_form": "1", "module_demo": "1"})
        modules.form_check(self.stack, {"module_demo_shown": "1", "modules_form": "1"})   # being turned off: not checked


    def test_hooks_may_return_anything(self):
        """wx.fetch_forecast returns True and fetch_alerts a count: neither is a failure (v0.2.30 retried every 5 min)."""
        self.add(Module(id="demo", title="Demo", default_enabled=True,
                        every={1800: (lambda stack: True, 300), 600: (lambda stack: 3), 60: (lambda stack: None)}))
        last = {}
        modules.run_due(self.stack, last, now=10_000)
        self.assertEqual({k: v for k, v in last.items() if k[0] == "demo"},
                         {("demo", 1800): 10_000, ("demo", 600): 10_000, ("demo", 60): 10_000})


if __name__ == "__main__":
    unittest.main()

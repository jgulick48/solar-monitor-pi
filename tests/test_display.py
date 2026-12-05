"""Tests for the wall display (setup/display.py) and its pages in solar_web.py.
Run: python3 -m unittest discover -s tests -v"""
import contextlib
import datetime as dt
import http.server
import io
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import pathlib
import unittest
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup"))
import cameras  # noqa: E402
import display  # noqa: E402
import solar_setup as ss  # noqa: E402

DENVER = ZoneInfo("America/Denver")
SITE = {"name": "Test", "latitude": "39.74", "longitude": "-104.99", "time_zone": "America/Denver",
        "battery_count": "6", "battery_kwh_each": "5.12", "low_soc_alert": "25", "generator": "manual"}


class FakeVM(http.server.BaseHTTPRequestHandler):
    values = {"max(lxp_soc)": 62, "sum(lxp_p_pv)": 3400, "sum(lxp_p_load) or sum(lxp_p_eps)": 900,
              "sum(lxp_p_charge) - sum(lxp_p_discharge)": 2300, ss.GEN_POWER: 0, "sum(lxp_e_pv_day)": 12.3,
              ss.LOAD_ENERGY_DAY: 8.1, "sum(lxp_bridge_connected)": 2,
              "max(lxp_fault_code)": 0, "max(lxp_warning_code)": 0, "time() - max(timestamp(lxp_soc))": 12}

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(u.query)["query"][0]
        q = re.sub(r"last_over_time\((lxp_[a-z0-9_]+(?:\{[^}]*\})?)\[5m\]\)", r"\1", q)   # the 5-minute hold (solar_setup.hold)
        if u.path.endswith("query_range"):
            a = urllib.parse.parse_qs(u.query)
            pts = [[t, "1000"] for t in range(int(a["start"][0]), int(a["end"][0]) + 1, int(a["step"][0]))]
            res = [{"metric": {}, "values": pts}]
        else:
            v = self.values.get(q, 800 if q.startswith("avg_over_time") else None)
            res = [] if v is None else [{"metric": {}, "value": [0, str(v)]}]
        body = json.dumps({"status": "success", "data": {"resultType": "vector", "result": res}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Display(unittest.TestCase):
    def test_go2rtc_source(self):
        self.assertEqual(cameras.go2rtc_source("rtsps://192.168.1.1:7441/AbC123?enableSrtp"), "rtspx://192.168.1.1:7441/AbC123")
        self.assertEqual(cameras.go2rtc_source("rtsp://10.0.0.5:7447/xyz"), "rtsp://10.0.0.5:7447/xyz")
        for bad in ("http://x/y", "rtsps:///nohost", "garbage"):
            with self.assertRaises(ValueError):
                cameras.go2rtc_source(bad)

    def test_generator_power_ignores_the_6000xp_gen_registers(self):
        # one guarded expression everywhere (checked against VictoriaMetrics v1.156: 6000XP with 55/64 kW and 0 V
        # on its GEN registers -> 0 W; generator on its AC input -> counted; 18kPV GEN port with voltage -> counted)
        import advisor
        import genlog
        self.assertEqual(display.INSTANT["gen"], ss.hold(ss.GEN_POWER))
        self.assertEqual(genlog.QUERIES["inverter"], ss.GEN_POWER)
        for needle in ("lxp_v_gen > bool 50", "lxp_p_gen < 25000", "lxp_v_ac_r > bool 50"):
            self.assertIn(needle, ss.GEN_POWER)
        self.assertIn("max_over_time(lxp_v_gen[1d]) > bool 50", ss.GEN_ENERGY_DAY)
        self.assertNotIn("sum(lxp_p_gen)", open(advisor.__file__).read())

    def test_bms_current_from_the_inverter_that_has_it(self):
        # checked against VictoriaMetrics v1.156: one BMS -17.1 A + one 0 while discharging 855 W -> about 0, not 855 W
        import advisor
        import genlog
        self.assertEqual(display.INSTANT["ext_charge"], ss.hold(ss.EXT_CHARGE))
        self.assertEqual(genlog.QUERIES["charger"], ss.EXT_CHARGE)
        self.assertIn("min(lxp_batt_current_bms) < 0", ss.BMS_POWER)
        # robust against what isn't a DC charger (ranch, 30 days: 5 phantom runs -> 0; VictoriaMetrics v1.156: a 3 kW
        # charger -> 2980 W, solar charging with the BMS 8% high -> nothing, a generator the inverters see -> nothing)
        for needle in ("avg_over_time((" + ss.BMS_POWER + ")[5m:30s])", "> 0.2 * abs(", "unless on () (max_over_time((max(lxp_v_gen) > 100"):
            self.assertIn(needle, ss.EXT_CHARGE)
        self.assertNotIn("max(lxp_batt_current_bms) * max(lxp_v_bat)", open(advisor.__file__).read())

    def test_battery_power_with_a_dc_charger(self):
        """A generator on a DC charger (Chargeverter) charges the battery around the inverters, which only see the
        house's draw: the battery tile and Home Assistant's battery power showed "discharging" (seen on site: -0.6 kW
        while 70 A went in). With a charger detected the figure is the battery's own."""
        vm = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeVM)
        threading.Thread(target=vm.serve_forever, daemon=True).start()
        old_vm, old_values = display.VM, dict(FakeVM.values)
        display.VM = f"http://127.0.0.1:{vm.server_port}"
        stack = tempfile.mkdtemp()
        os.makedirs(os.path.join(stack, "state"))
        inv = "sum(lxp_p_charge) - sum(lxp_p_discharge)"
        self.assertEqual(display.INSTANT["bms_power"], ss.hold(ss.BMS_POWER))
        try:
            def now(**vals):
                FakeVM.values = {**old_values, **vals}
                display._cache.clear()
                return display.data(stack, SITE)["now"]
            # the charger running: 3.7 kW into the battery, the inverters taking 0.6 kW out for the house
            n = now(**{inv: -600, ss.EXT_CHARGE: 4300, ss.BMS_POWER: 3700})
            self.assertEqual((n["battery"], n["gen"]), (3700, 4300))
            display._cache.clear()
            self.assertEqual(display.ha_status(stack, SITE)["battery_power"], 3700)
            # no BMS figure at that moment: the inverters' figure plus the charger's
            self.assertEqual(now(**{inv: -600, ss.EXT_CHARGE: 4300})["battery"], 3700)
            # no charger (or under the 500 W that counts as one): the inverters' figure, as before
            self.assertEqual(now(**{inv: -600, ss.BMS_POWER: -640})["battery"], -600)
            self.assertEqual(now(**{inv: 2300, ss.EXT_CHARGE: 300, ss.BMS_POWER: 2600})["battery"], 2300)
        finally:
            display.VM, FakeVM.values = old_vm, old_values
            display._cache.clear()
            vm.shutdown()

    def test_house_energy_uses_eps_when_the_load_counter_is_zero(self):
        # checked against VictoriaMetrics v1.156: 6000XP x2 (load 0, eps 7.1 + 6.6) -> 13.7; 18kPV (load 20, eps 15) -> 20
        self.assertEqual(display.INSTANT["used_today"], ss.hold(ss.LOAD_ENERGY_DAY))
        self.assertIn("lxp_e_load_day > lxp_e_eps_day", ss.LOAD_ENERGY_DAY)

    def test_live_queries_hold_last_value_5_minutes(self):
        # a dongle dropping off for a moment: its readings go stale at once; hold them for up to 5 minutes
        self.assertEqual(ss.hold("sum(lxp_p_pv)"), "sum(last_over_time(lxp_p_pv[5m]))")
        self.assertEqual(ss.hold('max(lxp_soc{deploymentID="x"})'), 'max(last_over_time(lxp_soc{deploymentID="x"}[5m]))')
        self.assertEqual(ss.hold("max_over_time(lxp_v_gen[1d])"), "max_over_time(lxp_v_gen[1d])")   # already a range
        self.assertIn("last_over_time(lxp_p_pv[5m])", display.INSTANT["pv"])
        self.assertIn("last_over_time(lxp_e_pv_day[5m])", display.INSTANT["pv_today"])
        self.assertIn("last_over_time(lxp_p_pv[5m])", display.RANGE["pv"])
        self.assertEqual(display.INSTANT["online"], "sum(lxp_bridge_connected)")      # stays live: a gone dongle shows
        self.assertNotIn("last_over_time", display.INSTANT["age"])

    def test_quiet_dongle_alert(self):
        """A dongle that stays connected but stops sending (seen on site for 10 minutes) raises its own alert, which
        "offline" (the connection count) and "no data" (all of them, 5 minutes) miss or name wrongly."""
        self.assertIn("lxp_bridge_last_frame_age_s > 180", display.INSTANT["quiet"])
        self.assertIn("lxp_bridge_connected == 1", display.INSTANT["quiet"])
        self.assertNotIn("last_over_time", display.INSTANT["quiet"])                  # live, like "online"
        vm = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeVM)
        threading.Thread(target=vm.serve_forever, daemon=True).start()
        old_vm, old_values = display.VM, dict(FakeVM.values)
        display.VM = f"http://127.0.0.1:{vm.server_port}"
        stack = tempfile.mkdtemp()
        os.makedirs(os.path.join(stack, "state"))
        with open(os.path.join(stack, "state", "inverters.json"), "w") as f:
            json.dump({"a": {}, "b": {}}, f)
        try:
            def alerts(**vals):
                FakeVM.values = {**old_values, **{display.INSTANT[k] if k in display.INSTANT else k: v for k, v in vals.items()}}
                display._cache.clear()
                return {a["id"]: a["text"] for a in display.data(stack, SITE)["alerts"]}
            self.assertEqual(alerts(), {})
            one = alerts(quiet=1)                               # one of two silent: the other keeps the data fresh
            self.assertEqual(list(one), ["quiet"])
            self.assertIn("An inverter dongle is connected but sending nothing", one["quiet"])
            self.assertTrue(display.ha_status(stack, SITE)["dongle_quiet"])
            both = alerts(quiet=2, **{"time() - max(timestamp(lxp_soc))": 400})
            self.assertEqual(list(both), ["quiet"])             # not also the vaguer "no data"
            self.assertIn("2 inverter dongles are", both["quiet"])
            self.assertEqual(list(alerts(**{"time() - max(timestamp(lxp_soc))": 400})), ["stale"])
            self.assertEqual(list(alerts(**{"sum(lxp_bridge_connected)": 1})), ["offline"])
            self.assertFalse(display.ha_status(stack, SITE)["dongle_quiet"])
        finally:
            display.VM, FakeVM.values = old_vm, old_values
            display._cache.clear()
            vm.shutdown()

    def test_hhmm_and_off_hours(self):
        self.assertEqual(display.parse_hhmm("6:05"), "06:05")
        self.assertEqual(display.parse_hhmm(""), "")
        with self.assertRaises(ValueError):
            display.parse_hhmm("25:00")
        d = {"off_from": "22:00", "off_to": "06:00"}
        at = lambda h, m=0: dt.datetime(2026, 11, 21, h, m)  # noqa: E731
        self.assertTrue(display.screen_off_now(d, at(23)))
        self.assertTrue(display.screen_off_now(d, at(5, 59)))
        self.assertFalse(display.screen_off_now(d, at(6)))
        self.assertFalse(display.screen_off_now(d, at(12)))
        self.assertTrue(display.screen_off_now({"off_from": "01:00", "off_to": "05:00"}, at(3)))
        self.assertFalse(display.screen_off_now({"off_from": "", "off_to": "05:00"}, at(3)))

    def test_sun_times_denver(self):
        rise, sset = display.sun_times(39.74, -104.99, dt.date(2026, 11, 21), DENVER)
        # Denver 2026-11-21: sunrise ~06:52, sunset ~16:38 MST
        self.assertLess(abs((rise.hour * 60 + rise.minute) - (6 * 60 + 52)), 4, rise)
        self.assertLess(abs((sset.hour * 60 + sset.minute) - (16 * 60 + 38)), 4, sset)

    def test_generator_advice(self):
        noon = dt.datetime(2026, 11, 21, 12, 0, tzinfo=DENVER)
        self.assertEqual(display.generator_advice(SITE, {"soc": 50, "load_avg_3d": 800}, noon, DENVER)["level"], "info")
        eve = dt.datetime(2026, 11, 21, 15, 0, tzinfo=DENVER)
        # 30.72 kWh; 50% -> 25% leaves 7.7 kWh, ~9.6 h at 800 W: runs out ~00:36, before ~09:00 relief
        a = display.generator_advice(SITE, {"soc": 50, "load_avg_3d": 800}, eve, DENVER)
        self.assertEqual(a["level"], "warn")
        self.assertIn("before dark", a["text"])
        a = display.generator_advice(SITE, {"soc": 95, "load_avg_3d": 800}, eve, DENVER)
        self.assertEqual(a["level"], "ok")
        # 15:00 to sunrise ~06:53 is ~15.9 h at 800 W = 12.7 kWh = 41% of 30.72 kWh: about 54% at sunrise
        self.assertEqual(a["sunrise_soc"], 54)
        self.assertIn("about 54% at sunrise (6:5", a["text"])
        self.assertIn("AM),", a["text"].replace("\u00a0", " "))
        late = dt.datetime(2026, 11, 21, 20, 0, tzinfo=DENVER)
        self.assertIn("now", display.generator_advice(SITE, {"soc": 40, "load_avg_3d": 800}, late, DENVER)["text"])
        self.assertIsNone(display.generator_advice(SITE, {"soc": None}, eve, DENVER))

    def test_auto_start_generator_gets_the_estimate_not_the_order(self):
        auto = dict(SITE, generator="automatic", charger_amps="40")
        noon = dt.datetime(2026, 11, 21, 12, 0, tzinfo=DENVER)
        self.assertEqual(display.generator_advice(auto, {"soc": 50, "load_avg_3d": 800}, noon, DENVER)["level"], "info")
        eve = dt.datetime(2026, 11, 21, 15, 0, tzinfo=DENVER)
        a = display.generator_advice(auto, {"soc": 50, "load_avg_3d": 800}, eve, DENVER)
        hand = display.generator_advice(SITE, {"soc": 50, "load_avg_3d": 800}, eve, DENVER)
        self.assertEqual((a["level"], hand["level"]), ("expect", "warn"))
        self.assertTrue(a["text"].startswith("The generator will probably run: at the usual use the battery reaches 25% about "), a["text"])
        self.assertIn("before the sun is back. About ", a["text"])
        self.assertNotIn("Start the generator", a["text"])
        self.assertNotIn("charger", a["text"])                       # no "run it N hours": the inverter stops it
        self.assertIsNone(a["run_hours"])
        self.assertEqual((a["need_kwh"], a["empty_at"], a["sunrise_soc"]), (hand["need_kwh"], hand["empty_at"], hand["sunrise_soc"]))
        ok = display.generator_advice(auto, {"soc": 95, "load_avg_3d": 800}, eve, DENVER)
        self.assertEqual(ok["level"], "ok")
        self.assertIn("No generator needed tonight: about 54% at sunrise", ok["text"])
        self.assertIsNone(display.generator_advice(dict(SITE, generator="none"), {"soc": None}, eve, DENVER))

    def test_generator_run_time_with_a_chargeverter(self):
        """With the Chargeverter's amps set, the advice says how long to run the generator: the kWh needed over
        amps x the battery's voltage, rounded up to 15 minutes."""
        eve = dt.datetime(2026, 11, 21, 15, 0, tzinfo=DENVER)
        plain = display.generator_advice(SITE, {"soc": 50, "load_avg_3d": 800}, eve, DENVER)
        self.assertIsNone(plain["run_hours"])                             # no amps set: no run time
        self.assertNotIn("Run it", plain["text"])
        site = {**SITE, "charger_amps": "40"}
        a = display.generator_advice(site, {"soc": 50, "load_avg_3d": 800, "vbat": 52.0}, eve, DENVER)
        need = a["need_kwh"]
        self.assertGreater(need, 0)
        self.assertEqual(a["charge_kw"], 2.08)                            # 40 A x 52.0 V
        self.assertEqual(a["run_hours"], math.ceil(need / 2.08 * 4) / 4)
        self.assertIn(f"About {need:.1f} kWh more is needed. Run it about {display.duration(a['run_hours'])} "
                      "with the charger at 40 A (2.1 kW).", a["text"])
        # without a voltage reading: a 48 V lithium bank's nominal 51.2 V
        self.assertEqual(display.generator_advice(site, {"soc": 50, "load_avg_3d": 800}, eve, DENVER)["charge_kw"], 2.05)
        # nothing needed: no run time
        self.assertIsNone(display.generator_advice(site, {"soc": 95, "load_avg_3d": 800}, eve, DENVER)["run_hours"])
        # a charger bigger than the generator
        r = display.charger_run({**site, "charger_amps": "100", "generator_kw": "4"}, 10, 52.0)
        self.assertIn("more than the 4 kW generator can supply", r["text"])
        self.assertEqual((display.duration(2.25), display.duration(0.5), display.duration(3.0)), ("2 h 15 min", "30 min", "3 h"))

    def test_generator_stop_advice(self):
        """While a hand-started generator runs: how much longer, then that it can be shut down, with a margin."""
        eve = dt.datetime(2026, 11, 21, 18, 0, tzinfo=DENVER)
        base = {"load_avg_3d": 800, "charge_rate": 4000}
        self.assertIsNone(display.generator_stop_advice(SITE, {**base, "soc": 40, "gen": 0}, eve, DENVER))   # not running
        # 30.72 kWh, floor 25%, margin 5% = 1.54 kWh. From 6 PM to ~8:53 AM relief at 0.8 kW is ~11.9 kWh.
        low = display.generator_stop_advice(SITE, {**base, "soc": 40, "gen": 4500}, eve, DENVER)
        self.assertEqual((low["level"], low["phase"]), ("warn", "run"))
        short = low["need_kwh"]
        self.assertAlmostEqual(short, 11.9 - (40 - 25) / 100 * 30.72 + 1.54, delta=0.3)
        self.assertEqual(low["run_hours"], math.ceil(short / 4.0 * 12) / 12)             # at the measured 4 kW, to 5 minutes
        self.assertIn(f"Keep the generator running about {display.duration(low['run_hours'])} more", low["text"])
        self.assertIn(f"about {short:.1f} kWh more is needed", low["text"])
        # no measured rate: the charger's amps if set, else just the kWh
        slow = {"load_avg_3d": 800, "charge_rate": 50, "soc": 40, "gen": 4500, "vbat": 52.0}
        self.assertIn("running for now", display.generator_stop_advice(SITE, slow, eve, DENVER)["text"])
        amps = display.generator_stop_advice({**SITE, "charger_amps": "40"}, slow, eve, DENVER)
        self.assertEqual(amps["run_hours"], math.ceil(short / 2.08 * 4) / 4)
        # enough: 70% leaves 13.8 kWh above the floor, 11.9 needed, 1.9 spare > the 1.54 margin
        done = display.generator_stop_advice(SITE, {**base, "soc": 70, "gen": 4500}, eve, DENVER)
        self.assertEqual((done["level"], done["phase"], done["need_kwh"]), ("ok", "stop", 0.0))
        self.assertIn("The generator can be shut down", done["text"])
        # just enough without the margin (66%: 12.6 above the floor) keeps it running a little longer
        edge = display.generator_stop_advice(SITE, {**base, "soc": 66, "gen": 4500}, eve, DENVER)
        self.assertEqual(edge["phase"], "run")
        self.assertLess(edge["need_kwh"], 1.6)
        # at noon too (the start advice only speaks from mid-afternoon): a dull day, generator on
        noon = dt.datetime(2026, 11, 21, 12, 0, tzinfo=DENVER)
        self.assertEqual(display.generator_stop_advice(SITE, {**base, "soc": 30, "gen": 4500}, noon, DENVER)["phase"], "run")

    def test_stop_advice_looks_past_a_dull_tomorrow(self):
        """A battery that lasts the night is not enough when the next day is dull (a storm): the stop advice and the
        storm checklist say how full the battery has to be to reach the next sunny day."""
        now = dt.datetime(2026, 11, 24, 18, 0, tzinfo=DENVER)             # a Tuesday evening

        def fc(daily):                   # kWh of solar on each of the next days, spread over 9 AM to 3 PM
            hours = []
            for h in range(0, 24 * (len(daily) + 1)):
                t = now.replace(hour=0) + dt.timedelta(hours=h)
                kw = daily[h // 24 - 1] / 6 if h >= 24 and 9 <= t.hour < 15 else 0.0
                hours.append([int((t + dt.timedelta(hours=1)).timestamp()), kw])
            return {"hours": hours}
        vals = {"soc": 64, "load_avg_3d": 500, "gen": 4500, "charge_rate": 3700}     # 12 kWh a day; 30.72 kWh battery
        # 11.98 kWh above the floor. Tonight to 9 AM takes 7.5; Wednesday's 4 kWh adds 1 (less 5%); the night after
        # takes 9 more: 3.55 kWh below the floor on Thursday at 9 AM. With the 1.54 kWh margin: about 5.1 kWh more.
        dull = fc([4, 30, 30, 30, 30])
        far = display.charge_to_last(SITE, vals, now, DENVER, dull)
        self.assertAlmostEqual(far["need_kwh"], 5.1, delta=0.2)
        self.assertEqual(far["target_soc"], math.ceil(64 + far["need_kwh"] / 30.72 * 100))
        self.assertEqual((far["low_at"].strftime("%A %H"), far["full_short_kwh"]), ("Thursday 09", 0.0))
        adv = display.generator_stop_advice(SITE, vals, now, DENVER, dull)
        self.assertEqual((adv["level"], adv["phase"], adv["need_kwh"], adv["target_soc"]),
                         ("warn", "run", far["need_kwh"], far["target_soc"]))
        self.assertEqual(adv["run_hours"], math.ceil(far["need_kwh"] / 3.7 * 12) / 12)
        self.assertEqual(adv["text"], f"Keep the generator running about {display.duration(adv['run_hours'])} more: "
                                      f"about {far['need_kwh']:.1f} kWh more is needed (a battery level of about "
                                      f"{far['target_soc']}%) to last until the sun is back on Thursday.")
        # charged that far, it can be shut down
        done = display.generator_stop_advice(SITE, {**vals, "soc": far["target_soc"] + 1}, now, DENVER, dull)
        self.assertEqual((done["phase"], done["target_soc"]), ("stop", None))
        # a sunny tomorrow: tonight is all that counts, and 64% lasts it
        sunny = fc([30, 30, 30, 30, 30])
        self.assertEqual(display.charge_to_last(SITE, vals, now, DENVER, sunny)["need_kwh"], 0.0)
        self.assertEqual(display.generator_stop_advice(SITE, vals, now, DENVER, sunny)["phase"], "stop")
        # dull days after a sunny one don't count: the sun fills the battery first, whatever goes in today
        self.assertEqual(display.charge_to_last(SITE, vals, now, DENVER, fc([30, 2, 2, 30, 30]))["need_kwh"], 0.0)
        # three dull days at 24 kWh a day: more than the battery holds. Fill it, and expect to run again
        heavy = {**vals, "load_avg_3d": 1000}
        far = display.charge_to_last(SITE, heavy, now, DENVER, fc([2, 2, 2, 30, 30]))
        self.assertAlmostEqual(far["need_kwh"], (100 - 64) / 100 * 30.72, delta=0.1)
        self.assertEqual(far["target_soc"], 100)
        self.assertGreater(far["full_short_kwh"], 20)
        adv = display.generator_stop_advice(SITE, heavy, now, DENVER, fc([2, 2, 2, 30, 30]))
        self.assertIn("(a battery level of about 100%)", adv["text"])
        self.assertRegex(adv["text"], r" Even full, the battery will be about \d+ kWh short before the sun is back on "
                                      r"\w+day: expect to run the generator again\.$")
        # without a forecast there is nothing to look ahead with
        self.assertIsNone(display.charge_to_last(SITE, vals, now, DENVER, None))
        self.assertIsNone(display.charge_to_last({}, vals, now, DENVER, dull))
        # the storm checklist names the level too
        storm = [{"event": "Winter Storm Warning"}]
        o = display.outlook(SITE, vals, now, DENVER, dull, alerts=storm)
        self.assertEqual(o["checklist"][1], f"charge the battery to at least {display.charge_to_last(SITE, vals, now, DENVER, dull)['target_soc']}% (now 64%)")
        self.assertEqual(display.outlook(SITE, heavy, now, DENVER, fc([2, 2, 2, 30, 30]), alerts=storm)["checklist"][1],
                         "charge the battery full (now 64%)")
        self.assertEqual(display.outlook(SITE, vals, now, DENVER, sunny, alerts=storm)["checklist"][1],
                         "charge the battery (now 64%)")
        self.assertNotIn("charge the battery", " ".join(
            display.outlook(SITE, {**vals, "soc": 95}, now, DENVER, sunny, alerts=storm)["checklist"]))

    def test_spare_power(self):
        """Solar the house can't use or store: said when the battery is (nearly) full and there is at least 1 kW
        beyond the expected use for an hour."""
        day = dt.datetime(2026, 6, 20, 0, 0, tzinfo=DENVER)

        def fc(by_hour):                 # {hour of the day: kW during that hour}; hours are stamped at their end
            return {"hours": [[int((day + dt.timedelta(hours=h + 1)).timestamp()), by_hour.get(h, 0.0)] for h in range(24)]}
        sunny = fc({9: 2.0, 10: 4.0, 11: 5.0, 12: 5.5, 13: 5.0, 14: 3.4, 15: 1.5, 16: 0.5})
        at = lambda h, m=0: day.replace(hour=h, minute=m)  # noqa: E731
        vals = {"soc": 96, "load_avg_3d": 1000}
        # 11:00, full: 5.0 - 1.0 = 4 kW now, 4.5 at noon, 4.0, then 2.4 at 2 PM; under 1 kW from 3 PM (1.5 - 1.0)
        s = display.spare_power(SITE, vals, at(11), DENVER, sunny)
        self.assertEqual((s["kw"], s["until"], s["from"]), (4.0, at(15), None))
        self.assertEqual(s["text"], "About 4 kW of solar to spare until 3:00 PM: a good time to run big loads.")
        # what can be counted on for the next hour: at 1:30 PM it is 4.0 then 2.4 -> 2 kW (to the half kW below)
        self.assertEqual(display.spare_power(SITE, vals, at(13, 30), DENVER, sunny)["kw"], 2.0)
        # under an hour of it left
        self.assertIsNone(display.spare_power(SITE, vals, at(14, 15), DENVER, sunny))
        # the battery has room: nothing to spare (60% of 30.72 kWh needs 9 kWh to reach 90%)
        self.assertIsNone(display.spare_power(SITE, {**vals, "soc": 60}, at(11), DENVER, sunny))
        # nearly there: 88% reaches 90% within the hour (4 kW charging) -> "from about"
        soon = display.spare_power(SITE, {**vals, "soc": 88}, at(11), DENVER, sunny)
        self.assertIsNotNone(soon["from"])
        self.assertIn("to spare from about 11:15 AM until 3:00 PM", soon["text"])
        # a heavy afternoon in the expected use: less to spare, ending sooner
        busy = display.spare_power(SITE, vals, at(11), DENVER, sunny, load=lambda t: 3.0 if t.hour >= 13 else 1.0)
        self.assertEqual((busy["kw"], busy["until"]), (4.0, at(14)))        # 5.0 - 3.0 = 2 kW at 1 PM; 0.4 from 2 PM
        # a dull day, a running generator, no forecast, no battery size
        self.assertIsNone(display.spare_power(SITE, vals, at(11), DENVER, fc({h: 1.5 for h in range(9, 16)})))
        self.assertIsNone(display.spare_power(SITE, {**vals, "gen": 3000}, at(11), DENVER, sunny))
        self.assertIsNone(display.spare_power(SITE, vals, at(11), DENVER, None))
        self.assertIsNone(display.spare_power({}, vals, at(11), DENVER, sunny))

    def test_outlook(self):
        """The next 5 days: dull days (solar under the use) that take the battery below the alert level."""
        now = dt.datetime(2026, 11, 24, 18, 0, tzinfo=DENVER)             # a Tuesday evening

        def fc(daily):                   # kWh of solar on each of the next days, spread over 9 AM to 3 PM
            hours = []
            for h in range(0, 24 * (len(daily) + 1)):
                t = now.replace(hour=0) + dt.timedelta(hours=h)
                kw = daily[h // 24 - 1] / 6 if h >= 24 and 9 <= t.hour < 15 else 0.0
                hours.append([int((t + dt.timedelta(hours=1)).timestamp()), kw])
            return {"hours": hours}
        site = dict(SITE, generator="manual", low_soc_alert="25")
        vals = {"soc": 85, "load_avg_3d": 1000}                          # 24 kWh a day; 30.72 kWh battery
        sunny = display.outlook(site, vals, now, DENVER, fc([30, 30, 30, 30, 30]))
        self.assertEqual((sunny["level"], sunny["text"], sunny["dull_days"], len(sunny["days"])), ("ok", "", 0, 5))
        self.assertEqual(sunny["days"][0], {"date": "2026-11-25", "solar_kwh": 30.0, "use_kwh": 24.0, "dull": False})
        # one dull day the battery rides through: nothing to say
        self.assertEqual(display.outlook(site, vals, now, DENVER, fc([30, 8, 30, 30, 30]))["level"], "ok")
        # Thursday to Saturday at 6 kWh a day against 24: the generator makes up the difference
        o = display.outlook(site, vals, now, DENVER, fc([30, 6, 6, 6, 30]))
        self.assertEqual((o["level"], o["dull_days"]), ("dull", 3))
        # 18.4 kWh usable on Tuesday evening, full (23 kWh) on Wednesday afternoon, 5 left on Thursday morning;
        # then three days with nothing to charge from and 18 h of use each night: 3 x 18 - 5
        self.assertEqual(o["short_kwh"], 49.0)
        self.assertEqual(o["text"], f"3 dull days ahead (Thursday to Saturday): expect the generator to add about "
                                    f"{o['short_kwh']:.0f} kWh.")
        self.assertEqual(o["empty_at"].strftime("%a %H"), "Thu 20")        # 5 kWh left at 3 PM, 1 kW
        # a charger current: hours; a propane generator: the tank
        o = display.outlook(dict(site, charger_amps="80", generator_fuel="propane"), vals, now, DENVER,
                            fc([30, 6, 6, 6, 30]), propane=34)
        self.assertIsNotNone(o["generator_hours"])
        self.assertRegex(o["text"], r"expect about \d+ h( \d\d min)? of generator \(\d+ kWh\); propane is at 34%\.$")
        # not in a row
        o = display.outlook(site, {**vals, "soc": 40}, now, DENVER, fc([4, 30, 4, 30, 30]))
        self.assertIn("2 of the next 5 days look dull (tomorrow and Friday)", o["text"])
        # no generator: when the battery gets low
        o = display.outlook(dict(site, generator="none"), vals, now, DENVER, fc([30, 6, 6, 6, 30]))
        self.assertRegex(o["text"], r"the battery reaches 25% Thursday about \d+:\d\d [AP]M\. Go easy on big loads\.$")
        # a storm warning adds a checklist, also with good solar ahead; other alerts don't
        o = display.outlook(site, vals, now, DENVER, fc([30, 30, 30, 30, 30]),
                            alerts=[{"event": "Winter Storm Warning"}, {"event": "Air Quality Alert"}])
        self.assertEqual(o["level"], "storm")
        self.assertEqual(o["text"], "Winter Storm Warning: before it arrives, check the generator's fuel and oil, "
                                    "charge the battery (now 85%), charge phones and lights.")
        self.assertEqual(display.outlook(site, vals, now, DENVER, fc([30] * 5), alerts=[{"event": "Air Quality Alert"}])["level"], "ok")
        # a forecast that only reaches tomorrow, none at all, no battery size
        self.assertIsNone(display.outlook(site, vals, now, DENVER, fc([30])))
        self.assertIsNone(display.outlook(site, vals, now, DENVER, None))
        self.assertIsNone(display.outlook({}, vals, now, DENVER, fc([30] * 5)))

    def test_save_writes_go2rtc(self):
        stack = tempfile.mkdtemp()
        os.makedirs(os.path.join(stack, "state"))
        d = {"enabled": True, "off_from": "", "off_to": "",
             "cameras": [{"name": "Drive", "url": "rtsps://h:7441/TOK?enableSrtp"}]}
        self.assertTrue(display.save(stack, d))
        with open(os.path.join(stack, "go2rtc", "go2rtc.yaml")) as f:
            y = f.read()
        self.assertIn('cam1: "rtspx://h:7441/TOK"', y)
        self.assertIn('listen: "127.0.0.1:1984"', y)
        self.assertEqual(os.stat(os.path.join(stack, "state", "display.json")).st_mode & 0o777, 0o600)
        self.assertFalse(display.save(stack, d))
        display.save(stack, dict(d, cameras=[]))
        with open(os.path.join(stack, "go2rtc", "go2rtc.yaml")) as f:
            self.assertIn("streams: {}", f.read())

    def test_data_and_web(self):
        vm = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeVM)
        threading.Thread(target=vm.serve_forever, daemon=True).start()
        display.VM = f"http://127.0.0.1:{vm.server_port}"
        display._cache.clear()
        stack = tempfile.mkdtemp()
        os.makedirs(os.path.join(stack, "state"))
        with open(os.path.join(stack, "state", "inverters.json"), "w") as f:
            json.dump({"a": {}, "b": {}}, f)
        display.save(stack, {"enabled": True, "off_from": "", "off_to": "",
                             "cameras": [{"name": "Drive", "url": "rtsps://h:7441/TOK"}]})
        d = display.data(stack, SITE)
        self.assertEqual(d["now"]["soc"], 62)
        self.assertEqual(d["cameras"], [{"id": "cam1", "name": "Drive", "problem": ""}])
        self.assertNotIn("TOK", json.dumps(d))       # the stream token never reaches the page
        self.assertEqual(d["alerts"], [])
        self.assertEqual(len(d["series"]["pv"]), 145)
        self.assertEqual(d["battery_kwh"], 30.7)
        # web routes (no Docker or systemd here: compose is a no-op)
        os.environ["SOLAR_COMPOSE"] = "true"
        import solar_web
        solar_web.ss.host_timezone = lambda: SITE["time_zone"]  # don't try to set this machine's time zone
        solar_web.STACK = stack
        with open(os.path.join(stack, "state", "site.json"), "w") as f:
            json.dump(dict(SITE, arrays=[{"name": "A", "panels": "24", "panel_watts": "285", "tilt": "30", "azimuth": "180"}]), f)
        web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), solar_web.Handler)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{web.server_port}"
        page = urllib.request.urlopen(base + "/display").read().decode()
        self.assertIn("/display/data", page)
        j = json.loads(urllib.request.urlopen(base + "/display/data").read())
        self.assertEqual(j["name"], "Test")
        self.assertEqual((j["main"], j["panel_s"], j["panels"]), ("solar", 15, []))   # no module with a panel is on
        setup = urllib.request.urlopen(base + "/setup").read().decode()
        self.assertIn("<legend>Screen</legend>", setup)
        self.assertIn("<select name=\"display_main\"><option value='solar' selected>Solar</option></select>", setup)
        self.assertIn("<legend>Cameras</legend>", setup)            # the cameras module: on, the box had cameras
        self.assertNotIn("TOK", setup)               # saved link is masked
        self.assertIn("rtsps://h:7441/••••OK", setup)
        start = urllib.request.urlopen(base + "/").read().decode()
        self.assertIn("1 camera(s)", start)
        # setup form: keep camera 1 (empty link), add camera 2, screen off hours
        form = dict(SITE, a1_name="A", a1_panels="24", a1_panel_watts="285", a1_tilt="30", a1_azimuth="180",
                    elevation="", inverter_model="6000xp", generator_kw="", future_generator_kw="28",
                    generator_fuel="gasoline", weather_source="openmeteo", display_enabled="1",
                    power_mode="hours", hours1_days="weekdays", hours1_on="6:00", hours1_off="22:00",
                    hours2_days="weekends", hours2_on="08:00", hours2_off="01:00", wake_doorbell="1", cec="1",
                    module_cameras_shown="1", cam1_name="Drive", cam1_url="",
                    cam2_name="Door", cam2_url="rtsps://10.1.1.1:7441/SECRET2?enableSrtp",
                    display_main="boiler", panel_s="20")   # boiler isn't on: the main panel stays solar
        post = lambda f: urllib.request.urlopen(urllib.request.Request(  # noqa: E731
            base + "/setup", data=urllib.parse.urlencode(f).encode(), method="POST"))
        post(form).read()
        saved = display.load(stack)
        self.assertEqual([c["url"] for c in saved["cameras"]], ["rtsps://h:7441/TOK", "rtsps://10.1.1.1:7441/SECRET2?enableSrtp"])
        self.assertEqual((saved["power_mode"], saved["hours"]), ("hours", [{"days": "weekdays", "on": "06:00", "off": "22:00"},
                                                                           {"days": "weekends", "on": "08:00", "off": "01:00"}]))
        self.assertEqual((saved["wake"]["doorbell"], saved["wake"]["person"], saved["cec"]), (True, False, True))
        self.assertEqual((saved["main"], saved["panel_s"]), ("solar", 20))
        # occupancy: needs sensors; with them, Home Assistant gets an automation that reports to /display/presence
        with self.assertRaises(urllib.error.HTTPError) as e:
            post(dict(form, power_mode="occupied")).read()
        self.assertEqual(e.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as e:
            post(dict(form, power_mode="occupied", occupancy="light.kitchen; rm -rf")).read()
        self.assertEqual(e.exception.code, 400)
        post(dict(form, power_mode="occupied", occupancy="binary_sensor.den_motion, person.ann", occupancy_hold="5")).read()
        with open(os.path.join(stack, "homeassistant", "packages", "solar_display.yaml")) as f:
            pkg = f.read()
        self.assertIn("http://127.0.0.1/display/presence", pkg)
        self.assertIn('entity_id: ["binary_sensor.den_motion", "person.ann"]', pkg)
        power = lambda: json.load(urllib.request.urlopen(base + "/display/power"))  # noqa: E731
        self.assertEqual(power()["why"], "no word from Home Assistant's sensors")   # unknown: stays on
        presence = lambda occ: urllib.request.urlopen(urllib.request.Request(  # noqa: E731
            base + "/display/presence", data=json.dumps({"occupied": occ}).encode(), method="POST")).read()
        presence(True)
        self.assertEqual(power()["on"], True)
        sp = display.sp
        sp.PRESENCE["last_on"] -= 600                                   # the room emptied 10 minutes ago
        presence(False)
        self.assertEqual((power()["on"], power()["why"]), (False, "nobody in the room"))
        post(form).read()                                               # back to on-hours: package emptied
        with open(os.path.join(stack, "homeassistant", "packages", "solar_display.yaml")) as f:
            self.assertNotIn("rest_command", f.read())
        with open(os.path.join(stack, "go2rtc", "go2rtc.yaml")) as f:
            self.assertIn('cam2: "rtspx://10.1.1.1:7441/SECRET2"', f.read())
        with self.assertRaises(urllib.error.HTTPError) as e:
            post(dict(form, cam1_url="http://not-a-camera/")).read()
        self.assertEqual(e.exception.code, 400)
        self.assertEqual(len(display.load(stack)["cameras"]), 2)
        form2 = dict(form, cam1_remove="1")
        post(form2).read()
        self.assertEqual([c["name"] for c in display.load(stack)["cameras"]], ["Door"])


class PanelTilesFit(unittest.TestCase):
    """A module's tiles hold text of any length in a box of fixed height: the page sizes them to fit."""
    PAGE = (pathlib.Path(__file__).resolve().parent.parent / "setup" / "display.html").read_text()

    def test_date_and_time_share_a_line(self):
        """The date sits beside the time, not under it: one line less at the top for the rest of the page. A long
        site name is cut short with "..." before it can push them off the line."""
        self.assertIn('<div id="when"><div id="date"></div><div id="clock">--:--</div></div>', self.PAGE)
        self.assertIn("#when{display:flex;align-items:baseline;", self.PAGE)
        self.assertRegex(self.PAGE, r"#when\{[^}]*flex:none;white-space:nowrap\}")
        self.assertRegex(self.PAGE, r"#name\{[^}]*min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap\}")
        self.assertNotIn("#date{text-align", self.PAGE.replace(" ", ""))        # nothing stacks it under the time again

    def test_tiles_are_refitted_wherever_their_room_changes(self):
        self.assertIn("function fitTiles(box,g)", self.PAGE)
        show = self.PAGE.split("function showPanel(){", 1)[1].split("\nsetInterval", 1)[0]
        self.assertIn("fitPanels();", show)                                      # a panel takes its turn
        notes = self.PAGE.split('$("notes").innerHTML="";', 1)[1].split("\n", 2)
        self.assertIn("fitPanels();", notes[1])                                  # the notes took or gave height
        self.assertIn('addEventListener("resize",fitPanels)', self.PAGE)

    def test_notes_too_long_for_the_screen_are_fitted(self):
        """Long notes (a storm: the alert, tonight's advice, the outlook) pushed the last ones off the screen."""
        notes = self.PAGE.split('$("notes").innerHTML="";', 1)[1].split("\n}", 1)[0]
        self.assertIn("fitNotes();", notes)                                      # after every refresh
        self.assertIn('addEventListener("resize",()=>fitNotes())', self.PAGE)
        fit = self.PAGE.split("function fitNotes(){", 1)[1].split("\n}", 1)[0]
        steps = [fit.index(s) for s in ('classList.add("tight")', "shrink(.85)", 'classList.add("nopanel")', "shrink(.6)")]
        self.assertEqual(steps, sorted(steps))                                   # hours, smaller notes, then the chart
        self.assertIn('info.classList.remove("nopanel")', fit)                   # and back when there is room again
        self.assertIn("#info.nopanel #chart,#info.nopanel #mpanel,#info.nopanel #rotdots{display:none !important}", self.PAGE)
        rule = self.PAGE.split(".note{", 1)[1].split("}", 1)[0]
        self.assertIn("font-size:calc(var(--u)*1.25*var(--ns,1))", rule)

    def test_the_panel_grid_has_a_height_to_be_measured_against(self):
        rule = self.PAGE.split("#mpanel .g{", 1)[1].split("}", 1)[0]
        for part in ("flex:1", "min-height:0", "overflow:hidden", "var(--ms,1)"):
            self.assertIn(part, rule)
        value = self.PAGE.split("#mpanel .tile .v,#mtiles .tile .v{", 1)[1].split("}", 1)[0]
        self.assertIn("white-space:nowrap", value)      # so a value too wide is measurable, not wrapped to a taller tile
        self.assertIn("var(--ms,1)", value)


class Radar(unittest.TestCase):
    """The weather radar on the wall display: one more entry in the cameras' rotation, drawn by the page from map and
    radar tiles (display.html: radarFrames, radarTiles, radarElement)."""
    PAGE = (pathlib.Path(__file__).resolve().parent.parent / "setup" / "display.html").read_text()

    def test_it_takes_a_turn_with_the_cameras(self):
        self.assertIn("buildCams(withRadar(d.cameras,d.radar));", self.PAGE)
        self.assertIn('function withRadar(cams,radar){ return radar?[...(cams||[]),{id:"radar",name:"Radar",kind:"radar",radar}]:(cams||[]); }',
                      self.PAGE)
        show = self.PAGE.split("async function showCams(){", 1)[1].split("\n}\n", 1)[0]
        radar, local = show.index('if(c.kind==="radar"){'), show.index("if(!local){")
        self.assertLess(radar, local)                    # shown on any screen: it isn't the box's own video
        self.assertLess(show.index("if(screenDark){ dropPlayer(s)"), radar)       # and not while the screen is off
        self.assertIn("el.ondisconnect=()=>{ stopped=true; clearTimeout(loop); timers.forEach(clearInterval); timers=[]; };",
                      self.PAGE)                         # dropPlayer stops it: the loop and the refreshes

    def test_the_zoom_is_a_setting(self):
        """The map's zoom comes with the radar's settings (6 to 9, else the usual 7); the radar tiles are always one
        zoom coarser, drawn double."""
        el = self.PAGE.split("function radarElement(cfg){", 1)[1].split("function withRadar", 1)[0]
        self.assertIn("z=[6,7,8,9].includes(cfg.zoom)?cfg.zoom:RADAR_Z;", el)
        # the time window comes with them too, held to 0 to 120 minutes each way
        self.assertIn("back=Math.min(360,Math.max(0,+cfg.back||0)), ahead=Math.min(720,Math.max(0,+cfg.ahead||0)), wantFc=ahead>0", el)
        self.assertIn("frames=radarFrames(back,ahead,Date.now(),init);", el)
        self.assertIn('imgs(radarTiles(cfg.lat,cfg.lon,w,h,z,256),"https://tile.openstreetmap.org",z,256);', el)
        self.assertIn("tiles=radarTiles(cfg.lat,cfg.lon,w,h,z-1,512);", el)
        self.assertIn("d.innerHTML=imgs(tiles,f.layer,z-1,512);", el)
        self.assertNotIn("RADAR_Z-1", el)

    def test_only_two_frames_are_laid_out(self):
        """With up to 85 frames, only the one on show and the one after it (unseen, so its pictures are ready) are laid
        out; the rest wait with display:none."""
        self.assertIn(".radar .fr{position:absolute;inset:0;display:none}.radar .fr.next{display:block;opacity:0}"
                      ".radar .fr.on{display:block;opacity:.82}", self.PAGE)
        self.assertIn('d.classList.toggle("on",k===f.layer); d.classList.toggle("next",k===after&&k!==f.layer);', self.PAGE)

    def test_sources_and_credit(self):
        for text in ('IEM="https://mesonet.agron.iastate.edu"', "/c/tile.py/1.0.0/ridge::USCOMP-N0Q-", "/cache/tile.py/1.0.0/hrrr::REFD-F",
                     "/data/gis/images/4326/hrrr/refd_1080.json", '"https://tile.openstreetmap.org"',
                     "Map © OpenStreetMap contributors · Radar: NWS, via Iowa Environmental Mesonet · Forecast: NOAA HRRR model"):
            self.assertIn(text, self.PAGE)
        self.assertIn("· forecast`", self.PAGE)          # a forecast frame says so

    @unittest.skipUnless(__import__("shutil").which("node"), "needs node to run the page's own functions")
    def test_frames_and_tiles(self):
        """The page's own functions, run in node: which frames each time range shows, and where the tiles go."""
        src = self.PAGE.split("const RADAR_Z=7", 1)[1].split("function radarElement(cfg){", 1)[0].split("\n", 1)[1]
        script = ('const RADAR_Z=7, IEM="https://mesonet.agron.iastate.edu";\n' + src + """
const now=Date.UTC(2026,11,5,0,47,30), init=Date.UTC(2026,11,4,22,0,0);
const names=(b,a,i)=>radarFrames(b,a,now,i).map(f=>(f.fc?"F ":"P ")+radarStamp(f.t)+" "+f.layer.split("/").pop());
console.log(JSON.stringify({now:names(0,0,init), past:names(120,0,init), next:names(0,120,init), both:names(120,120,init),
  norun:names(120,120,null), stale:names(0,120,now-20*3600000), part:names(45,30,init), short:names(15,15,init),
  p6:names(360,0,init), f12:names(0,720,init), all:names(360,720,init).length,
  pace:[1,13,25,26,50,85,200].map(n=>radarPace(n)),
  tiles:radarTiles(39.74,-104.99,960,540,6,512), base:radarTiles(39.74,-104.99,960,540,7,256),
  when:[radarWhen({t:now-3600000,fc:false},now,false),radarWhen({t:now-300000,fc:false},now,false),radarWhen({t:now+4500000,fc:true},now,false)]}));
""")
        out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True,
                                        env={**os.environ, "TZ": "UTC"}).stdout)
        # the newest mosaic is the last 5-minute mark at least 6 minutes old
        self.assertEqual(out["now"], ["P 202612050040 ridge::USCOMP-N0Q-202612050040"])
        # the past 2 hours: every 10 minutes, oldest first, ending with the newest
        self.assertEqual(len(out["past"]), 13)
        self.assertEqual((out["past"][0], out["past"][-1]), ("P 202612042240 ridge::USCOMP-N0Q-202612042240", out["now"][0]))
        # the next 2 hours: the newest observed frame, then the model every 15 minutes, as minutes into its 22:00 run
        self.assertEqual(out["next"][0], out["now"][0])
        self.assertEqual(out["next"][1:], [f"F 2026120501{m:02d} hrrr::REFD-F{180 + m:04d}-202612042200" for m in (0, 15, 30, 45)] +
                         [f"F 2026120502{m:02d} hrrr::REFD-F{240 + m:04d}-202612042200" for m in (0, 15, 30, 45)])
        self.assertEqual(out["both"], out["past"] + out["next"][1:])
        self.assertEqual(out["norun"], out["past"])      # no model run known: the observed frames only
        # a narrower window: 45 minutes back is four 10-minute frames and the newest; 30 ahead is two forecast frames
        self.assertEqual(out["part"], out["past"][-5:] + out["next"][1:3])
        self.assertEqual(out["short"], out["past"][-2:] + out["next"][1:2])
        # longer windows keep every frame: every 10 minutes back to 6 hours, every 15 ahead to 12 (minute 885 of the
        # 22:00 run)
        self.assertEqual((len(out["p6"]), out["p6"][0][:14], out["p6"][1][:14]), (37, "P 202612041840", "P 202612041850"))
        self.assertEqual(out["p6"][-13:], out["past"])
        self.assertEqual((len(out["f12"]), out["f12"][:9]), (49, out["next"]))
        self.assertEqual(out["f12"][-1], "F 202612051245 hrrr::REFD-F0885-202612042200")
        self.assertEqual(out["all"], 85)                 # the widest window: 36 + 1 + 48 frames
        # and play faster instead, so the loop takes about 15 seconds: 0.6 s a frame up to 25 frames, never under 0.15 s;
        # the last frame stays about 2.4 s
        self.assertEqual([p["ms"] for p in out["pace"]], [600, 600, 600, 577, 300, 176, 150])
        self.assertEqual([p["hold"] for p in out["pace"]], [4, 4, 4, 5, 8, 14, 16])
        self.assertAlmostEqual(85 * 176 / 1000, 15, delta=0.1)
        self.assertEqual(out["stale"], out["now"])       # a run too old to reach 2 hours ahead (18 h of forecast)
        # Denver at zoom 6 is in tile 13/24; six double-size tiles cover half a 1080p screen, with the site in the middle
        self.assertEqual(sorted((t["x"], t["y"]) for t in out["tiles"]), [(12, 23), (12, 24), (13, 23), (13, 24), (14, 23), (14, 24)])
        home = next(t for t in out["tiles"] if (t["x"], t["y"]) == (13, 24))
        self.assertTrue(home["left"] <= 480 < home["left"] + 512 and home["top"] <= 270 < home["top"] + 512)
        for t in out["tiles"] + out["base"]:             # every tile shows at least partly
            size = 512 if t in out["tiles"] else 256
            self.assertTrue(-size < t["left"] < 960 and -size < t["top"] < 540)
        self.assertEqual(len(out["base"]), 15)
        self.assertEqual(out["when"], ["23:47 · 1 h ago", "00:42 · now", "02:02 · in 1 h 15 min · forecast"])


class Rotation(unittest.TestCase):
    """A screen mounted on its side or upside down: the picture is turned by the compositor."""

    def test_only_the_four_choices(self):
        self.assertEqual([display.rotation({"rotate": v}) for v in ("0", "90", "180", "270", 90, "45", None, "x")],
                         ["0", "90", "180", "270", "90", "0", "0", "0"])
        self.assertEqual(display.rotation({}), "0")
        self.assertEqual([display.transform(r) for r, _ in display.ROTATIONS], ["normal", "90", "180", "270"])

    def test_the_choices_say_their_degrees(self):
        self.assertEqual([t.split(" ")[0] for _, t in display.ROTATIONS], ["0°", "90°", "180°", "270°"])

    def test_a_screen_on_its_side_keeps_the_cameras_shape(self):
        page = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup", "display.html")).read()
        portrait = page.split("@media (orientation:portrait){", 1)[1].split("</style>", 1)[0]
        self.assertIn("grid-template-rows:28.125vw calc(100vh - 28.125vw)", portrait)   # two 16:9 pictures side by side
        self.assertIn("solar-cam video{object-fit:contain}", portrait)                  # another shape: whole, not cropped
        self.assertEqual(50 * 9 / 16, 28.125)

    def test_cameras_side_by_side_or_stacked_on_a_screen_on_its_side(self):
        self.assertEqual(display.DEFAULTS["portrait_cams"], "side")
        self.assertEqual([display.portrait_cams({"portrait_cams": v}) for v in ("side", "stacked", "x", None)],
                         ["side", "stacked", "side", "side"])
        page = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup", "display.html")).read()
        css = page.split("@media (orientation:portrait) and (max-aspect-ratio:2/3){", 1)[1].split("</style>", 1)[0]
        self.assertIn("#wrap.stack:not(.nocam){", css)
        self.assertIn("grid-template-rows:112.5vw calc(100vh - 112.5vw)", css)       # two 16:9 pictures, full width
        self.assertIn("grid-template-rows:56.25vw calc(100vh - 56.25vw)", css)       # one
        self.assertEqual((2 * 100 * 9 / 16, 100 * 9 / 16), (112.5, 56.25))
        self.assertIn('classList.toggle("stack",d.portrait_cams==="stacked")', page)
        self.assertIn('classList.toggle("one",n===1)', page)

    def test_the_kiosk_sets_mode_and_turn_together(self):
        calls, orig = [], display.screens
        display.screens = lambda: [{"output": "HDMI-A-1", "name": "TV", "preferred": (1920, 1080), "mode": (1920, 1080)}]
        run = lambda cmd, **k: calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", "")  # noqa: E731
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                display.screen_mode("90", run=run)
                display.screen_mode("0", run=run)
        finally:
            display.screens = orig
        self.assertEqual(calls[0], ["wlr-randr", "--output", "HDMI-A-1", "--mode", "1920x1080", "--transform", "90"])
        self.assertEqual(calls[1][-2:], ["--transform", "normal"])      # choosing "as it is" turns it back
        self.assertIn("turned 90", out.getvalue().splitlines()[0])

    def test_the_kiosk_asks_the_web_server_and_falls_back(self):
        self.assertEqual(display.wanted_rotation("http://127.0.0.1:9/display/power"), "0")

    def test_the_power_service_is_told_and_turns_only_on_a_change(self):
        with tempfile.TemporaryDirectory() as stack:
            os.makedirs(os.path.join(stack, "state"))
            self.assertEqual(display.power_state(stack)["rotate"], "0")
            with open(display.settings_path(stack), "w") as f:
                json.dump({"rotate": "270"}, f)
            self.assertEqual(display.power_state(stack)["rotate"], "270")
        self.assertFalse(display.turn_needed(None, "0"))     # just started, nothing chosen: leave the picture alone
        self.assertTrue(display.turn_needed(None, "90"))     # just started: the kiosk may not have been able to ask
        self.assertTrue(display.turn_needed("90", "0"))      # changed back in setup
        self.assertFalse(display.turn_needed("90", "90"))


if __name__ == "__main__":
    unittest.main()

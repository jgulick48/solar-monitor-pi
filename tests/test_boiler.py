"""Tests for the boiler module (setup/boiler.py and setup/modules/boiler): readings, learned power levels and probe
offsets, burner runs, hot water, the fault rules (logged only) and the alerts, and the module's settings and pages.
Run: python3 -m unittest discover -s tests -v"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup"))
os.environ.setdefault("SOLAR_COMPOSE", "true")
os.environ["TZ"] = "UTC"
time.tzset()
import boiler  # noqa: E402
import hastates  # noqa: E402
import modules  # noqa: E402
from modules import FieldError  # noqa: E402
from modules import boiler as mod  # noqa: E402

T0 = 1795392000            # 2026-11-23 00:00 UTC
ROLES = {"floor_supply": "sensor.fs", "floor_return": "sensor.fr", "boiler_supply": "sensor.bs",
         "boiler_return": "sensor.br", "hot_water": "sensor.hw", "thermostat": "climate.t6",
         "boiler_power": "sensor.boiler_plug_power"}
S = {**boiler.DEFAULTS, "roles": {**boiler.DEFAULTS["roles"], **ROLES}, "burner_w": "100"}


def r(**v):
    """Readings: temperatures and power as numbers, calling as a bool; None = unavailable."""
    out = {}
    for k, x in v.items():
        out[k] = {"ok": x is not None, "value": x, "raw": x}
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.stack = self.tmp.name
        os.makedirs(os.path.join(self.stack, "state"))
        self.sent = []
        self.t = T0

    def tearDown(self):
        modules._ALL = None
        self.tmp.cleanup()

    def alert(self, tag, title, message, priority):
        self.sent.append((tag, "clear" if message == "clear" else priority))
        return ""

    def run_for(self, minutes, s=S, outdoor=0.0, **v):
        msgs = []
        for _ in range(minutes):
            self.t += 60
            vals = {k: (x(self.t) if callable(x) else x) for k, x in v.items()}
            msgs += boiler.step(self.stack, s, r(**vals), self.t, outdoor, self.alert)
        return msgs

    def st(self):
        return boiler.load(self.stack)


IDLE = dict(floor_supply=25.3, floor_return=25.0, boiler_supply=24.0, boiler_return=24.1, hot_water=18.0,
            thermostat=False, boiler_power=8.0)


class Readings(unittest.TestCase):
    def test_reading(self):
        self.assertAlmostEqual(boiler.reading("floor_supply", {"state": "104", "unit": "°F"})["value"], 40.0)
        self.assertEqual(boiler.reading("floor_supply", {"state": "41.5", "unit": "°C"})["value"], 41.5)
        self.assertFalse(boiler.reading("floor_supply", {"state": "unavailable"})["ok"])
        self.assertFalse(boiler.reading("floor_supply", None)["ok"])
        self.assertEqual(boiler.reading("boiler_power", {"state": "0.18", "unit": "kW"})["value"], 180.0)
        self.assertTrue(boiler.reading("thermostat", {"state": "heat", "attributes": {"hvac_action": "heating"}})["value"])
        self.assertFalse(boiler.reading("thermostat", {"state": "heat", "attributes": {"hvac_action": "idle"}})["value"])
        self.assertIsNone(boiler.reading("thermostat", {"state": "heat", "attributes": {}})["value"])
        self.assertTrue(boiler.reading("heat_call", {"state": "on"})["value"])

    def test_power_levels(self):
        self.assertIsNone(boiler.power_levels({"5": 100}))
        bins = {"5": 900, "10": 100, "70": 300, "75": 100, "180": 200, "185": 100}
        lv = boiler.power_levels(bins)
        self.assertLess(lv["idle"], 15)
        self.assertTrue(60 < lv["pump"] < 85)
        self.assertTrue(175 < lv["burner"] < 195)
        self.assertTrue(lv["pump"] < lv["burner_on"] < lv["burner"])
        # one flat level is not three levels
        self.assertIsNone(boiler.power_levels({"5": 2000}))

    def test_power_levels_with_the_pumps_on_another_plug(self):
        # debeeld, 2026-12-08: 9 W at rest, 135-145 W with the burner on. Split at 140 W, half the burner time was lost
        lv = boiler.power_levels({"5": 977, "130": 18, "125": 43, "140": 450, "135": 770, "145": 4, "150": 1, "155": 2,
                                  "115": 1})
        self.assertIsNone(lv["pump"])
        self.assertLess(lv["idle"], 15)
        self.assertTrue(135 <= lv["burner"] <= 145, lv)
        self.assertTrue(40 < lv["burner_on"] < 110, lv)
        self.assertEqual(lv["burner_on"], lv["idle_max"])
        # two levels and nothing between them
        lv = boiler.power_levels({"5": 1500, "140": 500})
        self.assertIsNone(lv["pump"])
        self.assertTrue(40 < lv["burner_on"] < 110, lv)


class Step(Base):
    def test_setup_until_required_chosen(self):
        s = {**S, "roles": {**S["roles"], "boiler_supply": ""}}
        self.run_for(1, s=s, **IDLE)
        self.assertEqual(self.st()["last"]["state"], "setup")
        self.assertEqual(self.st()["last"]["missing"], ["boiler_supply"])

    def test_offsets_learned_when_quiet(self):
        self.run_for(25, **IDLE)
        self.assertEqual(self.st()["offsets"], {})           # not quiet for 30 minutes yet
        self.run_for(20, **IDLE)
        o = self.st()["offsets"]
        self.assertAlmostEqual(o["floor"]["c"], 0.3, places=2)
        self.assertAlmostEqual(o["boiler"]["c"], -0.1, places=2)
        # corrected: the return now reads as the supply
        self.assertAlmostEqual(self.st()["last"]["temps"]["floor_return"], 25.3, places=2)
        self.assertAlmostEqual(self.st()["last"]["floor_diff"], 0.0, places=2)
        # a call for heat stops the learning
        n = o["floor"]["n"]
        self.run_for(5, **{**IDLE, "thermostat": True})
        self.assertEqual(self.st()["offsets"]["floor"]["n"], n)

    def test_heating_run(self):
        self.run_for(2, **IDLE)
        start = self.t
        bs = lambda t: min(60.0, 24 + (t - start) / 60 * 3)           # noqa: E731
        fs = lambda t: min(45.0, 25 + (t - start) / 60)               # noqa: E731
        msgs = self.run_for(20, **{**IDLE, "thermostat": True, "boiler_power": 180.0, "boiler_supply": bs,
                                   "floor_supply": fs, "floor_return": 25.0})
        self.assertEqual(self.st()["last"]["state"], "heating")
        self.assertEqual(self.st()["run"]["supply_start"], 27.0)
        self.assertEqual(msgs, [])                                   # heat made: no fault
        self.assertIn("0", self.st()["curve"])                      # outdoor 0 °C: the 0 to 5 °C bin
        msgs = self.run_for(1, **{**IDLE, "thermostat": True, "boiler_power": 70.0, "boiler_supply": 60.0})
        self.assertIn("burner run: heating, 20.0 min", msgs)
        run = self.st()["runs"][-1]
        self.assertEqual(run["class"], "heating")
        day = self.st()["days"]["2026-11-23"]
        self.assertEqual(day["runs"], 1)
        self.assertAlmostEqual(day["heat_min"], 20, places=0)

    def test_hot_water_draw(self):
        self.run_for(5, **IDLE)
        msgs = self.run_for(4, **{**IDLE, "boiler_power": 180.0, "hot_water": 45.0})
        self.assertEqual(self.st()["last"]["state"], "hot water")
        msgs += self.run_for(1, **IDLE)
        self.assertIn("burner run: hot water, 4.0 min", msgs)
        self.assertEqual(self.st()["days"]["2026-11-23"]["dhw_min"], 4)
        # a hot-water run is never a fault or an unexplained burner, and heat calls wait 10 minutes after it
        self.assertEqual([x["rule"] for x in self.st()["log"]], [])
        self.assertGreater(self.st()["dhw_last"], 0)

    def test_no_run_fault_is_logged_not_sent(self):
        self.run_for(2, **IDLE)
        msgs = self.run_for(14, **{**IDLE, "thermostat": True})
        self.assertEqual(msgs, [])
        msgs = self.run_for(2, **{**IDLE, "thermostat": True})
        self.assertTrue(any("Not running on demand" in m for m in msgs), msgs)
        e = self.st()["log"][-1]
        self.assertEqual((e["rule"], e["kind"], e["action"]), ("no_run", "fault", "logged; resets are off"))
        self.assertEqual(self.sent, [])
        self.assertEqual(mod.engine.summary(self.stack, S)["fault"], boiler.RULE["no_run"][3])
        self.run_for(1, **IDLE)
        self.assertIn("cleared", self.st()["log"][-1])
        self.assertEqual(self.st()["days"]["2026-11-23"]["faults"], 1)

    def test_no_heat_and_stopped(self):
        self.run_for(2, **IDLE)
        msgs = self.run_for(12, **{**IDLE, "thermostat": True, "boiler_power": 180.0, "boiler_supply": 26.0})
        self.assertTrue(any("Running but no heat" in m for m in msgs), msgs)
        # the burner stops while the call goes on, and the supply has fallen to the return's temperature
        msgs = self.run_for(11, **{**IDLE, "thermostat": True, "boiler_power": 8.0, "boiler_supply": 25.5})
        self.assertTrue(any("Stopped during a call" in m for m in msgs), msgs)
        self.assertFalse(any(x["rule"] == "no_run" for x in self.st()["log"]))

    def test_a_steady_supply_over_the_return_is_heat(self):
        # debeeld, 2026-12-08: the run starts with the loop warm and the boiler holds 33.6 °C with 22.9 °C coming back
        self.run_for(2, **IDLE)
        hot = {**IDLE, "boiler_power": 140.0, "boiler_supply": 33.6, "boiler_return": 22.9, "floor_supply": 33.3,
               "floor_return": 24.3}
        msgs = self.run_for(15, **hot)
        self.assertFalse(any("Running but no heat" in m for m in msgs), msgs)
        self.assertFalse(any(x["rule"] == "no_heat" for x in self.st()["log"]))
        # the same run with the supply no warmer than the return: no heat
        msgs = self.run_for(2, **{**hot, "boiler_supply": 24.0, "floor_supply": 24.5})
        self.assertTrue(any("Running but no heat" in m for m in msgs), msgs)

    def test_hot_water_is_assumed_without_a_hot_water_sensor(self):
        # debeeld, 2026-12-08 18:24: 15 minutes of burner at 132 W while the heating loop went on cooling. No outlet
        # probe there: it is a hot-water draw, not "running but no heat"
        s = {**S, "roles": {**S["roles"], "hot_water": ""}, "floor_gpm": "5.5"}
        cool = lambda t0: (lambda t: 22.4 - (t - t0) / 600)
        loop = dict(floor_supply=27.6, floor_return=21.5, boiler_return=23.2, thermostat=None)
        self.run_for(5, s=s, boiler_power=8.0, boiler_supply=22.4, **loop)
        t0 = self.t
        msgs = self.run_for(15, s=s, boiler_power=132.0, boiler_supply=cool(t0), **loop)
        self.assertFalse(any("Running but no heat" in m for m in msgs), msgs)
        st = self.st()
        self.assertEqual(st["last"]["state"], "hot water")
        self.assertTrue(st["last"]["dhw_assumed"])
        day = st["days"]["2026-11-23"]
        # the whole run is hot water, its first minutes too, and none of it is heat delivered to the floor
        self.assertAlmostEqual(day["dhw_min"], 15.0, places=1)
        self.assertEqual((day["heat_min"], day["heat_kbtu"], day["faults"]), (0.0, 0.0, 0))
        self.run_for(1, s=s, boiler_power=8.0, boiler_supply=20.5, **loop)
        self.assertEqual(self.st()["runs"][-1]["class"], "hot water")
        # a run that heats is heating: the supply climbs, then holds over the return
        self.run_for(12, s=s, boiler_power=8.0, boiler_supply=20.5, **loop)
        t1 = self.t
        self.run_for(10, s=s, boiler_power=140.0, boiler_supply=lambda t: min(33.5, 20.5 + (t - t1) / 60 * 2.5), **loop)
        st = self.st()
        self.assertEqual(st["last"]["state"], "heating")
        self.assertFalse(st["last"]["dhw_assumed"])
        self.assertAlmostEqual(st["days"]["2026-11-23"]["dhw_min"], 15.0, places=1)

    def test_hot_water_is_assumed_with_only_the_water_pump_plug(self):
        # the pump runs a minute at a time off its pressure tank: the minutes between are hot water all the same
        s = {**S, "roles": {**S["roles"], "hot_water": "", "water_pump_power": "sensor.water_pump_power"}}
        flat = dict(floor_supply=22.0, floor_return=21.5, boiler_supply=21.0, boiler_return=21.2, thermostat=None)
        self.run_for(3, s=s, boiler_power=8.0, water_pump_power=2.0, **flat)
        msgs = self.run_for(15, s=s, boiler_power=132.0, **flat,
                            water_pump_power=lambda t: 900.0 if int(t / 60) % 5 == 0 else 2.0)
        self.assertFalse(any("Running but no heat" in m for m in msgs), msgs)
        self.assertAlmostEqual(self.st()["days"]["2026-11-23"]["dhw_min"], 15.0, places=1)

    def test_assumed_hot_water_has_a_limit(self):
        # no heat for longer than a draw lasts is a fault after all
        s = {**S, "roles": {**S["roles"], "hot_water": ""}}
        flat = dict(floor_supply=22.0, floor_return=21.5, boiler_supply=21.0, boiler_return=21.2, thermostat=None)
        self.run_for(3, s=s, boiler_power=8.0, **flat)
        msgs = self.run_for(44, s=s, boiler_power=132.0, **flat)
        self.assertFalse(any("Running but no heat" in m for m in msgs), msgs)
        msgs = self.run_for(20, s=s, boiler_power=132.0, **flat)
        self.assertTrue(any("Running but no heat" in m for m in msgs), msgs)

    def test_alerts_sent_and_cleared(self):
        self.run_for(6, **{**IDLE, "floor_return": 8.0, "floor_supply": 8.5})
        self.assertIn(("boiler_freeze", "critical"), self.sent)
        self.run_for(1, **IDLE)
        self.assertIn(("boiler_freeze", "clear"), self.sent)
        self.sent.clear()
        self.run_for(6, **{**IDLE, "floor_supply": 55.0})
        self.assertIn(("boiler_floor_hot", "warning"), self.sent)
        # offline after 30 minutes; alerts off: logged, not sent
        self.sent.clear()
        self.run_for(31, s={**S, "alerts": False}, **{**IDLE, "thermostat": None})
        self.assertEqual(self.sent, [])
        self.assertEqual(self.st()["log"][-1]["rule"], "offline")
        self.assertIn("Thermostat", self.st()["log"][-1]["detail"])

    def test_required_probe_offline(self):
        self.run_for(1, **{**IDLE, "boiler_supply": None})
        self.assertEqual(self.st()["last"]["state"], "offline")

    def test_vm_lines(self):
        self.run_for(2, **IDLE)
        lines = boiler.vm_lines(self.stack)
        self.assertIn("boiler_state 0", lines)
        self.assertIn("boiler_burner_on 0", lines)
        self.assertIn('boiler_temperature_c{role="floor_supply"} 25.3', lines)
        self.assertIn('boiler_rule_active{rule="no_run",kind="fault"} 0', lines)


class Output(Base):
    def test_heat_output(self):
        s = {**S, "floor_gpm": "4", "fluid": "water"}
        self.assertIsNone(boiler.heat_output(S, 8.0, True))                 # no flow entered
        self.assertEqual(boiler.heat_output(s, 15 * 5 / 9, True), 30000)     # the design's example: 4 GPM, 15 °F
        self.assertEqual(boiler.heat_output(s, 15 * 5 / 9, False), 0.0)
        self.assertEqual(boiler.heat_output({**s, "fluid": "pg40"}, 15 * 5 / 9, True), 27960)
        # while heating with the floor flow entered: BTU/h now and kBTU over the day
        self.run_for(2, s=s, **IDLE)
        self.run_for(60, s=s, **{**IDLE, "thermostat": True, "boiler_power": 180.0, "boiler_supply": 50.0,
                                 "floor_supply": 33.33, "floor_return": 25.0})
        last = self.st()["last"]
        self.assertTrue(29000 < last["output"] < 31000, last["output"])
        self.assertTrue(29 < self.st()["days"]["2026-11-23"]["heat_kbtu"] < 31)
        self.assertIn("boiler_heat_output_btuh", " ".join(boiler.vm_lines(self.stack)))

    def test_burner_minutes(self):
        st = {"runs": [{"start": T0 - 7200, "end": T0 - 5400}, {"start": T0 - 1800, "end": T0 - 1200}],
              "run": {"start": T0 - 300}}
        self.assertEqual(boiler.burner_minutes(st, T0), 15.0)


def fake_day(heat_kbtu=600.0, indoor=20.0, outdoor=-5.0, heat_min=480, dhw_min=60, burner_min=600, runs=30):
    """A finished day as boiler.json keeps it (one sample of each mean)."""
    return {"heat_kbtu": heat_kbtu, "in_sum": indoor, "in_n": 1, "out_sum": outdoor, "out_n": 1, "heat_min": heat_min,
            "dhw_min": dhw_min, "burner_min": burner_min, "runs": runs, "faults": 0}


class Efficiency(Base):
    def test_indoor_from_the_thermostat(self):
        cur = {"state": "heat", "attributes": {"hvac_action": "idle", "current_temperature": 68}}
        self.assertAlmostEqual(boiler.reading("thermostat", cur, "°F")["indoor"], 20.0)
        self.assertEqual(boiler.reading("thermostat", cur, "°C")["indoor"], 68)
        self.run_for(3, outdoor=-5.0, **{**IDLE, "thermostat": False})
        day = self.st()["days"]["2026-11-23"]
        self.assertEqual((day["out_n"], day.get("in_n", 0)), (3, 0))          # r() has no indoor: only outdoor counted

    def test_day_figures_and_split(self):
        f = boiler.day_figures("2026-11-20", fake_day(), 9.0)
        self.assertEqual((f["outdoor_c"], f["indoor_c"], f["hdd"]), (-5.0, 20.0, 42.0))
        self.assertEqual(f["propane"], {"heating": 7.2, "hot_water": 0.9, "other": 0.9})
        self.assertIsNone(boiler.day_figures("2026-11-20", fake_day(), None)["propane"])

    def test_outdoor_and_sun_from_the_weather_station(self):
        """The station's temperature wins over the forecast's while it is fresh, and its solar meter is the sunlight."""
        now = T0 + 3600
        state = os.path.join(self.stack, "state")
        with open(os.path.join(state, "wx-forecast.json"), "w") as f:
            json.dump({"fetched": now - 600, "units_us": True, "current": {"temperature_2m": 14.0}}, f)
        self.assertEqual(boiler.outdoor(self.stack, now), (-10.0, "forecast"))
        self.assertIsNone(boiler.sun_wm2(self.stack, now))
        with open(os.path.join(state, "wx-station.json"), "w") as f:
            json.dump({"at": now - 30, "source": "ecowitt", "temp_c": -4.61, "solar_wm2": 312.5}, f)
        self.assertEqual(boiler.outdoor(self.stack, now), (-4.6, "station"))
        self.assertEqual((boiler.outdoor_c(self.stack, now), boiler.sun_wm2(self.stack, now)), (-4.6, 312.5))
        self.assertEqual(boiler.outdoor(self.stack, now + 3600), (-10.0, "forecast"))      # the station went quiet
        self.assertIsNone(boiler.sun_wm2(self.stack, now + 3600))
        # the step keeps both for the day, and where the temperature came from
        for _ in range(2):
            self.t += 60
            boiler.step(self.stack, S, r(**IDLE), self.t, -4.6, self.alert, {"outdoor_src": "station", "sun_wm2": 300.0})
        st = self.st()
        day = list(st["days"].values())[-1]
        self.assertEqual((day["sun_sum"], day["sun_n"], st["last"]["outdoor_src"], st["last"]["sun_wm2"]), (600.0, 2, "station", 300.0))
        f = boiler.day_figures("2026-11-20", {**fake_day(), "sun_sum": 240.0, "sun_n": 2})
        self.assertEqual(f["sun_wm2"], 120.0)
        self.assertIn("boiler_day_sun_wm2 120", boiler.day_lines("2026-11-20", {**fake_day(), "sun_sum": 240.0, "sun_n": 2}))
        self.assertIsNone(boiler.day_figures("2026-11-20", fake_day())["sun_wm2"])

    def test_heat_loss_with_the_suns_share_taken_out(self):
        """Days made from a house losing 600 BTU/h per °F and gaining 40 BTU/h per W/m² of sunlight."""
        def day(i, outdoor, sun):
            heat = (600 * 24 * (20.0 - outdoor) * 9 / 5 - 40 * 24 * sun) / 1000
            return boiler.day_figures(f"2026-11-{10 + i}", {**fake_day(heat_kbtu=heat, outdoor=outdoor), "sun_sum": sun, "sun_n": 1}, 9.0)
        days = [day(i, o, sun) for i, (o, sun) in enumerate(((-5, 20), (-8, 150), (-2, 60), (-10, 180), (0, 30), (-6, 120), (-3, 90)))]
        w = boiler.efficiency(days, S)
        self.assertEqual((w["heat_loss_btuh_f"], w["sun_gain_btuh_wm2"], w["sun_days"]), (600, 40.0, 7))
        self.assertLess(w["heat_loss_plain"], 600)                  # the plain figure reads low: the sun did part of the work
        self.assertIsNone(boiler.efficiency(days[:6], S)["sun_gain_btuh_wm2"])       # under 7 days: the plain figure
        self.assertEqual(boiler.efficiency(days[:6], S)["heat_loss_btuh_f"], boiler.efficiency(days[:6], S)["heat_loss_plain"])
        dull = [day(i, o, 50) for i, o in enumerate((-5, -8, -2, -10, 0, -6, -3))]   # the same sunlight every day: no fit
        self.assertIsNone(boiler.efficiency(dull, S)["sun_gain_btuh_wm2"])
        odd = [boiler.day_figures(d["date"], {**fake_day(heat_kbtu=600 + 3 * d["sun_wm2"], outdoor=d["outdoor_c"]),
                                              "sun_sum": d["sun_wm2"], "sun_n": 1}) for d in days]
        self.assertIsNone(boiler.efficiency(odd, S)["sun_gain_btuh_wm2"])            # more heat on sunny days: not believed

    def test_efficiency_heat_loss_and_sizing(self):
        days = [boiler.day_figures(f"2026-11-{10 + i}", fake_day(), 9.0) for i in range(7)]
        self.assertIsNone(boiler.efficiency(days[:2], S)["heat_loss_btuh_f"])        # under 3 days
        w = boiler.efficiency(days, S, price=2.5)
        self.assertEqual(w["heat_loss_btuh_f"], round(600000 / (24 * 45)))         # 556 BTU/h per °F
        self.assertEqual(w["efficiency_pct"], round(100 * 600000 / (7.2 * 91500), 1))   # 91.1%
        self.assertEqual(w["gal_per_hdd"], round(7.2 / 42, 3))
        self.assertEqual((w["heating_gal"], w["heating_cost_per_day"]), (50.4, 18.0))
        # a mild day (under 5 °F apart) doesn't count for heat loss
        mild = boiler.day_figures("2026-11-30", fake_day(outdoor=18.0), 9.0)
        self.assertEqual(boiler.efficiency(days[:2] + [mild], S)["loss_days"], 2)
        s = {**S, "design_c": -23.33, "indoor_c": 20.0, "floor_area_ft2": 2000, "boiler_max_btuh": 120000}
        sz = boiler.sizing(s, 556, 91.1)
        self.assertEqual(sz["need_btuh"], round(556 * 43.33 * 9 / 5))
        self.assertEqual((sz["boiler_btuh"], sz["slab_btuh"]), (109320, (50000, 70000)))
        self.assertEqual((sz["first"], sz["short"]), ("the slab", False))
        self.assertTrue(boiler.sizing({**s, "floor_area_ft2": 1000}, 556, 91.1)["short"])
        self.assertIsNone(boiler.sizing({**s, "design_c": ""}, 556))
        self.assertIsNone(boiler.sizing(s, None))

    def test_short_cycling(self):
        runs = [{"class": "heating", "start": T0 - 3600 * i, "minutes": m} for i, m in enumerate([4, 6, 8, 30, 5])]
        runs.append({"class": "hot water", "start": T0, "minutes": 3})
        c = boiler.short_cycling(runs, T0 + 60)
        self.assertEqual((c["runs"], c["median_min"], c["short_pct"]), (5, 6, 80))
        self.assertIsNone(boiler.short_cycling([], T0))


SR = {**S, "roles": {**S["roles"], "boiler_switch": "switch.boiler_plug"}, "resets": True}
CALL = {**IDLE, "thermostat": True, "boiler_switch": True}     # calling, the plug at controls only: "not running on demand"


class Resets(Base):
    ctx = {"propane": None, "season": True}

    def go(self, minutes, s=SR, ctx=None, **v):
        msgs = []
        for _ in range(minutes):
            self.t += 60
            vals = {k: (x(self.t) if callable(x) else x) for k, x in v.items()}
            msgs += boiler.step(self.stack, s, r(**vals), self.t, 0.0, self.alert, ctx or self.ctx)
        return msgs

    def last(self):
        return self.st()["last"]

    def test_allowed_then_started_then_heat_back(self):
        self.go(2, **{**IDLE, "boiler_switch": True})
        self.assertFalse(self.last()["reset_allowed"])
        self.go(16, **CALL)
        self.assertTrue(self.last()["reset_allowed"], self.last()["reset_why"])
        self.assertEqual(self.sent, [])                         # Home Assistant does the reset and its notices
        with unittest.mock.patch.object(time, "time", return_value=self.t + 5):
            self.assertEqual(boiler.start_reset(self.stack), "")
            self.assertEqual(boiler.start_reset(self.stack), "a reset is running")
        self.go(1, **CALL)
        self.assertEqual(self.last()["reset_state"], "resetting")
        self.assertFalse(self.last()["reset_allowed"])
        start = self.t
        heat = {**CALL, "boiler_power": 180.0, "boiler_supply": lambda t: 24 + (t - start) / 60 * 3,
                "floor_supply": lambda t: 25.3 + (t - start) / 60 * 0.3}
        msgs = self.go(4, **heat)
        self.assertTrue(any("heat back" in m for m in msgs), msgs)
        self.assertEqual(self.last()["reset_state"], "heat back")
        a = self.st()["resets"]["attempts"][-1]
        self.assertEqual((a["fault"], a["result"]), (boiler.RULE["no_run"][3], "heat back"))

    def test_failed_then_limits_and_lock(self):
        self.go(16, **CALL)
        with unittest.mock.patch.object(time, "time", return_value=self.t):
            boiler.start_reset(self.stack)
        msgs = self.go(22, **CALL)                              # no heat for 20 minutes after the plug is back on
        self.assertTrue(any("failed" in m for m in msgs), msgs)
        self.assertEqual(self.last()["reset_state"], "failed")
        # the fault is still there: one reset in the last 6 hours -> not reset, a critical alert (once)
        self.assertEqual(self.last()["reset_why"], "1 reset in the last 6 hours")
        self.assertEqual(self.sent.count(("boiler_fault", "critical")), 1)
        self.go(5, **CALL)
        self.assertEqual(self.sent.count(("boiler_fault", "critical")), 1)
        # 6 hours on (still faulted): a second reset may run; after it, the 24-hour limit locks
        self.go(6 * 60, **CALL)
        self.assertTrue(self.last()["reset_allowed"])
        with unittest.mock.patch.object(time, "time", return_value=self.t):
            boiler.start_reset(self.stack)
        n = self.sent.count(("boiler_fault", "critical"))
        self.go(25, **CALL)                                     # fails again: 2 in 24 hours locks at once
        self.assertTrue(self.last()["reset_locked"])
        self.assertEqual(self.sent.count(("boiler_fault", "critical")), n + 1)
        self.go(6 * 60, **CALL)
        self.assertTrue(self.last()["reset_locked"])
        self.assertIn("press Clear", self.last()["reset_why"])
        # Clear (the boiler was checked)
        boiler.note_request(self.stack, "cleared", self.t)
        self.go(1, **CALL)
        self.assertFalse(self.last()["reset_locked"])

    def test_unlocks_after_a_day_without_faults(self):
        self.go(16, **CALL)
        st = self.st()
        st["resets"]["locked"] = self.t
        boiler.save(self.stack, st)
        self.go(10, **{**IDLE, "boiler_switch": True})
        self.assertTrue(self.st()["resets"]["locked"])
        self.go(24 * 60, **{**IDLE, "boiler_switch": True})
        self.assertFalse(self.st()["resets"]["locked"])

    def test_blocked(self):
        cases = [({**SR, "roles": {**SR["roles"], "boiler_switch": ""}}, self.ctx, "no boiler plug switch chosen"),
                 (SR, {"propane": {"percent": 8.0, "reading_age": 60}, "season": True}, "propane low (8%)"),
                 (SR, {"propane": {"percent": 50.0, "reading_age": 9 * 3600}, "season": True}, "no recent propane reading"),
                 (SR, {"propane": None, "season": False}, "\"Boiler automatic resets\" switch is off")]
        for s, ctx, why in cases:
            with self.subTest(why=why):
                self.tearDown(); self.setUp()
                self.go(16, s=s, ctx=ctx, **CALL)
                self.assertFalse(self.last()["reset_allowed"])
                self.assertIn(why, self.last()["reset_why"])
                self.assertIn(("boiler_fault", "critical"), self.sent)
                self.go(1, s=s, ctx=ctx, **{**IDLE, "boiler_switch": True})
                self.assertIn(("boiler_fault", "clear"), self.sent)
        self.tearDown(); self.setUp()
        self.go(16, **{**CALL, "boiler_switch": None})
        self.assertIn("no reading from Boiler plug switch", self.last()["reset_why"])

    def test_resets_off_only_logs(self):
        self.go(16, s={**SR, "resets": False}, **CALL)
        self.assertFalse(self.last()["reset_allowed"])
        self.assertEqual(self.last()["reset_why"], "")
        self.assertEqual(self.sent, [])
        self.assertEqual(self.st()["log"][-1]["action"], "logged; resets are off")

    def test_not_started_by_home_assistant(self):
        self.go(16, **CALL)
        self.go(9, **CALL)
        self.assertEqual(self.sent, [])
        self.go(2, **CALL)
        self.assertEqual(self.sent, [("boiler_fault", "critical")])
        self.assertIn("hasn't started one", self.st()["resets"]["alerted"])

    def test_start_refused_when_not_allowed_or_stale(self):
        self.go(2, **{**IDLE, "boiler_switch": True})
        with unittest.mock.patch.object(time, "time", return_value=self.t):
            self.assertIn("no fault", boiler.start_reset(self.stack))
        with unittest.mock.patch.object(time, "time", return_value=self.t + 600):
            self.assertEqual(boiler.start_reset(self.stack), "the boiler module has no recent state")


class ModuleTest(Base):
    def form(self, **kw):
        f = {f"bo_{k}": v for k, v in ROLES.items()}
        f.update(bo_alerts="on", bo_floor_max="122", bo_freeze="50", bo_burner_w="")
        f.update(kw)
        return f

    def test_form(self):
        mod.form_check(self.stack, self.form())
        with self.assertRaises(FieldError):
            mod.form_check(self.stack, self.form(bo_thermostat="sensor.not_a_climate"))
        with self.assertRaises(FieldError):
            mod.form_check(self.stack, self.form(bo_floor_max="200"))
        with self.assertRaises(FieldError):
            mod.form_check(self.stack, self.form(bo_burner_w="lots"))
        with mock.patch.object(hastates, "apply", return_value=True) as ap:
            msgs = mod.form_save(self.stack, self.form())
            self.assertEqual(ap.call_count, 1)
            self.assertTrue(msgs)
            self.assertEqual(mod.form_save(self.stack, self.form()), [])     # same entities: no restart
        s = mod.settings(self.stack)
        self.assertAlmostEqual(s["floor_max_c"], 50.0)
        self.assertAlmostEqual(s["freeze_c"], 10.0)
        self.assertEqual(mod.chosen(self.stack), sorted(ROLES.values()))
        html = mod.form_section(self.stack)
        self.assertIn("Floor supply (<b>Required</b>)", html)
        self.assertIn("Thermostat (Recommended)", html)
        self.assertIn("Gives: tells a hot-water draw", html)
        self.assertNotIn("Still needed", html)

    def test_form_lists_missing_and_known(self):
        reg = {"data": {"entities": [
            {"entity_id": "sensor.boiler_probes_floor_supply", "original_name": "Floor supply", "original_device_class": "temperature"},
            {"entity_id": "sensor.plug_power", "original_name": "Plug power", "original_device_class": "power"},
            {"entity_id": "climate.t6", "original_name": "T6"}]}}
        os.makedirs(os.path.join(self.stack, "homeassistant", ".storage"))
        with open(os.path.join(self.stack, "homeassistant", ".storage", "core.entity_registry"), "w") as f:
            json.dump(reg, f)
        html = mod.form_section(self.stack)
        self.assertIn("Still needed:</b> Floor supply, Floor return, Boiler supply", html)
        temps = html.split("<datalist id='bo_temperature'>")[1].split("</datalist>")[0]
        self.assertIn("sensor.boiler_probes_floor_supply", temps)
        self.assertNotIn("sensor.plug_power", temps)
        self.assertIn("climate.t6", html.split("<datalist id='bo_climate'>")[1].split("</datalist>")[0])

    def test_page_card_fields(self):
        with mock.patch.object(hastates, "apply", return_value=False):
            mod.form_save(self.stack, self.form())
        self.assertIn("no reading yet", mod.card(self.stack))
        self.run_for(2, **IDLE)
        with mock.patch.object(time, "time", return_value=self.t):
            card = mod.card(self.stack)
            self.assertIn("<b>idle</b>", card)
            self.assertIn("°F", card)
            page = mod.page(self.stack, {}).body
            self.assertIn("Monitoring only", page)
            f = mod.ha_fields(self.stack, {})
        self.assertEqual(f["boiler_state"], "idle")
        self.assertEqual(f["boiler_fault"], "")
        self.assertIn("Fault rules", page)

    def test_burner_time_not_shown_while_the_plug_is_being_learned(self):
        """With no plug levels yet the state comes from the temperatures: "heating" beside "0 min" would mislead."""
        with mock.patch.object(hastates, "apply", return_value=False):
            mod.form_save(self.stack, self.form())
        s = mod.settings(self.stack)
        now = {**IDLE, "boiler_power": 140.0, "boiler_supply": 32.0, "floor_supply": 33.0, "floor_return": 24.0}
        del now["thermostat"]                                # no thermostat or heat call wired, as on a new install
        self.run_for(5, s=s, **now)
        with mock.patch.object(time, "time", return_value=self.t):
            card = mod.card(self.stack)
            tiles = {t["k"]: t for t in mod.display_panel(self.stack, {})["tiles"]}
        self.assertIn("<b>heating</b>", card)
        self.assertIn("burner time not known yet (learning the boiler plug: 5 of 1,440 readings)", card)
        self.assertNotIn("min today", card)
        self.assertEqual((tiles["Boiler"]["v"], tiles["Boiler"]["s"]), ("Heating", "from the temperatures"))
        self.assertEqual((tiles["Burner"]["v"], tiles["Burner"]["s"]), ("--", "not known yet (learning the boiler plug: 5 of 1,440 readings)"))
        self.assertNotIn("Burner, last hour", tiles)

    def test_display_panel(self):
        self.assertIn("Pick the boiler's sensors", mod.display_panel(self.stack, {})["note"])
        with mock.patch.object(hastates, "apply", return_value=False):
            mod.form_save(self.stack, self.form(bo_floor_gpm="4", bo_burner_w="100"))
        self.assertIn("No boiler readings", mod.display_panel(self.stack, {})["note"])
        s = mod.settings(self.stack)
        self.run_for(2, s=s, **IDLE)
        self.run_for(10, s=s, **{**IDLE, "thermostat": True, "boiler_power": 180.0, "boiler_supply": 50.0,
                                 "floor_supply": 33.33, "floor_return": 25.0})
        with mock.patch.object(time, "time", return_value=self.t):
            p = mod.display_panel(self.stack, {"units": "us_customary"})
            metric = mod.display_panel(self.stack, {"units": "metric"})
        tiles = {t["k"]: t for t in p["tiles"]}
        self.assertEqual(p["level"], "")
        self.assertEqual(tiles["Boiler"]["v"], "Heating")
        self.assertEqual(tiles["Burner, last hour"]["v"], "15%")       # 9 of the last 60 minutes
        self.assertEqual(tiles["Floor supply / return"]["v"], "92° / 77°")
        self.assertEqual(tiles["Heat to the floor"]["v"], "30k BTU/h")
        self.assertNotIn("Propane", tiles)                   # the propane module is off
        self.assertEqual({t["k"]: t for t in metric["tiles"]}["Floor supply / return"]["v"], "33° / 25°")
        # through the framework, once the module is on
        with mock.patch.object(hastates, "apply", return_value=False):
            modules.set_enabled(self.stack, "boiler", True)
        with mock.patch.object(time, "time", return_value=self.t):
            panels = modules.display_panels(self.stack, {})
        self.assertEqual([x["id"] for x in panels], ["boiler"])
        self.assertTrue(all(set(t) == {"k", "v", "s", "tone", "bar"} for t in panels[0]["tiles"]))

    def test_form_flow(self):
        with self.assertRaises(FieldError):
            mod.form_check(self.stack, self.form(bo_floor_gpm="fast"))
        with self.assertRaises(FieldError):
            mod.form_check(self.stack, self.form(bo_fluid="mercury"))
        with mock.patch.object(hastates, "apply", return_value=False):
            mod.form_save(self.stack, self.form(bo_floor_gpm="4.5", bo_fluid="pg30"))
        self.assertEqual((mod.settings(self.stack)["floor_gpm"], mod.settings(self.stack)["fluid"]), ("4.5", "pg30"))

    def test_reset_package_and_route(self):
        with self.assertRaises(FieldError) as e:
            mod.form_check(self.stack, self.form(bo_resets="on", bo_boiler_switch=""))
        self.assertIn("Boiler plug switch", str(e.exception))
        os.makedirs(os.path.join(self.stack, "homeassistant", "packages"))
        pkg = os.path.join(self.stack, "homeassistant", "packages", "solar_boiler.yaml")
        with mock.patch.object(hastates, "apply", return_value=False), mock.patch.object(mod.subprocess, "run") as run:
            modules.set_enabled(self.stack, "boiler", True)
            self.assertIn("resets are off", open(pkg).read())
            msgs = mod.form_save(self.stack, self.form(bo_resets="on", bo_boiler_switch="switch.boiler_plug"))
            self.assertTrue(msgs)
            for t in threading.enumerate():
                if t is not threading.current_thread() and t.daemon:
                    t.join(2)
            self.assertTrue(run.called)                      # Home Assistant restarted for the new automation
        import yaml
        d = yaml.safe_load(open(pkg))
        self.assertEqual([a["id"] for a in d["automation"]], ["solar_boiler_reset", "solar_boiler_reset_plug_back_on"])
        acts = d["automation"][0]["actions"]
        self.assertEqual(acts[0]["action"], "rest_command.solar_boiler_reset_started")
        self.assertEqual([a.get("action") for a in acts if a.get("action", "").startswith("switch.")],
                         ["switch.turn_off", "switch.turn_on"])
        self.assertEqual(acts[3]["target"]["entity_id"], "switch.boiler_plug")
        auth = d["rest_command"]["solar_boiler_reset_started"]["headers"]["Authorization"]
        self.assertEqual(auth, "Bearer " + mod.token(self.stack))
        self.assertIn("input_boolean.solar_boiler_resets", mod.chosen(self.stack))
        # the route: token from the Authorization header only
        self.assertEqual(mod.reset_started(self.stack, {}).code, 403)
        self.assertEqual(mod.reset_started(self.stack, {"token": mod.token(self.stack)}).code, 403)
        r409 = mod.reset_started(self.stack, {"_bearer": mod.token(self.stack)})
        self.assertEqual((r409.code, r409.body), (409, "the boiler module has no recent state"))
        # turning the module off leaves no automation behind
        with mock.patch.object(hastates, "apply", return_value=False), mock.patch.object(mod.subprocess, "run"):
            modules.set_enabled(self.stack, "boiler", False)
        self.assertIn("resets are off", open(pkg).read())

    def test_efficiency_page_and_propane_split(self):
        from modules import propane as pmod
        with mock.patch.object(hastates, "apply", return_value=False), mock.patch.object(mod.subprocess, "run"):
            mod.form_save(self.stack, self.form(bo_floor_gpm="4", bo_area="2000", bo_indoor="68", bo_design="-10",
                                                bo_min_btuh="18000", bo_max_btuh="120000"))
            modules.set_enabled(self.stack, "boiler", True)
        s = mod.settings(self.stack)
        self.assertEqual((s["floor_area_ft2"], round(s["indoor_c"], 1), round(s["design_c"], 1)), (2000, 20.0, -23.3))
        with self.assertRaises(FieldError):
            mod.form_check(self.stack, self.form(bo_min_btuh="200000", bo_max_btuh="120000"))
        st = boiler.load(self.stack)
        st["days"] = {f"2026-11-{10 + i}": fake_day() for i in range(7)}
        boiler.save(self.stack, st)
        # propane on, with each day's use
        import propane
        pst = propane.load(self.stack)
        pst["days"] = [{"date": f"2026-11-{10 + i}", "used": 9.0, "filled": 0.0} for i in range(7)]
        propane.save(self.stack, pst)
        with mock.patch.object(pmod, "start"):
            modules.set_enabled(self.stack, "propane", True)
        with mock.patch.object(time, "time", return_value=T0 + 3600):
            a = mod.analysis(self.stack, s)
            page = mod.page(self.stack, {}).body
            f = mod.ha_fields(self.stack, {})
            ppage = pmod.page(self.stack, {}).body
        self.assertEqual(a["week"]["heat_loss_btuh_f"], 556)
        self.assertEqual(a["week"]["efficiency_pct"], 91.1)
        self.assertIn("556 BTU/h per °F", page)
        self.assertIn("91.1%", page)
        self.assertIn("the house needs about", page)
        self.assertEqual((f["boiler_heat_loss"], f["boiler_efficiency"]), (556, 91.1))
        self.assertIn("<th>Heating</th><th>Hot water</th><th>Other</th>", ppage)
        self.assertIn("<td>7.2</td><td>0.9</td><td>0.9</td>", ppage)

    def test_efficiency_page_shows_the_sun(self):
        with mock.patch.object(hastates, "apply", return_value=False):
            mod.form_save(self.stack, self.form(bo_floor_gpm="4"))
        st = boiler.load(self.stack)
        for i, (o, sun) in enumerate(((-5, 20), (-8, 150), (-2, 60), (-10, 180), (0, 30), (-6, 120), (-3, 90))):
            heat = (600 * 24 * (20.0 - o) * 9 / 5 - 40 * 24 * sun) / 1000
            st["days"][f"2026-11-{10 + i}"] = {**fake_day(heat_kbtu=heat, outdoor=o), "sun_sum": sun, "sun_n": 1}
        boiler.save(self.stack, st)
        page = mod._efficiency_html(self.stack, mod.settings(self.stack), True)
        self.assertIn("600 BTU/h per °F <small>(sun taken out: it gives about 4,000 BTU/h per 100 W/m&sup2;;", page)
        self.assertIn("<th>Sun (W/m&sup2;, day's mean)</th>", page)
        self.assertIn("<td>180</td>", page)

    def test_efficiency_needs_the_flow(self):
        with mock.patch.object(hastates, "apply", return_value=False):
            mod.form_save(self.stack, self.form())
        self.assertIn("Enter the floor flow", mod._efficiency_html(self.stack, mod.settings(self.stack), True))

    def test_ha_entities_in_statestream(self):
        with mock.patch.object(hastates, "apply", return_value=False):
            mod.form_save(self.stack, self.form())
        with mock.patch.object(hastates, "apply", return_value=False):
            modules.set_enabled(self.stack, "boiler", True)
        self.assertIn("climate.t6", hastates.entities(self.stack))


if __name__ == "__main__":
    unittest.main()

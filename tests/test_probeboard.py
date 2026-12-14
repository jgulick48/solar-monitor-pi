"""Tests for the probe board on the setup page (setup/probeboard.py, the "probeboard" module): port names, the build
files, finding the ESP32 on USB, the install/update job (with a fake docker), and adding it to Home Assistant.
Run: python3 -m unittest discover -s tests -v"""
import base64
import json
import os
import stat
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup"))
import modules  # noqa: E402
import probeboard  # noqa: E402
import yaml  # noqa: E402
from modules import probeboard as mod  # noqa: E402

FAKE_DOCKER = """#!/bin/sh
echo "$@" >> "{log}"
case "$1" in
  image) exit {inspect} ;;
  pull) echo "pulling"; exit 0 ;;
  run) echo "INFO Successfully compiled program."; echo "INFO Successfully uploaded program."; exit {run} ;;
esac
"""


class ProbeBoard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.stack = os.path.join(self.tmp.name, "stack")
        os.makedirs(os.path.join(self.stack, "state"))
        self.root = os.path.join(self.tmp.name, "root")
        os.makedirs(os.path.join(self.root, "dev", "serial", "by-id"))
        self.old = probeboard.ROOT, probeboard.DOCKER
        probeboard.ROOT = self.root
        os.environ["SOLAR_COMPOSE"] = "true"              # compose calls succeed and do nothing
        self.docker_log = os.path.join(self.tmp.name, "docker.log")

    def tearDown(self):
        probeboard.ROOT, probeboard.DOCKER = self.old
        os.environ.pop("SOLAR_COMPOSE", None)
        modules._ALL = None
        self.tmp.cleanup()

    def fake_docker(self, inspect=0, run=0):
        p = os.path.join(self.tmp.name, "docker")
        with open(p, "w") as f:
            f.write(FAKE_DOCKER.format(log=self.docker_log, inspect=inspect, run=run))
        os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)
        probeboard.DOCKER = [p]

    def calls(self):
        with open(self.docker_log) as f:
            return f.read().splitlines()

    def plug_in(self):
        tty = os.path.join(self.root, "dev", "ttyACM0")
        open(tty, "w").close()
        os.symlink(tty, os.path.join(self.root, "dev", "serial", "by-id", "usb-Espressif_USB_JTAG_serial_debug_unit_60:55:F9:00:00:01-if00"))
        os.symlink(tty, os.path.join(self.root, "dev", "serial", "by-id", "usb-FTDI_FT232R_USB_UART_A1B2-if00-port0"))
        return tty

    def ha_storage(self):
        p = probeboard.entries_path(self.stack)
        os.makedirs(os.path.dirname(p))
        with open(p, "w") as f:
            json.dump({"version": 1, "minor_version": 5, "key": "core.config_entries",
                       "data": {"entries": [{"domain": "mqtt", "entry_id": "m1", "data": {}}]}}, f)
        return p

    def test_names(self):
        self.assertEqual(probeboard.clean_name('  Garage "west" ${x} \\n ', "P1"), "Garage west x n")
        self.assertEqual(probeboard.clean_name("", "Floor supply"), "Floor supply")
        self.assertEqual(len(probeboard.clean_name("x" * 40, "d")), probeboard.NAME_MAX)
        r = mod.save_names(self.stack, {"p1": "Kitchen loop", "p2": "", "p8": 'Out"side'})
        self.assertIn("board and port names saved", r.setup_msg)
        names = probeboard.settings(self.stack)["names"]
        self.assertEqual(names[:2], ["Kitchen loop", "Floor return"])
        self.assertEqual(names[7], "Outside")

    def test_build_files(self):
        names = list(probeboard.NAMES)
        names[0] = "Kitchen loop"
        wd = probeboard.write_build_files(self.stack, names)
        box = yaml.safe_load(open(os.path.join(wd, "box.yaml")).read().replace("!include", "include"))
        self.assertEqual(box["substitutions"]["p1_name"], "Kitchen loop")
        self.assertEqual(box["substitutions"]["p8_name"], "Probe P8")
        self.assertEqual(box["packages"]["board"], "include boiler-probes.yaml")
        self.assertTrue(os.path.exists(os.path.join(wd, "boiler-probes.yaml")))
        sec = yaml.safe_load(open(os.path.join(wd, "secrets.yaml")))
        self.assertEqual(len(base64.b64decode(sec["api_encryption_key"])), 32)
        self.assertEqual(sec["api_encryption_key"], probeboard.api_key(self.stack))     # kept: the same each build
        self.assertEqual(os.stat(os.path.join(wd, "secrets.yaml")).st_mode & 0o777, 0o600)
        # the board's own file names each port from these substitutions
        src = open(os.path.join(wd, "boiler-probes.yaml")).read()
        for i in range(1, 9):
            self.assertIn(f"name: ${{p{i}_name}}", src)
        # the chip's revision decides the build: revision 3 and later by default, older ones on request
        self.assertIn('old_chip: "false"', open(os.path.join(wd, "box.yaml")).read())
        probeboard.write_build_files(self.stack, names, old_chip=True)
        self.assertIn('old_chip: "true"', open(os.path.join(wd, "box.yaml")).read())
        self.assertIn("engineering_sample: ${old_chip}", src)
        self.assertNotIn("esp32-p4-evboard", src)                  # that board name forces the build for old chips

    def test_board_with_analog_inputs(self):
        """The "-ain" board: chosen on the setup page, it adds the analog inputs' package to the build."""
        page = mod.setup_section(self.stack)
        self.assertIn("<select name=\"board\">", page)
        self.assertIn("<option value='' selected>", page)                       # the standard board by default
        wd = probeboard.write_build_files(self.stack, list(probeboard.NAMES))
        self.assertNotIn("ain", open(os.path.join(wd, "box.yaml")).read().split("packages:")[1])
        self.assertFalse(os.path.exists(os.path.join(wd, probeboard.AIN_YAML)))

        mod.save_names(self.stack, {"board": "ain"})
        self.assertTrue(probeboard.settings(self.stack)["ain"])
        self.assertIn("<option value='ain' selected>", mod.setup_section(self.stack))
        wd = probeboard.write_build_files(self.stack, list(probeboard.NAMES), ain=True)
        box = yaml.safe_load(open(os.path.join(wd, "box.yaml")).read().replace("!include", "include"))
        self.assertEqual(box["packages"], {"board": "include boiler-probes.yaml", "ain": "include boiler-probes-ain.yaml"})
        ain = yaml.safe_load(open(os.path.join(wd, probeboard.AIN_YAML)))
        self.assertEqual(ain["ads1115"], [{"id": "ads_hub", "address": 0x48}])
        self.assertEqual([(x["name"], x["multiplexer"]) for x in ain["sensor"]],
                         [("Analog A1", "A0_GND"), ("Analog A2", "A1_GND")])
        self.assertEqual(set(ain), {"substitutions", "ads1115", "sensor"})                    # a package: nothing the board file has
        # the board's own file leaves them out, and has the bus they are on
        src = open(os.path.join(wd, "boiler-probes.yaml")).read()
        self.assertNotIn("ads1115", src.replace("ADS1115", ""))
        self.assertIn("i2c:", src)

        # a board installed as one kind and then set to the other is due an update
        d = probeboard.settings(self.stack)
        d.update(installed=1700000000, built_names=list(d["names"]), built_ain=False)
        probeboard.save(self.stack, d)
        self.assertIn("The board type or its analog inputs changed since", mod.setup_section(self.stack))
        mod.save_names(self.stack, {})                                          # back to the standard board
        self.assertNotIn("changed since", mod.setup_section(self.stack))

    def test_analog_ranges(self):
        """Each analog input's sensor type (the board's range jumper) and what its reading shows."""
        self.assertEqual(probeboard.clean_analog([]), [{"range": "ma", "lo": 0.0, "hi": 100.0, "unit": "%"}] * 2)
        subs = probeboard.analog_subs([])
        self.assertEqual((subs["a1_v0"], subs["a1_v1"], subs["a1_lo"], subs["a1_hi"], subs["a1_unit"]),
                         ("0.6", "3", "0", "100", "%"))                         # 4 and 20 mA across 150 ohms
        # the package's own defaults are the same, for a build by hand
        ain = yaml.safe_load(open(os.path.join(os.path.dirname(probeboard.source_yaml()), probeboard.AIN_YAML)))
        self.assertEqual({k: float(v) if k[3:] not in ("unit", "class") else v for k, v in ain["substitutions"].items()},
                         {k: float(v) if k[3:] not in ("unit", "class") else v for k, v in subs.items()})
        for i, x in enumerate(ain["sensor"], 1):
            self.assertEqual(x["unit_of_measurement"], f"${{a{i}_unit}}")
            self.assertEqual(x["filters"][0]["calibrate_linear"]["datapoints"],
                             [f"${{a{i}_v0}} -> ${{a{i}_lo}}", f"${{a{i}_v1}} -> ${{a{i}_hi}}"])

        # A1: a 0-10 V sensor (the divider gives 10 V x 2.2 / 6.9); A2: a 0-6 bar 4-20 mA sensor
        form = {"board": "ain", "a1_range": "10v", "a1_lo": "0", "a1_hi": "100", "a1_unit": "%",
                "a2_range": "ma", "a2_lo": "0", "a2_hi": "6,0", "a2_unit": 'b"ar$'}
        mod.save_names(self.stack, form)
        a = probeboard.settings(self.stack)["analog"]
        self.assertEqual(a[0], {"range": "10v", "lo": 0.0, "hi": 10.0, "unit": "V"})   # type changed, scale left: its own
        self.assertEqual(a[1], {"range": "ma", "lo": 0.0, "hi": 6.0, "unit": "bar"})
        subs = probeboard.analog_subs(a)
        self.assertAlmostEqual(float(subs["a1_v1"]), 10 * 2.2 / 6.9, places=4)
        self.assertEqual((subs["a1_v0"], subs["a1_hi"], subs["a1_unit"]), ("0", "10", "V"))
        # Home Assistant's device class follows the unit: volts are a voltage, anything else has none (the ADS1115's
        # own default is "voltage", which Home Assistant rejects for a reading in % or m)
        self.assertEqual(subs["a1_class"], "voltage")
        self.assertEqual(probeboard.analog_subs([])["a1_class"], "")
        with open(os.path.join(os.path.dirname(probeboard.__file__), "..", "esphome", probeboard.AIN_YAML)) as f:
            self.assertEqual(f.read().count('device_class: "${a'), 2)
        self.assertEqual((subs["a2_v0"], subs["a2_v1"], subs["a2_hi"], subs["a2_unit"]), ("0.6", "3", "6", "bar"))
        # a scale set on purpose is kept, also with the type unchanged; nonsense falls back to the type's own
        mod.save_names(self.stack, {"board": "ain", "a1_range": "10v", "a1_lo": "0", "a1_hi": "250", "a1_unit": "kPa",
                                    "a2_range": "3v3", "a2_lo": "x", "a2_hi": "", "a2_unit": ""})
        a = probeboard.settings(self.stack)["analog"]
        self.assertEqual(a[0], {"range": "10v", "lo": 0.0, "hi": 250.0, "unit": "kPa"})
        self.assertEqual(a[1], {"range": "3v3", "lo": 0.0, "hi": 3.3, "unit": "V"})
        page = mod.setup_section(self.stack)
        self.assertIn("<option value='10v' selected>", page)
        self.assertIn("name='a1_hi' value='250'", page)
        self.assertIn("name='a2_unit' value='V'", page)

        # the build gets them only with the analog board
        wd = probeboard.write_build_files(self.stack, list(probeboard.NAMES), ain=True, analog=a)
        box = yaml.safe_load(open(os.path.join(wd, "box.yaml")).read().replace("!include", "include"))
        self.assertEqual(box["substitutions"]["a1_hi"], "250")
        self.assertEqual(box["substitutions"]["a2_v1"], "3.3")
        wd = probeboard.write_build_files(self.stack, list(probeboard.NAMES), analog=a)
        self.assertNotIn("a1_hi", open(os.path.join(wd, "box.yaml")).read())
        # changing a range after an install makes an update due
        d = probeboard.settings(self.stack)
        d.update(installed=1700000000, built_names=list(d["names"]), built_ain=True, built_analog=a)
        probeboard.save(self.stack, d)
        self.assertNotIn("changed since", mod.setup_section(self.stack))
        mod.save_names(self.stack, {"board": "ain", "a1_range": "ma"})
        self.assertIn("its analog inputs changed since", mod.setup_section(self.stack))


    def test_usb(self):
        self.assertEqual(probeboard.usb_boards(), [])
        self.assertIn("no ESP32 found", probeboard.start(self.stack, "usb"))
        tty = self.plug_in()
        self.assertEqual(probeboard.usb_boards(), [tty])                 # the Espressif one, not the FTDI adapter
        # the ESP32-P4-ETH's USB-C is a WCH CH343 bridge, which doesn't say "Espressif"
        by_id = os.path.join(self.root, "dev", "serial", "by-id")
        for n in os.listdir(by_id):
            os.remove(os.path.join(by_id, n))
        self.assertEqual(probeboard.usb_boards(), [])
        os.symlink(tty, os.path.join(by_id, "usb-1a86_USB_Single_Serial_5C93018101-if00"))
        self.assertEqual(probeboard.usb_boards(), [tty])

    def test_install_over_usb(self):
        self.fake_docker(inspect=1)                                      # no ESPHome image yet: pulled first
        self.ha_storage()
        tty = self.plug_in()
        probeboard.run_job(self.stack, "usb")
        j = probeboard.job(self.stack)
        self.assertEqual(j["status"], "ok", j)
        self.assertIn("installed over USB", j["message"])
        self.assertIn("added to Home Assistant", j["message"])
        calls = self.calls()
        self.assertTrue(calls[0].startswith("image inspect"))
        self.assertTrue(calls[1].startswith("pull " + probeboard.IMAGE))
        self.assertIn(f"--device {tty}:{tty}", calls[2])
        self.assertTrue(calls[2].endswith(f"{probeboard.IMAGE} run box.yaml --device {tty} --no-logs"))
        d = probeboard.settings(self.stack)
        self.assertTrue(d["installed"] and d["ha_added"])
        self.assertEqual(d["built_names"], probeboard.NAMES)
        e = probeboard.ha_entry(self.stack)
        self.assertEqual(e["data"], {"host": probeboard.HOST, "port": 6053, "password": "",
                                     "noise_psk": probeboard.api_key(self.stack), "device_name": "boiler-probes"})
        self.assertIsNone(e["unique_id"])                                # Home Assistant sets the MAC on connecting

    def test_update_over_the_network(self):
        self.fake_docker()
        self.ha_storage()
        probeboard.run_job(self.stack, "network")
        calls = self.calls()
        self.assertEqual(len(calls), 2)                                  # image present: no pull
        self.assertNotIn("--device /dev", calls[1])
        self.assertTrue(calls[1].endswith(f"run box.yaml --device {probeboard.HOST} --no-logs"))

    def test_failed_build(self):
        self.fake_docker(run=1)
        probeboard.run_job(self.stack, "network")
        j = probeboard.job(self.stack)
        self.assertEqual(j["status"], "error")
        self.assertIn("the build or the install failed", j["message"])
        self.assertIn("INFO Successfully compiled program.", j["log"])  # its output kept for the page
        self.assertFalse(probeboard.settings(self.stack)["installed"])

    def test_interrupted_job(self):
        with open(probeboard.job_path(self.stack), "w") as f:
            json.dump({"status": "running", "step": "Building"}, f)
        self.assertEqual(probeboard.job(self.stack)["status"], "error")  # no job in this process: cut short

    def test_ha_entry(self):
        self.ha_storage()
        self.assertTrue(probeboard.write_ha_entry(self.stack))
        self.assertFalse(probeboard.write_ha_entry(self.stack))          # already there, same key
        doc = json.load(open(probeboard.entries_path(self.stack)))
        self.assertEqual([e["domain"] for e in doc["data"]["entries"]], ["mqtt", "esphome"])
        # Home Assistant has since set the MAC; a new key (secrets reset) is put in the same entry
        e = doc["data"]["entries"][1]
        e["unique_id"], e["data"]["noise_psk"] = "60:55:f9:00:00:01", "old"
        json.dump(doc, open(probeboard.entries_path(self.stack), "w"))
        self.assertTrue(probeboard.write_ha_entry(self.stack))
        doc = json.load(open(probeboard.entries_path(self.stack)))
        self.assertEqual(len(doc["data"]["entries"]), 2)
        self.assertEqual(doc["data"]["entries"][1]["unique_id"], "60:55:f9:00:00:01")
        self.assertEqual(doc["data"]["entries"][1]["data"]["noise_psk"], probeboard.api_key(self.stack))
        self.assertEqual(probeboard.add_to_ha(self.stack), ["already in Home Assistant"])

    def test_page(self):
        html = mod.setup_section(self.stack)
        self.assertIn("Not installed yet", html)
        self.assertIn("No ESP32 on the box's USB ports", html)
        self.assertIn("name='p1' value='Floor supply'", html)
        self.assertRegex(html, r'value="usb"[^>]*disabled')                  # nothing on USB yet
        self.assertRegex(html, r'value="network"[^>]*disabled')              # nothing installed yet
        self.plug_in()
        d = probeboard.settings(self.stack)
        d.update(installed=int(time.time()), built_names=list(probeboard.NAMES), names=["Kitchen"] + probeboard.NAMES[1:])
        probeboard.save(self.stack, d)
        html = mod.setup_section(self.stack)
        self.assertNotRegex(html, r'value="usb"[^>]*disabled')
        self.assertIn("The port names changed since", html)
        # when a job ends the page is fetched again with a GET: reloading the answer to the "Install" POST would
        # send the POST again and start the install over (it flashed the first real board in a loop)
        self.assertIn("location.replace('/setup#probeboard')", html)
        self.assertNotIn("location.hash='probeboard'; location.reload();}}catch", html)

    # ---------------------------------------------------------------- the check-up page
    def events(self, **readings):
        """The board's event stream: every probe port by its default name, the clamps and the heat call."""
        vals = {"floor_supply": 41.25, "floor_return": 35.0, "boiler_supply": 60.5, "boiler_return": None,
                "hot_water_outlet": 48.0, "slab_near_boiler": None, "slab_far": None, "probe_p8": None, **readings}
        lines = ["retry: 30000", "event: ping", 'data: {"title":"Boiler probes","ota":true}', ""]
        for k, v in vals.items():
            lines += ["event: state", "data: " + json.dumps({"id": f"sensor-{k}", "value": v, "state": "NA" if v is None else f"{v} °C"}), ""]
        lines += ["event: state", 'data: {"id":"sensor-boiler_pump_current","value":0.42,"state":"0.42 A"}', "",
                  "event: state", 'data: {"name_id":"sensor/Floor pump current","name":"Floor pump current","value":0,"state":"0.00 A"}', "",
                  "event: state", 'data: {"id":"binary_sensor-call_for_heat","value":true,"state":"ON"}', "",
                  "event: log", "data: [I][sensor:094]: 'Floor supply': Sending state 41.25", "",
                  "event: state", "data: not json", ""]
        return lambda: lines

    def installed(self, **kw):
        d = probeboard.settings(self.stack)
        d.update(installed=int(time.time()), built_names=list(probeboard.NAMES), **kw)
        probeboard.save(self.stack, d)

    def test_analog_inputs_on_the_checkup_page(self):
        """A board built with the analog inputs: their readings, and for a tank how full it is and what is left."""
        self.installed()
        self.assertEqual(len(mod.checks(self.stack, self.events(analog_a1=62.0))), 3)        # a standard board: no row
        ma = {"range": "ma", "lo": 0.0, "hi": 100.0, "unit": "%"}
        self.installed(ain=True, built_ain=True, built_analog=[ma, ma])
        row = mod.checks(self.stack, self.events(analog_a1=62.04, analog_a2=-24.9))[3]
        self.assertEqual((row["title"], row["state"]), ("Analog inputs", "ok"))
        self.assertEqual(row["text"], "A1 62.0 %. A2 has nothing connected.")              # 0 mA: an input not in use

        # the tank: full at 80 %, 1500 gallons then
        r = mod.save_names(self.stack, {"board": "ain", "a1_name": "Water tank", "a1_full": "80", "a1_size": "1500"})
        self.assertNotIn("Not", r.setup_msg)
        t = probeboard.settings(self.stack)["tanks"]
        self.assertEqual(t[0], {"name": "Water tank", "full": 80.0, "size": 1500.0, "vol": "gal", "usage": False})
        self.assertEqual(t[1], {"name": "", "full": None, "size": None, "vol": "gal", "usage": False})
        page = mod.setup_section(self.stack)
        self.assertIn("name='a1_full' value='80'", page)
        self.assertIn("name='a1_size' value='1500'", page)
        row = mod.checks(self.stack, self.events(analog_a1=62.0, analog_a2=-24.9))[3]
        self.assertEqual(row["text"], "A1 (Water tank) 62.0 %: 1,162 of 1,500 gal left (78 % full). A2 has nothing connected.")
        over = mod.checks(self.stack, self.events(analog_a1=91.0, analog_a2=-24.9))[3]
        self.assertIn("1,500 of 1,500 gal left (100 % full)", over["text"])                # never more than the tank holds
        # full set, no size: only how full
        mod.save_names(self.stack, {"board": "ain", "a1_name": "Water tank", "a1_full": "80"})
        self.assertIn("A1 (Water tank) 40.0 %: 50 % full.", mod.checks(self.stack, self.events(analog_a1=40.0))[3]["text"])

        # an input in use with no loop current, and a module that isn't there
        row = mod.checks(self.stack, self.events(analog_a1=-24.9, analog_a2=3.0))[3]
        self.assertEqual(row["state"], "warn")
        self.assertIn("A1 (Water tank) reads -24.9 %, under its range", row["text"])
        self.assertIn("A2 3.0 %", row["text"])
        row = mod.checks(self.stack, self.events())[3]
        self.assertEqual(row["state"], "warn")
        self.assertIn("A1 (Water tank) gives no reading", row["text"])

        # a scale in metres, a metric site: litres, and the scale as the board was built with
        m = {"range": "ma", "lo": 0.0, "hi": 2.0, "unit": "m"}
        self.installed(ain=True, built_ain=True, built_analog=[m, ma], tanks=[])
        json.dump({"units": "metric"}, open(os.path.join(self.stack, "state", "site.json"), "w"))
        mod.save_names(self.stack, {"board": "ain", "a1_range": "ma", "a1_lo": "0", "a1_hi": "2", "a1_unit": "m",
                                    "a1_name": "Cistern", "a1_full": "1,6", "a1_size": "5000"})
        self.assertEqual(probeboard.settings(self.stack)["tanks"][0]["vol"], "L")
        self.assertIn("and then holds (litres)", mod.setup_section(self.stack))
        row = mod.checks(self.stack, self.events(analog_a1=0.8, analog_a2=-24.9))[3]
        self.assertIn("A1 (Cistern) 0.8 m: 2,500 of 5,000 L left (50 % full)", row["text"])

    def test_water_used_from_the_tank_level(self):
        """A tank with its usage tracked: the board counts what is taken out, and the check-up page shows a day's use."""
        ma = {"range": "ma", "lo": 0, "hi": 100, "unit": "%"}
        self.installed(ain=True, built_ain=True, built_analog=[ma, ma])
        mod.save_names(self.stack, {"board": "ain", "a1_name": "Water tank", "a1_full": "80", "a1_size": "1500",
                                    "a1_usage": "1", "a2_full": "80", "a2_usage": "1"})
        tanks = probeboard.settings(self.stack)["tanks"]
        self.assertEqual((tanks[0]["usage"], tanks[1]["usage"]), (True, True))
        self.assertIn("name='a1_usage' value='1' checked", mod.setup_section(self.stack, ""))
        # only a tank with a size has a volume to count from
        self.assertEqual(probeboard.tank_sensors([ma, ma], tanks),
                         [(1, "level"), (1, "volume"), (1, "used"), (2, "level")])
        y = yaml.safe_load(probeboard.tank_yaml([ma, ma], tanks))["sensor"]
        used = [x for x in y if x["name"] == "Analog A1 used"][0]
        self.assertEqual((used["id"], used["unit_of_measurement"], used["device_class"], used["state_class"]),
                         ("analog_a1_used", "gal", "water", "total_increasing"))
        self.assertIn("id(analog_a1_volume).state", used["lambda"])
        self.assertIn("if (avg <= mark - 7.5f) { total += mark - avg; mark = avg; }", used["lambda"])   # 0.5 % of 1500
        self.assertIn("else if (avg >= mark + 7.5f) mark = avg;", used["lambda"])                       # a refill
        # turning it on makes an update due, and the built board's sensor is kept in the box's history
        self.assertIn("analog inputs changed since", mod.setup_section(self.stack, ""))
        d = probeboard.settings(self.stack)
        d["built_tanks"] = d["tanks"]
        probeboard.save(self.stack, d)
        self.assertIn("sensor.boiler_probes_analog_a1_used", probeboard.ha_entities(self.stack))
        asked = []
        got = probeboard.water_used(self.stack, query=lambda q: asked.append(q) or 41.6)
        self.assertEqual(got, {1: 41.6})
        self.assertEqual(asked, ['increase(ha_state{entity_id="sensor.boiler_probes_analog_a1_used"}[24h])'])
        self.assertEqual(probeboard.water_used(self.stack, query=lambda q: None), {})       # nothing recorded yet
        rows = probeboard.analog_readings(self.stack, {("sensor", "analog_a1"): 62.0, ("sensor", "analog_a2"): -25.0})
        text = mod._analog_checks(rows, "/x", {1: 41.6})[0]["text"]
        self.assertIn("1,162 of 1,500 gal left (78 % full), 42 gal used in the last 24 hours.", text)

    def test_tank_sensors_for_home_assistant(self):
        """A tank's level and volume are worked out on the board, so Home Assistant gets them and the box keeps them."""
        ma = {"range": "ma", "lo": 0.0, "hi": 100.0, "unit": "%"}
        tanks = [{"name": "Water tank", "full": 80, "size": 1500, "vol": "gal"}, {"full": 8}]
        self.assertEqual(probeboard.tank_sensors([ma, {"range": "10v"}], tanks), [(1, "level"), (1, "volume"), (2, "level")])
        self.assertEqual(probeboard.tank_yaml([ma, ma], []), "")
        wd = probeboard.write_build_files(self.stack, list(probeboard.NAMES), ain=True, analog=[ma, {"range": "10v"}],
                                          tanks=tanks)
        box = yaml.safe_load(open(os.path.join(wd, "box.yaml")).read().replace("!include", "include"))
        level, volume, level2 = box["sensor"]
        self.assertEqual((level["name"], level["id"], level["unit_of_measurement"]), ("Analog A1 level", "analog_a1_level", "%"))
        self.assertIn("id(analog_a1).state", level["lambda"])
        self.assertIn("(v - 0.0f) / (80.0f - 0.0f) * 100.0f", level["lambda"])
        self.assertIn("< -0.05f) return NAN;", level["lambda"])                 # an open 4-20 mA loop: no value
        self.assertNotIn("-0.05f", level2["lambda"])                            # a voltage input has no such floor
        self.assertEqual((volume["name"], volume["unit_of_measurement"], volume["device_class"]),
                         ("Analog A1 volume", "gal", "volume_storage"))
        self.assertIn("p * 1500.0f / 100.0f", volume["lambda"])
        # the readings they are made from have those ids in the package
        ain = yaml.safe_load(open(os.path.join(wd, probeboard.AIN_YAML)))
        self.assertEqual([x["id"] for x in ain["sensor"]], ["analog_a1", "analog_a2"])
        # a standard board gets none of it
        wd = probeboard.write_build_files(self.stack, list(probeboard.NAMES), analog=[ma, ma], tanks=tanks)
        self.assertNotIn("sensor:", open(os.path.join(wd, "box.yaml")).read())

        # the box's history: what the board was built with, once it is installed
        self.assertEqual(probeboard.ha_entities(self.stack), [])
        self.installed(ain=True, built_ain=True, built_analog=[ma, ma], built_tanks=tanks[:1], tanks=tanks[:1])
        self.assertEqual(probeboard.ha_entities(self.stack),
                         ["sensor.boiler_probes_analog_a1", "sensor.boiler_probes_analog_a2",
                          "sensor.boiler_probes_analog_a1_level", "sensor.boiler_probes_analog_a1_volume"])
        self.assertEqual(mod.MODULE.ha_entities, probeboard.ha_entities)
        # a changed tank makes an update due (Home Assistant's values come from the board); a new label doesn't
        self.assertNotIn("changed since", mod.setup_section(self.stack))
        mod.save_names(self.stack, {"board": "ain", "a1_name": "Cistern", "a1_full": "80", "a1_size": "1500"})
        self.assertNotIn("changed since", mod.setup_section(self.stack))
        mod.save_names(self.stack, {"board": "ain", "a1_name": "Cistern", "a1_full": "80", "a1_size": "2000"})
        self.assertIn("changed since", mod.setup_section(self.stack))

    def test_events(self):
        got = probeboard.live(self.events())
        self.assertEqual(got[("sensor", "floor_supply")], 41.25)
        self.assertIsNone(got[("sensor", "probe_p8")])                       # a port with no probe
        self.assertEqual(got[("sensor", "floor_pump_current")], 0.0)         # the newer id form, found by name
        self.assertIs(got[("binary_sensor", "call_for_heat")], True)
        self.assertNotIn(("log", ""), got)
        with self.assertRaises(OSError):
            probeboard.live(lambda: ["event: ping", "data: {}"])            # answered, but no readings

    def test_fetch_events_from_a_stream_that_stays_open(self):
        """The board keeps the connection open after its readings: fetch_events stops when it goes quiet."""
        import http.server
        import threading
        lines = self.events()()
        release = threading.Event()

        class Board(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200 if self.path == "/events" else 404)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(("\r\n".join(lines) + "\r\n").encode())
                self.wfile.flush()
                release.wait(10)                                             # ...and says nothing more

            def log_message(self, *a):
                pass
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Board)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            t0 = time.time()
            got = probeboard.parse_events(probeboard.fetch_events("127.0.0.1", srv.server_address[1]))
            self.assertLess(time.time() - t0, probeboard.EVENTS_WAIT + 1)
            self.assertEqual(got[("sensor", "hot_water_outlet")], 48.0)
            self.assertIs(got[("binary_sensor", "call_for_heat")], True)
        finally:
            release.set()
            srv.shutdown()
            srv.server_close()
        with self.assertRaises(OSError):
            probeboard.fetch_events("127.0.0.1", srv.server_address[1])     # nothing listening any more

    def test_checks(self):
        self.assertEqual([c["state"] for c in mod.checks(self.stack)], ["off"])            # not installed: optional
        self.installed()

        def down():
            raise OSError("Name or service not known")
        c = mod.checks(self.stack, down)
        self.assertEqual((len(c), c[0]["state"]), (1, "bad"))
        self.assertIn("boiler-probes.local", c[0]["text"])
        self.assertEqual(probeboard.seen(self.stack), [])
        board, ports, inputs = mod.checks(self.stack, self.events())
        self.assertEqual((board["state"], ports["state"], inputs["state"]), ("ok", "ok", "ok"))
        self.assertIn("4 of 8 ports", board["text"])
        self.assertIn("P1 Floor supply 106.2 °F", ports["text"])              # the site's units (US by default)
        self.assertIn("No probe on P4, P6, P7, P8.", ports["text"])
        self.assertIn("CT1 (boiler pump) 0.42 A; CT2 (floor pump) 0.00 A; call for heat on", inputs["text"])
        self.assertEqual(probeboard.seen(self.stack), [1, 2, 3, 5])
        # P3's plug is pulled: it had a probe, so that is a fault; P4 never had one and still isn't
        _, ports, _ = mod.checks(self.stack, self.events(boiler_supply=None))
        self.assertEqual(ports["state"], "bad")
        self.assertIn("No probe answers on P3 (Boiler supply)", ports["text"])
        self.assertNotIn("P4", ports["text"])
        self.assertEqual(probeboard.seen(self.stack), [1, 2, 3, 5])           # still remembered
        # taken out on purpose: forgotten, and the page says so
        self.assertIn("P1, P2, P3, P5", mod.setup_section(self.stack))
        mod.forget(self.stack, {})
        _, ports, _ = mod.checks(self.stack, self.events(boiler_supply=None))
        self.assertEqual(ports["state"], "ok")
        self.assertIn("No probe on P3, P4", ports["text"])
        # nothing plugged in yet
        mod.forget(self.stack, {})
        empty = {k: None for k in ("floor_supply", "floor_return", "boiler_supply", "hot_water_outlet")}
        self.assertEqual(mod.checks(self.stack, self.events(**empty))[1]["state"], "warn")

    def test_ports_follow_the_built_names_and_metric(self):
        self.installed()
        d = probeboard.settings(self.stack)
        d.update(built_names=["Kitchen loop"] + probeboard.NAMES[1:], names=["Renamed since"] + probeboard.NAMES[1:])
        probeboard.save(self.stack, d)
        json.dump({"units": "metric"}, open(os.path.join(self.stack, "state", "site.json"), "w"))
        lines = self.events()() + ["event: state", 'data: {"id":"sensor-kitchen_loop","value":21.5,"state":"21.5 °C"}']
        ports = mod.checks(self.stack, lambda: lines)[1]
        self.assertIn("P1 Kitchen loop 21.5 °C", ports["text"])              # the name the firmware has, not the new one

    def test_the_collector_remembers_ports(self):
        probeboard.remember(self.stack, self.events())                        # not installed: nothing
        self.assertEqual(probeboard.seen(self.stack), [])
        self.installed()

        def down():
            raise OSError("no route")
        probeboard.remember(self.stack, down)                                 # offline: nothing, and no error
        probeboard.remember(self.stack, self.events())
        self.assertEqual(probeboard.seen(self.stack), [1, 2, 3, 5])
        self.assertIn(300, mod.MODULE.every)


if __name__ == "__main__":
    unittest.main()

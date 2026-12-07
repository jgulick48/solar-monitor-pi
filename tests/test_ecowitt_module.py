"""Tests for the ecowitt module (setup/modules/ecowitt): the gateway it reads, the daemon's config file, the setup form,
starting and stopping the container, and its service in stack/compose.yaml.
Run: python3 -m unittest discover -s tests -v"""
import json
import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup"))
os.environ.setdefault("SOLAR_COMPOSE", "true")
import modules  # noqa: E402
import radios  # noqa: E402
import solar_setup as ss  # noqa: E402
from modules import FieldError  # noqa: E402
from modules import ecowitt as mod  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
STATION = {"source": "station", "station": {"type": "ecowitt", "host": "192.168.1.201", "name": "ecowitt"}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.stack = self.tmp.name
        os.makedirs(os.path.join(self.stack, "state"))
        with open(os.path.join(self.stack, "state", "secrets.json"), "w") as f:
            json.dump({"mqtt_homeassistant": "pw"}, f)
        self.calls = []
        self.old = radios.start, radios.stop
        radios.start = lambda stack, service, before=None: (before and before(stack), self.calls.append(service))
        radios.stop = lambda stack, service: self.calls.append("-" + service)

    def tearDown(self):
        radios.start, radios.stop = self.old
        modules._ALL = None
        self.tmp.cleanup()

    def weather(self, d):
        with open(os.path.join(self.stack, "state", "weather.json"), "w") as f:
            json.dump(d, f)

    def set_host(self, host):
        modules.save(self.stack, "ecowitt", {"host": host})


class Gateway(Base):
    def test_own_host_first(self):
        self.weather(STATION)
        self.set_host(" 10.0.0.9 ")
        self.assertEqual(mod.gateway(self.stack), "10.0.0.9")

    def test_falls_back_to_the_weather_station(self):
        self.weather(STATION)
        self.assertEqual(mod.gateway(self.stack), "192.168.1.201")

    def test_none_without_either(self):
        self.assertIsNone(mod.gateway(self.stack))
        self.weather({"source": "station", "station": {"type": "tempest", "host": "10.0.0.7"}})
        self.assertIsNone(mod.gateway(self.stack))


class Config(Base):
    def test_content(self):
        self.set_host("10.0.0.9")
        self.assertEqual(mod.config(self.stack), {
            "host": "10.0.0.9", "port": 80, "statsServer": "", "prometheus": {"enabled": False},
            "mqtt": {"enabled": True, "broker": "tcp://127.0.0.1:1883", "username": "homeassistant", "password": "pw",
                     "clientId": "solar-ecowitt", "deviceName": "Weather station"}})

    def test_file_is_private_and_has_no_other_output(self):
        self.weather(STATION)
        mod.write_config(self.stack)
        path = os.path.join(self.stack, "ecowitt", "config.json")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        cfg = json.load(open(path))
        self.assertEqual(cfg["host"], "192.168.1.201")
        self.assertEqual(cfg["statsServer"], "")
        self.assertFalse(cfg["prometheus"]["enabled"])
        self.assertNotIn("listenAddress", cfg["prometheus"])
        self.assertFalse(mod.write_config(self.stack))          # unchanged: not rewritten


class Form(Base):
    def test_bad_hosts(self):
        for bad in ("bad host", "-x", "1.2.3.4:80", "http://x"):
            with self.assertRaises(FieldError) as c:
                mod.form_check(self.stack, {"ec_host": bad})
            self.assertEqual(c.exception.field, "ec_host")

    def test_empty_needs_a_station(self):
        with self.assertRaises(FieldError) as c:
            mod.form_check(self.stack, {"ec_host": ""})
        self.assertIn("weather settings", str(c.exception))
        self.weather(STATION)
        mod.form_check(self.stack, {"ec_host": ""})
        mod.form_check(self.stack, {"ec_host": "gateway.local"})

    def test_save_starts_with_a_gateway(self):
        modules.set_enabled(self.stack, "ecowitt", True)
        self.calls.clear()
        self.assertTrue(mod.form_save(self.stack, {"ec_host": " 10.0.0.9 "}))
        self.assertEqual(mod.settings(self.stack)["host"], "10.0.0.9")
        self.assertEqual(self.calls, ["ecowitt"])
        self.assertEqual(json.load(open(os.path.join(self.stack, "ecowitt", "config.json")))["host"], "10.0.0.9")

    def test_save_unchanged_leaves_it_running(self):
        self.set_host("10.0.0.9")
        self.assertEqual(mod.form_save(self.stack, {"ec_host": "10.0.0.9"}), [])
        self.assertEqual(self.calls, [])

    def test_save_stops_without_a_gateway(self):
        self.set_host("10.0.0.9")
        mod.form_save(self.stack, {"ec_host": ""})
        self.assertEqual(self.calls, ["-ecowitt"])

    def test_start_needs_a_gateway(self):
        mod.start(self.stack)
        self.assertEqual(self.calls, [])
        self.weather(STATION)
        mod.start(self.stack)
        self.assertEqual(self.calls, ["ecowitt"])
        mod.stop(self.stack)
        self.assertEqual(self.calls, ["ecowitt", "-ecowitt"])

    def test_section_and_card(self):
        old = radios.reachable, radios.running
        radios.reachable, radios.running = lambda host, port: True, lambda stack, service: False
        try:
            self.assertIn("No gateway yet", mod.form_section(self.stack))
            self.assertIn("no gateway yet", mod.card(self.stack))
            self.weather(STATION)
            sec = mod.form_section(self.stack)
            self.assertIn("192.168.1.201", sec)
            self.assertIn("answers", sec)
            self.assertIn("not running", sec)
            self.assertIn("Weather station", sec)
            self.assertIn("192.168.1.201", mod.card(self.stack))
        finally:
            radios.reachable, radios.running = old


class Wiring(Base):
    def test_listed_with_its_profile(self):
        self.assertIn("ecowitt", [m.id for m in modules.all_modules()])
        self.assertFalse(modules.get("ecowitt").default_enabled)
        self.assertEqual(modules.get("ecowitt").compose_profiles(self.stack), ["ecowitt"])
        self.assertNotIn("ecowitt", modules.compose_profiles(self.stack))
        modules.set_enabled(self.stack, "ecowitt", True)
        self.assertIn("ecowitt", modules.compose_profiles(self.stack))

    def test_compose_service(self):
        import yaml
        with open(os.path.join(ROOT, "stack", "compose.yaml")) as f:
            svc = yaml.safe_load(f)["services"]["ecowitt"]
        self.assertEqual(svc["image"], "jgulick48/ecowitt-statsd:2026.11.15-2139")
        self.assertEqual(svc["profiles"], ["ecowitt"])
        self.assertEqual(svc["network_mode"], "host")
        self.assertEqual(svc["restart"], "unless-stopped")
        self.assertEqual(svc["volumes"], ["./ecowitt:/var/lib/ecowitt-statsd:ro"])
        self.assertNotIn("ports", svc)


if __name__ == "__main__":
    unittest.main()

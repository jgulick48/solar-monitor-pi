#!/usr/bin/env python3
"""The boiler probe board from the setup page: the Waveshare ESP32-P4-ETH on the carrier board (esphome/carrier/),
running esphome/boiler-probes.yaml.

  * The box builds the firmware itself, with ESPHome's own container (IMAGE, pulled the first time: about 1.5 GB,
    plus the ESP32 toolchain it downloads on its first build), from a copy of boiler-probes.yaml and a small wrapper
    with this box's port names (state/esphome/box.yaml) and its own secrets: the API encryption key and the
    over-the-network update password (state/secrets.json: probeboard_api_key, probeboard_ota_password).
  * Over USB: the first install, with the ESP32 plugged into one of the Pi's USB ports and its PoE unplugged (the
    board isn't isolated: USB from the Pi or PoE, not both).
  * Over the network: every later update, to boiler-probes.local (the board's own name on the LAN).
  * Home Assistant: after the first install the box adds the board to its Home Assistant (an ESPHome config entry
    with the key, written while Home Assistant is stopped, as the MQTT one is when the box is set up). Home
    Assistant ties it to the board's MAC address the first time it connects.

One job runs at a time, in the background; state/probeboard-job.json has its progress for the setup page.

The check-up page reads the board itself, not Home Assistant: live() takes what the board's own web page streams
(http://boiler-probes.local/events) and ports() says, per port, whether a probe answers and what it reads. The ports
that have had a probe are remembered (state/probeboard-seen.json), so one that goes missing shows as a fault and an
unused port doesn't.
"""
import base64
import datetime
import glob
import http.client
import json
import math
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time

import solar_setup as ss

IMAGE = "ghcr.io/esphome/esphome:2026.11.0"
DEVICE = "boiler-probes"                    # substitutions.name in boiler-probes.yaml
HOST = DEVICE + ".local"
PORT = 6053
NAMES = ["Floor supply", "Floor return", "Boiler supply", "Boiler return", "Hot water outlet", "Slab near boiler",
         "Slab far", "Probe P8"]            # boiler-probes.yaml's defaults, P1-P8
NAME_MAX = 24
DEFAULTS = {"names": list(NAMES), "built_names": [], "installed": 0, "ha_added": False,
            "old_chip": False,             # an ESP32-P4 before revision 3 needs its own build (boiler-probes.yaml)
            "ain": False, "built_ain": False,   # the carrier's "-ain" board: analog inputs A1 and A2 (BOARDS)
            "analog": [], "built_analog": [],   # A1's and A2's ranges (clean_analog)
            "tanks": [], "built_tanks": []}     # what A1 and A2 measure: a tank's level and volume (clean_tanks)
AIN_YAML = "boiler-probes-ain.yaml"         # the analog inputs' package, beside boiler-probes.yaml
# which carrier board: the firmware differs only by the analog inputs (through-hole or SMD, the terminal pitch and
# the box or DIN shape all run the same build)
BOARDS = (("", "Standard: 8 probe ports, HEAT, CT1 and CT2"),
          ("ain", "With analog inputs (the \"-ain\" boards: A1 and A2 as well)"))
ROOT = "/"                                  # tests point this at a fake root (for /dev)
DOCKER = ["docker"]
_lock = threading.Lock()


def settings(stack):
    import modules
    return {**DEFAULTS, **modules.settings(stack, "probeboard")}


def save(stack, d):
    import modules
    modules.save(stack, "probeboard", d)


def clean_name(s, default):
    """A port name for Home Assistant and the OLED: printable, no quotes or backslashes (it goes into YAML and C++),
    at most NAME_MAX characters; empty means the default."""
    s = "".join(c for c in (s or "") if c.isprintable() and c not in "\"'\\$`{}").strip()
    return s[:NAME_MAX].strip() or default


def api_key(stack):
    return ss.secret(stack, "probeboard_api_key", lambda: base64.b64encode(os.urandom(32)).decode())


def ota_password(stack):
    return ss.secret(stack, "probeboard_ota_password", lambda: secrets.token_hex(16))


# An analog input's range, by the board's range jumper (J20 for A1, J21 for A2): its name on the setup page, the volts
# at the ADS1115 for the sensor's lowest and highest signal, and what the reading shows for them unless set otherwise.
RANGES = {"ma": ("4-20 mA (jumper cap on \"mA\")", 0.6, 3.0, 0.0, 100.0, "%"),
          "10v": ("0-10 V (jumper cap on \"10V\")", 0.0, 10 * 2.2 / 6.9, 0.0, 10.0, "V"),
          "3v3": ("0-3.3 V (no jumper cap)", 0.0, 3.3, 0.0, 3.3, "V")}
UNIT_MAX = 8


def _number(v):
    """A finite number from a form field or the settings, or None (empty, or not a number)."""
    try:
        x = float(str(v).strip().replace(",", "."))
    except ValueError:
        return None
    return x if math.isfinite(x) and abs(x) < 1e9 else None


def clean_analog(items):
    """A1's and A2's settings from the form or the settings file, made whole: [{"range", "lo", "hi", "unit"}, ...].
    lo and hi are what the reading shows at the sensor's lowest and highest signal (a 4-20 mA level sensor: 0 and
    100 %; a 0-6 bar one: 0 and 6 bar); None or equal ends, or no unit, mean the range's own."""
    out = []
    for i in range(2):
        it = items[i] if i < len(items) and isinstance(items[i], dict) else {}
        rng = it.get("range") if it.get("range") in RANGES else "ma"
        lo, hi = _number(it.get("lo")), _number(it.get("hi"))
        if lo is None or hi is None or lo == hi:
            lo, hi = RANGES[rng][3], RANGES[rng][4]
        unit = "".join(c for c in str(it.get("unit") or "") if c.isprintable() and c not in "\"'\\$`{}#:").strip()
        out.append({"range": rng, "lo": lo, "hi": hi, "unit": unit[:UNIT_MAX].strip() or RANGES[rng][5]})
    return out


def clean_tanks(items, vol_unit="gal"):
    """What A1 and A2 measure, for the check-up page: [{"name", "full", "size", "vol", "usage"}, ...]. name is a label
    ("Water tank"); full is the reading (in the input's own unit) when the tank is full and size is what the tank then
    holds, in vol ("gal" or "L", the site's units when it was saved). None for full or size: no volume is worked out.
    usage: count what is taken out of the tank as well (tank_yaml's "used" sensor)."""
    out = []
    for i in range(2):
        it = items[i] if i < len(items) and isinstance(items[i], dict) else {}
        full, size = _number(it.get("full")), _number(it.get("size"))
        vol = it.get("vol") if it.get("vol") in ("gal", "L") else vol_unit
        out.append({"name": clean_name(it.get("name"), ""), "full": full,
                    "size": size if size is not None and size > 0 else None, "vol": vol,
                    "usage": bool(it.get("usage"))})
    return out


def analog_readings(stack, readings):
    """[{"port": "A1", "name", "value", "unit", "low": no loop current, "used": it has a name or a "full" reading,
    "pct": % full, "left", "size", "vol"}] from
    live()'s readings, for a board built with the analog inputs ([] otherwise). value is None when the ADS1115
    gives nothing. With a "full" reading set, pct is how full the tank is (0 to 100, from the scale's low end to
    "full"); with its size as well, left is what it holds now."""
    d = settings(stack)
    if not d.get("built_ain"):
        return []
    analog = clean_analog(d.get("built_analog") or [])
    out = []
    for i, (a, t) in enumerate(zip(analog, clean_tanks(d.get("tanks") or [])), 1):
        v = readings.get(("sensor", f"analog_a{i}"))
        r = {"port": f"A{i}", "name": t["name"], "value": v, "unit": a["unit"], "low": False, "pct": None,
             "left": None, "size": t["size"], "vol": t["vol"], "used": bool(t["name"] or t["full"] is not None)}
        if v is not None:
            # a 4-20 mA sensor never gives less than 4 mA: well under the scale's low end, the loop is open
            r["low"] = a["range"] == "ma" and (v - a["lo"]) / (a["hi"] - a["lo"]) < -0.05
            if t["full"] is not None and t["full"] != a["lo"] and not r["low"]:
                r["pct"] = max(0.0, min(100.0, (v - a["lo"]) / (t["full"] - a["lo"]) * 100))
                if t["size"] is not None:
                    r["left"] = t["size"] * r["pct"] / 100
        out.append(r)
    return out


def tank_sensors(analog, tanks):
    """[(input 1 or 2, "level", "volume" or "used")]: the tank sensors the firmware gets for these settings. An input
    with a "full" reading gets a level (% full); with the tank's size as well, a volume; and with its usage tracked,
    a count of what has been taken out."""
    out = []
    for i, (a, t) in enumerate(zip(clean_analog(list(analog)), clean_tanks(list(tanks))), 1):
        if t["full"] is not None and t["full"] != a["lo"]:
            out.append((i, "level"))
            if t["size"] is not None:
                out.append((i, "volume"))
                if t["usage"]:
                    out.append((i, "used"))
    return out


USED_STEP = 0.005       # of the tank's size: a change in the smoothed volume smaller than this is the sensor's noise
USED_SMOOTH = 0.1       # how much of each new reading (every 10 s) goes into the smoothed volume


def tank_yaml(analog, tanks):
    """The tank sensors as ESPHome YAML (a "sensor:" list for box.yaml; "" for none): "Analog A1 level", how full
    the tank is in %, and "Analog A1 volume", what it holds now. Worked out on the board from the input's reading
    (boiler-probes-ain.yaml's analog_a1 / analog_a2), as analog_readings() does for the check-up page: from the
    scale's low end to the "full" reading, never under 0 or over 100 %, and no value while a 4-20 mA loop is open.

    "Analog A1 used" counts what is taken out of the tank, for Home Assistant's water use (a total that only goes up;
    it starts again from 0 when the board restarts, which Home Assistant and the box's history both allow for). The
    volume is smoothed first; each time it has dropped by USED_STEP of the tank the drop is added, and a rise of
    that much (the tank being filled) only moves the mark it is measured from."""
    analog, tanks = clean_analog(list(analog)), clean_tanks(list(tanks))
    f = lambda x: f"{float(x)!r}f"      # noqa: E731  a C++ float literal
    out = ""
    for i, kind in tank_sensors(analog, tanks):
        a, t = analog[i - 1], tanks[i - 1]
        if kind == "level":
            open_loop = (f"      if ((v - {f(a['lo'])}) / ({f(a['hi'])} - {f(a['lo'])}) < -0.05f) return NAN;\n"
                         if a["range"] == "ma" else "")
            out += (f"  - platform: template\n    name: Analog A{i} level\n    id: analog_a{i}_level\n"
                    "    unit_of_measurement: \"%\"\n    state_class: measurement\n    accuracy_decimals: 0\n"
                    "    update_interval: 10s\n    lambda: |-\n"
                    f"      float v = id(analog_a{i}).state;\n      if (isnan(v)) return NAN;\n{open_loop}"
                    f"      float p = (v - {f(a['lo'])}) / ({f(t['full'])} - {f(a['lo'])}) * 100.0f;\n"
                    "      return p < 0.0f ? 0.0f : (p > 100.0f ? 100.0f : p);\n")
        elif kind == "used":
            step = max(float(t["size"]) * USED_STEP, 0.01)
            out += (f"  - platform: template\n    name: Analog A{i} used\n    id: analog_a{i}_used\n"
                    f"    unit_of_measurement: \"{t['vol']}\"\n    device_class: water\n"
                    "    state_class: total_increasing\n    accuracy_decimals: 1\n    update_interval: 10s\n"
                    "    lambda: |-\n"
                    "      static float avg = NAN, mark = NAN, total = 0.0f;\n"
                    f"      float v = id(analog_a{i}_volume).state;\n      if (isnan(v)) return total;\n"
                    f"      avg = isnan(avg) ? v : avg + {f(USED_SMOOTH)} * (v - avg);\n"
                    "      if (isnan(mark)) mark = avg;\n"
                    f"      if (avg <= mark - {f(step)}) {{ total += mark - avg; mark = avg; }}\n"
                    f"      else if (avg >= mark + {f(step)}) mark = avg;\n"
                    "      return total;\n")
        else:
            out += (f"  - platform: template\n    name: Analog A{i} volume\n    id: analog_a{i}_volume\n"
                    f"    unit_of_measurement: \"{t['vol']}\"\n    device_class: volume_storage\n"
                    "    state_class: measurement\n    accuracy_decimals: 0\n    update_interval: 10s\n    lambda: |-\n"
                    f"      float p = id(analog_a{i}_level).state;\n      if (isnan(p)) return NAN;\n"
                    f"      return p * {f(t['size'])} / 100.0f;\n")
    return "sensor:\n" + out if out else ""


def ha_entities(stack):
    """The analog inputs' Home Assistant entities, as the board was last built: the two readings and each tank's
    level, volume and water used. The box keeps these in its history (hastates: VictoriaMetrics' ha_state)."""
    d = settings(stack)
    if not (d["installed"] and d.get("built_ain")):
        return []
    eid = "sensor." + _norm(DEVICE) + "_analog_a"
    return ([f"{eid}{i}" for i in (1, 2)]
            + [f"{eid}{i}_{kind}" for i, kind in tank_sensors(d.get("built_analog") or [], d.get("built_tanks") or [])])


def water_used(stack, hours=24, query=None):
    """{input 1 or 2: what was taken out of its tank in the last hours, in the tank's unit} from the box's history,
    for the tanks the board was built to count (tank_sensors' "used"). An input is left out while the history has
    nothing for it yet."""
    d = settings(stack)
    if not (d["installed"] and d.get("built_ain")):
        return {}
    if query is None:
        import display
        query = display.vm_instant
    out = {}
    for i, kind in tank_sensors(d.get("built_analog") or [], d.get("built_tanks") or []):
        if kind == "used":
            v = query(f'increase(ha_state{{entity_id="sensor.{_norm(DEVICE)}_analog_a{i}_used"}}[{int(hours)}h])')
            if v is not None and v >= 0:
                out[i] = v
    return out


def analog_subs(analog):
    """The analog package's substitutions (boiler-probes-ain.yaml) for clean_analog()'s settings."""
    subs = {}
    for i, a in enumerate(clean_analog(analog), 1):
        _, v0, v1 = RANGES[a["range"]][:3]
        subs.update({f"a{i}_v0": f"{v0:.6g}", f"a{i}_v1": f"{v1:.6g}", f"a{i}_lo": f"{a['lo']:.6g}",
                     f"a{i}_hi": f"{a['hi']:.6g}", f"a{i}_unit": a["unit"],
                     f"a{i}_class": "voltage" if a["unit"] == "V" else ""})
    return subs


# --------------------------------------------------------------------------
# The build files
# --------------------------------------------------------------------------
def source_yaml():
    """boiler-probes.yaml: in the box's source tree (/opt/solar-monitor/src/esphome) or this repository's."""
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (os.path.join(here, "..", "src", "esphome"), os.path.join(here, "..", "esphome")):
        p = os.path.join(d, "boiler-probes.yaml")
        if os.path.exists(p):
            return os.path.abspath(p)
    raise FileNotFoundError("boiler-probes.yaml not found")


def workdir(stack):
    return os.path.join(stack, "state", "esphome")


def write_build_files(stack, names, old_chip=False, ain=False, analog=(), tanks=()):
    """state/esphome/: boiler-probes.yaml and the analog inputs' package (copied), secrets.yaml (this box's) and
    box.yaml (the port names, and the analog package with its inputs' ranges for an "-ain" board)."""
    wd = workdir(stack)
    os.makedirs(wd, mode=0o700, exist_ok=True)
    src = source_yaml()
    shutil.copyfile(src, os.path.join(wd, "boiler-probes.yaml"))
    if ain:
        shutil.copyfile(os.path.join(os.path.dirname(src), AIN_YAML), os.path.join(wd, AIN_YAML))
    ss.write_if_changed(os.path.join(wd, "secrets.yaml"),
                        f"api_encryption_key: {json.dumps(api_key(stack))}\nota_password: {json.dumps(ota_password(stack))}\n", 0o600)
    subs = "".join(f"  p{i}_name: {json.dumps(n)}\n" for i, n in enumerate(names, 1))
    subs += f"  old_chip: \"{'true' if old_chip else 'false'}\"\n"
    if ain:
        subs += "".join(f"  {k}: {json.dumps(v)}\n" for k, v in analog_subs(list(analog)).items())
    ss.write_if_changed(os.path.join(wd, "box.yaml"),
                        "# Written by the solar monitor (the probe board's port names); edits are overwritten.\n"
                        f"substitutions:\n{subs}\npackages:\n  board: !include boiler-probes.yaml\n"
                        + (f"  ain: !include {AIN_YAML}\n\n{tank_yaml(analog, tanks)}" if ain else ""), 0o600)
    return wd


# --------------------------------------------------------------------------
# The ESP32 on USB
# --------------------------------------------------------------------------
USB_IDS = ("espressif", "303a",     # an ESP32's own USB port
           "1a86")                  # a WCH USB-serial chip: the ESP32-P4-ETH's USB-C goes through a CH343, which names
#                                     itself "1a86 USB Single Serial" and not the board (seen on the first board)


def usb_boards():
    """ESP32s plugged into the Pi's USB: /dev/serial/by-id names from Espressif or from the board's USB-serial chip
    (USB_IDS), resolved to /dev/ttyACM* paths. The box uses no other USB serial devices (its radios are on the
    network), so a WCH adapter here is taken to be the board."""
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "dev", "serial", "by-id", "*"))):
        n = os.path.basename(p).lower()
        if any(x in n for x in USB_IDS) and os.path.realpath(p) not in out:
            out.append(os.path.realpath(p))
    return out


# --------------------------------------------------------------------------
# Jobs
# --------------------------------------------------------------------------
def job_path(stack):
    return os.path.join(stack, "state", "probeboard-job.json")


def job(stack):
    """The last job's progress. One still marked running but with no job in this process was cut short (the web
    service restarted): reported as failed, so it can be started again."""
    j = ss.load_json(job_path(stack), {})
    if j.get("status") == "running" and not _lock.locked():
        j.update(status="error", message="Interrupted (the box's web service restarted): start it again.")
    return j


def _job(stack, **kw):
    d = {**ss.load_json(job_path(stack), {}), **kw}
    ss.write_if_changed(job_path(stack), json.dumps(d) + "\n", 0o644)
    return d


def running(stack):
    return job(stack).get("status") == "running" and _lock.locked()


def start(stack, kind):
    """Start a job in the background: "usb" (install over USB) or "network" (update over the network). Returns a
    message for the page."""
    if not _lock.acquire(blocking=False):
        return "Not started: the probe board is already being built or installed."
    if kind == "usb" and not usb_boards():
        _lock.release()
        return "Not started: no ESP32 found on the box's USB ports. Plug it in (with its PoE unplugged) and try again."

    def run():
        try:
            run_job(stack, kind)
        finally:
            _lock.release()
    threading.Thread(target=run, daemon=True).start()
    return ("Building the firmware and installing it over USB" if kind == "usb" else
            "Building the firmware and sending it to the board over the network") + ": progress below."


def _run_logged(stack, cmd, log, timeout):
    """Run a command, keeping its last lines in the job's log as it goes. Returns its exit code."""
    last = t0 = time.time()
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1) as p:
        for line in p.stdout:
            log.append(line.rstrip()[-200:])
            del log[:-60]
            if time.time() - last > 2:
                _job(stack, log=log)
                last = time.time()
            if time.time() - t0 > timeout:
                p.kill()
                log.append(f"stopped after {timeout // 60} minutes")
                break
        p.wait()
    _job(stack, log=log)
    return p.returncode


def run_job(stack, kind):
    d = settings(stack)
    names = [clean_name(n, NAMES[i]) for i, n in enumerate((d["names"] + NAMES)[:8])]
    log = []
    _job(stack, kind=kind, status="running", started=int(time.time()), ended=0, step="Preparing the build", log=log,
         message="")
    try:
        ain = bool(d.get("ain"))
        analog = clean_analog(d.get("analog") or [])
        tanks = clean_tanks(d.get("tanks") or [])
        wd = write_build_files(stack, names, bool(d.get("old_chip")), ain, analog, tanks)
        if subprocess.run(DOCKER + ["image", "inspect", IMAGE], capture_output=True).returncode != 0:
            _job(stack, step="Getting ESPHome (the first time only: about 1.5 GB)")
            if _run_logged(stack, DOCKER + ["pull", IMAGE], log, 3600) != 0:
                raise RuntimeError("couldn't download ESPHome")
        cmd = DOCKER + ["run", "--rm", "--network", "host", "-v", f"{wd}:/config"]
        if kind == "usb":
            boards = usb_boards()
            if not boards:
                raise RuntimeError("the ESP32 is no longer on USB")
            cmd += ["--device", f"{boards[0]}:{boards[0]}"]
            target = boards[0]
        else:
            target = HOST
        _job(stack, step="Building the firmware and installing it (the first build downloads the ESP32 toolchain "
                         "and takes a while; later ones a few minutes)")
        if _run_logged(stack, cmd + [IMAGE, "run", "box.yaml", "--device", target, "--no-logs"], log, 5400) != 0:
            if kind == "usb" and any("Failed to connect" in line or "No serial data received" in line for line in log):
                raise RuntimeError("the firmware was built, but the board didn't go into its download mode by itself. "
                                   "Hold BOOT, press and release RESET, then release BOOT, and install again")
            raise RuntimeError("the build or the install failed (the log above says why)")
        d = settings(stack)
        d.update(installed=int(time.time()), built_names=names, built_ain=ain, built_analog=analog, built_tanks=tanks)
        save(stack, d)
        msgs = ["installed over USB" if kind == "usb" else "updated over the network"]
        if not d["ha_added"]:
            _job(stack, step="Adding it to Home Assistant")
            msgs += add_to_ha(stack)
        import hastates
        if hastates.apply(stack):       # the analog entities the box keeps a history of changed with this build
            msgs.append("Home Assistant is restarting to send the box the analog readings")
        _job(stack, status="ok", step="Done", ended=int(time.time()), message="; ".join(msgs) + ".")
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        _job(stack, status="error", ended=int(time.time()), message=f"Failed: {e}.")


# --------------------------------------------------------------------------
# Home Assistant
# --------------------------------------------------------------------------
def entries_path(stack):
    return os.path.join(stack, "homeassistant", ".storage", "core.config_entries")


def ha_entry(stack):
    """This board's ESPHome config entry in Home Assistant, or None."""
    doc = ss.load_json(entries_path(stack), {})
    for e in (doc.get("data") or {}).get("entries", []):
        if e.get("domain") == "esphome" and (e.get("data", {}).get("device_name") == DEVICE
                                             or e.get("data", {}).get("host") in (HOST, DEVICE)):
            return e
    return None


def write_ha_entry(stack):
    """Add (or fix the key of) the board's ESPHome entry in .storage/core.config_entries. Only while Home Assistant
    is stopped: it would overwrite the file. True when changed."""
    path = entries_path(stack)
    doc = ss.load_json(path, None)
    if not doc:
        raise RuntimeError("Home Assistant isn't set up yet")
    entries = doc.setdefault("data", {}).setdefault("entries", [])
    key = api_key(stack)
    for e in entries:
        if e.get("domain") == "esphome" and (e.get("data", {}).get("device_name") == DEVICE
                                             or e.get("data", {}).get("host") in (HOST, DEVICE)):
            if e["data"].get("noise_psk") == key:
                return False
            e["data"]["noise_psk"] = key
            break
    else:
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        entries.append({
            "created_at": now, "modified_at": now, "domain": "esphome", "entry_id": secrets.token_hex(16),
            "data": {"host": HOST, "port": PORT, "password": "", "noise_psk": key, "device_name": DEVICE},
            "options": {}, "disabled_by": None, "discovery_keys": {}, "pref_disable_new_entities": False,
            "pref_disable_polling": False, "source": "user", "subentries": [], "title": "Boiler probes",
            "unique_id": None,              # Home Assistant sets the board's MAC address on its first connection
            "version": 1, "minor_version": 1})
    return ss.write_if_changed(path, json.dumps(doc, indent=2) + "\n", 0o600)


def add_to_ha(stack):
    """Stop Home Assistant, add the board, start it again. Returns messages."""
    def compose(*a):
        try:
            return subprocess.run(ss.compose_cmd(stack) + list(a), capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e:
            return subprocess.CompletedProcess(a, 1, "", str(e))
    if ha_entry(stack) and ha_entry(stack)["data"].get("noise_psk") == api_key(stack):
        d = settings(stack)
        d["ha_added"] = True
        save(stack, d)
        return ["already in Home Assistant"]
    r = compose("stop", "homeassistant")
    if r.returncode != 0:
        return [f"couldn't stop Home Assistant to add the board: {r.stderr.strip()[-200:]}"]
    try:
        write_ha_entry(stack)
    finally:
        r = compose("up", "-d", "homeassistant")
    d = settings(stack)
    d["ha_added"] = True
    save(stack, d)
    return ["added to Home Assistant" if r.returncode == 0 else f"added, but Home Assistant didn't start: {r.stderr.strip()[-200:]}"]


# --------------------------------------------------------------------------
# The board's own readings, for the check-up page
# --------------------------------------------------------------------------
CLAMPS = (("CT1", "Boiler pump current"), ("CT2", "Floor pump current"))   # boiler-probes.yaml's names
HEAT_CALL = "Call for heat"
EVENTS_WAIT = 2.5       # seconds listened to at most: the board sends every reading as soon as one connects
EVENTS_QUIET = 0.8      # ...and nothing more for this long means it has sent them all


def _norm(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()).strip("_")


def fetch_events(host=HOST, port=80):
    """The lines the board's web page streams on connecting (server-sent events). Raises OSError when the board
    doesn't answer."""
    conn = http.client.HTTPConnection(host, port, timeout=3)
    lines = []
    try:
        conn.connect()
        sock = conn.sock                # kept: the connection lets go of it when the answer has no length
        conn.request("GET", "/events", headers={"Accept": "text/event-stream"})
        r = conn.getresponse()
        if r.status != 200:
            raise OSError(f"the board answered {r.status}")
        sock.settimeout(EVENTS_QUIET)
        end = time.time() + EVENTS_WAIT
        while time.time() < end:
            try:
                line = r.readline()
            except (socket.timeout, TimeoutError):
                if lines:
                    break
                continue
            if not line:
                break
            lines.append(line.decode("utf-8", "replace").rstrip("\r\n"))
        r.close()
    except http.client.HTTPException as e:
        raise OSError(str(e)) from None
    finally:
        conn.close()
    return lines


def parse_events(lines):
    """{(domain, name): value} from the stream's "state" events: value is a number, True / False, or None for a
    sensor with no reading (a port with no probe). The name is normalised ("Floor supply" -> "floor_supply"); an
    entity is found by its name when the event carries one and by its id either way, whichever form the ESPHome
    version uses ("sensor-floor_supply", "sensor/Floor supply")."""
    out = {}
    event = ""
    for line in lines:
        if line.startswith("event:"):
            event = line[6:].strip()
            continue
        if not line.startswith("data:") or event != "state":
            continue
        try:
            d = json.loads(line[5:].strip())
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        eid = str(d.get("name_id") or d.get("id") or "")
        m = re.match(r"^([a-z_]+)[-/](.+)$", eid)
        if not m:
            continue
        domain = m.group(1)
        v = d.get("value")
        if domain == "sensor":
            v = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None
        elif domain == "binary_sensor":
            v = v if isinstance(v, bool) else {"ON": True, "OFF": False}.get(str(d.get("state") or "").upper())
        else:
            continue
        for name in {_norm(m.group(2)), _norm(d.get("name"))} - {""}:
            out[(domain, name)] = v
    return out


def live(fetch=None):
    """What the board reads now ({(domain, name): value}); raises OSError when it doesn't answer or sends nothing."""
    got = parse_events((fetch or fetch_events)())
    if not got:
        raise OSError("the board sent no readings")
    return got


def seen_path(stack):
    return os.path.join(stack, "state", "probeboard-seen.json")


def seen(stack):
    """Port numbers (1-8) that have had a probe."""
    return sorted({int(p) for p in ss.load_json(seen_path(stack), {}).get("ports", []) if str(p).isdigit() and 1 <= int(p) <= 8})


def forget(stack):
    """Forget which ports have had a probe (after taking one out on purpose)."""
    ss.write_if_changed(seen_path(stack), json.dumps({"ports": []}) + "\n", 0o644)


def ports(stack, readings):
    """[{"port": 1-8, "name", "c": °C or None, "missing": had a probe before and has none now}] from live()'s
    readings, by the names the board was built with. Remembers the ports that have a probe now."""
    d = settings(stack)
    names = [clean_name(n, NAMES[i]) for i, n in enumerate(((d["built_names"] or d["names"]) + NAMES)[:8])]
    before = seen(stack)
    out = []
    for i, n in enumerate(names, 1):
        c = readings.get(("sensor", _norm(n)))
        out.append({"port": i, "name": n, "c": c, "missing": c is None and i in before})
    now = sorted(set(before) | {p["port"] for p in out if p["c"] is not None})
    if now != before:
        ss.write_if_changed(seen_path(stack), json.dumps({"ports": now}) + "\n", 0o644)
    return out


def remember(stack, fetch=None):
    """The collector, every few minutes: note which ports have a probe, so a port counts as used without anyone
    opening the check-up page. Nothing happens when the board isn't installed or doesn't answer."""
    if not settings(stack)["installed"]:
        return
    try:
        ports(stack, live(fetch))
    except OSError:
        pass

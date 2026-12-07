"""Ecowitt: every sensor of an Ecowitt weather gateway in Home Assistant (the `ecowitt` Compose service,
ecowitt-statsd). The daemon polls the gateway over HTTP every 10 seconds and publishes each reading to the box's
MQTT broker with Home Assistant MQTT discovery, as one device, "Weather station".

The gateway is the module's own address, or else the Ecowitt station chosen in the weather settings
(state/weather.json). The daemon reads ecowitt/config.json, written here before each start (mode 0600: it holds the
broker password). Its statsd output and Prometheus page are off, so with host networking it opens no port."""
import html
import json
import os

import radios
import solar_setup as ss
from modules import FieldError, Module

DEFAULTS = {"host": ""}
PORT = 80
DEVICE = "Weather station"


def settings(stack):
    import modules
    return modules.settings(stack, "ecowitt")


def _dir(stack):
    return os.path.join(stack, "ecowitt")


def _station_host(stack):
    """The address of the Ecowitt station chosen in the weather settings, or ''."""
    st = ss.load_json(f"{stack}/state/weather.json", {}).get("station") or {}
    return str(st.get("host") or "").strip() if st.get("type") == "ecowitt" else ""


def gateway(stack):
    """The gateway's address: the module's own, else the Ecowitt station of the weather settings, else None."""
    return str(settings(stack).get("host") or "").strip() or _station_host(stack) or None


def config(stack):
    """What ecowitt-statsd reads: MQTT with discovery on, statsd and Prometheus off. The topic and discovery
    prefixes stay at its defaults (ecowitt/..., homeassistant/...)."""
    sec = ss.load_json(f"{stack}/state/secrets.json", {})
    return {"host": gateway(stack), "port": PORT, "statsServer": "", "prometheus": {"enabled": False},
            "mqtt": {"enabled": True, "broker": "tcp://127.0.0.1:1883", "username": "homeassistant",
                     "password": sec.get("mqtt_homeassistant", ""), "clientId": "solar-ecowitt", "deviceName": DEVICE}}


def write_config(stack):
    os.makedirs(_dir(stack), exist_ok=True)
    return ss.write_if_changed(os.path.join(_dir(stack), "config.json"), json.dumps(config(stack), indent=2) + "\n", 0o600)


def start(stack):
    if gateway(stack):
        radios.start(stack, "ecowitt", before=write_config)


def stop(stack):
    radios.stop(stack, "ecowitt")


def form_section(stack):
    s = settings(stack)
    e = html.escape
    host = gateway(stack)
    if host:
        ok = radios.reachable(host, PORT)
        status = (f"<small>Gateway at {e(host)}: "
                  f"{'answers' if ok else '<b>does not answer</b> (check its address and that it is on the network)'}; "
                  f"the sensor service is {'running' if radios.running(stack, 'ecowitt') else '<b>not running</b>'}.</small>")
    else:
        status = "<small>No gateway yet: enter its address, or pick an Ecowitt station in the weather settings.</small>"
    return f"""<fieldset id="ecowitt"><legend>Ecowitt</legend>
<small>Every sensor of an Ecowitt gateway or console (temperature, humidity, wind, rain, solar, soil, lightning) in Home
Assistant, read over your network. They appear by themselves under the device &ldquo;{DEVICE}&rdquo;.</small>
<label>Gateway address <input name="ec_host" value="{e(s.get('host', ''))}" placeholder="the Ecowitt station in the weather settings"></label>
<small>Leave empty to use the Ecowitt station chosen in the weather settings.</small>
{status}
</fieldset>"""


def _host(form):
    return radios.check_address(form.get("ec_host"), PORT)[0] if form.get("ec_host", "").strip() else ""


def form_check(stack, form):
    try:
        host = _host(form)
    except ValueError:
        raise FieldError("ec_host", "the gateway's IP address or name, as its own web page or your router shows it") from None
    if not host and not _station_host(stack):
        raise FieldError("ec_host", "the gateway's address, or pick an Ecowitt station in the weather settings")


def form_save(stack, form):
    import modules
    cur = settings(stack)
    new = {"host": _host(form)}
    modules.save(stack, "ecowitt", new)
    if new["host"] != cur.get("host"):
        if gateway(stack):
            start(stack)
            return ["Ecowitt sensor service restarted with the gateway's address"]
        stop(stack)
    return []


def card(stack):
    host = gateway(stack)
    if not host:
        return "<div class='card'><b>Ecowitt</b>: no gateway yet. <a href='/setup#ecowitt'>settings</a></div>"
    return (f"<div class='card'><b>Ecowitt</b>: the gateway at {html.escape(host)} is in Home Assistant as "
            f"&ldquo;{DEVICE}&rdquo;. <a href='/setup#ecowitt'>settings</a></div>")


MODULE = Module(
    id="ecowitt",
    title="Ecowitt",
    description="every sensor of an Ecowitt weather gateway in Home Assistant",
    order=41,
    default_enabled=False,
    defaults=DEFAULTS,
    on_enable=start,
    on_disable=stop,
    form_section=form_section,
    form_check=form_check,
    form_save=form_save,
    card=card,
    compose_profiles=lambda stack: ["ecowitt"],
)

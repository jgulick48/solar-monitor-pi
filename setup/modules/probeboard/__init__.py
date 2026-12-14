"""The boiler probe board on the setup page: name its eight ports, install its firmware over USB the first time, update
it over the network afterwards, and add it to Home Assistant; and its lines on the check-up page (is it on the
network, which ports have a probe, what the clamps and the heat call read). What it does is setup/probeboard.py."""
import html
import json
import time

import probeboard as engine  # setup/probeboard.py
import solar_setup as ss
from modules import Module, Response
from webui import is_error, notice


def _when(t):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else "never"


def setup_section(stack, msg=""):
    d = engine.settings(stack)
    names = [engine.clean_name(n, engine.NAMES[i]) for i, n in enumerate((d["names"] + engine.NAMES)[:8])]
    note = notice("err" if is_error(msg) else "ok", msg) if msg else ""
    boards = engine.usb_boards()
    j = engine.job(stack)
    busy = j.get("status") == "running"
    pending = d["installed"] and d["built_names"] and d["built_names"] != names
    analog = engine.clean_analog(d.get("analog") or [])
    board_pending = d["installed"] and (bool(d.get("ain")) != bool(d.get("built_ain"))
                                        or bool(d.get("ain")) and analog != engine.clean_analog(d.get("built_analog") or [])
                                        or bool(d.get("ain")) and engine.tank_yaml(analog, d.get("tanks") or [])
                                        != engine.tank_yaml(d.get("built_analog") or [], d.get("built_tanks") or []))
    state = (f"<p>Firmware installed {_when(d['installed'])}"
             + (" &middot; in Home Assistant" if d["ha_added"] else "") + "."
             + (" <b>The port names changed since: update the board to use them.</b>" if pending else "")
             + (" <b>The board type or its analog inputs changed since: update the board to use them.</b>" if board_pending else "") + "</p>"
             if d["installed"] else "<p>Not installed yet.</p>")
    usb = (f"<small>ESP32 found on USB: <code>{html.escape(boards[0])}</code>.</small>" if boards else
           "<small>No ESP32 on the box's USB ports. For the first install, plug the board's USB-C into one of the "
           "Pi's USB ports, <b>with its PoE (network) cable unplugged</b>: it isn't isolated, so it takes one or "
           "the other.</small>")
    board_opts = "".join(f"<option value='{v}'{' selected' if bool(v) == bool(d.get('ain')) else ''}>{html.escape(t)}</option>"
                         for v, t in engine.BOARDS)
    analog_rows = "".join(
        f"<div class='row'><label>A{i} sensor <select name='a{i}_range'>"
        + "".join(f"<option value='{k}'{' selected' if k == a['range'] else ''}>{html.escape(v[0])}</option>"
                  for k, v in engine.RANGES.items())
        + f"</select></label><label>A{i} reads from <input name='a{i}_lo' value='{a['lo']:g}' inputmode='decimal' size='6'></label>"
        f"<label>to <input name='a{i}_hi' value='{a['hi']:g}' inputmode='decimal' size='6'></label>"
        f"<label>unit <input name='a{i}_unit' value='{html.escape(a['unit'])}' maxlength='{engine.UNIT_MAX}' size='6'></label></div>"
        for i, a in enumerate(analog, 1))
    us = ss.load_json(f"{stack}/state/site.json", {}).get("units", "us_customary") == "us_customary"
    num = lambda v: "" if v is None else f"{v:g}"
    tank_rows = "".join(
        f"<div class='row'><label>A{i} measures <input name='a{i}_name' value='{html.escape(t['name'])}' "
        f"maxlength='{engine.NAME_MAX}' placeholder='Water tank'></label>"
        f"<label>A{i} reads this when full <input name='a{i}_full' value='{num(t['full'])}' inputmode='decimal' size='6'></label>"
        f"<label>and then holds ({'gallons' if t['vol'] == 'gal' else 'litres'}) <input name='a{i}_size' value='{num(t['size'])}' "
        f"inputmode='decimal' size='7'></label>"
        f"<label><input type='checkbox' name='a{i}_usage' value='1'{' checked' if t['usage'] else ''}> track water used</label></div>"
        for i, t in enumerate(engine.clean_tanks(d.get("tanks") or [], "gal" if us else "L"), 1))
    rows = "".join(
        f"<label>P{i} {'(front)' if i <= 4 else '(back)'} <input name='p{i}' value='{html.escape(n)}' maxlength='{engine.NAME_MAX}'></label>"
        for i, n in enumerate(names, 1))
    progress = ""
    if j:
        status = {"running": "Working", "ok": "Done", "error": "Failed"}.get(j.get("status"), "")
        progress = (f"<div id='pb-job' data-running='{'1' if busy else ''}'><p><b>{status}</b>: "
                    f"<span id='pb-step'>{html.escape(j.get('message') or j.get('step', ''))}</span></p>"
                    f"<details{' open' if busy or j.get('status') == 'error' else ''}><summary>Log</summary>"
                    f"<pre id='pb-log' style='white-space:pre-wrap;font-size:12px;max-height:300px;overflow:auto'>"
                    f"{html.escape(chr(10).join(j.get('log', [])[-40:]))}</pre></details></div>")
    dis = " disabled" if busy else ""
    seen = ("ports with a probe so far: " + ", ".join(f"P{p}" for p in engine.seen(stack))) if engine.seen(stack) else "no port has had a probe yet"
    return f"""<h2 id="probeboard">Boiler probe board</h2>{note}{state}
<form method="post" action="/probeboard/names"><fieldset><legend>Board, port names and chip</legend>
<label>Board <select name="board">{board_opts}</select></label>
<small>Which carrier board the ESP32 is on. The boards with analog inputs have "-ain" in their name and two more
ports, A1 and A2, read by an ADS1115 module; Home Assistant then gets <i>Analog A1</i> and <i>Analog A2</i> as well.
Through-hole or SMD, 3.81 or 5.08 mm blocks, box or DIN: those all run the same firmware.</small>
<p><small><b>Analog inputs</b> (only on a board with them). Choose each input's sensor to match its range jumper on
the board (J20 for A1, J21 for A2), then what the reading shows at the sensor's lowest and highest signal: a 4-20 mA
tank level sensor reads from 0 to 100 %, a 0-6 bar pressure sensor from 0 to 6 bar. Changing the sensor type alone
sets these back to that type's own (0 to 100 %, 0 to 10 V, 0 to 3.3 V).</small></p>
{analog_rows}
<p><small><b>Tank level.</b> For an input with a level sensor: what it measures, what the input reads when the tank is
full (in the unit above: 85 if it reads 85 % when full, 1.7 if it reads 1.7 m), and how much the tank then holds. The
<a href="/check">check-up page</a> then shows how full the tank is and how much is left, straight away. After the
board is next updated, Home Assistant gets them too, as <i>Analog A1 level</i> (%) and <i>Analog A1 volume</i>, and
the box keeps their history. Leave these empty for anything else. <b>Track water used</b> also counts what is taken
out of the tank, from its falling level: <i>Analog A1 used</i> in Home Assistant (a water meter for its Energy
dashboard), with the last 24 hours on the check-up page. It needs the tank's size, counts in steps of half a percent
of the tank, and cannot see water used while the tank is being filled.</small></p>
{tank_rows}
<p><small>Each probe port's name in Home Assistant and on the board's display. The boiler module's setup picks which
sensor is which, so these are only names. They take effect when the board is next installed or updated.</small></p>
<div class="row">{rows}</div>
<label><input type="checkbox" name="old_chip" value="1"{' checked' if d.get('old_chip') else ''}> The board has an ESP32-P4
chip older than revision 3</label>
<small>Leave this off for boards bought now. Older chips need a different build: with the wrong one the board never
starts. The install log names the chip ("ESP32-P4 (revision v3.2)") when it connects.</small>
<p><button>Save</button></p></fieldset></form>
<form method="post" action="/probeboard/install"><fieldset><legend>Firmware</legend>
<p><small>The box builds the board's firmware itself (ESPHome; the first build downloads about 2 GB and takes a while)
with its own encryption key, and adds the board to Home Assistant after the first install.</small></p>
{usb}
<p><button name="kind" value="usb"{dis}{'' if boards else ' disabled'}>Install over USB</button>
<button name="kind" value="network"{dis}{'' if d['installed'] else ' disabled'}>Update over the network</button>
<button formaction="/probeboard/ha" formmethod="post"{dis}{'' if d['installed'] else ' disabled'}>Add to Home Assistant</button></p>
{progress}</fieldset></form>
<form method="post" action="/probeboard/forget"><p><small>The <a href="/check">check-up page</a> shows what each port
reads, straight from the board, and reports a port that had a probe and has none now ({seen}).</small>
<button{'' if engine.seen(stack) else ' disabled'}>Forget missing probes</button></p></form>
<script>(()=>{{const j=document.getElementById('pb-job'); if(!j||!j.dataset.running) return;
// when the job ends, show the result with a fresh GET: this page may be the answer to the "Install" POST, and
// reloading that would send the POST again and start the install over, for ever (seen on the first real board)
const t=setInterval(async()=>{{try{{const r=await fetch('/probeboard/job'); const d=await r.json();
document.getElementById('pb-step').textContent=d.message||d.step||''; const l=document.getElementById('pb-log');
l.textContent=(d.log||[]).slice(-40).join('\\n'); l.scrollTop=l.scrollHeight;
if(d.status!=='running'){{clearInterval(t); if(location.pathname==='/setup'){{location.hash='probeboard'; location.reload();}}else{{location.replace('/setup#probeboard');}}}}}}catch(e){{}}}},3000);}})();</script>"""


def save_names(stack, form):
    d = engine.settings(stack)
    d["names"] = [engine.clean_name(form.get(f"p{i}", ""), engine.NAMES[i - 1]) for i in range(1, 9)]
    d["old_chip"] = bool(form.get("old_chip"))
    d["ain"] = form.get("board") == "ain"
    old = engine.clean_analog(d.get("analog") or [])
    new = engine.clean_analog([{k: form.get(f"a{i}_{k}", "") for k in ("range", "lo", "hi", "unit")} for i in (1, 2)])
    for o, n in zip(old, new):
        # the sensor type changed and the scale was left as it was: the old type's scale would be wrong for it
        if n["range"] != o["range"] and (n["lo"], n["hi"], n["unit"]) == (o["lo"], o["hi"], o["unit"]):
            n.update(engine.clean_analog([{"range": n["range"]}])[0])
    d["analog"] = new
    us = ss.load_json(f"{stack}/state/site.json", {}).get("units", "us_customary") == "us_customary"
    was = engine.clean_tanks(d.get("tanks") or [], "gal" if us else "L")
    d["tanks"] = engine.clean_tanks([{"name": form.get(f"a{i}_name", ""), "full": form.get(f"a{i}_full", ""),
                                      "size": form.get(f"a{i}_size", ""), "vol": was[i - 1]["vol"],
                                      "usage": form.get(f"a{i}_usage")} for i in (1, 2)])
    engine.save(stack, d)
    return Response(setup_msg="board and port names saved" + ("; update the board to use them" if d["installed"] else "") + ".")


def install(stack, form):
    kind = form.get("kind")
    if kind not in ("usb", "network"):
        return Response(400, setup_msg="Not started: choose USB or the network.")
    return Response(setup_msg=engine.start(stack, kind))


def add_ha(stack, form):
    return Response(setup_msg="; ".join(engine.add_to_ha(stack)) + ".")


def forget(stack, form):
    engine.forget(stack)
    return Response(setup_msg="forgotten: only ports with a probe now count as used.")


def _temp(c, us):
    return f"{c * 9 / 5 + 32:.1f} °F" if us else f"{c:.1f} °C"


def checks(stack, fetch=None):
    """Check-up page: the board on the network, its probe ports, and its clamps and heat call."""
    d = engine.settings(stack)
    link = ("/setup#probeboard", "Setup")
    if not d["installed"]:
        return [{"title": "Boiler probe board", "state": "off", "link": link,
                 "text": "Its firmware isn't installed yet."}]
    try:
        got = engine.live(fetch)
    except OSError as e:
        return [{"title": "Boiler probe board", "state": "bad", "link": link,
                 "text": f"It doesn't answer at {engine.HOST} ({getattr(e, 'reason', e)}). Check its network (PoE) "
                         "cable and the switch port's light; its display shows its address when it is connected."}]
    us = ss.load_json(f"{stack}/state/site.json", {}).get("units", "us_customary") == "us_customary"
    pp = engine.ports(stack, got)
    have = [p for p in pp if p["c"] is not None]
    missing = [p for p in pp if p["missing"]]
    out = [{"title": "Boiler probe board", "state": "ok", "link": None,
            "text": f"On the network; {len(have)} of 8 ports have a probe."}]
    readings = ", ".join(f"P{p['port']} {p['name']} {_temp(p['c'], us)}" for p in have)
    unused = ", ".join(f"P{p['port']}" for p in pp if p["c"] is None and not p["missing"])
    if missing:
        text = ("No probe answers on " + ", ".join(f"P{p['port']} ({p['name']})" for p in missing)
                + ", which had one before: check the plug is pushed in and its three wires are tight. "
                + (f"Reading: {readings}. " if readings else "")
                + "If it was taken out on purpose, press Forget missing probes on the setup page.")
        out.append({"title": "Probe ports", "state": "bad", "link": link, "text": text})
    elif not have:
        out.append({"title": "Probe ports", "state": "warn", "link": link,
                    "text": "No port has a probe yet. A probe shows here within 15 seconds of being plugged in."})
    else:
        out.append({"title": "Probe ports", "state": "ok", "link": None,
                    "text": readings + (f". No probe on {unused}." if unused else ".")})
    clamps = [f"{label} ({name.lower().replace(' current', '')}) {got[('sensor', engine._norm(name))]:.2f} A"
              for label, name in engine.CLAMPS if got.get(("sensor", engine._norm(name))) is not None]
    heat = got.get(("binary_sensor", engine._norm(engine.HEAT_CALL)))
    parts = clamps + ([f"call for heat {'on' if heat else 'off'}"] if heat is not None else [])
    if parts:
        out.append({"title": "Pump clamps and heat call", "state": "ok", "link": None,
                    "text": "; ".join(parts)[0].upper() + "; ".join(parts)[1:]
                            + ". A clamp that isn't plugged in reads about 0 A, the same as a pump that is off."})
    rows = engine.analog_readings(stack, got)
    try:
        day = engine.water_used(stack) if rows else {}
    except Exception:  # noqa: BLE001  the history is an extra here
        day = {}
    out += _analog_checks(rows, link, day)
    return out


def _analog_checks(rows, link, day=None):
    """The check-up row for the analog inputs: each reading, and for a tank how full it is, what is left and (day:
    engine.water_used()) what was used in the last 24 hours."""
    if not rows:
        return []
    parts, bad = [], False
    for r in rows:
        label = r["port"] + (f" ({r['name']})" if r["name"] else "")
        if r["value"] is None:
            bad = True
            parts.append(f"{label} gives no reading: check the ADS1115 module is pushed into its socket")
        elif r["low"] and not r["used"]:
            parts.append(f"{label} has nothing connected")
        elif r["low"]:
            bad = True
            parts.append(f"{label} reads {r['value']:.1f} {r['unit']}, under its range: no current flows in the "
                         "sensor's loop. Check its two wires (+ to 24, - to IN) and the range jumper (on mA); an "
                         "input with nothing connected reads like this too")
        else:
            text = f"{label} {r['value']:.1f} {r['unit']}"
            if r["left"] is not None:
                text += f": {r['left']:,.0f} of {r['size']:,.0f} {r['vol']} left ({r['pct']:.0f} % full)"
            elif r["pct"] is not None:
                text += f": {r['pct']:.0f} % full"
            used = (day or {}).get(int(r["port"][1:]))
            if used is not None:
                text += f", {used:,.0f} {r['vol']} used in the last 24 hours"
            parts.append(text)
    return [{"title": "Analog inputs", "state": "warn" if bad else "ok", "link": link if bad else None,
             "text": ". ".join(parts) + "."}]


def job_status(stack, form):
    return Response(body=json.dumps(engine.job(stack)), ctype="application/json")


MODULE = Module(
    id="probeboard",
    title="Boiler probe board",
    description="build and install the ESP32 probe board's firmware from here, name its ports, add it to Home Assistant",
    order=56,
    defaults=dict(engine.DEFAULTS),
    setup_section=setup_section,
    routes={("POST", "/probeboard/names"): save_names, ("POST", "/probeboard/install"): install,
            ("POST", "/probeboard/ha"): add_ha, ("GET", "/probeboard/job"): job_status,
            ("POST", "/probeboard/forget"): forget},
    checks=checks,
    ha_entities=engine.ha_entities,     # the analog readings and tank sensors: kept in the box's history
    every={300: engine.remember},       # which ports have a probe, so one that goes missing is noticed
)

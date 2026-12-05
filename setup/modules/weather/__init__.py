"""Weather on the wall display, with the solar figures: now, the next hours and days, and (in the US) National
Weather Service alerts. Fetching and the view are setup/wx.py; this is its switch, settings and schedule.

The radar (optional, United States) takes a turn with the cameras on the screen: the page draws it itself
(display.html: radarElement) from map and radar pictures it loads straight from the internet, so nothing is fetched or
kept here; this module only passes on the chosen time window and the site's place. It is only in the rotation
while there is something to see: a storm alert is out, or the weather now is rain or snow (radar_wanted)."""
import os

import solar_setup as ss
import wx
from modules import Module

LEGACY = ("state", "display.json")       # where the settings were before modules (v0.2.29 and earlier)
DAYS = range(2, 8)
PAGES = ((5, "5 seconds"), (8, "8 seconds"), (12, "12 seconds"), (20, "20 seconds"), (30, "30 seconds"),
         (0, "never (show only what fits)"))
# the radar's time window on the screen, in minutes either side of now: observed frames back to radar_back, a forecast
# (the HRRR model) to radar_ahead. 0 and 0 is the newest frame alone, a still picture. Back as far as 6 hours; ahead
# as far as 12, which the model's runs (18 hours long, 2 to 3 hours old when they arrive) always reach. A box starts
# with 2 hours each way. On a long window the page spaces the frames further apart (display.html: radarFrames).
RADAR_BACK_MAX, RADAR_AHEAD_MAX, RADAR_STEP, RADAR_USUAL = 360, 720, 15, 120
RADAR_LEGACY = {"off": (False, 120, 120), "next": (True, 0, 120), "now": (True, 0, 0), "past": (True, 120, 0),
                "both": (True, 120, 120)}     # version 1's four choices ("radar"): on, back, ahead
# how far out the map is: the web map's zoom level (each step halves the width). The widths are for half of a 1080p
# screen at the middle of the United States; further north the same zoom shows a little less
RADAR_ZOOMS = ((6, "Wide: about 1,100 miles (1,800 km) across"), (7, "Region: about 560 miles (900 km) across"),
               (8, "Area: about 280 miles (450 km) across"), (9, "Local: about 140 miles (225 km) across"))
# when the radar is worth a turn: the weather now (wx.CODES' icons), or a National Weather Service alert about a storm
# or what falls from one (watches, warnings and advisories alike: "Winter Storm Watch", "Flood Advisory", ...)
RADAR_ICONS = ("rain", "sleet", "snow", "thunder")
RADAR_ALERTS = ("storm", "blizzard", "snow", "winter weather", "freezing", "sleet", "hurricane", "tropical", "tornado",
                "thunder", "flood", "rain")


def _legacy(stack):
    return ss.load_json(os.path.join(stack, *LEGACY), {})


def detect(stack):
    return bool(_legacy(stack).get("weather", True))


def migrate(stack, old, version):
    if old is None:
        d = _legacy(stack)
        return {"days": d.get("wx_days", 7), "page": d.get("wx_page", 8)}
    if "radar" in old:                   # version 1 (v0.2.74, v0.2.75): one of four fixed time ranges
        old = dict(old)
        on, back, ahead = RADAR_LEGACY.get(old.pop("radar"), RADAR_LEGACY["off"])
        old.update(radar_on=on, radar_back=back, radar_ahead=ahead)
    return old


def _span(minutes):
    """45 -> "45 min", 60 -> "1 h", 90 -> "1 h 30 min"."""
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


def window_text(back, ahead):
    """The radar's time window in words (the setup page says it under the sliders, and its script the same way)."""
    if not back and not ahead:
        return "just now (one still picture)"
    if not ahead:
        return f"the past {_span(back)} to now"
    if not back:
        return f"now to {_span(ahead)} ahead (forecast)"
    return f"the past {_span(back)} to {_span(ahead)} ahead (forecast)"


def form_section(stack):
    import modules
    s = modules.settings(stack, "weather")
    days = "".join(f"<option value='{n}'{' selected' if s['days'] == n else ''}>{n} days</option>" for n in DAYS)
    pages = "".join(f"<option value='{v}'{' selected' if s['page'] == v else ''}>{t}</option>" for v, t in PAGES)
    back, ahead = s.get("radar_back", RADAR_USUAL), s.get("radar_ahead", RADAR_USUAL)
    slider = f'min="0" step="{RADAR_STEP}" oninput="wxRadarWindow(this.form)"'
    zooms = "".join(f"<option value='{v}'{' selected' if s.get('radar_zoom', 7) == v else ''}>{t}</option>" for v, t in RADAR_ZOOMS)
    return f"""<fieldset id="weather-display"><legend>Weather on the screen</legend>
<small>Shown with the solar figures: now, the next hours and days, wind; National Weather Service alerts in the US.</small>
<div class="row"><label>Forecast <select name="wx_days">{days}</select></label>
<label>When they don't all fit, show the next ones every <select name="wx_page">{pages}</select></label></div>
<div class="row"><label><input type='checkbox' name='wx_radar_on' value='1' style='width:auto'{' checked' if s.get('radar_on') else ''}>
Weather radar, taking turns with the cameras</label>
<label>How much the radar map shows <select name="wx_radar_zoom">{zooms}</select></label></div>
<div class="row"><label>The radar's time window: from how long ago (left: {_span(RADAR_BACK_MAX)} ago, right: now)
<input type="range" name="wx_radar_back" id="wx_radar_back" dir="rtl" value="{back}" max="{RADAR_BACK_MAX}" {slider}></label>
<label>to how far ahead, as a forecast (left: now, right: {_span(RADAR_AHEAD_MAX)} ahead)
<input type="range" name="wx_radar_ahead" id="wx_radar_ahead" value="{ahead}" max="{RADAR_AHEAD_MAX}" {slider}></label></div>
<p style="margin:.5em 0"><small>The radar shows <b id="wx_radar_window">{window_text(back, ahead)}</b>.</small></p>
<script>function wxRadarWindow(f){{
  const span=m=>m<60?m+" min":Math.floor(m/60)+" h"+(m%60?" "+m%60+" min":"");
  const b=+f.elements.wx_radar_back.value, a=+f.elements.wx_radar_ahead.value;
  f.querySelector("#wx_radar_window").textContent=!b&&!a?"just now (one still picture)":!a?"the past "+span(b)+" to now":
    !b?"now to "+span(a)+" ahead (forecast)":"the past "+span(b)+" to "+span(a)+" ahead (forecast)";
}}</script>
<small>United States only. The radar is in the rotation only while a storm watch, warning or advisory is out or the
weather now is rain or snow. It is a moving map around the site's place (Site details): what the National Weather
Service's radars saw, and after "now" what the HRRR weather model expects, which is a forecast and can be wrong, more so the
further ahead it looks. The
screen's browser loads the map from OpenStreetMap and the radar from the Iowa Environmental Mesonet, so those two
see the box's internet address and roughly where the map is.</small></fieldset>"""


def form_save(stack, form):
    import modules
    def pick(name, allowed, default):
        v = form.get(name, "")
        return int(v) if str(v).isdigit() and int(v) in allowed else default
    modules.save(stack, "weather", {"days": pick("wx_days", DAYS, 7), "page": pick("wx_page", dict(PAGES), 8),
                                    "radar_on": form.get("wx_radar_on") == "1",
                                    "radar_back": pick("wx_radar_back", range(0, RADAR_BACK_MAX + 1, RADAR_STEP), RADAR_USUAL),
                                    "radar_ahead": pick("wx_radar_ahead", range(0, RADAR_AHEAD_MAX + 1, RADAR_STEP), RADAR_USUAL),
                                    "radar_zoom": pick("wx_radar_zoom", dict(RADAR_ZOOMS), 7)})
    return []


def radar_wanted(view):
    """view: wx.view()'s result. True while it is raining or snowing now, or a storm alert is out."""
    if not view:
        return False
    now = view.get("now")
    if isinstance(now, dict) and now.get("icon") in RADAR_ICONS:
        return True
    return any(word in str(a.get("event") or "").lower() for a in view.get("alerts") or []
               if isinstance(a, dict) for word in RADAR_ALERTS)


def radar(site, s):
    """What the page needs to draw the radar ({"back", "ahead" (minutes), "zoom", "lat", "lon", "h12"}) from the
    module's settings s, or None when it is off or the site has no place yet."""
    if not s.get("radar_on"):
        return None
    zoom = s.get("radar_zoom", 7)
    clamp = lambda v, top: v if isinstance(v, int) and 0 <= v <= top else RADAR_USUAL  # noqa: E731
    try:
        lat, lon = float(site["latitude"]), float(site["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-85 <= lat <= 85 and -180 <= lon <= 180):
        return None
    return {"back": clamp(s.get("radar_back"), RADAR_BACK_MAX), "ahead": clamp(s.get("radar_ahead"), RADAR_AHEAD_MAX),
            "zoom": zoom if zoom in dict(RADAR_ZOOMS) else 7, "lat": round(lat, 3), "lon": round(lon, 3), "h12": wx.h12(site)}


def display_data(stack, site, now):
    import modules
    s = modules.settings(stack, "weather")
    view = wx.view(stack, site, now)
    return {"weather": view, "wx_days": s["days"], "wx_page": s["page"],
            "radar": radar(site, s) if radar_wanted(view) else None}


MODULE = Module(
    id="weather",
    title="Weather",
    description="on the wall display: now, the next hours and days, and weather alerts",
    order=40,
    default_enabled=True,
    detect=detect,
    version=2,                           # 2: the radar's four fixed time ranges became a window (migrate)
    defaults={"days": 7, "page": 8, "radar_on": False, "radar_back": RADAR_USUAL, "radar_ahead": RADAR_USUAL, "radar_zoom": 7},
    migrate=migrate,
    form_section=form_section,
    form_save=form_save,
    display_data=display_data,
    # forecast every 30 minutes (again in 5 after a failure); alerts every 10
    every={1800: (wx.fetch_forecast, 300), 600: wx.fetch_alerts},
)

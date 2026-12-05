"""Weather on the wall display, with the solar figures: now, the next hours and days, and (in the US) National
Weather Service alerts. Fetching and the view are setup/wx.py; this is its switch, settings and schedule.

The radar (optional, United States) takes a turn with the cameras on the screen: the page draws it itself
(display.html: radarElement) from map and radar pictures it loads straight from the internet, so nothing is fetched or
kept here; this module only passes on the choice of time range and the site's place. It is only in the rotation
while there is something to see: a storm alert is out, or the weather now is rain or snow (radar_wanted)."""
import os

import solar_setup as ss
import wx
from modules import Module

LEGACY = ("state", "display.json")       # where the settings were before modules (v0.2.29 and earlier)
DAYS = range(2, 8)
PAGES = ((5, "5 seconds"), (8, "8 seconds"), (12, "12 seconds"), (20, "20 seconds"), (30, "30 seconds"),
         (0, "never (show only what fits)"))
# the radar's time range on the screen: observed frames up to now, a forecast (the HRRR model) after it
RADAR = (("off", "Off"), ("next", "Now to 2 hours ahead (forecast)"), ("now", "Just now"),
         ("past", "The past 2 hours to now"), ("both", "The past 2 hours to 2 hours ahead"))
# when the radar is worth a turn: the weather now (wx.CODES' icons), or a National Weather Service alert about a storm
# or what falls from one (watches, warnings and advisories alike: "Winter Storm Watch", "Flood Advisory", ...)
# how far out the map is: the web map's zoom level (each step halves the width). The widths are for half of a 1080p
# screen at the middle of the United States; further north the same zoom shows a little less
RADAR_ZOOMS = ((6, "Wide: about 1,100 miles (1,800 km) across"), (7, "Region: about 560 miles (900 km) across"),
               (8, "Area: about 280 miles (450 km) across"), (9, "Local: about 140 miles (225 km) across"))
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
    return old


def form_section(stack):
    import modules
    s = modules.settings(stack, "weather")
    days = "".join(f"<option value='{n}'{' selected' if s['days'] == n else ''}>{n} days</option>" for n in DAYS)
    pages = "".join(f"<option value='{v}'{' selected' if s['page'] == v else ''}>{t}</option>" for v, t in PAGES)
    radar = "".join(f"<option value='{v}'{' selected' if s.get('radar', 'off') == v else ''}>{t}</option>" for v, t in RADAR)
    zooms = "".join(f"<option value='{v}'{' selected' if s.get('radar_zoom', 7) == v else ''}>{t}</option>" for v, t in RADAR_ZOOMS)
    return f"""<fieldset id="weather-display"><legend>Weather on the screen</legend>
<small>Shown with the solar figures: now, the next hours and days, wind; National Weather Service alerts in the US.</small>
<div class="row"><label>Forecast <select name="wx_days">{days}</select></label>
<label>When they don't all fit, show the next ones every <select name="wx_page">{pages}</select></label></div>
<div class="row"><label>Weather radar, taking turns with the cameras <select name="wx_radar">{radar}</select></label>
<label>How much the radar map shows <select name="wx_radar_zoom">{zooms}</select></label></div>
<small>United States only. The radar is in the rotation only while a storm watch, warning or advisory is out or the
weather now is rain or snow. It is a moving map around the site's place (Site details): what the National Weather
Service's radars saw, and after "now" what the HRRR weather model expects, which is a forecast and can be wrong. The
screen's browser loads the map from OpenStreetMap and the radar from the Iowa Environmental Mesonet, so those two
see the box's internet address and roughly where the map is.</small></fieldset>"""


def form_save(stack, form):
    import modules
    def pick(name, allowed, default):
        v = form.get(name, "")
        return int(v) if str(v).isdigit() and int(v) in allowed else default
    radar = form.get("wx_radar", "off")
    modules.save(stack, "weather", {"days": pick("wx_days", DAYS, 7), "page": pick("wx_page", dict(PAGES), 8),
                                    "radar": radar if radar in dict(RADAR) else "off",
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


def radar(site, mode, zoom=7):
    """What the page needs to draw the radar ({"mode", "zoom", "lat", "lon", "h12"}), or None when it is off or the
    site has no place yet."""
    if mode not in dict(RADAR) or mode == "off":
        return None
    try:
        lat, lon = float(site["latitude"]), float(site["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-85 <= lat <= 85 and -180 <= lon <= 180):
        return None
    return {"mode": mode, "zoom": zoom if zoom in dict(RADAR_ZOOMS) else 7, "lat": round(lat, 3), "lon": round(lon, 3),
            "h12": wx.h12(site)}


def display_data(stack, site, now):
    import modules
    s = modules.settings(stack, "weather")
    view = wx.view(stack, site, now)
    return {"weather": view, "wx_days": s["days"], "wx_page": s["page"],
            "radar": radar(site, s.get("radar", "off"), s.get("radar_zoom", 7)) if radar_wanted(view) else None}


MODULE = Module(
    id="weather",
    title="Weather",
    description="on the wall display: now, the next hours and days, and weather alerts",
    order=40,
    default_enabled=True,
    detect=detect,
    defaults={"days": 7, "page": 8, "radar": "off", "radar_zoom": 7},
    migrate=migrate,
    form_section=form_section,
    form_save=form_save,
    display_data=display_data,
    # forecast every 30 minutes (again in 5 after a failure); alerts every 10
    every={1800: (wx.fetch_forecast, 300), 600: wx.fetch_alerts},
)

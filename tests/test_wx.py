"""Tests for the wall display's weather (wx.py) and the station readers' extra fields (weather.py).
Run: python3 -m unittest discover -s tests -v"""
import datetime as dt
import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "setup"))
import weather  # noqa: E402
import wx  # noqa: E402

NOW = dt.datetime(2026, 11, 21, 16, 20)


def forecast(us=True):
    hours = [f"2026-11-21T{h:02d}:00" for h in range(14, 24)] + [f"2026-11-22T{h:02d}:00" for h in range(0, 12)]
    return {"fetched": int(time.time()), "units_us": us,
            "current": {"time": "2026-11-21T16:15", "temperature_2m": 43.2, "apparent_temperature": 36.1,
                        "relative_humidity_2m": 46, "is_day": 1, "weather_code": 3, "wind_speed_10m": 4.4,
                        "wind_direction_10m": 166, "wind_gusts_10m": 6.3, "pressure_msl": 1014.6},
            "hourly": {"time": hours, "temperature_2m": [40 - i for i in range(len(hours))],
                       "precipitation_probability": [0] * len(hours), "weather_code": [0] * len(hours),
                       "is_day": [1, 1, 1, 0] + [0] * (len(hours) - 4), "wind_speed_10m": [5] * len(hours),
                       "wind_gusts_10m": [9] * len(hours), "wind_direction_10m": [270] * len(hours)},
            "daily": {"time": ["2026-11-21", "2026-11-22", "2026-11-23"], "weather_code": [71, 3, 95],
                      "temperature_2m_max": [45.4, 46, 44], "temperature_2m_min": [26, 23, 25],
                      "precipitation_probability_max": [14, 0, 60], "precipitation_sum": [0.1, 0, 0.4],
                      "wind_speed_10m_max": [10, 7, 20], "wind_gusts_10m_max": [14, 10, 35],
                      "wind_direction_10m_dominant": [225, 0, 90], "uv_index_max": [2.75, 3, 1]}}


class View(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.stack = self.tmp.name
        os.makedirs(os.path.join(self.stack, "state"))
        self.site = {"units": "us_customary", "clock": ""}

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, obj):
        with open(os.path.join(self.stack, "state", name), "w") as f:
            json.dump(obj, f)

    def test_forecast_only(self):
        self.assertIsNone(wx.view(self.stack, self.site))
        self.put("wx-forecast.json", forecast())
        v = wx.view(self.stack, self.site)
        n = v["now"]
        self.assertEqual((n["temp"], n["feels"], n["wind"], n["gust"], n["compass"], n["text"], n["source"]),
                         (43, 36, 4, 6, "SSE", "Cloudy", "forecast"))
        self.assertEqual(n["pressure"], 29.96)                              # hPa -> inHg in US units
        self.assertEqual(v["hours"][0]["t"], "2026-11-21T17:00")           # starts after the current hour
        self.assertEqual((v["hours"][0]["label"], v["hours"][0]["wind"], v["hours"][0]["compass"], v["hours"][0]["deg"]),
                         ("5 PM", 5, "W", 270))
        self.assertEqual(len(v["hours"]), 12)
        d = v["days"]
        self.assertEqual([x["name"] for x in d], ["Today", "Sun", "Mon"])
        self.assertEqual((d[2]["icon"], d[2]["gust"], d[2]["compass"], d[2]["pop"]), ("thunder", 35, "E", 60))
        self.assertEqual(v["units"]["wind"], "mph")
        # 24-hour clock, and a forecast in the other units is ignored until the next fetch
        self.assertEqual(wx.view(self.stack, {**self.site, "clock": "24"})["hours"][0]["label"], "17:00")
        self.assertIsNone(wx.view(self.stack, {"units": "metric"}))

    def test_station_wins_while_fresh(self):
        self.put("wx-forecast.json", forecast())
        self.put("wx-station.json", {"at": int(time.time()), "source": "ecowitt", "temp_c": 6.1, "wind_ms": 3.1,
                                     "gust_ms": 6.7, "wind_dir": 250, "rain_day_mm": 1.3, "humidity": 52})
        n = wx.view(self.stack, self.site)["now"]
        self.assertEqual((n["temp"], n["wind"], n["gust"], n["compass"], n["rain_day"], n["humidity"], n["source"]),
                         (43, 7, 15, "WSW", 0.05, 52, "station"))
        self.assertEqual(n["text"], "Cloudy")                               # conditions still from the forecast
        self.put("wx-station.json", {"at": int(time.time()) - 900, "temp_c": 30})
        self.assertEqual(wx.view(self.stack, self.site)["now"]["source"], "forecast")
        # a station alone (no forecast yet) still gives "now"
        os.remove(os.path.join(self.stack, "state", "wx-forecast.json"))
        self.put("wx-station.json", {"at": int(time.time()), "temp_c": 20, "wind_ms": 2})
        v = wx.view(self.stack, {"units": "metric"})
        self.assertEqual((v["now"]["temp"], v["now"]["wind"], v["hours"], v["days"]), (20, 7, [], []))

    def test_max_gust_today(self):
        self.put("wx-forecast.json", forecast())
        os.environ["TZ"] = "America/Denver"
        time.tzset()
        try:
            day = dt.datetime(2026, 11, 21, 9, 0).timestamp()
            for minutes, gust in ((0, 4.0), (60, 9.8), (120, 3.0)):             # m/s; the 9.8 is the day's high
                wx.save_station(self.stack, {"temp_c": 5, "wind_ms": 2.0, "gust_ms": gust}, "tempest", now=day + minutes * 60)
            st = json.load(open(os.path.join(self.stack, "state", "wx-station.json")))
            self.assertEqual((st["max_gust_ms"], st["max_gust_at"]), (9.8, int(day + 3600)))
            orig = time.time
            time.time = lambda: day + 7200
            try:
                n = wx.view(self.stack, {**self.site, "time_zone": "America/Denver"})["now"]
                n_utc = wx.view(self.stack, {**self.site, "time_zone": "UTC"})["now"]
            finally:
                time.time = orig
            self.assertEqual(n_utc["gust_max_time"], "5:00 PM")                    # the site's zone, not the system's
            self.assertEqual((n["gust"], n["gust_max"], n["gust_max_src"], n["gust_max_time"]), (7, 22, "station", "10:00 AM"))
            # after midnight it starts again
            wx.save_station(self.stack, {"temp_c": 5, "wind_ms": 1.0, "gust_ms": 2.0}, "tempest", now=day + 16 * 3600)
            st = json.load(open(os.path.join(self.stack, "state", "wx-station.json")))
            self.assertEqual((st["max_day"], st["max_gust_ms"]), ("2026-11-22", 2.0))
            # an Ecowitt station's own day maximum wins
            wx.save_station(self.stack, {"temp_c": 5, "gust_ms": 2.0, "gust_day_ms": 12.0}, "ecowitt")
            self.assertEqual(wx.view(self.stack, self.site)["now"]["gust_max"], 27)
        finally:
            os.environ.pop("TZ", None)
            time.tzset()
        # no station: the forecast's maximum for today
        os.remove(os.path.join(self.stack, "state", "wx-station.json"))
        n = wx.view(self.stack, self.site)["now"]
        self.assertEqual((n["gust"], n["gust_max"], n["gust_max_src"]), (6, 14, "forecast"))

    def test_alerts(self):
        self.put("wx-forecast.json", forecast())
        self.put("wx-alerts.json", {"fetched": int(time.time()), "alerts": [{"event": "High Wind Warning", "severity": "Severe"}]})
        self.assertEqual(wx.view(self.stack, self.site)["alerts"][0]["event"], "High Wind Warning")
        self.put("wx-alerts.json", {"fetched": int(time.time()) - 4 * 3600, "alerts": [{"event": "Old"}]})
        self.assertEqual(wx.view(self.stack, self.site)["alerts"], [])     # stale: not shown

    def test_snow_start(self):
        def alerts(fc, site=None, **alert):
            self.put("wx-forecast.json", fc)
            self.put("wx-alerts.json", {"fetched": int(time.time()), "alerts": [{"event": "Winter Storm Watch", **alert}]})
            return wx.view(self.stack, site or self.site)["alerts"][0]
        soon = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).replace(hour=2, minute=0, second=0, microsecond=0)
        local = soon.astimezone(dt.timezone(dt.timedelta(hours=-5)))            # as the Weather Service gives it
        site = {**self.site, "time_zone": "Etc/GMT+5"}                    # UTC-5 all year
        # the alert's onset, in the site's time
        a = alerts(forecast(), site, onset=local.isoformat(), ends="x")
        self.assertEqual(a["snow_from"], local.strftime("%a %-I %p"))
        self.assertEqual(a["ends"], "x")
        self.assertEqual(alerts(forecast(), {**site, "clock": "24"}, onset=local.isoformat())["snow_from"][4:], "21:00")
        self.assertEqual(alerts(forecast(), site, onset=local.replace(minute=30).isoformat())["snow_from"][-8:], " 9:30 PM")
        # no onset (or it has passed): the forecast's first hour of snow, past the 12 hours the page shows
        fc = forecast()
        self.assertNotIn("snow_from", alerts(fc, onset=""))
        fc["hourly"]["weather_code"][-2:] = [73, 75]                         # Sun 10:00 and 11:00
        self.assertEqual(alerts(fc, onset="")["snow_from"], "Sun 10 AM")
        self.assertEqual(alerts(fc, onset="2020-01-01T00:00:00-05:00")["snow_from"], "Sun 10 AM")
        self.assertEqual(alerts(fc)["snow_from"], "Sun 10 AM")               # an alerts file from before the update
        fc["hourly"]["weather_code"][0] = 71                                 # 14:00, before now: not a start
        self.assertEqual(alerts(fc, onset="")["snow_from"], "Sun 10 AM")
        # snowing now: nothing to add; nor on an alert that isn't about snow
        fc["current"]["weather_code"] = 73
        self.assertNotIn("snow_from", alerts(fc, onset=local.isoformat()))
        self.assertNotIn("snow_from", alerts(forecast(), event="High Wind Watch", onset=local.isoformat()))

    def test_snow_amount(self):
        def alert(fc, site=None, **alert):
            self.put("wx-forecast.json", fc)
            self.put("wx-alerts.json", {"fetched": int(time.time()), "alerts": [{"event": "Winter Storm Warning", **alert}]})
            return wx.view(self.stack, site or self.site)["alerts"][0]
        fc = forecast()                                                      # hours 14:00 Sat .. 11:00 Sun, now 16:15
        n = len(fc["hourly"]["time"])
        self.assertNotIn("snow_amount", alert(fc))                           # a forecast from before the update
        fc["utc_offset_seconds"] = -5 * 3600
        fc["hourly"]["snowfall"] = [9, 9, 9] + [0.5] * 4 + [None] + [1.25] * (n - 8)   # 14:00-16:00 have fallen
        a = alert(fc)
        self.assertEqual(a["snow_amount"], "about 20 in")                    # 4 x 0.5 + 14 x 1.25 = 19.5
        self.assertNotIn("snow_from", a)                                     # no snow hour in the codes, no onset
        # only up to the alert's end: 20:00 local takes the hours ending 17:00-20:00
        self.assertEqual(alert(fc, ends="2026-11-21T20:00:00-05:00")["snow_amount"], "about 2 in")
        self.assertEqual(alert(fc, ends="2026-11-21T17:00:00-05:00")["snow_amount"], "under 1 in")
        self.assertNotIn("snowing", a)
        fc["current"]["weather_code"] = 75
        self.assertTrue(alert(fc)["snowing"])                                # the page then says "... more"
        fc["current"]["weather_code"] = 3
        fc["hourly"]["snowfall"] = [0] * n
        self.assertNotIn("snow_amount", alert(fc))
        m = forecast(us=False)
        m["hourly"]["snowfall"] = [0.7] * n
        self.assertEqual(alert(m, {"units": "metric"})["snow_amount"], "about 13 cm")     # 19 hours x 0.7
        fc["hourly"]["snowfall"] = [2] * n
        self.assertNotIn("snow_amount", alert(fc, event="High Wind Warning"))


class Stations(unittest.TestCase):
    def test_ecowitt(self):
        d = {"common_list": [{"id": "0x02", "val": "45.3", "unit": "F"}, {"id": "0x07", "val": "55%"},
                             {"id": "3", "val": "44.6", "unit": "F"}, {"id": "0x0B", "val": "3.36 mph"},
                             {"id": "0x0C", "val": "18.0 km/h"}, {"id": "0x0A", "val": "227"}, {"id": "0x15", "val": "120.5 W/m2"},
                             {"id": "0x17", "val": "2"}],
             "rain": [{"id": "0x0E", "val": "0.10 in/Hr"}, {"id": "0x10", "val": "0.25 in"}],
             "piezoRain": [{"id": "0x10", "val": "4.0 mm"}],
             "wh25": [{"intemp": "70.1", "unit": "F", "inhumi": "38%", "abs": "24.85 inHg", "rel": "29.92 inHg"}]}
        r = weather.ecowitt_fields(d)
        self.assertEqual((r["temp_c"], r["feels_c"], r["humidity"], r["wind_ms"], r["gust_ms"], r["wind_dir"]),
                         (7.39, 7.0, 55.0, 1.5, 5.0, 227.0))
        self.assertEqual((r["rain_day_mm"], r["rain_rate_mmh"], r["pressure_hpa"], r["solar_wm2"]), (6.35, 2.54, 1013.21, 120.5))

    def test_tempest_and_push(self):
        obs = [1795300000, 0.5, 2.1, 4.0, 250, 3, 830.2, 6.0, 52, 12000, 1.2, 120, 0.05, 1]
        r = weather.tempest_fields(obs)
        self.assertEqual((r["wind_ms"], r["gust_ms"], r["wind_dir"], r["temp_c"], r["rain_rate_mmh"]), (2.1, 4.0, 250, 6.0, 3.0))
        p = weather.push_fields({"tempf": "50", "windspeedmph": "10", "windgustmph": "", "winddir": "180",
                                 "dailyrainin": "0.5", "baromrelin": "30.0"})
        self.assertEqual((p["temp_c"], p["wind_ms"], p["wind_dir"], p["rain_day_mm"], p["pressure_hpa"]), (10.0, 4.47, 180.0, 12.7, 1015.9))
        self.assertNotIn("gust_ms", p)

    def test_compass(self):
        self.assertEqual([wx.compass(d) for d in (0, 11, 12, 180, 349, 360, None)], ["N", "N", "NNE", "S", "N", "N", None])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Render a Kindle e-ink weather dashboard PNG from Open-Meteo data.

Usage:
  python dashboard.py                 # fetch live data, write out/dash.png
  python dashboard.py --sample        # use sample_data.json (offline preview)

Location comes from location.json (the Kindle updates it via repository_dispatch).
Config via environment variables (override location.json; size defaults to Paperwhite 4):
  LOCATION_NAME, LATITUDE, LONGITUDE, TIMEZONE, WIDTH, HEIGHT, OUTPUT
"""
import argparse
import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONTS = HERE / "fonts"

# Location: env vars win, then location.json (updated by the Kindle), then Singapore.
_loc = {"name": "Singapore", "latitude": 1.3521, "longitude": 103.8198, "timezone": "Asia/Singapore"}
try:
    _loc.update(json.loads((HERE / "location.json").read_text()))
except (FileNotFoundError, ValueError):
    pass
NAME = os.environ.get("LOCATION_NAME") or _loc["name"]
LAT = float(os.environ.get("LATITUDE") or _loc["latitude"])
LON = float(os.environ.get("LONGITUDE") or _loc["longitude"])
TZ = os.environ.get("TIMEZONE") or _loc["timezone"]
W = int(os.environ.get("WIDTH", "1072"))   # Paperwhite 4 native portrait
H = int(os.environ.get("HEIGHT", "1448"))
OUTPUT = Path(os.environ.get("OUTPUT", HERE / "out" / "dash.png"))

BLACK, DARK, MID, LIGHT, WHITE = 0, 0x33, 0x66, 0xAA, 255

# ---------------------------------------------------------------- data

def fetch():
    params = {
        "latitude": LAT, "longitude": LON, "timezone": TZ, "forecast_days": 3,
        "wind_speed_unit": "kmh",
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,"
                   "weather_code,wind_speed_10m,is_day",
        "hourly": "temperature_2m,precipitation_probability,weather_code,is_day",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                 "precipitation_probability_max,wind_speed_10m_max,sunrise,sunset",
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


WMO = {
    0: ("Clear", "clear"), 1: ("Mainly clear", "clear"), 2: ("Partly cloudy", "partly"),
    3: ("Cloudy", "cloud"), 45: ("Fog", "fog"), 48: ("Fog", "fog"),
    51: ("Light drizzle", "drizzle"), 53: ("Drizzle", "drizzle"), 55: ("Heavy drizzle", "drizzle"),
    56: ("Freezing drizzle", "drizzle"), 57: ("Freezing drizzle", "drizzle"),
    61: ("Light rain", "rain"), 63: ("Rain", "rain"), 65: ("Heavy rain", "rain"),
    66: ("Freezing rain", "rain"), 67: ("Freezing rain", "rain"),
    71: ("Light snow", "snow"), 73: ("Snow", "snow"), 75: ("Heavy snow", "snow"), 77: ("Snow", "snow"),
    80: ("Showers", "showers"), 81: ("Showers", "showers"), 82: ("Heavy showers", "showers"),
    85: ("Snow showers", "snow"), 86: ("Snow showers", "snow"),
    95: ("Thunderstorm", "thunder"), 96: ("Thunderstorm", "thunder"), 99: ("Thunderstorm", "thunder"),
}


def describe(code):
    return WMO.get(int(code), ("Unknown", "cloud"))

# ---------------------------------------------------------------- icons
# Drawn on a 100x100 grid at 4x supersampling, then downscaled.

SS = 4


def _icon_canvas(size):
    s = size * SS
    img = Image.new("L", (s, s), WHITE)
    return img, ImageDraw.Draw(img), s / 100.0


def _circle(d, k, cx, cy, r, fill):
    d.ellipse([(cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k], fill=fill)


def _line(d, k, pts, w):
    d.line([(x * k, y * k) for x, y in pts], fill=BLACK, width=max(1, round(w * k)))
    for x, y in (pts[0], pts[-1]):  # round caps
        _circle(d, k, x, y, w / 2, BLACK)


def _sun(d, k, cx, cy, r, w):
    _circle(d, k, cx, cy, r, BLACK)
    _circle(d, k, cx, cy, r - w, WHITE)
    for i in range(8):
        a = math.radians(i * 45)
        _line(d, k, [(cx + math.cos(a) * (r + 7), cy + math.sin(a) * (r + 7)),
                     (cx + math.cos(a) * (r + 15), cy + math.sin(a) * (r + 15))], w)


def _moon(d, k, cx, cy, r, w):
    # Crescent outline: arc of the main circle outside a cutting circle, plus
    # the cutting circle's arc inside the main circle.
    ox, oy, rr = cx + r * 0.55, cy - r * 0.45, r * 0.85

    def inside(px, py, qx, qy, qr):
        return (px - qx) ** 2 + (py - qy) ** 2 < qr ** 2

    def arc(acx, acy, ar, keep):
        box = [(acx - ar) * k, (acy - ar) * k, (acx + ar) * k, (acy + ar) * k]
        steps = 360
        run = []
        for i in range(steps + 1):
            a = i
            px = acx + ar * math.cos(math.radians(a))
            py = acy + ar * math.sin(math.radians(a))
            if keep(px, py):
                run.append(a)
            elif run:
                d.arc(box, run[0], run[-1], fill=BLACK, width=round(w * k))
                run = []
        if run:
            d.arc(box, run[0], run[-1], fill=BLACK, width=round(w * k))

    arc(cx, cy, r, lambda x, y: not inside(x, y, ox, oy, rr))
    arc(ox, oy, rr, lambda x, y: inside(x, y, cx, cy, r))


def _cloud(d, k, dx=0, dy=0, sc=1.0, w=5):
    # Union of three circles and a base rectangle; outline = outer union minus
    # the same union shrunk by the stroke width.
    circles = [(30, 46, 18), (54, 34, 23), (76, 49, 15)]
    rect = (30, 40, 76, 64)

    def T(x, y):
        return (dx + 50 + (x - 50) * sc), (dy + 50 + (y - 50) * sc)

    for shrink, fill in ((0, BLACK), (w, WHITE)):
        for x, y, r in circles:
            cx, cy = T(x, y)
            _circle(d, k, cx, cy, r * sc - shrink, fill)
        x0, y0 = T(rect[0], rect[1])
        x1, y1 = T(rect[2], rect[3])
        d.rectangle([x0 * k, y0 * k, x1 * k, (y1 - shrink) * k], fill=fill)
    return T


def icon(kind, size, night=False):
    img, d, k = _icon_canvas(size)
    w = 5
    if kind == "clear":
        (_moon if night else _sun)(d, k, 50, 50, 22, w)
    elif kind == "partly":
        if night:
            _moon(d, k, 64, 32, 18, w)
        else:
            _sun(d, k, 64, 34, 15, w)
        _cloud(d, k, dx=-6, dy=8, sc=0.85, w=w)
    elif kind == "fog":
        for i, y in enumerate((36, 50, 64)):
            _line(d, k, [(18 + 8 * (i % 2), y), (82 - 8 * ((i + 1) % 2), y)], w)
    else:
        lift = -8 if kind in ("rain", "showers", "drizzle", "thunder", "snow") else 0
        if kind == "showers":
            (_moon if night else _sun)(d, k, 70, 26, 13, w)
        _cloud(d, k, dy=lift, w=w)
        if kind in ("rain", "showers"):
            for x in (36, 52, 68):
                _line(d, k, [(x, 66), (x - 5, 82)], w)
        elif kind == "drizzle":
            for x in (38, 54, 70):
                _line(d, k, [(x, 68), (x - 2, 74)], w)
        elif kind == "snow":
            for x in (36, 52, 68):
                _circle(d, k, x, 76, 3.5, BLACK)
        elif kind == "thunder":
            pts = [(54, 58), (42, 76), (52, 76), (46, 92), (64, 70), (54, 70), (60, 58)]
            d.polygon([(x * k, y * k) for x, y in pts], fill=BLACK)
    return img.resize((size, size), Image.LANCZOS)

# ---------------------------------------------------------------- layout


def font(name, size):
    return ImageFont.truetype(str(FONTS / f"{name}.otf"), size)


def text(d, xy, s, f, fill=BLACK, anchor="la"):
    d.text(xy, s, font=f, fill=fill, anchor=anchor)


def render(data, now):
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    M = 64
    tz = ZoneInfo(TZ)

    cur = data["current"]
    daily = data["daily"]
    hourly = data["hourly"]
    label, kind = describe(cur["weather_code"])
    night = not cur.get("is_day", 1)

    # Header
    text(d, (M, 56), NAME, font("Inter-SemiBold", 34), anchor="lm")
    text(d, (W - M, 56), f"Updated {now:%H:%M}", font("Inter-Regular", 30), MID, anchor="rm")
    d.line([(M, 104), (W - M, 104)], fill=LIGHT, width=2)

    # Current conditions (left)
    img.paste(icon(kind, 230, night), (M - 10, 140))
    text(d, (M + 250, 255), f"{round(cur['temperature_2m'])}°",
         font("InterDisplay-SemiBold", 210), anchor="lm")
    text(d, (M + 10, 420), label, font("Inter-Medium", 46))
    text(d, (M + 10, 482),
         f"Feels like {round(cur['apparent_temperature'])}° · Humidity {round(cur['relative_humidity_2m'])}%",
         font("Inter-Regular", 28), MID)

    # Today / Tomorrow (right column)
    RX = 730
    text(d, (RX, 150), "Today", font("Inter-Regular", 28), MID)
    text(d, (RX, 186), f"{round(daily['temperature_2m_max'][0])}° / {round(daily['temperature_2m_min'][0])}°",
         font("Inter-SemiBold", 52))
    text(d, (RX, 262), f"{daily['precipitation_probability_max'][0]}% rain",
         font("Inter-Medium", 30))
    text(d, (RX, 300), f"Wind {round(cur['wind_speed_10m'])} km/h", font("Inter-Regular", 28), MID)

    d.line([(RX, 356), (W - M, 356)], fill=LIGHT, width=2)
    text(d, (RX, 376), "Tomorrow", font("Inter-Regular", 28), MID)
    _, tkind = describe(daily["weather_code"][1])
    img.paste(icon(tkind, 84), (RX - 8, 412))
    text(d, (RX + 88, 454), f"{round(daily['temperature_2m_max'][1])}° / {round(daily['temperature_2m_min'][1])}°",
         font("Inter-SemiBold", 40), anchor="lm")
    text(d, (RX, 506), f"{daily['precipitation_probability_max'][1]}% rain", font("Inter-Regular", 28), MID)

    d.line([(M, 572), (W - M, 572)], fill=LIGHT, width=2)

    # Hourly strip: next 7 slots, 3 hours apart, from the next whole hour
    times = [datetime.fromisoformat(t).replace(tzinfo=tz) for t in hourly["time"]]
    start = next((i for i, t in enumerate(times) if t > now), max(0, len(times) - 19))
    idx = [start + 3 * n for n in range(7) if start + 3 * n < len(times)]
    colw = (W - 2 * M) / 7
    for n, i in enumerate(idx):
        cx = M + colw * (n + 0.5)
        text(d, (cx, 612), f"{times[i]:%H:%M}", font("Inter-Regular", 26), MID, anchor="mt")
        _, hk = describe(hourly["weather_code"][i])
        ic = icon(hk, 88, night=not hourly["is_day"][i])
        img.paste(ic, (round(cx - 44), 654))
        text(d, (cx, 756), f"{round(hourly['temperature_2m'][i])}°", font("Inter-SemiBold", 36), anchor="mt")
        text(d, (cx, 804), f"{hourly['precipitation_probability'][i]}%", font("Inter-Regular", 24), MID, anchor="mt")

    d.line([(M, 866), (W - M, 866)], fill=LIGHT, width=2)

    # Date block
    day_f = font("InterDisplay-Bold", 330)
    text(d, (M - 8, 1090), f"{now.day}", day_f, anchor="lm")
    dx = M + d.textlength(f"{now.day}", font=day_f) + 40
    text(d, (dx, 975), f"{now:%A}", font("Inter-Regular", 44), DARK)
    text(d, (dx, 1032), f"{now:%B}", font("InterDisplay-Bold", 86))
    text(d, (dx, 1140), f"{now.year}", font("Inter-Regular", 44), DARK)

    sr = datetime.fromisoformat(daily["sunrise"][0])
    ss = datetime.fromisoformat(daily["sunset"][0])
    d.line([(M, 1300), (W - M, 1300)], fill=LIGHT, width=2)
    text(d, (W / 2, 1352), f"Sunrise {sr:%H:%M}   ·   Sunset {ss:%H:%M}",
         font("Inter-Regular", 32), DARK, anchor="mm")

    # Snap to the Kindle's 16 grey levels
    return img.point(lambda v: round(v / 17) * 17)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true", help="use sample_data.json")
    ap.add_argument("--now", help="override current time (ISO), for previews")
    a = ap.parse_args()
    tz = ZoneInfo(TZ)
    data = json.loads((HERE / "sample_data.json").read_text()) if a.sample else fetch()
    now = datetime.fromisoformat(a.now).replace(tzinfo=tz) if a.now else datetime.now(tz)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    render(data, now).save(OUTPUT)
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()

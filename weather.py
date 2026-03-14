#!/usr/bin/env python3
"""weather.py — Quick weather query via wttr.in and Open-Meteo.

Usage:
    python weather.py                    # Current location (Shenzhen)
    python weather.py Beijing            # Specific city
    python weather.py --forecast 3       # 3-day forecast
    python weather.py --json             # JSON output
    python weather.py --brief            # One-line summary

Supports both wttr.in (no API key) and Open-Meteo (geocoding + forecast).
Output: clean Chinese-friendly text or JSON.
"""

import argparse
import json
import sys
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timedelta

# Fix Windows GBK encoding for stdout
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

DEFAULT_CITY = "Shenzhen"
WTTR_FORMAT = "%l:+%c+%t+%h+%w+%p\n"  # location: icon temp humidity wind precip


def fetch_url(url: str, timeout: int = 10) -> str:
    """Fetch URL with timeout and error handling."""
    req = urllib.request.Request(url, headers={"User-Agent": "weather-cli/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        print(f"HTTP Error {e.code}: {e.reason}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"Network Error: {e.reason}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def wttr_current(city: str) -> str:
    """Get current weather from wttr.in as formatted text."""
    encoded = urllib.parse.quote(city)
    url = f"https://wttr.in/{encoded}?format=4&lang=zh"
    return fetch_url(url).strip()


def wttr_full(city: str, days: int = 1) -> str:
    """Get weather report — delegates to Open-Meteo for clean formatted output."""
    data = open_meteo_forecast(city, days if days > 1 else 1)
    return format_open_meteo(data, days if days > 1 else 1)


def wttr_json(city: str) -> dict:
    """Get weather data as JSON from wttr.in."""
    encoded = urllib.parse.quote(city)
    url = f"https://wttr.in/{encoded}?format=j1"
    raw = fetch_url(url, timeout=15)
    return json.loads(raw)


def open_meteo_forecast(city: str, days: int = 3) -> dict:
    """Get forecast from Open-Meteo (free, no API key)."""
    # Step 1: Geocode city name
    geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city)}&count=1&language=zh"
    geo_raw = fetch_url(geo_url)
    geo = json.loads(geo_raw)

    if "results" not in geo or not geo["results"]:
        print(f"City not found: {city}", file=sys.stderr)
        sys.exit(1)

    loc = geo["results"][0]
    lat, lon = loc["latitude"], loc["longitude"]
    city_name = loc.get("name", city)

    # Step 2: Fetch forecast
    forecast_url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={lat}&longitude={lon}"
        f"&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weathercode,windspeed_10m_max"
        f"&timezone=Asia%2FShanghai"
        f"&forecast_days={days}"
    )
    forecast_raw = fetch_url(forecast_url)
    forecast = json.loads(forecast_raw)

    return {"city": city_name, "location": loc, "forecast": forecast}


# WMO weather codes to Chinese descriptions
WMO_CODES = {
    0: "晴", 1: "大部晴", 2: "多云", 3: "阴天",
    45: "雾", 48: "冻雾",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨",
    71: "小雪", 73: "中雪", 75: "大雪",
    80: "阵雨", 81: "中阵雨", 82: "大阵雨",
    85: "小阵雪", 86: "大阵雪",
    95: "雷暴", 96: "雷暴+冰雹", 99: "强雷暴+冰雹",
}


def format_open_meteo(data: dict, days: int) -> str:
    """Format Open-Meteo data into readable Chinese text."""
    city = data["city"]
    daily = data["forecast"]["daily"]
    lines = [f"📍 {city} 未来{days}天天气预报", ""]

    for i in range(len(daily["time"])):
        date = daily["time"][i]
        tmax = daily["temperature_2m_max"][i]
        tmin = daily["temperature_2m_min"][i]
        precip = daily["precipitation_sum"][i]
        code = daily["weathercode"][i]
        wind = daily["windspeed_10m_max"][i]
        weather = WMO_CODES.get(code, f"代码{code}")

        # Parse date
        try:
            dt = datetime.strptime(date, "%Y-%m-%d")
            weekdays = "一二三四五六日"
            day_str = f"{dt.month}/{dt.day} 周{weekdays[dt.weekday()]}"
        except:
            day_str = date

        precip_str = f" 降水{precip}mm" if precip > 0 else ""
        lines.append(f"  {day_str}: {weather} {tmin}~{tmax}°C 风速{wind}km/h{precip_str}")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Weather query (wttr.in + Open-Meteo)")
    parser.add_argument("city", nargs="?", default=DEFAULT_CITY, help="City name")
    parser.add_argument("--forecast", "-f", type=int, default=0, help="Forecast days (1-7)")
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")
    parser.add_argument("--brief", "-b", action="store_true", help="One-line summary")
    parser.add_argument("--source", "-s", choices=["wttr", "meteo"], default="wttr",
                        help="Data source (default: wttr)")
    args = parser.parse_args()

    if args.brief:
        print(wttr_current(args.city))
    elif args.json:
        if args.source == "meteo":
            data = open_meteo_forecast(args.city, args.forecast or 3)
        else:
            data = wttr_json(args.city)
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif args.forecast > 0:
        if args.source == "meteo" or args.forecast > 3:
            data = open_meteo_forecast(args.city, min(args.forecast, 7))
            print(format_open_meteo(data, args.forecast))
        else:
            print(wttr_full(args.city, args.forecast))
    else:
        # Default: brief current + 3-day from Open-Meteo
        print(wttr_current(args.city))
        print()
        data = open_meteo_forecast(args.city, 3)
        print(format_open_meteo(data, 3))


if __name__ == "__main__":
    main()

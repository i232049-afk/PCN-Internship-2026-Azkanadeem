"""
collect_weather.py
==================
Fetches historical weather data from Open-Meteo API (free, no API key needed)
for Pakistan and neighbouring countries: India, Afghanistan, Iran, China.

Run:
    python collect_weather.py

Output:
    data/weather_data.json  — raw API responses
    data/events.csv         — processed weather events
"""

import requests
import json
import csv
import os
import time
from datetime import datetime, timedelta
from tqdm import tqdm

# ── Locations ──────────────────────────────────────────────────────────────────
# Representative cities/districts per country
LOCATIONS = {
    "Pakistan": [
        {"name": "Lahore",       "district": "Lahore",       "lat": 31.5497, "lon": 74.3436},
        {"name": "Karachi",      "district": "Karachi",      "lat": 24.8607, "lon": 67.0011},
        {"name": "Islamabad",    "district": "Islamabad",    "lat": 33.6844, "lon": 73.0479},
        {"name": "Peshawar",     "district": "Peshawar",     "lat": 34.0151, "lon": 71.5249},
        {"name": "Quetta",       "district": "Quetta",       "lat": 30.1798, "lon": 66.9750},
        {"name": "Multan",       "district": "Multan",       "lat": 30.1575, "lon": 71.5249},
        {"name": "Faisalabad",   "district": "Faisalabad",   "lat": 31.4504, "lon": 73.1350},
        {"name": "Hyderabad",    "district": "Hyderabad",    "lat": 25.3960, "lon": 68.3578},
        {"name": "Sukkur",       "district": "Sukkur",       "lat": 27.7052, "lon": 68.8574},
        {"name": "Gilgit",       "district": "Gilgit",       "lat": 35.9220, "lon": 74.3087},
    ],
    "India": [
        {"name": "Amritsar",     "district": "Amritsar",     "lat": 31.6340, "lon": 74.8723},
        {"name": "New Delhi",    "district": "Delhi",        "lat": 28.6139, "lon": 77.2090},
        {"name": "Jaipur",       "district": "Jaipur",       "lat": 26.9124, "lon": 75.7873},
        {"name": "Mumbai",       "district": "Mumbai",       "lat": 19.0760, "lon": 72.8777},
        {"name": "Kolkata",      "district": "Kolkata",      "lat": 22.5726, "lon": 88.3639},
    ],
    "Afghanistan": [
        {"name": "Kabul",        "district": "Kabul",        "lat": 34.5260, "lon": 69.1776},
        {"name": "Kandahar",     "district": "Kandahar",     "lat": 31.6289, "lon": 65.7372},
        {"name": "Jalalabad",    "district": "Nangarhar",    "lat": 34.4300, "lon": 70.4500},
        {"name": "Herat",        "district": "Herat",        "lat": 34.3529, "lon": 62.2040},
    ],
    "Iran": [
        {"name": "Tehran",       "district": "Tehran",       "lat": 35.6892, "lon": 51.3890},
        {"name": "Mashhad",      "district": "Mashhad",      "lat": 36.2605, "lon": 59.6168},
        {"name": "Zahedan",      "district": "Zahedan",      "lat": 29.4963, "lon": 60.8629},
        {"name": "Ahvaz",        "district": "Ahvaz",        "lat": 31.3183, "lon": 48.6706},
    ],
    "China": [
        {"name": "Kashgar",      "district": "Kashgar",      "lat": 39.4704, "lon": 75.9895},
        {"name": "Urumqi",       "district": "Urumqi",       "lat": 43.8256, "lon": 87.6168},
        {"name": "Hotan",        "district": "Hotan",        "lat": 37.1167, "lon": 79.9167},
    ],
}

# ── API Config ─────────────────────────────────────────────────────────────────
BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
START_DATE = "2020-01-01"
END_DATE   = "2023-12-31"

DAILY_VARS = [
    "temperature_2m_max",
    "temperature_2m_min",
    "temperature_2m_mean",
    "precipitation_sum",
    "windspeed_10m_max",
    "weathercode",
]

# WMO weather codes → event type mapping
WMO_EVENT_MAP = {
    range(0,  3):  "Clear",
    range(3,  4):  "Overcast",
    range(45, 50): "Fog",
    range(51, 60): "Drizzle",
    range(61, 70): "Rain",
    range(71, 78): "Snow",
    range(80, 83): "Rain Shower",
    range(85, 87): "Snow Shower",
    range(95, 97): "Storm",
    range(99,100): "Hailstorm",
}

def wmo_to_event(code):
    for r, label in WMO_EVENT_MAP.items():
        if code in r:
            return label
    return "Unknown"

def classify_event(row):
    """Classify a daily row into a weather event type with severity."""
    events = []
    sev    = "Normal"

    precip = row.get("precipitation_sum", 0) or 0
    tmax   = row.get("temperature_2m_max", 0) or 0
    tmin   = row.get("temperature_2m_min", 0) or 0
    wind   = row.get("windspeed_10m_max", 0)  or 0
    wcode  = row.get("weathercode", 0)        or 0

    # Rainfall event
    if precip >= 50:
        events.append("Flood")
        sev = "Extreme"
    elif precip >= 20:
        events.append("Heavy Rain")
        sev = "High"
    elif precip >= 5:
        events.append("Rainfall Event")
        sev = "Moderate"

    # Temperature extremes
    if tmax >= 45:
        events.append("Heatwave")
        sev = "Extreme"
    elif tmax >= 40:
        events.append("Heat Event")
        sev = max(sev, "High") if sev != "Extreme" else sev

    if tmin <= -5:
        events.append("Cold Wave")
        sev = "Extreme"

    # Wind
    if wind >= 60:
        events.append("Storm")
        sev = "Extreme"
    elif wind >= 40:
        events.append("Wind Event")

    # WMO code catch-all
    base = wmo_to_event(wcode)
    if base not in ("Clear", "Overcast", "Unknown") and not events:
        events.append(base)

    if not events:
        return None, "Normal"
    return events, sev


def fetch_location(loc, country, max_retries=4):
    """Fetch daily data for one location from Open-Meteo archive API.
       Retries with exponential backoff on 429 (rate limit) errors."""
    params = {
        "latitude":   loc["lat"],
        "longitude":  loc["lon"],
        "start_date": START_DATE,
        "end_date":   END_DATE,
        "daily":      ",".join(DAILY_VARS),
        "timezone":   "auto",
    }
    wait = 5
    for attempt in range(max_retries):
        try:
            r = requests.get(BASE_URL, params=params, timeout=30)
            if r.status_code == 429:
                print(f"  [RATE LIMIT] {loc['name']} — waiting {wait}s (attempt {attempt+1}/{max_retries})")
                time.sleep(wait)
                wait *= 2
                continue
            r.raise_for_status()
            data = r.json()
            data["_meta"] = {
                "city":     loc["name"],
                "district": loc["district"],
                "country":  country,
                "lat":      loc["lat"],
                "lon":      loc["lon"],
            }
            return data
        except Exception as e:
            print(f"  [WARN] Failed {loc['name']}: {e}")
            return None
    print(f"  [FAILED] {loc['name']} — gave up after {max_retries} retries")
    return None


def parse_to_events(raw):
    """Convert raw API response into list of weather event dicts."""
    meta   = raw["_meta"]
    daily  = raw.get("daily", {})
    dates  = daily.get("time", [])
    events = []

    for i, date in enumerate(dates):
        row = {v: (daily[v][i] if daily.get(v) else None) for v in DAILY_VARS}
        event_types, severity = classify_event(row)
        if not event_types:
            continue

        for etype in event_types:
            events.append({
                "date":          date,
                "city":          meta["city"],
                "district":      meta["district"],
                "country":       meta["country"],
                "lat":           meta["lat"],
                "lon":           meta["lon"],
                "event_type":    etype,
                "severity":      severity,
                "precipitation": row.get("precipitation_sum"),
                "temp_max":      row.get("temperature_2m_max"),
                "temp_min":      row.get("temperature_2m_min"),
                "temp_mean":     row.get("temperature_2m_mean"),
                "windspeed_max": row.get("windspeed_10m_max"),
                "weathercode":   row.get("weathercode"),
            })
    return events


def main():
    os.makedirs("data", exist_ok=True)
    all_raw    = []
    all_events = []

    total_locs = sum(len(v) for v in LOCATIONS.values())
    print(f"Fetching weather data for {total_locs} locations across 5 countries…\n")

    with tqdm(total=total_locs, unit="loc") as pbar:
        for country, locs in LOCATIONS.items():
            for loc in locs:
                pbar.set_description(f"{country} / {loc['name']}")
                raw = fetch_location(loc, country)
                if raw:
                    all_raw.append(raw)
                    all_events.extend(parse_to_events(raw))
                time.sleep(2.0)   # polite rate limiting — Open-Meteo throttles fast bursts
                pbar.update(1)

    # Save raw JSON
    raw_path = "data/weather_data.json"
    with open(raw_path, "w") as f:
        json.dump(all_raw, f, indent=2)
    print(f"\n✓ Raw data saved  → {raw_path}")

    # Save events CSV
    if all_events:
        csv_path = "data/events.csv"
        with open(csv_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=all_events[0].keys())
            writer.writeheader()
            writer.writerows(all_events)
        print(f"✓ Events CSV saved → {csv_path}")
        print(f"  Total events extracted: {len(all_events)}")
    else:
        print("  [WARN] No events extracted.")


if __name__ == "__main__":
    main()

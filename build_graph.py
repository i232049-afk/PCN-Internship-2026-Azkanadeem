"""
build_graph.py
==============
Reads data/events.csv and constructs the Weather Intelligence Knowledge Graph
in Neo4j using the official Python driver.

Node labels:
    Country, Location, RainfallEvent, TemperatureEvent, HeatWave,
    Drought, Flood, Storm, WindEvent, ClimateIndicator, Date, TimeWindow

Relationships:
    OCCURRED_IN, CAUSED, PRECEDED, FOLLOWED, ASSOCIATED_WITH,
    AFFECTED, UPSTREAM_OF

Run AFTER collect_weather.py:
    python build_graph.py
"""

import os
import csv
import json
import time
from collections import defaultdict
from dotenv import load_dotenv
from neo4j import GraphDatabase
from tqdm import tqdm

load_dotenv()

NEO4J_URI      = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")

# Map event_type string → Neo4j label
EVENT_LABEL_MAP = {
    "Flood":          "Flood",
    "Heavy Rain":     "RainfallEvent",
    "Rainfall Event": "RainfallEvent",
    "Heatwave":       "Heatwave",
    "Heat Event":     "TemperatureEvent",
    "Cold Wave":      "TemperatureEvent",
    "Storm":          "Storm",
    "Wind Event":     "WindEvent",
    "Rain":           "RainfallEvent",
    "Snow":           "TemperatureEvent",
    "Fog":            "ClimateIndicator",
    "Drizzle":        "RainfallEvent",
    "Rain Shower":    "RainfallEvent",
    "Snow Shower":    "TemperatureEvent",
    "Hailstorm":      "Storm",
}

# Countries that are "upstream" of Pakistan (weather systems travel downstream)
UPSTREAM_COUNTRIES = {"Afghanistan", "Iran", "India", "China"}


class GraphBuilder:
    def __init__(self, uri, user, password):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self):
        self.driver.close()

    def clear_graph(self):
        with self.driver.session() as s:
            s.run("MATCH (n) DETACH DELETE n")
        print("✓ Cleared existing graph")

    def create_constraints(self):
        constraints = [
            "CREATE CONSTRAINT IF NOT EXISTS FOR (c:Country)  REQUIRE c.name IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (l:Location) REQUIRE l.name IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (d:Date)     REQUIRE d.value IS UNIQUE",
            "CREATE CONSTRAINT IF NOT EXISTS FOR (t:TimeWindow) REQUIRE t.id IS UNIQUE",
        ]
        with self.driver.session() as s:
            for c in constraints:
                s.run(c)
        print("✓ Constraints created")

    # ── Node creators ──────────────────────────────────────────────────────────

    def merge_country(self, name):
        with self.driver.session() as s:
            s.run(
                "MERGE (c:Country {name: $name})",
                name=name
            )

    def merge_location(self, city, district, country, lat, lon):
        with self.driver.session() as s:
            s.run("""
                MERGE (l:Location {name: $city})
                SET l.district = $district,
                    l.country  = $country,
                    l.lat      = $lat,
                    l.lon      = $lon
                WITH l
                MATCH (c:Country {name: $country})
                MERGE (l)-[:LOCATED_IN]->(c)
            """, city=city, district=district, country=country, lat=lat, lon=lon)

    def merge_date(self, date_str):
        parts = date_str.split("-")
        with self.driver.session() as s:
            s.run("""
                MERGE (d:Date {value: $date})
                SET d.year  = $year,
                    d.month = $month,
                    d.day   = $day
            """, date=date_str,
                 year=int(parts[0]),
                 month=int(parts[1]),
                 day=int(parts[2]))

    def create_event_node(self, event_id, label, row):
        query = f"""
            MERGE (e:{label} {{event_id: $event_id}})
            SET e.event_type    = $event_type,
                e.severity      = $severity,
                e.precipitation = $precipitation,
                e.temp_max      = $temp_max,
                e.temp_min      = $temp_min,
                e.windspeed_max = $windspeed_max,
                e.date          = $date,
                e.city          = $city,
                e.country       = $country
        """
        with self.driver.session() as s:
            s.run(query,
                event_id      = event_id,
                event_type    = row["event_type"],
                severity      = row["severity"],
                precipitation = float(row["precipitation"]) if row["precipitation"] else None,
                temp_max      = float(row["temp_max"])      if row["temp_max"]      else None,
                temp_min      = float(row["temp_min"])      if row["temp_min"]      else None,
                windspeed_max = float(row["windspeed_max"]) if row["windspeed_max"] else None,
                date          = row["date"],
                city          = row["city"],
                country       = row["country"],
            )

    # ── Relationship creators ──────────────────────────────────────────────────

    def link_event_to_location(self, event_id, city):
        with self.driver.session() as s:
            s.run("""
                MATCH (e {event_id: $event_id})
                MATCH (l:Location {name: $city})
                MERGE (e)-[:OCCURRED_IN]->(l)
            """, event_id=event_id, city=city)

    def link_event_to_date(self, event_id, date_str):
        with self.driver.session() as s:
            s.run("""
                MATCH (e {event_id: $event_id})
                MATCH (d:Date {value: $date})
                MERGE (e)-[:OCCURRED_ON]->(d)
            """, event_id=event_id, date=date_str)

    def link_event_affected_location(self, event_id, city):
        with self.driver.session() as s:
            s.run("""
                MATCH (e {event_id: $event_id})
                MATCH (l:Location {name: $city})
                MERGE (e)-[:AFFECTED]->(l)
            """, event_id=event_id, city=city)

    def create_preceded_followed(self, events_by_location):
        """For each location, link consecutive events with PRECEDED/FOLLOWED."""
        print("  Creating temporal PRECEDED/FOLLOWED relationships…")
        with self.driver.session() as s:
            for city, evts in tqdm(events_by_location.items(), desc="  Temporal links"):
                evts_sorted = sorted(evts, key=lambda x: x["date"])
                for i in range(len(evts_sorted) - 1):
                    a = evts_sorted[i]["event_id"]
                    b = evts_sorted[i+1]["event_id"]
                    s.run("""
                        MATCH (a {event_id: $a})
                        MATCH (b {event_id: $b})
                        MERGE (a)-[:PRECEDED]->(b)
                        MERGE (b)-[:FOLLOWED]->(a)
                    """, a=a, b=b)

    def create_upstream_of(self, events):
        """Link extreme events in neighbouring countries to Pakistan events
           on the same or nearby date (within 7 days)."""
        print("  Creating UPSTREAM_OF relationships…")
        pak_events      = [e for e in events if e["country"] == "Pakistan"]
        upstream_events = [e for e in events if e["country"] in UPSTREAM_COUNTRIES
                           and e["severity"] in ("High", "Extreme")]

        # Index Pakistan events by date
        pak_by_date = defaultdict(list)
        for pe in pak_events:
            pak_by_date[pe["date"]].append(pe)

        count = 0
        with self.driver.session() as s:
            for ue in tqdm(upstream_events, desc="  UPSTREAM_OF links"):
                ue_date = ue["date"]
                # Look 0–7 days forward in Pakistan events
                for offset in range(0, 8):
                    from datetime import datetime, timedelta
                    target_date = (datetime.strptime(ue_date, "%Y-%m-%d")
                                   + timedelta(days=offset)).strftime("%Y-%m-%d")
                    for pe in pak_by_date.get(target_date, []):
                        if pe["event_type"] == ue["event_type"] or \
                           ("Rain" in pe["event_type"] and "Rain" in ue["event_type"]):
                            s.run("""
                                MATCH (u {event_id: $uid})
                                MATCH (p {event_id: $pid})
                                MERGE (u)-[r:UPSTREAM_OF]->(p)
                                SET r.lag_days = $lag
                            """, uid=ue["event_id"], pid=pe["event_id"], lag=offset)
                            count += 1
        print(f"  Created {count} UPSTREAM_OF relationships")

    def create_climate_indicators(self):
        """Create aggregate ClimateIndicator nodes (monthly summaries per location)."""
        print("  Creating ClimateIndicator nodes…")
        with self.driver.session() as s:
            s.run("""
                MATCH (e:RainfallEvent)-[:OCCURRED_IN]->(l:Location)
                WITH l, e.date[0..7] AS month, sum(e.precipitation) AS total_precip,
                     count(e) AS event_count
                MERGE (ci:ClimateIndicator {id: l.name + '_rainfall_' + month})
                SET ci.location     = l.name,
                    ci.month        = month,
                    ci.indicator    = 'Monthly Rainfall',
                    ci.value        = total_precip,
                    ci.event_count  = event_count
                MERGE (ci)-[:ASSOCIATED_WITH]->(l)
            """)

    def create_drought_nodes(self, events):
        """Identify drought periods: months with zero rainfall in normally-rainy locations."""
        print("  Detecting drought periods…")
        # Build monthly rainfall per city
        monthly = defaultdict(float)
        for e in events:
            if "Rain" in e["event_type"] or e["event_type"] == "Flood":
                key = (e["city"], e["date"][:7])  # YYYY-MM
                monthly[key] += float(e["precipitation"] or 0)

        # All city-months
        city_months = defaultdict(set)
        for e in events:
            city_months[e["city"]].add(e["date"][:7])

        drought_count = 0
        with self.driver.session() as s:
            for city, months in city_months.items():
                for month in months:
                    if monthly.get((city, month), 0) < 1.0:
                        drought_id = f"drought_{city}_{month}"
                        s.run("""
                            MERGE (d:Drought {event_id: $did})
                            SET d.city       = $city,
                                d.month      = $month,
                                d.event_type = 'Drought',
                                d.severity   = 'High',
                                d.country    = (MATCH (l:Location {name: $city}) RETURN l.country LIMIT 1)
                            WITH d
                            MATCH (l:Location {name: $city})
                            MERGE (d)-[:OCCURRED_IN]->(l)
                            MERGE (d)-[:AFFECTED]->(l)
                        """, did=drought_id, city=city, month=month)
                        drought_count += 1
        print(f"  Created {drought_count} Drought nodes")

    def create_time_windows(self):
        """Create TimeWindow nodes per year-month."""
        with self.driver.session() as s:
            s.run("""
                MATCH (d:Date)
                WITH DISTINCT d.year AS y, d.month AS m
                MERGE (tw:TimeWindow {id: toString(y) + '-' + toString(m)})
                SET tw.year = y, tw.month = m
            """)

    def get_stats(self):
        with self.driver.session() as s:
            nodes = s.run("MATCH (n) RETURN count(n) AS c").single()["c"]
            rels  = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
            labels = s.run("CALL db.labels() YIELD label RETURN collect(label) AS l").single()["l"]
        return nodes, rels, labels


def load_events(path="data/events.csv"):
    events = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            events.append(row)
    return events


def main():
    if not os.path.exists("data/events.csv"):
        print("ERROR: data/events.csv not found. Run collect_weather.py first.")
        return

    print("Loading events…")
    events = load_events()
    print(f"  {len(events)} events loaded\n")

    gb = GraphBuilder(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)
    gb.clear_graph()
    gb.create_constraints()

    # ── Phase 1: Countries & Locations ────────────────────────────────────────
    print("\nPhase 1 — Building Countries & Locations…")
    seen_countries = set()
    seen_cities    = set()
    for row in events:
        if row["country"] not in seen_countries:
            gb.merge_country(row["country"])
            seen_countries.add(row["country"])
        if row["city"] not in seen_cities:
            gb.merge_location(row["city"], row["district"],
                              row["country"],
                              float(row["lat"]), float(row["lon"]))
            seen_cities.add(row["city"])
    print(f"  {len(seen_countries)} countries, {len(seen_cities)} locations created")

    # ── Phase 2: Date nodes ───────────────────────────────────────────────────
    print("\nPhase 2 — Building Date nodes…")
    seen_dates = {row["date"] for row in events}
    for d in tqdm(seen_dates, desc="  Dates"):
        gb.merge_date(d)

    # ── Phase 3: Event nodes ──────────────────────────────────────────────────
    print("\nPhase 3 — Building Event nodes…")
    events_by_location = defaultdict(list)
    for i, row in enumerate(tqdm(events, desc="  Events")):
        event_id = f"evt_{i}"
        row["event_id"] = event_id
        label = EVENT_LABEL_MAP.get(row["event_type"], "ClimateIndicator")
        gb.create_event_node(event_id, label, row)
        gb.link_event_to_location(event_id, row["city"])
        gb.link_event_to_date(event_id, row["date"])
        gb.link_event_affected_location(event_id, row["city"])
        events_by_location[row["city"]].append(row)
        if i > 0 and i % 500 == 0:
            time.sleep(1.5)

    # ── Phase 4: Temporal relationships ───────────────────────────────────────
    print("\nPhase 4 — Temporal relationships…")
    gb.create_preceded_followed(events_by_location)

    # ── Phase 5: Cross-border UPSTREAM_OF ────────────────────────────────────
    print("\nPhase 5 — Cross-border UPSTREAM_OF…")
    gb.create_upstream_of(events)

    # ── Phase 6: Climate indicators & time windows ────────────────────────────
    print("\nPhase 6 — Climate indicators & TimeWindows…")
    gb.create_climate_indicators()
    gb.create_time_windows()

    # ── Summary ───────────────────────────────────────────────────────────────
    nodes, rels, labels = gb.get_stats()
    print(f"""
╔══════════════════════════════════════════╗
║   GRAPH CONSTRUCTION COMPLETE            ║
╠══════════════════════════════════════════╣
║  Nodes         : {nodes:<24} ║
║  Relationships : {rels:<24} ║
╚══════════════════════════════════════════╝

Node labels: {', '.join(sorted(labels))}
""")

    gb.close()


if __name__ == "__main__":
    main()
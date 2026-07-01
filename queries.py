

import os
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI      = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")


class QueryRunner:
    def __init__(self, uri, user, password):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self):
        self.driver.close()

    def run(self, cypher, **params):
        with self.driver.session() as s:
            return list(s.run(cypher, **params))

    #  Q1: Highest rainfall districts 
    def q1_highest_rainfall(self):
        print("\n" + "═"*60)
        print("Q1 — Districts with the Highest Total Rainfall")
        print("═"*60)
        results = self.run("""
            MATCH (e:RainfallEvent)-[:OCCURRED_IN]->(l:Location)
            WHERE e.precipitation IS NOT NULL
            WITH l.district AS district, l.country AS country,
                 sum(e.precipitation) AS total_mm,
                 count(e)             AS event_count
            ORDER BY total_mm DESC
            LIMIT 15
            RETURN district, country, round(total_mm) AS total_mm, event_count
        """)
        if not results:
            print("  (no data)")
            return
        print(f"  {'District':<25} {'Country':<15} {'Total mm':>10} {'Events':>8}")
        print(f"  {'-'*25} {'-'*15} {'-'*10} {'-'*8}")
        for r in results:
            print(f"  {r['district']:<25} {r['country']:<15} {r['total_mm']:>10} {r['event_count']:>8}")

    #  Q2: Multiple extreme events 
    def q2_multiple_extremes(self):
        print("\n" + "═"*60)
        print("Q2 — Regions with Multiple Extreme Weather Events")
        print("═"*60)
        results = self.run("""
            MATCH (e)-[:OCCURRED_IN]->(l:Location)
            WHERE e.severity IN ['Extreme', 'High']
            WITH l.name AS city, l.country AS country,
                 collect(DISTINCT e.event_type) AS event_types,
                 count(e) AS extreme_count
            WITH city, country, event_types, extreme_count
            WHERE extreme_count >= 3
            RETURN city, country, extreme_count, event_types
            ORDER BY extreme_count DESC
            LIMIT 15
        """)
        if not results:
            print("  (no data)")
            return
        print(f"  {'City':<20} {'Country':<15} {'Extreme Events':>15}  Types")
        print(f"  {'-'*20} {'-'*15} {'-'*15}  {'-'*30}")
        for r in results:
            types = ', '.join(r['event_types'][:3])
            print(f"  {r['city']:<20} {r['country']:<15} {r['extreme_count']:>15}  {types}")

    #  Q3: Co-occurring weather patterns 
    def q3_cooccurring_patterns(self):
        print("\n" + "═"*60)
        print("Q3 — Weather Patterns that Frequently Co-occur")
        print("═"*60)
        results = self.run("""
            MATCH (e1)-[:OCCURRED_IN]->(l:Location)
            MATCH (e2)-[:OCCURRED_IN]->(l)
            WHERE e1.date = e2.date
              AND elementId(e1) < elementId(e2)
              AND e1.event_type <> e2.event_type
            WITH e1.event_type AS type_a, e2.event_type AS type_b,
                 count(*) AS co_occurrences
            ORDER BY co_occurrences DESC
            LIMIT 10
            RETURN type_a, type_b, co_occurrences
        """)
        if not results:
            print("  (no data)")
            return
        print(f"  {'Pattern A':<22} {'Pattern B':<22} {'Co-occurrences':>15}")
        print(f"  {'-'*22} {'-'*22} {'-'*15}")
        for r in results:
            print(f"  {r['type_a']:<22} {r['type_b']:<22} {r['co_occurrences']:>15}")

    #  Q4: Increasing trend indicators 
    def q4_increasing_trends(self):
        print("\n" + "═"*60)
        print("Q4 — Climate Indicators Showing Increasing Trends (2020–2023)")
        print("═"*60)
        results = self.run("""
            MATCH (e)-[:OCCURRED_IN]->(l:Location)
            WHERE e.date IS NOT NULL AND valueType(e.date) = 'STRING'
            WITH l.country AS country,
                 e.event_type AS event_type,
                 toInteger(e.date[0..4]) AS year,
                 count(e) AS yearly_count
            WITH country, event_type,
                 collect({year: year, count: yearly_count}) AS yearly_data
            WHERE size(yearly_data) >= 3
            UNWIND yearly_data AS yd
            WITH country, event_type,
                 sum(yd.year * yd.count) AS xy_sum,
                 sum(yd.year)            AS x_sum,
                 sum(yd.count)           AS y_sum,
                 sum(yd.year * yd.year)  AS x2_sum,
                 count(yd)               AS n
            WITH country, event_type,
                 (n * xy_sum - x_sum * y_sum) AS numerator,
                 (n * x2_sum - x_sum * x_sum) AS denominator
            WHERE denominator <> 0
            WITH country, event_type,
                 toFloat(numerator) / toFloat(denominator) AS slope
            WHERE slope > 0.5
            RETURN country, event_type, round(slope * 100) / 100 AS slope_per_year
            ORDER BY slope_per_year DESC
            LIMIT 12
        """)
        if not results:
            print("  (no data)")
            return
        print(f"  {'Country':<15} {'Indicator':<22} {'Slope (events/yr)':>18}")
        print(f"  {'-'*15} {'-'*22} {'-'*18}")
        for r in results:
            print(f"  {r['country']:<15} {r['event_type']:<22} {r['slope_per_year']:>18}")

    #  Q5: Most vulnerable districts 
    def q5_vulnerable_districts(self):
        print("\n" + "═"*60)
        print("Q5 — Districts Most Vulnerable to Extreme Weather")
        print("═"*60)
        results = self.run("""
            MATCH (e)-[:AFFECTED]->(l:Location)
            WHERE e.severity IN ['Extreme', 'High']
            WITH l.name AS city, l.district AS district,
                 l.country AS country,
                 count(e)  AS extreme_events,
                 collect(DISTINCT e.event_type) AS hazard_types
            ORDER BY extreme_events DESC
            LIMIT 12
            RETURN city, district, country, extreme_events,
                   size(hazard_types) AS hazard_diversity,
                   hazard_types
        """)
        if not results:
            print("  (no data)")
            return
        print(f"  {'City':<18} {'Country':<14} {'Extreme':>8} {'Hazard Types':>13}  Examples")
        print(f"  {'-'*18} {'-'*14} {'-'*8} {'-'*13}  {'-'*25}")
        for r in results:
            types = ', '.join(r['hazard_types'][:2])
            print(f"  {r['city']:<18} {r['country']:<14} {r['extreme_events']:>8} "
                  f"{r['hazard_diversity']:>13}  {types}")

    #  Q6: Upstream cross-border lag 
    def q6_upstream_lag(self):
        print("\n" + "═"*60)
        print("Q6 — Cross-Border Upstream Events Preceding Pakistan Events")
        print("═"*60)
        results = self.run("""
            MATCH (upstream)-[r:UPSTREAM_OF]->(pak_event)-[:OCCURRED_IN]->(l:Location)
            WHERE l.country = 'Pakistan'
            MATCH (upstream)-[:OCCURRED_IN]->(ul:Location)
            WITH ul.country AS upstream_country,
                 upstream.event_type AS event_type,
                 avg(r.lag_days) AS avg_lag,
                 count(r)        AS link_count
            ORDER BY link_count DESC
            LIMIT 12
            RETURN upstream_country, event_type,
                   round(avg_lag * 10) / 10 AS avg_lag_days,
                   link_count
        """)
        if not results:
            print("  (no UPSTREAM_OF data — may need more extreme events in dataset)")
            return
        print(f"  {'Upstream Country':<18} {'Event Type':<22} {'Avg Lag (days)':>15} {'Links':>7}")
        print(f"  {'-'*18} {'-'*22} {'-'*15} {'-'*7}")
        for r in results:
            print(f"  {r['upstream_country']:<18} {r['event_type']:<22} "
                  f"{r['avg_lag_days']:>15} {r['link_count']:>7}")

    def run_all(self):
        print("\n" + "█"*60)
        print("  WEATHER INTELLIGENCE KG — ANALYTICAL QUERIES")
        print("█"*60)
        self.q1_highest_rainfall()
        self.q2_multiple_extremes()
        self.q3_cooccurring_patterns()
        self.q4_increasing_trends()
        self.q5_vulnerable_districts()
        self.q6_upstream_lag()
        print("\n" + "═"*60)
        print("  All queries complete.")
        print("═"*60 + "\n")


if __name__ == "__main__":
    qr = QueryRunner(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)
    try:
        qr.run_all()
    finally:
        qr.close()

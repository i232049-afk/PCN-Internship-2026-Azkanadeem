"""
export_sample.py
================
Exports a sample of the knowledge graph as CSV files for the technical report
and submission. Run after build_graph.py.

    python export_sample.py

Output:
    data/sample_nodes.csv
    data/sample_relationships.csv
    data/graph_schema.json
"""

import os
import csv
import json
from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()

NEO4J_URI      = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
NEO4J_USER     = os.getenv("NEO4J_USER",     "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "password")


def export(uri, user, password):
    driver = GraphDatabase.driver(uri, auth=(user, password))
    os.makedirs("data", exist_ok=True)

    with driver.session() as s:

        # ── Node sample ───────────────────────────────────────────────────────
        nodes_result = s.run("""
            MATCH (n)
            RETURN labels(n)[0] AS label,
                   coalesce(n.name, n.event_id, n.value, n.id) AS id,
                   n.country AS country,
                   n.city    AS city,
                   n.event_type AS event_type,
                   n.severity   AS severity,
                   n.date       AS date
            LIMIT 500
        """)
        nodes = [dict(r) for r in nodes_result]

        # ── Relationship sample ───────────────────────────────────────────────
        rels_result = s.run("""
            MATCH (a)-[r]->(b)
            RETURN labels(a)[0] AS from_label,
                   coalesce(a.name, a.event_id, a.value) AS from_id,
                   type(r) AS relationship,
                   labels(b)[0] AS to_label,
                   coalesce(b.name, b.event_id, b.value) AS to_id,
                   r.lag_days AS lag_days
            LIMIT 1000
        """)
        rels = [dict(r) for r in rels_result]

        # ── Schema ────────────────────────────────────────────────────────────
        label_counts = s.run("""
            CALL apoc.meta.stats()
            YIELD labels
            RETURN labels
        """)
        try:
            lc = label_counts.single()["labels"]
        except Exception:
            lc = {}
            for label in ["Country","Location","RainfallEvent","TemperatureEvent",
                          "Heatwave","Storm","Flood","WindEvent","Drought",
                          "ClimateIndicator","Date","TimeWindow"]:
                count = s.run(f"MATCH (n:{label}) RETURN count(n) AS c").single()["c"]
                lc[label] = count

        rel_counts = {}
        for rel in ["OCCURRED_IN","AFFECTED","PRECEDED","FOLLOWED",
                    "UPSTREAM_OF","ASSOCIATED_WITH","LOCATED_IN","OCCURRED_ON"]:
            count = s.run(f"MATCH ()-[r:{rel}]->() RETURN count(r) AS c").single()["c"]
            rel_counts[rel] = count

    driver.close()

    # Write nodes CSV
    nodes_path = "data/sample_nodes.csv"
    if nodes:
        with open(nodes_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=nodes[0].keys())
            w.writeheader()
            w.writerows(nodes)
        print(f"✓ Nodes sample → {nodes_path}  ({len(nodes)} rows)")

    # Write rels CSV
    rels_path = "data/sample_relationships.csv"
    if rels:
        with open(rels_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=rels[0].keys())
            w.writeheader()
            w.writerows(rels)
        print(f"✓ Relationships sample → {rels_path}  ({len(rels)} rows)")

    # Write schema JSON
    schema = {
        "node_labels": lc,
        "relationship_types": rel_counts,
        "entity_types": [
            "Country", "Location", "RainfallEvent", "TemperatureEvent",
            "Heatwave", "Storm", "Flood", "WindEvent", "Drought",
            "ClimateIndicator", "Date", "TimeWindow"
        ],
        "relationship_types_defined": [
            "OCCURRED_IN", "CAUSED", "PRECEDED", "FOLLOWED",
            "ASSOCIATED_WITH", "AFFECTED", "UPSTREAM_OF",
            "LOCATED_IN", "OCCURRED_ON"
        ]
    }
    schema_path = "data/graph_schema.json"
    with open(schema_path, "w") as f:
        json.dump(schema, f, indent=2)
    print(f"✓ Schema → {schema_path}")


if __name__ == "__main__":
    export(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)

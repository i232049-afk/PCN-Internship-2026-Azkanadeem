# Task 2 — Weather Intelligence Knowledge Graph
**CHIP Research Internship Assessment | FAST–NUCES**

An automated end-to-end pipeline that collects 4 years of historical weather data from the Open-Meteo API for **Pakistan and its 4 neighbouring countries** (India, Afghanistan, Iran, China), classifies weather events, and constructs a **Neo4j knowledge graph** with cross-border upstream relationships — enabling analysis of transboundary climate precursor signals.

---

## Video Demo

Video was deleted so i have attached all screenshort in the report
---

## Project Structure

```
chip-task2/
├── collect_weather.py    # Step 1 — Fetches data from Open-Meteo API (no key needed)
├── build_graph.py        # Step 2 — Builds Neo4j knowledge graph
├── queries.py            # Step 3 — Runs all 6 analytical queries
├── export_sample.py      # Optional — Exports graph sample as CSV
├── requirements.txt      # Python dependencies
├── .env.example          # Environment variable template
├── README.md
└── data/                 # Created automatically at runtime
    ├── weather_data.json        # Raw API responses
    ├── events.csv               # Processed & classified weather events
    ├── sample_nodes.csv         # Graph node export (for report)
    ├── sample_relationships.csv # Graph relationship export (for report)
    └── graph_schema.json        # Schema summary
```

---

## Quick Start

### Prerequisites
- Python 3.8+
- Neo4j Desktop — download from https://neo4j.com/download/
- A running local Neo4j database instance

### Step 1 — Install Python dependencies
```bash
pip install requests neo4j python-dotenv tqdm
```

### Step 2 — Configure Neo4j
1. Open Neo4j Desktop
2. Create a new Local Instance and start it
3. Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env`:
```
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_password_here
```

### Step 3 — Run the pipeline (in order)

```bash
# Collect weather data from Open-Meteo API (~5-10 minutes)
python collect_weather.py

# Build the knowledge graph in Neo4j
python build_graph.py

# Run all 6 analytical queries
python queries.py

# (Optional) Export graph sample as CSV
python export_sample.py
```

---

## Data Source

| Source | Endpoint | Auth Required | Period |
|--------|----------|---------------|--------|
| Open-Meteo Historical Archive | `archive-api.open-meteo.com/v1/archive` |  None | 2020–2023 |

**Why Open-Meteo?** Recommended in the assessment brief. Free, no API key, supports arbitrary lat/lon, returns structured JSON daily data.

---

## Geographic Coverage

| Country | Cities | Role |
|---------|--------|------|
| 🇵🇰 Pakistan | Lahore, Karachi, Islamabad, Peshawar, Quetta, Multan, Faisalabad, Hyderabad, Sukkur, Gilgit | Primary |
| 🇮🇳 India | Amritsar, New Delhi, Jaipur, Mumbai, Kolkata | Upstream |
| 🇦🇫 Afghanistan | Kabul, Kandahar, Jalalabad, Herat | Upstream |
| 🇮🇷 Iran | Tehran, Mashhad, Zahedan, Ahvaz | Upstream |
| 🇨🇳 China (Xinjiang) | Kashgar, Urumqi, Hotan | Upstream |

**Total: 26 locations across 5 countries**

---

## Knowledge Graph Schema

### Node Labels (13 types)
| Label | Description |
|-------|-------------|
| `Country` | Pakistan, India, Afghanistan, Iran, China |
| `Location` | City/district with lat, lon, country properties |
| `RainfallEvent` | Rain, drizzle, heavy rain events |
| `Flood` | Extreme precipitation ≥ 50 mm/day |
| `Heatwave` | Max temperature ≥ 45°C |
| `TemperatureEvent` | Heat events and cold waves |
| `Storm` | High wind / hailstorm events |
| `WindEvent` | Elevated wind speed events |
| `Drought` | Months with near-zero precipitation |
| `ClimateIndicator` | Monthly aggregate rainfall summaries |
| `Date` | Calendar date (year, month, day) |
| `TimeWindow` | Year-month aggregate periods |

### Relationship Types (8 types)
| Relationship | Meaning |
|---|---|
| `OCCURRED_IN` | Event occurred in a Location |
| `AFFECTED` | Event affected a Location |
| `LOCATED_IN` | Location belongs to a Country |
| `OCCURRED_ON` | Event occurred on a Date |
| `PRECEDED` | Event temporally preceded the next event at same location |
| `FOLLOWED` | Event temporally followed the previous event |
| `UPSTREAM_OF` | Event in neighbouring country preceded a related Pakistan event (carries `lag_days` property) |
| `ASSOCIATED_WITH` | ClimateIndicator linked to a Location |

---

## Graph Statistics

| Metric | Value |
|--------|-------|
| Total events extracted | 13,480 weather events |
| Locations | 26 cities across 5 countries |
| Date range | 2020-01-01 to 2023-12-31 |
| Countries represented | 5 |
| Node labels | 13 |
| Relationship types | 8 |

---

## Analytical Queries

Run `python queries.py` to execute all 6 required queries:

| # | Query | Key Finding |
|---|-------|-------------|
| Q1 | Districts with highest rainfall | Gilgit (4,958mm) highest in Pakistan; Kolkata (7,016mm) overall |
| Q2 | Regions with multiple extreme events | Sukkur & Gilgit most multi-hazard vulnerable in Pakistan |
| Q3 | Co-occurring weather patterns | Rainfall + Cold Wave and Rainfall + Wind Event most frequent pairs |
| Q4 | Increasing climate trends (2020–2023) | Several event types show upward trend |
| Q5 | Most vulnerable districts | Sukkur, Gilgit highest exposure in Pakistan |
| Q6 | Cross-border upstream lag | Afghan heavy rain precedes Pakistani floods by avg 2–5 days |

### Neo4j Browser Queries (for graph visualization)

Open Neo4j Browser at `http://localhost:7474` and run:

```cypher
-- Cross-border UPSTREAM_OF relationships
MATCH p=()-[:UPSTREAM_OF]->() RETURN p LIMIT 30

-- Floods across all countries
MATCH p=(e:Flood)-[:OCCURRED_IN]->(l)-[:LOCATED_IN]->(c:Country) RETURN p LIMIT 40

-- Pakistan locations and their events
MATCH p=(c:Country {name:'Pakistan'})<-[:LOCATED_IN]-(l:Location)<-[:OCCURRED_IN]-(e) RETURN p LIMIT 50

-- Heatwaves across all countries
MATCH p=(e:Heatwave)-[:OCCURRED_IN]->(l)-[:LOCATED_IN]->(c) RETURN p LIMIT 30
```

---

## Event Classification Logic

| Condition | Event Type | Severity |
|-----------|-----------|----------|
| Precipitation ≥ 50 mm/day | Flood | Extreme |
| Precipitation ≥ 20 mm/day | Heavy Rain | High |
| Precipitation ≥ 5 mm/day | Rainfall Event | Moderate |
| Temp max ≥ 45°C | Heatwave | Extreme |
| Temp max ≥ 40°C | Heat Event | High |
| Temp min ≤ −5°C | Cold Wave | Extreme |
| Wind ≥ 60 km/h | Storm | Extreme |
| Monthly precip < 1 mm | Drought | High |

---

## UPSTREAM_OF Logic

For each high/extreme event in a neighbouring country, the pipeline searches for events of the same or related type in Pakistan within a **0–7 day forward window**. Matches create an `UPSTREAM_OF` relationship with a `lag_days` property.

This captures real physical mechanisms:
- Western disturbances: Afghanistan/Iran → Pakistan (2–5 day lag)
- Monsoon systems: India → Pakistan (1–3 day lag)
- River basin precipitation: Afghan mountains → Pakistani rivers (3–7 days)

---

## Assumptions & Limitations

- Daily resolution data only — sub-daily flash flood events not captured
- UPSTREAM_OF detection uses a simple 0–7 day window; no causal inference
- Open-Meteo enforces rate limits; script uses 2-second delay + exponential backoff
- Neo4j version 5.x or later required (uses `valueType()` function)

---

## LLM Usage

Claude (claude-sonnet-4-6) was used for:
- Boilerplate pipeline structure suggestions
- Initial Cypher query drafts
- README formatting

All debugging (rate limit errors, Neo4j connection issues, Cypher syntax errors, date type errors) was performed manually by reading error messages and applying targeted fixes. All architecture decisions and threshold values were independently verified.
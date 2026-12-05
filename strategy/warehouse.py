"""OpenF1 CSVs -> SQLite -> one clean-lap table. Every join and filter is SQL, so the logic reads like a spec."""
import sqlite3
from pathlib import Path
import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"

SQL = {
"race_laps": """
CREATE VIEW race_laps AS
SELECT l.session_key, s.year, s.circuit_short_name AS circuit, s.date_start, l.driver_number, d.name_acronym AS driver,
       d.team_name AS team, l.lap_number, l.lap_duration, l.is_pit_out_lap, l.st_speed,
       st.compound, st.stint_number, st.tyre_age_at_start + (l.lap_number - st.lap_start) AS tyre_age,
       (SELECT MAX(lap_number) FROM laps l2 WHERE l2.session_key = l.session_key) AS race_laps
FROM laps l
JOIN sessions s USING (session_key)
LEFT JOIN drivers d ON d.session_key = l.session_key AND d.driver_number = l.driver_number
LEFT JOIN stints st ON st.session_key = l.session_key AND st.driver_number = l.driver_number
                   AND l.lap_number BETWEEN st.lap_start AND st.lap_end
""",
"in_laps": """
CREATE VIEW in_laps AS SELECT session_key, driver_number, lap_number FROM pit
""",
"neutralised": """
-- laps where the whole field slowed (safety car, VSC, red flag): field median more than 7% off the race's median
CREATE VIEW neutralised AS
WITH lap_med AS (SELECT session_key, lap_number, AVG(lap_duration) AS m FROM laps WHERE lap_duration IS NOT NULL GROUP BY 1, 2),
     race_med AS (SELECT session_key, AVG(m) AS rm FROM lap_med GROUP BY 1)
SELECT lap_med.session_key, lap_number FROM lap_med JOIN race_med USING (session_key) WHERE m > 1.07 * rm
""",
"weather_race": """
CREATE VIEW weather_race AS
SELECT session_key, AVG(track_temperature) AS track_temp, AVG(air_temperature) AS air_temp, MAX(rainfall) AS rain
FROM weather GROUP BY session_key
""",
"clean": """
CREATE VIEW clean_laps AS
SELECT r.*, w.track_temp, w.air_temp, w.rain
FROM race_laps r JOIN weather_race w USING (session_key)
WHERE r.lap_number > 1 AND r.is_pit_out_lap = 0 AND r.lap_duration IS NOT NULL
  AND r.compound IN ('SOFT', 'MEDIUM', 'HARD')
  AND NOT EXISTS (SELECT 1 FROM in_laps i WHERE i.session_key = r.session_key AND i.driver_number = r.driver_number AND i.lap_number = r.lap_number)
  AND NOT EXISTS (SELECT 1 FROM neutralised n WHERE n.session_key = r.session_key AND n.lap_number = r.lap_number)
""",
"pit_loss": """
CREATE VIEW pit_loss AS
SELECT s.circuit_short_name AS circuit, COUNT(*) AS stops, AVG(p.lane_duration) AS mean_lane
FROM pit p JOIN sessions s USING (session_key)
WHERE p.lane_duration BETWEEN 15 AND 45 GROUP BY 1
""",
"sc_rate": """
CREATE VIEW sc_rate AS
SELECT s.circuit_short_name AS circuit, s.year, COUNT(n.lap_number) AS neutral_laps,
       (SELECT MAX(lap_number) FROM laps l WHERE l.session_key = s.session_key) AS laps
FROM sessions s LEFT JOIN neutralised n USING (session_key) GROUP BY s.session_key
""",
}


def build(db=":memory:"):
    con = sqlite3.connect(db)
    for t in ("sessions", "laps", "stints", "pit", "weather", "drivers", "session_result"):
        pd.read_csv(DATA / f"f1_{t}.csv.gz").to_sql(t, con, index=False, if_exists="replace")
    for name, q in SQL.items():
        con.execute(f"DROP VIEW IF EXISTS {q.split('VIEW')[1].split()[0]}"); con.execute(q)
    con.execute("CREATE INDEX IF NOT EXISTS ix_laps ON laps(session_key, driver_number, lap_number)")
    con.execute("CREATE INDEX IF NOT EXISTS ix_stints ON stints(session_key, driver_number)")
    return con


def clean_laps(con):
    d = pd.read_sql("SELECT * FROM clean_laps", con)
    # drop each driver's slow outliers inside a stint (traffic, mistakes, yellow flags): > 3% off their stint median
    med = d.groupby(["session_key", "driver_number", "stint_number"]).lap_duration.transform("median")
    return d[d.lap_duration < 1.03 * med].copy()

"""OpenF1 (open historical F1 timing, no login): every race's laps, stints, pit stops, weather, drivers and results,
2024 to now -> data/. Rerun after a race weekend to add it."""
import time
from pathlib import Path
import pandas as pd, requests

OUT = Path(__file__).resolve().parent / "data"; OUT.mkdir(exist_ok=True)
API = "https://api.openf1.org/v1/"


def get(url):
    for i in range(5):
        r = requests.get(url, timeout=120)
        if r.status_code == 429:
            time.sleep(5 * (i + 1)); continue
        r.raise_for_status(); return r.json()
    raise RuntimeError(url)


def main(years=(2024, 2025, 2026)):
    out = {k: [] for k in ("sessions", "laps", "stints", "pit", "weather", "drivers", "session_result")}
    for y in years:
        for s in get(API + f"sessions?year={y}&session_name=Race"):
            if pd.Timestamp(s["date_start"]) > pd.Timestamp.now("UTC"):
                continue
            out["sessions"].append(s)
            for ep in ("laps", "stints", "pit", "weather", "drivers", "session_result"):
                rows = get(API + f"{ep}?session_key={s['session_key']}")
                for r in rows:
                    r["session_key"] = s["session_key"]
                out[ep] += rows; time.sleep(1)
            print(y, s["circuit_short_name"])
    for k, v in out.items():
        pd.DataFrame(v).to_csv(OUT / f"f1_{k}.csv.gz", index=False, compression="gzip")


if __name__ == "__main__":
    main()

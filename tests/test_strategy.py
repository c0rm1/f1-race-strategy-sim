import numpy as np, pandas as pd
from strategy import model, sim


def _laps(n=60, wear=(0.15, 0.09, 0.05), seed=0):
    rng = np.random.default_rng(seed); rows = []
    plans = [(("SOFT", 1, 20), ("MEDIUM", 21, 40), ("HARD", 41, n)), (("HARD", 1, 35), ("SOFT", 36, n)),
             (("MEDIUM", 1, 15), ("HARD", 16, 45), ("SOFT", 46, n)), (("SOFT", 1, 10), ("HARD", 11, n)),
             (("MEDIUM", 1, 30), ("MEDIUM", 31, 50), ("SOFT", 51, n)), (("HARD", 1, 25), ("MEDIUM", 26, n))]
    for drv, plan in enumerate(plans):
        pace = 90.0 + 0.3 * drv
        for comp, start, end in plan:
            w = dict(zip(sim.DRY, wear))[comp]
            for lap in range(start, end + 1):
                age = lap - start + 1
                rows.append({"circuit": "X", "session_key": 1, "driver_number": drv, "compound": comp, "tyre_age": age, "lap_number": lap,
                             "race_laps": n, "track_temp": 30.0, "lap_duration": pace + w * age + 3.0 * (1 - (lap - 1) / n) + rng.normal(0, .05)})
    return pd.DataFrame(rows)


def test_tyre_model_recovers_wear_and_fuel():
    tm = model.TyreModel().fit(_laps()); p = tm.params("X")
    assert abs(p["wear_soft_s_per_lap"] - .15) < .02 and abs(p["wear_hard_s_per_lap"] - .05) < .02 and abs(p["full_tank_s"] - 3) < .3


def test_strategies_use_two_compounds_and_fit_the_race():
    for comps, stops in sim.strategies(50, step=3):
        assert len(set(comps)) >= 2 and all(0 < s < 50 for s in stops) and list(stops) == sorted(stops)


def test_simulator_prefers_the_durable_tyre_when_wear_is_extreme():
    tm = model.TyreModel().fit(_laps(wear=(0.6, 0.3, 0.02)))
    base = {"session_key": 1, "circuit": "X", "track_temp": 30.0, "race_laps": 60}
    S = sim.simulate(tm, base, 60, loss=22, p_sc=0.0, n_mc=20, step=3)
    assert "H" in S.strategy.iloc[0]

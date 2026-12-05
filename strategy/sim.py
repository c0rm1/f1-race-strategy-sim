"""Race simulator: a lap-time model, a pit loss and a safety-car process, Monte Carlo over every pit window."""
import itertools
import numpy as np, pandas as pd

DRY = ("SOFT", "MEDIUM", "HARD")


def pit_loss(con, circuit):
    """Time a stop costs against staying out: in-lap + out-lap minus two of the driver's normal laps, median over stops."""
    q = """
    SELECT p.session_key, p.driver_number, p.lap_number,
           (SELECT lap_duration FROM laps l WHERE l.session_key = p.session_key AND l.driver_number = p.driver_number AND l.lap_number = p.lap_number) AS inlap,
           (SELECT lap_duration FROM laps l WHERE l.session_key = p.session_key AND l.driver_number = p.driver_number AND l.lap_number = p.lap_number + 1) AS outlap
    FROM pit p JOIN sessions s USING (session_key) WHERE s.circuit_short_name = ?"""
    st = pd.read_sql(q, con, params=(circuit,)).dropna()
    clean = pd.read_sql("SELECT session_key, driver_number, lap_duration FROM clean_laps WHERE circuit = ?", con, params=(circuit,))
    med = clean.groupby(["session_key", "driver_number"]).lap_duration.median().rename("med")
    st = st.join(med, on=["session_key", "driver_number"]).dropna()
    loss = st.inlap + st.outlap - 2 * st.med
    loss = loss[(loss > 10) & (loss < 45)]          # drop stops under safety car and botched stops
    return float(loss.median()), int(len(loss))


def sc_rate(con, circuit):
    r = pd.read_sql("SELECT SUM(neutral_laps) n, SUM(laps) l FROM sc_rate WHERE circuit = ?", con, params=(circuit,)).iloc[0]
    return float(r.n / r.l) if r.l else 0.05


def strategies(n_laps, step=1, min_stint=6):
    out = []
    for a, b in itertools.permutations(DRY, 2):
        for L in range(min_stint, n_laps - min_stint + 1, step):
            out.append(((a, b), (L,)))
    for c in itertools.product(DRY, repeat=3):
        if len(set(c)) < 2:
            continue
        for L1 in range(min_stint, n_laps - 2 * min_stint + 1, 2 * step):
            for L2 in range(L1 + min_stint, n_laps - min_stint + 1, 2 * step):
                out.append((c, (L1, L2)))
    return out


def lap_table(model, base, comps, stops, n_laps):
    """Predicted lap times for one strategy (no noise): base holds the race's conditions."""
    edges = (0,) + tuple(stops) + (n_laps,)
    rows = []
    for k, c in enumerate(comps):
        for lap in range(edges[k] + 1, edges[k + 1] + 1):
            rows.append({**base, "compound": c, "lap_number": lap, "tyre_age": lap - edges[k]})
    return pd.DataFrame(rows)


def simulate(model, base, n_laps, loss, p_sc, offset=0.0, sigma=0.4, n_mc=400, seed=0, step=1, sc_len=4, sc_slow=1.4, sc_pit_factor=0.5, extra=()):
    """Expected race time and spread for every strategy, with the same random laps and safety cars for each (common random numbers)."""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, sigma, (n_mc, n_laps))
    sc_start = rng.random((n_mc, n_laps)) < p_sc / sc_len
    sc = np.zeros((n_mc, n_laps), bool)
    for k in range(sc_len):
        sc[:, k:] |= sc_start[:, :n_laps - k]
    sc[:, 0] = False
    cache, rows = {}, []
    plans = strategies(n_laps, step); plans += [e for e in extra if e not in plans]
    for comps, stops in plans:
        t = lap_table(model, base, comps, stops, n_laps)
        laps = model.predict(t.reset_index(drop=True)) + offset
        lapm = laps[None, :] * np.where(sc, sc_slow, 1.0) + noise
        total = lapm.sum(1)
        for L in stops:
            total += loss * np.where(sc[:, L - 1], sc_pit_factor, 1.0)
        rows.append({"strategy": "-".join(c[0] for c in comps), "stops": len(stops), "pit_laps": "/".join(map(str, stops)),
                     "mean": total.mean(), "p10": np.percentile(total, 10), "p90": np.percentile(total, 90), "_draws": total})
    df = pd.DataFrame(rows)
    D = np.stack(df.pop("_draws").values)
    df["p_fastest"] = np.bincount(D.argmin(0), minlength=len(df)) / D.shape[1]
    return df.sort_values("mean").reset_index(drop=True)

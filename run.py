"""Rebuild everything: python fetch.py (OpenF1 -> data/), then python run.py. Target: the latest Abu Dhabi GP in data/."""
import json, sys
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from strategy import warehouse, model, sim

COL = {"SOFT": "#e8002d", "MEDIUM": "#ffd12e", "HARD": "#9aa8bd"}
CIRCUIT = sys.argv[1] if len(sys.argv) > 1 else "Yas Marina Circuit"


def main():
    con = warehouse.build("data/warehouse.sqlite"); d = warehouse.clean_laps(con).sort_values("date_start")
    res = {"clean_laps": int(len(d)), "races": int(d.session_key.nunique())}

    # 1. the lap-time model, scored on the four most recent races (never seen in training)
    last = d.session_key.drop_duplicates().tolist()[-4:]
    tr, te = d[~d.session_key.isin(last)], d[d.session_key.isin(last)]
    scores = {"race_median": float(np.mean(np.abs(te.groupby("session_key").lap_duration.transform("median") - te.lap_duration)))}
    for k in ("gbm", "rf"):
        p = model.LapModel(k).fit(tr).predict(te); scores[k] = float(np.mean(np.abs(p - te.lap_duration)))
        te = te.assign(**{f"pred_{k}": p})
    g = te.groupby(["session_key", "driver_number", "stint_number"])
    stint = g.agg(actual=("lap_duration", "sum"), gbm=("pred_gbm", "sum"), n=("lap_duration", "size"))
    stint = stint[stint.n >= 8]
    off = te.groupby(["session_key", "driver_number"]).apply(lambda x: np.median(x.lap_duration - x.pred_gbm)).rename("off")
    stint = stint.join(off, on=["session_key", "driver_number"])
    scores["stint_total_error_s_median"] = float(np.median(np.abs(stint.gbm + stint.off * stint.n - stint.actual)))
    res["lap_model_mae_s"] = scores; res["test_races"] = pd.read_sql(
        f"select year || ' ' || circuit_short_name n from sessions where session_key in ({','.join(map(str, last))})", con).n.tolist()

    # within-driver accuracy: each driver's pace level known, can the model place every lap?
    tm_tr = model.TyreModel().fit(tr); te = te.assign(tyre=tm_tr.shape(te.reset_index(drop=True)))
    key = ["session_key", "driver_number"]
    for col in ("tyre", "pred_gbm"):
        o = te.groupby(key).apply(lambda x: np.median(x.lap_duration - x[col])).rename("o")
        e = te.join(o, on=key); scores[f"within_driver_{col}"] = float(np.mean(np.abs(e[col] + e.o - e.lap_duration)))
    scores["within_driver_median_only"] = float(np.mean(np.abs(te.groupby(key).lap_duration.transform("median") - te.lap_duration)))

    # 2. the target race: the simulator runs on the tyre model (fitted on every race, this one included)
    m = model.TyreModel().fit(d); gbm = model.LapModel("gbm").fit(d)
    res["tyre_model_params"] = {k: round(float(v), 3) for k, v in m.params(CIRCUIT).items()}
    ses = pd.read_sql("select * from sessions where circuit_short_name = ? order by date_start", con, params=(CIRCUIT,)).iloc[-1]
    R = d[d.session_key == ses.session_key]; n = int(R.race_laps.iloc[0])
    result = pd.read_sql(f"select r.position, r.driver_number, d.name_acronym driver, d.team_name team, r.duration from session_result r "
                         f"join drivers d using(session_key, driver_number) where session_key={ses.session_key} order by position", con)
    loss, nstops = sim.pit_loss(con, CIRCUIT); p_sc = sim.sc_rate(con, CIRCUIT)
    base0 = {c: R[c].iloc[0] for c in ["session_key", "year", "circuit", "track_temp", "air_temp", "rain", "race_laps"]}
    base0["race_median"] = float(R.lap_duration.median())
    stints = pd.read_sql(f"select driver_number, stint_number, lap_start, lap_end, compound from stints where session_key={ses.session_key}", con)
    rows, sims = [], {}
    for _, r in result.head(10).iterrows():
        D = R[R.driver_number == r.driver_number].reset_index(drop=True)
        if len(D) < 20:
            continue
        base = {**base0, "team": D.team.iloc[0]}
        pred = m.predict(D); off = float(np.median(D.lap_duration - pred)); sig = float(np.std(D.lap_duration - pred - off))
        st = stints[stints.driver_number == r.driver_number].sort_values("stint_number")
        mine = (tuple(st.compound), tuple(int(x) for x in st.lap_end.iloc[:-1]))
        S = sim.simulate(m, base, n, loss, p_sc, off, sig, n_mc=300, step=1,
                         extra=[mine] if set(mine[0]) <= set(sim.DRY) else [])
        actual = "-".join(c[0] for c in st.compound) + " @ " + "/".join(str(int(x)) for x in st.lap_end.iloc[:-1])
        act_key = ("-".join(c[0] for c in st.compound), "/".join(str(int(x)) for x in st.lap_end.iloc[:-1]))
        hit = S[(S.strategy == act_key[0]) & (S.pit_laps == act_key[1])]
        best = S.iloc[0]
        rows.append({"pos": int(r.position), "driver": r.driver, "team": r.team, "actual": actual,
                     "best": f"{best.strategy} @ {best.pit_laps}", "gain_s": round(float(hit["mean"].iloc[0] - best["mean"]), 2) if len(hit) else None,
                     "actual_rank": int(hit.index[0]) + 1 if len(hit) else None, "of": len(S)})
        sims[r.driver] = S
    res["target"] = {"race": f"{ses.year} {CIRCUIT}", "laps": n, "pit_loss_s": round(loss, 2), "pit_loss_from_stops": nstops,
                     "neutralised_lap_rate": round(p_sc, 3), "drivers": rows}
    json.dump(res, open("results.json", "w"), indent=1, default=float)

    # 3. figures: winner's strategy space, and the tyre curves
    wname = rows[0]["driver"]; S = sims[wname]; one = S[S.stops == 1]
    fig, ax = plt.subplots(figsize=(10, 5.5))
    for s_, g_ in one.groupby("strategy"):
        g_ = g_.sort_values("pit_laps", key=lambda x: x.astype(int))
        ax.plot(g_.pit_laps.astype(int), g_["mean"] - S["mean"].min(), lw=2, label=s_, color=COL[{"S": "SOFT", "M": "MEDIUM", "H": "HARD"}[s_[0]]],
                ls="-" if s_.endswith("H") else "--")
    best2 = S[S.stops == 2].iloc[0]
    ax.axhline(best2["mean"] - S["mean"].min(), color="#10223a", ls=":", lw=1.5, label=f"Best two-stop ({best2.strategy} @ {best2.pit_laps})")
    act = rows[0]["actual"]; al = int(act.split("@ ")[1].split("/")[0]) if "@ " in act and act.split("@ ")[1] else None
    if al:
        ax.axvline(al, color="#ff5a1f", lw=1.5); ax.text(al + .4, 36, f"{wname} actually\npitted on lap {al}", color="#ff5a1f", fontsize=9, va="top")
    ax.set_ylim(-1, 40); ax.set_xlabel("Pit lap (one-stop)"); ax.set_ylabel("Expected race time vs the best plan (s)")
    ax.set_title(f"{ses.year} Abu Dhabi GP: every one-stop plan for {wname}'s car, 300 simulated races each", loc="left")
    ax.legend(frameon=False, ncol=3, fontsize=9); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig("figures/strategy_space.png", dpi=150); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 4.8)); deg = []
    base = {**base0, "team": R[R.driver_number == result.driver_number.iloc[0]].team.iloc[0]}
    ref = None
    for c in ("SOFT", "MEDIUM", "HARD"):
        t = pd.DataFrame([{**base, "compound": c, "lap_number": 30, "tyre_age": a} for a in range(1, 41)])
        y = m.predict(t); ref = y[0] if ref is None else ref
        ax.plot(range(1, 41), y - ref, color=COL[c], lw=2.5, label=f"{c.title()} (tyre model)")
        yg = gbm.predict(t); ax.plot(range(1, 41), yg - yg[0] + (y[0] - ref), color=COL[c], lw=1, ls=":")
        deg += [{"circuit": CIRCUIT, "year": int(ses.year), "compound": c, "tyre_age": a, "delta_vs_new_soft_s": float(v - ref)} for a, v in zip(range(1, 41), y)]
    ax.plot([], [], color="#666", lw=1, ls=":", label="Gradient boosting (dotted): barely separates the compounds")
    ax.set_xlabel("Tyre age (laps)"); ax.set_ylabel("Lap time vs a new soft (s), fuel held fixed"); ax.legend(frameon=False, fontsize=9)
    ax.set_title("Yas Marina's tyres: the strategist's model against gradient boosting", loc="left"); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig("figures/tyre_curves.png", dpi=150); plt.close(fig)

    # 4. Tableau extracts
    d.to_csv("tableau/clean_laps.csv", index=False)
    pd.DataFrame(deg).to_csv("tableau/tyre_curves.csv", index=False)
    pd.concat([s.assign(driver=k) for k, s in sims.items()]).to_csv("tableau/strategies.csv", index=False)
    pd.DataFrame(rows).to_csv("tableau/drivers.csv", index=False)
    pd.read_sql("select * from pit_loss", con).to_csv("tableau/pit_loss.csv", index=False)
    print(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main()

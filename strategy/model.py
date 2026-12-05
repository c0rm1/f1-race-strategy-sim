"""Lap-time models. The target is each lap's gap to its race's median clean lap (seconds), so the model learns what
tyres, fuel, temperature and the car do, and a race's overall pace level (new regulations, a new surface) cancels out."""
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor

CAT = ["circuit", "team", "compound"]
NUM = ["year", "tyre_age", "fuel_frac", "track_temp", "air_temp", "rain", "race_median"]


def frame(d):
    X = d.copy()
    X["fuel_frac"] = 1 - (X["lap_number"] - 1) / X["race_laps"]          # share of the fuel load still on board
    if "race_median" not in X:
        X["race_median"] = X.groupby("session_key").lap_duration.transform("median")
    X["delta"] = X["lap_duration"] - X["race_median"] if "lap_duration" in X else np.nan
    for c in CAT:
        X[c] = X[c].astype("category")
    return X


class LapModel:
    """kind: 'gbm' (sklearn's histogram gradient boosting, the XGBoost algorithm) or 'rf' (random forest, one-hot)."""

    def __init__(self, kind="gbm"):
        self.kind = kind

    def fit(self, d):
        X = frame(d); self.cats = {c: X[c].cat.categories for c in CAT}
        if self.kind == "gbm":
            self.m = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=63, l2_regularization=1.0,
                                                   categorical_features=[X[CAT + NUM].columns.get_loc(c) for c in CAT], random_state=0)
            self.m.fit(X[CAT + NUM], X["delta"])
        else:
            self.cols = pd.get_dummies(X[CAT + NUM], columns=CAT).columns
            self.m = RandomForestRegressor(n_estimators=300, min_samples_leaf=3, max_features=0.4, n_jobs=-1, random_state=0)
            self.m.fit(pd.get_dummies(X[CAT + NUM], columns=CAT).astype(float), X["delta"])
        return self

    def predict(self, d):
        """Predicted lap time in seconds (race median + predicted gap). d needs race_median or lap_duration."""
        X = frame(d)
        for c in CAT:
            X[c] = pd.Categorical(X[c].astype(str), categories=self.cats[c])
        if self.kind == "gbm":
            return X["race_median"].values + self.m.predict(X[CAT + NUM])
        return X["race_median"].values + self.m.predict(pd.get_dummies(X[CAT + NUM], columns=CAT).reindex(columns=self.cols, fill_value=0).astype(float))


class TyreModel:
    """The strategist's model: per circuit, lap time = driver-race pace + compound offset + compound-specific wear x age
    + a shared wear-squared term (the cliff) + fuel x laps of fuel left. Fitted by least squares within each driver's race
    (driver-race fixed effects), so a fast car on softs isn't mistaken for a fast soft tyre. Every number has a meaning."""

    COMP = ("SOFT", "MEDIUM", "HARD")

    def _X(self, d):
        X = np.column_stack([(d.compound == "MEDIUM"), (d.compound == "HARD")] +
                            [(d.compound == c) * d.tyre_age for c in self.COMP] +
                            [d.tyre_age ** 2 / 100, 1 - (d.lap_number - 1) / d.race_laps, d.track_temp]).astype(float)
        return X

    def fit(self, d):
        self.coef = {}
        for circ, g in d.groupby("circuit"):
            g = g[g.compound.isin(self.COMP)]
            key = g.session_key.astype(str) + "_" + g.driver_number.astype(str)
            X = self._X(g); y = g.lap_duration.values
            Xd = X - pd.DataFrame(X).groupby(key.values).transform("mean").values      # within driver-race
            yd = y - pd.Series(y).groupby(key.values).transform("mean").values
            Xd = Xd[:, :-1]                                                            # track temp is constant within a race
            b, *_ = np.linalg.lstsq(Xd, yd, rcond=None)
            self.coef[circ] = b
        return self

    def shape(self, d):
        """Lap time relative to a new soft tyre with an empty tank (add the driver's pace level to get seconds)."""
        out = np.zeros(len(d))
        for circ, idx in d.groupby("circuit").groups.items():
            out[d.index.get_indexer(idx)] = self._X(d.loc[idx])[:, :-1] @ self.coef[circ]
        return out

    def predict(self, d):
        return self.shape(d.reset_index(drop=True))

    def params(self, circuit):
        b = self.coef[circuit]
        return {"medium_vs_soft_s": b[0], "hard_vs_soft_s": b[1], "wear_soft_s_per_lap": b[2], "wear_medium_s_per_lap": b[3],
                "wear_hard_s_per_lap": b[4], "wear_squared_per_100": b[5], "full_tank_s": b[6]}

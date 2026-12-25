# We Are Checking (Every Pit Window): the strategy that should have won Abu Dhabi

**Day 26 of [Why Trust the Numbers?](https://c0rm1.github.io)** · F1 season review · Python, SQL and Tableau

## What a team would do with this

Race strategy is a trade-off between tyre wear, the time a pit stop costs and the chance of a safety car. A strategist
wants a lap-time model that understands each compound, and a simulator that runs every plan a few hundred times.
This repo builds both from open timing data, replays Abu Dhabi, and scores what every top-10 driver actually did.

## Data and warehouse

- **[OpenF1](https://openf1.org):** every race lap, stint (compound and tyre age), pit stop, weather sample and result
  from 2024 to now. No login is needed. FastF1 now asks for an F1 account, which is why OpenF1 is used here.
- **A SQLite warehouse** (`strategy/warehouse.py`). Views in plain SQL do the cleaning:
  - join every lap to its stint;
  - drop lap 1, in-laps and out-laps;
  - drop laps where the whole field slowed by more than 7% (safety car, VSC, red flag);
  - drop each driver's laps more than 3% off their stint median (traffic, mistakes).
- **Pit loss** is measured, not assumed: in-lap plus out-lap minus two of the driver's normal laps, median over every
  stop at the circuit.

This leaves 63,440 clean laps from 69 races.

## Two lap-time models

1. **Gradient boosting** (`HistGradientBoostingRegressor`, the XGBoost algorithm) and a **random forest**. Inputs:
   circuit, team, compound, tyre age, fuel left, temperatures and the race's median lap.
2. **The strategist's tyre model.** Per circuit, a lap is: the driver's pace that day + a compound offset + a wear rate
   per compound × tyre age + a cliff term + the fuel effect. It is fitted *within each driver's race*, so a fast car on
   softs isn't mistaken for a fast soft tyre.

Tested on the four most recent races (Mexico City, Interlagos, Las Vegas and Lusail 2026), never seen in training:

| | Mean lap error |
| --- | --- |
| Each driver's median lap | 0.76 s |
| Tyre model | 0.68 s |
| **Gradient boosting** | **0.53 s** |

**Gradient boosting places laps better, but it learned the wrong tyre story.** It barely tells soft from hard
(`figures/tyre_curves.png`), because in real races the compounds are confounded with fuel load and with which teams
choose them. The tyre model finds what a strategist expects at Yas Marina:

- Wear is 0.15 s/lap on the soft, 0.09 on the medium and 0.06 on the hard.
- The hard is 0.4 s slower when new.
- A full tank costs 3.1 s a lap.

The simulator runs on the tyre model. Accuracy and the right structure are different things.

![Tyre curves](figures/tyre_curves.png)

## The simulator

Every one-stop plan (each compound pair, each pit lap) and every two-stop plan (every other pit lap) is simulated
300 times, about 5,800 plans for each of the top 10:

- lap times from the tyre model plus the driver's own pace and lap-to-lap noise;
- a pit loss of 23.4 s;
- safety cars at Yas Marina's historical rate (4.3% of laps neutralised), each lasting 4 laps, with a stop under one
  costing half as much.

Every plan faces the same random safety cars (common random numbers), so differences between plans are real.

## Results: 2025 Abu Dhabi GP

![Strategy space](figures/strategy_space.png)

| Pos | Driver | Actual plan | Best plan | Seconds left on the table | Rank of actual plan |
| --- | --- | --- | --- | --- | --- |
| 1 | VER | Medium-Hard, lap 23 | Medium-Hard, lap 25 | 0.4 | 9th of 5,826 |
| 2 | PIA | Hard-Medium, lap 41 | Medium-Hard, lap 25 | 3.5 | 32nd |
| 3 | NOR | Medium-Hard-Hard, laps 16 and 40 | Medium-Hard, lap 25 | 6.5 | 126th |
| 5 | RUS | Medium-Hard, lap 14 | Medium-Hard, lap 25 | 6.6 | 139th |
| 8 | HAM | Soft-Hard-Medium, laps 8 and 31 | Medium-Hard, lap 25 | 13.9 | 1,173rd |

- **The simulator independently picked the winner's plan.** Verstappen's medium-to-hard stop on lap 23 is within
  0.4 s of the best plan it found (the same tyres, lap 25).
- **Hard-first is nearly as good if you stop late,** around lap 33. Piastri's version stopped on lap 41 and lost
  about 3.5 s.
- **The early stops** (Russell on lap 14, Norris and Leclerc on lap 16) cost 4.5–7 s in clean air. They were almost
  certainly undercut attempts, and this simulator can't see why: it has no traffic or track position.
- **Starting on softs** cost Hamilton and Hülkenberg 14–15 s against a one-stop.

**This year:** run `python fetch.py && python run.py` after Sunday 6 December and the 2026 race replaces this one.

## Tableau

`tableau/` holds the five extracts and a build guide for an interactive strategy dashboard in Tableau Public: the
strategy space for any driver, the risk of each plan, a scorecard and the tyre curves. See
`tableau/BUILD_IN_TABLEAU.md`.

## Run it

```
pip install -r requirements.txt
python fetch.py        # OpenF1 -> data/ (about 25 minutes, rate-limited)
python run.py          # warehouse, models, simulations, figures, Tableau extracts (about 15 minutes)
pytest -q
```

## Limitations

- **No traffic, no track position.** The undercut and overcut, the reason most teams stop early, are not modelled.
  A position-aware simulator needs gaps between cars (OpenF1's `intervals`) and a model of overtaking.
- **Tyre allocation is ignored.** Every stint starts on new tyres, but real teams may only have used sets left.
- **The safety-car model is simple:** a fixed 4 laps, at a constant rate over the race.
- **The race is used to fit itself.** Each driver's pace level and the tyre model include the race being replayed.
  That is fair for a post-race review, but a pre-race tool would use practice long runs.

## What's next

In order. The first two matter most, because they decide how far the headline result can be trusted.

- [ ] **Test it on races it hasn't seen.** The tyre model and driver pace include the race being replayed, which flatters the 2025 Abu Dhabi result. *Done when* it's trained on earlier races only and scored on at least five later ones, with the misses shown.
- [ ] **Add traffic and track position.** Cars are simulated in clean air, so the undercut doesn't exist here. OpenF1's `intervals` has the gaps. *Done when* a driver who pits into traffic loses time, and the size of the loss is checked against real laps.
- [ ] **Limit each driver to the tyres they had.** Every stint starts on new tyres today. *Done when* plans that need a set the driver didn't have are ruled out.
- [ ] **Use a better safety-car model.** It's a fixed four laps at a constant rate. *Done when* length and timing are drawn from past races at that circuit.
- [ ] **Speed up the search.** *Done when* the README has before and after timings for the full set of plans, and the results haven't changed.
- [ ] **Run the tests on every push** with GitHub Actions, using a small sample race so it doesn't need the 25-minute download.
- [ ] Add a licence.

## Exam corner (COMP47490)

Fixed effects are one-hot encoding with a purpose. Demeaning each driver's race removes everything constant about that
car that day, so the remaining variation in lap time can only come from tyres, fuel and noise. It's the same reason
Day 27's double ML conditions on the franchise.

# Building the strategy dashboard in Tableau Public

Tableau is the visualisation tool most sports-analytics job ads name. This dashboard is built by hand on purpose, so you
can talk through every choice in an interview. Time: about 30 minutes. Tableau Public is free from
<https://public.tableau.com>, and publishing needs a free Tableau Public account.

## The data (written by `python run.py`)

| File | One row per | Use it for |
| --- | --- | --- |
| `strategies.csv` | simulated plan per driver (pit laps, mean race time, p10, p90, chance it's fastest) | the strategy explorer |
| `drivers.csv` | top-10 finisher: actual plan, best plan, seconds left on the table | the scorecard |
| `tyre_curves.csv` | compound x tyre age: lap time against a new soft | the degradation chart |
| `clean_laps.csv` | clean race lap, 2024 to now (63,000 rows) | the lap explorer |
| `pit_loss.csv` | circuit: stops counted, mean pit-lane time | the context table |

## Sheets

1. **Strategy space.** Data source: `strategies.csv`, filtered to `Stops = 1`.
   - Columns: `Pit Laps` (convert to a number, continuous). Rows: a calculated field `Gap = [Mean] - {FIXED [Driver]: MIN([Mean])}`.
   - Colour: `Strategy`. Filter: `Driver` (show the filter as a single-value dropdown).
   - Add a reference line at `Gap = 0`. This reproduces `figures/strategy_space.png` for any driver.
2. **Risk.** Same source, top 15 plans by `Mean`.
   - A bar from `P10` to `P90` (Gantt bar: start `P10`, size `P90 - P10`), with a circle at `Mean`.
   - This shows which plans are safe and which are gambles on a safety car.
3. **Scorecard.** `drivers.csv` as a table: `Pos`, `Driver`, `Actual`, `Best`, `Gain S`.
   - Colour `Gain S` from white to orange.
4. **Tyre curves.** `tyre_curves.csv`: `Tyre Age` on columns, `Delta Vs New Soft S` on rows, colour by `Compound`.
   - Colours: Soft red #E8002D, Medium yellow #FFD12E, Hard grey #9AA8BD.
5. **Laps.** `clean_laps.csv`: a box plot of `Lap Duration` by `Compound`. Filters: `Circuit`, `Year`, `Team`.

## Dashboard

- 1200 × 800 px.
- Layout:
  - Strategy space, large, top left; scorecard on the right.
  - Tyre curves and risk along the bottom.
- Make the `Driver` filter apply to sheets 1 and 2 (Apply to worksheets → Selected).
- Add an action so clicking a driver in the scorecard filters the strategy space.
- Title it: *Abu Dhabi: the strategy that should have won*, and add a text box with the method in two lines.

Then **File → Save to Tableau Public** and add the link to the README and the site.

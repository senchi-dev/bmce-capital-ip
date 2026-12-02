# v4: BAM's revealed policy rule, re-estimated on its own inflation forecasts — frozen specification

Written and committed on 2026-12-02, **before the rule was estimated**.
Changing anything below after seeing results counts as a new variant and must be logged in `VARIANTS.md`.
Built by Marwane Benaddi with Claude (AI) as coach and coder. This is a learning project.

## Honest disclosure
v4 was designed after v3 failed: the 2018 research rule reacted far too strongly and pulled the rate towards an
outdated neutral level. v4 re-estimates the rule on BAM's own decisions and forecasts instead of borrowing coefficients.

## Question
At each Council meeting, can the key rate BAM sets be predicted from the rate before the meeting and the inflation
forecast BAM publishes at that meeting, better than "the rate does not change"?

## Data
- **Key rate**: `bam_series.decisions()` (official decision history plus automatic updates). For each meeting, the rate
  in force before (i_prev) and the rate decided (i). A meeting is matched to the decision dated within 7 days of it.
- **Inflation forecasts**: BAM's headline inflation forecasts read by hand from the Council press releases
  (`model/bam_inflation_forecasts.csv`, 44 meetings, September 2014 to September 2026), one value for the current
  calendar year and one for the next. Six meetings have no press release in the archive and are left out
  (March, June and December 2014, March and September 2015, October 2021). Values marked `approx` come from wording
  such as "autour de 1%" and are kept as written.
- **Forward forecast** f: BAM's forecast for the next four quarters, approximated as
  f = (12 − M)/12 · f_year + M/12 · f_next, where M is the meeting month (3, 6, 9 or 12).
  When f_next is not stated (2014-09, 2015-06), f = the published average over the next six quarters.
  When f_year is not stated (2016-12), M = 12 so only f_next is needed.

## Model
Partial adjustment rule estimated by ordinary least squares:

    i = a + ρ · i_prev + b · f + error

Long-run reading: the rate BAM converges to is (a + b · f) / (1 − ρ); the long-run response to forecast inflation is
b / (1 − ρ).

## Walk-forward test
- Expanding window: to predict meeting t, estimate on all meetings before t only, then predict.
- The first 16 meetings (2014-09 to 2019-03) are training only. Test: 2019-06 to 2026-09 (28 meetings, 8 moves).

## Benchmarks and scores
- **Random walk**: i = i_prev. Score: RMSE in basis points.
- **Move calls**: the rule "calls" a move when |prediction − i_prev| ≥ 12.5 bp (half the usual 25 bp step).
  Reported: moves caught in the right direction, false alarms on holds, with exact 95% intervals.
- **Robustness R1** (reported, not used for the verdict): f = f_next only, no weighting.

## Success criterion
v4 "works" only if its walk-forward RMSE is lower than the random walk's **and** it catches at least half of the
test-period moves in the right direction. Otherwise the report says so.

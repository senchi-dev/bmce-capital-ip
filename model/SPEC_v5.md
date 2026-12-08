# v5: Bayesian ordered logit (cut / hold / hike) — frozen specification

Written and committed on 2026-12-08, **before the model was estimated on any data**.
Changing anything below after seeing results counts as a new variant and must be logged in `VARIANTS.md`.
Built by Marwane Benaddi with Claude (AI) as coach and coder. This is a learning project.

## Honest disclosure
v5 comes after v1 (passes, fragile), v2, v3, v4 (fail) and an exploration batch of 23 configurations on the same
test period. The test period has therefore been looked at many times. The only fully clean test of v5 is the
Council meetings after 2026-12-08, which will be scored as they happen.

## Question
At each Bank Al-Maghrib Council meeting: does BAM **cut** (−1), **hold** (0) or **hike** (+1)?
Unlike v1, v5 gives the direction as well as the probability of a move.

## Data
- Decisions: `data/Decisions_BAM.csv` (same file as v1). Sample: every meeting from 2008-01-01 (74 meetings, 14 moves).
- Inflation: same series and same point-in-time rule as v1 (IMF CPI for Morocco, year-on-year, month M−2 for a
  meeting in month M).

## Inputs (two)
1. `gap = inflation(M−2) − 2`, signed (not absolute as in v1). Positive pushes towards a hike, negative towards a cut.
2. `last = sign of the most recent rate change before the meeting` (+1 last move was a hike, −1 a cut), over the
   whole decision history. BAM moves in cycles (2014, 2020, 2022-23, 2024-25).

## Model
Ordered logit: latent pressure z = b_gap · gap + b_last · last, with two thresholds c1 < c2:
P(cut) = σ(c1 − z), P(hold) = σ(c2 − z) − σ(c1 − z), P(hike) = 1 − σ(c2 − z), σ the logistic function.

## Priors (set from theory and outside knowledge, not from the test period)
| Parameter | Prior | Reason |
|---|---|---|
| b_gap | Normal(0.5, 0.5²) | Every policy rule (BAM's 2018 paper: 1.82; v4 on BAM's forecasts: 0.65) says higher inflation raises the rate: positive sign. Size: a 4-point gap, as in 2022, shifts the log-odds by about 2. |
| b_last | Normal(1, 1²) | BAM smooths its rate (estimated inertia 0.84 in the 2018 paper, 0.87 in v4): moves come in series. |
| c1 | Normal(−2.5, 1²) | With no pressure, about 8% chance of a cut and 8% of a hike, i.e. a move at about 1 meeting in 6, |
| c2 | Normal(+2.5, 1²) | close to 2008–2012 (3 moves in 20 meetings, training only). |

Estimation: posterior mode (maximum a posteriori), numerical optimisation (`scipy.optimize.minimize`, BFGS).

## Walk-forward test
Same as v1: expanding window, to predict meeting t fit on meetings before t only. Test: every meeting from
2013-01-01 to the latest (54 meetings, 11 moves).

## Benchmarks (three-way probabilities)
- **Always hold**: P(hold) = 1.
- **Repeat last decision**: probability 1 on the previous meeting's outcome.
- **Base-rate coin**: shares of cuts, holds and hikes among the training meetings so far.

## Scores
- **Three-way Brier** (main): mean over meetings of the sum over the three outcomes of (p − outcome)². Lower is better.
- **Move/hold Brier**: P(move) = P(cut) + P(hike), compared with v1 on the same meetings (v1: 0.1523).
- Permutation test on the three-way Brier: shuffle outcomes over the test meetings 10,000 times (seed 42).
- Direction: on test moves, how often P(actual direction) > P(opposite direction), with an exact 95% interval.

## Robustness (reported, not used for the verdict)
- R1: flat priors (plain maximum likelihood), to show what the priors add.
- R2: gap only (no `last`).

## Success criterion
v5 "works" only if **all three**: its three-way Brier is lower than all three benchmarks; the permutation p-value is
below 0.05; its move/hold Brier is lower than v1's 0.1523. Otherwise the report says so.

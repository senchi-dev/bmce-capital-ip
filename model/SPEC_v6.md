# v6: ordered logit, cut / hold / hike: frozen specification

Written and committed on 2026-12-08, **before the model was estimated**.
Changing anything below after seeing results counts as a new variant and must be logged in `VARIANTS.md`.
Built by Marwane Benaddi with Claude (AI) as coach and coder. This is a learning project.

## Honest disclosure
v6 comes after v1 to v5 and one exploration batch (23 configurations) on the same test period: it is not a fresh
test. v1 is the only frozen variant that passed. v6 was chosen because v1 says "move or hold" but not the direction;
the ordered logit gives both in one model. Written in parallel with v5 (Bayesian logistic, another session).

## Question
At each Bank Al-Maghrib Council meeting: does BAM **cut**, **hold** or **hike**, and with what probabilities?

## Data
- Decisions: `bam_series.decisions()` (official history plus automatic updates). Outcome per meeting:
  cut if the rate went down, hold if unchanged, hike if it went up. Size of the move is ignored.
- Sample: every meeting from 2008-01-01 (74 meetings: 10 cuts, 60 holds, 4 hikes).
- Inflation: year-on-year change of Morocco's CPI, IMF `MAR.CPI._T.IX.M` (cached in `model/imf_cpi_mar.csv`),
  month **M−2** for a meeting in month M (always published before the meeting), as v1.

## Input (one)
`x = inflation − 2`, **signed** (v1 used the absolute value): above 2% pushes towards a hike, below towards a cut.

## Model
Ordered logit with two thresholds k1 < k2:
P(cut) = L(k1 − b·x), P(cut or hold) = L(k2 − b·x), L = logistic function.
Maximum likelihood with a weak normal penalty on b (mean 0, standard deviation 2 per point of inflation), to keep b
finite in early windows with a single hike. Thresholds not penalised. Optimiser: scipy BFGS.

## Walk-forward test
Expanding window: to predict a meeting, fit on all sample meetings before it, then store the three probabilities.
Test: every meeting from 2013-01-01 (54 meetings: 8 cuts, 43 holds, 3 hikes). 2008–2012 is training only.

## Benchmarks (three probabilities each)
- **Always hold**: (0, 1, 0).
- **Repeat last decision**: probability 1 on the previous meeting's outcome.
- **Base rates**: share of cuts, holds and hikes among the training meetings so far.

## Scores
- **Main**: multi-class Brier = mean over meetings of the sum over the three classes of (p − outcome)². Lower is better.
- Move vs hold Brier with P(move) = P(cut) + P(hike), compared with v1 (0.1523).
- Direction: on test meetings with a move, the model's direction = the larger of P(cut) and P(hike).
  Compared with the rule "same direction as the previous move" (9 of 11).
- Permutation test on the multi-class Brier: shuffle outcomes over the test meetings 10,000 times (seed 42).

## Robustness R1 (reported, not used for the verdict)
Adds a second input: direction of the last move before the meeting (−1 cut, +1 hike).

## Success criterion
v6 "works" only if its multi-class Brier is lower than all three benchmarks **and** the permutation p-value is
below 0.05. Otherwise the report says so.

# v5: Bayesian logistic regression, move vs hold — frozen specification

Written and committed on 2026-12-08, **before the model was run on any data**.
Changing anything below after seeing results counts as a new variant and must be logged in `VARIANTS.md`.
Built by Marwane Benaddi with Claude (AI) as coach and coder. This is a learning project.

## Honest disclosure
- v5 is written after v1 to v4 and after the exploration batch (VARIANTS.md rows 1 to 5). The test period is the same
  as v1's, so it is not fresh: this is the 28th look at it.
- The second input (previous meeting was a move) is a well-known feature of central banks (rate moves come in series,
  "gradualism"), but its usefulness here was already visible in v1's "repeat last decision" benchmark
  (5 of 11 moves caught, 6 false alarms). This is a choice informed by the test period and is stated as such.
- Note: v1's Firth regression is itself a Bayesian logistic regression with Jeffreys' prior. v5 changes the prior
  and adds an input that the prior keeps under control.

## Question
Same as v1: at each Council meeting, does BAM **move** its key rate (1) or **hold** (0)?

## Data
Same as v1 (`model/SPEC_v1.md`): `data/Decisions_BAM.csv`, meetings from 2008-01-01 (74 meetings, 14 moves),
IMF CPI for Morocco, inflation of month M−2 for a meeting in month M.

## Inputs
1. `gap = |inflation(M−2) − 2|` (v1's input).
2. `prev_move = 1` if the previous Council meeting changed the rate, else 0.

## Model and prior
Logistic regression with the default weakly informative prior of Gelman, Jakulin, Pittau and Su (2008),
"A weakly informative default prior distribution for logistic and other regression models":
- the continuous input is centred and scaled to standard deviation 0.5; the binary input is centred
  (both using the training meetings only);
- each coefficient: Cauchy(0, 2.5); intercept: Cauchy(0, 10).
The prior says only that a coefficient is very unlikely to be enormous. It does not use any BAM data.

Posterior: random-walk Metropolis (numpy), seed 42, proposal covariance from the posterior mode's inverse Hessian
scaled by 2.4²/3, 1,000 burn-in then 5,000 kept draws per fit.
Prediction: posterior mean probability (the average of the predicted probability over the draws).

## Walk-forward test
Identical to v1: expanding window, first prediction the first meeting of 2013, last the most recent meeting
(54 meetings, 11 moves). Each fit uses the meetings before the predicted one only.

## Scores and benchmarks
As v1: Brier (main), log-loss, moves caught / false alarms at 50%, permutation test (10,000, seed 42).
Benchmarks: always hold, repeat last decision, base-rate coin, **and v1** (Brier 0.1523).
Also reported: Brier without the 2022-09 to 2023-03 meetings, and the posterior of the coefficients on all data.

## Robustness (reported, not used for the verdict)
- R1: same prior, `gap` only (isolates the effect of changing Firth's prior to Gelman's).

## Success criterion
v5 "works" only if its Brier score is lower than all four benchmarks (including v1) **and** the permutation p-value
is below 0.05. Otherwise the report says so and v1 stays the live model.

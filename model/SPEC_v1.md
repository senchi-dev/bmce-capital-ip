# Baseline v1: frozen specification

Written and committed on 2026-12-01, **before any result was computed**.
Changing anything below after seeing results counts as a new variant and must be logged in `VARIANTS.md`.

Built by Marwane Benaddi with Claude (AI) as coach and coder. This is a learning project.

## Question
At each Bank Al-Maghrib Council meeting: does BAM **move** its key rate (1) or **hold** (0)?

## Data
- Decisions: `data/Decisions_BAM.csv`, checked against BAM's official decision history and press releases (2026-12-01).
- Sample: every meeting from 2008-01-01 onward (74 meetings, 14 moves). The first 20 meetings (2008 to 2012, 3 moves) are training only.
- Inflation: year-on-year change of Morocco's consumer price index, monthly.
  Source: IMF, CPI dataset (`IMF.STA/CPI`, series `MAR.CPI._T.IX.M`). It republishes HCP's index and covers 2007 to today.
  HCP's own monthly API starts in 2017 only. Check against BAM's published inflation, 2018 to 2026: mean gap 0.05 points.

## Point-in-time rule
For a meeting held in month M, the model uses the inflation figure for **month M−2**.
HCP publishes month m around the 20th of month m+1, so M−2 was always public before the meeting.
This is conservative: sometimes month M−1 was also out.

## Input (one, because 14 events allow about one)
`x = |inflation − 2|`, the distance of inflation from 2%, in either direction.
Why: a move-vs-hold model needs pressure in *either* direction. Inflation far above 2% pushes towards a hike, far below towards a cut.
2% is used as the reference because BAM's medium-term forecasts and communication centre on price stability around 2%. It is not an official target.

## Model
Logistic regression estimated with **Firth's penalised likelihood** (Firth, 1993), written in numpy in `model/firth.py`.

## Walk-forward test
- Expanding window: to predict meeting t+1, fit on all sample meetings 1..t, then store the predicted probability.
- First prediction: the first meeting of 2013. Last: the most recent meeting.
- Nothing is chosen with the full history: the input, the 2% reference, the lag and the start date are fixed here.

## Benchmarks (probabilities)
- **Always hold**: p = 0 every time.
- **Repeat last decision**: p = 1 if the previous meeting was a move, else 0.
- **Base-rate coin**: p = share of moves among the training meetings so far.

## Scores
- **Brier score** (main). Log-loss with probabilities clipped to [0.01, 0.99]. Lower is better for both.
- Moves caught and false alarms at a 50% threshold, with exact (Clopper-Pearson) 95% intervals.
- Permutation test on the Brier score: shuffle the outcomes over the test meetings 10,000 times (seed 42). Report how often chance does as well as the model.

## Direction (secondary, not modelled)
Rule: the next move goes in the same direction as the previous move. It is scored on the test-period moves.

## Success criterion
v1 "works" only if its Brier score is lower than all three benchmarks, **and** the permutation p-value is below 0.05.
Otherwise the report says so, and v1 becomes the bar for v2.

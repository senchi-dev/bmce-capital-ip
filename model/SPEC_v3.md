# v3: BAM's estimated New Keynesian policy rule, applied out of sample — frozen specification

Written and committed on 2026-12-02, **before the rule was computed on any data**.
Changing anything below after seeing results counts as a new variant and must be logged in `VARIANTS.md`.
Built by Marwane Benaddi with Claude (AI) as coach and coder. This is a learning project.

## Question
Does the policy rule that Bank Al-Maghrib's research department estimated in 2018 describe what BAM actually did
**after** the estimation sample, from 2017 to 2026?

This is not a move/hold probability model like v1 and v2: the rule gives a **level** of the interbank rate each quarter.
Its scores are therefore not comparable with the Brier scores of v1 and v2.

## Source of the rule
El Othmani, J. (2018), « Estimation bayésienne d'un modèle néo-keynésien pour l'économie marocaine »,
Bank Al-Maghrib, Document de travail. Hybrid New Keynesian model, quarterly data 1998Q1–2016Q4.
Equation (10), augmented Taylor rule, with the posterior modes of Table 1:

    î(t) = ρi · î(t−1) + (1 − ρi) · [ ρπ · E_t π̂(t+1) + ρy · ŷ(t) − ρres · E_t rês(t+1) ]

    ρi = 0.84   ρπ = 1.82   ρy = 0.57   ρres = 0.72

- î: interbank rate (TMP) minus its sample mean; π̂: year-on-year inflation minus its sample mean;
  ŷ: output gap (HP filter on log real GDP); rês: reserves cycle (HP filter on log foreign reserves).
- All variables in fractions (0.01 = 1 point), as in the paper's figures.
- This is a research paper. Its author states the views are not necessarily BAM's. BAM's official projection model
  (MQPM) has a different rule whose coefficients are not public.

## Data (quarterly)
| Variable | Source | Construction |
|---|---|---|
| Interbank rate i | IMF MFS_IR, `MAR.MMRT_RT_PT_A_PT.Q` (money market rate, % a year) | as published |
| Inflation π | IMF CPI, `MAR.CPI._T.SRP_IX.M` (spliced CPI, monthly) | year-on-year change of the quarterly average |
| Output gap ŷ | IMF QNEA, `MAR.B1GQ.Q.SA.XDC.Q` (real GDP, volume, seasonally adjusted), 2014Q1 onward | log level minus HP trend, λ = 1600, two-sided, whole available sample |
| Reserves cycle rês | IMF MFS_CBS, `MAR.S121_A_ACO_NRES_CBS.XDC.M` (central bank claims on non-residents, dirhams), 2002Q1 onward | log of the quarterly average minus HP trend, λ = 1600, two-sided |

Means used to centre i and π: their averages over **1998Q1–2016Q4**, the paper's estimation sample.
A data snapshot is saved to `model/data_v3.csv` so the run can be reproduced.

Known differences with the paper: GDP and reserves series are not the exact ones the author used (they are not
published with the paper); the output gap here is filtered on 2014–2026 only (quarterly GDP before 2014 is not available
from these sources); two-sided HP filters use data after date t (as the paper did in-sample).

## Expectations
- **Primary**: E_t π̂(t+1) and E_t rês(t+1) = the values actually realised at t+1 (perfect foresight, the closest
  stand-in for the model's rational expectations).
- **Robustness R1**: naive expectations, values at t.
- **Robustness R2**: centring means computed only on data from 1998Q1 to t−1 (expanding), instead of 1998–2016.

## Test period
2017Q1 to 2026Q1 (37 quarters): every quarter after the paper's sample for which all inputs, including t+1, exist.

## Tests
1. **One step ahead**: rule rate at t using the actual rate at t−1. Benchmark: random walk, i(t) = i(t−1).
   Score: root mean squared error in basis points.
2. **Direction**: on quarters where the actual rate moved by 10 bp or more, share where the rule moved it in the same
   direction (sign of rule(t) − i(t−1) vs sign of i(t) − i(t−1)), with an exact 95% interval.
   Also reported, not scored: the rule's direction in the quarter of each of the 8 policy rate moves since 2017.
3. **Dynamic path**: start from the actual rate in 2016Q4, then feed the rule its own past output (no actual rates).
   Benchmark: the rate frozen at its 2016Q4 level. Score: RMSE in basis points. Shown as a chart.

## Success criterion
The 2018 rule "describes 2017–2026" only if **both**: its one-step RMSE is lower than the random walk's, **and** its
direction hit rate on moving quarters is above 50%. Otherwise the report says so. R1 and R2 are reported but do not
change the verdict.

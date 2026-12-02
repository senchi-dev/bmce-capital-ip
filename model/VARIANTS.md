# Variants log

Every model variant ever run on the test period, in order. Honest reporting needs the full count.

| # | Date | Variant | Change vs previous | Result |
|---|---|---|---|---|
| 1 | 2026-12-01 | v1: Firth logit on \|inflation(M-2) - 2\| | first model | Brier 0.152 vs coin 0.167, hold 0.204, repeat 0.222; permutation p = 0.031; passes the frozen criterion, but without 2022-23 Brier 0.150 vs coin 0.146 (no gain) |
| 2 | 2026-12-01 | v2: Firth logit on \|real rate - neutral real rate\| (neutral = expanding mean) | input replaced (v1 missed the cuts) | Brier 0.160 (worse than v1 0.152); permutation p = 0.146; FAILS. Gave Sept 2022 hike p = 0.000 (extrapolation beyond anything seen before) |
| 3 | 2026-12-02 | v3: BAM research rule (El Othmani 2018, posterior modes) applied to 2017-2026 | different target: interbank rate level, quarterly | One-step RMSE 96.5 bp vs random walk 17.9 bp; direction 5/8 moving quarters; dynamic path RMSE 349 bp vs frozen rate 48 bp; FAILS. R1 naive 96.6 bp, R2 expanding mean 94.5 bp. Diagnosis: target swings -8.9% to 16%, neutral 3.5% vs actual ~2.3% |
| 4 | 2026-12-02 | v4: rule re-estimated by OLS on BAM's own inflation forecasts (press releases), walk-forward | coefficients estimated instead of borrowed (v3 overreacted) | Walk-forward RMSE 19.8 bp vs random walk 20.8 bp, but only 1 of 8 moves caught (3 false alarms on 21 holds); FAILS. R1 next-year forecast: 18.8 bp, 2/8. Full-sample long-run response to forecast inflation 0.65 (paper: 1.82), inertia 0.87. Spec said 28 test meetings; there are 29 (counting slip in the spec, no design change) |

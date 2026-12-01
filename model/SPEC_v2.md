# Variant v2: frozen specification

Written and committed on 2026-12-01, **before v2 was run**. Same rules as `SPEC_v1.md` except the input.
Built by Marwane Benaddi with Claude (AI) as coach and coder. This is a learning project.

## Honest disclosure
v2 was designed **after** seeing v1's results: v1 missed the cuts, which happened with inflation between 0 and 2%.
Designing a second model after seeing the first one's errors uses up some of the test period's honesty.
That is why every variant is logged in `VARIANTS.md` and the count is reported with the results.

## What did not work first (data, not results)
- The plan was to add BAM's inflation-expectations survey from the press releases. It only appears from September 2022 (16 meetings), too short to test.
- Quarterly GDP (HCP and IMF) only starts in 2014, too short to estimate an output gap point-in-time for a 2008 start.
- Council press releases before 2014 could not be found on bkam.ma under their current URLs.

## Input (one)
`x = |real rate − neutral real rate|`
- **Real rate** at a meeting = key rate in force before the meeting minus inflation for month M−2 (same inflation series and lag as v1).
- **Neutral real rate** = average of the monthly real rate from January 2007 up to month M−2 (only the past, so it is known at the time).
- Intuition: Taylor-rule logic. When the real rate drifts far above neutral, policy is too tight (pressure to cut). Far below, it is too loose (pressure to hike).

## Everything else as in v1
Same target (move vs hold), sample (2008 onward), test period (2013 onward, expanding window), Firth logistic regression, benchmarks, scores, permutation test (10,000, seed 42), and success criterion.
**Extra criterion for v2**: v2 replaces v1 only if its Brier score is lower than v1's on the same test meetings.

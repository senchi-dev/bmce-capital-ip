# v6: v5 with core inflation instead of headline inflation — frozen specification

Written and committed on 2026-12-08, **before the model was estimated on core inflation**.
Changing anything below after seeing results counts as a new variant and must be logged in `VARIANTS.md`.
Built by Marwane Benaddi with Claude (AI) as coach and coder. This is a learning project.

## Honest disclosure
Asked by Marwane after seeing v5 (fails its criterion vs v1 by 0.002, direction 11/11). The test period has been
looked at by v1 to v5 and an exploration batch. The clean test remains the Council meetings after 2026-12-08.

## Why core inflation
BAM's press releases discuss core inflation (excluding volatile food and administered prices) as the measure of
underlying pressure. Headline swings with fresh food and droughts, which BAM looks through.

## Change vs v5 (everything else identical: `model/SPEC_v5.md`)
- `gap = core inflation(M−2) − 2`, signed. Same 2% reference, same M−2 point-in-time rule.
- Core inflation series `model/core_inflation_mar.csv`:
  - June 2009 to December 2017: year-on-year change of HCP's "indicateur d'inflation sous-jacente" (base 2006), read
    from HCP's monthly IPC press releases (hcp.ma, rubrique Actualité IPC), i.e. the figure published at the time.
  - January 2018 onward: BAM's file "Inflation et inflation sous-jacente" (same file as the site).
  - Known break: in 2018, where both exist, HCP base 2006 is 0.1 to 1.5 points below BAM's series
    (mean gap 0.76). The two are spliced at January 2018 without adjustment.
- **Sample**: HCP published no core indicator before June 2009 (the ICV period). The first meeting with core
  inflation at M−2 is September 2009. Six training meetings (March 2008 to June 2009, 2 moves) are dropped.
  The test period is unchanged: 54 meetings from 2013-03 to 2026-09, 11 moves.

## Scores, benchmarks, permutation test: as in v5.

## Robustness (reported, not used for the verdict)
- R1: flat priors. R2: core gap only (no `last`).
- R3: v5 (headline inflation) re-run on the same shortened sample, so the comparison isolates the input change.

## Success criterion
v6 "works" only if **all three**: its three-way Brier is lower than all three benchmarks; permutation p < 0.05;
its three-way Brier is lower than v5's 0.3103.

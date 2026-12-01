# Variants log

Every model variant ever run on the test period, in order. Honest reporting needs the full count.

| # | Date | Variant | Change vs previous | Result |
|---|---|---|---|---|
| 1 | 2026-12-01 | v1: Firth logit on \|inflation(M-2) - 2\| | first model | Brier 0.152 vs coin 0.167, hold 0.204, repeat 0.222; permutation p = 0.031; passes the frozen criterion, but without 2022-23 Brier 0.150 vs coin 0.146 (no gain) |

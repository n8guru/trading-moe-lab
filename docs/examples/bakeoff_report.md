# Fixture bake-off report (trading-moe-lab)

This is a **reproducible competitor artifact**, not a claim that this lab beats ATD.
Paste ATD `summary.json` into `bakeoff/COMPARE.md` for a human A/B.

- Generated (UTC): `2026-12-01T18:23:40Z`
- Venue: `LOCAL_SIM`
- Float policy: `decimal-v0-8dp-half-even`
- Fixtures digest file: `e74a91b9f42be5729c25a08159a50741e007a475a7e0ead313333fe4ab20cf88`
- Eval window: 2018-01-02 .. 2023-12-29
- Initial cash: 1000000.00
- Protocol: `1.1.0`
- Costs: 10 bps 1x / 20 bps 2x + 5 bps adverse
- 2x mode: `same_tape_fee_overlay` (same 1x fills, extra cash fee)
- Sharpe RF: BIL daily total return (fixture)
- Return semantic: TOTAL_RETURN

## Pre-registered family outcomes

| Family | Outcome | Note |
| --- | --- | --- |
| H1 dual momentum | `INCONCLUSIVE` | Honest label vs costs; not vs ATD |
| H2 CS momentum | `INCONCLUSIVE` | Honest label vs costs; not vs ATD |
| H3 2–5d reversal | `INCONCLUSIVE` | Pre-registered expected INCONCLUSIVE |

## Metrics (Decimal strings; display_float64 is reporting-only)

| Run | CAGR | Max DD | Sharpe | Hit rate | Turnover | Final NAV | Fills |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CASH_1x | 0.01957050 | 0.00116703 | -0.89398177 | 0.80550224 | 0.15417137 | 1121008.55406900 | 2 |
| CASH_2x | 0.01958902 | 0.00116815 | 11.66500899 | 0.80550224 | 0.15431903 | 1120009.56523800 | 2 |
| EW_1x | -0.02399670 | 0.45408933 | -0.27348214 | 0.48752399 | 0.50310961 | 879732.32705820 | 711 |
| EW_2x | -0.02441915 | 0.45541378 | -0.27593691 | 0.48752399 | 0.50417054 | 876594.16331640 | 711 |
| H1_1x | -0.08488689 | 0.55662493 | -0.85549652 | 0.55982086 | 3.72882948 | 586857.10126830 | 100 |
| H1_2x | -0.08970464 | 0.56950182 | -0.87823809 | 0.55918106 | 3.78643894 | 568030.30593660 | 100 |
| H2_1x | -0.06013989 | 0.45437807 | -0.83213176 | 0.39283429 | 3.45985635 | 689780.90957010 | 128 |
| H2_2x | -0.06435741 | 0.46780766 | -0.86835249 | 0.39283429 | 3.50418295 | 671453.31354020 | 128 |
| H3_1x | -0.08241310 | 0.55767271 | -0.45757473 | 0.47472809 | 17.03279648 | 597507.59659960 | 305 |
| H3_2x | -0.10427446 | 0.62134246 | -0.49965490 | 0.46960972 | 18.79998744 | 517176.72839920 | 305 |
| SPY_1x | -0.07554013 | 0.55803490 | -0.46592572 | 0.48112604 | 0.19933123 | 640022.08924590 | 2 |
| SPY_2x | -0.07563082 | 0.55853340 | -0.46565609 | 0.48112604 | 0.19957813 | 639023.11359180 | 2 |

## How to reproduce offline

```bash
python3 bakeoff/run_bakeoff.py
```

See `bakeoff/PROTOCOL.md`. Labeled equity curve: `equity_curve.svg` (PNG is a compact unlabeled companion).

H3 high turnover plus costs is pre-registered INCONCLUSIVE. H1/H2 INCONCLUSIVE on this synthetic panel is an honest result, not a product failure.
Official 2x is a same-tape fee overlay (identical fills, +10 bps extra cash fee), so 2x NAV cannot exceed 1x NAV.


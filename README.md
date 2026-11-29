# Vibration Trend Classification

[![make.fun · u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![rank](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/Nasan-Duodushu/makefun-vibration-trend-20261129/rank.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)
[![reward](https://make.fun/badge/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08/Nasan-Duodushu/makefun-vibration-trend-20261129/reward.svg)](https://make.fun/bounty/u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08?utm_source=github&utm_medium=readme&utm_campaign=u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08)

Entry for make.fun `u-quick-pika-95-7579-vibration-trend-classification-8b5c2a08`:
classify a vibration sensor series and, when a real level change happened,
pin down when it started.

## What it does

`main.py` (Python 3.13, standard library only) reads one `.in` file per case
from `MAKEFUN_INPUT_DIR` and writes the matching `.out` file to
`MAKEFUN_OUTPUT_DIR`. Each input is `{"timestamps": [...], "values": [...]}`;
each output is `{"label": ..., "onset_time": ...}` with one of five labels:

- `sustained_rise` — the level keeps climbing after the onset
- `step_stable` — the level jumps to a new plateau and stays there
- `spike_recovery` — a sharp excursion that falls most of the way back
- `no_change` — flat, or only brief excursions that decay away
- `insufficient_data` — too few active readings, too short a span, or a
  departure only at the very end that cannot be confirmed

## How it works

1. **Floor split.** Readings near zero (below `min(0.2, 0.5 × P90)`) are the
   machine sitting idle; they are dropped before anything else. A series
   that never leaves the floor band has no live data at all.
2. **Glitch filter.** A median-of-three smooths the active series, so one
   wild reading cannot fake a change.
3. **Change-point scan.** The strongest upward level shift is found by
   maximising the log-mean gap over all splits (prefix sums, O(n)), with
   enough readings and span on both sides to confirm a change. A split
   ratio below 1.12 means no real change.
4. **Walk-back onset.** From the split, walk back to where the series first
   left its pre-change level (two consecutive readings at or under
   baseline × 1.12), then take the midpoint of the raw readings bracketing
   that crossing — that is the reported onset.
5. **Shape.** The post-onset segment decides the label: recovered most of
   the elevation and settled near baseline → spike; end level well above
   the just-after level → sustained rise; otherwise a stable step.

If no split is significant, a fallback scan looks for a departure that
persists to the end of the series: a decaying one is a transient
(`no_change`), a held one that cannot be confirmed is
`insufficient_data` (rule C).

## Run it

```bash
MAKEFUN_INPUT_DIR=examples/input MAKEFUN_OUTPUT_DIR=/tmp/out python3 main.py
```

## Local check

Against the kit's 8 development cases (the kit's reference checker):
**8/8 pass**, including exact onsets on the sustained-rise and step cases.
Seven synthetic edge cases (4 readings, all-floor, single glitch,
end-of-series tail, 30,000-reading ramp, ramped step, downward step) all
behave correctly, and repeated runs are byte-identical. Runtime is
~0.02 s per case, far inside the 1.2 s limit.

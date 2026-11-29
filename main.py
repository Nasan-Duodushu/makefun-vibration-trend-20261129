"""Vibration trend classification and onset estimation.

Reads one JSON line per .in file in MAKEFUN_INPUT_DIR (default /input) and
writes one JSON line per matching .out file in MAKEFUN_OUTPUT_DIR
(default /output), same stem. Input: {"timestamps": [...], "values": [...]}.
Output: {"label": <one of five>, "onset_time": <number|null>}.

Pipeline: split floor (inactive) readings from active ones, median-filter
the active series to squash isolated glitches, find the strongest upward
level shift by a change-point scan over log values, walk back from it to
where the series first left its pre-change level, then classify the
post-onset shape as sustained_rise, step_stable or spike_recovery. Brief
excursions that decay back are transients and report no_change; a clear
departure only at the very end that cannot be confirmed falls under rule C
and reports insufficient_data.
"""
import json
import math
import os
from statistics import median

DELTA = 0.12        # departure: level above the pre-change level by this
TRAIL = 10          # trailing smoothed readings forming the local baseline
PERSIST = 5         # consecutive smoothed readings back under threshold = end
HOLD = 10           # readings after a trigger that must stay elevated
MIN_PRE_N = 6       # confirmed change: readings strictly before onset
MIN_PRE_SPAN = 10.0  # ... spanning at least this many days
MIN_POST_N = 7      # confirmed change: readings at/after onset
MIN_POST_SPAN = 14.0  # ... spanning at least this many days
SPLIT_RATIO = 1.12  # best split's post/pre level ratio: a real change
RISE_RATIO = 1.4    # end level vs just-after-transition level: sustained rise
STEP_RATIO = 1.12   # post level vs baseline: a real step
RECOVER_FRAC = 0.5  # share of the elevation given back: a spike, not a step
RECOVER_LEVEL = 1.5  # recovered end level vs baseline: still a spike


def _med(xs):
    return median(xs)


def floor_cut(values):
    """Floor readings log near zero while the machine is inactive.

    The floor band sits near zero in every observed series, far below any
    live baseline, so a reading counts as floor when it is below both an
    absolute band (0.2) and half of the series' 90th percentile (which
    keeps tiny-baseline series working).
    """
    s = sorted(values)
    p90 = s[min(len(s) - 1, int(0.9 * len(s)))]
    return min(0.2, 0.5 * p90)


def smooth3(vals):
    """Median of each reading with its neighbours; squashes lone glitches."""
    n = len(vals)
    out = []
    for i in range(n):
        lo = i - 1 if i > 0 else 0
        hi = i + 1 if i < n - 1 else n - 1
        out.append(_med(vals[lo:hi + 1]))
    return out


def _onset_bracket(at, av, trig, thr):
    """Midpoint between the last sub-threshold and first above-threshold
    raw active readings around the trigger index."""
    j = trig - 1
    while j >= 0 and av[j] > thr:
        j -= 1
    k = trig
    while k < len(av) and av[k] <= thr:
        k += 1
    if k >= len(av):
        return at[-1]
    if j < 0:
        return at[k]
    return (at[j] + at[k]) / 2.0


def _tail_is_decaying(s, trig, thr):
    """True when the tail elevation falls back toward baseline instead of
    holding: a restart transient cut off by the end of the series."""
    tail = [x for x in s[trig:] if x > thr]
    if len(tail) < 4:
        return False
    first = _med(tail[:3])
    last = _med(tail[-3:])
    return last < 0.8 * first


def _best_split(at, s):
    """Strongest upward level shift: split maximising the log-mean gap,
    with enough readings and span on both sides to confirm a change.
    Returns (ratio, k) or (1.0, None)."""
    n = len(s)
    lg = [math.log(x) for x in s]
    pref = [0.0]
    for x in lg:
        pref.append(pref[-1] + x)
    best = 0.0
    best_k = None
    for k in range(MIN_PRE_N, n - MIN_POST_N + 1):
        # Three days of slack beyond the pre-change gate: the walk-back
        # onset sits a little before the split, and a gradual ramp's best
        # split hugs the earliest allowed index.
        if at[k - 1] - at[0] < MIN_PRE_SPAN + 3.0:
            continue
        if at[-1] - at[k] < MIN_POST_SPAN:
            continue
        gap = (pref[n] - pref[k]) / (n - k) - pref[k] / k
        if gap > best:
            best = gap
            best_k = k
    return math.exp(best), best_k


def _walk_back(s, k, thr):
    """First index of the sustained run above thr that contains k: walk
    back until two consecutive readings sit at or under the threshold."""
    j = k
    while j > 1:
        if s[j - 1] <= thr and s[j - 2] <= thr:
            break
        j -= 1
    return j


def _tail_scan(at, av, s):
    """Fallback when no split is significant: look for a departure that
    persists to the end of the series. A decaying one is a transient
    (no_change); a held one cannot be confirmed (insufficient_data)."""
    n = len(s)
    i = 6
    while i < n:
        base = _med(s[max(0, i - TRAIL):i])
        thr = base * (1.0 + DELTA)
        if s[i] <= thr or _med(s[i:i + 5]) <= thr:
            i += 1
            continue
        if min(s[i:i + HOLD]) <= thr * 0.97:
            i += 1
            continue
        e = n
        for j in range(i + 1, n - PERSIST + 1):
            if all(x <= thr for x in s[j:j + PERSIST]):
                e = j
                break
        if e >= n:
            if _tail_is_decaying(s, i, thr):
                return "no_change", None
            return "insufficient_data", None
        i = max(e, i + 1)
    return "no_change", None


def classify(ts, vs):
    # No reading ever leaves the floor band: the machine never went live.
    if max(vs) < 0.2:
        return "insufficient_data", None
    cut = floor_cut(vs)
    act = [(t, v) for t, v in zip(ts, vs) if v >= cut]
    if len(act) < 15:
        return "insufficient_data", None
    if act[-1][0] - act[0][0] < 14.0:
        return "insufficient_data", None
    at = [t for t, _ in act]
    av = [v for _, v in act]
    s = smooth3(av)
    n = len(s)

    ratio, k = _best_split(at, s)
    if k is None or ratio < SPLIT_RATIO:
        return _tail_scan(at, av, s)
    base = _med(s[:k])
    thr = base * (1.0 + DELTA)
    i = _walk_back(s, k, thr)
    onset = _onset_bracket(at, av, i, thr)
    pre = [t for t in at if t < onset]
    post = [t for t in at if t >= onset]
    post_ok = (len(post) >= MIN_POST_N
               and (post[-1] - post[0]) >= MIN_POST_SPAN)
    pre_ok = (len(pre) >= MIN_PRE_N
              and (pre[-1] - pre[0]) >= MIN_PRE_SPAN)
    if not (pre_ok and post_ok):
        if _tail_is_decaying(s, i, thr):
            return "no_change", None
        return "insufficient_data", None
    post_med = _med(s[i:])
    after = _med(s[i + 2:i + 9]) if i + 2 < n else post_med
    end = _med(s[-7:])
    peak = max(s[i:])
    recovered = (peak - end) / (peak - base) if peak > base else 0.0
    if recovered >= RECOVER_FRAC and end <= base * RECOVER_LEVEL:
        return "spike_recovery", round(onset, 4)
    if end >= after * RISE_RATIO and end >= base * 1.5:
        return "sustained_rise", round(onset, 4)
    if post_med < base * STEP_RATIO:
        return "no_change", None
    return "step_stable", round(onset, 4)


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    for name in sorted(os.listdir(in_dir)):
        if not name.endswith(".in"):
            continue
        with open(os.path.join(in_dir, name), encoding="utf-8") as fh:
            case = json.load(fh)
        label, onset = classify(case["timestamps"], case["values"])
        out = {"label": label, "onset_time": onset}
        stem = name[:-3]
        with open(os.path.join(out_dir, stem + ".out"), "w",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(out) + "\n")


if __name__ == "__main__":
    main()

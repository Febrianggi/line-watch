"""X-bar and R, or individuals and moving range, control charts with Western Electric rules. All statistics live here; the LLM never calculates."""
import numpy as np

N = 5                                    # observations per subgroup
A2, D4, D2 = 0.577, 2.114, 2.326             # Shewhart constants for n = 5
D4_MR, D2_MR = 3.267, 1.128                 # moving range of 2 consecutive single values
BASELINE = 25                            # phase I subgroups used to set the limits
RULES = {
    "WE1": "1 titik di luar batas 3 sigma",
    "WE2": "2 dari 3 titik berurutan melewati 2 sigma di sisi yang sama",
    "WE3": "4 dari 5 titik berurutan melewati 1 sigma di sisi yang sama",
    "WE4": "8 titik berurutan di sisi yang sama dari garis tengah",
    "R1": "rentang (R) di atas UCL",
}


def _run(hit, k, m):
    """True where the current point hits and at least k of the last m points hit."""
    c = np.cumsum(hit, axis=-1)
    prev = np.zeros_like(c)
    prev[..., m:] = c[..., :-m]
    return hit & (c - prev >= k)


def flags(z):
    """Western Electric rules on standardized means z (time on the last axis)."""
    out = {"WE1": np.abs(z) > 3}
    for name, level, k, m in (("WE2", 2, 2, 3), ("WE3", 1, 4, 5), ("WE4", 0, 8, 8)):
        out[name] = _run(z > level, k, m) | _run(z < -level, k, m)
    return out


def analyze(x, lsl=None, usl=None):
    """x: array (points, N) for X-bar and R, or (points, 1) for individuals and moving range.
    Limits come from the first BASELINE points only."""
    x = np.asarray(x, float)
    mean = x.mean(axis=1)
    if x.shape[1] == 1:
        rng = np.abs(np.diff(mean, prepend=np.nan))
        d4, width, d2 = D4_MR, 3 / D2_MR, D2_MR
    else:
        rng, d4, width, d2 = np.ptp(x, axis=1), D4, A2, D2
    cl, rbar = mean[:BASELINE].mean(), np.nanmean(rng[:BASELINE])
    f = flags((mean - cl) / (width * rbar / 3))
    f["R1"] = rng > d4 * rbar
    sigma, recent = rbar / d2, mean[-10:].mean()
    return {
        "mean": mean, "range": rng, "rules": [[r for r in RULES if f[r][i]] for i in range(len(x))],
        "cl": cl, "ucl": cl + width * rbar, "lcl": cl - width * rbar,
        "rbar": rbar, "r_ucl": d4 * rbar,
        # ponytail: within-subgroup sigma from phase I and the last 10 means; use a full Ppk study for sign-off
        "cpk": None if lsl is None else min(usl - recent, recent - lsl) / (3 * sigma),
    }

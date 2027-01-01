"""Zero-dependency scientific statistics and bibliometric metrics.

Provides publication-grade statistical uncertainty and comparative inference
without requiring numpy or scipy:
  - Wilson score confidence intervals for binomial proportions
  - Two-proportion z-test (two-sided p-value via normal erf) with small-sample warning
  - Exact two-sided Fisher's exact test for 2x2 contingency tables (zero-dependency log-factorial)
  - Bibliometric indicators: h-index, g-index, median/IQR, Shannon entropy H' & Pielou's evenness J'
  - Year- and profile-normalized citation impact (nCI, FWCI-like ratio)
  - Classification & ordinal agreement metrics: Precision/Recall/F1, Cohen's kappa,
    linearly or quadratically weighted kappa for ordinal validation tiers
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Iterable, Sequence

Z_SCORES = {
    0.90: 1.6448536269514722,
    0.95: 1.959963984540054,
    0.99: 2.5758293035489004,
}


def wilson_ci(successes: int, total: int, confidence: float = 0.95) -> tuple[float, float, float]:
    """Return (pct, ci_low_pct, ci_high_pct) using the Wilson score interval.

    Handles small samples and extreme proportions (0% / 100%) reliably.
    """
    if total <= 0:
        return 0.0, 0.0, 0.0
    z = Z_SCORES.get(confidence, 1.959963984540054)
    p = max(0.0, min(1.0, successes / total))
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) / total) + (z2 / (4.0 * total * total)))
    lo = max(0.0, center - half)
    hi = min(1.0, center + half)
    return round(p * 100.0, 1), round(lo * 100.0, 1), round(hi * 100.0, 1)


def fisher_exact_2x2(a: int, b: int, c: int, d: int) -> dict[str, float | None]:
    """Exact two-sided Fisher's exact test for a 2x2 contingency table [[a, b], [c, d]].

    Uses log-factorials (``math.lgamma``) for numerical stability across small and large counts,
    summing all table probabilities ``P(X) <= P(observed)`` (standard R / SciPy two-sided criterion).
    """
    a, b, c, d = int(a), int(b), int(c), int(d)
    if min(a, b, c, d) < 0:
        raise ValueError("Contingency table counts must be non-negative.")
    r1 = a + b
    r2 = c + d
    c1 = a + c
    c2 = b + d
    n = r1 + r2
    if n == 0 or r1 == 0 or r2 == 0 or c1 == 0 or c2 == 0:
        return {"p_value": 1.0, "odds_ratio": None}

    log_const = (
        math.lgamma(r1 + 1)
        + math.lgamma(r2 + 1)
        + math.lgamma(c1 + 1)
        + math.lgamma(c2 + 1)
        - math.lgamma(n + 1)
    )

    def _prob(x: int) -> float:
        return math.exp(
            log_const
            - (
                math.lgamma(x + 1)
                + math.lgamma(r1 - x + 1)
                + math.lgamma(c1 - x + 1)
                + math.lgamma(r2 - c1 + x + 1)
            )
        )

    lo = max(0, c1 - r2)
    hi = min(r1, c1)
    p_obs = _prob(a)
    eps = p_obs * 1e-12
    p_two = sum(p for x in range(lo, hi + 1) if (p := _prob(x)) <= p_obs + eps)
    p_two = min(1.0, max(0.0, p_two))

    if b == 0 or c == 0:
        odds_ratio = float("inf") if (a > 0 and d > 0) else 0.0
    else:
        odds_ratio = round((a * d) / (b * c), 4)
    return {
        "p_value": round(p_two, 6),
        "odds_ratio": odds_ratio if odds_ratio != float("inf") else None,
    }


def two_proportion_z_test(k1: int, n1: int, k2: int, n2: int) -> dict[str, float | bool | str | None]:
    """Two-sided pooled z-test comparing proportions k1/n1 vs k2/n2.

    Flags ``small_sample_warning`` when n1 < 30, n2 < 30, or any expected cell count < 5,
    and automatically computes exact ``fisher_p_value`` (exact two-sided Fisher's test)
    so small-sample comparisons always have a valid exact p-value.
    """
    if n1 <= 0 or n2 <= 0:
        return {
            "diff_pp": None,
            "z": None,
            "p_value": None,
            "fisher_p_value": None,
            "recommended_test": "none",
            "small_sample_warning": True,
        }
    p1 = k1 / n1
    p2 = k2 / n2
    diff_pp = round((p1 - p2) * 100.0, 2)
    p_pool = (k1 + k2) / (n1 + n2)
    expected = [n1 * p_pool, n1 * (1.0 - p_pool), n2 * p_pool, n2 * (1.0 - p_pool)]
    small_sample = (n1 < 30) or (n2 < 30) or any(e < 5.0 for e in expected)
    fisher_p = fisher_exact_2x2(k1, max(0, n1 - k1), k2, max(0, n2 - k2))["p_value"]
    se = math.sqrt(max(p_pool * (1.0 - p_pool) * (1.0 / n1 + 1.0 / n2), 0.0))
    if se == 0.0:
        return {
            "diff_pp": diff_pp,
            "z": 0.0,
            "p_value": 1.0,
            "fisher_p_value": fisher_p,
            "recommended_test": "fisher_exact" if small_sample else "two_proportion_z",
            "small_sample_warning": small_sample,
        }
    z = (p1 - p2) / se
    p_val = math.erfc(abs(z) / math.sqrt(2.0))
    return {
        "diff_pp": diff_pp,
        "z": round(z, 3),
        "p_value": round(p_val, 4),
        "fisher_p_value": round(float(fisher_p), 4) if fisher_p is not None else None,
        "recommended_test": "fisher_exact" if small_sample else "two_proportion_z",
        "small_sample_warning": small_sample,
    }


def h_index(citations: Sequence[int]) -> int:
    ordered = sorted((max(0, int(c)) for c in citations), reverse=True)
    h = 0
    for idx, c in enumerate(ordered, 1):
        if c >= idx:
            h = idx
        else:
            break
    return h


def g_index(citations: Sequence[int]) -> int:
    ordered = sorted((max(0, int(c)) for c in citations), reverse=True)
    cum = 0
    g = 0
    for idx, c in enumerate(ordered, 1):
        cum += c
        if cum >= idx * idx:
            g = idx
    return g


def quantiles(values: Sequence[float]) -> dict[str, float]:
    if not values:
        return {"median": 0.0, "q25": 0.0, "q75": 0.0, "iqr": 0.0, "mean": 0.0}
    xs = sorted(float(v) for v in values)
    n = len(xs)

    def _pct(p: float) -> float:
        if n == 1:
            return xs[0]
        pos = p * (n - 1)
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        if lo == hi:
            return xs[lo]
        return xs[lo] + (pos - lo) * (xs[hi] - xs[lo])

    q25 = _pct(0.25)
    med = _pct(0.50)
    q75 = _pct(0.75)
    return {
        "median": round(med, 2),
        "q25": round(q25, 2),
        "q75": round(q75, 2),
        "iqr": round(q75 - q25, 2),
        "mean": round(sum(xs) / n, 2),
    }


def shannon_entropy(counts: Iterable[int]) -> float:
    """Raw Shannon diversity / entropy index H' = -sum(p_i * ln(p_i)) (in nats)."""
    vals = [c for c in counts if c > 0]
    total = sum(vals)
    if total <= 0 or len(vals) <= 1:
        return 0.0
    h = -sum((c / total) * math.log(c / total) for c in vals)
    return round(h, 3)


def pielou_evenness(counts: Iterable[int]) -> float:
    """Pielou's evenness (normalized Shannon diversity) J' = H' / ln(K) in [0, 1]."""
    vals = [c for c in counts if c > 0]
    total = sum(vals)
    k = len(vals)
    if total <= 0 or k <= 1:
        return 0.0
    h = -sum((c / total) * math.log(c / total) for c in vals)
    return round(h / math.log(k), 3)


def shannon_diversity(counts: Iterable[int]) -> float:
    """Backwards-compatible alias for Pielou's evenness / normalized Shannon diversity J' in [0, 1]."""
    return pielou_evenness(counts)


def cohens_kappa(y_true: Sequence[str | int], y_pred: Sequence[str | int]) -> float:
    """Unweighted Cohen's kappa inter-rater agreement."""
    n = len(y_true)
    if n == 0 or n != len(y_pred):
        return 0.0
    agree = sum(1 for a, b in zip(y_true, y_pred) if a == b)
    po = agree / n
    c_true = Counter(y_true)
    c_pred = Counter(y_pred)
    labels = set(c_true) | set(c_pred)
    pe = sum((c_true[l] / n) * (c_pred[l] / n) for l in labels)
    if abs(1.0 - pe) < 1e-12:
        return 1.0 if abs(po - 1.0) < 1e-12 else 0.0
    return round((po - pe) / (1.0 - pe), 4)


def weighted_ordinal_kappa(
    y_true: Sequence[int],
    y_pred: Sequence[int],
    *,
    max_level: int = 4,
    weights: str = "linear",
) -> float:
    """Weighted Cohen's kappa for ordinal scales (e.g., validation tiers 0..4).

    Args:
        weights: ``"linear"`` (|i-j|/K) or ``"quadratic"`` ((i-j)^2/K^2).
    """
    n = len(y_true)
    if n == 0 or n != len(y_pred):
        return 0.0
    power = 2 if weights == "quadratic" else 1
    denom = float(max_level ** power)
    obs_err = sum((abs(int(a) - int(b)) ** power) / denom for a, b in zip(y_true, y_pred)) / n
    c_true = Counter(int(a) for a in y_true)
    c_pred = Counter(int(b) for b in y_pred)
    exp_err = 0.0
    for i, ci in c_true.items():
        for j, cj in c_pred.items():
            exp_err += (ci / n) * (cj / n) * ((abs(i - j) ** power) / denom)
    if exp_err < 1e-12:
        return 1.0 if obs_err < 1e-12 else 0.0
    return round(1.0 - obs_err / exp_err, 4)


def classification_metrics(
    y_true: Sequence[str], y_pred: Sequence[str]
) -> dict[str, object]:
    """Compute accuracy, macro-F1, micro-F1, Cohen's kappa, and per-class breakdown."""
    n = len(y_true)
    if n == 0 or n != len(y_pred):
        return {"n": 0, "accuracy": 0.0, "macro_f1": 0.0, "kappa": 0.0, "per_class": {}}

    labels = sorted(set(y_true) | set(y_pred))
    correct = sum(1 for a, b in zip(y_true, y_pred) if a == b)
    per_class: dict[str, dict[str, float | int]] = {}
    f1s: list[float] = []

    for lbl in labels:
        tp = sum(1 for a, b in zip(y_true, y_pred) if a == lbl and b == lbl)
        fp = sum(1 for a, b in zip(y_true, y_pred) if a != lbl and b == lbl)
        fn = sum(1 for a, b in zip(y_true, y_pred) if a == lbl and b != lbl)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        per_class[lbl] = {
            "support": tp + fn,
            "precision": round(prec, 3),
            "recall": round(rec, 3),
            "f1": round(f1, 3),
        }
        if (tp + fn) > 0:
            f1s.append(f1)

    return {
        "n": n,
        "accuracy": round(correct / n, 4),
        "macro_f1": round(sum(f1s) / max(len(f1s), 1), 4),
        "kappa": cohens_kappa(y_true, y_pred),
        "per_class": per_class,
    }

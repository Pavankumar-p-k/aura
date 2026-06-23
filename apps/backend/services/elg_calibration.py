"""Phase 8.96B — ELG Calibration Service

Supports two calibration strategies:

1. Fixed-range: raw_elg ∈ [-0.3, +0.3] → [0, 1]
   Default. Stable over time, comparable across datasets.

2. Percentile-based: periodically compute P5/P95 from warehouse data.
   More adaptive. Use after sample count grows.
"""
from statistics import median
from database import SessionLocal
from models import LearningIntervention
from sqlalchemy import func as sa_func


FIXED_MIN = -0.1
FIXED_MAX = 0.5


def normalize_fixed(raw: float, cal_min: float = FIXED_MIN, cal_max: float = FIXED_MAX) -> float:
    """Fixed-range normalization: raw ∈ [cal_min, cal_max] → [0, 1]."""
    rng = cal_max - cal_min
    if rng <= 0:
        rng = 0.6
    return max(0.0, min(1.0, (raw - cal_min) / rng))


def normalize_percentile(raw: float, p5: float, p95: float) -> float:
    """Percentile-based normalization: raw ∈ [p5, p95] → [0, 1]."""
    rng = p95 - p5
    if rng <= 0:
        rng = 0.6
    return max(0.0, min(1.0, (raw - p5) / rng))


class ELGCalibration:
    """Calibration manager for ELG scores.

    Computes percentile anchors from the warehouse and provides
    both fixed-range and percentile normalization.
    """

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def get_fixed_range(self) -> dict:
        return {"min": FIXED_MIN, "max": FIXED_MAX, "strategy": "fixed"}

    def get_percentile_anchors(self) -> dict:
        """Compute P5 and P95 of raw_elg from all completed interventions."""
        elgs = [
            r[0] for r in self.db.query(LearningIntervention.raw_elg).filter(
                LearningIntervention.raw_elg.isnot(None)
            ).all()
            if r[0] is not None
        ]
        if not elgs:
            return {"p5": FIXED_MIN, "p50": 0.0, "p95": FIXED_MAX, "count": 0}

        elgs.sort()
        n = len(elgs)

        def percentile(data, p):
            k = (len(data) - 1) * p
            f = int(k)
            c = f + 1 if f < len(data) - 1 else f
            if f == c:
                return data[f]
            return data[f] * (c - k) + data[c] * (k - f)

        return {
            "p5": round(percentile(elgs, 0.05), 6),
            "p50": round(percentile(elgs, 0.50), 6),
            "p95": round(percentile(elgs, 0.95), 6),
            "count": n,
            "strategy": "percentile",
        }

    def get_calibration_state(self) -> dict:
        """Current calibration state with both strategies."""
        fixed = self.get_fixed_range()
        percentile = self.get_percentile_anchors()
        return {
            "fixed": fixed,
            "percentile": percentile,
            "recommendation": "fixed" if percentile.get("count", 0) < 500 else "percentile",
        }

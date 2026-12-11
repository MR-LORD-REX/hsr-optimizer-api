"""Public score projection around native benchmark normalization."""
from __future__ import annotations

import math
from models.benchmark.response import BreakpointStatus


def project_benchmark_score(
    *,
    actual_value: float,
    baseline_value: float,
    benchmark_value: float,
    perfection_value: float,
    grade: str,
    breakpoint_status: BreakpointStatus,
) -> dict:
    """Apply public eligibility policy around the engine's piecewise normalization.

    The engine remains authoritative for the values, breakpoint checks and grade.
    This helper only prevents failed/undefined results from becoming misleading scores.
    """
    values = (actual_value, baseline_value, benchmark_value, perfection_value)
    if not all(math.isfinite(value) for value in values) or benchmark_value <= baseline_value:
        return {"scorePercent": None, "grade": None, "eligibility": "notScoreable", "rawScorePercent": None, "unavailableReason": "undefined-normalization"}
    if actual_value < benchmark_value:
        raw = 100 * (actual_value - baseline_value) / (benchmark_value - baseline_value)
    else:
        width = max(perfection_value, benchmark_value) - benchmark_value
        raw = 100 * (1 + (actual_value - benchmark_value) / width) if width > 0 else 100.0
    if any(failure.penaltyEffect == "zeroOutput" for failure in breakpoint_status.failures):
        return {"scorePercent": 0.0, "grade": "F", "eligibility": "failedBreakpoint", "rawScorePercent": raw, "unavailableReason": "hard-breakpoint"}
    if breakpoint_status.failures:
        return {"scorePercent": raw, "grade": grade, "eligibility": "penalized", "rawScorePercent": raw, "unavailableReason": None}
    return {"scorePercent": raw, "grade": grade, "eligibility": "eligible", "rawScorePercent": raw, "unavailableReason": None}

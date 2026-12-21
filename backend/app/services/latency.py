"""Latency measurement helpers.

The brief requires latency to be *measured*, not claimed. Each call already
stores the last observed stage timings in ``CallSession.latency_metrics``; this
module aggregates them into n / p50 / p95 per stage.
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from typing import Any, Iterable

STAGES = ("stt", "llm", "backend", "tts", "total")


def latency_summary(rows: Iterable[str | None]) -> dict[str, Any]:
    buckets: dict[str, list[float]] = defaultdict(list)
    for raw in rows:
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for stage, value in data.items():
            if isinstance(value, (int, float)) and value > 0:
                buckets[stage].append(float(value))

    out: dict[str, Any] = {"samples": sum(len(v) for v in buckets.values()), "stages": {}}
    for stage, values in buckets.items():
        if not values:
            continue
        ordered = sorted(values)
        p95_index = max(int(round(0.95 * (len(ordered) - 1))), 0)
        out["stages"][stage] = {
            "n": len(values),
            "p50_ms": round(statistics.median(values), 1),
            "p95_ms": round(ordered[p95_index], 1),
            "max_ms": round(max(values), 1),
        }
    return out

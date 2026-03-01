# triage/priority_scorer.py
"""
Composite priority scorer that combines signals from the rule engine and the
AI classifier into a single numerical score (0–100) and final Priority enum.

This layer sits between the AI classifier and the dispatcher, allowing
fine-grained ranking within the same Priority bucket (e.g. two CRITICAL
alerts can be ranked against each other so the most urgent surfaces first).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Dict, Optional

from triage.rule_engine import AlertCategory, Priority, TriageResult


# ── Score weights ─────────────────────────────────────────────────────────────
_PRIORITY_BASE: Dict[Priority, int] = {
    Priority.CRITICAL: 80,
    Priority.HIGH:     60,
    Priority.MEDIUM:   40,
    Priority.LOW:      20,
    Priority.SKIP:      0,
}

_CATEGORY_BONUS: Dict[AlertCategory, int] = {
    AlertCategory.SYSTEM_DOWN:    15,
    AlertCategory.FINANCIAL:      12,
    AlertCategory.MISSING_ACK:    10,
    AlertCategory.DATABASE:        8,
    AlertCategory.IDOC_INTERFACE:  6,
    AlertCategory.BATCH_JOB:       5,
    AlertCategory.PERFORMANCE:     3,
    AlertCategory.TRANSPORT:       2,
    AlertCategory.SECURITY:        4,
    AlertCategory.INFO:             0,
    AlertCategory.UNKNOWN:          1,
}

# Decay the score by 1 point for every DECAY_MINUTES minutes since receipt
_DECAY_RATE_PER_MINUTE = 0.5
_MAX_AGE_MINUTES       = 60   # Cap decay at 60 minutes


@dataclass
class ScoredResult:
    """TriageResult enriched with a composite numerical score."""
    triage:    TriageResult
    score:     float       # 0 – 100
    age_minutes: float

    @property
    def priority(self) -> Priority:
        return self.triage.priority


class PriorityScorer:
    """
    Computes a composite score for a TriageResult so that alerts can be
    sorted within the same Priority bucket and digest sections.

    Score = base(priority) + category_bonus + confidence_bonus - age_decay + sla_bonus
    """

    def score(self, triage: TriageResult, received_at: str = "") -> ScoredResult:
        base       = _PRIORITY_BASE.get(triage.priority, 0)
        cat_bonus  = _CATEGORY_BONUS.get(triage.category, 0)
        conf_bonus = round(triage.confidence * 5, 1)   # 0 – 5 points
        sla_bonus  = 8 if triage.sla_breach_risk else 0

        age = self._age_minutes(received_at)
        decay = min(age * _DECAY_RATE_PER_MINUTE, _MAX_AGE_MINUTES * _DECAY_RATE_PER_MINUTE)

        composite = max(0.0, base + cat_bonus + conf_bonus + sla_bonus - decay)
        return ScoredResult(triage=triage, score=round(composite, 2), age_minutes=round(age, 1))

    # ── Private helpers ───────────────────────────────────────────────────────

    def _age_minutes(self, received_at: str) -> float:
        """Return how many minutes ago this email was received."""
        if not received_at:
            return 0.0
        try:
            received_dt = parsedate_to_datetime(received_at)
            now = datetime.now(tz=timezone.utc)
            delta = now - received_dt
            return max(0.0, delta.total_seconds() / 60)
        except Exception:
            return 0.0

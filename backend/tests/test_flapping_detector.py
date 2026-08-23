"""Tests for monitoring/flapping_detector.py — deduplication & alert grouping."""
import pytest

from monitoring.flapping_detector import FlapAlert, FlappingDetector, SingleAlert


@pytest.fixture()
def detector(state_db):
    return FlappingDetector(state_db=state_db, threshold=3, window_seconds=3600)


class TestRecordFailure:
    def test_first_failure_returns_single_alert(self, detector):
        result = detector.record_failure("job_a", "evt-1", "oops", "P2")
        assert isinstance(result, SingleAlert)
        assert result.job_name == "job_a"
        assert result.is_flap is False

    def test_below_threshold_returns_none(self, detector):
        detector.record_failure("job_b", "e1", "oops", "P2")   # → SingleAlert (count=1)
        result = detector.record_failure("job_b", "e2", "oops", "P2")  # count=2
        assert result is None

    def test_at_threshold_returns_flap_alert(self, detector):
        detector.record_failure("job_c", "e1", "err", "P2")  # 1 → SingleAlert
        detector.record_failure("job_c", "e2", "err", "P2")  # 2 → None
        result = detector.record_failure("job_c", "e3", "err", "P2")  # 3 → FlapAlert
        assert isinstance(result, FlapAlert)
        assert result.is_flap is True
        assert result.count == 3
        assert "job_c" in result.message
        assert "3 times" in result.message

    def test_counter_resets_after_flap_alert(self, detector):
        for i in range(3):
            detector.record_failure("job_d", f"e{i}", "err", "P2")
        # Counter was reset by FlapAlert; next failure should be a SingleAlert again
        result = detector.record_failure("job_d", "e4", "err", "P2")
        assert isinstance(result, SingleAlert)

    def test_p1_severity_on_flap(self, detector):
        for i in range(3):
            result = detector.record_failure("job_e", f"e{i}", "err", "P1")
        assert isinstance(result, FlapAlert)
        assert result.severity == "P1"


class TestThresholdOne:
    """When threshold=1 every failure fires immediately as a SingleAlert."""

    def test_every_failure_is_immediate(self, state_db):
        det = FlappingDetector(state_db=state_db, threshold=1)
        for i in range(5):
            result = det.record_failure("job_f", f"e{i}", "err", "P2")
            assert isinstance(result, SingleAlert)


class TestCurrentFlapCount:
    def test_count_matches_increments(self, detector):
        detector.record_failure("job_g", "e1", "x", "P2")
        detector.record_failure("job_g", "e2", "x", "P2")
        assert detector.current_flap_count("job_g") == 2

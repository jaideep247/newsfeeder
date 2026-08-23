"""Tests for monitoring/pattern_extractor.py — regex engine."""
import pytest

from monitoring.pattern_extractor import PatternExtractor


@pytest.fixture()
def extractor():
    return PatternExtractor()


class TestExtract:
    def test_article_id_found(self, extractor):
        text = "Ingestion failed for article_id: abc1234567890"
        result = extractor.extract(text)
        assert "abc1234567890" in result.article_ids

    def test_source_id_found(self, extractor):
        text = "Source_id: bbc-news returned 429"
        result = extractor.extract(text)
        assert "bbc-news" in result.source_ids

    def test_error_code_found(self, extractor):
        text = "Error code: ERR-4042 during write"
        result = extractor.extract(text)
        assert "ERR-4042" in result.error_codes

    def test_url_hash_found(self, extractor):
        text = "Document 1a2b3c4d5e6f7a8b9c0d written to Firestore"
        result = extractor.extract(text)
        assert "1a2b3c4d5e6f7a8b9c0d" in result.url_hashes

    def test_multiple_entities_in_one_string(self, extractor):
        text = (
            "article_id: deadbeef1234567890 | source_id: techcrunch | "
            "error_code: TIMEOUT-503"
        )
        result = extractor.extract(text)
        assert len(result.article_ids) >= 1
        assert len(result.source_ids) >= 1

    def test_no_match_returns_empty(self, extractor):
        result = extractor.extract("Everything is fine, no IDs here.")
        assert result.is_empty()

    def test_deduplication(self, extractor):
        text = "article_id: aabbccddee1122334455 article_id: aabbccddee1122334455"
        result = extractor.extract(text)
        assert result.article_ids.count("aabbccddee1122334455") == 1

    def test_to_dict_structure(self, extractor):
        result = extractor.extract("article_id: zzzzzzzzzz0000000000")
        d = result.to_dict()
        assert set(d.keys()) == {
            "article_ids", "source_ids", "job_names",
            "error_codes", "batch_ids", "url_hashes",
        }


class TestExtractBatch:
    def test_returns_one_result_per_text(self, extractor):
        texts = ["article_id: aaaa00000011112222", "nothing here", "source_id: cnn"]
        results = extractor.extract_batch(texts)
        assert len(results) == 3
        assert not results[1].article_ids  # second text has no article_id


class TestClassifySeverity:
    def test_critical_keyword(self, extractor):
        kw = {"critical": ["CRITICAL", "outage"], "warning": ["WARNING"], "info": []}
        assert extractor.classify_severity("CRITICAL failure in ingestion", kw) == "P1"

    def test_warning_keyword(self, extractor):
        kw = {"critical": ["outage"], "warning": ["timeout"], "info": []}
        assert extractor.classify_severity("timeout after 30s", kw) == "P2"

    def test_no_keyword_returns_info(self, extractor):
        kw = {"critical": ["outage"], "warning": ["timeout"], "info": []}
        assert extractor.classify_severity("all good", kw) == "INFO"

    def test_critical_beats_warning(self, extractor):
        kw = {"critical": ["outage"], "warning": ["timeout"], "info": []}
        assert extractor.classify_severity("outage with timeout", kw) == "P1"


class TestCustomPatterns:
    def test_custom_pattern_loaded(self):
        custom = {"invoice_no": r'INV-(\d{6})'}
        ext = PatternExtractor(patterns=custom)
        result = ext.extract("Processing INV-987654 failed")
        assert "987654" in result.raw_matches.get("invoice_no", [])

    def test_bad_regex_does_not_crash(self):
        bad = {"broken": r'[unclosed'}
        ext = PatternExtractor(patterns=bad)  # should not raise
        result = ext.extract("some text")
        assert result.is_empty()

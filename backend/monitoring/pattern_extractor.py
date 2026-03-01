"""
Regex Pattern Extractor.

Scans raw log/error text and pulls out structured identifiers — article IDs,
source IDs, job names, error codes, batch IDs — so operators can copy-paste
them directly into Firestore / SAP GUI / T-Code without opening the original
email or log file.

Patterns are read from agent_config.yaml so IT ops can add new patterns
without touching Python code.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ExtractedEntities:
    """All identifiers found in a single piece of text."""
    article_ids: list[str] = field(default_factory=list)
    source_ids: list[str] = field(default_factory=list)
    job_names: list[str] = field(default_factory=list)
    error_codes: list[str] = field(default_factory=list)
    batch_ids: list[str] = field(default_factory=list)
    url_hashes: list[str] = field(default_factory=list)
    raw_matches: dict[str, list[str]] = field(default_factory=dict)

    def is_empty(self) -> bool:
        return not any([
            self.article_ids, self.source_ids, self.job_names,
            self.error_codes, self.batch_ids, self.url_hashes,
        ])

    def to_dict(self) -> dict:
        return {
            "article_ids": self.article_ids,
            "source_ids": self.source_ids,
            "job_names": self.job_names,
            "error_codes": self.error_codes,
            "batch_ids": self.batch_ids,
            "url_hashes": self.url_hashes,
        }


# Default patterns — overridden by agent_config.yaml at runtime
_DEFAULT_PATTERNS: dict[str, str] = {
    "article_id": r'(?i)article[_\s\-]?id[:\s=]+([A-Za-z0-9]{10,30})',
    "source_id":  r'(?i)source[_\s\-]?id[:\s=]+([A-Za-z0-9_\-]{3,30})',
    "job_name":   r'(?i)(?:task|job|celery)[_\s\-]?(?:name|id)?[:\s=]+([A-Za-z0-9_\-\.]{4,})',
    "error_code": r'(?i)(?:error|err)[_\s\-]?(?:code)?[:\s#=]+([A-Z0-9\-]{3,20})',
    "batch_id":   r'(?i)batch[_\s\-]?(?:id|run)?[:\s=]+([A-Za-z0-9_\-]{4,30})',
    "url_hash":   r'\b([0-9a-f]{20})\b',
}

# Map pattern key → ExtractedEntities field name
_FIELD_MAP: dict[str, str] = {
    "article_id": "article_ids",
    "source_id":  "source_ids",
    "job_name":   "job_names",
    "error_code": "error_codes",
    "batch_id":   "batch_ids",
    "url_hash":   "url_hashes",
}


class PatternExtractor:
    """
    Compile regexes once and reuse across many texts for efficiency.

    Parameters
    ----------
    patterns : dict mapping a friendly name → raw regex string.
               Falls back to `_DEFAULT_PATTERNS` if not provided.
    """

    def __init__(self, patterns: dict[str, str] | None = None) -> None:
        raw = patterns or _DEFAULT_PATTERNS
        self._compiled: dict[str, re.Pattern] = {}
        for name, pattern in raw.items():
            try:
                self._compiled[name] = re.compile(pattern, re.IGNORECASE)
            except re.error as exc:
                # Bad regex in config should not crash the agent
                import logging
                logging.getLogger(__name__).warning(
                    "Invalid regex for pattern '%s': %s", name, exc
                )

    def extract(self, text: str) -> ExtractedEntities:
        """
        Run all compiled patterns against `text`.

        Returns a populated ``ExtractedEntities`` dataclass.  Duplicates within
        a single text are deduplicated while preserving order.
        """
        result = ExtractedEntities()

        for name, regex in self._compiled.items():
            matches = _unique(regex.findall(text))
            if not matches:
                continue

            result.raw_matches[name] = matches
            field_name = _FIELD_MAP.get(name)
            if field_name:
                getattr(result, field_name).extend(matches)

        return result

    def extract_batch(self, texts: list[str]) -> list[ExtractedEntities]:
        """Extract from a list of texts in one call."""
        return [self.extract(t) for t in texts]

    def classify_severity(self, text: str, keywords: dict[str, list[str]]) -> str:
        """
        Simple keyword-based severity classifier.

        Parameters
        ----------
        text     : The raw log/error message.
        keywords : Dict with keys 'critical', 'warning', 'info' → lists of strings.

        Returns 'P1', 'P2', or 'INFO'.
        """
        text_lower = text.lower()
        for kw in keywords.get("critical", []):
            if kw.lower() in text_lower:
                return "P1"
        for kw in keywords.get("warning", []):
            if kw.lower() in text_lower:
                return "P2"
        return "INFO"


def _unique(items: list[Any]) -> list[Any]:
    """Deduplicate while preserving insertion order."""
    seen: set = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out

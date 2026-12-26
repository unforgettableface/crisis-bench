"""Offline PII and live-contact identifier scanner shared by app/ and simulator/.

No network or socket imports. Rejects real-looking phone numbers, emails, street addresses,
and http(s)/www URLs inside synthetic fixtures and simulation event logs.
"""
from __future__ import annotations

import json
import re

_HASH_KEYS = {"hash", "prev_hash", "content_hash", "dataset_hash", "rubric_hash", "manifest_hash", "checksum"}

_PATTERNS = {
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "phone": re.compile(r"(?<!\w)(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s])\d{3}[-.\s]\d{4}(?!\w)|(?<!\w)\+\d[\d\s().-]{6,}\d(?!\w)|\b\d{3}-\d{4}\b"),
    "url": re.compile(r"(?i)\b(?:https?://|www\.)\S+"),
    "street_address": re.compile(
        r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s+){1,3}"
        r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Court|Ct|Way|Parkway|Pkwy)\b\.?",
        re.IGNORECASE,
    ),
}

# Explicit allow-list for synthetic placeholder labels if ever needed (kept empty for strictness).
def _strip_hashes(obj):
    if isinstance(obj, dict):
        return {k: _strip_hashes(v) for k, v in obj.items() if k not in _HASH_KEYS}
    if isinstance(obj, list):
        return [_strip_hashes(x) for x in obj]
    return obj


def scan_pii_and_identifiers(obj) -> list[dict]:
    """Return list of {'kind': ..., 'match': ...} hits found in obj (excluding hash fields)."""
    cleaned = _strip_hashes(obj)
    text = cleaned if isinstance(cleaned, str) else json.dumps(cleaned, ensure_ascii=False)
    hits = []
    for kind, pattern in _PATTERNS.items():
        for m in pattern.finditer(text):
            hits.append({"kind": kind, "match": m.group(0)})
    return hits


def assert_no_pii(obj, context: str = "payload") -> None:
    hits = scan_pii_and_identifiers(obj)
    if hits:
        sample = ", ".join(f"{h['kind']}={h['match']!r}" for h in hits[:3])
        raise ValueError(f"PII/live identifier detected in {context}: {sample}")

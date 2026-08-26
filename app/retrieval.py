from __future__ import annotations

import json
import re
from pathlib import Path

from .auth import require
from .models import Principal, Source


class DocumentSearchTool:
    def __init__(self, storage: Path) -> None:
        path = storage / "document_index.json"
        self.records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []

    def search(self, principal: Principal, query: str, limit: int = 6) -> list[Source]:
        require(principal, "documents:read")
        ignored = {"about", "because", "cancel", "could", "explain", "from", "have", "should", "that", "the", "this", "what", "when", "where", "which", "with", "without", "would", "your"}
        terms = {term for term in re.findall(r"[a-z0-9]{3,}", query.lower()) if term not in ignored}
        hits: list[Source] = []
        for row in self.records:
            haystack = f"{row['document']} {row['text']}".lower()
            # An agreement only applies when its customer identity appears in
            # the request. This prevents unrelated customer terms from winning
            # solely because all agreements have the highest authority.
            if row["source_type"] == "customer_agreement":
                filename_terms = set(re.findall(r"[a-z0-9]{3,}", row["document"].lower())) - {"agreement", "enterprise", "service", "logistics"}
                if not filename_terms.intersection(terms):
                    continue
            overlap = sum(term in haystack for term in terms)
            if overlap:
                hits.append(Source(**row, score=round(overlap / max(len(terms), 1), 2)))
        return sorted(hits, key=lambda hit: (hit.authority, hit.score), reverse=True)[:limit]

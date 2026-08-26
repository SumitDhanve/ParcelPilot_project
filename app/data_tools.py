from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .auth import require
from .models import Principal


class StructuredDataTool:
    def __init__(self, storage: Path) -> None:
        path = storage / "workbook.json"
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"sheets": {}, "snapshot_notes": []}

    def lookup(self, principal: Principal, query: str) -> dict[str, list[dict[str, Any]]]:
        require(principal, "data:read")
        tokens = set(re.findall(r"[a-z0-9-]{3,}", query.lower()))
        results: dict[str, list[dict[str, Any]]] = {}
        for sheet, rows in self.data["sheets"].items():
            found = []
            for row in rows:
                value = " ".join(str(cell) for cell in row.values() if cell is not None).lower()
                if tokens and any(token in value for token in tokens):
                    found.append(row)
            if found:
                results[sheet] = found[:20]
        return results

    def snapshot_reference(self) -> str | None:
        notes = self.data.get("snapshot_notes", [])
        dated = [note for note in notes if re.search(r"20\d{2}[-/]\d{2}[-/]\d{2}", note)]
        if dated:
            return dated[0]
        candidates = [note for note in notes if "snapshot" in note.lower()]
        return candidates[0] if candidates else None

    def find_order(self, principal: Principal, order_reference: str) -> dict[str, Any] | None:
        """Find an order by its workbook value; never rely on an LLM-created record."""
        require(principal, "data:read")
        for sheet, rows in self.data["sheets"].items():
            if "order" not in sheet.lower():
                continue
            for row in rows:
                for field, value in row.items():
                    if "order" in str(field).lower() and str(value).lower() == order_reference.lower():
                        return row
        return None

    def risks(self, principal: Principal) -> list[dict[str, Any]]:
        require(principal, "risk:read")
        flagged: list[dict[str, Any]] = []
        for sheet, rows in self.data["sheets"].items():
            if "ticket" not in sheet.lower():
                continue
            issue_terms: Counter[str] = Counter()
            for row in rows:
                subject = str(next((v for k, v in row.items() if "subject" in str(k).lower()), "")).lower()
                for term in re.findall(r"[a-z]{4,}", subject):
                    if term not in {"with", "from", "that", "after", "when", "still", "reported"}:
                        issue_terms[term] += 1
            for row in rows:
                raw = " ".join(str(v) for v in row.values() if v is not None).lower()
                severity = str(next((v for k, v in row.items() if "severity" in str(k).lower()), "")).lower()
                subject = str(next((v for k, v in row.items() if "subject" in str(k).lower()), "")).lower()
                reasons: list[str] = []
                if severity in {"high", "critical", "sev1", "sev2"}:
                    reasons.append("high severity")
                if "breach" in raw or "overdue" in raw:
                    reasons.append("SLA-risk signal")
                if re.search(r"\b(all|every)\b.{0,45}\b(failing|fail|outage|unavailable)\b", raw):
                    reasons.append("possible production-wide outage")
                if re.search(r"\b(api key|credential|secret).{0,60}\b(exposure|exposed|public|leak)\b", raw):
                    reasons.append("possible security incident")
                repeated = [term for term in re.findall(r"[a-z]{4,}", subject) if issue_terms[term] >= 2]
                if repeated:
                    reasons.append(f"repeated issue pattern: {', '.join(sorted(set(repeated))[:2])}")
                if reasons:
                    flagged.append({"sheet": sheet, "reason": "; ".join(reasons), "record": row})
        return flagged[:20]

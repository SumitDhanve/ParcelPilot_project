from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
from pypdf import PdfReader

from .models import Authority


def classify(filename: str, text: str) -> tuple[str, int, str]:
    # Classify by the curated data-pack filename, not policy prose. Policies
    # commonly mention agreements and must not thereby inherit agreement authority.
    label = filename.lower()
    if "deprecated" in label or ("support" in label and "v2" in label):
        return "policy", int(Authority.DEPRECATED), "deprecated"
    if "agreement" in label or "enterprise" in label:
        return "customer_agreement", int(Authority.AGREEMENT), "active"
    if "cancellation" in label or "service_credit" in label or "support_policy" in label:
        return "policy_or_sop", int(Authority.CURRENT_POLICY), "current"
    return "product_guide", int(Authority.PRODUCT_GUIDE), "current"


def chunks(text: str, page: int, size: int = 900) -> list[dict[str, Any]]:
    """Make retrieval chunks resilient to PDFs that extract one word per line."""
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []
    pieces: list[str] = []
    while normalized:
        if len(normalized) <= size:
            pieces.append(normalized)
            break
        boundary = normalized.rfind(". ", 0, size)
        boundary = boundary + 1 if boundary > size // 2 else normalized.rfind(" ", 0, size)
        boundary = boundary if boundary > 0 else size
        pieces.append(normalized[:boundary].strip())
        normalized = normalized[boundary:].strip()
    return [{"section": f"page {page}, chunk {index + 1}", "text": piece} for index, piece in enumerate(pieces) if len(piece) > 40]


def ingest(data_dir: Path, storage: Path) -> dict[str, int]:
    storage.mkdir(parents=True, exist_ok=True)
    index: list[dict[str, Any]] = []
    for pdf in sorted(data_dir.glob("*.pdf")):
        reader = PdfReader(str(pdf))
        first_text = "\n".join((page.extract_text() or "") for page in reader.pages[:2])
        source_type, authority, status = classify(pdf.name, first_text)
        for page_number, page in enumerate(reader.pages, start=1):
            for chunk in chunks(page.extract_text() or "", page_number):
                index.append({"document": pdf.name, "source_type": source_type, "authority": authority, "status": status, **chunk})
    (storage / "document_index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")

    workbook: dict[str, list[dict[str, Any]]] = {}
    snapshots: list[str] = []
    for xlsx in data_dir.glob("*.xlsx"):
        for sheet, frame in pd.read_excel(xlsx, sheet_name=None).items():
            frame = frame.where(pd.notna(frame), None)
            rows = frame.to_dict(orient="records")
            workbook[sheet] = rows
            if "readme" in sheet.lower():
                snapshots.extend(str(value) for row in rows for value in row.values() if value is not None)
    (storage / "workbook.json").write_text(json.dumps({"sheets": workbook, "snapshot_notes": snapshots}, default=str, indent=2), encoding="utf-8")
    return {"chunks": len(index), "sheets": len(workbook)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest the ParcelPilot assessment data pack")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--storage-dir", default="storage")
    args = parser.parse_args()
    result = ingest(Path(args.data_dir), Path(args.storage_dir))
    print(f"Indexed {result['chunks']} document chunks and {result['sheets']} workbook sheets.")


if __name__ == "__main__":
    main()

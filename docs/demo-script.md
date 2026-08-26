# Five-minute demo script

**0:00–0:40 — problem and architecture.** Show `docs/architecture.md`: the chat UI orchestrates three independent tools; authority ordering and permissions live in code, not a prompt.

**0:40–1:35 — ingestion.** Put the supplied PDFs and workbook in `data/`, run `python -m app.ingest --data-dir data`, and explain that the index retains document, page/chunk, source type, status, and authority. Point out that the workbook README supplies the snapshot reference.

**1:35–2:45 — multi-tool answer.** Ask a cancellation or credit question using an actual order from the workbook. Expand Tool activity and Evidence. Explain that structured lookup finds the operational record while document search retrieves the applicable agreement and current policy/SOP; the active agreement is ranked first when applicable.

**2:45–3:35 — reliability.** Search a question that has deprecated/historical material. Expand sources and explain why the current policy/agreement controls. Demonstrate that an equal-authority active conflict produces uncertainty rather than an invented conclusion.

**3:35–4:20 — safe action and access.** Ask to escalate. Show the proposal and that no escalation exists yet. Click Confirm to create it. Switch roles: the risk scan is denied to Support Agent and available to Operations Manager.

**4:20–5:00 — product thinking.** Run the risk scan and show the high-severity/SLA-risk list. Close with the deliberately excluded autonomous refunds/closures and the proposed usefulness metric in `docs/product-note.md`.

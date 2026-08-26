# ParcelPilot AI Support Agent

An internal support/operations prototype that answers support questions from the supplied ParcelPilot data pack. It uses local retrieval, structured workbook lookups, source authority rules, role checks, and a two-step confirmation flow for state changes.

## What it demonstrates

- Document search with section-level source metadata and explicit authority/freshness.
- Workbook discovery and scoped account/order/ticket lookup; calculations happen in Python, not the model.
- Source hierarchy: active customer agreement > current policy/SOP > current operations guide > ticket history > deprecated policy.
- Role enforcement in every tool (`support_agent`, `operations_manager`, `admin`), not in prompts.
- Escalation creation only after a separate explicit `confirm` request.
- Explainable answers: tool activity, sources, uncertainties, and conflict notes are returned to the UI.

## Quick start

1. Copy the seven assessment files into `data/` (the original filenames are retained in source metadata). The data pack is deliberately not committed.
2. Create a virtual environment and install dependencies:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

3. Build the local index, then run the app:

   ```powershell
   python -m app.ingest --data-dir data
   python -m app.server
   ```

   Visit `http://localhost:8000`. Select a mocked internal role in the UI. Copy `.env.example` to `.env`, then choose `GROQ_API_KEY` or `GEMINI_API_KEY` and set `LLM_PROVIDER` accordingly. No OpenAI key is required. `LLM_PROVIDER=none` keeps the deterministic evidence-only mode.

4. Run tests:

   ```powershell
   python -m unittest discover -s tests -v
   ```

## Data handling

`app.ingest` extracts PDFs, classifies source status from filenames/content, and reads every Excel sheet without fixed sheet names. The workbook README is scanned for the snapshot timestamp. The generated `storage/` directory is ignored by Git.

## Architecture

See [docs/architecture.md](docs/architecture.md) and [docs/product-note.md](docs/product-note.md). The public API is intentionally dependency-light so reviewers can run it locally. Production replacements are documented there: managed vector search, OIDC/RBAC, an audited action service, and a tool-calling LLM gateway.

## AI coding-tool usage

This prototype was built with Codex assistance for scaffolding and implementation. The retrieval hierarchy, RBAC checks, action confirmation contract, and tests were manually reviewed and implemented as application logic.

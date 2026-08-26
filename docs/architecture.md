# Architecture note

## Request path

`Chat UI -> HTTP API -> Orchestrator -> authorised tools -> evidence-based response`.

The orchestrator is deliberately a narrow workflow coordinator rather than a free-form agent. It first extracts entity-like tokens from the request, then invokes structured lookup and document retrieval where needed. Results are ranked by source authority before a conclusion is generated. Historical tickets are labelled contextual and can never be selected as a rule source.

## Tools

| Tool | Responsibility | Control |
| --- | --- | --- |
| `DocumentSearchTool` | Search chunked PDFs/agreements/operations docs | returns authority, status, section, score; ignores deprecated results if active evidence exists |
| `StructuredDataTool` | Discover workbook sheets, locate account/order/ticket rows, calculate SLA/late-pickup facts | role is verified before data is returned |
| `EscalationTool` | Persist a locally mocked escalation | accepts only a server-issued pending-action ID and explicit confirmation |

## Authority and conflicts

Source metadata is assigned at ingestion. The applicable active customer agreement ranks above active policies/SOPs, then current product guides, tickets, and deprecated material. Search results retain lower-ranked conflicting sources so the UI can explain why they were not controlling. When two active sources have identical authority, the agent reports uncertainty and prepares an escalation instead of choosing arbitrarily.

## Security

The API never accepts a role from free text: the demo context selects a server-side mocked principal. Each tool calls `Authorization.require()` and data rows are filtered there. In production, replace `principal_from_demo_header` with verified OIDC claims and scope data tools by account or regional tenancy. Prompt text has no authority over access.

## Safe action design

An action request creates an in-memory pending proposal containing actor, payload, expiry, and a digest. A response displays that proposal. Only a later `confirm` endpoint call with its ID persists the record. Cancel and expiry remove it. The model cannot invoke persistence directly.

## Observability and trade-offs

Every tool call records a request ID, actor, tool name, allow/deny result, and non-sensitive result count to `storage/audit.jsonl`. Local keyword retrieval makes the assessment easy to run offline but is not semantic search. A production deployment would use hybrid retrieval with citations tied to immutable document versions, a transactional action backend, and an LLM function-calling policy layer.

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from app.actions import EscalationTool
from app.auth import AuthorizationError, principal_from_demo_header
from app.orchestrator import SupportOrchestrator
from app.retrieval import DocumentSearchTool
from app.ingest import chunks, classify


class ControlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = Path(self.tmp.name)
        docs = [
            {"document":"old.pdf", "section":"page 1", "text":"cancellation fee waived", "source_type":"policy", "authority":10, "status":"deprecated"},
            {"document":"current.pdf", "section":"page 2", "text":"cancellation fee applies after dispatch. A service credit applies when pickup is more than 2 hours past the window, carrier fault is confirmed, and there is no customer-caused issue. The credit is the lower of INR 500 or 10% of the shipment fee.", "source_type":"policy_or_sop", "authority":40, "status":"current"},
            {"document":"example_agreement.pdf", "section":"section 4", "text":"Customer may cancel any BOOKED shipment before pickup with no cancellation fee.", "source_type":"customer_agreement", "authority":50, "status":"active"},
        ]
        (self.storage / "document_index.json").write_text(json.dumps(docs))
        (self.storage / "workbook.json").write_text(json.dumps({"sheets":{"Orders":[{"order_id":"DYNAMIC-9","account":"Example","status":"BOOKED","pickup_actual_at":None}]},"snapshot_notes":["Dataset snapshot: 2026-01-01"]}))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_agreement_outranks_current_and_deprecated_policy(self) -> None:
        hits = DocumentSearchTool(self.storage).search(principal_from_demo_header("support_agent"), "Example cancellation fee")
        self.assertEqual(hits[0].document, "example_agreement.pdf")
        self.assertEqual(hits[-1].document, "old.pdf")

    def test_action_is_not_created_until_confirmed(self) -> None:
        tool = EscalationTool(self.storage)
        support = principal_from_demo_header("support_agent")
        proposed = tool.prepare(support, "Investigate", "needs review")
        self.assertFalse((self.storage / "escalations.jsonl").exists())
        manager = principal_from_demo_header("operations_manager")
        with self.assertRaises(ValueError):
            tool.confirm(manager, proposed["action_id"])
        created = tool.confirm(support, proposed["action_id"])
        self.assertTrue(created["escalation_id"].startswith("ESC-"))
        self.assertTrue((self.storage / "escalations.jsonl").exists())

    def test_orchestrator_returns_ranked_sources_and_snapshot(self) -> None:
        response = SupportOrchestrator(self.storage).answer(principal_from_demo_header("support_agent"), "Can Example cancel DYNAMIC-9 without a cancellation fee?")
        self.assertEqual(response.sources[0].document, "example_agreement.pdf")
        self.assertIn("snapshot", response.answer.lower())

    def test_risk_scan_is_role_restricted(self) -> None:
        agent = SupportOrchestrator(self.storage)
        with self.assertRaises(AuthorizationError):
            agent.risk_scan(principal_from_demo_header("support_agent"))

    def test_risk_scan_detects_outage_from_ticket_content_without_severity_column(self) -> None:
        data = json.loads((self.storage / "workbook.json").read_text())
        data["sheets"]["Tickets"] = [{"ticket_id": "T-1", "subject": "All shipment creation is failing", "description": "Every user cannot create shipments."}]
        (self.storage / "workbook.json").write_text(json.dumps(data))
        issues = SupportOrchestrator(self.storage).risk_scan(principal_from_demo_header("operations_manager"))
        self.assertEqual(len(issues), 1)
        self.assertIn("production-wide outage", issues[0]["reason"])

    def test_chunking_handles_word_per_line_pdf_extraction(self) -> None:
        extracted = "ParcelPilot\n \nSupport\n \nPolicy\n \ncontains\n \nthe\n \ncurrent\n \ncancellation\n \nrule."
        result = chunks(extracted, page=1)
        self.assertEqual(len(result), 1)
        self.assertIn("current cancellation rule", result[0]["text"])

    def test_policy_mentioning_agreements_does_not_become_an_agreement(self) -> None:
        source_type, authority, status = classify("03_Cancellation_and_Service_Credit_SOP_v4.pdf", "A signed customer agreement may override this SOP.")
        self.assertEqual((source_type, authority, status), ("policy_or_sop", 40, "current"))

    def test_unrelated_customer_agreement_is_not_retrieved(self) -> None:
        hits = DocumentSearchTool(self.storage).search(principal_from_demo_header("support_agent"), "Other customer cancellation fee")
        self.assertNotIn("example_agreement.pdf", [hit.document for hit in hits])

    def test_generic_order_lookup_requests_an_order_reference(self) -> None:
        response = SupportOrchestrator(self.storage).answer(principal_from_demo_header("support_agent"), "Check an order and its cancellation terms")
        self.assertIn("order reference", response.answer)
        self.assertEqual(response.tool_events[0].name, "Clarification")

    def test_multiple_current_sources_are_not_automatically_a_conflict(self) -> None:
        agent = SupportOrchestrator(self.storage)
        response = agent.answer(principal_from_demo_header("support_agent"), "DYNAMIC-9 cancellation fee")
        self.assertIsNone(response.uncertainty)

    def test_cancellation_decision_uses_order_and_active_agreement(self) -> None:
        response = SupportOrchestrator(self.storage).answer(principal_from_demo_header("support_agent"), "Can Example cancel DYNAMIC-9 without a cancellation fee?")
        self.assertIn("Yes.", response.answer)
        self.assertIn("active customer agreement", response.answer)

    def test_snapshot_reference_prefers_the_actual_timestamp(self) -> None:
        data = json.loads((self.storage / "workbook.json").read_text())
        data["snapshot_notes"] = ["Dataset snapshot", "2026-08-16 11:00 Asia/Kolkata"]
        (self.storage / "workbook.json").write_text(json.dumps(data))
        self.assertEqual(SupportOrchestrator(self.storage).data.snapshot_reference(), "2026-08-16 11:00 Asia/Kolkata")

    def test_generic_late_pickup_explains_default_policy_but_withholds_commitment(self) -> None:
        response = SupportOrchestrator(self.storage).answer(principal_from_demo_header("support_agent"), "A pickup is three hours late because of carrier fault. Should I get a service credit?")
        self.assertIn("appears eligible", response.answer)
        self.assertIn("cannot confirm", response.answer)


if __name__ == "__main__":
    unittest.main()

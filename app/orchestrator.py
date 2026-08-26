from __future__ import annotations

import os
import re
import uuid
from datetime import datetime
from pathlib import Path

from .actions import EscalationTool
from .audit import log_event
from .data_tools import StructuredDataTool
from .llm import EvidenceWriter, LLMError
from .models import AgentResponse, Principal, Source, ToolEvent
from .retrieval import DocumentSearchTool


class SupportOrchestrator:
    def __init__(self, storage: Path) -> None:
        self.storage = storage
        self.documents = DocumentSearchTool(storage)
        self.data = StructuredDataTool(storage)
        self.escalations = EscalationTool(storage)
        self.writer = EvidenceWriter()

    def answer(self, principal: Principal, message: str) -> AgentResponse:
        request_id = uuid.uuid4().hex
        events: list[ToolEvent] = []
        if not message.strip():
            return AgentResponse(request_id, "Please enter a support question or an escalation request.")
        if self._needs_order_reference(message):
            return AgentResponse(
                request_id,
                "Please provide the order reference (and customer name if available). I need that context to retrieve the order, identify the account agreement, and apply the correct cancellation terms.",
                tool_events=[ToolEvent("Clarification", "No order reference supplied; no data lookup performed.")],
                uncertainty="A general policy answer could miss customer-specific terms.",
            )
        action_requested = bool(re.search(r"\b(create|open|make|prepare)\b.*\b(escalation|follow.?up)\b|\bescalate\b", message, re.I))
        if action_requested:
            proposal = self.escalations.prepare(principal, "Support escalation", message)
            log_event(self.storage, request_id, principal.user_id, "EscalationTool.prepare", "ok", 1)
            return AgentResponse(request_id, "I prepared an escalation proposal. Review it and explicitly confirm to create it.", tool_events=[ToolEvent("EscalationTool.prepare", "Prepared; no state changed.")], proposed_action=proposal)

        structured = self.data.lookup(principal, message)
        record_count = sum(len(rows) for rows in structured.values())
        events.append(ToolEvent("StructuredDataTool.lookup", f"Found {record_count} matching structured records across {len(structured)} sheets."))
        log_event(self.storage, request_id, principal.user_id, "StructuredDataTool.lookup", "ok", record_count)
        sources = self.documents.search(principal, message)
        events.append(ToolEvent("DocumentSearchTool.search", f"Retrieved {len(sources)} ranked document chunks."))
        log_event(self.storage, request_id, principal.user_id, "DocumentSearchTool.search", "ok", len(sources))

        snapshot = self.data.snapshot_reference()
        order_reference = self._order_reference(message)
        order = self.data.find_order(principal, order_reference) if order_reference else None
        if order_reference and order:
            events.append(ToolEvent("StructuredDataTool.find_order", f"Located exact order record: {order_reference}."))
        cancellation = self._cancellation_conclusion(order, sources, message)
        if cancellation:
            answer = cancellation
            if snapshot:
                answer += f" The order timestamps are evaluated at the workbook snapshot: {snapshot}."
            return AgentResponse(request_id, answer, sources=sources, tool_events=events)
        service_credit = self._service_credit_conclusion(message, sources, order)
        if service_credit:
            answer, uncertainty = service_credit
            if snapshot:
                answer += f" The policy is assessed against the workbook snapshot: {snapshot}."
            return AgentResponse(request_id, answer, sources=sources, tool_events=events, uncertainty=uncertainty)
        if not sources and not structured:
            return AgentResponse(request_id, "I cannot determine this confidently from the available data. No matching operational record or authoritative document section was found.", tool_events=events, uncertainty="Try including an order, account, ticket, or issue reference; otherwise prepare an escalation.")

        controlling = sources[0] if sources else None
        conflict = self._conflict(sources)
        evidence = self._evidence(structured)
        if controlling:
            answer = f"The best available controlling evidence is {controlling.document} ({controlling.status}, {controlling.section}). {evidence}"
            answer += " I ranked this source using the active-agreement/current-policy hierarchy; historical and deprecated material cannot override it."
        else:
            answer = f"I found relevant operational data, but no supporting policy or agreement text. {evidence} I cannot make a policy determination confidently without authoritative documentation."
        if snapshot:
            answer += f" Time-sensitive facts are evaluated against the workbook snapshot reference: {snapshot}."
        uncertainty = None
        if conflict:
            uncertainty = "Relevant sources disagree at the same authority level. A human review is required before making a commitment."
            answer += " I found an unresolved conflict among equally authoritative active sources; do not promise an exception without escalation."
        try:
            answer = self.writer.write(message, answer, sources)
            if self.writer.enabled:
                events.append(ToolEvent("EvidenceWriter", f"Generated a grounded summary with {self.writer.provider}."))
        except LLMError as exc:
            events.append(ToolEvent("EvidenceWriter", str(exc), ok=False))
        return AgentResponse(request_id, answer, sources=sources, tool_events=events, uncertainty=uncertainty)

    @staticmethod
    def _conflict(sources: list[Source]) -> bool:
        if len(sources) < 2:
            return False
        top = [source for source in sources if source.authority == sources[0].authority and source.status in {"active", "current"}]
        # Multiple policies/SOPs commonly complement one another. Flag a
        # conflict only for explicit opposing commitments at equal authority.
        text = " ".join(source.text.lower() for source in top)
        waiver = any(term in text for term in ("no cancellation fee", "fee waived", "without a cancellation fee", "not charged"))
        charge = any(term in text for term in ("cancellation fee applies", "fee will apply", "will be charged", "fee is charged"))
        return waiver and charge

    @staticmethod
    def _needs_order_reference(message: str) -> bool:
        asks_for_lookup = bool(re.search(r"\b(check|investigate|look\s*up|find)\s+(an?\s+)?order\b", message, re.I))
        identifier = bool(re.search(r"\b[a-z]{2,}[\-_][a-z0-9]+\b", message, re.I))
        return asks_for_lookup and not identifier

    @staticmethod
    def _order_reference(message: str) -> str | None:
        match = re.search(r"\b[a-z]{2,}[\-_][a-z0-9]+\b", message, re.I)
        return match.group(0) if match else None

    @staticmethod
    def _cancellation_conclusion(order: dict[str, object] | None, sources: list[Source], message: str) -> str | None:
        if not order or not re.search(r"\bcancel|cancellation\b", message, re.I):
            return None
        order_id = str(next((value for key, value in order.items() if "order" in key.lower()), "this order"))
        status = str(order.get("status", "")).upper()
        actual_pickup = order.get("pickup_actual_at")
        agreement = next((source for source in sources if source.source_type == "customer_agreement"), None)
        if status == "BOOKED" and not actual_pickup:
            if agreement and re.search(r"cancel any booked shipment before pickup with no cancellation fee", agreement.text, re.I):
                return f"Yes. {order_id} is BOOKED and has not been picked up. The applicable active customer agreement explicitly allows cancellation of any BOOKED shipment before pickup with no cancellation fee."
            sop = next((source for source in sources if source.source_type == "policy_or_sop"), None)
            if sop:
                minutes = SupportOrchestrator._minutes_between(order.get("booked_at"), order.get("cancellation_requested_at"))
                free_window = re.search(r"no fee within (\d+) minutes", sop.text, re.I)
                fee = re.search(r"charge INR\s*([\d,]+)", sop.text, re.I)
                if minutes is not None and free_window and minutes <= int(free_window.group(1)):
                    return f"Yes. {order_id} is BOOKED and not yet picked up; its cancellation request was {minutes} minutes after booking, within the current SOP's {free_window.group(1)}-minute no-fee window."
                if fee:
                    return f"No. {order_id} is BOOKED and not yet picked up, but the request is outside the current SOP's no-fee window. The SOP specifies a cancellation fee of INR {fee.group(1)} unless an applicable agreement waives it."
        if status == "PICKED_UP" or actual_pickup:
            return f"No. {order_id} has already been picked up. The current cancellation SOP says picked-up shipments should use the return-to-origin workflow rather than cancellation."
        if status == "DELIVERED":
            return f"No. {order_id} is DELIVERED. The current cancellation SOP says delivered shipments cannot be cancelled."
        return f"I found {order_id}, but its status is insufficient to determine cancellation eligibility confidently."

    @staticmethod
    def _minutes_between(start: object, end: object) -> int | None:
        if not start or not end:
            return None
        try:
            return round((datetime.fromisoformat(str(end)) - datetime.fromisoformat(str(start))).total_seconds() / 60)
        except ValueError:
            return None

    @staticmethod
    def _service_credit_conclusion(message: str, sources: list[Source], order: dict[str, object] | None) -> tuple[str, str | None] | None:
        if not re.search(r"\b(service credit|pickup.{0,30}(late|delay)|carrier fault)\b", message, re.I):
            return None
        sop = next((source for source in sources if source.source_type == "policy_or_sop" and "credit" in source.text.lower()), None)
        if not sop:
            return ("I cannot determine service-credit eligibility confidently because the current service-credit SOP was not retrieved.", "Provide an order or account reference so I can retrieve the applicable terms.")
        threshold = re.search(r"more than (\d+) hours past", sop.text, re.I)
        cap = re.search(r"lower of INR\s*([\d,]+) or (\d+)%", sop.text, re.I)
        threshold_text = f"more than {threshold.group(1)} hours late" if threshold else "the current delay threshold"
        credit_text = f"the lower of INR {cap.group(1)} or {cap.group(2)}% of the shipment fee" if cap else "the policy-specified credit amount"
        stated_lateness = re.search(r"\b(\d+)\s*hours?\s*(late|delay)", message, re.I)
        stated_hours = int(stated_lateness.group(1)) if stated_lateness else SupportOrchestrator._spelled_hours(message)
        carrier_fault = bool(re.search(r"carrier fault", message, re.I))
        meets_delay = bool(stated_hours is not None and threshold and stated_hours > int(threshold.group(1)))
        if meets_delay and carrier_fault:
            return (
                f"Under the current default SOP, this appears eligible: the stated pickup delay is {stated_hours} hours, exceeding the {threshold_text}, and carrier fault is stated. The default credit is {credit_text}. I cannot confirm or promise it yet because I still need the account/order to check for an applicable agreement and verify there was no customer-caused issue.",
                "Provide the order or account reference before creating or promising a service credit.",
            )
        return (
            f"I cannot confirm eligibility from the information provided. The current SOP requires a pickup delay of {threshold_text}, carrier fault, and no customer-caused issue; its default credit is {credit_text}.",
            "Provide the order or account reference and the actual pickup timing.",
        )

    @staticmethod
    def _spelled_hours(message: str) -> int | None:
        values = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
        match = re.search(r"\b(" + "|".join(values) + r")\s*hours?\s*(late|delay)", message, re.I)
        return values[match.group(1).lower()] if match else None

    @staticmethod
    def _evidence(records: dict[str, list[dict[str, object]]]) -> str:
        if not records:
            return "No matching structured account, order, or ticket record was returned."
        labels = ", ".join(f"{sheet}: {len(rows)} record(s)" for sheet, rows in records.items())
        return f"Structured lookup returned {labels}."

    def risk_scan(self, principal: Principal) -> list[dict[str, object]]:
        return self.data.risks(principal)

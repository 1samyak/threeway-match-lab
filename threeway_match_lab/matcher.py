"""Deterministic quantity and price matching with explicit line references.

All prices are integer minor units; quantities are whole units. Accepted
invoices consume received quantities only after every line passes validation.
"""
from dataclasses import dataclass
import re


class InputError(ValueError):
    """Invalid input shape or value (as opposed to a business rejection)."""


def fields(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise InputError("Unexpected or missing fields")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", value):
        raise InputError("IDs must be 1–80 ASCII letters, digits, ., _, or -")
    return value


def integer(value, low=0):
    if type(value) is not int or not low <= value <= 10**12:
        raise InputError("Expected bounded integer")
    return value


def currency(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
        raise InputError("Expected an uppercase three-letter currency label")
    return value


@dataclass(frozen=True)
class OrderLine:
    quantity: int
    price: int
    currency: str
    tolerance: int


class MatchLab:
    """In-memory ledger, not a general ledger or production payment system."""

    def __init__(self, order_lines):
        if not isinstance(order_lines, list) or not 1 <= len(order_lines) <= 10000:
            raise InputError("Expected 1–10000 purchase order lines")
        self._orders = {}
        self._received = {}
        self._matched = {}
        self._receipts = {}
        self._invoices = {}
        self._accepted = set()
        for row in order_lines:
            fields(row, ("po", "line", "quantity", "unit_price_minor", "currency", "tolerance_minor"))
            key = identifier(row["po"]), identifier(row["line"])
            if key in self._orders:
                raise InputError("Duplicate purchase order line")
            self._orders[key] = OrderLine(integer(row["quantity"], 1),
                                         integer(row["unit_price_minor"]),
                                         currency(row["currency"]),
                                         integer(row["tolerance_minor"]))
            self._received[key] = self._matched[key] = 0

    def _result(self, event_id, status, reasons=None):
        return {"id": event_id, "status": status, "reasons": reasons or []}

    def receipt(self, event):
        fields(event, ("kind", "id", "po", "line", "quantity"))
        if event["kind"] != "receipt":
            raise InputError("Expected receipt")
        rid = identifier(event["id"])
        key = identifier(event["po"]), identifier(event["line"])
        qty = integer(event["quantity"], 1)
        fingerprint = (key, qty)
        if rid in self._receipts:
            return self._result(rid, "duplicate" if self._receipts[rid] == fingerprint
                                else "rejected", [] if self._receipts[rid] == fingerprint
                                else [{"code": "receipt_id_conflict"}])
        if key not in self._orders:
            return self._result(rid, "rejected", [{"code": "unknown_order_line"}])
        if qty > self._orders[key].quantity - self._received[key]:
            return self._result(rid, "rejected", [{"code": "over_receipt"}])
        self._receipts[rid] = fingerprint
        self._received[key] += qty
        return self._result(rid, "accepted")

    def invoice(self, event):
        fields(event, ("kind", "id", "lines"))
        if event["kind"] != "invoice":
            raise InputError("Expected invoice")
        iid = identifier(event["id"])
        if not isinstance(event["lines"], list) or not 1 <= len(event["lines"]) <= 10000:
            raise InputError("Expected 1–10000 invoice lines")
        lines = {}
        for row in event["lines"]:
            fields(row, ("po", "line", "quantity", "unit_price_minor", "currency"))
            key = identifier(row["po"]), identifier(row["line"])
            if key in lines:
                raise InputError("Duplicate invoice purchase order line")
            lines[key] = (integer(row["quantity"], 1), integer(row["unit_price_minor"]),
                          currency(row["currency"]))
        fingerprint = tuple(sorted(lines.items()))
        if iid in self._invoices:
            if self._invoices[iid] != fingerprint:
                return self._result(iid, "rejected", [{"code": "invoice_id_conflict"}])
            if iid in self._accepted:
                return self._result(iid, "duplicate")
        # Bind first structurally valid submission, including business rejections.
        # Exact retry after receipts arrive is allowed. Corrections require new IDs.
        self._invoices[iid] = fingerprint
        reasons = []
        for key, (qty, price, curr) in fingerprint:
            extra = {"po": key[0], "line": key[1]}
            if key not in self._orders:
                reasons.append({"code": "unknown_order_line", **extra})
                continue
            order = self._orders[key]
            available = self._received[key] - self._matched[key]
            if qty > available:
                reasons.append({"code": "receipt_shortage", "shortage": qty - available, **extra})
            if curr != order.currency:
                reasons.append({"code": "currency_mismatch", **extra})
            elif abs(price - order.price) > order.tolerance:
                reasons.append({"code": "price_tolerance", "delta_minor": price - order.price, **extra})
        if reasons:
            return self._result(iid, "rejected", reasons)
        for key, (qty, _, _) in fingerprint:
            self._matched[key] += qty
        self._accepted.add(iid)
        return self._result(iid, "accepted")

    def apply(self, event):
        if not isinstance(event, dict):
            raise InputError("Expected event object")
        if event.get("kind") == "receipt":
            return self.receipt(event)
        if event.get("kind") == "invoice":
            return self.invoice(event)
        raise InputError("Unknown event kind")

    def snapshot(self):
        return [{"po": po, "line": line, "currency": order.currency,
                 "ordered": order.quantity, "received": self._received[po, line],
                 "matched": self._matched[po, line],
                 "available": self._received[po, line] - self._matched[po, line]}
                for (po, line), order in sorted(self._orders.items())]


def replay(document):
    """Replay a fixed order and event stream, reporting balances after each event."""
    fields(document, ("order_lines", "events"))
    if not isinstance(document["events"], list) or len(document["events"]) > 10000:
        raise InputError("Expected list of up to 10000 events")
    lab = MatchLab(document["order_lines"])
    if len(document["events"]) * len(document["order_lines"]) > 100000:
        raise InputError("Scenario would exceed 100000 trace rows")
    results = []
    for event in document["events"]:
        results.append({**lab.apply(event), "balances": lab.snapshot()})
    return {"results": results, "balances": lab.snapshot()}

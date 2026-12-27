# Threeway Match Lab

A small, auditable purchase order / goods receipt / invoice matcher for engineers building accounts-payable software. It demonstrates the rule that a valid invoice cannot consume goods received against a different order line. It does not pay invoices.

## Run the example

Python 3.11+; no runtime dependencies or network calls.

```sh
python -m threeway_match_lab examples/partial-delivery.json
python -m unittest discover -s tests -v
```

Optional local installation: `python -m pip install .`, then `threeway-match-lab examples/partial-delivery.json --compact`.

The fictional PO orders ten units at INR 250. Two receipts deliver four and three units; the second receipt's replay adds nothing. The first invoice consumes six, leaving one received unit available. A two-unit invoice is rejected for a one-unit shortage without consuming that remaining unit. Three more units arrive; an exact retry now succeeds, leaving two. A changed receipt using the same accepted ID is rejected. INR 252.51 exceeds the INR 2.50 absolute per-unit tolerance; INR 252.50 is accepted and leaves one unit.

## Input and result contract

A scenario contains exactly `order_lines` and `events`. Each order line has `po`, `line`, `quantity`, `currency`, `unit_price_minor` and `tolerance_minor`. For INR, 25000 represents ₹250. All quantities are positive whole integer units and prices/tolerances nonnegative integer minor units (no currency conversion or precision registry). IDs are ASCII identifiers up to 80 characters. Supply one immutable purchase order line for each unique (PO, line) tuple. Receipts have `kind: "receipt"`, `id`, `po`, `line`, `quantity`. Invoices have `kind: "invoice"`, `id`, and a list of unique order-line references with quantity, price and currency. Duplicate order-line references in one invoice are invalid; consolidate upstream before assigning an invoice ID.

The result contains ordered event results (`accepted`, `duplicate`, `rejected`), structured reason codes, and ordered, per-line balance snapshots. A receipt cannot exceed ordered units. Invoice matching requires exact currency, a price difference no greater than the configured absolute per-unit tolerance in either direction, and sufficient received quantity not yet consumed by accepted invoices. A multi-line invoice is all-or-nothing. Receipt IDs bind when accepted; invoices bind when first structurally valid even if a business rule rejects them. An exact replay of an accepted ID has no effect. A structurally identical rejected invoice may be retried after a receipt arrives. A changed invoice/accepted receipt with the same ID is rejected; corrections require new IDs and reconciliation outside this lab. Invoice and receipt ID namespaces are separate.

CLI exit 0 means the scenario replay completed, not that every event matched. Inspect each event status. Invalid syntax/schema, duplicate JSON keys, or unreadable input exits 2 without a partial trace.

## Use in tests

```python
import json
from threeway_match_lab import replay

with open("examples/partial-delivery.json") as file:
    result = replay(json.load(file))
assert result["results"][4]["reasons"][0]["shortage"] == 1
assert result["results"][6]["balances"][0]["available"] == 2
```

Import `MatchLab` for a single in-process event stream; `snapshot()` exposes copies of balances. No event timestamps or live purchase systems are involved.

## Boundaries

This technical preview is intended for synthetic fixtures and QA, not production approvals. It has no vendor identity verification, discounts, tax, shipping, purchase-order amendments, late corrections, returns, fractional quantities, unit conversion, multi-currency settlement, persistent storage, concurrency, authorization or reconciliation to a general ledger. Prices are supplied by the caller; a match is not proof of delivery or correctness, nor a payment approval. The CLI caps source bytes and trace rows; use additional resource controls and privacy safeguards for real data. There are no real customer examples.

Apache-2.0.

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from threeway_match_lab import InputError, MatchLab, replay

ROOT = Path(__file__).resolve().parents[1]
DEMO = json.loads((ROOT / "examples/partial-delivery.json").read_text())


def po(line="L1", qty=10):
    return dict(po="PO-1", line=line, quantity=qty, unit_price_minor=25000,
                currency="INR", tolerance_minor=250)


def receipt(i="R", qty=4, line="L1"):
    return dict(kind="receipt", id=i, po="PO-1", line=line, quantity=qty)


def line(qty=1, price=25000, currency="INR", line="L1"):
    return dict(po="PO-1", line=line, quantity=qty, unit_price_minor=price, currency=currency)


def invoice(i="I", *lines):
    return dict(kind="invoice", id=i, lines=list(lines or (line(),)))


class MatchTests(unittest.TestCase):
    def setUp(self):
        self.lab = MatchLab([po(), po("L2")])

    def assert_status(self, event, status):
        result = self.lab.apply(event)
        self.assertEqual(result["status"], status)
        return result

    def test_fixture(self):
        report = replay(DEMO)
        self.assertEqual([r["status"] for r in report["results"]],
                         ["accepted", "accepted", "duplicate", "accepted", "rejected",
                          "accepted", "accepted", "rejected", "rejected", "accepted"])
        self.assertEqual([r["balances"][0]["available"] for r in report["results"]],
                         [4, 7, 7, 1, 1, 4, 2, 2, 2, 1])
        self.assertEqual(report["results"][4]["reasons"][0]["shortage"], 1)

    def test_partial_and_duplicate_receipt(self):
        self.assert_status(receipt(), "accepted")
        self.assert_status(receipt(), "duplicate")
        self.assertEqual(self.lab.snapshot()[0]["received"], 4)

    def test_conflicting_receipt(self):
        self.assert_status(receipt(), "accepted")
        self.assertEqual(self.assert_status(receipt(qty=5), "rejected")["reasons"][0]["code"],
                         "receipt_id_conflict")

    def test_overreceipt(self):
        self.assert_status(receipt(qty=11), "rejected")
        self.assertEqual(self.lab.snapshot()[0]["received"], 0)

    def test_unknown_receipt_line(self):
        self.assert_status(receipt(line="X"), "rejected")

    def test_invoice_atomic_multiline(self):
        self.assert_status(receipt(), "accepted")
        retry = invoice("I", line(4), line(2, line="L2"))
        self.assert_status(retry, "rejected")
        self.assertEqual([b["matched"] for b in self.lab.snapshot()], [0, 0])
        self.assert_status(receipt("R2", 2, "L2"), "accepted")
        self.assert_status(retry, "accepted")
        self.assertEqual([b["matched"] for b in self.lab.snapshot()], [4, 2])
        self.assert_status(invoice("I", line(2, line="L2"), line(4)), "duplicate")

    def test_rejected_invoice_id_is_bound(self):
        self.assert_status(invoice("I", line(2)), "rejected")
        self.assert_status(receipt(), "accepted")
        self.assertEqual(self.assert_status(invoice("I", line(1)), "rejected")["reasons"][0]["code"],
                         "invoice_id_conflict")
        self.assert_status(invoice("I", line(2)), "accepted")

    def test_invoice_conflict_after_accept(self):
        self.assert_status(receipt(), "accepted")
        self.assert_status(invoice(), "accepted")
        self.assert_status(invoice("I", line(2)), "rejected")
        self.assertEqual(self.lab.snapshot()[0]["matched"], 1)

    def test_inclusive_positive_price_boundary(self):
        self.assert_status(receipt(), "accepted")
        self.assert_status(invoice("A", line(price=25250)), "accepted")
        self.assert_status(invoice("B", line(price=25251)), "rejected")

    def test_inclusive_negative_price_boundary(self):
        self.assert_status(receipt(), "accepted")
        self.assert_status(invoice("A", line(price=24750)), "accepted")
        self.assert_status(invoice("B", line(price=24749)), "rejected")

    def test_currency_mismatch(self):
        self.assert_status(receipt(), "accepted")
        self.assertEqual(self.assert_status(invoice("I", line(currency="USD")), "rejected")["reasons"][0]["code"],
                         "currency_mismatch")

    def test_unknown_order_line(self):
        self.assert_status(invoice("I", line(line="X")), "rejected")

    def test_duplicate_invoice_line_invalid(self):
        with self.assertRaises(InputError):
            self.lab.apply(invoice("I", line(), line()))

    def test_duplicate_order_line_invalid(self):
        with self.assertRaises(InputError):
            MatchLab([po(), po()])

    def test_integer_validation(self):
        for qty in (0, -1, True, 1.0, 10**12+1):
            with self.subTest(qty=qty), self.assertRaises(InputError):
                self.lab.apply(receipt(qty=qty))

    def test_extra_field_rejected(self):
        with self.assertRaises(InputError):
            self.lab.apply({**receipt(), "comment": "unexpected"})

    def test_unrecognized_event(self):
        with self.assertRaises(InputError):
            self.lab.apply({"kind": "payment"})

    def test_input_not_mutated(self):
        original = copy.deepcopy(DEMO)
        self.assertEqual(replay(DEMO), replay(DEMO))
        self.assertEqual(original, DEMO)

    def test_snapshot_not_mutable_state(self):
        self.lab.snapshot()[0]["received"] = 99
        self.assertEqual(self.lab.snapshot()[0]["received"], 0)

    def test_cli(self):
        run = subprocess.run([sys.executable, "-m", "threeway_match_lab",
                              str(ROOT / "examples/partial-delivery.json"), "--compact"],
                             cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0)
        self.assertEqual(json.loads(run.stdout), replay(DEMO))

    def test_cli_duplicate_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "duplicate.json"
            path.write_text('{"events":[],"events":[]}')
            run = subprocess.run([sys.executable, "-m", "threeway_match_lab", str(path)],
                                 cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(run.stdout, "")


if __name__ == "__main__":
    unittest.main()

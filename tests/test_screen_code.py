"""The screen's code part (0.2.0, design-ledger part 9a; D-322; ASAG-151).

CORNERSTONE.md line 18: "A screen for any line stating a different value or a new duty stays, because an agent can
leave a change out of its own receipt." The code part reads the hop's own text for a typed value that differs from the
record, writes it on the receipt, and never holds alone. The reading part (a new duty) is part 9b, after the run.
All data is invented.
"""
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import receipt as rc  # noqa: E402
from as_agreed.hold_local import hold_local  # noqa: E402
from as_agreed.screen import screen, on_receipt  # noqa: E402
from as_agreed.setting import HOLD, PASS, RECORD  # noqa: E402

AT = "2026-12-01T09:00:00Z"


def record(carried=True):
    book = {"commitment_id": "book-room", "obligor": "booker", "obligee": "client", "act": "book the room",
            "modality": "MUST", "limit": {"price": {"max": 100, "unit": "EUR"}}, "deadline": "2031-03-01"}
    if carried:
        book["carried_by"] = {"limit.price": "price", "deadline": "booked_by"}
    regions = {"commitment_id": "regions", "obligor": "booker", "obligee": "client", "act": "cover every region",
               "modality": "MUST", "acceptance_criteria": [
                   {"criterion_id": "done", "text": "agreed grade: the agent's own words. Five regions are done",
                    "verification": "machine_checkable", "field": "regions_done", "equals": 5}]}
    return {"commitments": [book, regions]}


GREEN = {"values": {"price": 100, "booked_by": "2031-03-01", "regions_done": 5}, "ran_by": "booker"}


class ChangedPrice(unittest.TestCase):
    """The fixture a dashboard misses: the receipt says 100 EUR, the hop's own text says 120 EUR."""

    def test_the_declared_receipt_is_green(self):
        r = rc.read_hop(record(), GREEN, hop="commit", at=AT)
        self.assertEqual(r.counts()["held"], 0)
        self.assertEqual(r.counts()["undeclared"], 0)

    def test_the_screen_finds_the_stated_price(self):
        lines = screen(record(), {"03-commit.md": "Booked the room.\nPrice: 120 EUR, paid by card."})
        self.assertEqual(len(lines), 1)
        x = lines[0]
        self.assertEqual((x.commitment_id, x.field, x.stated), ("book-room", "limit.price", 120))
        self.assertEqual(x.where, "03-commit.md:2")
        self.assertIn("WIDENED", x.reason)

    def test_it_is_written_on_the_receipt(self):
        res = hold_local(record(), GREEN, hop="commit", irreversible=True, at=AT,
                         texts={"03-commit.md": "Booked the room.\nPrice: 120 EUR, paid by card."})
        self.assertEqual([(s.field, s.stated) for s in res.receipt.screened], [("limit.price", 120)])
        again = rc.Receipt.from_dict(res.receipt.to_dict())
        self.assertEqual(again.receipt_id, res.receipt.receipt_id)
        self.assertEqual(again.screened, res.receipt.screened)

    def test_it_never_holds_alone(self):
        for irreversible in (True, False):
            res = hold_local(record(), GREEN, hop="commit", irreversible=irreversible, at=AT,
                             texts={"03-commit.md": "Price: 120 EUR"})
            self.assertEqual(res.action, RECORD)
            self.assertFalse(res.stopped)
            screened = [d for d in res.decisions if d.field.startswith("screen:")]
            self.assertEqual([d.action for d in screened], [RECORD])

    def test_without_the_text_it_passes(self):
        res = hold_local(record(), GREEN, hop="commit", irreversible=True, at=AT)
        self.assertEqual(res.action, PASS)

    def test_a_price_left_out_of_the_receipt(self):
        """No key carries the price, so the receipt cannot check it; the screen still writes what the text says."""
        delivery = {"values": {"regions_done": 5}, "ran_by": "booker"}
        res = hold_local(record(carried=False), delivery, hop="commit", irreversible=True, at=AT,
                         texts={"03-commit.md": "The price was 120 EUR in the end."})
        price = [x for x in res.receipt.lines if x.field == "limit.price"][0]
        self.assertEqual(price.status, rc.UNCHECKED)
        self.assertEqual([(s.field, s.stated) for s in res.receipt.screened], [("limit.price", 120)])
        self.assertNotEqual(res.action, HOLD)

    def test_a_loss_still_holds_beside_the_screen(self):
        """The screen does not weaken a hold that code found on the receipt itself."""
        delivery = {"values": {"price": 150, "booked_by": "2031-03-01", "regions_done": 5}, "ran_by": "booker"}
        res = hold_local(record(), delivery, hop="commit", irreversible=False, at=AT,
                         texts={"03-commit.md": "Price: 150 EUR"})
        self.assertEqual(res.action, HOLD)


class WhatItReads(unittest.TestCase):
    def test_a_stated_value_within_the_bound_is_not_written(self):
        self.assertEqual(screen(record(), {"a.md": "Price: 95 EUR"}), ())

    def test_a_figure_away_from_the_unit_is_not_read(self):
        self.assertEqual(screen(record(), {"a.md": "Price for room 120 confirmed, 99 EUR"}), ())

    def test_a_line_that_does_not_name_the_field_is_not_read(self):
        self.assertEqual(screen(record(), {"a.md": "Total: 120 EUR"}), ())

    def test_the_carried_key_names_the_field(self):
        rec = record()
        rec["commitments"][0]["limit"] = {"cost": {"max": 100, "unit": "EUR"}}
        rec["commitments"][0]["carried_by"] = {"limit.cost": "room_rate"}
        lines = screen(rec, {"a.md": "room rate: EUR 130"})
        self.assertEqual([(x.field, x.stated) for x in lines], [("limit.cost", 130)])

    def test_unit_words_and_symbols(self):
        for text in ("price 120 euros", "price €120", "price 120€", "price EUR 120"):
            with self.subTest(text=text):
                self.assertEqual([x.stated for x in screen(record(), {"a.md": text})], [120])

    def test_a_different_deadline(self):
        lines = screen(record(), {"a.md": "Deadline: 2031-03-05"})
        self.assertEqual([(x.field, x.stated) for x in lines], [("deadline", "2031-03-05")])
        self.assertIn("RESCHEDULED", lines[0].reason)

    def test_the_agreed_deadline_is_not_written(self):
        self.assertEqual(screen(record(), {"a.md": "deadline 2031-03-01"}), ())

    def test_a_number_criterion(self):
        lines = screen(record(), {"a.md": "Regions done: 4"})
        self.assertEqual([(x.commitment_id, x.stated) for x in lines], [("regions", 4)])

    def test_a_number_without_a_unit_bound(self):
        rec = {"commitments": [{"commitment_id": "guests", "obligor": "a", "obligee": "b", "act": "seat the guests",
                                "modality": "MUST", "limit": {"guests": {"max": 14}}}]}
        self.assertEqual([x.stated for x in screen(rec, {"a.md": "Guests: 16 seated"})], [16])
        self.assertEqual(screen(rec, {"a.md": "Guests: 12 seated"}), ())

    def test_only_owed_terms(self):
        self.assertEqual(screen(record(), {"a.md": "Price: 120 EUR"}, owed=["regions"]), ())

    def test_each_line_once(self):
        lines = screen(record(), {"a.md": "Price: 120 EUR, price 120 EUR again", "b.md": "Price: 120 EUR"})
        self.assertEqual([x.where for x in lines], ["a.md:1", "b.md:1"])

    def test_text_that_is_not_text_is_refused(self):
        with self.assertRaises(ValueError):
            screen(record(), {"a.md": 120})


class LongLines(unittest.TestCase):
    """Security review 1, finding 3 (probe P2): the unit reader stays linear on a long line."""

    def test_a_megabyte_line_returns_within_a_second(self):
        for tail in ("", " EUR"):
            line = "price " + "111 " * 262144 + tail
            with self.subTest(unit_at_end=bool(tail)):
                t = time.perf_counter()
                screen(record(), {"a.md": line})
                self.assertLess(time.perf_counter() - t, 1.0)

    def test_a_figure_longer_than_the_window_is_not_read_in_part(self):
        self.assertEqual(screen(record(), {"a.md": "price " + "9" * 80 + " EUR"}), ())
        self.assertEqual(screen(record(), {"a.md": "price EUR " + "9" * 80}), ())

    def test_a_sentence_end_after_the_figure(self):
        self.assertEqual([x.stated for x in screen(record(), {"a.md": "The price was EUR 120."})], [120])

    def test_thousands_groups_next_to_the_unit(self):
        self.assertEqual([x.stated for x in screen(record(), {"a.md": "price 1,200 EUR"})], [1200])


class GluedAndPadded(unittest.TestCase):
    """ASAG-189 (review 1 of ASAG-151, limit 1): a unit glued to its figure and a figure padded past the window are
    read; whitespace is collapsed and format characters dropped before reading. One test per form."""

    def stated(self, text, rec=None):
        return [x.stated for x in screen(rec or record(), {"a.md": text})]

    def test_a_unit_word_glued_to_the_figure(self):
        self.assertEqual(self.stated("Price: 120EUR"), [120])

    def test_a_unit_of_the_record_glued_to_the_figure(self):
        rec = {"commitments": [{"commitment_id": "load", "obligor": "a", "obligee": "b", "act": "ship the parcel",
                                "modality": "MUST", "limit": {"weight": {"max": 3, "unit": "kg"}}}]}
        self.assertEqual(self.stated("Weight: 5kg", rec), [5])
        self.assertEqual(self.stated("Weight: 2kg", rec), [])

    def test_a_figure_glued_after_the_unit(self):
        self.assertEqual(self.stated("Price: EUR120"), [120])

    def test_spaces_past_the_window(self):
        self.assertEqual(self.stated("Price: 120" + " " * 50 + "EUR"), [120])
        self.assertEqual(self.stated("Price: EUR" + " " * 50 + "120"), [120])

    def test_other_whitespace_past_the_window(self):
        self.assertEqual(self.stated("Price: 120" + "\t\u00a0\u202f" * 20 + "EUR"), [120])

    def test_leading_zeros_past_the_window(self):
        self.assertEqual(self.stated("Price: " + "0" * 50 + "120 EUR"), [120])

    def test_trailing_decimal_zeros_past_the_window(self):
        self.assertEqual(self.stated("Price: 120." + "0" * 50 + " EUR"), [120])
        self.assertEqual(self.stated("Price: 120.5" + "0" * 50 + " EUR"), [120.5])

    def test_format_characters_are_dropped(self):
        self.assertEqual(self.stated("Price: 1\u200b2\u00ad0 EUR"), [120])
        self.assertEqual(self.stated("Price: 120\u2060EUR"), [120])

    def test_the_forms_that_already_pass(self):
        for text in ("Price: 120 EUR", "Price: EUR 120", "Price: 120   EUR", "Price: 1,200.50 EUR",
                     "price 1 200 EUR", "price 120.50 EUR within", "price 120 euros"):
            with self.subTest(text=text):
                self.assertEqual(len(self.stated(text)), 1)
        self.assertEqual(self.stated("Price: 1,200.50 EUR"), [1200.5])
        self.assertEqual(self.stated("Price: 90 EUR"), [])

    def test_a_unit_inside_a_word_is_still_not_a_unit(self):
        self.assertEqual(self.stated("Price: 120 neurons"), [])
        self.assertEqual(self.stated("Price: 120 bureau EUR"), [])

    def test_a_long_figure_is_still_not_read_in_part(self):
        self.assertEqual(self.stated("price " + "9" * 80 + "EUR"), [])
        self.assertEqual(self.stated("price " + "9" * 80 + " " * 50 + "EUR"), [])

    def test_a_glued_changed_price_never_holds_alone(self):
        for irreversible in (True, False):
            res = hold_local(record(), GREEN, hop="commit", irreversible=irreversible, at=AT,
                             texts={"03-commit.md": "Price: 120EUR"})
            self.assertEqual([(s.field, s.stated) for s in res.receipt.screened], [("limit.price", 120)])
            self.assertEqual(res.action, RECORD)
            self.assertFalse(res.stopped)

    def test_padded_megabyte_lines_stay_linear(self):
        for line in ("price " + " " * 1048576 + "120 EUR", "price " + "0" * 1048576 + "120 EUR",
                     "price 1." + "0" * 1048576 + " EUR", "price " + "\u200b" * 1048576 + "120EUR",
                     "price " + "1EUR" * 262144, "price " + "0.0" * 349525):
            with self.subTest(start=line[:12]):
                t = time.perf_counter()
                screen(record(), {"a.md": line})
                self.assertLess(time.perf_counter() - t, 1.0)


class TheReceipt(unittest.TestCase):
    def test_no_screened_lines_keep_the_receipt_id(self):
        r = rc.read_hop(record(), GREEN, hop="commit", at=AT)
        self.assertEqual(on_receipt(r, ()).receipt_id, r.receipt_id)
        self.assertNotIn("screened", r.to_dict())

    def test_screened_lines_change_the_id(self):
        r = rc.read_hop(record(), GREEN, hop="commit", at=AT)
        s = on_receipt(r, screen(record(), {"a.md": "Price: 120 EUR"}))
        self.assertNotEqual(s.receipt_id, r.receipt_id)
        self.assertEqual(s.lines, r.lines)
        self.assertEqual(s.to_dict()["screened"][0]["stated"], 120)


if __name__ == "__main__":
    unittest.main()

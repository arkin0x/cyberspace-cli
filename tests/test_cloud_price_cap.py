"""A cloud move is bought at the price approved, never more.

The approved quote goes with the submit as max_cost_msats. When HOSAKA answers
409 price_above_approved, or answers with a cost or an invoice above the
approval, nothing is shown or paid at that price: the move is quoted again and
the new price needs a fresh yes, never the budget or --cloud-yes. A HOSAKA
stub stands in for the server, so every answer is chosen here.
"""

import os
import tempfile
import unittest
from unittest import mock

import time

from bolt11_synth import make_invoice
from cyberspace_cli import cloud_move
from cyberspace_cli.cloud_move import (
    CloudDeclined,
    CloudOptions,
    approved_cap_msats,
    over_approved,
    run_cloud_move,
)
from cyberspace_cli.hosaka import CloudPriceAboveApproved, HosakaClient, Limits, Quote

LIMITS = Limits(max_hop_height=25, max_sidestep_height=29, hop_min_msats=1000, deposit_min_msats=1000,
                deposit_max_msats=5_000_000_000, invoice_ttl_seconds=3600, local_compute=False, hop_proof_version=2)


def quote(cost_msats):
    return Quote(action="hop", cost_msats=cost_msats, within_cap=True, cap=25, max_height=10,
                 per_axis_heights={"x": 10, "y": 0, "z": 0}, bases={}, K=7, tier="trivial", est_time="1 s", hint=None)


class Stop(Exception):
    """Raised where the job would be polled: everything this test is about has happened by then."""


class StubHosaka:
    """Answers chosen per test. `quotes` and `answers` are consumed in order; an answer that is an exception is raised."""

    def __init__(self, quotes, answers):
        self.quotes = list(quotes)
        self.answers = list(answers)
        self.submits = []
        self.given = []

    def __call__(self, *_args, **_kwargs):
        return self

    def limits(self):
        return LIMITS

    def quote(self, action, v1, v2):
        return quote(self.quotes.pop(0))

    def submit(self, action, v1, v2, previous_event_id, max_cost_msats=None):
        self.submits.append(max_cost_msats)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        self.given.append(a)
        return a


def job(cost_msats, invoice_msats=None, job_id="job-1", bolt11_msats=None):
    """A submit answer; with an invoice, a readable one (bolt11_synth) for invoice_msats, or for bolt11_msats when it says otherwise."""
    j = {"id": job_id, "poll_token": "tok", "status": "pending", "cost_msats": cost_msats, "result": None, "error": None}
    if invoice_msats is not None:
        now = int(time.time())
        bolt11 = make_invoice(bolt11_msats if bolt11_msats is not None else invoice_msats, now, 3600)
        j.update(payment_required=True, deposit={"deposit_id": "dep-1", "bolt11": bolt11, "amount_msats": invoice_msats,
                                                 "expires_at": now + 3600, "status": "pending"})
    return j


def stub_invoice(stub, n):
    """The bolt11 of the n-th submit answer the stub gave."""
    return stub.given[n]["deposit"]["bolt11"]


def refused(cost_msats, max_cost_msats):
    detail = {"error": "price_above_approved", "cost_msats": cost_msats, "max_cost_msats": max_cost_msats}
    return HosakaClient._error_for(409, {"detail": detail})


class TestPriceCap(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self._home = mock.patch.dict(os.environ, {"CYBERSPACE_HOME": self._td.name})
        self._home.start()
        self.lines = []
        self.asked = []

    def tearDown(self):
        self._home.stop()
        self._td.cleanup()

    def move(self, stub, opts, *, yes=True, tty=True):
        """Run the move against `stub` until it would pay an invoice or poll the job (Stop), or refuse."""
        def confirm(prompt):
            self.asked.append(prompt)
            return yes

        def paid(*_a, **_k):
            raise Stop("invoice shown and waited on")

        def polled(*_a, **_k):
            raise Stop("job polled")

        with mock.patch.object(cloud_move, "HosakaClient", stub), \
                mock.patch.object(cloud_move, "wait_for_settlement", paid), \
                mock.patch.object(cloud_move, "wait_for_job", polled), \
                mock.patch.object(cloud_move.sys.stdin, "isatty", lambda: tty):
            return run_cloud_move(
                privkey_hex="5a" * 32, pubkey_hex="ab" * 32, chain_label="t", opts=opts,
                x1=1000, y1=2000, z1=3000, x2=1000 + (1 << 9), y2=2000, z2=3000, plane2=0,
                previous_event_id="cd" * 32, echo=self.lines.append, confirm=confirm, sleep=lambda _s: None,
            )

    @property
    def output(self):
        return "\n".join(self.lines)

    def test_cap_is_whole_sats_rounded_up(self):
        self.assertEqual(approved_cap_msats(62_000), 62_000)
        self.assertEqual(approved_cap_msats(62_001), 63_000)
        self.assertEqual(approved_cap_msats(0), 0)

    def test_over_approved_reads_cost_and_invoice(self):
        self.assertIsNone(over_approved(job(62_000), 62_000))
        # Within the same whole sat as the quote (62.4 shown as 63) is the price shown; past it is not.
        self.assertIsNone(over_approved(job(62_900), 62_400))
        self.assertEqual(over_approved(job(62_400), 62_000), 62_400)
        self.assertEqual(over_approved(job(63_000), 62_000), 63_000)
        self.assertEqual(over_approved(job(62_000, invoice_msats=70_000), 62_000), 70_000)
        self.assertIsNone(over_approved(job(62_000, invoice_msats=62_000), 62_000))

    def test_409_is_its_own_error_with_the_price(self):
        err = refused(90_000, 62_000)
        self.assertIsInstance(err, CloudPriceAboveApproved)
        self.assertEqual(err.cost_msats, 90_000)
        self.assertIsNone(HosakaClient._error_for(409, {"detail": {"error": "price_above_approved"}}).cost_msats)
        self.assertNotIsInstance(HosakaClient._error_for(409, {"detail": {"error": "idempotency_key_reused"}}), CloudPriceAboveApproved)

    def test_the_approved_price_goes_with_the_submit(self):
        stub = StubHosaka([62_400], [job(62_400)])
        with self.assertRaises(Stop):
            self.move(stub, CloudOptions(mode="auto", auto_max_sats=1000))
        self.assertEqual(stub.submits, [63_000])
        self.assertEqual(self.asked, [])

    def test_an_invoice_above_the_approval_is_never_shown_and_the_new_price_is_asked(self):
        # The budget would let 62 sats through; the second price is asked about though it fits the budget too.
        stub = StubHosaka([62_000, 70_000], [job(62_000, invoice_msats=70_000), job(70_000, invoice_msats=70_000, job_id="job-2")])
        with self.assertRaises(Stop):
            self.move(stub, CloudOptions(mode="auto", auto_max_sats=1000))
        self.assertEqual(stub.submits, [62_000, 70_000])
        self.assertEqual(len(self.asked), 1)
        self.assertIn("Pay 70 sats", self.asked[0])
        self.assertIn("HOSAKA now asks 70 sats for this cloud hop, more than the 62 sats approved.", self.output)
        # Only the invoice at the approved price was ever printed, after the yes.
        shown = stub_invoice(stub, 1)
        self.assertEqual(self.output.count(shown), 2)  # the bolt11 and its lightning: URI, once (the refused one reads the same)
        self.assertLess(self.output.index("HOSAKA now asks"), self.output.index(shown))

    def test_an_invoice_that_asks_more_than_it_says_is_still_refused_by_its_decoded_amount(self):
        # Stated at the approved 62 sats, the invoice itself asks 70: refused before it is shown, nothing paid, never re-asked.
        stub = StubHosaka([62_000], [job(62_000, invoice_msats=62_000, bolt11_msats=70_000)])
        with self.assertRaises(cloud_move.CloudInvoiceRefused):
            self.move(stub, CloudOptions(mode="auto", auto_max_sats=1000))
        self.assertEqual(stub.submits, [62_000])
        self.assertEqual(self.asked, [])
        self.assertNotIn(stub_invoice(stub, 0), self.output)

    def test_an_invoice_is_held_to_the_lower_of_the_job_price_and_the_approval(self):
        # The job costs 50 sats of the 62 approved: an invoice for 60 is within the approval but over the job's price.
        stub = StubHosaka([62_000], [job(50_000, invoice_msats=60_000)])
        with self.assertRaises(cloud_move.CloudInvoiceRefused):
            self.move(stub, CloudOptions(mode="auto", auto_max_sats=1000))
        self.assertNotIn(stub_invoice(stub, 0), self.output)

    def test_a_409_requotes_and_asks_even_with_cloud_yes(self):
        stub = StubHosaka([62_000, 90_000], [refused(90_000, 62_000), job(90_000)])
        with self.assertRaises(Stop):
            self.move(stub, CloudOptions(mode="auto", auto_max_sats=1000, yes=True))
        self.assertEqual(stub.submits, [62_000, 90_000])
        self.assertEqual(len(self.asked), 1)
        self.assertIn("Pay 90 sats", self.asked[0])

    def test_no_to_the_new_price_buys_nothing(self):
        stub = StubHosaka([62_000, 90_000], [refused(90_000, 62_000)])
        with self.assertRaises(CloudDeclined):
            self.move(stub, CloudOptions(mode="auto", auto_max_sats=1000), yes=False)
        self.assertEqual(stub.submits, [62_000])

    def test_without_a_terminal_the_new_price_is_refused_and_said(self):
        stub = StubHosaka([62_000, 90_000], [refused(90_000, 62_000)])
        with self.assertRaises(CloudDeclined) as caught:
            self.move(stub, CloudOptions(mode="auto", auto_max_sats=1000, yes=True), tty=False)
        self.assertIn("HOSAKA now asks 90 sats, more than the 62 sats approved", str(caught.exception))
        self.assertEqual(self.asked, [])

    def test_the_run_limit_still_holds_for_a_new_price(self):
        stub = StubHosaka([62_000, 90_000], [refused(90_000, 62_000)])
        with self.assertRaises(CloudDeclined) as caught:
            self.move(stub, CloudOptions(mode="ask", max_sats=80))
        self.assertIn("--cloud-max-sats 80", str(caught.exception))

    def test_a_price_that_keeps_moving_ends_it(self):
        stub = StubHosaka([62_000, 70_000, 80_000], [refused(70_000, 62_000), refused(80_000, 70_000), refused(90_000, 80_000)])
        with self.assertRaises(CloudDeclined) as caught:
            self.move(stub, CloudOptions(mode="ask"))
        self.assertIn("kept moving", str(caught.exception))
        self.assertEqual(stub.submits, [62_000, 70_000, 80_000])

    def test_taken_from_the_balance_above_the_approval_goes_on_and_is_said(self):
        stub = StubHosaka([62_000], [job(90_000)])
        with self.assertRaises(Stop) as caught:
            self.move(stub, CloudOptions(mode="auto", auto_max_sats=1000))
        self.assertEqual(str(caught.exception), "job polled")
        self.assertIn("HOSAKA charged 90 sats from your balance, more than the 62 sats approved.", self.output)


if __name__ == "__main__":
    unittest.main()

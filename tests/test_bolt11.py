"""BOLT11 amount and expiry decoding, and the refusal rules for HOSAKA invoices.

Vectors are the example invoices published in BOLT #11 (11-payment-encoding.md);
the synthetic ones (bolt11_synth) cover amounts and expiries the spec lacks.
"""

import pytest

from bolt11_synth import make_invoice
from cyberspace_cli.bolt11 import Bolt11Error, InvoiceRefused, check_invoice, decode_bolt11

SPEC_TS = 1496314658  # `pvjluez`

DONATION_ANY_AMOUNT = "lnbc1pvjluezsp5zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygspp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdpl2pkx2ctnv5sxxmmwwd5kgetjypeh2ursdae8g6twvus8g6rfwvs8qun0dfjkxaq9qrsgq357wnc5r2ueh7ck6q93dj32dlqnls087fxdwk8qakdyafkq3yap9us6v52vjjsrvywa6rt52cm9r9zqt8r2t7mlcwspyetp5h2tztugp9lfyql"
COFFEE_2500U_ONE_MINUTE = "lnbc2500u1pvjluezsp5zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygspp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdq5xysxxatsyp3k7enxv4jsxqzpu9qrsgquk0rl77nj30yxdy8j9vdx85fkpmdla2087ne0xh8nhedh8w27kyke0lp53ut353s06fv3qfegext0eh0ymjpf39tuven09sam30g4vgpfna3rh"
LIST_20M_HASHED = "lnbc20m1pvjluezsp5zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygspp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqhp58yjmdan79s6qqdhdzgynm4zwqd5d7xmw5fk98klysy043l2ahrqs9qrsgq7ea976txfraylvgzuxs8kgcw23ezlrszfnh8r6qtfpr6cxga50aj6txm9rxrydzd06dfeawfk6swupvz4erwnyutnjq7x39ymw6j38gp7ynn44"
TESTNET_20M = "lntb20m1pvjluezsp5zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygshp58yjmdan79s6qqdhdzgynm4zwqd5d7xmw5fk98klysy043l2ahrqspp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqfpp3x9et2e20v6pu37c5d9vax37wxq72un989qrsgqdj545axuxtnfemtpwkc45hx9d2ft7x04mt8q7y6t0k2dge9e7h8kpy9p34ytyslj3yu569aalz2xdk8xkd7ltxqld94u8h2esmsmacgpghe9k8"
PICO_ONE_WEEK = "lnbc9678785340p1pwmna7lpp5gc3xfm08u9qy06djf8dfflhugl6p7lgza6dsjxq454gxhj9t7a0sd8dgfkx7cmtwd68yetpd5s9xar0wfjn5gpc8qhrsdfq24f5ggrxdaezqsnvda3kkum5wfjkzmfqf3jkgem9wgsyuctwdus9xgrcyqcjcgpzgfskx6eqf9hzqnteypzxz7fzypfhg6trddjhygrcyqezcgpzfysywmm5ypxxjemgw3hxjmn8yptk7untd9hxwg3q2d6xjcmtv4ezq7pqxgsxzmnyyqcjqmt0wfjjq6t5v4khxsp5zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygsxqyjw5qcqp2rzjq0gxwkzc8w6323m55m4jyxcjwmy7stt9hwkwe2qxmy8zpsgg7jcuwz87fcqqeuqqqyqqqqlgqqqqn3qq9q9qrsgqrvgkpnmps664wgkp43l22qsgdw4ve24aca4nymnxddlnp8vh9v2sdxlu5ywdxefsfvm0fq3sesf08uf6q9a2ke0hc9j6z6wlxg5z5kqpu2v9wz"
COFFEE_25M_UPPER = "LNBC25M1PVJLUEZPP5QQQSYQCYQ5RQWZQFQQQSYQCYQ5RQWZQFQQQSYQCYQ5RQWZQFQYPQDQ5VDHKVEN9V5SXYETPDEESSP5ZYG3ZYG3ZYG3ZYG3ZYG3ZYG3ZYG3ZYG3ZYG3ZYG3ZYG3ZYG3ZYGS9Q5SQQQQQQQQQQQQQQQQSGQ2A25DXL5HRNTDTN6ZVYDT7D66HYZSYHQS4WDYNAVYS42XGL6SGX9C4G7ME86A27T07MDTFRY458RTJR0V92CNMSWPSJSCGT2VCSE3SGPZ3UAPA"

BAD_CHECKSUM = "lnbc2500u1pvjluezpp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdpquwpc4curk03c9wlrswe78q4eyqc7d8d0xqzpuyk0sg5g70me25alkluzd2x62aysf2pyy8edtjeevuv4p2d5p76r4zkmneet7uvyakky2zr4cusd45tftc9c5fh0nnqpnl2jfll544esqchsrnt"
NO_SEPARATOR = "pvjluezpp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdpquwpc4curk03c9wlrswe78q4eyqc7d8d0xqzpuyk0sg5g70me25alkluzd2x62aysf2pyy8edtjeevuv4p2d5p76r4zkmneet7uvyakky2zr4cusd45tftc9c5fh0nnqpnl2jfll544esqchsrny"
MIXED_CASE = "LNBC2500u1pvjluezpp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdpquwpc4curk03c9wlrswe78q4eyqc7d8d0xqzpuyk0sg5g70me25alkluzd2x62aysf2pyy8edtjeevuv4p2d5p76r4zkmneet7uvyakky2zr4cusd45tftc9c5fh0nnqpnl2jfll544esqchsrny"
TOO_SHORT = "lnbc1pvjluezpp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdpl2pkx2ctnv5sxxmmwwd5kgetjypeh2ursdae8g6na6hlh"
INVALID_MULTIPLIER = "lnbc2500x1pvjluezpp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdq5xysxxatsyp3k7enxv4jsxqzpusp5zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygs9qrsgqrrzc4cvfue4zp3hggxp47ag7xnrlr8vgcmkjxk3j5jqethnumgkpqp23z9jclu3v0a7e0aruz366e9wqdykw6dxhdzcjjhldxq0w6wgqcnu43j"
SUB_MSAT = "lnbc2500000001p1pvjluezpp5qqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqqqsyqcyq5rqwzqfqypqdq5xysxxatsyp3k7enxv4jsxqzpusp5zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zyg3zygs9qrsgq0lzc236j96a95uv0m3umg28gclm5lqxtqqwk32uuk4k6673k6n5kfvx3d2h8s295fad45fdhmusm8sjudfhlf6dcsxmfvkeywmjdkxcp99202x"


@pytest.mark.parametrize(
    "invoice, currency, msats, timestamp, expiry",
    [
        (DONATION_ANY_AMOUNT, "bc", None, SPEC_TS, 3600),            # no amount, default expiry
        (COFFEE_2500U_ONE_MINUTE, "bc", 250_000_000, SPEC_TS, 60),   # 2500u = 250,000 sat, x = 60
        (LIST_20M_HASHED, "bc", 2_000_000_000, SPEC_TS, 3600),       # 20m = 2,000,000 sat
        (TESTNET_20M, "tb", 2_000_000_000, SPEC_TS, 3600),
        (PICO_ONE_WEEK, "bc", 967_878_534, 1572468703, 604800),      # pico amount, one week
        (COFFEE_25M_UPPER, "bc", 2_500_000_000, SPEC_TS, 3600),      # upper case is valid bech32
        ("lightning:" + COFFEE_2500U_ONE_MINUTE, "bc", 250_000_000, SPEC_TS, 60),
    ],
)
def test_spec_vectors_decode(invoice, currency, msats, timestamp, expiry):
    inv = decode_bolt11(invoice)
    assert (inv.currency, inv.amount_msats, inv.timestamp, inv.expiry) == (currency, msats, timestamp, expiry)
    assert inv.expires_at == timestamp + expiry


@pytest.mark.parametrize(
    "invoice",
    [BAD_CHECKSUM, NO_SEPARATOR, MIXED_CASE, TOO_SHORT, INVALID_MULTIPLIER, SUB_MSAT, "", "lnbc", "not an invoice"],
)
def test_spec_invalid_vectors_fail(invoice):
    with pytest.raises(Bolt11Error):
        decode_bolt11(invoice)


def test_unknown_currency_and_non_lightning_prefix_fail():
    with pytest.raises(Bolt11Error):
        decode_bolt11(make_invoice(1000, SPEC_TS, prefix="lnxy"))
    with pytest.raises(Bolt11Error):
        decode_bolt11(make_invoice(1000, SPEC_TS, prefix="bc"))


def test_leading_zero_amount_fails():
    with pytest.raises(Bolt11Error):
        decode_bolt11(make_invoice(None, SPEC_TS, prefix="lnbc0") )


@pytest.mark.parametrize("msats", [1000, 21_000, 1_234_567, 999, 1, 2_000_000_000, 100_000_000_000])
def test_synthetic_amounts_round_trip(msats):
    inv = decode_bolt11(make_invoice(msats, 1_800_000_000, expiry=900))
    assert inv.amount_msats == msats
    assert inv.timestamp == 1_800_000_000
    assert inv.expiry == 900


def test_regtest_and_signet_prefixes():
    assert decode_bolt11(make_invoice(5000, SPEC_TS, prefix="lnbcrt")).currency == "bcrt"
    assert decode_bolt11(make_invoice(5000, SPEC_TS, prefix="lntbs")).currency == "tbs"


# -- refusal rules -----------------------------------------------------------

NOW = 1_800_000_000


def test_accepts_invoice_within_approved_and_stated():
    inv = check_invoice(make_invoice(21_000, NOW - 10, 600), 21_000, stated_msats=21_000, now=NOW)
    assert inv.amount_msats == 21_000


def test_accepts_invoice_below_approved():
    assert check_invoice(make_invoice(20_000, NOW, 600), 21_000, now=NOW).amount_msats == 20_000


def test_refuses_amountless_invoice():
    with pytest.raises(InvoiceRefused) as e:
        check_invoice(make_invoice(None, NOW, 600), 21_000, now=NOW)
    assert e.value.reason == "no_amount"
    with pytest.raises(InvoiceRefused) as e:
        check_invoice(DONATION_ANY_AMOUNT, 10**12, now=SPEC_TS)
    assert e.value.reason == "no_amount"


def test_refuses_invoice_above_approved():
    # The server says 21 sats; the invoice asks for 210,000.
    with pytest.raises(InvoiceRefused) as e:
        check_invoice(make_invoice(210_000_000, NOW, 600), 21_000, stated_msats=21_000, now=NOW)
    assert e.value.reason == "over_approved"
    with pytest.raises(InvoiceRefused) as e:
        check_invoice(make_invoice(21_001, NOW, 600), 21_000, now=NOW)
    assert e.value.reason == "over_approved"


def test_refuses_invoice_above_what_the_server_stated():
    with pytest.raises(InvoiceRefused) as e:
        check_invoice(make_invoice(20_000, NOW, 600), 50_000, stated_msats=10_000, now=NOW)
    assert e.value.reason == "over_stated"


def test_refuses_expired_invoice():
    with pytest.raises(InvoiceRefused) as e:
        check_invoice(make_invoice(21_000, NOW - 601, 600), 21_000, now=NOW)
    assert e.value.reason == "expired"
    # Default expiry (no x field) is one hour.
    check_invoice(make_invoice(21_000, NOW - 3599), 21_000, now=NOW)
    with pytest.raises(InvoiceRefused):
        check_invoice(make_invoice(21_000, NOW - 3600), 21_000, now=NOW)
    # The spec vector expired years ago.
    with pytest.raises(InvoiceRefused) as e:
        check_invoice(COFFEE_2500U_ONE_MINUTE, 250_000_000)
    assert e.value.reason == "expired"


def test_refuses_garbage():
    for bad in ("lnbc-fake-1", BAD_CHECKSUM, ""):
        with pytest.raises(InvoiceRefused) as e:
            check_invoice(bad, 21_000, now=NOW)
        assert e.value.reason == "unreadable"

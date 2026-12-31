"""Read the amount and expiry of a BOLT11 Lightning invoice, locally.

HOSAKA answers a short balance with an invoice and, beside it, the amount it
says the invoice is for. The server's JSON is not evidence of what the
invoice asks: only the invoice itself is. This module decodes the parts the
CLI must check before it shows an invoice (amount, creation time, expiry) so
that an invoice for more than was quoted, for no fixed amount, or already
expired is refused instead of shown.

Standard library only (BOLT11 over BIP-0173 bech32, without the 90 character
limit). It verifies the bech32 checksum but not the node's signature: a
wallet checks the signature anyway, and a signature only says which node
issued the invoice, not that the amount is what was quoted.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_CHAR_INDEX = {c: i for i, c in enumerate(CHARSET)}

# Bitcoin currency prefixes (BOLT11 "Human-Readable Part"): mainnet, testnet,
# signet, regtest, simnet. Longest first so "bcrt" is not read as "bc".
CURRENCIES = ("bcrt", "tbs", "bc", "tb", "sb")

# One whole bitcoin in millisatoshis, and the multipliers as divisors of it.
_MSATS_PER_BTC = 100_000_000_000
_DIVISORS = {"m": 1_000, "u": 1_000_000, "n": 1_000_000_000, "p": 1_000_000_000_000}

DEFAULT_EXPIRY_SECONDS = 3600  # BOLT11: when the invoice has no `x` field
_TIMESTAMP_WORDS = 7           # 35 bits
_SIGNATURE_WORDS = 104         # 520 bits: 64-byte signature + recovery id
_TAG_EXPIRY = 6                # `x`


class Bolt11Error(ValueError):
    """The string is not a well-formed BOLT11 invoice."""


@dataclass(frozen=True)
class Bolt11Invoice:
    currency: str
    amount_msats: Optional[int]  # None: the invoice names no amount
    timestamp: int               # seconds since 1970, when it was created
    expiry: int                  # seconds after `timestamp` that it stays payable

    @property
    def expires_at(self) -> int:
        return self.timestamp + self.expiry

    def is_expired(self, now: Optional[float] = None) -> bool:
        return (time.time() if now is None else now) >= self.expires_at


def _polymod(values: List[int]) -> int:
    gen = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    chk = 1
    for v in values:
        top = chk >> 25
        chk = (chk & 0x1FFFFFF) << 5 ^ v
        for i in range(5):
            if (top >> i) & 1:
                chk ^= gen[i]
    return chk


def _hrp_expand(hrp: str) -> List[int]:
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def bech32_decode(s: str) -> Tuple[str, List[int]]:
    """BIP-0173 bech32 without the length limit: (hrp, data words without checksum)."""
    if not isinstance(s, str) or not s:
        raise Bolt11Error("not a string")
    if any(ord(c) < 33 or ord(c) > 126 for c in s):
        raise Bolt11Error("characters outside the bech32 range")
    if s.lower() != s and s.upper() != s:
        raise Bolt11Error("mixed case")
    s = s.lower()
    pos = s.rfind("1")
    if pos < 1 or pos + 7 > len(s):
        raise Bolt11Error("no bech32 separator, or nothing after it")
    hrp, rest = s[:pos], s[pos + 1:]
    try:
        data = [_CHAR_INDEX[c] for c in rest]
    except KeyError:
        raise Bolt11Error("characters outside the bech32 alphabet") from None
    if _polymod(_hrp_expand(hrp) + data) != 1:
        raise Bolt11Error("bad bech32 checksum")
    return hrp, data[:-6]


def _parse_amount(text: str) -> Optional[int]:
    """The amount part of the human-readable part, in millisatoshis."""
    if text == "":
        return None
    mult = text[-1] if text[-1] in _DIVISORS else ""
    digits = text[:-1] if mult else text
    if not digits or not digits.isdigit() or not digits.isascii():
        raise Bolt11Error(f"bad amount {text!r}")
    if digits[0] == "0":
        raise Bolt11Error(f"amount {text!r} has a leading zero")
    value = int(digits)
    if not mult:
        return value * _MSATS_PER_BTC
    num = value * _MSATS_PER_BTC
    div = _DIVISORS[mult]
    if num % div:
        # Only `p` can land below a millisatoshi; BOLT11 says fail.
        raise Bolt11Error(f"amount {text!r} is not a whole number of millisatoshis")
    return num // div


def _words_to_int(words: List[int]) -> int:
    n = 0
    for w in words:
        n = (n << 5) | w
    return n


def decode_bolt11(invoice: str) -> Bolt11Invoice:
    """Decode currency, amount, timestamp and expiry. Raises Bolt11Error."""
    s = invoice.strip()
    if s.lower().startswith("lightning:"):
        s = s[len("lightning:"):]
    hrp, data = bech32_decode(s)
    if not hrp.startswith("ln"):
        raise Bolt11Error("not a Lightning invoice (prefix is not ln)")
    tail = hrp[2:]
    currency = next((c for c in CURRENCIES if tail.startswith(c)), None)
    if currency is None:
        raise Bolt11Error(f"unknown currency prefix in {hrp!r}")
    amount_msats = _parse_amount(tail[len(currency):])
    if len(data) < _TIMESTAMP_WORDS + _SIGNATURE_WORDS:
        raise Bolt11Error("too short to hold a timestamp and a signature")
    timestamp = _words_to_int(data[:_TIMESTAMP_WORDS])
    fields = data[_TIMESTAMP_WORDS:-_SIGNATURE_WORDS]
    expiry = DEFAULT_EXPIRY_SECONDS
    i = 0
    while i < len(fields):
        if i + 3 > len(fields):
            raise Bolt11Error("truncated tagged field")
        tag = fields[i]
        length = fields[i + 1] * 32 + fields[i + 2]
        body = fields[i + 3:i + 3 + length]
        if len(body) != length:
            raise Bolt11Error("tagged field runs past the signature")
        if tag == _TAG_EXPIRY:
            expiry = _words_to_int(body)
        i += 3 + length
    return Bolt11Invoice(currency=currency, amount_msats=amount_msats, timestamp=timestamp, expiry=expiry)


class InvoiceRefused(Exception):
    """An invoice that must not be shown or paid, and why. `reason` is one of
    unreadable, no_amount, over_approved, over_stated, expired."""

    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.reason = reason


def whole_sats_msats(amount_msats: int) -> int:
    """Round up to a whole satoshi: what a Lightning node can invoice for."""
    return -(-int(amount_msats) // 1000) * 1000


def check_invoice(
    invoice: str,
    max_msats: int,
    *,
    stated_msats: Optional[int] = None,
    now: Optional[float] = None,
) -> Bolt11Invoice:
    """Decode `invoice` and refuse it unless it is safe to show.

    Refused when it is not a valid invoice, names no amount, asks for more
    than `max_msats` (the approved amount), asks for more than the server
    said it does (`stated_msats`, when given), or has expired.
    """
    try:
        inv = decode_bolt11(invoice)
    except Bolt11Error as e:
        raise InvoiceRefused(f"the invoice could not be read ({e})", "unreadable") from None
    if inv.amount_msats is None:
        raise InvoiceRefused("the invoice names no amount, so a wallet could be asked for anything", "no_amount")
    if inv.amount_msats > int(max_msats):
        raise InvoiceRefused(
            f"the invoice asks for {inv.amount_msats} msats, more than the approved {int(max_msats)} msats",
            "over_approved",
        )
    if stated_msats is not None and inv.amount_msats > int(stated_msats):
        raise InvoiceRefused(
            f"the invoice asks for {inv.amount_msats} msats, more than the {int(stated_msats)} msats the server stated",
            "over_stated",
        )
    if inv.is_expired(now):
        raise InvoiceRefused("the invoice has already expired", "expired")
    return inv

"""Synthetic BOLT11 invoices for tests: a valid bech32 checksum, a zero
payment hash and a zero signature. Good for checking the client's amount and
expiry checks; no wallet would pay one (the signature is not real)."""

from __future__ import annotations

from typing import List, Optional

from cyberspace_cli.bolt11 import CHARSET, _hrp_expand, _polymod


def _int_words(n: int, width: Optional[int] = None) -> List[int]:
    words = []
    while n:
        words.append(n & 31)
        n >>= 5
    words = list(reversed(words)) or [0]
    if width is not None:
        words = [0] * (width - len(words)) + words
    return words


def amount_text(msats: Optional[int]) -> str:
    if msats is None:
        return ""
    for mult, per_unit in (("m", 100_000_000), ("u", 100_000), ("n", 100)):
        if msats % per_unit == 0:
            return f"{msats // per_unit}{mult}"
    return f"{msats * 10}p"


def make_invoice(msats: Optional[int], timestamp: int, expiry: Optional[int] = None, prefix: str = "lnbc") -> str:
    hrp = prefix + amount_text(msats)
    data = _int_words(timestamp, 7)
    data += [1, 1, 20] + [0] * 52  # p: payment hash, 52 words
    if expiry is not None:
        ew = _int_words(expiry)
        data += [6, len(ew) // 32, len(ew) % 32] + ew
    data += [0] * 104  # signature
    poly = _polymod(_hrp_expand(hrp) + data + [0] * 6) ^ 1
    checksum = [(poly >> 5 * (5 - i)) & 31 for i in range(6)]
    return hrp + "1" + "".join(CHARSET[d] for d in data + checksum)

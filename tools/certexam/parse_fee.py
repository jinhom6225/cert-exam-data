"""getFeeList -> the written and practical (or interview) fee of one item."""

import re
from dataclasses import dataclass
from typing import Dict, Iterable, Mapping, Optional

from .textutil import clean_text

# `1차 : 19400, 2차 : 22600` until 2026-12-29, `필기: 19400, 실기: 22600`
# (기술사: `면접`) since 2026-12-30 (plan A19).
_FEE = re.compile(r"(?:1차|필기)\s*:\s*(\d{1,7})\s*,\s*(?:2차|실기|면접)\s*:\s*(\d{1,7})")
_FEE_KIND = "응시수수료"


@dataclass(frozen=True)
class FeeAnswer:
    """`unparsed`: a fee row came but its wording is not one we know."""

    fee: Optional[Dict[str, int]]
    unparsed: bool = False


def parse_fee(rows: Iterable[Mapping[str, str]]) -> FeeAnswer:
    """Read the first fee row; an unknown wording is reported, not guessed."""
    for row in rows:
        if clean_text(row.get("infogb")) not in (_FEE_KIND, None):
            continue
        match = _FEE.fullmatch(clean_text(row.get("contents")) or "")
        if match:
            return FeeAnswer({"written": int(match.group(1)), "practical": int(match.group(2))})
        return FeeAnswer(None, unparsed=True)
    return FeeAnswer(None)

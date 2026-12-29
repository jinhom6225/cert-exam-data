"""Regular rounds copied from the official yearly notice (plan A18).

The q-net APIs may stop listing, or not yet list, next year's rounds while
registration is about to open. `official_rounds.json` holds the notice's
grade-level dates; they fill only the (group, year, seq) keys the sources
lack, so a source round always wins."""

import json
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Tuple

from .grades import GROUP_LABEL
from .parse_grade import GroupRounds, grade_label
from .rounds import BASIS_GRADE, Round, RoundKey
from .validate import round_ok

DEFAULT_PATH = Path(__file__).resolve().parent / "official_rounds.json"
WARNING = "warning: official_rounds.json unusable, skipped"


def _round_from_entry(entry: Mapping[str, object]) -> Tuple[str, Round]:
    group, year, seq = str(entry["group"]), entry["year"], entry["seq"]
    if group not in GROUP_LABEL or not isinstance(year, int) or not isinstance(seq, int):
        raise ValueError("group, year or seq")
    round_: Round = {
        "year": year,
        "seq": seq,
        "label": grade_label(group, year, seq),
        "basis": BASIS_GRADE,
        "written": entry["written"],
        "docSubmit": entry["docSubmit"],
        "practical": entry["practical"],
    }
    if not round_ok(round_):
        raise ValueError("dates")
    return group, round_


def _parse(document: Mapping[str, object]) -> GroupRounds:
    entries: List[Mapping[str, object]] = document["rounds"]  # type: ignore[assignment]
    parsed: Dict[str, Dict[RoundKey, Round]] = {}
    for entry in entries:
        group, round_ = _round_from_entry(entry)
        key = (int(round_["year"]), int(round_["seq"]))  # type: ignore[call-overload]
        rounds = parsed.setdefault(group, {})
        if key in rounds:
            raise ValueError("duplicate round")
        rounds[key] = round_
    return parsed


def load_official_rounds(path: Path, log: Callable[[str], None]) -> GroupRounds:
    """All rounds of the file, or none with one warning: a half-right file
    must not publish wrong dates, and must not stop the daily collection."""
    try:
        return _parse(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError):
        log(WARNING)
        return {}


def fill_missing_rounds(
    grade_rounds: GroupRounds, official: GroupRounds, kst_year: int
) -> Tuple[GroupRounds, int]:
    """(grade rounds plus the official ones they lack, how many were added).
    Only this KST year and the next are filled, like the yearly API calls."""
    missing = {
        group: {
            key: round_
            for key, round_ in rounds.items()
            if key[0] in (kst_year, kst_year + 1) and key not in grade_rounds.get(group, {})
        }
        for group, rounds in official.items()
    }
    filled = {
        group: {**missing.get(group, {}), **grade_rounds.get(group, {})}
        for group in sorted(set(grade_rounds) | set(official))
    }
    return filled, sum(len(rounds) for rounds in missing.values())

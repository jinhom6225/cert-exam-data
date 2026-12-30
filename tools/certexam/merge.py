"""Merge today's results with the previous exams.json (plan D24 ①, A2)."""

from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple

from .grades import group_of
from .parse_grade import GroupRounds
from .parse_item import ItemSchedule
from .parse_lists import JmEntry
from .rounds import BASIS_ITEM, Round, RoundKey, has_any_date, sort_rounds

Item = Dict[str, object]

CRAFTSMAN = "기능사"
PHASES = ("written", "docSubmit", "practical")


@dataclass(frozen=True)
class MergeInputs:
    universe: Sequence[JmEntry]
    grade_rounds: GroupRounds
    item_schedules: Mapping[str, ItemSchedule] = field(default_factory=dict)
    fees: Mapping[str, Optional[Dict[str, int]]] = field(default_factory=dict)
    previous_items: Mapping[str, Item] = field(default_factory=dict)
    always_names: FrozenSet[str] = frozenset()
    qual_verdicts: Mapping[str, Optional[bool]] = field(default_factory=dict)


def _with_grade_dates(
    round_: Round, group_rounds: Mapping[RoundKey, Round]
) -> Optional[Round]:
    """A dated item round stays as is. A dateless one (plan A16) takes the
    phases of the same-key grade round as a new item-basis round with its
    own label; with no dated grade round of that key it is left out (None).

    So `basis: item` here means "the item's own answer lists this round";
    the dates may be the grade-level ones until getJMList carries dates."""
    if has_any_date(round_):
        return round_
    grade_round = group_rounds.get((int(round_["year"]), int(round_["seq"])))
    if grade_round is None or not has_any_date(grade_round):
        return None
    phases = {name: grade_round.get(name) for name in PHASES}
    return {**round_, **phases, "basis": BASIS_ITEM}


def _todays_rounds(schedule: ItemSchedule, group_rounds: Mapping[RoundKey, Round]) -> List[Round]:
    """Today's getJMList rounds, dateless ones filled from the grade list or
    left out (plan A16)."""
    filled = (_with_grade_dates(r, group_rounds) for r in schedule.rounds)
    return [r for r in filled if r is not None]


def _item_rounds(
    schedule: Optional[ItemSchedule],
    previous: Optional[Item],
    group_rounds: Mapping[RoundKey, Round],
) -> Tuple[List[Round], Set[int]]:
    """Today's getJMList rounds, else the item-basis rounds kept from the
    previous file. Also returns the years those item rows speak for: grade
    rounds of those years are not mixed in. Today's dateless rounds borrow
    the same-key grade dates (`_with_grade_dates`).

    An empty getJMList answer (no rows at all) does not replace accumulated
    item rounds; only with no previous item data does the item fall back to
    grade rounds."""
    if schedule is not None and (schedule.rounds or schedule.years):
        return _todays_rounds(schedule, group_rounds), set(schedule.years)
    kept = [
        r
        for r in (previous or {}).get("rounds", []) or []
        if isinstance(r, dict) and r.get("basis") == BASIS_ITEM
    ]
    return kept, {int(r["year"]) for r in kept}


def _regular_only(
    entry: JmEntry,
    schedule: Optional[ItemSchedule],
    previous: Optional[Item],
    inputs: MergeInputs,
) -> Optional[bool]:
    """기능사 (plan A17): today's qualExamSchd verdict > today's getJMList >
    previous true/false > 15088943 name hint > None (unknown). An item whose
    qualExamSchd call failed or was skipped today (not in qual_verdicts)
    keeps its previous true/false before getJMList is asked: getJMList runs
    once a week and would flip items held both ways for a day.

    상시 검정 exists only for 기능사, so every other grade uses getJMList >
    previous true/false > True."""
    jm_cd = str(entry["jmCd"])
    listed = schedule.regular_only if schedule is not None else None
    previous_value = (previous or {}).get("regularOnly")
    kept = previous_value if isinstance(previous_value, bool) else None
    if str(entry["grade"]) != CRAFTSMAN:
        return _first_known(listed, kept, True)
    hint = False if str(entry["name"]) in inputs.always_names else None
    if jm_cd not in inputs.qual_verdicts:
        return _first_known(kept, listed, hint)
    return _first_known(inputs.qual_verdicts[jm_cd], listed, kept, hint)


def _first_known(*values: Optional[bool]) -> Optional[bool]:
    return next((value for value in values if value is not None), None)


def _grade_rounds_for(
    grade: str, regular_only: Optional[bool], covered: Set[int], grade_rounds: GroupRounds
) -> Dict[RoundKey, Round]:
    """Grade-level rounds fill only years without item data. 상시 items
    (regularOnly False) take no grade rounds: those are regular-round dates."""
    group = group_of(grade)
    if group is None or regular_only is False:
        return {}
    return {key: r for key, r in grade_rounds.get(group, {}).items() if key[0] not in covered}


def merge_item(entry: JmEntry, inputs: MergeInputs) -> Item:
    jm_cd = str(entry["jmCd"])
    name = str(entry["name"])
    grade = str(entry["grade"])
    schedule = inputs.item_schedules.get(jm_cd)
    previous = inputs.previous_items.get(jm_cd)
    group = group_of(grade)
    group_rounds = inputs.grade_rounds.get(group, {}) if group else {}
    item_rounds, covered = _item_rounds(schedule, previous, group_rounds)
    regular_only = _regular_only(entry, schedule, previous, inputs)
    merged = _grade_rounds_for(grade, regular_only, covered, inputs.grade_rounds)
    merged.update({(int(r["year"]), int(r["seq"])): r for r in item_rounds})
    # Only a fee read today replaces the previous one (plan A19): an empty or
    # reworded answer must not wipe it.
    fee = inputs.fees.get(jm_cd) or (previous or {}).get("fee")
    return {
        "jmCd": jm_cd,
        "name": name,
        "grade": grade,
        "field": entry.get("field"),
        "subField": entry.get("subField"),
        "fee": fee,
        "regularOnly": regular_only,
        "rounds": sort_rounds(merged.values()),
    }


def merge_items(inputs: MergeInputs) -> List[Item]:
    ordered = sorted(inputs.universe, key=lambda e: str(e["jmCd"]))
    return [merge_item(entry, inputs) for entry in ordered]


def universe_from_previous(previous: Optional[Mapping[str, object]]) -> List[JmEntry]:
    items = (previous or {}).get("items") or []
    return [
        {key: item.get(key) for key in ("jmCd", "name", "grade", "field", "subField")}
        for item in items
        if isinstance(item, dict)
    ]

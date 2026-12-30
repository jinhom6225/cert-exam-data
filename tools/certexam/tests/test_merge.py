import copy
import unittest

from tools.certexam.grades import GROUP_C, GROUP_E, GROUP_PE
from tools.certexam.merge import MergeInputs, merge_items, universe_from_previous
from tools.certexam.parse_grade import parse_grade_list
from tools.certexam.parse_item import ItemSchedule, parse_item_schedule
from tools.certexam.tests.support import rows
from tools.certexam.validate import check_item

ENGINEER = {"jmCd": "1320", "name": "정보처리기사", "grade": "기사", "field": "정보통신", "subField": "정보기술"}
GAS_PE = {"jmCd": "0752", "name": "가스기술사", "grade": "기술사", "field": "안전관리", "subField": "안전관리"}
COOK = {"jmCd": "7910", "name": "한식조리기능사", "grade": "기능사", "field": "음식서비스", "subField": "조리"}
ELEC = {"jmCd": "7780", "name": "전기기능사", "grade": "기능사", "field": "전기.전자", "subField": "전기"}


def grade_round(year, seq, reg="2027-01-12"):
    return {
        "year": year, "seq": seq, "label": f"{year}년 정기 기사 {seq}회", "basis": "grade",
        "written": {"regStart": reg, "regEnd": None, "examStart": None, "examEnd": None, "pass": None},
        "docSubmit": None, "practical": None,
    }


def item_round(year, seq, reg="2027-01-13"):
    return {**grade_round(year, seq, reg), "basis": "item", "label": f"{year}년 정기 기사 {seq}회"}


def keys(item):
    return [(r["year"], r["seq"], r["basis"]) for r in item["rounds"]]


def only(items, jm_cd):
    return next(item for item in items if item["jmCd"] == jm_cd)


class MergeTest(unittest.TestCase):
    def setUp(self):
        self.grades = {
            GROUP_E: parse_grade_list(GROUP_E, rows("ntq_getEList.xml")),
            GROUP_PE: parse_grade_list(GROUP_PE, rows("ntq_getPEList.xml")),
            GROUP_C: parse_grade_list(GROUP_C, rows("ntq_getCList.xml")),
        }
        self.grades[GROUP_E][(2027, 1)] = grade_round(2027, 1)

    def test_item_beats_grade_on_same_key_and_next_year_grade_stays(self):
        schedule = parse_item_schedule(rows("ntq_getJMList_1320.xml"))
        item = only(merge_items(MergeInputs([ENGINEER], self.grades, item_schedules={"1320": schedule})), "1320")
        self.assertEqual(keys(item), [(2026, 1, "item"), (2026, 2, "item"), (2026, 3, "item"), (2027, 1, "grade")])
        # getJMList says 06-12 for the final result; the grade list says 06-05.
        self.assertEqual(item["rounds"][0]["practical"]["passStart"], "2026-06-12")
        self.assertIs(item["regularOnly"], True)

    def test_grade_rounds_do_not_leak_into_years_the_item_covers(self):
        schedule = parse_item_schedule(rows("ntq_getJMList_0752.xml"))
        item = only(merge_items(MergeInputs([GAS_PE], self.grades, item_schedules={"0752": schedule})), "0752")
        self.assertEqual(keys(item), [(2026, 138, "item")])

    def test_item_without_item_data_gets_grade_rounds(self):
        item = only(merge_items(MergeInputs([GAS_PE], self.grades)), "0752")
        self.assertEqual([k[1] for k in keys(item)], [138, 139, 140])
        self.assertTrue(all(k[2] == "grade" for k in keys(item)))
        self.assertIs(item["regularOnly"], True)

    def test_january_switch_to_item_changes_basis(self):
        previous = {"1320": {"jmCd": "1320", "rounds": [grade_round(2027, 1)], "regularOnly": True}}
        schedule = ItemSchedule((item_round(2027, 1),), True, frozenset({2027}))
        item = only(
            merge_items(MergeInputs([ENGINEER], self.grades, item_schedules={"1320": schedule}, previous_items=previous)),
            "1320",
        )
        self.assertIn((2027, 1, "item"), keys(item))
        self.assertNotIn((2027, 1, "grade"), keys(item))
        self.assertEqual(item["rounds"][-1]["written"]["regStart"], "2027-01-13")

    def test_items_not_fetched_today_keep_previous_item_rounds_and_fee(self):
        previous = {
            "1320": {
                "jmCd": "1320", "fee": {"written": 1, "practical": 2}, "regularOnly": True,
                "rounds": [item_round(2026, 1, "2026-01-12"), grade_round(2026, 9)],
            }
        }
        item = only(merge_items(MergeInputs([ENGINEER], self.grades, previous_items=previous)), "1320")
        self.assertEqual(keys(item), [(2026, 1, "item"), (2027, 1, "grade")])
        self.assertEqual(item["fee"], {"written": 1, "practical": 2})
        self.assertIs(item["regularOnly"], True)

    def test_only_a_fee_read_today_replaces_the_previous_one(self):
        old, new = {"written": 1, "practical": 2}, {"written": 3, "practical": 4}
        previous = {"1320": {"jmCd": "1320", "fee": old, "rounds": []}}
        for fees, before, expected in (
            ({"1320": None}, previous, old),
            ({"1320": new}, previous, new),
            ({"1320": None}, {}, None),
            ({"1320": new}, {}, new),
        ):
            merged = merge_items(MergeInputs([ENGINEER], self.grades, fees=fees, previous_items=before))
            self.assertEqual(only(merged, "1320")["fee"], expected)

    def test_always_item_gets_no_regular_grade_rounds(self):
        item = only(merge_items(MergeInputs([COOK], self.grades, always_names=frozenset({"한식조리기능사"}))), "7910")
        self.assertIs(item["regularOnly"], False)
        self.assertEqual(item["rounds"], [])

    def test_regular_only_priority(self):
        always = frozenset({"전기기능사"})
        previous = {"7780": {"jmCd": "7780", "regularOnly": True, "rounds": []}}
        self.assertIs(
            only(merge_items(MergeInputs([ELEC], self.grades, previous_items=previous, always_names=always)), "7780")["regularOnly"],
            True,
        )
        today = {"7780": ItemSchedule((), False, frozenset({2026}))}
        self.assertIs(
            only(merge_items(MergeInputs([ELEC], self.grades, item_schedules=today, previous_items=previous,
                                         qual_verdicts={"7780": None})), "7780")["regularOnly"],
            False,
        )
        self.assertIsNone(only(merge_items(MergeInputs([ELEC], self.grades)), "7780")["regularOnly"])

    def test_non_craftsman_grades_default_to_regular(self):
        merged = merge_items(MergeInputs([ENGINEER, GAS_PE], self.grades))
        self.assertTrue(all(item["regularOnly"] is True for item in merged))

    def test_non_craftsman_default_yields_to_item_data_and_previous_value(self):
        today = {"1320": ItemSchedule((), False, frozenset({2026}))}
        self.assertIs(only(merge_items(MergeInputs([ENGINEER], self.grades, item_schedules=today)), "1320")["regularOnly"], False)
        previous = {"1320": {"jmCd": "1320", "regularOnly": False, "rounds": []}}
        self.assertIs(only(merge_items(MergeInputs([ENGINEER], self.grades, previous_items=previous)), "1320")["regularOnly"], False)
        stale_null = {"1320": {"jmCd": "1320", "regularOnly": None, "rounds": []}}
        self.assertIs(only(merge_items(MergeInputs([ENGINEER], self.grades, previous_items=stale_null)), "1320")["regularOnly"], True)

    def test_craftsman_without_data_stays_unknown(self):
        self.assertIsNone(only(merge_items(MergeInputs([ELEC], self.grades)), "7780")["regularOnly"])

    def test_today_qual_verdict_beats_previous_value_and_name_hint(self):
        previous = {"7780": {"jmCd": "7780", "regularOnly": False, "rounds": []}}
        merged = merge_items(MergeInputs([ELEC], self.grades, previous_items=previous, qual_verdicts={"7780": True}))
        self.assertIs(only(merged, "7780")["regularOnly"], True)
        merged = merge_items(MergeInputs([COOK], self.grades, qual_verdicts={"7910": True},
                                         always_names=frozenset({"한식조리기능사"})))
        self.assertIs(only(merged, "7910")["regularOnly"], True)

    def test_today_qual_verdict_beats_get_jm_list_for_craftsman(self):
        for verdict in (True, False):
            today = {"7780": ItemSchedule((), not verdict, frozenset({2026}))}
            merged = merge_items(MergeInputs([ELEC], self.grades, item_schedules=today, qual_verdicts={"7780": verdict}))
            self.assertIs(only(merged, "7780")["regularOnly"], verdict)

    def test_unanswered_qual_call_keeps_previous_value_over_get_jm_list(self):
        for kept in (True, False):
            today = {"7780": ItemSchedule((), not kept, frozenset({2026}))}
            previous = {"7780": {"jmCd": "7780", "regularOnly": kept, "rounds": []}}
            merged = merge_items(MergeInputs([ELEC], self.grades, item_schedules=today, previous_items=previous))
            self.assertIs(only(merged, "7780")["regularOnly"], kept)

    def test_get_jm_list_decides_without_qual_verdict_or_previous_value(self):
        today = {"7780": ItemSchedule((), False, frozenset({2026}))}
        stale_null = {"7780": {"jmCd": "7780", "regularOnly": None, "rounds": []}}
        for verdicts in ({"7780": None}, {}):
            for previous in ({}, stale_null):
                merged = merge_items(MergeInputs([ELEC], self.grades, item_schedules=today,
                                                 previous_items=previous, qual_verdicts=verdicts))
                self.assertIs(only(merged, "7780")["regularOnly"], False)

    def test_get_jm_list_beats_previous_value_for_other_grades(self):
        today = {"1320": ItemSchedule((), False, frozenset({2026}))}
        previous = {"1320": {"jmCd": "1320", "regularOnly": True, "rounds": []}}
        merged = merge_items(MergeInputs([ENGINEER], self.grades, item_schedules=today, previous_items=previous))
        self.assertIs(only(merged, "1320")["regularOnly"], False)

    def test_no_qual_verdict_keeps_previous_value(self):
        previous = {"7780": {"jmCd": "7780", "regularOnly": True, "rounds": []}}
        for verdicts in ({"7780": None}, {}):
            merged = merge_items(MergeInputs([ELEC], self.grades, previous_items=previous, qual_verdicts=verdicts))
            self.assertIs(only(merged, "7780")["regularOnly"], True)

    def test_qual_verdict_false_drops_regular_grade_rounds(self):
        merged = merge_items(MergeInputs([ELEC], self.grades, qual_verdicts={"7780": False}))
        self.assertEqual(only(merged, "7780")["rounds"], [])

    def test_qual_verdict_true_keeps_grade_rounds(self):
        merged = merge_items(MergeInputs([ELEC], self.grades, qual_verdicts={"7780": True}))
        self.assertEqual([k[1] for k in keys(only(merged, "7780"))], [1, 2, 3, 4])

    def test_empty_get_jm_list_answer_keeps_previous_item_rounds(self):
        previous = {"1320": {"jmCd": "1320", "regularOnly": True,
                             "rounds": [item_round(2026, 1, "2026-01-12"), item_round(2026, 2, "2026-04-20")]}}
        today = {"1320": parse_item_schedule([])}
        item = only(merge_items(MergeInputs([ENGINEER], self.grades, item_schedules=today, previous_items=previous)), "1320")
        self.assertEqual(keys(item), [(2026, 1, "item"), (2026, 2, "item"), (2027, 1, "grade")])
        self.assertIs(item["regularOnly"], True)

    def test_empty_get_jm_list_answer_without_previous_item_data_uses_grade_rounds(self):
        today = {"7780": parse_item_schedule([])}
        item = only(merge_items(MergeInputs([ELEC], self.grades, item_schedules=today)), "7780")
        self.assertEqual([k[1] for k in keys(item)], [1, 2, 3, 4])

    def test_output_sorted_and_shaped(self):
        merged = merge_items(MergeInputs([GAS_PE, ENGINEER], self.grades))
        self.assertEqual([i["jmCd"] for i in merged], ["0752", "1320"])
        self.assertEqual(
            sorted(merged[0]), ["fee", "field", "grade", "jmCd", "name", "regularOnly", "rounds", "subField"]
        )

    def test_universe_from_previous(self):
        previous = {"items": [{**ENGINEER, "rounds": [], "fee": None, "regularOnly": None}]}
        self.assertEqual(universe_from_previous(previous), [ENGINEER])
        self.assertEqual(universe_from_previous(None), [])


# Plan A16 (decision b): getJMList lists next year's 기술사 rounds with a
# title and field names only, no date fields.
MOLD_PE = {"jmCd": "0761", "name": "금형기술사", "grade": "기술사", "field": "기계", "subField": "금형.공작기계"}
DATELESS_141 = {
    "implplannm": "2027년 정기 기술사 141회", "jmfldnm": "금형기술사", "mdobligfldcd": "167",
    "mdobligfldnm": "금형.공작기계", "obligfldcd": "16", "obligfldnm": "기계",
}
DATED_138 = {
    **DATELESS_141, "implplannm": "2026년 정기 기술사 138회",
    "docregstartdt": "20260106", "docregenddt": "20260109",
    "docexamstartdt": "20260207", "docexamenddt": "20260207", "docpassdt": "20260325",
}


def dateless_item_round(year, seq):
    return {
        "year": year, "seq": seq, "label": f"{year}년 정기 기술사 {seq}회", "basis": "item",
        "written": None, "docSubmit": None, "practical": None,
    }


PRACTICAL_141 = {
    "regStart": "2027-03-22", "regEnd": "2027-03-25", "examStart": "2027-04-17",
    "examEnd": "2027-04-25", "passStart": "2027-05-12", "passEnd": "2027-05-12",
}
DOC_SUBMIT_141 = {"start": "2027-03-22", "end": "2027-03-31"}


class DatelessItemRoundTest(unittest.TestCase):
    def setUp(self):
        self.grade_141 = {
            **grade_round(2027, 141, "2027-01-05"),
            "docSubmit": dict(DOC_SUBMIT_141), "practical": dict(PRACTICAL_141),
        }
        self.grades = {GROUP_PE: {(2027, 141): self.grade_141}}

    def merge(self, schedule=None, grades=None, previous=None, universe=(MOLD_PE,)):
        schedules = {"0761": schedule} if schedule is not None else {}
        inputs = MergeInputs(list(universe), grades or self.grades, item_schedules=schedules,
                             previous_items=previous or {})
        return merge_items(inputs)

    def test_dateless_item_round_borrows_same_key_grade_dates(self):
        item = only(self.merge(parse_item_schedule([DATELESS_141])), "0761")
        self.assertEqual(keys(item), [(2027, 141, "item")])
        round_ = item["rounds"][0]
        self.assertEqual(round_["written"], self.grade_141["written"])
        self.assertEqual(round_["docSubmit"], DOC_SUBMIT_141)
        self.assertEqual(round_["practical"], PRACTICAL_141)
        self.assertEqual(round_["label"], "2027년 정기 기술사 141회")

    def test_dateless_item_round_without_grade_round_is_left_out(self):
        item = only(self.merge(parse_item_schedule([DATELESS_141]), grades={GROUP_PE: {}}), "0761")
        self.assertEqual(item["rounds"], [])
        # On this fetch run the year is covered: another grade round of 2027 is not mixed in.
        grades = {GROUP_PE: {(2027, 142): grade_round(2027, 142, "2027-04-06")}}
        item = only(self.merge(parse_item_schedule([DATELESS_141]), grades=grades), "0761")
        self.assertEqual(item["rounds"], [])

    def test_dateless_item_round_with_dateless_grade_round_is_left_out(self):
        grades = {GROUP_PE: {(2027, 141): {**dateless_item_round(2027, 141), "basis": "grade"}}}
        item, dropped = check_item(only(self.merge(parse_item_schedule([DATELESS_141]), grades=grades), "0761"))
        self.assertEqual(item["rounds"], [])
        self.assertEqual(dropped, 0)

    def test_item_round_with_only_practical_dates_borrows_nothing(self):
        own = {**dateless_item_round(2027, 141), "practical": {**PRACTICAL_141, "regStart": "2027-03-29"}}
        item = only(self.merge(ItemSchedule((own,), True, frozenset({2027}))), "0761")
        self.assertEqual(item["rounds"], [own])

    def test_dated_item_round_still_wins_over_grade_round(self):
        schedule = ItemSchedule((item_round(2027, 141, "2027-01-13"),), True, frozenset({2027}))
        item = only(self.merge(schedule), "0761")
        self.assertEqual(keys(item), [(2027, 141, "item")])
        self.assertEqual(item["rounds"][0]["written"]["regStart"], "2027-01-13")
        self.assertEqual(item["rounds"][0]["label"], "2027년 정기 기사 141회")

    def test_other_grade_rounds_of_covered_year_are_not_mixed_in(self):
        grades = {GROUP_PE: {(2027, 141): self.grade_141, (2027, 142): grade_round(2027, 142, "2027-04-06")}}
        item = only(self.merge(parse_item_schedule([DATELESS_141]), grades=grades), "0761")
        self.assertEqual(keys(item), [(2027, 141, "item")])

    def test_shared_grade_round_is_not_mutated(self):
        schedule = parse_item_schedule([DATELESS_141])
        before = copy.deepcopy((schedule.rounds, self.grades))
        merged = self.merge(schedule, universe=(MOLD_PE, GAS_PE))
        self.assertEqual((schedule.rounds, self.grades), before)
        self.assertEqual(self.grade_141["basis"], "grade")
        self.assertEqual(self.grade_141["label"], "2027년 정기 기사 141회")
        self.assertEqual(keys(only(merged, "0752")), [(2027, 141, "grade")])
        self.assertEqual(keys(only(merged, "0761")), [(2027, 141, "item")])

    def test_end_to_end_parse_merge_validate_keeps_141(self):
        schedule = parse_item_schedule([DATED_138, DATELESS_141])
        item, dropped = check_item(only(self.merge(schedule), "0761"))
        self.assertEqual(dropped, 0)
        self.assertEqual(keys(item), [(2026, 138, "item"), (2027, 141, "item")])
        self.assertEqual(item["rounds"][1]["written"], self.grade_141["written"])

    def test_second_run_without_fetch_keeps_only_141_with_same_dates(self):
        first = only(self.merge(parse_item_schedule([DATELESS_141])), "0761")
        grades = {GROUP_PE: {(2027, 141): self.grade_141, (2027, 142): grade_round(2027, 142, "2027-04-06")}}
        second = only(self.merge(grades=grades, previous={"0761": first}), "0761")
        self.assertEqual(keys(second), [(2027, 141, "item")])
        self.assertEqual(second["rounds"][0]["written"], self.grade_141["written"])
        self.assertEqual(second["rounds"][0]["written"], first["rounds"][0]["written"])

    def test_refetch_follows_changed_grade_dates(self):
        first = only(self.merge(parse_item_schedule([DATELESS_141])), "0761")
        grades = {GROUP_PE: {(2027, 141): grade_round(2027, 141, "2027-01-19")}}
        second = only(
            self.merge(parse_item_schedule([DATELESS_141]), grades=grades, previous={"0761": first}), "0761"
        )
        self.assertEqual(keys(second), [(2027, 141, "item")])
        self.assertEqual(second["rounds"][0]["written"], grades[GROUP_PE][(2027, 141)]["written"])

    def test_always_item_borrows_same_key_grade_dates_only(self):
        grades = {GROUP_PE: {(2027, 141): self.grade_141, (2027, 142): grade_round(2027, 142, "2027-04-06"),
                             (2026, 140): grade_round(2026, 140, "2026-07-01")}}
        schedule = ItemSchedule((dateless_item_round(2027, 141),), False, frozenset({2027}))
        item = only(self.merge(schedule, grades=grades), "0761")
        self.assertIs(item["regularOnly"], False)
        self.assertEqual(keys(item), [(2027, 141, "item")])
        self.assertEqual(item["rounds"][0]["written"], self.grade_141["written"])


if __name__ == "__main__":
    unittest.main()

import copy
import json
import unittest
from pathlib import Path

from tools.certexam.grades import GROUP_C, GROUP_E, GROUP_MC, GROUP_PE
from tools.certexam.merge import MergeInputs, merge_items
from tools.certexam.official_rounds import DEFAULT_PATH, fill_missing_rounds, load_official_rounds
from tools.certexam.parse_grade import parse_grade_list
from tools.certexam.parse_item import ItemSchedule, parse_item_schedule
from tools.certexam.tests.support import FIXTURES, read_json, rows, run_collect, temp_dir

GAS_PE = {"jmCd": "0752", "name": "가스기술사", "grade": "기술사", "field": "안전관리", "subField": "안전관리"}
COOK = {"jmCd": "7910", "name": "한식조리기능사", "grade": "기능사", "field": "음식서비스", "subField": "조리"}
ELEC = {"jmCd": "7780", "name": "전기기능사", "grade": "기능사", "field": "전기.전자", "subField": "전기"}
EXPECTED = {
    GROUP_PE: [141, 142, 143],
    GROUP_MC: [81, 82],
    GROUP_E: [1, 2, 3],
    GROUP_C: [1, 2, 3, 4],
}


def quiet(_message):
    return None


class OfficialFileTest(unittest.TestCase):
    def setUp(self):
        self.official = load_official_rounds(DEFAULT_PATH, quiet)

    def test_file_has_the_twelve_regular_rounds_of_2027(self):
        found = {group: sorted(seq for _, seq in rounds) for group, rounds in self.official.items()}
        self.assertEqual(found, EXPECTED)
        self.assertEqual({year for rounds in self.official.values() for year, _ in rounds}, {2027})

    def test_rounds_are_grade_basis_with_the_same_labels_as_the_source(self):
        first = self.official[GROUP_PE][(2027, 141)]
        self.assertEqual(first["basis"], "grade")
        self.assertEqual(first["label"], "2027년 정기 기술사 141회")

    def test_dates_match_what_the_source_published_for_round_141(self):
        # getPEList gave these until 2026-12-26 (exams.json 00b90da).
        self.assertEqual(
            self.official[GROUP_PE][(2027, 141)]["written"],
            {"regStart": "2027-01-05", "regEnd": "2027-01-08", "examStart": "2027-01-30",
             "examEnd": "2027-01-30", "pass": "2027-03-17"},
        )

    def test_steps_of_every_round_are_in_order(self):
        for rounds in self.official.values():
            for key, round_ in rounds.items():
                written, practical = round_["written"], round_["practical"]
                steps = [written[k] for k in ("regStart", "regEnd", "examStart", "examEnd", "pass")]
                self.assertEqual(steps, sorted(steps), key)
                last = [practical[k] for k in ("regStart", "regEnd", "examStart", "examEnd", "passStart", "passEnd")]
                self.assertEqual(last, sorted(last), key)
                self.assertLess(written["examEnd"], practical["regStart"], key)
                self.assertTrue(all(value.startswith("2027-") for value in steps + last), key)


class LoadFailureTest(unittest.TestCase):
    def load(self, text):
        messages = []
        with temp_dir() as tmp:
            path = Path(tmp) / "official.json"
            if text is not None:
                path.write_text(text, encoding="utf-8")
            return load_official_rounds(path, messages.append), messages

    def broken(self, change):
        doc = json.loads(DEFAULT_PATH.read_text(encoding="utf-8"))
        change(doc["rounds"][0])
        return json.dumps(doc)

    def test_unusable_file_gives_no_rounds_and_one_warning(self):
        cases = {
            "missing": None,
            "not json": "{",
            "no rounds": "{}",
            "bad row": '{"rounds": [1]}',
            "bad date": self.broken(lambda r: r["written"].update(regStart="2027-13-01")),
            "reversed": self.broken(lambda r: r["written"].update(regStart="2027-01-09")),
            "unknown group": self.broken(lambda r: r.update(group="X")),
            "duplicate": self.broken(lambda r: r.update(seq=142)),
        }
        for name, text in cases.items():
            with self.subTest(name):
                official, messages = self.load(text)
                self.assertEqual(official, {})
                self.assertEqual(messages, ["warning: official_rounds.json unusable, skipped"])


class FillTest(unittest.TestCase):
    def setUp(self):
        self.official = load_official_rounds(DEFAULT_PATH, quiet)
        self.source = {
            GROUP_PE: parse_grade_list(GROUP_PE, rows("ntq_getPEList.xml")),
            GROUP_C: parse_grade_list(GROUP_C, rows("ntq_getCList.xml")),
        }

    def test_fills_only_rounds_the_source_lacks(self):
        mine = {**self.official[GROUP_PE][(2027, 141)], "label": "source"}
        source = {**self.source, GROUP_PE: {**self.source[GROUP_PE], (2027, 141): mine}}
        filled, count = fill_missing_rounds(source, self.official, 2026)
        self.assertEqual(count, 11)
        self.assertEqual(filled[GROUP_PE][(2027, 141)]["label"], "source")
        self.assertIn((2027, 142), filled[GROUP_PE])
        self.assertIn((2027, 1), filled[GROUP_E])
        for key, round_ in self.source[GROUP_PE].items():
            self.assertEqual(filled[GROUP_PE][key], round_)

    def test_past_years_are_not_filled(self):
        for year, expected in ((2025, 0), (2026, 12), (2027, 12), (2028, 0)):
            self.assertEqual(fill_missing_rounds({}, self.official, year)[1], expected, year)

    def test_inputs_are_not_changed(self):
        before = copy.deepcopy((self.source, self.official))
        fill_missing_rounds(self.source, self.official, 2026)
        self.assertEqual((self.source, self.official), before)

    def merged(self, entry, **inputs):
        grades, _ = fill_missing_rounds(self.source, self.official, 2026)
        return merge_items(MergeInputs([entry], grades, **inputs))[0]

    def test_round_141_returns_when_the_item_answer_has_2026_only(self):
        # 2026-12-28: getPEList and getJMList stopped listing 2027.
        schedule = parse_item_schedule(rows("ntq_getJMList_0752.xml"))
        self.assertEqual(schedule.years, frozenset({2026}))
        item = self.merged(GAS_PE, item_schedules={"0752": schedule})
        self.assertEqual(
            [(r["seq"], r["basis"]) for r in item["rounds"] if r["year"] == 2027],
            [(141, "grade"), (142, "grade"), (143, "grade")],
        )

    def test_item_data_for_2027_is_not_mixed_with_official_rounds(self):
        own = {**self.official[GROUP_PE][(2027, 142)], "basis": "item"}
        schedule = ItemSchedule((own,), True, frozenset({2027}))
        item = self.merged(GAS_PE, item_schedules={"0752": schedule})
        self.assertEqual([r["seq"] for r in item["rounds"] if r["year"] == 2027], [142])

    def test_always_held_items_get_no_official_rounds(self):
        self.assertEqual(self.merged(COOK, qual_verdicts={"7910": False})["rounds"], [])
        regular = self.merged(ELEC, qual_verdicts={"7780": True})
        self.assertEqual([r["seq"] for r in regular["rounds"] if r["year"] == 2027], [1, 2, 3, 4])


class CollectTest(unittest.TestCase):
    def collect(self, official):
        with temp_dir() as tmp:
            out = Path(tmp) / "exams.json"
            result = run_collect(
                ["--offline-fixtures", str(FIXTURES), "--now", "2026-10-31T18:10:00Z",
                 "--out", str(out), "--official-rounds", str(official)]
            )
            self.assertEqual(result.code, 0, result.text)
            return result.out, read_json(out)

    def test_run_adds_2027_and_leaves_2026_alone(self):
        text, doc = self.collect(DEFAULT_PATH)
        _, plain = self.collect(FIXTURES / "official_rounds_empty.json")
        self.assertIn(" officialRounds=12 ", text)
        self.assertNotIn("warning: official", text)
        without = [
            {**item, "rounds": [r for r in item["rounds"] if r["year"] != 2027]} for item in doc["items"]
        ]
        self.assertEqual(without, plain["items"])
        self.assertTrue(any(r["year"] == 2027 for item in doc["items"] for r in item["rounds"]))

    def test_run_goes_on_without_a_usable_file(self):
        text, doc = self.collect(FIXTURES / "no_such_official_file.json")
        self.assertIn("warning: official_rounds.json unusable, skipped", text)
        self.assertIn(" officialRounds=0 ", text)
        self.assertEqual(len(doc["items"]), 513)


if __name__ == "__main__":
    unittest.main()

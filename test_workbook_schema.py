"""Workbook header binding, coordinate provenance and local mapper contract."""
from io import BytesIO
from unittest import TestCase
from unittest.mock import Mock

from openpyxl import Workbook
from workbook_index import WorkbookIndex


def workbook(sheets):
    book = Workbook()
    for index, (name, rows) in enumerate(sheets.items()):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = name
        for row in rows:
            sheet.append(row)
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


KNOWN = [["Q", "A"], ["What is sample A?", "Example A."]]


class WorkbookSchemaTests(TestCase):
    def test_known_headers_reordered_keep_physical_coordinates_without_model(self):
        source = workbook({"Notes": [[], ["Extra", " Answers ", None, "Questions"],
                                     [], ["id", "A barometer.", None, "What measures air pressure?"]]})
        mapper = Mock(side_effect=AssertionError("Known headers should be deterministic"))
        index = WorkbookIndex(source, column_mapper=mapper)
        mapper.assert_not_called()
        self.assertEqual(index.column_mappings["Notes"],
                         {"question_column": 4, "answer_column": 2, "question_header": "Questions",
                          "answer_header": "Answers", "header_row": 2, "method": "known_headers"})
        self.assertEqual(index.catalog["W1-R4"].text, "A barometer.")
        self.assertTrue(index.catalog["W1-R4"].source.endswith("Notes!4"))

    def test_novel_headers_receive_clipped_samples_and_replay_all_rows(self):
        source = workbook({"Lab": [["Response field", None, "Interview prompt", "Record"],
                                   [], ["a" * 150, None, "One?", 1], ["Two.", None, "Two?", 2],
                                   [], ["Three.", None, "Three?", 3], ["Four.", None, "Four?", 4]]})
        mapper = Mock(return_value={"columns": [3, 1]})
        index = WorkbookIndex(source, column_mapper=mapper)
        mapper.assert_called_once()
        payload, schema = mapper.call_args.args
        self.assertEqual([h["column"] for h in payload["headers"]], [1, 3, 4])
        self.assertEqual([s["row"] for s in payload["samples"]], [3, 4, 6])
        self.assertLess(len(payload["samples"][0]["values"][0]), 150)
        self.assertEqual(payload["known"], {"question": None, "answer": None})
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(index.catalog["W1-R3"].text, "a" * 150)
        self.assertEqual(list(index.catalog), ["W1-R3", "W1-R4", "W1-R6", "W1-R7"])
        self.assertEqual(index.column_mappings["Lab"]["method"], "local_mapper")

    def test_partial_mapping_preserves_the_recognized_column(self):
        source = workbook({"Partial": [["Response", "Q", "Tags"], ["Yes.", "Is this audible?", "Audio"]],
                           "Complete": KNOWN})
        mapper = Mock(return_value={"columns": [2, 1]})
        index = WorkbookIndex(source, column_mapper=mapper)
        self.assertEqual(mapper.call_args.args[0]["known"], {"question": 2, "answer": None})
        self.assertEqual(index.catalog["W1-R2"].title, "Is this audible?")
        bad = WorkbookIndex(source, column_mapper=lambda *_: {"columns": [3, 1]})
        self.assertIn("invalid", bad.skipped_sheets["Partial"])
        self.assertEqual(list(bad.catalog), ["W2-R2"])

    def test_invalid_ambiguous_and_absent_mappings_are_visible(self):
        source = workbook({"Unknown": [["Prompt", None, "Response"], ["A question?", None, "Yes."]],
                           "Duplicates": [["Q", "Question", "A"], ["One?", "Two?", "Yes."]],
                           "Complete": KNOWN})
        for answer in ({"columns": [1, 1]}, {"columns": [1, 2]}, {"columns": [3, 7]},
                       {"columns": [True, 3]}, {"columns": [1.0, 3]}, {"columns": [3]},
                       {"columns": [1, 3], "invented": True}, {}, {"columns": []}):
            with self.subTest(answer=answer):
                callback = Mock(return_value=answer)
                result = WorkbookIndex(source, column_mapper=callback)
                callback.assert_called_once()
                self.assertEqual(result.count, 1)
                self.assertIn("Unknown", result.skipped_sheets)
                self.assertIn("duplicate", result.skipped_sheets["Duplicates"])
                self.assertEqual(result.catalog["W3-R2"].text, "Example A.")
        index = WorkbookIndex(source)
        self.assertIn("no local column mapper", index.skipped_sheets["Unknown"])
        all_skipped = workbook({"Missing": [["Entry", "Text"], ["One", "Two"]]})
        with self.assertRaisesRegex(ValueError, "Missing: .*no local column mapper"):
            WorkbookIndex(all_skipped)

    def test_structurally_legal_reversed_roles_fail_observed_question_direction(self):
        raw = workbook({"Training": [["Content X", "Group", "Content Y"],
                                     ["Blue.", "Course", "Which color?"],
                                     ["Two.", "Course", "How many?"]], "Complete": KNOWN})
        index = WorkbookIndex(raw, column_mapper=lambda *_: {"columns": [1, 2]})
        self.assertIn("invalid", index.skipped_sheets["Training"])
        self.assertEqual(list(index.catalog), ["W2-R2"])
        correct = WorkbookIndex(raw, column_mapper=lambda *_: {"columns": [3, 1]})
        self.assertEqual(correct.catalog["W1-R2"].title, "Which color?")

    def test_callback_cannot_change_validation_authority(self):
        def tamper(_payload, schema):
            schema.clear()
            return {"columns": [3, 2]}
        raw = workbook({"One": [["Q", "Reply", "Note"], ["What?", "Detail", "other"]],
                        "Two": KNOWN})
        index = WorkbookIndex(raw, column_mapper=tamper)
        self.assertIn("invalid", index.skipped_sheets["One"])

    def test_constant_category_cannot_displace_row_linked_answers(self):
        raw = workbook({"Weather": [["Field 1", "Field 2", "Field 3"],
                                    ["Where is the lighthouse?", "Coast", "The lighthouse is in Rye."],
                                    ["When was the railway built?", "Coast", "The railway opened in May."]],
                        "Complete": KNOWN})
        bad = WorkbookIndex(raw, column_mapper=lambda *_: {"columns": [1, 2]})
        self.assertIn("invalid", bad.skipped_sheets["Weather"])
        good = WorkbookIndex(raw, column_mapper=lambda *_: {"columns": [1, 3]})
        self.assertEqual(good.catalog["W1-R2"].text, "The lighthouse is in Rye.")

    def test_uniform_answers_are_allowed_without_row_specific_evidence(self):
        raw = workbook({"Quiz": [["Prompt", "Reply", "Group"],
                                 ["Can bees fly?", "Yes", "A"], ["Do cars move?", "Yes", "B"]]})
        mapper = Mock(return_value={"columns": [1, 2]})
        index = WorkbookIndex(raw, column_mapper=mapper)
        self.assertIsNone(mapper.call_args.args[0]["sample_answer_column"])
        self.assertEqual(index.catalog["W1-R3"].text, "Yes")

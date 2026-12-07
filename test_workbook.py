"""Regression tests for spreadsheet evidence and the public chat entry point."""
from hashlib import sha256
from io import BytesIO
import unittest
from unittest.mock import patch

from openpyxl import Workbook

from assistant_engine import LynchAssistant


def make_workbook(rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "Biography"
    sheet.append(["Questions", "Answers", "labels"])
    for row in rows:
        sheet.append(row)
    stream = BytesIO()
    book.save(stream)
    book.close()
    return stream.getvalue()


class WorkbookChatTests(unittest.TestCase):
    question = "When was Peter Lynch born?"
    answer = "The course lists January 19, 1944."

    def test_citation_preserves_physical_row_and_source_fingerprint(self):
        raw = make_workbook([[], [self.question, self.answer, "Personal Life"]])
        bot = LynchAssistant(workbook=raw)
        self.assertEqual(bot.workbook.count, 1)
        reply = bot.ask(self.question)
        self.assertEqual(reply["mode"], "extractive")
        self.assertIn(self.answer, reply["text"])
        self.assertEqual([s["id"] for s in reply["sources"]], ["W1-R3"])
        self.assertIn("Biography", reply["sources"][0]["source"])
        self.assertEqual(reply["trace"]["workbook_sha256"], sha256(raw).hexdigest())

    def test_ambiguous_answer_stops_before_generation(self):
        raw = make_workbook([[self.question, self.answer, "Personal Life"],
                             [self.question, "The course lists January 18, 1944.", "Personal Life"]])
        with patch("assistant_engine.local_generation") as generator:
            reply = LynchAssistant(workbook=BytesIO(raw)).ask(self.question, model="example")
        self.assertEqual(reply["mode"], "abstained")
        generator.assert_not_called()

    def test_model_failure_keeps_whole_workbook_answer_and_citation(self):
        raw = make_workbook([[self.question, self.answer, "Personal Life"]])
        with patch("assistant_engine.local_generation", side_effect=OSError("offline")):
            reply = LynchAssistant(workbook=raw).ask(self.question, model="example")
        self.assertEqual(reply["mode"], "extractive-fallback")
        self.assertIn(self.answer + " [W1-R2]", reply["text"])

    def test_similar_words_do_not_change_subject_or_question_type(self):
        raw = make_workbook([[self.question, self.answer, "Personal Life"]])
        bot = LynchAssistant(workbook=raw)
        for question in ("Where was Peter Lynch born?", "When was Warren Buffett born?"):
            with self.subTest(question=question):
                reply = bot.ask(question)
                self.assertEqual(reply["mode"], "abstained")
                self.assertEqual(reply["sources"], [])

    def test_numeric_year_survives_excel_import(self):
        question = "What year did Lynch graduate from college?"
        bot = LynchAssistant(workbook=make_workbook([[question, 1965, "Personal Life"]]))
        reply = bot.ask(question)
        self.assertIn("1965 [W1-R2]", reply["text"])

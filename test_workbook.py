"""Regression tests for spreadsheet evidence and the public chat entry point."""
from hashlib import sha256
from io import BytesIO
import unittest
from unittest.mock import patch

from openpyxl import Workbook

from assistant_engine import LynchAssistant
from workbook_index import WorkbookCandidate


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


def unsupported_proposal(model, question, sources, *, trace):
    sources.search_workbook(question)
    return {"sentences": []}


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

    def test_ambiguous_answer_cannot_be_released(self):
        raw = make_workbook([[self.question, self.answer, "Personal Life"],
                             [self.question, "The course lists January 18, 1944.", "Personal Life"]])
        with patch("assistant_engine.run_deep_agent", side_effect=unsupported_proposal):
            reply = LynchAssistant(workbook=BytesIO(raw)).ask(self.question, model="example")
        self.assertEqual(reply["mode"], "abstained")

    def test_model_failure_keeps_whole_workbook_answer_and_citation(self):
        raw = make_workbook([[self.question, self.answer, "Personal Life"]])
        with patch("assistant_engine.run_deep_agent", side_effect=OSError("offline")):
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

    def test_conflicting_row_beyond_normal_candidate_limit(self):
        rows = [[self.question, self.answer, "Class"] for _ in range(11)]
        rows.append([self.question, "The course lists January 18, 1944.", "Class"])
        reply = LynchAssistant(workbook=make_workbook(rows)).ask(self.question)
        self.assertEqual(reply["mode"], "abstained")
        self.assertEqual(len(reply["trace"]["workbook_candidates"]), 12)

    def test_a_name_and_date_type_do_not_prove_an_unrelated_event(self):
        bot = LynchAssistant(workbook=make_workbook([[self.question, self.answer, "Class"]]))
        for question in ("When was Peter Lynch knighted?", "When was Peter Lynch murdered?"):
            self.assertEqual(bot.ask(question)["mode"], "abstained")

    def test_reserved_metrics_cannot_be_taken_from_a_workbook(self):
        question = "What is TSLA's EPS?"
        bot = LynchAssistant(workbook=make_workbook([[question, "$77", "Example"]]))
        self.assertEqual(bot.ask(question, {"AAPL": {"Price": "$12"}})["mode"], "abstained")
        self.assertEqual(bot.ask(question, {"TSLA": {"Price": "$51"}})["mode"], "abstained")

    def test_numeric_year_survives_excel_import(self):
        question = "What year did Lynch graduate from college?"
        bot = LynchAssistant(workbook=make_workbook([[question, 1965, "Personal Life"]]))
        reply = bot.ask(question)
        self.assertIn("1965 [W1-R2]", reply["text"])


class WorkbookEvidenceBoundaryTests(unittest.TestCase):
    """Check answer content and citations through the same entry point as the UI."""

    def make_bot(self, *pairs):
        return LynchAssistant(workbook=make_workbook([[q, a, "Example"] for q, a in pairs]))

    def assert_workbook_answer(self, reply, allowed_rows, *expected_fragments):
        cited = {source["id"] for source in reply["sources"] if source["id"].startswith("W")}
        self.assertTrue(cited, reply["text"])
        self.assertLessEqual(cited, set(allowed_rows), reply["text"])
        for identifier in cited:
            self.assertIn(f"[{identifier}]", reply["text"])
        for fragment in expected_fragments:
            self.assertIn(fragment.casefold(), reply["text"].casefold())

    def assert_abstention(self, reply):
        self.assertEqual(reply["mode"], "abstained", reply["text"])

    def test_topic_supported_by_a_note_outweighs_a_different_workbook_topic(self):
        form = "How does Peter Lynch assess {}?"
        bot = self.make_bot((form.format("cash reserves"), "Extra reserves can provide time to recover."))
        row = bot.workbook.catalog["W1-R2"]
        # A reranker rates the similar question form and identical speaker highly.
        proposal = WorkbookCandidate(row, .91, .3, .3, .3, .3, False, .93, 6.5, 5.1, .3)
        with patch.object(bot.workbook, "search", return_value=(proposal,)):
            reply = bot.ask(form.format("cyclicals"))
        self.assertEqual([source["id"] for source in reply["sources"]], ["K15"])
        self.assertIn("cyclical recovery", reply["text"])
        self.assertEqual(reply["trace"]["workbook_candidates"][0]["id"], row.id)
        self.assertIn("source_selection", reply["trace"])

    def test_fully_supported_workbook_row_keeps_its_own_citation(self):
        bot = self.make_bot(("How does Peter Lynch assess cyclicals?",
                             "The exercise compares the inventory cycle with successive sales reports."))
        reply = bot.ask("How does Peter Lynch assess cyclicals?")
        self.assert_workbook_answer(reply, {"W1-R2"}, "inventory cycle")

    def test_general_definition_survives_conflicts_between_specific_examples(self):
        for left, right in [("of 0.5", "of 3"), ("at Cedar", "at Maple")]:
            with self.subTest(left=left, right=right):
                form = "What does the quick ratio {} imply for the example?"
                bot = self.make_bot((form.format(left), "It has $5 available."),
                                    (form.format(right), "It has $30 available."))
                proposals = tuple(WorkbookCandidate(row, .92, .3, .3, .3, .3, False, .9, 4.0, 4.0, .3)
                                  for row in bot.workbook.catalog.values())
                with patch.object(bot.workbook, "search", return_value=proposals):
                    reply = bot.ask("What is a quick ratio?")
                self.assertEqual(reply["trace"]["workbook_match"], "ambiguous")
                self.assertEqual([source["id"] for source in reply["sources"]], ["K09"])

    def test_birth_paraphrase_uses_correct_slot_with_neighboring_rows(self):
        bot = self.make_bot(
            ("When was Morgan Vale born?", "September 8, 1950."),
            ("Where was Morgan Vale born?", "Albany, New York."),
            ("Where was Riley Moss born?", "Newark, New Jersey."),
        )
        self.assert_workbook_answer(bot.ask("What was Morgan Vale's date of birth?"),
                                    {"W1-R2"}, "September 8", "1950")
        self.assert_workbook_answer(bot.ask("In which city was Morgan Vale born?"),
                                    {"W1-R3"}, "Albany")

    def test_fronted_location_in_paraphrase_preserves_teacher_and_college(self):
        bot = self.make_bot(
            ("What subject did Professor Vale teach at Lakeside College?",
             "Professor Vale taught statistics at Lakeside College in Albany."),
            ("What subject did Professor Vale teach at Harbor College?", "Geology."),
            ("What subject did Professor Moss teach at Lakeside College?", "History."),
        )
        reply = bot.ask("At Lakeside College, which subject did Professor Vale teach?")
        self.assert_workbook_answer(reply, {"W1-R2"}, "statistics")

    def test_extra_location_does_not_make_repeated_birth_date_conflict(self):
        question = "When was Morgan Vale born?"
        bot = self.make_bot((question, "September 8, 1950."),
                            (question, "Morgan Vale was born on September 8, 1950 in Albany, New York."))
        self.assert_workbook_answer(bot.ask("On what date was Morgan Vale born?"),
                                    {"W1-R2", "W1-R3"}, "September 8", "1950")

        conflict = self.make_bot((question, "September 8, 1950 in Albany, New York."),
                                 (question, "September 9, 1950 in Albany, New York."))
        self.assert_abstention(conflict.ask(question))

    def test_duplicate_purchase_facts_can_have_different_wording(self):
        question = "Which stock did the class portfolio buy first, and at what price?"
        bot = self.make_bot((question, "It bought Cedar Motors at $7 per share."),
                            (question, "The first purchase was Cedar Motors for $7 a share."))
        self.assert_workbook_answer(bot.ask(question), {"W1-R2", "W1-R3"}, "Cedar Motors", "$7")

    def test_reversing_roles_or_reusing_the_same_prices_can_change_the_fact(self):
        transfer = "Which fund did Arbor transfer to Birch?"
        reversed_transfer = "Which fund did Birch transfer to Arbor?"
        bot = self.make_bot((transfer, "Harbor Fund."))
        self.assert_workbook_answer(bot.ask(transfer), {"W1-R2"}, "Harbor Fund")
        self.assert_abstention(bot.ask(reversed_transfer))
        both = self.make_bot((transfer, "Harbor Fund."), (reversed_transfer, "Meadow Fund."))
        self.assert_workbook_answer(both.ask(reversed_transfer), {"W1-R3"}, "Meadow Fund")

        question = "At what prices did the fund buy and sell Cedar Motors?"
        contradictory = self.make_bot((question, "It bought at $7 and sold at $13."),
                                      (question, "It bought at $13 and sold at $7."))
        self.assert_abstention(contradictory.ask(question))

    def test_negation_different_year_and_forecast_questions_need_evidence(self):
        question = "Which firm did Oak Fund acquire in 2004?"
        bot = self.make_bot((question, "Grove Electric."))
        self.assert_workbook_answer(bot.ask(question), {"W1-R2"}, "Grove Electric")
        for other in ("Which firm did Oak Fund not acquire in 2004?",
                      "Which firm did Oak Fund acquire in 2005?",
                      "Which firm will Oak Fund acquire next year?"):
            with self.subTest(question=other):
                self.assert_abstention(bot.ask(other))

    def test_workbook_stock_examples_respect_active_company_and_date(self):
        apple = "What is AAPL's operating margin?"
        microsoft = "What is MSFT's operating margin?"
        bot = self.make_bot((apple, "In the exercise it was 91.00%."),
                            (microsoft, "In the exercise it was 92.00%."))
        stocks = {"AAPL": {"Operating margin": "34.46%", "As of": "2024-12-31", "Source": "Class snapshot"}}
        universe = ("AAPL", "MSFT")
        current = bot.ask(apple, stocks, universe)
        self.assertIn("34.46%", current["text"])
        self.assertIn("[S-AAPL]", current["text"])
        self.assertNotIn("91.00%", current["text"])
        self.assertFalse(any(s["id"].startswith("W") for s in current["sources"]))
        for question in (microsoft, "What was AAPL's operating margin on 2023-12-31?"):
            with self.subTest(question=question):
                self.assert_abstention(bot.ask(question, stocks, universe))

    def test_live_as_a_verb_and_quotes_in_course_material_preserve_row_provenance(self):
        examples = (
            ("Why can the manufacturer live through a short-term decline in prices?",
             "Its cash reserves cover its next payments."),
            ("How can retirees live off dividends during periods of falling prices?",
             "Dividend income can cover some living expenses."),
            ("How did students use live market quotes in the historical exercise?",
             "They compared a contemporaneous bid with the closing value."),
            ("How did Lynch use AAPL's live share price in his classroom example?",
             "He compared two bids while illustrating the bid-ask spread."),
            ("What is a live quote?", "A market feed displays the most recently reported bid or offer."),
            ("What was the live share price in the 2002 case study?", "The teaching example recorded $17."),
        )
        bot = self.make_bot(*examples)
        for row_number, (question, answer) in enumerate(examples, 2):
            with self.subTest(question=question):
                self.assert_workbook_answer(bot.ask(question), {f"W1-R{row_number}"}, answer)

    def test_live_values_cannot_be_established_by_either_workbook_or_snapshot(self):
        questions = (
            "Show live market data.", "Give me the live quote.",
            "Can I see a real-time stock price?", "What is the live AAPL share price?",
            "Is the stock quote live?", "What is the current market price?",
            "What is today's market quote?", "What is a live quote for AAPL?",
            "Give me the live revenue growth for AAPL.",
        )
        bot = self.make_bot(*[(q, "The worksheet reported $87.00.") for q in questions])
        stocks = {"AAPL": {"Price": "$45.00", "As of": "2024-12-31", "Source": "Class snapshot"}}
        with patch("assistant_engine.run_deep_agent", side_effect=unsupported_proposal):
            for question in questions:
                with self.subTest(question=question):
                    reply = bot.ask(question, stocks, ("AAPL",), model="test-model")
                    self.assert_abstention(reply)
                    self.assertEqual(reply["sources"], [])
        snapshot = bot.ask("What is AAPL's current price in the snapshot?", stocks, ("AAPL",))
        self.assertEqual([source["id"] for source in snapshot["sources"]], ["S-AAPL"])
        self.assertIn("$45.00", snapshot["text"])

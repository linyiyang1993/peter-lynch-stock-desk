"""Offline checks for note retrieval, portfolio scope and released source citations."""
import unittest
from unittest.mock import patch

from assistant_engine import LynchAssistant


class RagChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bot = LynchAssistant()
        cls.portfolio = {
            "AAPL": {"Operating margin": "34.46%", "Debt / equity": "145.00%",
                     "Return on assets": "22.52%", "Price": "$214.10", "Screen": "Long", "Reason": "Screened",
                     "Source": "Unit test fixture", "As of": "date unknown"},
            "MSFT": {"Operating margin": "40.00%", "Screen": "Short", "Reason": "Screened",
                     "Source": "Unit test fixture", "As of": "date unknown"},
            "JNJ": {"Screen": "Unrated", "Reason": "No data in snapshot"},
        }

    def ask(self, question):
        return self.bot.ask(question, self.portfolio)

    def test_lynch_and_glossary_retrieval(self):
        for question, primary in [
            ("What was Peter Lynch's approach?", "K01"), ("Explain GARP", "K02"),
            ("What is ROA?", "K06"), ("Explain free cash flow", "K13"),
            ("How are the long and short lists chosen?", "K10"),
            ("How did Peter Lynch evaluate cyclicals?", "K15"), ("How is quality measured?", "K10"), ("How does market saturation affect growth?", "K14"),
            ("How should I judge balance sheet resilience?", "K16"),
        ]:
            with self.subTest(question=question):
                a = self.ask(question)
                self.assertEqual(a["mode"], "extractive")
                self.assertEqual(a["sources"][0]["id"], primary)
                self.assertIn(f"[{primary}]", a["text"])

    def test_company_comparison_keeps_field_and_entity_together(self):
        answer = self.ask("Compare operating margins for Apple and Microsoft.")
        self.assertIn("AAPL (date unknown): Operating margin = 34.46%. [S-AAPL]", answer["text"])
        self.assertIn("MSFT (date unknown): Operating margin = 40.00%. [S-MSFT]", answer["text"])
        self.assertEqual(answer["sources"][0]["source"], "Unit test fixture")

    def test_units_and_short_list(self):
        self.assertIn("Debt / equity = 145.00%", self.ask("What's AAPL's leverage?")["text"])
        self.assertIn("Short in this selection: MSFT.", self.ask("Which stocks are short?")["text"])

    def test_unsupported_scope(self):
        for question in ("What was AAPL's ROA in 2020?", "What year was Peter Lynch born?", "What is a dividend yield?",
                         "Is IBM short?", "What's TSLA's sales yield?",
                         "What is AAPL's price to earnings ratio?", "What's the latest share price of AAPL?"):
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assertEqual(answer["mode"], "abstained")
                self.assertFalse(answer["sources"])
        answer = self.ask("What's JNJ's operating margin?")
        self.assertIn("No data in snapshot", answer["text"])

    def test_partial_requests_and_exact_observation_date(self):
        answer = self.ask("What are AAPL's PEG and ROA?")
        self.assertEqual(answer["mode"], "abstained")
        self.assertIn("peg", answer["text"].lower())
        dated = {"AAPL": dict(self.portfolio["AAPL"], **{"As of": "2024-01-12"})}
        answer = self.bot.ask("What was AAPL's ROA on 2024-01-12?", dated)
        self.assertIn("22.52%", answer["text"])
        self.assertEqual(self.bot.ask("What was AAPL's ROA on 2024-01-11?", dated)["mode"], "abstained")

    def test_source_metadata_aliases_and_conflicting_dates(self):
        row = {"Operating margin": "21.00%", "as_of": "2024-06-30", "source": "Uploaded"}
        query = "What was AAPL's operating margin on 2024-06-30?"
        reply = self.bot.ask(query, {"AAPL": row})
        self.assertIn("21.00%", reply["text"])
        self.assertEqual(reply["sources"][0]["source"], "Uploaded")
        self.assertEqual(self.bot.ask(query, {"AAPL": dict(row, **{"As of": "2020-06-30"})})["mode"], "abstained")

    def test_current_portfolio_only(self):
        self.assertIn("AAPL.", self.ask("List the long candidates")["text"])
        other = self.bot.ask("List the long candidates", {"MSFT": self.portfolio["MSFT"]})
        self.assertIn("Long in this selection: none.", other["text"])
        self.assertNotIn("AAPL", other["text"])

    def test_evidence_must_support_the_specific_subject_and_attribution(self):
        unsupported = (
            "How does Buffett use PEG?", "What did Warren Buffett say about Apple's operating margin?",
            "How does Benjamin Graham assess sales yield?", "What are Peter Lynch’s six stock categories?",
            "Tell me Peter Lynch's date of birth.", "What is Peter Lynch's opinion of bitcoin?",
            "What did Lynch pay for Apple?", "What was Peter Lynch's purchase price for AAPL?",
            "Did Peter Lynch recommend using ROA?", "Who was Peter Lynch's mentor?",
        )
        for question in unsupported:
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assertEqual(answer["mode"], "abstained")
                self.assertEqual(answer["sources"], [])
        for question, source in [
            ("How does Peter Lynch assess cyclicals?", "K15"),
            ("What did Peter Lynch say about market saturation?", "K14"),
            ("What does PEG compare?", "K02"),
            ("What is Apple's operating margin?", "S-AAPL"),
        ]:
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assertEqual(answer["sources"][0]["id"], source)

    def test_dotted_symbol_and_ambiguous_field(self):
        qualified = dict(self.portfolio["AAPL"], Price="$400.00")
        rows = {"BRK.B": qualified, "BRK": self.portfolio["AAPL"]}
        answer = self.bot.ask("What is BRK.B's share price?", rows)
        self.assertEqual(["BRK.B"], answer["trace"]["tickers"])
        self.assertIn("$400.00", answer["text"])
        absent = self.bot.ask("What is BRK.B's share price?", {"BRK": rows["BRK"]})
        self.assertEqual(absent["trace"]["decision"], "abstained")
        self.assertIn("BRK.B", absent["text"])
        for key, value in [("ROA", "99%"), ("Return on assets", "$22.52"), ("Return on assets", "")]:
            row = dict(self.portfolio["AAPL"], **{key: value})
            self.assertEqual(self.bot.ask("AAPL ROA?", {"AAPL": row})["mode"], "abstained")

    def test_altered_or_unrelated_reading_cannot_be_published(self):
        note = dict(self.bot.index.search("What is PEG?")[0])
        with patch.object(self.bot.index, "search", return_value=[dict(note, text="An invented formula.")]):
            rejected = self.ask("What is PEG?")
            self.assertEqual(rejected["trace"]["decision"], "abstained")
            self.assertNotIn("invented", rejected["text"])
        unrelated = self.bot.index.search("How should I judge balance sheet resilience?")
        with patch.object(self.bot.index, "search", return_value=unrelated):
            self.assertEqual(self.ask("What is PEG?")["mode"], "abstained")
        self.assertEqual(self.ask("WHAT IS TSLA'S ROA?")["mode"], "abstained")

    def test_unbound_passage_cannot_be_published(self):
        from desk_evidence import Evidence, EvidencePacket, Piece, render_answer
        row = Evidence("A", "Title", "The recorded fact.", "Source")
        altered = EvidencePacket((row,), (Piece("A", "Something else."),), (1,))
        with self.assertRaisesRegex(ValueError, "cannot be located"):
            render_answer(altered, (1,), {})
        valid = EvidencePacket.from_records([row])
        with self.assertRaisesRegex(ValueError, "required evidence"):
            render_answer(valid, (), {})

    def test_snapshot_mismatch_and_trace(self):
        mixed = dict(self.portfolio, MSFT=dict(self.portfolio["MSFT"], **{"As of":"2025-11-30"}))
        refused = self.bot.ask("Compare operating margins for Apple and Microsoft.", mixed)
        self.assertEqual(refused["mode"], "abstained")
        fresh = self.ask("Compare operating margins for Apple and Microsoft.")
        self.assertEqual(fresh["trace"]["decision"], "accepted")
        self.assertNotEqual(fresh["trace"]["snapshot_sha256"], refused["trace"]["snapshot_sha256"])
        self.assertEqual(fresh["trace"]["required_positions"], [1, 2, 3])


if __name__ == "__main__":
    unittest.main()

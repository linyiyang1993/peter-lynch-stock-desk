"""Offline tests for ranked recall and evidence attribution in the source notes."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from assistant_engine import LynchAssistant


class NoteEvidenceTests(unittest.TestCase):
    def bot_with_notes(self, *notes):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "notes.jsonl"
        rows = [dict(id=f"K{i}", title=title, aliases=aliases, text=text, source="Test passage")
                for i, (title, aliases, text) in enumerate(notes, 1)]
        path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        return LynchAssistant(notes_path=path)

    def test_body_only_recall_and_publication(self):
        bot = LynchAssistant()
        q = "What can a familiar product suggest?"
        self.assertEqual(bot.index.search(q)[0]["id"], "K01")
        self.assertEqual(bot.ask(q)["sources"][0]["id"], "K01")

    def test_biography_is_answerable_when_the_note_contains_it(self):
        bot = self.bot_with_notes(
            ("Interview excerpt", [], "Rowan Vale was born in Cedar Bay."),
            ("Alumni bulletin", [], "Morgan Shaw graduated in 1974."),
        )
        self.assertIn("Cedar Bay", bot.ask("Where was Rowan Vale born?")["text"])
        self.assertIn("1974", bot.ask("When did Morgan Shaw graduate?")["text"])
        self.assertEqual(bot.ask("When was Rowan Vale born?")["mode"], "abstained")

    def test_definitions_cannot_supply_another_sources_attribution(self):
        bot = self.bot_with_notes(
            ("Investment interview", [], "Nora Lane discusses diversification."),
            ("Accounts receivable", ["receivables"], "Receivables track outstanding customer payments."),
            ("Two speakers", [], "Nora Lane discusses diversification. Mason Kent discusses inflation."),
        )
        self.assertFalse(bot.ask("According to Nora Lane, what are receivables?")["sources"])
        self.assertFalse(bot.ask("According to Nora Lane, what is inflation?")["sources"])
        self.assertTrue(bot.ask("What are receivables?")["sources"])

    def test_stock_quote_does_not_attach_an_unrelated_formula(self):
        bot = LynchAssistant()
        answer = bot.ask("What is Apple's share price?", {"AAPL": {"Price": "$24.00"}})
        self.assertEqual([source["id"] for source in answer["sources"]], ["S-AAPL"])
        self.assertFalse(bot.ask("How do ROA and PEG compare?")["sources"])
        self.assertIn("K14", [s["id"] for s in bot.ask(
            "According to Peter Lynch, what is market saturation?")["sources"]])


if __name__ == "__main__":
    unittest.main()

"""Widget integration checks for the notebook's interactive entry point."""
from datetime import datetime, timezone
import unittest

from market import DEFAULT_SYMBOLS, csv_template
from ui import Dashboard


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.desk = Dashboard()

    def select(self, tags):
        self.desk.tags.value = tags
        self.desk.apply.click()

    def upload(self, csv):
        data = csv.encode()
        # FileUpload uses a tuple of file metadata dictionaries in ipywidgets 8.
        self.desk.upload.value = ({"name": "peers.csv", "type": "text/csv", "size": len(data),
                                   "content": memoryview(data), "last_modified": datetime.now(timezone.utc)},)

    def test_selection_rebuilds_screen_and_chat(self):
        desk = self.desk
        self.assertEqual(desk.selected, DEFAULT_SYMBOLS)
        self.assertIn("No data in snapshot", desk.overview.value)
        desk.samples.value = "What is AAPL's operating margin?"
        desk.ask.click()
        self.assertIn(desk.evidence["AAPL"]["Operating margin"], desk.chat_view.value)
        self.assertIn("S-AAPL", desk.chat_view.value)
        desk.add_symbols.value = "NEWTICK, AAPL"
        self.select(["amzn", "AAPL"])
        self.assertEqual(desk.add_symbols.value, "")
        self.assertEqual(desk.selected, ("AMZN", "AAPL", "NEWTICK"))
        self.assertEqual(desk.chat_view.value, "")
        self.assertEqual(desk.evidence["NEWTICK"]["Screen"], "Unrated")
        self.assertEqual(desk.result.longs, ())
        desk.question.value = "What is MSFT's operating margin?"
        desk.ask.click()
        self.assertIn("abstained", desk.chat_view.value)
        self.assertNotIn("S-MSFT", desk.chat_view.value)

    def test_upload_is_atomic_and_reset_restores_course(self):
        desk = self.desk
        self.upload(csv_template() + "LOCAL,2024-03-31,Fixture <company>,50,20,0.1,0.2\n")
        self.assertEqual(desk.selected, ("LOCAL",))
        self.assertIn("Fixture &lt;company&gt;", desk.overview.value)
        self.assertEqual(desk.evidence["LOCAL"]["Operating margin"], "20.00%")
        self.assertNotIn("AAPL", desk.evidence)
        self.upload("foo,bar\na,b\n")
        self.assertIn("CSV could not be loaded", desk.notice.value)
        self.assertEqual(desk.selected, ("LOCAL",))
        desk.reset.click()
        self.assertEqual(desk.selected, DEFAULT_SYMBOLS)
        self.assertNotIn("LOCAL", desk.evidence)

    def test_workbook_source_tracks_success_and_preserves_previous_chat_on_failure(self):
        from assistant_engine import LynchAssistant
        from test_workbook import make_workbook

        question = "When was Peter Lynch born?"
        data = make_workbook([[question, "January 19, 1944.", "Biography"]])
        desk = Dashboard(assistant=LynchAssistant(workbook=data))
        self.assertIn("1 indexed row", desk.workbook_status.value)
        desk.question.value = "What is PEG?"
        desk.ask.click()
        self.assertTrue(desk.history)

        def upload(name, raw):
            desk.workbook_upload.value = ({"name": name, "type": "", "size": len(raw),
                                           "content": memoryview(raw),
                                           "last_modified": datetime.now(timezone.utc)},)

        upload("Lynch & team.xlsx", data)
        self.assertIn("Lynch &amp; team.xlsx", desk.workbook_status.value)
        self.assertEqual((desk.history, desk.chat_view.value, desk.question.value), ([], "", ""))
        desk.question.value = question
        desk.ask.click()
        self.assertIn("January 19, 1944.", desk.chat_view.value)
        self.assertIn("W1-R2", desk.chat_view.value)
        active_bot, active_answer = desk.bot, desk.chat_view.value
        upload("Broken.xlsx", b"invalid workbook")
        self.assertIs(desk.bot, active_bot)
        self.assertIn("Lynch &amp; team.xlsx", desk.workbook_status.value)
        self.assertIn("Could not load Broken.xlsx", desk.workbook_error.value)
        self.assertEqual(desk.chat_view.value, active_answer)
        self.assertEqual(desk.workbook_upload.value, ())

    def test_screen_explanation_matches_active_cluster(self):
        desk = self.desk
        question = "Why is AAPL a short candidate?"
        answer = desk.bot.ask(question, desk.evidence, desk.known)
        self.assertIn("Cluster rank = 4", answer["text"])
        self.assertIn("Value score = " + desk.evidence["AAPL"]["Value score"], answer["text"])
        self.assertIn("Quality score = " + desk.evidence["AAPL"]["Quality score"], answer["text"])
        self.select(["AAPL", "MSFT"])
        after = desk.bot.ask(question, desk.evidence, desk.known)
        self.assertNotEqual(answer["trace"]["portfolio_evidence_sha256"], after["trace"]["portfolio_evidence_sha256"])
        self.assertIn("Unrated", after["text"])
        self.assertNotIn("Cluster rank = 4", after["text"])

    def test_failed_edits_and_empty_model_preserve_valid_state(self):
        desk = self.desk
        self.select([])
        self.assertEqual(desk.selected, DEFAULT_SYMBOLS)
        self.assertIn("at least one", desk.notice.value)
        self.select(["BAD?"])
        self.assertIn("Invalid ticker", desk.notice.value)
        self.assertEqual(desk.selected, DEFAULT_SYMBOLS)
        desk.backend.value = "ollama"
        desk.question.value = "What is PEG?"
        desk.ask.click()
        self.assertIn("installed Ollama model", desk.chat_notice.value)
        self.assertFalse(desk.ask.disabled)


if __name__ == "__main__":
    unittest.main()

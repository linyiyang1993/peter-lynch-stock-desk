"""Widget integration checks for the notebook's interactive entry point."""
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assistant_engine import LynchAssistant
from market import DEFAULT_SYMBOLS, csv_template
from ui import Dashboard, snapshot_html


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.desk = Dashboard(assistant=LynchAssistant())

    def test_default_workbook_prefers_local_and_package_files_to_managed_copy(self):
        from hashlib import sha256
        from test_workbook import make_workbook

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            managed = folder / "scratch" / "Peter Lynch Data.xlsx"
            managed.parent.mkdir()
            updated = folder / "Peter Lynch Data (1).xlsx"
            legacy = folder / "Peter Lynch Data.xlsx"
            package = folder / "package" / "Peter Lynch Data (1).xlsx"
            data = folder / "data" / legacy.name
            package.parent.mkdir()
            data.parent.mkdir()
            for path, answer in ((managed, "Managed edition."), (updated, "Updated edition."), (legacy, "Earlier edition."),
                                 (package, "Packaged edition."), (data, "Repository edition.")):
                path.write_bytes(make_workbook([["Which edition is this?", answer, "Course"]]))
            with (patch("ui.COURSE_WORKBOOK", managed), patch("ui.PACKAGE_DATA", package.parent),
                  patch("ui.Path.cwd", return_value=folder)):
                for path in (updated, legacy, data, package, managed):
                    with self.subTest(source=path):
                        desk = Dashboard()
                        self.assertEqual(desk.bot.workbook.digest, sha256(path.read_bytes()).hexdigest())
                        self.assertIn(path.name, desk.workbook_status.value)
                        path.unlink()
                self.assertIsNone(Dashboard().bot.workbook)

    def test_failed_managed_workbook_allows_explicit_recovery(self):
        from test_workbook import make_workbook

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            managed = folder / "scratch" / "Peter Lynch Data.xlsx"
            managed.parent.mkdir()
            managed.write_bytes(b"Damaged managed file")
            raw = make_workbook([["Which edition is this?", "Manually chosen edition.", "Course"]])
            with (patch("ui.COURSE_WORKBOOK", managed), patch("ui.PACKAGE_DATA", folder),
                  patch("ui.Path.cwd", return_value=folder)):
                desk = Dashboard()
                self.assertIsNone(desk.bot.workbook)
                self.assertIn("Could not load Peter Lynch Data.xlsx", desk.workbook_error.value)
                desk.workbook_upload.value = ({"name": "My copy.xlsx", "type": "", "size": len(raw),
                                               "content": memoryview(raw), "last_modified": datetime.now(timezone.utc)},)
                self.assertEqual(desk.bot.workbook.name, "My copy.xlsx")
                self.assertEqual(desk.workbook_error.value, "")
                self.assertIn("Manually chosen edition.", desk.bot.ask("Which edition is this?")["text"])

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

    def test_inspector_selects_and_retains_an_available_symbol(self):
        desk = self.desk
        self.assertEqual(desk.details.value, "AAPL")
        self.assertIn("34.46%", desk.detail_view.value)
        desk.details.value = "MSFT"
        self.select(["AMZN", "MSFT", "AAPL"])
        self.assertEqual(desk.details.value, "MSFT")
        self.select(["AMZN", "AAPL"])
        self.assertEqual(desk.details.value, "AMZN")
        self.assertIn("Inspect AMZN", desk.detail_view.value)

    def test_builtin_examples_have_materials_and_citations_without_a_workbook(self):
        desk = self.desk
        self.assertIn("Stock snapshot loaded", desk.materials.value)
        self.assertIn("Reading notes loaded", desk.materials.value)
        self.assertIn("workbook not loaded", desk.workbook_status.value)
        for label, question in desk.samples.options[1:]:
            with self.subTest(question=question):
                desk.samples.value = question
                desk.ask.click()
                self.assertIn("Offline RAG", desk.history[0])
                self.assertRegex(desk.history[0], r"Evidence \([1-9]\d*\)")
                self.assertRegex(desk.history[0], r"\[S-[A-Z]+\]" if label.startswith("Stock") else r"\[K\d+\]")

    def test_static_preview_uses_the_injected_snapshot_universe(self):
        frame = self.desk.frame.loc[["AAPL", "MSFT"]].copy()
        desk = Dashboard(frame=frame, assistant=self.desk.bot)
        preview = snapshot_html(frame=frame)
        self.assertEqual(desk.selected, ("AAPL", "MSFT"))
        self.assertIn(desk.overview.value, preview)
        self.assertNotIn("AMGN", preview)
        self.assertNotIn("MSFT", snapshot_html(frame=frame, symbols=["AAPL"]))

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
        from test_workbook import make_workbook

        question = "When was Peter Lynch born?"
        data = make_workbook([[question, "January 19, 1944.", "Biography"]])
        class CourseAssistant(LynchAssistant):
            pass

        # The fitted reading index must stay usable even after the input file is removed.
        custom_note = dict(next(note for note in self.desk.bot.index.notes if note["id"] == "K02"),
                           source="Seminar edition of the PEG reading")
        with TemporaryDirectory() as directory:
            notes = Path(directory) / "seminar.jsonl"
            notes.write_text(json.dumps(custom_note) + "\n", encoding="utf-8")
            desk = Dashboard(assistant=CourseAssistant(notes, workbook=data))
        self.assertIn("1 indexed row", desk.workbook_status.value)
        self.assertIn("Indexed: 1 · Q", desk.workbook_status.value)
        desk.question.value = "What is PEG?"
        desk.ask.click()
        self.assertTrue(desk.history)

        def upload(name, raw):
            desk.workbook_upload.value = ({"name": name, "type": "", "size": len(raw),
                                           "content": memoryview(raw),
                                           "last_modified": datetime.now(timezone.utc)},)

        upload("Lynch & team.xlsx", data)
        self.assertIsInstance(desk.bot, CourseAssistant)
        self.assertIn("Lynch &amp; team.xlsx", desk.workbook_status.value)
        self.assertEqual((desk.history, desk.chat_view.value, desk.question.value), ([], "", ""))
        desk.question.value = "What is PEG?"
        desk.ask.click()
        self.assertIn("Seminar edition of the PEG reading", desk.chat_view.value)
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

    def test_failed_edits_and_empty_question_preserve_valid_state(self):
        desk = self.desk
        self.select([])
        self.assertEqual(desk.selected, DEFAULT_SYMBOLS)
        self.assertIn("at least one", desk.notice.value)
        self.select(["BAD?"])
        self.assertIn("Invalid ticker", desk.notice.value)
        self.assertEqual(desk.selected, DEFAULT_SYMBOLS)
        desk.question.value = "  "
        desk.ask.click()
        self.assertIn("Enter a question.", desk.chat_notice.value)
        self.assertFalse(desk.ask.disabled)


if __name__ == "__main__":
    unittest.main()

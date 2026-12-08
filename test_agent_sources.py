import unittest
from dataclasses import dataclass
from unittest.mock import Mock

from agent_sources import AgentSources
from desk_evidence import Evidence, render_answer


@dataclass
class Candidate:
    evidence: Evidence


class AgentSourcesTests(unittest.TestCase):
    def setUp(self):
        self.note = Evidence("K98", "Working capital", "First sentence. The second explains the risk.", "Teaching note")
        self.index = Mock(catalog={self.note.id: self.note})
        self.index.search.return_value = [self.note.__dict__]
        self.rows = {
            "CAT": {"Operating margin": "-6.25%", "Revenue growth": "3.00%", "Price": "$23.00",
                    "As of": "2025-03-31", "Source": "Class fixture"},
            "NKE": {"Operating margin": "8.25%", "Quick ratio": "1.200×", "Price": "$26.00",
                    "As of": "2025-03-31", "Source": "Class fixture"},
        }

    def test_model_can_select_a_later_note_sentence_without_an_opener(self):
        tools = AgentSources(self.index, None, self.rows)
        first = tools.search_notes("Working capital")
        second = tools.search_notes("An agent-generated rewrite")
        self.assertEqual(first, second)
        self.index.search.assert_called_with("An agent-generated rewrite", top_k=3)
        self.assertEqual(tools.packet().required_positions, ())
        selected = tools.selection([second[1]["position"]])
        reply = render_answer(tools.packet(), selected, "ollama", {})
        self.assertEqual(reply["text"], "The second explains the risk. [K98]")
        self.assertEqual([card["id"] for card in reply["sources"]], ["K98"])

    def test_workbook_includes_raw_candidates_and_conflicts_without_prepublication(self):
        rows = [Evidence(f"W2-R{i}", "How is this measured?", txt, f"Sheet 2, Row {i}")
                for i, txt in ((5, "One formula."), (6, "Another formula."))]
        book = Mock(catalog={doc.id: doc for doc in rows})
        book.search.return_value = [Candidate(doc) for doc in rows]
        tools = AgentSources(self.index, book, self.rows)
        found = tools.search_workbook("unusual wording")
        self.assertEqual([f["source_id"] for f in found], ["W2-R5", "W2-R6"])
        self.assertTrue(all(f["conflict"] for f in found))
        self.assertEqual(found, tools.search_workbook("another search"))
        self.assertEqual(AgentSources(self.index, None, {}).search_workbook("example"), [])

    def test_calculations_use_real_numeric_handles_and_publish_their_provenance(self):
        tools = AgentSources(self.index, None, self.rows)
        values = tools.search_snapshot("NKE and Caterpillar operating margin")
        left, right = sorted(values, key=lambda v: v["source_id"], reverse=True)
        self.assertEqual([left["source_id"], right["source_id"]], ["S-NKE", "S-CAT"])
        diff = tools.calculate("difference", left["position"], right["position"])
        self.assertEqual((diff["number"], diff["unit"]), ("14.5", "percentage points"))
        self.assertEqual(diff, tools.calculate("difference", left["position"], right["position"]))
        reply = render_answer(tools.packet(), tools.selection([diff["position"]]), "ollama", {})
        self.assertEqual({s["id"] for s in reply["sources"]}, {"S-CAT", "S-NKE", diff["source_id"]})
        self.assertIn("14.5 percentage points", reply["text"])
        comparison = tools.calculate("compare", left["position"], right["position"])
        self.assertIn(" > ", comparison["text"])

    def test_refuses_unseen_handles_unit_mismatch_and_inconsistent_dates(self):
        self.rows["CAT"]["As of"] = "2024-03-31"
        tools = AgentSources(self.index, None, self.rows)
        self.assertEqual(tools.search_snapshot("MSFT price"), [])
        self.assertEqual(tools.search_snapshot("QQQ price"), [])
        a, b = tools.search_snapshot("CAT and NKE operating margin")
        with self.assertRaisesRegex(ValueError, "different dates"):
            tools.calculate("difference", a["position"], b["position"])
        cash = tools.search_snapshot("CAT price")[0]
        with self.assertRaisesRegex(ValueError, "incompatible units"):
            tools.calculate("difference", a["position"], cash["position"])
        for pos in (True, 55, "$3", 1.0):
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                tools.calculate("ratio", pos, cash["position"])

    def test_broad_snapshot_rewrite_uses_original_metrics_and_never_offers_a_catalog_as_evidence(self):
        tools = AgentSources(self.index, None, self.rows, "Compare CAT and NKE operating margins.")
        values = tools.search_snapshot("Caterpillar vs Nike")
        self.assertEqual([v["source_id"] for v in values], ["S-CAT", "S-NKE"])
        self.assertTrue(all("Operating margin =" in v["text"] for v in values))
        prices = tools.search_snapshot("NKE price")
        self.assertEqual([v["number"] for v in prices], ["26"])

        tools = AgentSources(self.index, None, self.rows, "NKE overview")
        self.assertEqual(tools.search_snapshot("NKE"), [])
        self.assertIn("Quick ratio", tools.snapshot_hint)
        self.assertIn("Quick ratio", tools.snapshot_fields)
        self.assertIsNone(tools.packet())
        self.assertEqual(tools.search_snapshot("NKE historical EPS"), [])
        self.assertIn("date series unavailable", tools.snapshot_hint)

    def test_snapshot_metric_rewrite_respects_original_ticker_and_shared_field_nouns(self):
        self.rows["NKE"]["Current ratio"] = "2.000×"
        tools = AgentSources(self.index, None, self.rows, "For NKE, check the current and quick ratios.")
        values = tools.search_snapshot("Nike")
        self.assertEqual({v["number"] for v in values}, {"1.2", "2"})
        self.assertEqual([r["source_id"] for r in tools.search_snapshot("price")], ["S-NKE"])

    def test_metric_forms_use_column_labels_existing_aliases_and_the_longest_phrase(self):
        self.rows["NKE"].update({"Return on assets": "4.10%", "Return on equity": "8.20%",
                                 "Operating cash flow": "$40", "Profit margin": "2.30%"})
        tools = AgentSources(self.index, None, self.rows)
        for query, number in [("returns on assets", "4.1"), ("return on asset", "4.1"),
                              ("returns on equities", "8.2"), ("ROE", "8.2"),
                              ("operating cash flows", "40"), ("net margins", "2.3")]:
            with self.subTest(query=query):
                result = tools.search_snapshot("NKE " + query)
                self.assertEqual([r["number"] for r in result], [number])
        self.assertEqual(tools.search_snapshot("NKE price-to-earnings"), [])
        self.assertIn("Price", tools.snapshot_fields)
        self.assertEqual(tools.search_snapshot("NKE share prices")[0]["number"], "26")
        self.assertEqual(tools.snapshot_fields, [])

    def test_user_quantities_are_separate_from_evidence_and_attached_to_derivations(self):
        tools = AgentSources(self.index, None, self.rows, "Express 2.75 times as a percent; compare it to 5%.")
        question = tools.question_values()
        self.assertEqual([(v["number"], v["unit"]) for v in question], [("2.75", "multiple"), ("5", "percent")])
        with self.assertRaisesRegex(ValueError, "only support a calculation"):
            tools.selection([question[0]["position"]])
        percent = tools.calculate("as_percent", question[0]["position"])
        self.assertEqual(percent["number"], "275")
        gap = tools.calculate("difference", percent["position"], question[1]["position"])
        plan = tools.selection([gap["position"]])
        self.assertEqual(set(plan["sentences"]), {percent["position"], gap["position"], 1, 2})
        self.assertEqual(gap["number"], "270")
        with self.assertRaises(ValueError):
            tools.selection([-1])
        other = AgentSources(self.index, None, self.rows)
        self.assertIsNone(other.packet())

    def test_division_by_zero_and_search_with_no_valid_query_are_actionable(self):
        tools = AgentSources(self.index, None, self.rows, "Compare 1.25 times with 0 times")
        left, zero = tools.question_values()
        with self.assertRaisesRegex(ValueError, "Division by zero"):
            tools.calculate("ratio", left["position"], zero["position"])
        with self.assertRaisesRegex(ValueError, "query"):
            tools.search_notes(" ")


if __name__ == "__main__":
    unittest.main()

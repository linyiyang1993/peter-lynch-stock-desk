"""New-source evidence checks for dense retrieval, adjoining questions and contradictory facts."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from desk_evidence import Evidence
from workbook_evidence import assess, consistent
from workbook_index import WorkbookCandidate
from workbook_semantic import ASSETS, LocalSemanticModels, local_models


def candidate(identifier, question, answer, score=.84):
    item = Evidence(identifier, question, answer, f"Course workbook · Test sheet!{identifier}")
    return WorkbookCandidate(item, score, .18, .16, .2, .33, False, .88, 6.0, 2.1, .22)


def judge(question, proposals):
    return assess(question, proposals, {p.evidence.id: p.evidence for p in proposals})


class NeuralEvidenceChecks(unittest.TestCase):
    def test_nearby_questions_about_different_mechanisms_do_not_conflict(self):
        query = "Why could the museum stay open during the power outage?"
        main = candidate("W1-R2", "Why can the museum open its doors despite a power outage?",
                         "Its own generator keeps the lights and alarms working even without grid power.")
        other = candidate("W1-R3", "Why could the museum open earlier once an extra attendant arrived?",
                          "A second attendant reduces the time spent inspecting exhibits.", .83)
        result = judge(query, [main, other])
        self.assertEqual(result.status, "supported")
        self.assertEqual([r.id for r in result.fallback_rows], ["W1-R2"])
        self.assertEqual([r.id for r in result.rows], ["W1-R2"])

    def test_conflicting_answers_about_same_quantity_or_date_are_rejected(self):
        for q, a, b in [
            ("What weight did the shipment have?", "It weighed 7 pounds.", "It weighed 7 kilograms."),
            ("Which year did the transfer take place?", "The transfer occurred in 2018.", "It occurred in 2019."),
            ("At what prices did Mira buy and sell the ticket?",
             "Mira bought it for $8 and sold it for $13.", "Mira bought it for $13 and sold it for $8."),
        ]:
            with self.subTest(q=q):
                result = judge(q, [candidate("W1-R2", q, a), candidate("W1-R3", q, b)])
                self.assertEqual(result.status, "ambiguous")
        self.assertTrue(consistent("The parcel weighs 7 kg.", "The parcel weighs 7 kilograms."))

    def test_embedding_similarity_cannot_authorize_a_claim(self):
        unrelated = candidate("W1-R2", "How was the chart printed?", "The printer used black ink.")
        weak = WorkbookCandidate(unrelated.evidence, .98, .1, .1, .2, .9, False, .98, -3, -2, .18)
        self.assertEqual(judge("Who designed the museum roof?", [weak]).status, "unsupported")

    def test_reversed_roles_remain_unsupported_even_with_high_model_scores(self):
        row = candidate("W1-R2", "Which parcel did Alma send to Bruno?", "The brass key.")
        self.assertEqual(judge("Which parcel did Bruno send to Alma?", [row]).status, "unsupported")

    def test_missing_models_require_no_network_to_use_the_lexical_path(self):
        with TemporaryDirectory() as empty, patch.dict("os.environ", {"LYNCH_SEMANTIC_DIR": empty}):
            self.assertIsNone(local_models())

    def test_cached_weights_with_base_dependencies_keep_lexical_retrieval_available(self):
        with patch("workbook_semantic.artifacts", return_value=[]), \
             patch("workbook_semantic._load", side_effect=ModuleNotFoundError(name="onnxruntime")):
            self.assertIsNone(local_models())

    def test_cached_embeddings_follow_mapped_answers_and_row_order(self):
        first = [Evidence(str(i), f"Question {i}?", "First column", "Sheet") for i in range(128)]
        second = [Evidence(row.id, row.title, "Other column", row.source) for row in first]
        matrices = [np.full((128, 384), i, dtype=np.float32) for i in range(4)]
        models = LocalSemanticModels.__new__(LocalSemanticModels)
        with TemporaryDirectory() as cache, patch.dict("os.environ", {"LYNCH_INDEX_CACHE": cache}), \
                patch.object(models, "encode", side_effect=matrices[1:]) as encode:
            # An old cache has the right shape but cannot identify the selected columns.
            legacy = f"same-file-{ASSETS['encoder'][3][:12]}-title-answer-256-v1.npy"
            np.save(Path(cache) / legacy, matrices[0])
            for rows, expected in [(first, 1), (second, 2), (second[::-1], 3), (first, 1)]:
                np.testing.assert_array_equal(models.corpus(rows, "same-file"), matrices[expected])
            self.assertEqual(encode.call_count, 3)

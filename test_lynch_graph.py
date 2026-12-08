"""Contract tests for the read-only workflow and its release01 citation branches."""
import asyncio
from dataclasses import replace
from hashlib import sha256
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from langchain_core.tracers.langchain import LangChainTracer
from langgraph.graph import END, START
from langsmith import tracing_context
from langsmith.utils import get_env_var, tracing_is_enabled

import fva_parallel
from desk_evidence import Evidence, EvidencePacket, Piece
from lynch_graph import (PARALLEL_FILE_SHA256, SOURCE_COMMIT, compile_desk_graph, invoke_desk,
                         project_citation_cards)


class StockDeskGraphTests(unittest.TestCase):
    def test_local_desk_and_standalone_citations_ignore_configured_tracing(self):
        def stage(state):
            self.assertFalse(tracing_is_enabled())
            return state

        graph = compile_desk_graph(intake=stage, read=stage, cards=stage,
                                   publish=lambda s: {**s, "reply": {"trace": {}}})
        packet = EvidencePacket.from_records([Evidence("W1-R2", "Where?", "Bristol.", "Seminar!2")])

        async def notebook():
            return project_citation_cards(packet, (1,))

        # Exercise both thread paths. Stub tracer creation so a regression can
        # never contact LangSmith from a machine with real credentials.
        with (patch.dict(os.environ, {"LANGSMITH_TRACING": "true", "LANGCHAIN_TRACING_V2": "true"}),
              patch.object(LangChainTracer, "__init__", side_effect=AssertionError("unexpected tracer")) as tracer,
              tracing_context(enabled=True)):
            get_env_var.cache_clear()
            self.addCleanup(get_env_var.cache_clear)
            invoke_desk(graph, {"question": "Where?"})
            self.assertEqual(project_citation_cards(packet, (1,))[0]["text"], "Bristol.")
            self.assertEqual(asyncio.run(notebook())[0]["text"], "Bristol.")
            tracer.assert_not_called()
            self.assertTrue(tracing_is_enabled())

    def test_compiled_route_and_per_invocation_node_trace(self):
        def stage(name):
            def run(s):
                return {**s, "executed": s.get("executed", []) + [(name, s["question"])]}
            return run

        def publish(s):
            return {**s, "reply": {"text": s["question"], "trace": {}}}

        graph = compile_desk_graph(intake=stage("i"), read=stage("r"), cards=stage("c"), publish=publish)
        route = [START, "intake", "read", "cards", "publish", END]
        edges = {(edge.source, edge.target) for edge in graph.get_graph().edges}
        self.assertEqual(edges, set(zip(route, route[1:])))
        for question in ("first", "second"):
            result = invoke_desk(graph, {"question": question})
            self.assertEqual(result["executed"], [(stage, question) for stage in ("i", "r", "c")])
            self.assertEqual(result["reply"]["trace"]["graph_nodes"], route[1:-1])
            self.assertEqual(result["reply"]["trace"]["graph_source_commit"], SOURCE_COMMIT)

    def test_frozen_fan_out_preserves_input_order_under_out_of_order_completion(self):
        self.assertEqual(sha256(Path(fva_parallel.__file__).read_bytes()).hexdigest(), PARALLEL_FILE_SHA256)

        async def check():
            release = asyncio.Event()
            completed = []

            async def run(item):
                if item == "first":
                    await asyncio.wait_for(release.wait(), timeout=5)
                else:
                    release.set()
                completed.append(item)
                return item.upper()

            ordered = await fva_parallel.run_branches("check", ["first", "second"], run)
            self.assertEqual(completed, ["second", "first"])
            self.assertEqual(ordered, ["FIRST", "SECOND"])

        asyncio.run(check())

    def test_source_binding_in_notebook_and_terminal(self):
        records = [Evidence("K1", "First", "First sentence. Second sentence.", "Lecture"),
                   Evidence("K2", "Other", "Unselected.", "Lecture"),
                   Evidence("S-XYZ", "XYZ", "XYZ margin = 10%.", "Snapshot")]
        packet = EvidencePacket.from_records(records)

        def check():
            trace = {}
            result = project_citation_cards(packet, (4, 1, 2), trace=trace)
            self.assertEqual([r["id"] for r in result], ["K1", "S-XYZ"])
            self.assertEqual(result[1]["source"], "Snapshot")
            self.assertEqual(trace["citation_checks"], ["K1", "S-XYZ"])

        async def notebook():
            check()

        check()
        asyncio.run(notebook())
        for piece in (Piece("K1", "Invented."), Piece("missing", "First sentence.")):
            broken = replace(packet, pieces=(piece,))
            with self.subTest(piece=piece), self.assertRaises(ValueError):
                project_citation_cards(broken, (1,))

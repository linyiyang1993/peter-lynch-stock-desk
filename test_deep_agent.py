"""Exercise the actual compiled Deep Agent against controlled local Ollama responses."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from threading import Thread
import unittest
from unittest.mock import patch

from langchain_core.tracers.langchain import LangChainTracer
from langsmith import tracing_context

from lynch_deep_agent import run_deep_agent


@contextmanager
def ollama(dialog, show=None):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            if self.path == "/api/show":
                reply = show if show is not None else {"model_info": {"name": "fixture"},
                                                       "capabilities": ["tools", "completion"]}
            else:
                message = dialog.pop(0)
                reply = {"model": "fixture", "created_at": "2025-01-01T00:00:00Z",
                         "message": {"role": "assistant", "content": "", **message},
                         "done": True, "done_reason": "stop"}
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, {"LYNCH_OLLAMA_PORT": str(server.server_port)}):
                yield requests
        finally:
            server.shutdown()
            thread.join()


def response(**fields):
    return {"content": json.dumps(fields)}


def plan(source, query, *, math=False):
    return response(searches=[{"source": source, "query": query}], needs_calculation=math)


class Sources:
    def __init__(self):
        self.calls = []

    def question_values(self):
        return []

    def search_notes(self, query):
        self.calls.append(("notes", query))
        return []

    def search_workbook(self, query):
        self.calls.append(("workbook", query))
        return [{"position": 1, "source_id": "W1-R2", "title": "Seminar location", "text": "Bristol."}]

    def search_snapshot(self, query):
        self.calls.append(("snapshot", query))
        return [{"position": 2, "source_id": "S-A", "title": "Alpha", "text": "Cost 7", "number": "7"},
                {"position": 3, "source_id": "S-B", "title": "Beta", "text": "Cost 4", "number": "4"}]

    def calculate(self, operation, left, right):
        self.calls.append((operation, left, right))
        if operation != "difference" or (left, right) != (2, 3):
            raise ValueError("Incompatible operands.")
        return {"position": 4, "source_id": "D-1", "title": "difference", "text": "7 minus 4 = 3", "number": "3"}


class DeepAgentTests(unittest.TestCase):
    def test_agent_rewrites_an_empty_query_and_cites_the_result(self):
        sources = Sources()
        trace = {}
        claims = [{"text": "The seminar was in Bristol.", "positions": [1]}]
        dialog = [plan("notes", "presentation venue"), plan("workbook", "seminar location"),
                  response(action="answer"), response(claims=claims)]
        with (ollama(dialog) as requests, tracing_context(enabled=True),
              patch.object(LangChainTracer, "__init__", side_effect=AssertionError("unexpected tracer")) as tracer):
            result = run_deep_agent("fixture", "Where was the seminar?", sources, trace=trace)
            tracer.assert_not_called()
        self.assertEqual(sources.calls, [("notes", "presentation venue"), ("workbook", "seminar location")])
        self.assertEqual(result, {"sentences": [1], "claims": claims})
        runtime = trace["deep_agent"]
        self.assertTrue(runtime["completed"])
        self.assertEqual(runtime["tool_names"], ["research", "research", "answer"])
        self.assertEqual(runtime["model_requests"], 4)
        self.assertEqual(runtime["source_queries"][0]["positions"], [])
        final = requests[-1][1]
        self.assertIn("Bristol.", final["messages"][-1]["content"])
        self.assertFalse(any(body.get("tools") for _, body in requests))

    def test_multisource_plan_and_calculator_use_model_supplied_operands(self):
        sources = Sources()
        trace = {}
        searches = [{"source": "workbook", "query": "materials"},
                    {"source": "snapshot", "query": "Alpha and Beta cost"}]
        claims = [{"text": "Alpha costs 3 more.", "positions": [4]}]
        dialog = [response(searches=searches, needs_calculation=True), response(action="calculate"),
                  response(operation="difference (signed numerical gap, left minus right)",
                           left="2 [S-A] Cost 7", right="3 [S-B] Cost 4"), response(action="answer"),
                  response(claims=claims)]
        with ollama(dialog):
            result = run_deep_agent("fixture", "What is the cost difference?", sources, trace=trace)
        self.assertEqual(result, {"sentences": [4], "claims": claims})
        self.assertEqual(sources.calls, [("workbook", "materials"), ("snapshot", "Alpha and Beta cost"),
                                         ("difference", 2, 3)])
        self.assertEqual(trace["deep_agent"]["steps"][1]["position"], 4)

    def test_identical_calculation_is_not_executed_twice(self):
        sources = Sources()
        trace = {}
        calculation = response(operation="difference (signed numerical gap, left minus right)",
                               left="2 [S-A] Cost 7", right="3 [S-B] Cost 4")
        dialog = [plan("snapshot", "cost of Alpha and Beta", math=True),
                  response(action="calculate"), calculation, response(action="calculate"), calculation,
                  response(action="answer"), response(claims=[{"text": "", "positions": [4]}])]
        with ollama(dialog) as requests:
            result = run_deep_agent("fixture", "Cost difference?", sources, trace=trace)
        self.assertEqual(result["sentences"], [4])
        self.assertEqual(sources.calls.count(("difference", 2, 3)), 1)
        self.assertIn("already tried", trace["deep_agent"]["steps"][-2]["error"])
        after_repeat = requests[-2][1]["format"]["properties"]["action"]["enum"]
        self.assertNotIn("calculate", after_repeat)

    def test_echoed_no_hit_query_gets_a_model_selected_untried_route(self):
        trace = {}
        sources = Sources()
        dialog = [plan("notes", "seminar"), plan("notes", "seminar"), response(retry="Search workbook"),
                  response(action="answer"), response(claims=[{"text": "", "positions": [1]}])]
        with ollama(dialog):
            result = run_deep_agent("fixture", "Where was the seminar?", sources, trace=trace)
        self.assertEqual(sources.calls, [("notes", "seminar"), ("workbook", "seminar")])
        self.assertEqual(result["sentences"], [1])
        self.assertEqual(trace["deep_agent"]["query_repairs"][0]["choice"], "Search workbook")

    def test_unsourced_prose_cannot_become_a_selection(self):
        trace = {}
        with ollama([{"content": "Definitely London."}]):
            with self.assertRaisesRegex(RuntimeError, "JSONDecodeError"):
                run_deep_agent("fixture", "Where?", Sources(), trace=trace)
        self.assertEqual(trace["deep_agent"]["tool_names"], [])
        self.assertFalse(trace["deep_agent"]["service_failure"])

    def test_empty_searches_allow_an_explicit_abstention(self):
        trace = {}
        dialog = [plan("notes", "day"), plan("notes", "date"), response(action="answer"), response(claims=[])]
        with ollama(dialog):
            result = run_deep_agent("fixture", "When?", Sources(), trace=trace)
        self.assertEqual(result, {"sentences": []})
        self.assertTrue(trace["deep_agent"]["completed"])

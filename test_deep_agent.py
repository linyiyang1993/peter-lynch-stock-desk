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
from langsmith.run_helpers import get_tracing_context

from desk_evidence import Evidence, EvidencePacket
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


def tool_call(name, args):
    return {"tool_calls": [{"function": {"name": name, "arguments": args}}]}


class DeepAgentTests(unittest.TestCase):
    def test_runtime_executes_lookup_and_selection_in_order(self):
        calls = []

        def retrieve():
            self.assertIs(get_tracing_context()["enabled"], False)
            calls.append("read")
            return EvidencePacket.from_records([
                Evidence("W1-R2", "Where was the seminar?", "Bristol.", "Seminar!2")
            ])

        trace = {}
        dialog = [tool_call("lookup_evidence", {}), tool_call("select_evidence", {"positions": [1]})]
        with (ollama(dialog) as requests, tracing_context(enabled=True),
              patch.object(LangChainTracer, "__init__", side_effect=AssertionError("unexpected tracer")) as tracer):
            plan = run_deep_agent("fixture", "Where was the seminar?", retrieve, trace=trace)
            tracer.assert_not_called()
        self.assertEqual(plan, {"sentences": [1]})
        self.assertEqual(calls, ["read"])
        self.assertEqual(trace["deep_agent"]["tool_names"], ["lookup_evidence", "select_evidence"])
        self.assertEqual(trace["deep_agent"]["model_requests"], 2)
        chats = [body for path, body in requests if path == "/api/chat"]
        self.assertEqual([[t["function"]["name"] for t in c["tools"]] for c in chats],
                         [["lookup_evidence"], ["select_evidence"]])
        self.assertTrue(any(m["role"] == "tool" and "Bristol." in m["content"]
                            for m in chats[1]["messages"]))

    def test_unsourced_prose_cannot_become_a_selection(self):
        trace = {}
        with ollama([{"content": "The answer is definitely London."}] * 2):
            with self.assertRaisesRegex(RuntimeError, "JSONDecodeError"):
                run_deep_agent("fixture", "Where?", lambda: self.fail("Unexpected lookup"), trace=trace)
        self.assertEqual(trace["deep_agent"]["tool_names"], [])
        self.assertFalse(trace["deep_agent"]["service_failure"])

    def test_schema_wire_calls_are_model_supplied_and_executed_by_tool_node(self):
        trace = {}
        packet = EvidencePacket.from_records([Evidence("W1-R2", "Where?", "Bristol.", "Seminar!2")])
        raw = lambda name, args: {"content": json.dumps({"name": name, "arguments": args})}
        dialog = [{"content": "I can answer this."}, raw("lookup_evidence", {}),
                  raw("select_evidence", {"positions": [1]})]
        with ollama(dialog) as requests:
            plan = run_deep_agent("fixture", "Where?", lambda: packet, trace=trace)
        self.assertEqual(plan, {"sentences": [1]})
        self.assertEqual(trace["deep_agent"]["protocols"], ["ollama_json_schema"] * 2)
        self.assertEqual(trace["deep_agent"]["model_requests"], 3)
        final = requests[-1][1]
        self.assertEqual(final["format"]["properties"]["name"]["enum"], ["select_evidence"])
        self.assertTrue(any(m["role"] == "tool" and "Bristol." in m["content"]
                            for m in final["messages"]))

    def test_model_cannot_read_and_guess_a_result_in_one_step(self):
        dialog = [tool_call("lookup_evidence", {})]
        dialog[0]["tool_calls"].extend(tool_call("select_evidence", {"positions": [1]})["tool_calls"])
        trace = {}
        with ollama(dialog):
            with self.assertRaisesRegex(RuntimeError, "outside the active phase"):
                run_deep_agent("fixture", "Where?", lambda: self.fail("Unexpected lookup"), trace=trace)
        self.assertEqual(trace["deep_agent"]["tool_names"], [])

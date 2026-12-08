"""Read-only stock-desk adapter for Financial Verification Agent release01.

The four application stages follow the completed submission path of
src/financial_agent/ui/g3_workflow.py::submission_graph. The desk supplies its
own read, evidence-card and publication functions. Its completed publication
goes directly to END. The upstream B-page, approval and resumption facilities
belong to the verification app.

fva_parallel.py is the unchanged src/financial_agent/ui/demo_parallel.py from
the same merged export. It executes a Send branch for every cited source and
collects checked source cards in their original evidence order.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import Context
from dataclasses import asdict
from functools import wraps
from importlib.metadata import version

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from fva_parallel import run_branches

SOURCE_COMMIT = "e51c5c31dd77137d8751721d5843d890b1eb1240"
PRODUCT_SHA256 = "69d9a729bf3733cb0609583bfbae31af5dadf061ceb35980c2946e466016ba1a"
SUBMISSION_FILE_SHA256 = "45c9a0c33209251145c23d472dd3e928bfbcaf73aecae14dd4b5b607d6afa316"
PARALLEL_FILE_SHA256 = "0de9fdc3976ce19df9c47c36b3043e2b917369f9c77bb96c34f1f7842f5018b3"
LANGGRAPH_VERSION = version("langgraph")


def local_graph_call(function):
    """Keep private graph inputs out of ambient LangSmith traces and callbacks."""
    @wraps(function)
    def isolated(*args, **kwargs):
        def run():
            with tracing_context(enabled=False, parent=False):
                return function(*args, **kwargs)

        # A notebook may already have a LangChain callback or parent run bound
        # to its context. Disable environment-based tracing in a fresh one.
        return Context().run(run)

    return isolated


def compile_desk_graph(*, intake, read, cards, publish):
    """Compile the completed-submission route with this desk's four handlers."""
    graph = StateGraph(dict)
    for name, action in (("intake", intake), ("read", read), ("cards", cards), ("publish", publish)):
        graph.add_node(name, action)
    graph.add_edge(START, "intake")
    graph.add_edge("intake", "read")
    graph.add_edge("read", "cards")
    graph.add_edge("cards", "publish")
    graph.add_edge("publish", END)
    return graph.compile(name="lynch_stock_desk")


@local_graph_call
def invoke_desk(graph, initial_state):
    """Report events emitted by this invocation, including unsuccessful desk answers."""
    visited = []
    final = None
    for update in graph.stream(initial_state, stream_mode="updates"):
        for name, state in update.items():
            visited.append(name)
            if name == "publish":
                final = state
    if final is None:
        raise RuntimeError("The stock desk ended before it published a reply.")
    final["reply"]["trace"].update(graph_nodes=visited, graph_runtime=f"langgraph {LANGGRAPH_VERSION}",
                                   graph_source_commit=SOURCE_COMMIT)
    return final


def project_citation_cards(packet, selected, *, trace=None):
    """Bind the selected passages to their source records before displaying them."""
    excerpts = {}
    for position in selected:
        piece = packet.pieces[position - 1]
        excerpts.setdefault(piece.source_id, []).append(piece.text)
    docs = [doc for doc in packet.records if doc.id in excerpts]
    if len(docs) != len(excerpts) or {doc.id for doc in docs} != set(excerpts):
        raise ValueError("A citation does not identify a unique retrieved record.")

    async def bind(doc):
        if any(not text or text not in doc.text for text in excerpts[doc.id]):
            raise ValueError(f"A selected passage cannot be located in source {doc.id}.")
        return asdict(doc)

    @local_graph_call
    def run():
        return asyncio.run(run_branches("verify_citation", docs, bind))

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        cards = run()
    else:
        # An IPython kernel already owns this thread's event loop.
        with ThreadPoolExecutor(max_workers=1) as worker:
            cards = worker.submit(run).result()
    if trace is not None:
        trace["citation_workflow"] = "release01 Send branches"
        trace["citation_checks"] = [card["id"] for card in cards]
    return cards

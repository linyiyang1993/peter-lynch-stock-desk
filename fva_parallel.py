"""Run independent graph branches and collect their outputs in input order."""
from operator import add
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send


class _Batch(TypedDict):
    results: Annotated[list, add]


async def run_branches(name, items, run):
    if not items:
        return []

    async def branch(task):
        position = task["position"]
        value = await run(items[position])
        return {"results": [(position, value)]}

    graph = StateGraph(_Batch)
    graph.add_node(name, branch)
    graph.add_conditional_edges(START, lambda state: [
        Send(name, {"position": i}) for i in range(len(items))], [name])
    graph.add_edge(name, END)
    state = await graph.compile().ainvoke({"results": []})
    return [value for _, value in sorted(state["results"], key=lambda entry: entry[0])]

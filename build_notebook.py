"""Build the portable course submission from the same sources used in development."""
import argparse
import hashlib
import json
from pathlib import Path
from textwrap import dedent


ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "Peter_Lynch_Stock_Desk.ipynb"


def cell(kind, text, hidden=False, name=None):
    text = dedent(text).strip("\n") + "\n"
    identifier = hashlib.sha256(text.encode()).hexdigest()[:12] if name is None else name
    result = {"id": identifier, "cell_type": kind, "metadata": {}, "source": text.splitlines(keepends=True)}
    if kind == "code":
        result.update(execution_count=None, outputs=[])
        if hidden:
            result["metadata"]["jupyter"] = {"source_hidden": True}
    return result


def markdown(text):
    return cell("markdown", text)


def code(text, **kwargs):
    return cell("code", text, **kwargs)


def include(path):
    # Preserve exact input bytes when the magic writes these cells in a fresh kernel.
    return code(f"%%desk_file {path}\n" + (ROOT / path).read_text(encoding="utf-8"), hidden=True)


def build(path):
    sections = [
        markdown("""
        # Peter Lynch Stock Desk

        **CSYE 7380 · GenAI final project** &nbsp; | &nbsp; Fundamentals and retrieval-augmented Q&A

        In JupyterLab, choose **Run → Run All Cells**, then open [the stock desk](#stock-desk). Start with Apple’s operating margin in **Analyst chat**, follow its source back to the table, and change the peer group in **Stock screen** to see the clusters update. The saved dashboard shows the default result before a kernel starts.

        The notebook contains the application, course snapshot, attributed readings and regression suite. Install the package versions in the accompanying requirements.txt. The default evidence mode runs offline. The desk first checks the course project's scratch copy at `data/Peter Lynch Data.xlsx`. For a local demo, place the updated `Peter Lynch Data (1).xlsx` beside the notebook. The older filename `Peter Lynch Data.xlsx` also works. Use **Analyst chat → Load Q&A Excel** to choose a workbook for this session.

        For model-assisted Q&A, run Ollama on the **same host as the notebook kernel**, install a local model with `ollama pull qwen2.5:0.5b`, then choose **Deep Agent · Local Ollama** and enter that model name. The chat shows which mode produced each answer. [Ollama local API](https://docs.ollama.com/api/introduction)
        """),
        markdown("""
        ### Implementation and inputs

        Expand the folded source cells to present the code. The first cell creates a private, temporary project directory. On this course cluster it uses the project's scratch space. On another machine it uses the system temporary directory. Each run uses its own copy of the bundled inputs.
        """),
        code("""
        from pathlib import Path
        from getpass import getuser
        import importlib
        import os
        import sys
        import tempfile
        from IPython.core.magic import register_cell_magic

        course_scratch = Path("/scratch") / getuser() / "projects" / "lynch_lab"
        default_root = course_scratch / "tmp" if course_scratch.parent.is_dir() else Path(tempfile.gettempdir())
        scratch = Path(os.environ.get("LYNCH_SCRATCH", default_root)).expanduser().resolve()
        scratch.mkdir(parents=True, exist_ok=True)
        previous_session = globals().get("_desk_session")
        if previous_session is not None:
            sys.path[:] = [p for p in sys.path if p != previous_session.name]
            previous_session.cleanup()
        _desk_session = tempfile.TemporaryDirectory(prefix="lynch-desk-", dir=scratch)
        desk_dir = Path(_desk_session.name)
        sys.path.insert(0, str(desk_dir))
        for module in ("market", "assistant_engine", "ui", "test_market", "test_assistant", "test_ui",
                       "desk_evidence", "lynch_graph", "lynch_deep_agent", "workbook_semantic", "test_lynch_graph", "test_deep_agent", "fva_parallel", "harness_eval", "model_replay", "workbook_eval", "graph_eval", "workbook_index", "workbook_evidence", "workbook_schema", "test_workbook_schema", "test_workbook_semantic", "test_notes", "test_workbook"):
            sys.modules.pop(module, None)

        @register_cell_magic
        def desk_file(relative_path, body):
            target = desk_dir / relative_path.strip()
            if not target.resolve().is_relative_to(desk_dir):
                raise ValueError("Use a file inside the notebook session directory.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body.rstrip("\\n") + "\\n", encoding="utf-8")
            importlib.invalidate_caches()
        """, hidden=True),
        markdown("""
        **Data and readings.** The handout's saved Yahoo Finance table includes 30 fields for 20 firms and omits the middle 10 ticker columns. The quote date was not recorded. The CSV preserves the printed values and missing entries before the handout's fill and inversion steps. The default stock selection uses its original 30 Dow tickers. Each JSONL reading contains our teaching summary, search phrases and its source. To extend the corpus, add a passage with a unique ID and rebuild the index by running the notebook.
        """),
        include("data/course_snapshot.csv"),
        include("data/lynch_notes.jsonl"),
        markdown("""
        **Fundamentals and clustering.** Sales yield is revenue per share divided by share price. The value score rescales sales yield to a 0–1 range within the selected eligible stocks. Quality averages the separately scaled return on assets and operating margin. A constant input receives 0.5. K-means fits four groups on these two coordinates with a fixed seed. The highest and lowest average centroid scores identify the long and short candidates. A tied extreme has no directional signal.

        The handout hard-coded cluster labels 3 and 2 and plotted the first two columns of a wider feature matrix. Ranking centroids and plotting the actual fitting coordinates make the labels interpretable after the selection changes. Cross-industry differences can drive a cluster. This single observation supports a fundamentals screen and contains no realized strategy returns.
        """),
        include("market.py"),
        markdown("""
        **Retrieval and verification.** The financial verification workflow runs intake, reading, evidence checks and publication through LangGraph. The offline mode retrieves evidence directly. In **Deep Agent · Local Ollama** mode the model calls `lookup_evidence` and `select_evidence`. Selected positions must refer to the returned passages. Open the trace under an answer to inspect the nodes and tool calls. Each selected passage is checked against the original source. The course workbook, snapshot and reading notes serve different kinds of questions.
        """),
        include("desk_evidence.py"),
        include("fva_parallel.py"),
        include("lynch_graph.py"),
        include("lynch_deep_agent.py"),
        include("workbook_semantic.py"),
        include("workbook_schema.py"),
        include("workbook_index.py"),
        include("workbook_evidence.py"),
        include("assistant_engine.py"),
        markdown("""
        **User interface.** Both tabs read the same active snapshot. A CSV import replaces the dataset in one operation. To use a custom symbol alongside Dow peers, supply all those rows in a single sourced and dated CSV. Change the basket and press **Apply selection** to refit. The dashboard clears answers from the previous selection.
        """),
        include("ui.py"),
        markdown("""
        <a id="stock-desk"></a>

        ## Stock desk

        **Stock screen** opens on the course Dow universe. **Analyst chat** accepts questions in English and shows the source passages and harness trace under each answer. Run the cell below in a live kernel to use the controls."""),
        code("""
        from IPython.display import display
        from ui import Dashboard, snapshot_html

        desk = Dashboard()
        # HTML is also supplied for exported notebooks without a widget manager.
        bundle = desk.view._repr_mimebundle_()
        bundle["text/html"] = snapshot_html(desk.frame, desk.selected)
        display(bundle, raw=True)
        """, name="stock-desk-ui"),
        markdown("""
        ### Inspect one answer

        The same public chat method serves the UI and this cell. The answer's stock citation can be checked against Apple's operating margin in the table above.
        """),
        code("""
        question = "What is AAPL's operating margin?"
        answer = desk.bot.ask(question, stock_evidence=desk.evidence, universe=desk.known)
        print(answer["text"])
        print("Evidence retrieved:", ", ".join(answer["trace"]["retrieved_ids"]))

        for question in ("What does Peter Lynch say about market saturation?",
                         "What was Peter Lynch's purchase price for AAPL?",
                         "How does Buffett use PEG?"):
            reply = desk.bot.ask(question, stock_evidence=desk.evidence, universe=desk.known)
            print(f"\\n{question} [{reply['mode']}]")
            print(reply["text"])
        """),
        markdown("""
        ### Regression harness

        Run these cells after changing a source note, screening rule or UI control. The checks exercise numeric values and units, cluster labels, missing-data handling, stock selection, citations, model failures and widget state. The model transport contract tests use controlled responses and run without network access.
        """),
        include("test_market.py"), include("test_assistant.py"), include("test_ui.py"), include("test_workbook.py"),
        include("test_workbook_schema.py"), include("test_workbook_semantic.py"), include("test_notes.py"), include("test_deep_agent.py"), include("test_lynch_graph.py"),
        code("""
        import unittest
        import test_market, test_assistant, test_ui, test_workbook, test_workbook_schema, test_workbook_semantic, test_notes, test_deep_agent, test_lynch_graph
        suites = [unittest.defaultTestLoader.loadTestsFromModule(m)
                  for m in (test_market, test_assistant, test_ui, test_workbook, test_workbook_schema, test_workbook_semantic, test_notes, test_deep_agent, test_lynch_graph)]
        # Async regression cases own their event loop; the IPython kernel has its own.
        from concurrent.futures import ThreadPoolExecutor
        runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=1)
        with ThreadPoolExecutor(max_workers=1) as worker:
            result = worker.submit(runner.run, unittest.TestSuite(suites)).result()
        assert result.wasSuccessful(), "Open the failures above before presenting."
        """, name="regression-harness"),
        markdown("""
        ### What does the harness change?

        **Paired publication checks.** In both arms the question, evidence and model proposal are identical. The baseline renders the requested evidence IDs directly. The production harness verifies the plan and binds required facts before publication. The replay below includes ordinary proposals and deliberate faults, which are reported separately.
        """),
        include("workbook_eval.py"),
        include("graph_eval.py"),
        markdown("""
        **Replay the six Risk Management paraphrases.** Place the 6,052-row course workbook beside the notebook. From the repository, run `python workbook_semantic.py --prepare` once to download the pinned encoder and reranker. With the workbook and weights available, run the following in a new cell. The report also includes four unsupported requests, the 18 original desk questions and eleven stock or reading examples. Start local Ollama and pass `model="qwen2.5:0.5b"` to check the Deep Agent's tool calls.

        ```python
        from graph_eval import run
        result = run("Peter Lynch Data (1).xlsx")
        print({key: value for key, value in result.items() if key != "rows"})
        ```
        """),
        include("harness_eval.py"),
        include("model_replay.py"),
        code("""
        import pandas as pd
        from IPython.display import display
        from harness_eval import run_paired_eval
        replay = run_paired_eval()
        outcomes = pd.DataFrame(replay["cases"])
        display(outcomes[["case", "control", "baseline_correct", "gated_correct", "gate_decision"]])
        counts = replay["summary"]
        print(f"Direct selection: {counts['baseline_correct']}/{counts['pairs']}. "
              f"Harness: {counts['gated_correct']}/{counts['pairs']}. "
              f"Valid plans preserved: {counts['valid_preserved']}/{counts['ordinary_cases']}.")
        print("Extractive fallbacks:", counts["extractive_fallbacks"])

        """, name="paired-fault-replay"),
        markdown("""
        **Repeat the live-model comparison.** With a local Ollama service on the kernel host, run the following code in a new cell. It runs the local agent for each case, retains the raw proposal, and scores the two renderings against ticker-bound facts or sourced definitions. Each question has equal weight. Service failures are recorded separately.

        ```python
        from model_replay import run
        live = run(model="qwen2.5:0.5b")
        print({k: v for k, v in live.items() if k != "results"})
        ```
        """),
    ]
    receipt_path = ROOT / "validation_summary.json"
    if receipt_path.exists():
        check = json.loads(receipt_path.read_text())
        if all((ROOT / filename).is_file() and hashlib.sha256((ROOT / filename).read_bytes()).hexdigest() == fingerprint
               for filename, fingerprint in check["paired_source_sha256"].items()):
            sections.append(markdown(f"""
            ### Measured result on the registered questions

            On job `{check['job_id']}`, the local `{check['model']}` model produced a plan for
            **{check['paired']}/{check['registered']}** registered questions. Scored on the required
            fact or definition plus its citation, direct rendering passed **{check['bare_correct']}/{check['registered']}**
            and the harness passed **{check['harness_correct']}/{check['registered']}**.
            The harness used verified extractive fallback on **{check['fallbacks']}** cases.
            Each pair shared one snapshot, one retrieval result, and one actual model proposal.
            These are development checks on eight English questions in one teaching snapshot.
            They measure the publication step and give no estimate of open-ended chat or investment performance.
            """))
    doc = {"nbformat": 4, "nbformat_minor": 5, "cells": sections, "metadata": {
        "kernelspec": {"name": "python3", "display_name": "Python 3 (ipykernel)", "language": "python"},
        "language_info": {"name": "python"},
    }}
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=DEFAULT_OUTPUT)
    build(parser.parse_args().output)

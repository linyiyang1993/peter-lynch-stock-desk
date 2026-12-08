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


RUNTIME = ("market", "desk_evidence", "workbook_schema", "workbook_semantic",
           "workbook_index", "workbook_evidence", "assistant_engine", "ui")


def build(path):
    sections = [
        markdown("""
        # Peter Lynch Stock Desk

        Use the same Jupyter dashboard to compare company fundamentals and ask questions about the readings. In JupyterLab, choose **Run → Run All Cells**, then scroll to **Stock desk**. The notebook includes the course stock snapshot, 16 teaching notes and the Python application.

        Use Python 3.11 or later. In a clone of the project, install `pip install -r requirements.txt` in the kernel environment. If you have only this notebook, install `jupyterlab ipywidgets pandas scikit-learn openpyxl jsonschema` in that environment. All built-in examples run offline after installation.

        To add course Q&A, place **Peter Lynch Data (1).xlsx** or **Peter Lynch Data.xlsx** beside the notebook, or open **Analyst chat → Load Q&A Excel** and select a file. The chat shows the workbook name and indexed row count when loaded. Workbook citations display the worksheet and original Excel row.
        """),
        markdown("""
        ## Inputs and source code

        Expand the folded cells to inspect the inputs or implementation. Running them writes the embedded files to a new temporary session directory. On the course cluster, the default directory is inside project scratch. Set `LYNCH_SCRATCH` before launching Jupyter to choose another location.
        """),
        code("""
        from pathlib import Path
        from getpass import getuser
        from tempfile import TemporaryDirectory, gettempdir
        import importlib
        import os
        import sys
        from IPython.core.magic import register_cell_magic

        course_scratch = Path("/scratch") / getuser() / "projects" / "lynch_lab"
        default_root = course_scratch / "tmp" if course_scratch.is_dir() else Path(gettempdir())
        scratch = Path(os.environ.get("LYNCH_SCRATCH", default_root)).expanduser().resolve()
        scratch.mkdir(parents=True, exist_ok=True)
        if "_desk_session" in globals():
            sys.path.remove(_desk_session.name)
            _desk_session.cleanup()
        _desk_session = TemporaryDirectory(prefix="lynch-desk-", dir=scratch)
        desk_dir = Path(_desk_session.name)
        sys.path.insert(0, str(desk_dir))
        for module in RUNTIME_MODULES:
            sys.modules.pop(module, None)

        @register_cell_magic
        def desk_file(relative_path, body):
            target = (desk_dir / relative_path.strip()).resolve()
            if not target.is_relative_to(desk_dir):
                raise ValueError("Use a file inside the notebook session directory.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body.rstrip("\\n") + "\\n", encoding="utf-8")
            importlib.invalidate_caches()
        """.replace("RUNTIME_MODULES", repr(RUNTIME)), hidden=True),
        markdown("""
        **Data.** The supplied snapshot preserves the 30 fields printed for 20 firms in the assignment. The default selection contains all 30 listed tickers. The ten without observations appear under **Unrated**. The handout did not record the observation date. Each teaching note includes an identifier, reading passage and source.
        """),
        include("data/course_snapshot.csv"), include("data/lynch_notes.jsonl"),
        markdown("""
        **Stock screening.** Sales yield is revenue per share divided by price. Value rescales sales yield within the selected peers. Quality averages scaled return on assets and operating margin. K-means groups the two scores into four clusters. Centroid ranks determine the long and short candidates. This is a single cross-sectional observation.
        """),
        include("market.py"),
        markdown("""
        **Offline RAG.** The application fits a retrieval index over the teaching notes, reads company facts from the active stock selection, and can index an uploaded Excel workbook. It returns source excerpts and keeps each citation linked to its stock, note or worksheet row. The chat shows the supporting material for each answer.
        """),
        *(include(f"{name}.py") for name in RUNTIME if name not in {"market", "ui"}),
        include("ui.py"),
        markdown("""
        <a id="stock-desk"></a>

        ## Stock desk

        Open **Analyst chat**, select a built-in example, and press **Ask**. Expand **Evidence** under the answer. In **Stock screen**, open the selection editor, change the peer group and click **Apply selection** to update the chart, table and chat together.
        """),
        code("""
        from IPython.display import display
        from ui import Dashboard

        desk = Dashboard()
        display(desk.view)
        """, name="stock-desk-ui"),
        markdown("""
        ### Trace one stock answer

        This cell asks the same RAG backend used by the button. Compare the cited figure with **Stock screen → Inspect stock → AAPL**.
        """),
        code("""
        question = "What is AAPL's operating margin?"
        reply = desk.bot.ask(question, stock_evidence=desk.evidence, universe=desk.known)
        print(question)
        print(reply["text"])
        for source in reply["sources"]:
            print(f"[{source['id']}] {source['title']} · {source['source']}")
        """, name="stock-answer"),
        markdown("""
        ### Verify the built-in examples

        These checks use a fresh dashboard with the embedded materials. They exercise the **Ask** button, stock selection and reading citations without an Excel file.
        """),
        code("""
        from assistant_engine import LynchAssistant

        check = Dashboard(assistant=LynchAssistant())
        check.samples.value = "What is AAPL's operating margin?"
        check.ask.click()
        assert check.evidence["AAPL"]["Operating margin"] in check.history[0]
        assert "[S-AAPL]" in check.history[0]
        check.samples.value = "What is PEG?"
        check.ask.click()
        assert "[K02]" in check.history[0]
        check.tags.value = ["MSFT"]
        check.apply.click()
        assert check.selected == ("MSFT",) and not check.history
        print("Passed stock-value and reading citations, and selection refresh.")
        """, name="check-built-in-examples"),
    ]
    doc = {"nbformat": 4, "nbformat_minor": 5, "cells": sections, "metadata": {
        "kernelspec": {"name": "python3", "display_name": "Python 3 (ipykernel)", "language": "python"},
        "language_info": {"name": "python"},
    }}
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=DEFAULT_OUTPUT)
    build(parser.parse_args().output)

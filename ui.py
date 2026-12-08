"""Notebook dashboard and HTML views for the Lynch fundamentals screen."""
from __future__ import annotations

import io
import json
import math
import re
from getpass import getuser
from html import escape
from http.client import HTTPException
from pathlib import Path, PureWindowsPath
from urllib.parse import urlparse

from market import DEFAULT_SYMBOLS, SYMBOL, csv_template, load_snapshot, read_snapshot_csv, screen

COURSE_WORKBOOK = Path("/scratch") / getuser() / "projects" / "lynch_lab" / "data" / "Peter Lynch Data.xlsx"

STYLE = """
<style>
.lynch-lab {color:#132e35;font:15px/1.5 "DM Sans",system-ui,sans-serif;max-width:1180px;margin:0 auto}
.lynch-lab * {box-sizing:border-box}
.lynch-lab .ll-header {padding:24px 28px;background:#123c43;border-radius:12px;color:#f4faf6}
.lynch-lab h1,.lynch-lab h2,.lynch-lab h3,.lynch-lab p {margin:0}
.lynch-lab .ll-header h1 {color:#fff;font:normal clamp(28px,4vw,44px)/1.12 Georgia,serif;letter-spacing:-.035em}
.lynch-lab .ll-header p {color:#d3e8df;margin-top:8px;font-size:14px}
.lynch-lab h2 {font:600 21px/1.25 "DM Sans",system-ui,sans-serif;color:#163e43}
.lynch-lab h3 {font:600 15px/1.4 "DM Sans",system-ui,sans-serif;color:#294c51}
.lynch-lab .ll-sub {font-size:13px;color:#496063;margin:5px 0 9px}
.lynch-lab .ll-layout {display:grid;grid-template-columns:minmax(250px,1.45fr) minmax(220px,1fr);gap:16px;margin:12px 0}
.lynch-lab .ll-card,.lynch-lab .ll-answer {background:white;border:1px solid #c6d6d3;border-radius:10px;padding:16px}
.lynch-lab .ll-card svg {display:block;width:100%;max-height:305px;margin:6px 0}
.lynch-lab .ll-side {display:flex;gap:10px;flex-direction:column}
.lynch-lab .ll-counts {display:flex;gap:12px 24px;flex-wrap:wrap;border-bottom:1px solid #c6d6d3;padding:13px 3px}
.lynch-lab .ll-counts b {font-size:22px;font-variant-numeric:tabular-nums;margin-right:5px;color:#173d43}
.lynch-lab .ll-list {margin:5px 0 0;font-family:"IBM Plex Mono",ui-monospace,monospace;font-size:14px;overflow-wrap:anywhere}
.lynch-lab .ll-long {border-left:4px solid #267666}
.lynch-lab .ll-short {border-left:4px solid #a05440}
.lynch-lab .ll-legend {display:flex;gap:6px 14px;flex-wrap:wrap;font-size:12px}
.lynch-lab .ll-dot {display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:5px}
.lynch-lab details {margin-top:8px}
.lynch-lab summary {color:#165d5a;font-weight:600;cursor:pointer}
.lynch-lab .ll-scroll {overflow:auto;max-height:390px;border:1px solid #c6d6d3;border-radius:8px;margin:8px 0}
.lynch-lab table {border-collapse:separate;border-spacing:0;width:100%;font-size:12px;font-variant-numeric:tabular-nums;white-space:nowrap}
.lynch-lab th,.lynch-lab td {text-align:right;padding:7px 9px;border-bottom:1px solid #e0eae5;color:#263d40;background:#fff}
.lynch-lab th:first-child,.lynch-lab td:first-child {text-align:left;position:sticky;left:0;z-index:1}
.lynch-lab tbody tr:nth-child(even) td,.lynch-lab tbody tr:nth-child(even) th {background:#f2f7f4}
.lynch-lab thead th {position:sticky;top:0;z-index:2;background:#e4eeea}
.lynch-lab thead th:first-child {z-index:3}
.lynch-lab .ll-status {margin:4px 0 0;color:#275b53;font-size:13px}
.lynch-lab .ll-error {color:#903c2d}
.lynch-lab .ll-answer {margin:10px 0}
.lynch-lab .ll-answer p,.lynch-lab .ll-quote {margin-top:8px;white-space:pre-wrap}
.lynch-lab .ll-answer li {margin:8px 0}
.lynch-lab .ll-answer ol {padding-left:22px}
.lynch-lab .ll-answer pre {font-size:12px;overflow:auto;white-space:pre-wrap}
.lynch-lab .ll-quote,.lynch-lab .ll-source {font-size:13px;overflow-wrap:anywhere}
.lynch-lab .widget-tab-contents {padding:14px 8px;background:#f8fbf9}
.lynch-lab .ll-actions {gap:6px;flex-wrap:wrap;margin:5px 0}
.lynch-lab .ll-primary button,.lynch-lab button.ll-primary {background:#1e635b;color:white}
.lynch-lab .widget-html-content {width:100%}
@media (max-width:700px) {.lynch-lab .ll-layout {grid-template-columns:1fr}}
</style>
"""

# Source ratios are fractions except Yahoo's debtToEquity, which is already percent.
# Display and chat share these formatters to keep units and precision consistent.
FIELDS = {
    "currentPrice": ("Price", "usd"), "revenuePerShare": ("Revenue per share", "usd"),
    "salesYield": ("Sales yield", "multiple"), "returnOnAssets": ("Return on assets", "fraction"),
    "returnOnEquity": ("Return on equity", "fraction"), "operatingMargins": ("Operating margin", "fraction"),
    "profitMargins": ("Profit margin", "fraction"), "grossMargins": ("Gross margin", "fraction"),
    "ebitdaMargins": ("EBITDA margin", "fraction"), "earningsGrowth": ("Earnings growth", "fraction"),
    "revenueGrowth": ("Revenue growth", "fraction"), "debtToEquity": ("Debt / equity", "percent"),
    "quickRatio": ("Quick ratio", "multiple"), "currentRatio": ("Current ratio", "multiple"),
    "freeCashflow": ("Free cash flow", "dollars"), "operatingCashflow": ("Operating cash flow", "dollars"),
    "totalDebt": ("Total debt", "dollars"), "totalCash": ("Total cash", "dollars"),
    "totalRevenue": ("Total revenue", "dollars"), "grossProfits": ("Gross profit", "dollars"),
    "ebitda": ("EBITDA", "dollars"), "valueScore": ("Value score", "score"),
    "qualityScore": ("Quality score", "score"),
}
TABLE_FIELDS = ("currentPrice", "salesYield", "returnOnAssets", "operatingMargins", "earningsGrowth",
                "revenueGrowth", "debtToEquity", "valueScore", "qualityScore")
CLUSTER_COLORS = ("#007568", "#3b6b9d", "#775898", "#a44f31")


def html(value):
    return escape(str(value), quote=True)


def numeric(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def format_field(key, value):
    n = numeric(value)
    if n is None:
        return "—"
    unit = FIELDS[key][1]
    if unit == "fraction":
        return f"{100 * n:.2f}%"
    if unit == "percent":
        return f"{n:.2f}%"
    if unit == "usd":
        return f"${n:,.2f}"
    if unit == "dollars":
        return f"${n:,.0f}"
    if unit == "multiple":
        return f"{n:.3f}×"
    return f"{n:.3f}"


def stock_evidence(frame, result):
    evidence = {}
    for symbol, row in result.table.iterrows():
        facts = {label: format_field(key, row.get(key)) for key, (label, _) in FIELDS.items()
                 if numeric(row.get(key)) is not None}
        if numeric(row.get("cluster")) is not None:
            facts["Cluster rank"] = str(int(row["cluster"]))
        facts.update({"Screen": str(row["signal"]), "Reason": str(row["status"]),
                      "As of": str(frame.attrs["as_of"]), "Source": str(frame.attrs["source"])})
        evidence[str(symbol)] = facts
    return evidence


def chart_html(result):
    table = result.table
    points = []
    for symbol, row in table.iterrows():
        x, y, cluster = (numeric(row.get(key)) for key in ("valueScore", "qualityScore", "cluster"))
        if None not in (x, y, cluster):
            points.append((str(symbol), x, y, int(cluster), row["signal"]))
    if not points:
        return '<p class="ll-sub">No cluster assignments for this selection.</p>'

    # Screen scores are min–max scaled to [0, 1]. Never jitter coordinates.
    x0, y0, width, height = 58, 217, 418, 184
    pieces = ['<svg viewBox="0 0 500 267" role="img" aria-label="Value versus quality by cluster. '
              'Exact scores and cluster membership appear in the fundamentals table.">']
    for i in range(5):
        tick = i / 4
        x, y = x0 + tick * width, y0 - tick * height
        pieces.append(f'<path d="M{x} {y0-height}V{y0} M{x0} {y}H{x0+width}" fill="none" stroke="#dae4df"/>'
                      f'<g fill="#405d62" font-size="11"><text x="{x}" y="{y0+17}" text-anchor="middle">{tick:g}</text>'
                      f'<text x="{x0-9}" y="{y+4}" text-anchor="end">{tick:g}</text></g>')
    pieces.append('<g fill="#26474b" font-size="13"><text x="267" y="257" text-anchor="middle">Value score</text>'
                  '<text transform="translate(17 125) rotate(-90)" text-anchor="middle">Quality score</text></g>')
    for symbol, x, y, cluster, signal in points:
        color = CLUSTER_COLORS[(cluster - 1) % len(CLUSTER_COLORS)]
        pieces.append(f'<circle cx="{x0 + x*width:.2f}" cy="{y0 - y*height:.2f}" r="5.8" fill="{color}" '
                      f'stroke="white" stroke-width="1.5"><title>{html(symbol)} · Cluster {cluster} · '
                      f'{html(signal)} · Value {x:.3f} · Quality {y:.3f}</title></circle>')
    pieces.append('</svg><div class="ll-legend">')
    for cluster in sorted({p[3] for p in points}):
        color = CLUSTER_COLORS[(cluster - 1) % len(CLUSTER_COLORS)]
        pieces.append(f'<span><i class="ll-dot" style="background:{color}"></i>Cluster {cluster}</span>')
    return "".join(pieces) + '</div>'


def table_html(result):
    keys = [key for key in TABLE_FIELDS if key in result.table]
    heads = ["Symbol", "Screen", "Cluster", *(FIELDS[key][0] for key in keys), "Status"]
    cells = ["<div class='ll-scroll' tabindex='0'><table aria-label='Selected stock fundamentals'><thead><tr>",
             *(f"<th scope='col'>{html(label)}</th>" for label in heads), "</tr></thead><tbody>"]
    for symbol, row in result.table.iterrows():
        cluster = numeric(row.get("cluster"))
        values = [row["signal"], "—" if cluster is None else int(cluster),
                  *(format_field(key, row.get(key)) for key in keys), row["status"]]
        cells.extend([f"<tr><th scope='row'>{html(symbol)}</th>", *(f"<td>{html(v)}</td>" for v in values), "</tr>"])
    return "".join(cells) + "</tbody></table></div>"


def overview_html(frame, result):
    table = result.table
    excluded = table[table["signal"] == "Unrated"]
    groups = [("Selected", len(table)), ("Clustered", int(table["cluster"].notna().sum())),
              ("Long", len(result.longs)), ("Short", len(result.shorts))]
    counts = "".join(f"<span><b>{n}</b>{label}</span>" for label, n in groups)
    cards = []
    for label, symbols, style in (("Long candidates", result.longs, "long"), ("Short candidates", result.shorts, "short")):
        members = " · ".join(html(s) for s in symbols) or "None"
        cards.append(f'<div class="ll-card ll-{style}"><h3>{label}</h3><p class="ll-list">{members}</p></div>')
    items = "".join(f"<li><b>{html(sym)}</b> · {html(row['status'])}</li>" for sym, row in excluded.iterrows())
    excluded_html = f"<details><summary>Unrated ({len(excluded)})</summary><ul>{items}</ul></details>" if items else ""
    return f"""<section aria-label="Stock screen"><div class="ll-counts">{counts}</div>
    <div class="ll-layout"><div class="ll-card"><h2>Value vs. quality</h2>
    {chart_html(result)}</div><div class="ll-side">{''.join(cards)}</div></div>
    <p class="ll-sub">{html(result.note)}</p>
    <details><summary>How the screen scores each company</summary>
    <p>Value scales revenue per share divided by price among the eligible peers. Quality averages scaled return on assets
    and operating margin. Each input is scaled to 0–1. K-means groups these two scores into four clusters. The mean of
    each cluster’s value and quality coordinates determines its rank. An extreme tie leaves that side empty.</p></details>
    {excluded_html}<h2 style="margin-top:16px">Fundamentals</h2>
    <p class="ll-sub">{html(frame.attrs['source'])} · As of {html(frame.attrs['as_of'])}</p>
    {table_html(result)}<p class="ll-sub">Prices in USD. A dash marks missing data. Scores are relative to the selected peers.</p></section>"""


def snapshot_html(frame=None, symbols=None):
    """Static HTML for an exported notebook or a kernel without a widget frontend."""
    if symbols is None:
        symbols = DEFAULT_SYMBOLS if frame is None else frame.index
    frame = load_snapshot() if frame is None else frame
    return STYLE + '<div class="lynch-lab">' + overview_html(frame, screen(frame, symbols)) + "</div>"


def answer_html(question, response):
    references = []
    for source in response["sources"]:
        location = str(source.get("source", ""))
        link = html(location)
        if urlparse(location).scheme in {"https", "http"}:
            link = f'<a href="{link}" target="_blank" rel="noopener noreferrer">{link}</a>'
        references.append(f'<li><b>[{html(source["id"])}] {html(source["title"])}</b>'
                          f'<div class="ll-quote">{html(source["text"])}</div><div class="ll-source">{link}</div></li>')
    trace = html(json.dumps(response["trace"], ensure_ascii=False, indent=2, default=str))
    return (f'<article class="ll-answer"><h3>{html(question)}</h3><p>{html(response["text"])}</p>'
            f'<p class="ll-sub">Answer mode · {html(response["mode"])}</p>'
            f'<details><summary>Evidence ({len(references)})</summary><ol>{"".join(references)}</ol></details>'
            f'<details><summary>Workflow trace</summary><pre>{trace}</pre></details></article>')


def parse_symbols(tags):
    values = [s.upper() for tag in tags for s in re.split(r"[,\s]+", tag.strip()) if s]
    invalid = next((s for s in values if not SYMBOL.fullmatch(s)), None)
    if invalid:
        raise ValueError(f"Invalid ticker: {invalid}")
    if len(values) > 250:
        raise ValueError("Select up to 250 symbols.")
    return tuple(dict.fromkeys(values))


def _default_workbook():
    local = Path.cwd()
    candidates = (COURSE_WORKBOOK, local / "Peter Lynch Data (1).xlsx", local / COURSE_WORKBOOK.name)
    return next((path for path in candidates if path.is_file()), None)


class Dashboard:
    """Widget controller. State stays inside the current notebook dashboard."""

    def __init__(self, frame=None, symbols=None, assistant=None):
        import ipywidgets as w
        from assistant_engine import LynchAssistant

        self.frame = load_snapshot() if frame is None else frame
        self.selected = tuple((DEFAULT_SYMBOLS if frame is None else self.frame.index) if symbols is None else symbols)
        self.known = set(DEFAULT_SYMBOLS) | set(self.frame.index) | set(self.selected)
        self.bot = LynchAssistant() if assistant is None else assistant
        self.history = []
        self.tags = w.TagsInput(value=list(self.selected), placeholder="Selected stocks",
                                allow_duplicates=False, layout=w.Layout(width="100%"))
        self.add_symbols = w.Text(description="Add tickers", placeholder="e.g. AAPL, MSFT",
                                  layout=w.Layout(width="min(470px, 100%)"))
        self.apply = w.Button(description="Apply selection", icon="check")
        self.apply.add_class("ll-primary")
        self.reset = w.Button(description="Restore course Dow", layout=w.Layout(width="auto"))
        select_all = w.Button(description="Select all in source", layout=w.Layout(width="auto"))
        self.upload = w.FileUpload(accept=".csv,text/csv", multiple=False, description="Load CSV")
        template = html(csv_template().strip())
        notes = w.HTML(f'<p class="ll-sub">Remove stocks using the × on each tag. Enter extra symbols in Add tickers, then apply the selection. '
                       f'To analyze a new ticker, include it and its comparison peers in one CSV. The upload replaces the active snapshot. Use one date and one source for all rows.</p>'
                       f'<details><summary>CSV format</summary><p>Required header</p><code>{template}</code>'
                       f'<p>Use ISO dates (YYYY-MM-DD), USD for both per-share fields, and decimals for '
                       f'return on assets and operating margin.</p></details>')
        self.notice = w.HTML()
        actions = w.HBox((self.apply, select_all, self.upload, self.reset)).add_class("ll-actions")
        editor = w.Accordion(children=[w.VBox([notes, self.tags, self.add_symbols, actions, self.notice])], selected_index=None)
        editor.set_title(0, "Edit stock selection or load a snapshot")
        self.overview = w.HTML()
        self.details = w.Dropdown(description="Inspect stock", layout=w.Layout(width="260px"),
                                  style={"description_width": "initial"})
        self.detail_view = w.HTML()
        screen_view = w.VBox((editor, self.overview, self.details, self.detail_view))

        self.workbook_upload = w.FileUpload(accept=".xlsx", multiple=False, description="Load Q&A Excel",
                                            layout=w.Layout(width="auto"))
        self.workbook_status = w.HTML()
        self.workbook_error = w.HTML()
        if assistant is None:
            workbook = _default_workbook()
            if workbook is not None:
                try:
                    self.bot = self.bot.with_workbook(workbook)
                except (ValueError, OSError, ImportError) as error:
                    self.workbook_error.value = self._status(f"Could not load {workbook.name}. {error}", True)
        self._show_workbook_source()
        self.question = w.Textarea(placeholder="Ask a course question or ask about a selected stock.",
                                   rows=2, layout=w.Layout(width="100%"))
        self.backend = w.Dropdown(description="Answer mode", options=[("Offline evidence", "offline"), ("Deep Agent · Local Ollama", "ollama")],
                                  layout=w.Layout(width="250px"))
        self.model = w.Text(description="Model", placeholder="Installed Ollama model", layout=w.Layout(width="270px"))
        self.model.layout.display = "none"
        self.ask = w.Button(description="Ask", icon="comment")
        self.ask.add_class("ll-primary")
        self.chat_notice = w.HTML()
        self.chat_view = w.HTML()
        self.samples = w.Dropdown(description="Try a question", layout=w.Layout(width="min(540px, 100%)"),
                                  style={"description_width": "initial"})
        chat = w.VBox([w.HTML('<h2>Ask the analyst</h2><p class="ll-sub">Ask about the Lynch reading notes, '
                              'your course workbook or the active stock selection. Open Evidence under an answer '
                              'to check its source.</p>'),
                       w.HBox((self.workbook_upload, self.workbook_status)).add_class("ll-actions"),
                       self.workbook_error, self.samples, self.question,
                       w.HBox((self.backend, self.model, self.ask)).add_class("ll-actions"),
                       self.chat_notice, self.chat_view])
        tabs = w.Tab(children=[screen_view, chat])
        tabs.set_title(0, "Stock screen")
        tabs.set_title(1, "Analyst chat")
        self.header = w.HTML(STYLE + '<header class="ll-header"><h1>Lynch stock desk</h1>'
                             '<p>Company fundamentals, value–quality clustering and source-grounded Q&amp;A</p></header>')
        self.view = w.VBox((self.header, tabs), layout=w.Layout(width="100%")).add_class("lynch-lab")
        self.apply.on_click(self._apply)
        self.reset.on_click(self._reset)
        select_all.on_click(self._select_all)
        self.upload.observe(self._upload, names="value")
        self.workbook_upload.observe(self._load_workbook, names="value")
        self.ask.on_click(self._ask)
        self.samples.observe(self._example, names="value")
        self.backend.observe(self._backend_changed, names="value")
        self.details.observe(self._detail_changed, names="value")
        self._set_selection(self.frame, self.selected)

    def _set_selection(self, frame, symbols):
        symbols = parse_symbols(symbols)
        if not symbols:
            raise ValueError("Enter at least one ticker before applying.")
        result = screen(frame, symbols)
        overview = overview_html(frame, result)
        evidence = stock_evidence(frame, result)
        self.frame, self.selected, self.result, self.evidence = frame, symbols, result, evidence
        self.known.update(frame.index)
        self.known.update(symbols)
        self.tags.value = list(symbols)
        self.add_symbols.value = ""
        self.overview.value = overview
        inspected = self.details.value
        self.details.options = list(symbols)
        self.details.value = inspected if inspected in symbols else symbols[0]
        self._detail_changed({})
        self.history.clear()
        self.chat_view.value = ""
        self.question.value = ""
        self.chat_notice.value = self._status(f"Active selection: {len(symbols)} stocks · {frame.attrs['as_of']}")
        first = next((s for s in symbols if "Operating margin" in evidence[s]), None)
        examples = ["What is PEG?", "How are the long and short lists chosen?"]
        if first:
            examples.insert(0, f"What is {first}'s operating margin?")
        self.samples.options = [("Choose a question…", "")] + [(s, s) for s in examples]
        self.samples.value = ""
        self.notice.value = self._status(f"Applied {len(symbols)} stocks.")

    @staticmethod
    def _status(message, error=False):
        return f'<p role="status" class="ll-status{" ll-error" if error else ""}">{html(message)}</p>'

    def _apply(self, _):
        try:
            self._set_selection(self.frame, [*self.tags.value, self.add_symbols.value])
        except ValueError as error:
            self.notice.value = self._status(error, True)

    def _select_all(self, _):
        self._set_selection(self.frame, tuple(self.frame.index))

    def _reset(self, _):
        self._set_selection(load_snapshot(), DEFAULT_SYMBOLS)

    def _upload(self, change):
        if not change["new"]:
            return
        try:
            file = change["new"][0]
            if len(file["content"]) > 2_000_000:
                raise ValueError("The CSV must be 2 MB or smaller.")
            frame = read_snapshot_csv(io.BytesIO(bytes(file["content"])))
            self._set_selection(frame, tuple(frame.index))
        except (ValueError, OSError, UnicodeError) as error:
            self.notice.value = self._status(f"CSV could not be loaded. {error}", True)
        finally:
            self.upload.value = ()

    def _show_workbook_source(self):
        workbook = getattr(self.bot, "workbook", None)
        if workbook is None:
            self.workbook_status.value = self._status("Course Q&A · Choose an .xlsx workbook to add course questions.")
        else:
            name = PureWindowsPath(workbook.name).name
            self.workbook_status.value = self._status(f"Course Q&A · {name} · {workbook.count:,} indexed row{'s' if workbook.count != 1 else ''}")
            mapping_rows = [
                f"<li>{html(sheet)} · Indexed: {workbook.sheet_counts[sheet]:,} · "
                f"Q = {html(m['question_header'])} ({m['question_column']}), "
                f"A = {html(m['answer_header'])} ({m['answer_column']}) · {html(m['method'])}</li>"
                for sheet, m in workbook.column_mappings.items()]
            mapping_rows.extend(f"<li>{html(sheet)} · {html(reason)}</li>"
                                for sheet, reason in workbook.skipped_sheets.items())
            self.workbook_status.value += "<details><summary>Import mapping</summary><ul>" + "".join(mapping_rows) + "</ul></details>"


    def _load_workbook(self, change):
        if not change["new"]:
            return
        file = change["new"][0]
        stream = io.BytesIO(file["content"])
        stream.name = PureWindowsPath(file["name"]).name
        try:
            mapping_model = self.model.value.strip() if self.backend.value == "ollama" else None
            replacement = self.bot.with_workbook(stream, mapping_model=mapping_model)
        except (ValueError, OSError, ImportError, KeyError, TypeError, HTTPException) as error:
            self.workbook_error.value = self._status(f"Could not load {stream.name}. {error}", True)
        else:
            self.bot = replacement
            self._show_workbook_source()
            self.workbook_error.value = ""
            self.history.clear()
            self.chat_view.value = ""
            self.question.value = ""
            self.chat_notice.value = self._status(f"Active selection: {len(self.selected)} stocks · {self.frame.attrs['as_of']}")
        finally:
            self.workbook_upload.value = ()

    def _detail_changed(self, _):
        symbol = self.details.value
        if symbol not in self.evidence:
            self.detail_view.value = ""
            return
        facts = self.evidence[symbol]
        rows = [f'<tr><th scope="row">{html(k)}</th><td>{html(v)}</td></tr>' for k, v in facts.items()]
        self.detail_view.value = (f'<details><summary>Inspect {html(symbol)} fundamentals and provenance</summary>'
                                  f'<div class="ll-scroll"><table aria-label="Stock details"><tbody>{"".join(rows)}'
                                  f'</tbody></table></div></details>')

    def _example(self, change):
        if change["new"]:
            self.question.value = change["new"]
            self.samples.value = ""

    def _backend_changed(self, change):
        self.model.layout.display = "" if change["new"] == "ollama" else "none"

    def _ask(self, _):
        question = self.question.value.strip()
        model = self.model.value.strip() if self.backend.value == "ollama" else None
        if not question or model == "":
            message = "Enter a question." if not question else "Enter the name of an installed Ollama model."
            self.chat_notice.value = self._status(message, True)
            return
        self.ask.disabled = True
        self.chat_notice.value = self._status("Retrieving evidence…")
        try:
            reply = self.bot.ask(question, stock_evidence=self.evidence, universe=self.known, model=model)
            self.history.insert(0, answer_html(question, reply))
            self.chat_view.value = "".join(self.history[:10])
            del self.history[10:]
            self.chat_notice.value = self._status(f"Active selection: {len(self.selected)} stocks · {self.frame.attrs['as_of']}")
        except (ValueError, OSError) as error:
            self.chat_notice.value = self._status(f"Could not answer this question. {error}", True)
        finally:
            self.ask.disabled = False


def build_dashboard(frame=None, symbols=None, assistant=None):
    """Return the interactive view. Display it in a live Jupyter notebook cell."""
    return Dashboard(frame, symbols, assistant).view

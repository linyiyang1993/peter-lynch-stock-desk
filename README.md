# Peter Lynch Stock Desk

A Jupyter dashboard for exploring a company's fundamentals alongside Peter Lynch's investing ideas. Choose a peer group, inspect its value–quality clusters, and ask the analyst how a displayed number was calculated. Citations link answers to the selected stock snapshot, teaching notes, uploaded course workbook and calculator inputs.

**Course submission and presentation** [Peter_Lynch_Stock_Desk.ipynb](Peter_Lynch_Stock_Desk.ipynb) · [中文说明](README.zh-CN.md)

[Technical stack and skills](#technical-stack-and-skills) · [Data and custom portfolios](#data-and-custom-portfolios) · [Evaluation](#evaluation-and-development)

![The stock desk with the value–quality chart, long and short candidates, and the company fundamentals table](docs/stock-desk.png)

## Quickstart

Download the repository and open a terminal in the folder containing the notebook and `requirements.txt`. Use Python 3.11 or newer. The default **Offline evidence** mode works without a model download or API key.

**macOS or Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m jupyterlab Peter_Lynch_Stock_Desk.ipynb
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m jupyterlab Peter_Lynch_Stock_Desk.ipynb
```

Choose **Run → Run All Cells** in JupyterLab, then scroll to **Stock desk**. The IPYNB embeds the source, stock snapshot, teaching notes and tests. Supply the course Q&A workbook separately to enable its questions. It unpacks into a temporary folder for each kernel session. Set `LYNCH_SCRATCH` before starting Jupyter to choose a different parent folder.

## Technical stack and skills

| Skill | Technology | What it does in this project |
| --- | --- | --- |
| Interactive UI | Python 3.11+, JupyterLab, IPython, ipywidgets, HTML/CSS and inline SVG | Widget callbacks update the selected tickers, value–quality scatterplot, fundamentals table and analyst chat. File uploads and source citations share the same notebook session. [Dashboard](ui.py) |
| Data preparation | pandas, NumPy, openpyxl, jsonschema | Validates and formats a fundamentals CSV. Reads the course XLSX in read-only mode and preserves each usable answer's original sheet and row, including numeric answers and rows after blanks. [Stock loader](market.py) · [Excel importer](workbook_index.py) |
| Retrieval-augmented QA | BM25, word and character TF-IDF, local E5 embeddings and MiniLM passage reranking | Ranks candidates from note titles and full passages. Searches both spreadsheet questions and their answers, retaining physical source rows. For company metrics, retrieves the displayed values and units from the active stock selection. [Note retriever](assistant_engine.py) · [Workbook index](workbook_index.py) |
| Local model inference | Deep Agents 0.7.40, LangChain Ollama 1.2.0 | The model breaks a question into lookups, selects sources, rewrites queries and calls a calculator on retrieved values. Each tool call records its inputs and results. [Agent decision loop](lynch_deep_agent.py) · [Search and arithmetic](agent_sources.py) |
| Answer validation | LangGraph 1.2.20, Deep Agents 0.7.40, immutable evidence records, SHA-256 | Binds each published claim to evidence from the current turn. Checks numbers and citations and sends paraphrased claims to the local model for a support check. [Workflow](lynch_graph.py) · [Claim validation](assistant_engine.py) |
| Quantitative stock screening | scikit-learn KMeans, peer-relative min–max scaling | Builds value from sales yield and quality from return on assets and operating margin. Fits four clusters with seed 100 and 20 initializations, then ranks their centroids to identify long and short candidates. [Screen](market.py) |
| Automated testing | Python unittest, notebook builder | Tests the UI, numeric facts, workbook row citations, agent tools and evidence checks. [Source and calculator tests](test_agent_sources.py) · [Agent tests](test_deep_agent.py) |

The RAG training step fits the retrieval index on the available passages. Qwen uses its installed weights during inference. Core Python dependencies are listed in [requirements.txt](requirements.txt).

## Walk through the desk

1. In **Stock screen**, inspect the default Dow selection. The table, scatterplot, and long and short lists share the same portfolio. Use **Inspect stock** for more ratios. The handout lists 30 tickers and prints financial data for 20 of them. Open **Unrated** to see which ten lack observations.
2. In **Analyst chat**, ask for a selected company's operating margin. Expand **Evidence** and compare the cited metric and unit with **Inspect stock**.
3. Ask how the screen ranks the selected companies. Then open **Edit stock selection or load a snapshot**, remove tickers and apply the selection. The screen recomputes the scores and cluster ranks using the remaining peers.

### Prepare the workbook retriever

From the installed project environment, run `python workbook_semantic.py --prepare` once. This downloads the pinned CPU encoder and reranker. Set `LYNCH_SEMANTIC_DIR` to use an existing model directory. The course Excel file stays on your machine. Without the prepared models the workbook uses its lexical index. [Weights and checksums](workbook_semantic.py)

### Optional local model

Install Ollama on the **same host as the Jupyter kernel**. Start the Ollama app or, when running it manually, start `ollama serve` in a separate terminal. Once the server is running, download the model in another terminal. [Ollama setup](https://docs.ollama.com/quickstart)

```bash
ollama pull qwen2.5:0.5b
```

In **Analyst chat**, select **Deep Agent · Local Ollama**, enter `qwen2.5:0.5b`, and ask a question. The kernel connects to `127.0.0.1:11434` by default. For a custom port such as `11435`, configure `OLLAMA_HOST=127.0.0.1:11435` for the server and the Ollama CLI. Set `LYNCH_OLLAMA_PORT=11435` in the environment that launches Jupyter. [Ollama server configuration](https://docs.ollama.com/faq)

## Data and custom portfolios

The course snapshot preserves the 30 original Yahoo Finance fields printed for the 20 visible stocks in the assignment notebook. Missing values remain blank. The handout omits the observation date. The chat corpus contains 16 attributed teaching notes on Lynch's approach, financial ratios and the screen. Each note includes its source, searchable phrases and a stable ID. [Course snapshot](data/course_snapshot.csv) · [Reading notes and references](data/lynch_notes.jsonl)

Both chat modes run through the same LangGraph stages for intake, retrieval, evidence checks and publication. **Offline evidence** applies the desk's scope and support rules to the original question and publishes cited excerpts. **Deep Agent · Local Ollama** gives the model access to the selected snapshot, the teaching notes and the loaded workbook. It can split a request into several lookups, read the returned passages and retry with new wording or another source. Its calculator takes numbered inputs from the current turn and returns the operands, units and result. [Workflow](lynch_graph.py) · [Model tools](lynch_deep_agent.py) · [Sources and calculator](agent_sources.py)

Standard question and answer headers bind automatically in any column order. For unfamiliar headers, select **Deep Agent · Local Ollama**, enter the model name and upload the workbook. The model labels each column as question, answer or metadata from headers and a bounded sample. The importer binds roles to physical columns, validates the pair with JSON Schema and checks it against registered headers and unambiguous question-shaped samples. If only one candidate response column varies, the importer can also check whether each sampled question retrieves its own answer before constraining the binding. Expand **Import mapping** to inspect bindings and skipped sheets. [Column binding](workbook_schema.py) · [Interface audit (Chinese)](docs/interface-audit.md)

To analyze other tickers, upload one UTF-8 CSV using **Load CSV**. Include every company you want to compare, with one observation date and source for all rows. Uploading replaces the active snapshot. Use USD for price and revenue per share, and decimals for returns and margins. A value of `0.14` represents 14%.

The following four **fictitious** companies illustrate the minimum fields and give the screen four distinct points to cluster.

```csv
symbol,as_of,source,currentPrice,revenuePerShare,returnOnAssets,operatingMargins
DEMOA,2025-12-31,Classroom fixture,20,12,0.08,0.14
DEMOB,2025-12-31,Classroom fixture,30,9,0.11,0.20
DEMOC,2025-12-31,Classroom fixture,15,18,0.03,0.06
DEMOD,2025-12-31,Classroom fixture,50,25,0.16,0.28
```

The reading index contains 16 authored notes. Four are based directly on interviews with Peter Lynch, ten explain general finance concepts, and two cover this project’s screen. [Source register and coverage](data/SOURCES.md)

For course Q&A, put **Peter Lynch Data (1).xlsx** beside the notebook and run all cells, or choose your file in **Analyst chat → Load Q&A Excel**. The course cluster automatically opens its registered workbook. On other machines the desk checks the updated filename first, then **Peter Lynch Data.xlsx**. Uploading another file replaces the workbook for that session. Expand **Import mapping** for each sheet’s indexed count and column binding. Expand **Evidence** under a reply to see the physical worksheet and row.

The supplied workbook contains **6,052 English question–answer pairs** across six sheets, including **1,000 Risk Management entries**. Workbook citations identify the worksheet and row from which each course answer was retrieved.

## How the screen and chat work

Sales yield equals revenue per share divided by share price. Value scales that yield to 0–1 within the eligible selection. Quality averages the separately scaled return on assets and operating margin. A stock-specific PEG would require an earnings multiple and a matching growth estimate. Four distinct eligible value–quality points are required to form clusters. A tie at an extreme leaves that side empty. Sector differences and the choice of peers affect the rankings. One snapshot supports a cross-sectional screen and cannot establish historical returns.

### Inspect an answer

Under an answer, expand **Evidence** to read the cited material. In **Workflow trace**, look under `deep_agent` for the source and query of each lookup. The ordered `steps` show how the agent used those results, including calculator input positions and the result position when it performed arithmetic. For example, ask for the difference between two selected companies’ gross margins in percentage points, then compare the calculator inputs with the two values displayed on the desk.

The graph checks each proposed statement against its cited positions and checks that its numbers occur in the bound evidence. Quoted passages can be published directly. For claims expressed in new wording, the local model also checks whether their cited excerpts support them. If that check fails, the desk can publish the selected excerpts as `extractive-fallback`. If the agent request fails, the offline retriever can supply fallback evidence. The trace records the reason for a fallback or abstention. [Claim validation and publication](assistant_engine.py)

## Evaluation and development

With the project virtual environment active, run the following commands in the repository directory.

```bash
python -m unittest discover -v
python build_notebook.py Peter_Lynch_Stock_Desk.rebuilt.ipynb
```

The first command exercises the UI, stock screen, source tools, calculator and publication checks. The second builds a notebook from the current modules and teaching materials. Open the rebuilt file in JupyterLab and choose **Run → Run All Cells** to use the updated desk. [Notebook builder](build_notebook.py)

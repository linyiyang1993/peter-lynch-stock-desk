# Peter Lynch Stock Desk

A Jupyter dashboard for exploring a company's fundamentals alongside Peter Lynch's investing ideas. Choose a peer group, inspect its value–quality clusters, and ask the analyst how a displayed number was calculated. Supported answers cite the selected snapshot or a reading passage.

**Course submission and presentation:** [Peter_Lynch_Stock_Desk.ipynb](Peter_Lynch_Stock_Desk.ipynb) · [中文说明](README.zh-CN.md)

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
| Local model inference | Deep Agents 0.7.40, LangChain Ollama 1.2.0 | Runs the evidence lookup and selection tools against a local model. The graph checks the selected positions against the returned records and renders their citations. [Model tools](lynch_deep_agent.py) |
| Answer validation | LangGraph 1.2.20, Deep Agents 0.7.40, immutable evidence records, SHA-256 | Checks the source, company, date and required facts. Accepts a valid model selection, recovers from an invalid one using cited evidence, or abstains when sources are insufficient. The chat exposes the decision trace. [Workflow](lynch_graph.py) · [Evidence checks](desk_evidence.py) |
| Quantitative stock screening | scikit-learn KMeans, peer-relative min–max scaling | Builds value from sales yield and quality from return on assets and operating margin. Fits four clusters with seed 100 and 20 initializations, then ranks their centroids to identify long and short candidates. [Screen](market.py) |
| Evaluation and reproducibility | Python unittest, paired evaluations, Slurm for repeated model runs | Tests the UI, numeric facts, row citations and missing evidence. Replays faulty model plans and compares the same questions with the Excel corpus loaded and unloaded. The notebook and offline tests run locally. [Regression tests](test_workbook.py) · [Fault replay](harness_eval.py) · [Workbook evaluation](workbook_eval.py) |

The RAG training step fits the retrieval index on the available passages. Qwen uses its installed weights during inference. Core Python dependencies are listed in [requirements.txt](requirements.txt).

## Walk through the desk

1. In **Stock screen**, inspect the default Dow selection. The table, scatterplot, and long and short lists share the same portfolio. Use **Inspect stock** for more ratios. The handout lists 30 tickers and prints financial data for 20 of them. Open **Unrated** to see which ten lack observations.
2. In **Analyst chat**, ask **What is Apple's operating margin?** The snapshot records 0.34459, displayed as **34.46%**. Expand **Evidence** to inspect the cited row and the reading that defines operating margin.
3. Ask **Why is AAPL a short candidate?** with the default selection. Then open **Edit stock selection or load a snapshot**, remove tickers and apply the selection. The screen recomputes the scores and cluster ranks using the remaining peers.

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

The stock desk runs a compiled LangGraph 1.2.20 workflow. The completed-submission route adapts the merged Financial Verification Agent release `e51c5c31`: intake, read, evidence cards, publication. The original ordered parallel branch helper verifies cited excerpts against the retrieved source records. Local Ollama runs an official Deep Agent that calls the stock desk’s evidence tools. Offline mode uses the same graph with direct retrieval. The **Workflow trace** records executed nodes, tool calls and source checks. [Graph](lynch_graph.py) · [Agent](lynch_deep_agent.py) · [Evidence](desk_evidence.py)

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

The updated workbook contains **6,052 English question–answer pairs** on six sheets. **Risk Management grew from 250 to 1,000** with 750 entries appended at Excel rows 252–1001. The other sheets retain their original rows, including the 52 Financial Ratios entries at the end of Psychology. Both chat modes can use these course answers. The source workbook is distributed separately and supplies no per-row primary references. [Data version and verification](workbook_revision_validation.json)

## How the screen and chat work

Sales yield equals revenue per share divided by share price. Value scales that yield to 0–1 within the eligible selection. Quality averages the separately scaled return on assets and operating margin. A stock-specific PEG would require an earnings multiple and a matching growth estimate. Four distinct eligible value–quality points are required to form clusters. A tie at an extreme leaves that side empty. Sector differences and the choice of peers affect the rankings. One snapshot supports a cross-sectional screen and cannot establish historical returns.

### What evidence can answer

| Question to try | What the desk can support |
| --- | --- |
| What does Peter Lynch say about market saturation? | The teaching note cites his Fidelity interview about a retailer’s room for expansion (K14). |
| What is AAPL’s operating margin? | The handout shows 0.34459, displayed as 34.46% (S-AAPL). A separate note defines the ratio (K05). |
| What price did Peter Lynch pay for AAPL? | The snapshot contains a company quote. The corpus has no evidence of Lynch’s purchase or its price, so the desk reports insufficient evidence. |
| How does Warren Buffett use PEG? | The corpus defines PEG but contains no material establishing Buffett’s view. The desk declines the attribution. |

The publication check requires the subject and topic of an attributed claim to have support in the same passage. The lexical matching can decline unfamiliar paraphrases. Click **Evidence** on an answer to check the source yourself.

## Evaluation and development

Run the registered panel against the 6,052-row workbook from the repository directory. Prepare the retrieval models once, then run the offline and local-model checks. Start Ollama and install `qwen2.5:0.5b` before the last command.

```bash
python workbook_semantic.py --prepare
python graph_eval.py "Peter Lynch Data (1).xlsx" --details
python graph_eval.py "Peter Lynch Data (1).xlsx" --model qwen2.5:0.5b --details
```

The six paraphrases use the same questions and expected physical rows as the previous release. Each pass requires the full workbook answer and its row citation. The evaluator also records the target's rank, whether it was the only source, which model tools ran, and whether the desk recovered from a failed selection. [Evaluation code](graph_eval.py)

| With the updated workbook | Offline | Each of 3 independent Qwen runs |
| --- | ---: | ---: |
| Risk Management paraphrases, full answer and correct citation | 6/6 | 6/6 |
| Unsupported requests correctly declined | 4/4 | 4/4 |
| Original desk panel | 18/18 | 18/18 |
| Stock and reading examples with the workbook loaded | 11/11 | 11/11 |

For all six paraphrases, the expected Risk Management row (257, 415, 618, 790, 892, 1000) ranked first and appeared as the only citation. The previous release retrieved none of the six target rows in its first eight candidates. All three model runs completed both evidence tools on all 39 questions with zero service failures. Each run used extractive fallback for `duplicate_question`, `profitability`. Qwen sometimes returned ordinary text to a native tool request. In that case the same local model generated a JSON-schema function call for Deep Agents to dispatch. The report records both protocols. These results cover a fixed English development panel. [Per-run evidence and source fingerprints](graph_validation.json)

### Earlier evaluations

Each pair below used one question, one retrieved packet and the same proposed sentence IDs for both arms. A pass required the registered fact or definition with its matching source citation.

| Evaluation | Direct rendering | With harness | Release outcome |
| --- | ---: | ---: | --- |
| Local `qwen2.5:0.5b`, 8 development questions | 8/8 | 8/8 | All 8 proposals accepted, no service failures. [Recorded results](validation_summary.json) |
| 8 fixed proposals, including 5 deliberate faults | 4/8 | 8/8 | All 3 valid answers preserved verbatim. All 5 faulty proposals triggered verified extractive fallback. The repeated-ID case already met the factual scoring rule in the direct arm. [Fault replay](harness_eval.py) |

The local-model check showed equal factual coverage in both arms on eight English questions. The fault replay measures recovery from specified errors. Both evaluations use the same teaching snapshot.

To test the contribution of the course workbook, run `python workbook_eval.py "Peter Lynch Data (1).xlsx"` from the repository root. Add `--model qwen2.5:0.5b` with a running Ollama server to use local generation, or `--details` for each answer and citation. The 18 questions cover workbook wording, manually rephrased prompts, portfolio facts and requests with insufficient evidence. Each question is asked twice with the same stock selection, first using the bundled materials and then with the workbook loaded. [Workbook evaluation](workbook_eval.py)

In the previous release, on the 6,052-row workbook, three fresh Qwen2.5 0.5B runs each scored **7/18 without the workbook and 18/18 with it**. Each also passed the eight note and portfolio checks and the custom-header fixture. [Versioned model trial results](interface_validation.json)

In that release we separately asked the offline desk all 750 newly added Risk Management questions using their original wording. **749/750** returned the full course answer with the expected worksheet row. One question also appears on Strategy Development with a differently worded answer. The desk declined to choose between the two. All **6 newly rephrased questions were declined**. All **4 unsupported controls** produced the expected abstentions. The fixed 18-question score measures a narrower set of prompts. [Workbook revision tests](workbook_revision_validation.json)

The earlier question-key release scored **7/18** without the workbook and **15/18** with it in three independent model runs. With the workbook, the desk passed 7/8 verbatim questions, 1/3 rephrasings, 2/2 portfolio controls and 5/5 scope checks. It abstained on one duplicated question with differently worded answers and two unrecognized rephrasings. All three runs completed without service failures or extractive fallback. These figures describe the fixed development panel. [Trial results and source fingerprints](workbook_validation.json)

Run these commands from the project directory using the virtual environment's Python (the interpreter path in the quickstart, or `python` in an activated virtual environment).

```bash
python -m unittest discover -v
python harness_eval.py
python build_notebook.py Peter_Lynch_Stock_Desk.rebuilt.ipynb
```

The first command runs the stock, chat and interface regression tests. The second prints the paired fault cases, each arm's answer and its score. The third rebuilds the notebook under a separate filename after you edit the source or reading notes. To repeat the local-model evaluation, start Ollama with the model above and run the following in a Python notebook cell. [Model replay](model_replay.py)

```python
from model_replay import run

result = run(model="qwen2.5:0.5b")
print({key: value for key, value in result.items() if key != "results"})
```

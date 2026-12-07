# Peter Lynch Stock Desk

A Jupyter dashboard for exploring a company's fundamentals alongside Peter Lynch's investing ideas. Choose a peer group, inspect its value–quality clusters, and ask the analyst how a displayed number was calculated. Supported answers cite the selected snapshot or a reading passage.

**Course submission and presentation:** [Peter_Lynch_Stock_Desk.ipynb](Peter_Lynch_Stock_Desk.ipynb) · [中文说明](README.zh-CN.md)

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

Choose **Run → Run All Cells** in JupyterLab, then scroll to **Stock desk**. The IPYNB embeds the source, data and tests, so you can share it as a single file with anyone who has the dependencies installed. It unpacks into a temporary folder for each kernel session. Set `LYNCH_SCRATCH` before starting Jupyter to choose a different parent folder.

## Walk through the desk

1. In **Stock screen**, inspect the default Dow selection. The table, scatterplot, and long and short lists share the same portfolio. Use **Inspect stock** for more ratios. The handout lists 30 tickers and prints financial data for 20 of them. Open **Unrated** to see which ten lack observations.
2. In **Analyst chat**, ask **What is Apple's operating margin?** The snapshot records 0.34459, displayed as **34.46%**. Expand **Evidence** to inspect the cited row and the reading that defines operating margin.
3. Ask **Why is AAPL a short candidate?** with the default selection. Then open **Edit stock selection or load a snapshot**, remove tickers and apply the selection. The screen recomputes the scores and cluster ranks using the remaining peers.

### Optional local model

Install Ollama on the **same host as the Jupyter kernel**. Start the Ollama app or, when running it manually, start `ollama serve` in a separate terminal. Once the server is running, download the model in another terminal. [Ollama setup](https://docs.ollama.com/quickstart)

```bash
ollama pull qwen2.5:0.5b
```

In **Analyst chat**, select **Local Ollama**, enter `qwen2.5:0.5b`, and ask a question. The kernel connects to `127.0.0.1:11434` by default. For a custom port such as `11435`, configure `OLLAMA_HOST=127.0.0.1:11435` for the server and the Ollama CLI. Set `LYNCH_OLLAMA_PORT=11435` in the environment that launches Jupyter. [Ollama server configuration](https://docs.ollama.com/faq)

## Data and custom portfolios

The course snapshot preserves the 30 original Yahoo Finance fields printed for the 20 visible stocks in the assignment notebook. Missing values remain blank. The handout omits the observation date. The chat corpus contains 16 attributed teaching notes on Lynch's approach, financial ratios and the screen. Each note includes its source, searchable phrases and a stable ID. [Course snapshot](data/course_snapshot.csv) · [Reading notes and references](data/lynch_notes.jsonl)

To analyze other tickers, upload one UTF-8 CSV using **Load CSV**. Include every company you want to compare, with one observation date and source for all rows. Uploading replaces the active snapshot. Use USD for price and revenue per share, and decimals for returns and margins. A value of `0.14` represents 14%.

The following four **fictitious** companies illustrate the minimum fields and give the screen four distinct points to cluster.

```csv
symbol,as_of,source,currentPrice,revenuePerShare,returnOnAssets,operatingMargins
DEMOA,2025-12-31,Classroom fixture,20,12,0.08,0.14
DEMOB,2025-12-31,Classroom fixture,30,9,0.11,0.20
DEMOC,2025-12-31,Classroom fixture,15,18,0.03,0.06
DEMOD,2025-12-31,Classroom fixture,50,25,0.16,0.28
```

The reading index contains 16 authored notes. Four are based directly on interviews with Peter Lynch, ten explain general finance concepts, and two cover this project’s screen. The linked Buffett project is a software reference. [Source register and coverage](data/SOURCES.md)

## How the screen and chat work

| Component | Implementation |
| --- | --- |
| Stock screen | Sales yield equals revenue per share divided by price. Value scales that yield from 0 to 1 within the eligible selection. Quality averages the separately scaled return on assets and operating margin. K-means fits four clusters with seed 100 and 20 initializations. The unique highest and lowest mean centroid scores receive long and short labels. [Screening code](market.py) |
| RAG | A BM25 index learns term frequencies and document lengths from the notes. Phrase matches help resolve finance terms. Company-specific answers also retrieve the selected snapshot's formatted values, units and statuses. [Retriever and model client](assistant_engine.py) |
| Answer harness | The harness checks the question's scope and builds an evidence packet. Ollama selects numbered sentences from that packet. The harness verifies their IDs, uniqueness and coverage of the requested records before publication. A failed check or model call triggers a cited extractive response. Unsupported requests produce an explicit explanation. [Answer harness](answer_harness.py) |
| Interface | JupyterLab and ipywidgets connect the portfolio and the chat. pandas and scikit-learn provide the table transformations and clustering. The answer panel exposes the source passages and decision trace. [Dashboard](ui.py) |

The value axis measures sales yield. A stock-specific PEG would require an earnings multiple and a matching growth estimate. Four distinct eligible value–quality points are required to form clusters. A tie at an extreme leaves that side empty. Sector differences and the choice of peers affect the rankings. One snapshot supports a cross-sectional screen and cannot establish historical returns.

### Design provenance

The course's Buffett project illustrates separate retrieval, generation and evaluation stages. This desk also adapts three contracts from previously frozen financial RAG systems. Assignment 4 candidate 09, rev561 (fingerprint `eb242fe58f78`, archive SHA-256 prefix `0d43d7fe8301`), motivated binding each number to its source before publication. Assignment 5's `g3-freeze-1207c` (`c3c6e74b0d42`) informed entity, period and unit handling. Its direct descendant, B-line v25 (`e205221251a2`), informed the restricted evidence packet supplied to the model. [Course reference at the inspected revision](https://github.com/trivikram-bhavesh-budhabhatti/CSYE7380/tree/dc8b055c2c8d3c67d1d4a09523ccfee0d71a2b26)

### What evidence can answer

| Question to try | What the desk can support |
| --- | --- |
| What does Peter Lynch say about market saturation? | The teaching note cites his Fidelity interview about a retailer’s room for expansion (K14). |
| What is AAPL’s operating margin? | The handout shows 0.34459, displayed as 34.46% (S-AAPL). A separate note defines the ratio (K05). |
| What price did Peter Lynch pay for AAPL? | The snapshot contains a company quote. The corpus has no evidence of Lynch’s purchase or its price, so the desk reports insufficient evidence. |
| How does Warren Buffett use PEG? | The corpus defines PEG but contains no material establishing Buffett’s view. The desk declines the attribution. |

The publication check requires the subject and topic of an attributed claim to have support in the same passage. The lexical matching can decline unfamiliar paraphrases. Click **Evidence** on an answer to check the source yourself.

## Evaluation and development

Each pair below used one question, one retrieved packet and the same proposed sentence IDs for both arms. A pass required the registered fact or definition with its matching source citation.

| Evaluation | Direct rendering | With harness | Release outcome |
| --- | ---: | ---: | --- |
| Local `qwen2.5:0.5b`, 8 development questions | 8/8 | 8/8 | All 8 proposals accepted, no service failures. [Recorded results](validation_summary.json) |
| 8 fixed proposals, including 5 deliberate faults | 4/8 | 8/8 | All 3 valid answers preserved verbatim. All 5 faulty proposals triggered verified extractive fallback. The repeated-ID case already met the factual scoring rule in the direct arm. [Fault replay](harness_eval.py) |

The local-model check showed equal factual coverage in both arms on eight English questions. The fault replay measures recovery from specified errors. Both evaluations use the same teaching snapshot.

Run these commands from the project directory using the virtual environment's Python (the interpreter path in the quickstart, or `python` in an activated virtual environment).

```bash
python -m unittest -v test_market test_assistant test_ui
python harness_eval.py
python build_notebook.py Peter_Lynch_Stock_Desk.rebuilt.ipynb
```

The first command runs 23 regression tests. The second prints the paired fault cases, each arm's answer and its score. The third rebuilds the notebook under a separate filename after you edit the source or reading notes. To repeat the local-model evaluation, start Ollama with the model above and run the following in a Python notebook cell. [Model replay](model_replay.py)

```python
from model_replay import run

result = run(model="qwen2.5:0.5b")
print({key: value for key, value in result.items() if key != "results"})
```

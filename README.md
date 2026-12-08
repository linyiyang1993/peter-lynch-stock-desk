# Peter Lynch Stock Desk

Ask questions about the selected stocks, Peter Lynch's investing principles and your course workbook in a Jupyter dashboard. The default chat retrieves and quotes local evidence. Each answer links to its stock record, reading note or spreadsheet row. [Course notebook](Peter_Lynch_Stock_Desk.ipynb) · [中文说明](README.zh-CN.md)

## Run the notebook

Clone the RAG release and enter the project folder. Use Python 3.11 or 3.12.

```sh
git clone --branch rag-standalone-v1 https://github.com/linyiyang1993/peter-lynch-stock-desk.git
cd peter-lynch-stock-desk
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m jupyterlab Peter_Lynch_Stock_Desk.ipynb
```

On Windows PowerShell, create the environment with `py -3 -m venv .venv` and use `.\.venv\Scripts\python.exe` for the two commands starting with `python -m`.

Choose **Run → Run All Cells** in JupyterLab. In **Stock desk → Analyst chat**, ask **What is Apple's operating margin?** The bundled snapshot gives **34.46%** with source **S-AAPL**. Ask **What is PEG?** to see the reading cited as **K02**. In **Stock screen**, change the stock selection and click **Apply selection** to update the fundamentals table and the four-cluster screen. GitHub provides the notebook preview; interactive controls run in JupyterLab.

## Materials

| Material | Contents | How to use it |
| --- | --- | --- |
| Bundled stock snapshot | 30 fields for the 20 firms whose columns were visible in the course handout. The handout lists 30 tickers. | Compare the answer to **Inspect stock**. Use the original units and the source's available date. [CSV](data/course_snapshot.csv) |
| Bundled readings | 16 attributed notes on investing principles, financial definitions and the class screen. | Expand **Evidence** to read the cited passage. [Notes](data/lynch_notes.jsonl) · [Source guide](data/SOURCES.md) |
| Course workbook, supplied separately | The revised workbook has six sheets and 6,052 English Q&A pairs. Risk Management has 1,000 pairs. | Place `Peter Lynch Data (1).xlsx` beside the notebook before starting, or choose **Analyst chat → Load Q&A Excel**. The original filename `Peter Lynch Data.xlsx` is also recognized. Check the sheet name and physical row in **Evidence**. |

The bundled inputs work immediately after installing the base requirements. They require no API key, model server or model download. Uploading a new workbook replaces the search index for the current session.

## Enhanced workbook retrieval

For English paraphrases, install the semantic dependencies in the same environment and prepare the two pinned models once. Reload the workbook after setup. The encoder and reranker run on the CPU. `LYNCH_SEMANTIC_DIR` sets an alternative weights directory. [Models and checksums](workbook_semantic.py)

```sh
python -m pip install -r requirements-semantic.txt
python workbook_semantic.py --prepare
```

## Technical stack and skills

| Component | Implementation |
| --- | --- |
| Notebook UI | JupyterLab and ipywidgets link stock selection, scatterplot, fundamentals and analyst chat. [UI](ui.py) |
| Retrieval | BM25 and word/character TF-IDF index the notes. The workbook index searches questions and answers using lexical features and latent semantic analysis. With the optional weights, E5 and a MiniLM cross-encoder also rank passages. [Assistant](assistant_engine.py) · [Workbook index](workbook_index.py) |
| Answer construction | The desk extracts evidence-backed passages, validates source IDs and preserves row, company and unit information. [Evidence handling](desk_evidence.py) |
| Workbook import | openpyxl reads the Q&A columns and preserves worksheet and row coordinates. [Column mapping](workbook_schema.py) |
| Stock analysis | pandas and NumPy prepare the fundamentals. scikit-learn groups eligible stocks into four clusters using peer-relative sales yield, return on assets and operating margin. [Screen](market.py) |

The index is fitted on the supplied corpus. The stock screen uses one observation per company and presents fundamentals and relative groupings. [Course sources and method](data/SOURCES.md)

## Data and custom portfolios

To analyze other tickers, upload one UTF-8 CSV using **Load CSV**. Include every company you want to compare, with one observation date and source for all rows. Uploading replaces the active snapshot. Use USD for price and revenue per share, and decimals for returns and margins. A value of `0.14` represents 14%.

The following four **fictitious** companies illustrate the minimum fields and give the screen four distinct points to cluster.

```csv
symbol,as_of,source,currentPrice,revenuePerShare,returnOnAssets,operatingMargins
DEMOA,2025-12-31,Classroom fixture,20,12,0.08,0.14
DEMOB,2025-12-31,Classroom fixture,30,9,0.11,0.20
DEMOC,2025-12-31,Classroom fixture,15,18,0.03,0.06
DEMOD,2025-12-31,Classroom fixture,50,25,0.16,0.28
```

## Development

Run `python -m unittest discover -q` to exercise the offline desk. To regenerate the submission from the repository sources, run `python build_notebook.py`. [Notebook builder](build_notebook.py)

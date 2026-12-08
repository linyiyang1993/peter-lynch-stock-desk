# What evidence does the stock desk use?

The notebook includes all 16 short teaching notes and the course stock snapshot. For a question about a company, the analyst reads the active portfolio. For a question about an investment concept, it searches the note text and aliases. **Evidence** under an answer shows the passage or stock record the analyst used. The hyperlinks in those records let a reader consult the original publications. Full interviews, web articles and live market data are outside the bundled search corpus. [Reading records](lynch_notes.jsonl) · [Course data](course_snapshot.csv)

## Course Q&A workbook

The revised **Peter Lynch Data (1).xlsx** has 6,052 usable question–answer pairs. Risk Management now has 1,000 entries, including the 750 new entries at physical rows 252–1001. Personal Life, Strategy Development, Timing and Adaptability each contain 1,000. Psychology has 1,052, including 52 Financial Ratios entries at rows 1002–1053. The preceding version had 5,302 entries. The workbook importer retains sheet names and original row numbers, including rows after blank lines. The revised file's SHA-256 is `9ff3b3746a8900a29cd2a290d63776cbf64ee5e7460a4687e97ca612a3f373b7`. [Version comparison](../workbook_revision_validation.json)

These course answers have no per-row primary-source field. Some finance exercises describe the original class dashboard or hypothetical companies. Use the active stock table for observations about the portfolio on screen.

## One answer you can check by hand

Ask **What is Apple’s operating margin?** in the default portfolio. The original `PeterLynch_Assignment.ipynb` prints a Yahoo Finance `financial_data` table. In its AAPL column, the `operatingMargins` row reads **0.34459**. The bundled CSV preserves that value in the AAPL row. The dashboard multiplies by 100 and rounds to two decimal places, producing **34.46%**. The answer cites **S-AAPL** for the observation and **K05** for what the ratio means. Neither record establishes an observation date. [Snapshot CSV](course_snapshot.csv) · [Display and chat formatting](../ui.py) · [Fidelity’s operating-margin explanation](https://www.fidelity.com/learning-center/trading-investing/fundamental-analysis/management-growth-ratios)

The handout lists 30 Dow tickers. Its saved table prints 30 fields for 20 companies and collapses ten company columns behind an ellipsis. The extracted snapshot preserves visible cells and blanks. The original notebook can be identified by SHA-256 `f9f881cc03663c6f254d5e8bd937f40ed3d08f982875ff808a61df8a3250584c`. The classroom demo starts from this saved output, so repeating it does not require a Yahoo Finance account or a new quote. [Data loader and eligible-stock rules](../market.py)

## Lynch interviews

These four notes are classroom paraphrases. The passages below identify where Lynch discusses the underlying ideas. The classroom prompts about checking margins, financing or store openings apply those ideas.

| Note | Evidence in the original publication |
| --- | --- |
| **K01 · Understanding a company** | In Fidelity's November 3, 2022 conversation with Peter Lynch and Chris Kuiper, Lynch discusses understanding an owned business and its balance sheet on p. 4. On p. 5, he describes following up a product discovery with company research. [Fidelity transcript, pp. 4–5](https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/110322%20rewards%20exclusive_UnderstandtheChange-Transcript_%20F.pdf#page=4) |
| **K14 · Room for expansion** | The same transcript follows Walmart's expansion and contrasts it with retailers that had already reached many malls. The comparison starts on p. 5 and continues on p. 6. [Fidelity transcript, p. 6](https://www.fidelity.com/bin-public/060_www_fidelity_com/documents/learning-center/110322%20rewards%20exclusive_UnderstandtheChange-Transcript_%20F.pdf#page=6) |
| **K15 · Growth, turnarounds and cyclicals** | In Leslie P. Norton's *Barron's* interview, Lynch distinguishes expanding sales from profits rebounding as margins recover. See the first question in the Q&A on printed p. 18 of the December 23, 2019 issue. [Interview reprint, PDF p. 4](https://static1.squarespace.com/static/5fdd2444db95452e65aefd93/t/5fe17e47669ddd5531aaec2c/1608613448900/Combined.LynchLR.pdf#page=4) |
| **K16 · Balance-sheet resilience** | Farther down that Q&A, the interviewer asks about opportunities. Lynch discusses whether firms in struggling industries can survive until conditions improve. [Interview reprint, PDF p. 4, right column](https://static1.squarespace.com/static/5fdd2444db95452e65aefd93/t/5fe17e47669ddd5531aaec2c/1608613448900/Combined.LynchLR.pdf#page=4) |

## Financial definitions

The ten notes below use general investor-education material to explain the ratios and financial vocabulary. The numeric values for individual companies come separately from the selected snapshot.

| Note IDs | Source and locator |
| --- | --- |
| **K02** PEG, **K03** P/E | Fidelity explains the earnings multiple and how projected earnings growth enters PEG in its valuation-ratio lesson. [Company valuation ratios](https://www.fidelity.com/learning-center/trading-investing/fundamental-analysis/company-valuation-ratios) |
| **K05** operating margin, **K06** return on assets, **K12** return on equity | See the sections on each of these three measures. [Fidelity management and growth ratios](https://www.fidelity.com/learning-center/trading-investing/fundamental-analysis/management-growth-ratios) |
| **K07** debt to equity | See the entry for *Total Debt to Equity Ratio*. The ratio can be expressed in multiples or as a percent. The course's `debtToEquity` field already uses the percent convention. [Fidelity research glossary](https://www.fidelity.com/webcontent/ap010098-etf-content/18.06.0/help/research/learn_er_glossary_4.shtml) |
| **K08** revenue and earnings growth | The financial fundamentals section distinguishes sales from net income. The note uses that distinction to explain comparing growth across periods. [Fidelity fundamentals](https://www.fidelity.com/learning-center/trading-investing/fundamentals) |
| **K09** current and quick ratios, **K13** operating and free cash flow | Consult the two liquidity-ratio entries and the section on free cash flow from operations. The latter discusses differences in calculation. [Fidelity management and growth ratios](https://www.fidelity.com/learning-center/trading-investing/fundamental-analysis/management-growth-ratios) |
| **K11** gross and net margins | The income-statement section traces sales through cost of sales to gross profit, then through other expenses and taxes to net income. These are the two profit levels used in the note. [SEC beginners’ guide to financial statements](https://www.sec.gov/about/reports-publications/beginners-guide-financial-statements) |

## Course method

**K04** explains the desk’s sales yield and peer-relative value score. **K10** explains the four-cluster screen, centroid ranking and directional labels. Their sources are the course's K-means exercise and the implemented `screen()` function. These two notes document the authors’ scoring choices. [Screen implementation](../market.py)

## Questions to try in class

| Question | Evidence available in the default desk |
| --- | --- |
| What does PEG compare? | **K02** supplies a definition. A stock-specific historical PEG would also need a dated earnings multiple and a matching growth estimate. |
| How does Peter Lynch think about cyclicals? | **K15** explains why rising earnings alone can misidentify a cyclical recovery as sustained growth. |
| Where does a retailer have room to expand? | **K14** describes geographic expansion and saturation. The full exchange is available from the linked transcript. |
| What is JPM's operating margin? | JPM's financial column is among the ten omitted by the handout. The desk reports the missing evidence. An uploaded, sourced snapshot can supply this field. |
| What returns did the short candidates earn next year? | The desk has one cross-section. Measuring that outcome requires subsequent prices, a holding period and a defined portfolio-return calculation. |

For a question about a passage outside these notes, use the interview or lesson link to check the original. To make an additional passage searchable in a future build, add an attributed teaching note with a unique ID, title, aliases and text, then rebuild the notebook. [Notebook builder](../build_notebook.py)

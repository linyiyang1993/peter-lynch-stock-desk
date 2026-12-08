# Peter Lynch 股票分析台

在同一个 Jupyter 界面选择股票、查看基本面，并用英文询问当前组合或 Peter Lynch 的投资理念。默认问答直接引用本地资料。回答下的 **Evidence** 可以展开核对股票记录、教学笔记或 Excel 的原始行。[课程 Notebook](Peter_Lynch_Stock_Desk.ipynb) · [English README](README.md)

## 怎么跑

使用 Python 3.11 或 3.12。macOS 和 Linux 可在终端运行以下命令。

```sh
git clone --branch rag-standalone-v1 https://github.com/linyiyang1993/peter-lynch-stock-desk.git
cd peter-lynch-stock-desk
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m jupyterlab Peter_Lynch_Stock_Desk.ipynb
```

Windows PowerShell 用户用 `py -3 -m venv .venv` 创建环境，然后用 `.\.venv\Scripts\python.exe` 执行以上两条 `python -m` 命令。

在 JupyterLab 选择 **Run → Run All Cells**。打开 **Stock desk → Analyst chat**，输入 **What is Apple's operating margin?**，可以看到快照里的 **34.46%** 和股票引用 **S-AAPL**。再问 **What is PEG?**，展开教学笔记 **K02** 核对定义。公开仓库可预览 Notebook，交互控件在本机 JupyterLab 中运行。基础问答无需 API key、Ollama 或模型下载。

## 材料

| 材料 | 内容 | 怎么用 |
| --- | --- | --- |
| 内置股票快照 | 作业列出 30 只股票，其中 20 家的 30 个原始字段可见。 | 在 **Stock screen** 选择股票，点 **Apply selection** 更新聚类和比较，在 **Inspect stock** 核对数值。[CSV](data/course_snapshot.csv) |
| 内置阅读材料 | 16 条有出处的笔记，覆盖 Lynch 的投资理念、财务概念和课堂筛选方法。 | 在答案下展开 **Evidence** 看引用原文。[语料](data/lynch_notes.jsonl) · [出处](data/SOURCES.md) |
| 单独提供的课程 Excel | 新版六张表共 6,052 条英文问答，其中 Risk Management 有 1,000 条。 | 将 `Peter Lynch Data (1).xlsx` 放在 Notebook 旁再启动，或点 **Analyst chat → Load Q&A Excel** 上传。旧文件名 `Peter Lynch Data.xlsx` 也可识别。答案引用保留原始工作表名和行号。 |

## 增强工作簿检索

若要检索与 Excel 原问题措辞相差较远的英文提问，在同一环境安装语义检索依赖并一次性准备模型，然后重新加载工作簿。E5 和 MiniLM 在本机 CPU 上运行。权重位置可用 `LYNCH_SEMANTIC_DIR` 指定。[模型版本与校验](workbook_semantic.py)

```sh
python -m pip install -r requirements-semantic.txt
python workbook_semantic.py --prepare
```

## 技术栈与技能

| 功能 | 实现 |
| --- | --- |
| UI | JupyterLab、ipywidgets 连接选股控件、散点图、基本面表和聊天框。[界面](ui.py) |
| 检索 | 笔记采用 BM25 与词和字符 TF-IDF；工作簿索引检索原问题和答案，结合词项特征与潜在语义分析。准备好附加权重后启用 E5 及 MiniLM 重排。[问答](assistant_engine.py) · [工作簿索引](workbook_index.py) |
| 答案与引用 | 从检索材料抽取原文，发布前核对证据编号、来源、公司和单位。[证据核验](desk_evidence.py) |
| 表格与选股 | openpyxl 读取问答列，pandas 和 NumPy 处理行情，scikit-learn 根据当前组合的销售收益率、资产回报率和营业利润率进行四簇 K-means 筛选。[表格映射](workbook_schema.py) · [筛选](market.py) |

RAG 在提供的语料上拟合检索索引。股票部分展示单期基本面与相对分组。自选股票 CSV 的字段约定与可复制样例见[英文说明](README.md#data-and-custom-portfolios)。运行 `python -m unittest discover -q` 检查离线流程，运行 `python build_notebook.py` 从仓库源码重新生成 Notebook。

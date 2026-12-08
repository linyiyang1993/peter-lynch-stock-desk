# Peter Lynch 股票分析台

用同一个界面查看公司的基本面、比较价值与质量分组，并向聊天助手追问数值或投资概念。课堂提交件是内嵌股票快照、阅读笔记、源码和测试的 [Peter_Lynch_Stock_Desk.ipynb](Peter_Lynch_Stock_Desk.ipynb)。[English README](README.md)

[技术栈与技能](#技术栈与技能) · [答题材料](#用什么材料答题) · [测试命令](#代码和验证)

## 怎么跑

下载或克隆仓库后，进入包含 `requirements.txt` 的目录，使用 Python 3.11 或更新版本。本地演示经过 Python 3.12 验证。

**macOS / Linux**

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

在 JupyterLab 中选择 **Run → Run All Cells**，然后滚动到 **Stock desk**。默认的 **Offline evidence** 模式使用本地材料，无需 API key。若希望在课堂上展示模型参与回答，请在 Jupyter 内核所在主机安装并启动 Ollama，运行 `ollama pull qwen2.5:0.5b`，然后在 **Analyst chat → Deep Agent · Local Ollama** 填写该模型名。自选端口可分别用 Ollama 的 `OLLAMA_HOST` 与内核的 `LYNCH_OLLAMA_PORT` 配置。

在已安装依赖的环境里运行 `python workbook_semantic.py --prepare`，会下载经过校验的本地 CPU 语义检索模型。已有权重可用 `LYNCH_SEMANTIC_DIR` 指定位置。准备完即可离线使用，Excel 问答留在本机。未准备权重时使用词项检索。[模型与指纹](workbook_semantic.py)

## 技术栈与技能

| 技能 | 使用的技术 | 在项目中负责什么 |
| --- | --- | --- |
| 交互界面 | Python 3.11+、JupyterLab、IPython、ipywidgets、HTML/CSS、内联 SVG | 通过控件回调联动股票选择、价值与质量散点图、基本面表和聊天框。上传 Excel 后可在回答下展开引用。[界面代码](ui.py) |
| 数据处理 | pandas、NumPy、openpyxl、jsonschema | 校验 CSV 字段和单位，用 openpyxl 只读导入 Excel，JSON Schema 校验本地模型提出的列映射；保留工作表名、原始行号和数字答案。[股票数据加载](market.py) · [Excel 导入](workbook_index.py) |
| RAG 检索 | BM25、词与字符 TF-IDF、本地 E5 向量与 MiniLM 重排 | 从笔记正文与标题取候选；Excel 同时检索问句和答案，与原题措辞不同的问法也可命中。公司数值从当前组合取，回答可追溯到笔记、Excel 行或股票记录。[笔记检索](assistant_engine.py) · [题库索引](workbook_index.py) |
| 本地模型推理 | Deep Agents 0.7.40、LangChain Ollama 1.2.0 | 模型拆分问题、自选数据源、改写检索词，需要计算时以本轮查到的数值为输入。每次工具调用记录参数和结果。[模型决策](lynch_deep_agent.py) · [检索与计算](agent_sources.py) |
| 回答验证 | LangGraph 1.2.20、Deep Agents 0.7.40、不可变证据记录、SHA-256 | 把回答中的每个结论绑定到本轮证据，核对数字和引用。对于重新表述的结论，本地模型另做支持性检查。[LangGraph 工作流](lynch_graph.py) · [发布核验](assistant_engine.py) |
| 量化选股 | scikit-learn KMeans、组内最小–最大归一化 | 用销售收益率衡量价值，用资产回报率和营业利润率衡量质量。固定种子 100、初始化 20 次，拟合四簇并按簇中心得分生成多空候选。[筛选实现](market.py) |
| 自动化测试 | Python unittest、Notebook 构建脚本 | 检查界面控件、快照数值、Excel 行号、Agent 工具和发布前的证据核验。[来源与计算器测试](test_agent_sources.py) · [Agent 测试](test_deep_agent.py) |

本项目的 RAG 训练步骤是用语料拟合检索索引，Qwen 推理时沿用已安装的模型权重。Python 依赖及版本范围见 [requirements.txt](requirements.txt)。

两种模式通过同一张 LangGraph 图依次完成输入、检索、核验和发布。默认的 **Offline evidence** 按原始问题检查资料范围及支持程度，输出带引用的原文。选择 **Deep Agent · Local Ollama** 后，模型可以把同一个问题拆成多次查询，分别查当前股票组合、教学笔记或已加载的工作簿。模型读到结果后可以调整检索词、换资料源，或用带编号的数值调用计算器。计算结果和输入来源均可追溯。[图入口](lynch_graph.py) · [模型工具](lynch_deep_agent.py) · [来源与计算器](agent_sources.py)

### Excel 如何绑定输入

上传课程 Excel 时，助手按表头自动绑定问题列和答案列，交换列顺序也能导入。遇到自定义表头，可先选 **Deep Agent · Local Ollama**、填写模型名再上传；本地模型在导入时根据表头和少量单元格样例逐列标记问题、答案和元数据。导入器将角色绑定到物理列，检查两列不同、已知角色未被调换；多个样例明确指出问题方向时，也会拒绝反向映射。若其余候选列取值固定，系统还会检查各行问题能否分别检索到同一行的答案，再对答案列加约束。在 **Import mapping** 可查看实际使用的列和跳过的工作表。股票 CSV 使用带单位和观察日期的独立契约。[列映射](workbook_schema.py) · [接口核查](docs/interface-audit.md)

## 演示顺序

1. 打开 **Stock screen**。默认显示作业附件列出的 30 只道指股票。20 只有可核对的财务列；其余 10 只标记无数据。快照日期在原附件里没有记录。
2. 打开 **Analyst chat**，用英文询问所选公司的营业利润率，展开 **Evidence**。在 **Inspect stock** 中核对该公司的对应指标与单位。
3. 询问 Lynch 如何判断公司的增长空间，点开引用的教学笔记，查看访谈出处。
4. 在股票编辑区添加、删除代码，再点 **Apply selection**。图、表和名单按新组合计算。**Load CSV** 可以替换为自选股票快照，导入格式及四家虚构公司的可运行样例见[英文说明](README.md#data-and-custom-portfolios)。

## 用什么材料答题

| 提问类型 | 程序查什么 | 可核对的位置 |
| --- | --- | --- |
| 某公司的数值 | 课程附件中可见的 20 家公司、每家 30 个原始字段。保留原单位和缺失值。 | [快照 CSV](data/course_snapshot.csv) |
| Lynch 的生平、选股、时机、风险、适应性、心理和财务比率 | 课程 Excel 的六张工作表共有 **6,052 条英文问答**，其中 **Risk Management 有 1,000 条**。 | 在回答下展开 **Evidence** 可见工作表和原始行号。 |
| Lynch 怎么判断增长空间或周期复苏 | 16 条教学笔记中有 4 条直接依据 Lynch 访谈。另有 10 条解释通用财务概念，2 条解释本项目方法。聊天索引收录这些笔记的文字。 | [阅读语料](data/lynch_notes.jsonl) · [来源与适用范围](data/SOURCES.md) |
| 为什么股票进入多头或空头候选 | 本次组合里的销售收益率、资产回报率、营业利润率和四簇 K-means。按簇中心得分排序，极端并列时该方向留空。 | [筛选实现](market.py) |

课程服务器会自动加载已登记的新版 Excel。在自己的电脑上，把 **Peter Lynch Data (1).xlsx** 放在 Notebook 旁，然后运行全部单元格。也兼容旧文件名 **Peter Lynch Data.xlsx**。在 **Analyst chat → Load Q&A Excel** 上传文件可以替换当前会话的题库。展开 **Import mapping**，可核对每张表的入库数量以及实际采用的问答列。

股票分组用于比较同一份快照中的公司及其财务指标。

## 核对模型的工作过程

在 **Analyst chat** 里选择 **Deep Agent · Local Ollama**，用英文提问。例如，可以让它比较当前选择的两家公司的毛利率并求百分点差。展开回答下的 **Evidence** 核对所引材料。再展开 **Workflow trace**，在 `deep_agent` 下查看每轮查询选了哪个资料源、用了哪些检索词。`steps` 按顺序列出调用经过，发生计算时可以看到输入和结果分别对应哪些证据编号。

发布前，系统检查每个结论是否引用了已查到的片段，以及数字能否从该结论绑定的证据中找到。直接摘录可以发布原文；模型自行组织的结论还要由本地模型核对证据是否支持。如果该项检查失败，系统可以用已选中的证据原文回退作答，标记为 `extractive-fallback`。模型请求出错时，系统可以通过离线检索恢复作答。回退或资料不足的原因都会记录在 trace 里。[发布与引用核验](assistant_engine.py)

## 代码和验证

在仓库目录使用已安装依赖的虚拟环境执行以下命令。

```bash
python -m unittest discover -v
python build_notebook.py Peter_Lynch_Stock_Desk.rebuilt.ipynb
```

第一条命令检查界面、股票筛选、来源工具、计算器与答案发布。第二条命令用当前源码和教学材料生成新版 Notebook。在 JupyterLab 中打开生成的文件，选择 **Run → Run All Cells** 即可使用更新后的界面。[Notebook 构建](build_notebook.py)

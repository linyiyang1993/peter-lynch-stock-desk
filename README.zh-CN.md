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
| 本地模型推理 | Deep Agents 0.7.40、LangChain Ollama 1.2.0 | 本地模型通过工具取得证据、选择位置。图中的核验步骤将位置绑定到实际来源，界面显示最终模式、工具回执与引用。[模型工具](lynch_deep_agent.py) |
| 回答验证 | LangGraph 1.2.20、Deep Agents 0.7.40、不可变证据记录、SHA-256 | 核对来源、公司、日期和必答事实，检查模型选的句子编号。模型输出无效时回退到带引用的原文；材料不足时拒答。界面显示判断记录。[LangGraph 工作流](lynch_graph.py) · [证据核验](desk_evidence.py) |
| 量化选股 | scikit-learn KMeans、组内最小–最大归一化 | 用销售收益率衡量价值，用资产回报率和营业利润率衡量质量。固定种子 100、初始化 20 次，拟合四簇并按簇中心得分生成多空候选。[筛选实现](market.py) |
| 测试与复现 | Python unittest、配对对照测试、Slurm | 回归测试覆盖控件、数值、Excel 行号和拒答。固定提案用来测回退，同一组问题在加载 Excel 前后各问一次。集群用 Slurm 重复运行本地模型，个人电脑可直接跑离线测试。[回归测试](test_workbook.py) · [故障回放](harness_eval.py) · [Excel 对照](workbook_eval.py) |

本项目的 RAG 训练步骤是用语料拟合检索索引，Qwen 推理时沿用已安装的模型权重。Python 依赖及版本范围见 [requirements.txt](requirements.txt)。

问答从 `LynchAssistant.ask()` 进入 LangGraph 1.2.20 编译图。它按已合并的 Financial Verification Agent `e51c5c31` 的已完成提交路径调度输入、检索、证据核验和发布。引用核验使用上游的有序并行分支模块。使用 **Deep Agent · Local Ollama** 时，官方 Deep Agents 通过工具取得证据并选择出处；离线模式在同一张图上直接检索。展开 **Workflow trace** 可以检查真实执行节点、模型调用和引用。[图入口](lynch_graph.py) · [Deep Agent](lynch_deep_agent.py) · [本地证据](desk_evidence.py)

### Excel 如何绑定输入

上传课程 Excel 时，助手按表头自动绑定问题列和答案列，交换列顺序也能导入。遇到自定义表头，可先选 **Deep Agent · Local Ollama**、填写模型名再上传；本地模型在导入时根据表头和少量单元格样例逐列标记问题、答案和元数据。导入器将角色绑定到物理列，检查两列不同、已知角色未被调换；多个样例明确指出问题方向时，也会拒绝反向映射。若其余候选列取值固定，系统还会检查各行问题能否分别检索到同一行的答案，再对答案列加约束。在 **Import mapping** 可查看实际使用的列和跳过的工作表。股票 CSV 使用带单位和观察日期的独立契约。[列映射](workbook_schema.py) · [接口核查](docs/interface-audit.md)

## 演示顺序

1. 打开 **Stock screen**。默认显示作业附件列出的 30 只道指股票。20 只有可核对的财务列；其余 10 只标记无数据。快照日期在原附件里没有记录。
2. 打开 **Analyst chat**，输入 `What is AAPL's operating margin?`，展开 **Evidence**。表中的营业利润率原值为 0.34459，回答显示 34.46%，引用 `S-AAPL`。
3. 提问 `What does Peter Lynch say about market saturation?`，打开证据对照 Lynch 访谈的出处。公司数值和投资理念分别从快照和阅读材料取得。
4. 在股票编辑区添加、删除代码，再点 **Apply selection**。图、表和名单按新组合计算。**Load CSV** 可以替换为自选股票快照，导入格式及四家虚构公司的可运行样例见[英文说明](README.md#data-and-custom-portfolios)。

## 用什么材料答题

| 提问类型 | 程序查什么 | 可核对的位置 |
| --- | --- | --- |
| 某公司的数值 | 课程附件中可见的 20 家公司、每家 30 个原始字段。保留原单位和缺失值。 | [快照 CSV](data/course_snapshot.csv) |
| Lynch 的生平、选股、时机、风险、适应性、心理和财务比率 | 新版课程 Excel 有 **6,052 条问答**，其中 **Risk Management 从 250 条增至 1,000 条**。新题追加在该表 Excel 第 252–1001 行。 | 在回答下展开 **Evidence** 可见工作表和原始行号。其余五张表沿用原内容，包括 **Psychology** 末尾的 52 条财务比率题。[数据版本与核验](workbook_revision_validation.json) |
| Lynch 怎么判断增长空间或周期复苏 | 16 条教学笔记中有 4 条直接依据 Lynch 访谈。另有 10 条解释通用财务概念，2 条解释本项目方法。聊天索引收录这些笔记的文字。 | [阅读语料](data/lynch_notes.jsonl) · [来源与适用范围](data/SOURCES.md) |
| 为什么股票进入多头或空头候选 | 本次组合里的销售收益率、资产回报率、营业利润率和四簇 K-means。按簇中心得分排序，极端并列时该方向留空。 | [筛选实现](market.py) |

课程服务器会自动加载已登记的新版 Excel。在自己的电脑上，把 **Peter Lynch Data (1).xlsx** 放在 Notebook 旁，然后运行全部单元格。也兼容旧文件名 **Peter Lynch Data.xlsx**。在 **Analyst chat → Load Q&A Excel** 上传文件可以替换当前会话的题库。展开 **Import mapping**，可核对每张表的入库数量以及实际采用的问答列。

股票分组是课堂横截面分析，只有一份快照，无法据此计算历史交易收益。Lynch 原著全文、个人持仓成本和 Buffett 股东信都不在问答语料里。

问 `What price did Peter Lynch pay for AAPL?` 时，公司的快照股价无法证明 Lynch 有过这笔交易。问 `How does Buffett use PEG?` 时，通用的 PEG 释义也无法证明 Buffett 的看法。新版在这两种情况下会说明缺少对应材料。检查依赖词汇匹配，陌生的同义表述也可能被保守拒答。

## 代码和验证

[证据核验](desk_evidence.py) 检查当次股票范围、日期、字段、单位、来源和回答所需的证据。启用 Ollama 时，模型选取证据句，harness 决定发布、回退或说明资料不足。UI 会显示实际模式和所引证据。

以下命令使用刚刚安装依赖的虚拟环境中的 Python。

复测六道大幅改写题时，使用 6,052 行版本的工作簿，在仓库目录执行下列命令。最后一条需要先启动 Ollama 并安装 `qwen2.5:0.5b`。

```bash
python workbook_semantic.py --prepare
python graph_eval.py "Peter Lynch Data (1).xlsx" --details
python graph_eval.py "Peter Lynch Data (1).xlsx" --model qwen2.5:0.5b --details
```

沿用上一版登记的六道英文改写题和目标行。计分核对 Excel 答案全文和物理行引用，同时检查目标排名、是否只引用该行、模型是否调用两个工具，以及是否通过抽取回退才答对。[评分代码](graph_eval.py)

| 加载新版工作簿后 | 离线 | Qwen 三次独立试跑，每次 |
| --- | ---: | ---: |
| 风险管理改写题，核对答案全文及行号 | 6/6 | 6/6 |
| 资料不足，正确拒答 | 4/4 | 4/4 |
| 原来登记的题组 | 18/18 | 18/18 |
| 同时加载工作簿时的股票与阅读示例 | 11/11 | 11/11 |

六题对应 Risk Management 表的 Excel 第 257、415、618、790、892、1000 行。上一版六个目标都没进前八；这一版每题目标都排第一，且只引用该行。三个模型进程各在 39 道题上完成了查找和选择两个工具，服务失败为 0。每次均在 `duplicate_question`, `profitability` 使用了抽取回退。 Qwen 在原生工具调用中有时返回普通文本，程序会让同一本地模型按 JSON Schema 生成调用，再由 Deep Agents 执行。结果文件记录了两种调用协议。这里的分数限于这组固定英文题。[逐次结果与版本指纹](graph_validation.json)

### 历史评测

单独检验 Excel 的作用可运行 `python workbook_eval.py "Peter Lynch Data (1).xlsx" --details`。程序用相同的股票组合，把 18 道题分别在加载前后各问一次，检查回答内容和引用。若本机已启动 Ollama，可加 `--model qwen2.5:0.5b`。报告会分开列出 Excel 原题、改写题、股票题和资料不足时的表现。[对照测试](workbook_eval.py)

在上一版程序和 6,052 条的题库上，Qwen2.5 0.5B 三次独立启动，固定 18 题均从未加载时的 **7/18** 提升到加载后的 **18/18**。每次也通过了 8 道笔记与股票题，以及自定义表头的导入、作答与行号核验。[各版模型试跑结果](interface_validation.json)

在上一版离线桌面上逐题重放新增的 750 道风险管理原题。**749/750** 返回了 Excel 全文和正确行号。剩余一题也出现在 Strategy Development 表，两条答案的解释详略不同，系统拒答。另测的 **6 道大幅改写题均拒答**，**4 道缺少材料的对照题均按预期拒答**。这组结果区分了原题查证和改写检索的表现。[新版题库测试](workbook_revision_validation.json)

旧版按问句匹配时，三次独立启动 Qwen 的结果相同，加载前 **7/18**，加载后 **15/18**。加载后的分项为原题 7/8、改写题 1/3、股票组合题 2/2、边界题 5/5。三道未通过的题均被拒答，其中一题在两张表里重复且答案写法不同，另外两题的改写未命中。每次均无模型服务失败或抽取回退。此结果来自一组固定开发题。[测试摘要与版本指纹](workbook_validation.json)

```bash
python -m unittest discover -v
python harness_eval.py
python build_notebook.py Peter_Lynch_Stock_Desk.rebuilt.ipynb
```

第三条命令会另存一份待执行的 Notebook。修改代码或阅读材料后，在这份新文件中执行 **Run All Cells** 即可验证。真实模型的开发题对照结果见[逐题计分](validation_summary.json)；固定故障回放在 8 个候选提案中从 4/8 提高到 8/8。两项衡量的是引用与答案覆盖，适用范围见[评测说明](README.md#evaluation-and-development)。

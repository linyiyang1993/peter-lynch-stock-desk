# Peter Lynch 股票分析台

用同一个界面查看公司的基本面、比较价值与质量分组，并向聊天助手追问数值或投资概念。课堂提交件是内嵌数据、源码和测试的 [Peter_Lynch_Stock_Desk.ipynb](Peter_Lynch_Stock_Desk.ipynb)。[English README](README.md)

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

在 JupyterLab 中选择 **Run → Run All Cells**，然后滚动到 **Stock desk**。默认的 **Offline evidence** 模式使用本地材料，无需 API key。若希望在课堂上展示模型参与回答，请在 Jupyter 内核所在主机安装并启动 Ollama，运行 `ollama pull qwen2.5:0.5b`，然后在 **Analyst chat → Local Ollama** 填写该模型名。自选端口可分别用 Ollama 的 `OLLAMA_HOST` 与内核的 `LYNCH_OLLAMA_PORT` 配置。

## 技术栈与技能

| 技能 | 使用的技术 | 在项目中负责什么 |
| --- | --- | --- |
| 交互界面 | Python 3.11+、JupyterLab、IPython、ipywidgets、HTML/CSS、内联 SVG | 通过控件回调联动股票选择、价值与质量散点图、基本面表和聊天框。上传 Excel 后可在回答下展开引用。[界面代码](ui.py) |
| 数据处理 | pandas、NumPy、openpyxl | 校验 CSV 字段和单位，以只读方式导入 Excel，保留工作表名、原始行号和数字答案。[股票数据加载](market.py) · [Excel 导入](workbook_index.py) |
| RAG 检索 | 手写 BM25、短语匹配、问句归一化索引 | 16 条阅读笔记按词频检索，Excel 按原题和可识别的改写检索。公司数值从当前组合取，回答可追溯到笔记、Excel 行或股票记录。[笔记检索](assistant_engine.py) · [题库索引](workbook_index.py) |
| 本地模型推理 | Ollama HTTP API、Qwen2.5 0.5B、JSON Schema | 模型从检索结果中选择有编号的证据句。离线模式直接提取证据，两种模式共用发布检查。[模型调用](assistant_engine.py) |
| 回答验证 | 自编 Python `AnswerHarness`、不可变证据记录、SHA-256 | 核对来源、公司、日期和必答事实，检查模型选的句子编号。模型输出无效时回退到带引用的原文；材料不足时拒答。界面显示判断记录。[Harness 实现](answer_harness.py) |
| 量化选股 | scikit-learn KMeans、组内最小–最大归一化 | 用销售收益率衡量价值，用资产回报率和营业利润率衡量质量。固定种子 100、初始化 20 次，拟合四簇并按簇中心得分生成多空候选。[筛选实现](market.py) |
| 测试与复现 | Python unittest、配对对照测试、Slurm | 回归测试覆盖控件、数值、Excel 行号和拒答。固定提案用来测回退，同一组问题在加载 Excel 前后各问一次。集群用 Slurm 重复运行本地模型，个人电脑可直接跑离线测试。[回归测试](test_workbook.py) · [故障回放](harness_eval.py) · [Excel 对照](workbook_eval.py) |

本项目的 RAG 训练步骤是用语料拟合检索索引，Qwen 推理时沿用已安装的模型权重。Python 依赖及版本范围见 [requirements.txt](requirements.txt)。

## 演示顺序

1. 打开 **Stock screen**。默认显示作业附件列出的 30 只道指股票。20 只有可核对的财务列；其余 10 只标记无数据。快照日期在原附件里没有记录。
2. 打开 **Analyst chat**，输入 `What is AAPL's operating margin?`，展开 **Evidence**。表中的营业利润率原值为 0.34459，回答显示 34.46%，引用 `S-AAPL`。
3. 提问 `What does Peter Lynch say about market saturation?`，打开证据对照 Lynch 访谈的出处。公司数值和投资理念分别从快照和阅读材料取得。
4. 在股票编辑区添加、删除代码，再点 **Apply selection**。图、表和名单按新组合计算。**Load CSV** 可以替换为自选股票快照，导入格式及四家虚构公司的可运行样例见[英文说明](README.md#data-and-custom-portfolios)。

## 用什么材料答题

| 提问类型 | 程序查什么 | 可核对的位置 |
| --- | --- | --- |
| 某公司的数值 | 课程附件中可见的 20 家公司、每家 30 个原始字段。保留原单位和缺失值。 | [快照 CSV](data/course_snapshot.csv) |
| Lynch 的生平、选股、时机、风险、适应性、心理和财务比率 | 将自己的 `Peter Lynch Data.xlsx` 放在 Notebook 旁再运行，或在 **Analyst chat** 上传。两种聊天模式都能检索其中的 5,302 条英文问答。 | 展开 **Evidence** 可见工作表和行号。共 6 张表，52 条财务比率题在 **Psychology** 表末尾。 |
| Lynch 怎么判断增长空间或周期复苏 | 16 条教学笔记中有 4 条直接依据 Lynch 访谈。另有 10 条解释通用财务概念，2 条解释本项目方法。聊天索引收录这些笔记的文字。 | [阅读语料](data/lynch_notes.jsonl) · [来源与适用范围](data/SOURCES.md) |
| 为什么股票进入多头或空头候选 | 本次组合里的销售收益率、资产回报率、营业利润率和四簇 K-means。按簇中心得分排序，极端并列时该方向留空。 | [筛选实现](market.py) |

股票分组是课堂横截面分析，只有一份快照，无法据此计算历史交易收益。Lynch 原著全文、个人持仓成本和 Buffett 股东信都不在问答语料里。

问 `What price did Peter Lynch pay for AAPL?` 时，公司的快照股价无法证明 Lynch 有过这笔交易。问 `How does Buffett use PEG?` 时，通用的 PEG 释义也无法证明 Buffett 的看法。新版在这两种情况下会说明缺少对应材料。检查依赖词汇匹配，陌生的同义表述也可能被保守拒答。

## 代码和验证

[AnswerHarness](answer_harness.py) 检查当次股票范围、日期、字段、单位、来源和回答所需的证据。启用 Ollama 时，模型选取证据句，harness 决定发布、回退或说明资料不足。UI 会显示实际模式和所引证据。

以下命令使用刚刚安装依赖的虚拟环境中的 Python。

单独检验 Excel 的作用可运行 `python workbook_eval.py "Peter Lynch Data.xlsx" --details`。程序用相同的股票组合，把 18 道题分别在加载前后各问一次，检查回答内容和引用。若本机已启动 Ollama，可加 `--model qwen2.5:0.5b`。报告会分开列出 Excel 原题、改写题、股票题和资料不足时的表现。[对照测试](workbook_eval.py)

三次独立启动 Qwen 的结果相同，加载前 **7/18**，加载后 **15/18**。加载后的分项为原题 7/8、改写题 1/3、股票组合题 2/2、边界题 5/5。三道未通过的题均被拒答，其中一题在两张表里重复且答案写法不同，另外两题的改写未命中。每次均无模型服务失败或抽取回退。此结果来自一组固定开发题。[测试摘要与版本指纹](workbook_validation.json)

```bash
python -m unittest discover -v
python harness_eval.py
python build_notebook.py Peter_Lynch_Stock_Desk.rebuilt.ipynb
```

第三条命令会另存一份待执行的 Notebook。修改代码或阅读材料后，在这份新文件中执行 **Run All Cells** 即可验证。真实模型的开发题对照结果见[逐题计分](validation_summary.json)；固定故障回放在 8 个候选提案中从 4/8 提高到 8/8。两项衡量的是引用与答案覆盖，适用范围见[评测说明](README.md#evaluation-and-development)。

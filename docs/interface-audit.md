# 接口与配置核查

核查范围为仓库应用、Notebook 交付入口和评测脚本。下面的路径都能在一次本地演示中使用。

| 入口 | 当前契约 | 核查结果与复现入口 |
| --- | --- | --- |
| Excel 导入 | openpyxl 流式读取。按表头绑定角色并保留物理列号、工作表、行号和文件 SHA-256。自定义表头由本地 Ollama 按列提议角色，再按实际单元格核对方向。若其余备选列均为常量，唯一变化列也须有逐行配对证据才可从样例约束答案列。JSON Schema 校验最终物理列号。 | 标准课程表头离线可用。可在 **Import mapping** 检查实际映射和跳过的表。未知字段的语义需要检查，模型可能选错一个结构上合法的列。[映射测试](../test_workbook_schema.py) |
| Excel 检索 | 标准语义配置同时从 E5 与词项索引取候选，用 MiniLM 对问题和问答段落重新排序，保留物理行号。向量缓存按实际问答文本及顺序区分不同列映射。 | 展开 Workflow trace 检查返回的前八行；未准备语义权重时，使用词项通道。原题与自然改写分别计分。[检索](../workbook_index.py) · [权重](../workbook_semantic.py) |
| 阅读笔记 | 使用标题、别名和正文建立 BM25、词与字符 TF-IDF 索引。harness 核验引用及归属。 | 删除了生平词黑名单和“命中别名或两个标题词”的召回门槛。若相似工作簿行只覆盖同一人名，或数值例题引入了题干没给的条件，系统还会核对阅读笔记是否直接支持问题。市场饱和与 PEG 定义在加载完整工作簿时也有回归用例。[检索](../assistant_engine.py) · [笔记测试](../test_notes.py) |
| 股票 CSV 与筛选 | 通过 pandas 校验代码、同一观察日和来源。收益率与利润率用小数输入，负债权益比沿用来源百分数。scikit-learn 四簇 KMeans 使用种子 100，初始化 20 次。 | 股票数值优先查当前组合，Excel 里的课堂例子不能覆盖它。保留缺失值、单位、并列和样本数检查。原作业快照缺日期。[数据实现](../market.py) · [数值测试](../test_market.py) |
| 模型与发布 | LangGraph 依次执行 intake、read、cards、publish。本地模型模式使用 Deep Agents 调用证据工具。工作表、笔记及股票记录均保留可回查的来源。 | 检查 Workflow trace 的节点、实际模型请求、工具名与选中位置。图与工具调用在本地隔离宿主的 LangSmith 追踪配置。检索未支持的问题会拒答，服务异常时单列回退模式。[编排](../lynch_graph.py) · [模型工具](../lynch_deep_agent.py) |
| UI 与 Notebook | 离线为默认模式。换工作簿保留已有笔记索引和股票组合。Notebook 每次运行使用独立临时目录，并清理上次内核导入的模块与路径。 | 股票详情有默认选择；上传失败沿用当前有效数据。单文件交付由与仓库相同的模块和测试生成。Notebook 和直接启动的桌面共用新版 Excel 的发现顺序。[UI 测试](../test_ui.py) · [Notebook 构建](../build_notebook.py) |
| 评测 | 固定课堂题按预先定义的事实和行号评分，故障回放验证已知的错误提案。 | 严格比对用于计分，评分函数独立于问答流程。六道改写题按答案全文、引用和检索排名评分。每次模型试跑另计双工具完成、服务失败及抽取回退。[固定面板复测](../graph_eval.py) · [本版结果](../graph_validation.json)。[Excel 对照](../workbook_eval.py) · [模型回放](../model_replay.py) |

### 在 Notebook 重放新增的 750 道原题

加载新版课程 Excel 并运行全部单元格后，可另开一个代码单元，在默认股票组合上逐题核对原表答案、行号和行内引用。

```python
book = desk.bot.workbook
assert book.digest == "9ff3b3746a8900a29cd2a290d63776cbf64ee5e7460a4687e97ca612a3f373b7"
missed = []
for row_number in range(252, 1002):
    row_id = f"W4-R{row_number}"
    expected = book.catalog[row_id]
    reply = desk.bot.ask(expected.title, desk.evidence, desk.known)
    cited = any(s["id"] == row_id and s["source"] == expected.source
                and s["text"] == expected.text for s in reply["sources"])
    if not cited or f"{expected.text} [{row_id}]" not in reply["text"]:
        missed.append(row_id)
print(f"{750 - len(missed)}/750", missed)
```

前一版按数据和代码指纹保留了各版试跑。早期方案出现过服务端无法处理列约束、主题列被当成答案列两种问题。最终版本在三次独立试跑中均正确绑定自定义表头的第 3 列为问题、第 1 列为答案，并从相应工作表行作答。新版风险管理原题与新改写题另行评测。[接口试跑](../interface_validation.json) · [题库更新核验](../workbook_revision_validation.json)

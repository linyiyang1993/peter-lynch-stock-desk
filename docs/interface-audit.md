# 接口与配置核查

以下入口适用于本地 JupyterLab 内核中的课程分析台。

| 入口 | 当前契约 | 在界面中核对 |
| --- | --- | --- |
| Excel 导入 | openpyxl 流式读取。按表头绑定角色并保留物理列号、工作表、行号和文件 SHA-256。自定义表头由本地 Ollama 按列提议角色，再按实际单元格核对方向。若其余备选列均为常量，唯一变化列也须有逐行配对证据才可从样例约束答案列。JSON Schema 校验最终物理列号。 | 标准课程表头离线可用。可在 **Import mapping** 检查实际映射和跳过的表。[映射测试](../test_workbook_schema.py) |
| Excel 检索 | 本地 E5 与词项索引返回候选，MiniLM 对源问题和问答段落重排。向量缓存区分实际问答文本及行序。 | 展开 **Evidence** 核对工作表名和物理行号。可先运行 `python workbook_semantic.py --prepare` 准备本地权重。[工作簿检索](../workbook_index.py) · [权重准备](../workbook_semantic.py) |
| 股票 CSV 与筛选 | pandas 校验代码、单位和观察日期。收益率与利润率使用小数，负债权益比采用来源百分数。scikit-learn 对当前组合执行四簇 KMeans。 | 在 **Stock screen** 更改股票并点 **Apply selection**。单只股票的数据、散点和多空名单都使用本次选择。[筛选实现](../market.py) |
| 本地 Agent | 模型可以调用 `research` 拆分查询，选择股票快照、笔记或工作簿。它可改写查询、切换数据源和重试。计算器按本轮出现过的数值编号校验操作数和单位。 | 在 **Analyst chat** 选择 **Deep Agent · Local Ollama**，展开 **Workflow trace**，查看 `deep_agent.source_queries` 和有序的 `steps`。计算结果可沿操作数编号追溯原始数值。[Agent](../lynch_deep_agent.py) · [数据工具](../agent_sources.py) |
| 离线问答 | **Offline evidence** 对原问题执行固定的资料范围和证据支持检查，使用合格资料的原文及出处作答。 | 同一答案下的 **Evidence** 展示所选来源。**Workflow trace** 记录股票范围、工作簿候选、本次决定及原因。[离线规则](../desk_evidence.py) |
| 答案发布 | LangGraph 依次执行 intake、read、cards、publish。每个模型结论绑定到当前轮次已取回的片段，计算结果绑定到操作数。新表述的结论另做本地模型核验。 | **Workflow trace** 记录已核对的引用，发生改写核验时记录 `claim_verification`。若结论无法通过核验，可回退到已选的带引用原文；缺少证据时提示资料不足。[编排](../lynch_graph.py) · [结论核验](../assistant_engine.py) |
| Notebook 交付 | Notebook 将课程快照、笔记、应用和测试写入该内核的临时目录。工作簿可放在 Notebook 旁或从 **Load Q&A Excel** 上传。 | 运行所有单元格。切换工作簿后可在 **Import mapping** 查看每张表使用的列，展开回答中的 **Evidence** 可核对替换后的来源。[界面](../ui.py) · [Notebook 构建](../build_notebook.py) |

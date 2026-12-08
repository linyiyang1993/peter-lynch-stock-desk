# 数据接口

| 输入 | 格式及来源 | 如何核对 |
| --- | --- | --- |
| 股票快照 | 内置 CSV 保留课程表中的代码、原始字段和缺失值。上传 CSV 时提供日期和来源。 | 在 Stock screen 修改股票选择，查看 Inspect stock，然后与聊天答案的股票引用核对。[行情导入](../market.py) |
| 阅读笔记 | JSONL 的每条笔记包含唯一编号、标题、别名、正文和出处。 | 在 Analyst chat 中询问投资概念，展开 Evidence 查看原文。[阅读材料](../data/SOURCES.md) |
| 课程 Excel | 每张工作表按问题列和答案列建索引，引用保留物理行号。支持课程工作表的标准表头。 | 在 Analyst chat 上传文件，在 Import mapping 查看使用的列，在回答下核对出处。[导入](../workbook_schema.py) · [检索](../workbook_index.py) |
| 语义检索 | 准备本地权重后，E5 从工作簿段落中检索候选，MiniLM 对候选重排。 | 在内核所在环境准备依赖与模型，重新加载工作簿。[准备方法](../README.zh-CN.md#增强工作簿检索) |

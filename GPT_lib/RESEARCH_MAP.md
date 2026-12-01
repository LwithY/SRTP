# 六条重点路线：论文、上游代码与本项目落点

对照对象为 `../workbuddy/` 中的“电力看经济”智能体。借鉴范围以可复核的月度/季度用电分析为准；各篇的实验数据、训练权重、硬件控制和模型性能结论不能直接迁移。下文路径均相对仓库根目录，函数名可直接搜索定位。

## 1. TS-Agent：迭代观察与证据链

- 原文：[TS-Agent](https://arxiv.org/abs/2510.07432)，本地 `papers/ts_agent.pdf`。参考对话使用了较早版本题名，现行 arXiv 题名为 *Understanding and Reasoning Over Raw Time Series via Iterative Insight Gathering*。作者代码未在官方论文页核实到。
- 值得用：先按问题选择统计工具、读取结果、再决定下一步；最后把结论和具体观察关联，而非一次性猜答案。
- 本项目：`workbuddy/src/powerecon/agent/loop.py::AgentLoop.run` 每轮 `plan → dispatch → observe`，保存带 `observation_id` 与 SHA-256 的完整 `*_evidence.jsonl`；`tools/report_tools.py::submit_conclusion` 要求证据中的工具确实在本次运行中成功执行，`contract.py::Evidence` 记录观察 ID；`agent/prompts.py` 明示验证与因果边界。
- 未复现论文模型训练或作者未公开代码；当前质量门核验**证据来源关系**，不自动证明自然语言主张为真。

## 2. TimeART：原子工具和工具使用评估

- 原文：[TimeART](https://arxiv.org/abs/2601.13653)，本地 `papers/timeart.pdf`；官方论文页未核实到作者代码。
- 值得用：把时间序列问题拆成小工具调用，让工具输入/输出有稳定结构；用任务集检查工具选择与答案。
- 本项目：`workbuddy/src/powerecon/tools/base.py::tool`、`dispatch` 和 `openai_tools` 导出 Pydantic/JSON Schema；新增 `tools/forecast_tools.py::forecast_electricity`、`tools/inspection_tools.py::inspect_anomaly`、`tools/evidence_tools.py::search_events` 与 `assess_hypotheses`；`workbuddy/evals/questions.yaml` 和 `tests/test_research_integration.py` 验证能力边界。
- 没有复制 TimeART 的 21 个工具，也没有声称本地 20 题评测等同其 TimeToolBench。

## 3. SocioDojo：假设、取证、反证

- 原文：[ICLR 论文](https://proceedings.iclr.cc/paper_files/paper/2024/hash/5f7367f5686e6e1592e64209d172b91d-Abstract-Conference.html)，本地 `papers/sociodojo.pdf`；[作者仓库](https://github.com/chengjunyan1/SocioDojo)，本地 `code/sociodojo/source/` 和 ZIP。仓库 `LICENSE` 为 MIT。
- 上游精确位置：`Agent/analyst.py::ChatAnalyst` 在 `Agent/prompts/analyst_instruct.py::hypothesis_proof` 指导下提出假设、请求证明；`Agent/assistant.py::ChatAssistant` 获取支持或反驳材料；`Agent/actuator.py::ChatActuator` 执行行动；`Env/interfaces/query.py` 提供信息查询入口。
- 本项目：`workbuddy/src/powerecon/tools/diagnosis_tools.py::explain_anomaly` 先产生候选原因；`tools/evidence_tools.py::assess_hypotheses` 对每个 `cause_id` 列支持、反证、缺失资料和可追溯来源；`search_events` 只接受带日期与 URL 的事件记录；`agent/planner.py::RulePlanner._decide` 把假设核查插入结论前。
- 采用其职责分解思想，没有复制交易环境、多智能体通信或外部搜索账户流程。事件匹配仍只是候选解释。

## 4. From News to Forecast：事件截止时间与预测反思

- 原文：[NeurIPS 论文](https://proceedings.neurips.cc/paper_files/paper/2024/file/6aef8bffb372096ee73d98da30119f89-Paper-Conference.pdf)，本地 `papers/from_news_to_forecast.pdf`；[作者仓库](https://github.com/daydreamer-amelia/From_News_to_Forecast)，本地 `code/from_news_to_forecast/` 源码（固定提交 `c285bc0744b5a21a3119cfb7042f5783e4a437d0`）。仓库 `LICENSE` 为 MIT。
- 上游精确位置：`Agent/code/reselect_news.py::fetch_news` 与 `reselect_news_procedure` 按时间挑选新闻；`justify_news_format_final.py::justify_news_format_final` 规范事件结构；`AU_LF_dataload_final.py::format_news` 将地区事件合入样本；`gpt_news_evaluation.py::validation_with_evaluation_agent` 和 `gpt_chain_of_thoughts` 用真实值/误差复盘新闻选择。
- 本项目：`workbuddy/src/powerecon/tools/evidence_tools.py::search_events` 将 `event_date`、`published_at`、`source_url`、`region_code` 分开，`known_by` 在预测时切掉晚发表的信息；`tools/forecast_tools.py::_rolling_backtest` 只在 `as_of` 内滚动回测，比较两种季节基线的 MAE；`agent/planner.py` 查询预测起点前的事件并明示没有量化新闻冲击。
- 当前地区包没有真实事件 CSV，不能声称已做新闻增强预测。没有迁入其 LLM 新闻筛选、负荷模型训练或“事后新闻”进入事前预测的做法；如需补资料，按 `../workbuddy/docs/events_schema.md` 加入可核查记录。

## 5. X-GridAgent 与 RePower：电力领域编排和反馈改进

这条路线包含两项独立研究，故分别列出。

### X-GridAgent

- 原文：[X-GridAgent](https://arxiv.org/abs/2512.20789)，本地 `papers/x_gridagent.pdf`。官方论文页未核实到作者代码。
- 值得用：将用户电网问题经规划、工具协调、领域知识检索和结果综合变成可追溯执行过程。
- 本项目：`workbuddy/src/powerecon/agent/planner.py::RulePlanner` 与 `LLMPlanner` 做规划，`agent/loop.py::AgentLoop.run` 协调调用，`tools/knowledge_tools.py` 查图谱与知识，`tools/base.py::dispatch` 统一执行，`tools/report_tools.py::submit_conclusion` 结构化收束。
- 领域是“用电与经济信号”而非电网潮流/优化；没有照搬未经核实的源码，也没有电网仿真能力。

### RePower

- 原文：[Patterns/PMC 论文](https://pmc.ncbi.nlm.nih.gov/articles/PMC12010440/)，本地 `papers/repower.pdf`（正文加附录）；[原始代码与数据](https://doi.org/10.5281/zenodo.14216501)，本地 `code/repower/RePower.zip` 和 `code/repower/source/`。源码许可条款见 `code/repower/source/license.txt`。
- 上游精确位置：`RePower_function.ipynb` 的 *first stage iterations*、*second stage iterations* 和 `funcPool` / `funcGroup` 以执行误差与评价结果筛选并改进函数；`execution_part.py::matlab_execution` 捕获执行反馈；`task/base.txt` 与 `task/task_*.txt` 定义任务和评价要求。
- 本项目：`workbuddy/src/powerecon/tools/forecast_tools.py::_rolling_backtest` 根据历史 MAE 选择季节朴素法/季节增量法；`agent/planner.py::RulePlanner._exhausted` 对失败工具设重试上限并收束；`agent/loop.py` 记录错误与完整观察；`evals/run_eval.py` 用固定问题集验收。这里借鉴“先执行与评估，再选择”的小范围机制。
- 没有实现 RePower 的 LLM 自动写代码、函数池进化、MATLAB 或实验设备控制；这几项与当前项目任务及部署条件不相符。

## 6. AnomaMind：粗筛、复核、评价

- 原文：[AnomaMind](https://arxiv.org/abs/2602.13807)，本地 `papers/anomamind.pdf`；[作者仓库](https://github.com/ustc-time-series/AnomaMind)，本地 `code/anomamind/source/` 和 ZIP。上游 `LICENSE` 文件仅有“MIT License”标题，条款正文未附。
- 上游精确位置：`src/AnomaMind/core/Locator.py::Locator` 粗定位；`Actor.py::Actor` 选工具查看局部；`Detector.py::Detector` 形成检测结果；`Evaluator.py::Evaluator` 判断是否重做；`tool.py::create_detector_tools` 提供局部统计/放大工具；`workflows/AnomaAgent.py` 连接各阶段。
- 本项目：`workbuddy/src/powerecon/tools/detect_tools.py::detect_anomaly` 用 STL 残差粗筛；`tools/inspection_tools.py::inspect_anomaly` 用历史同季同比稳健分布复核指定期次，避免把长期趋势误当单期异常；`tools/evidence_tools.py::assess_hypotheses` 核查可能解释；`agent/planner.py::RulePlanner._decide` 在最终结论前调用复核与假设评估。
- 没有迁入视觉定位、专用强化学习训练、异常数据集或模型权重。本项目的复核不是对论文指标的复现。

## 运行与核验

```powershell
Set-Location workbuddy
$env:PYTHONPATH='src'
& '.\.venv\Scripts\python.exe' -m pytest tests -q -p no:cacheprovider
& '.\.venv\Scripts\python.exe' evals\run_eval.py
& '.\.venv\Scripts\python.exe' -m powerecon ask '2025年1月浙江用电同比下降是经济原因吗？'
```

规则规划器默认拒绝把截止 2025-03 的浙江数据当成 2026 年当前未来预测。历史回测可直接调用 `forecast_electricity` 并设置 `as_of`；要做现在的前瞻预测，需要先更新地区数据包。大模型 API 仍需通过 `LLMPlanner` 回调接入。

# SRTP 电力看经济智能体

本项目用地区用电、产业增加值、天气和节假日数据分析用电变化。用户可以用自然语言查询某段时期的用电异常，查看趋势、季节和残差分解，并核查天气、日历、经济指标及数据口径能否解释异常。分析结果附带数据来源、限制和工具调用记录。

## 快速运行

需要 Python 3.10 或更新版本。默认使用规则规划器，安装依赖后即可用仓库内的浙江、江苏样例离线运行。

```bash
git clone https://github.com/LwithY/SRTP.git
cd SRTP/workbuddy
python -m venv .venv
```

在 Windows PowerShell 中运行 `.\.venv\Scripts\Activate.ps1`，在 macOS 或 Linux 中运行 `source .venv/bin/activate`。激活后执行下面的命令。

```bash
python -m pip install -e ".[dev]"
python -m powerecon regions
python -m powerecon inspect --region zhejiang
python -m powerecon ask "2025年1月浙江用电同比下降是经济原因吗？" --region zhejiang
python -m pytest -q
```

用 `python -m powerecon tools --format md` 查看工具及输入参数。接入大模型、添加地区数据包和导出报告的方法见[主程序文档](workbuddy/README.md)。

## 仓库目录

| 目录 | 内容 |
| --- | --- |
| [workbuddy](workbuddy/) | 当前主程序、地区数据包、工具层、规则与大模型规划接口、评测和回归测试 |
| [STL](STL/) 与 [STL 分解](STL分解/) | 用电与经济时间序列的 STL 分解脚本、诊断表和示例图 |
| [浙江知识图谱](浙江电力经济知识图谱/)与[江苏知识图谱](江苏电力经济知识图谱%281%29/) | 图谱数据、数据说明和导入脚本 |
| [数据处理](data_process/) | 天气数据获取示例 |
| [完整代码与教程](电力看经济智能体_完整代码与教程/)、[早期原型](files/)与 [DeepSeek 实验](deepseek_work/) | 历史实现、教程和实验样例。预训练权重与本地缓存可按对应教程重新生成 |
| [开题答辩](开题答辩/)与[中期答辩](中期答辩PPT/) | 项目背景、技术路线与阶段进展材料 |
| [研究资料索引](GPT_lib/) | 相关论文、上游代码来源和研究路线对照 |

## 数据与结果

浙江和江苏样例覆盖的时间、单位与数据口径见[地区数据包](workbuddy/region_packs/)中的说明。分析以历史异常诊断为主，候选解释需要结合可核查证据判断。使用样例运行短期用电预测或回测时，应按数据包的观测窗口选择基准日期。

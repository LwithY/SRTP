# 地区事件库格式

在 `region_packs/<地区>/data/events.csv` 放置已核实的新闻、公告或政策。当前自带地区包没有事件库；`search_events` 会返回 `available=false`，不会编造外部证据。

CSV 必需表头：

```csv
event_id,event_date,published_at,title,summary,source_url,region_code,sector,cause_id
```

- `event_id`：资料记录的稳定唯一 ID。
- `event_date`：事件发生日期，建议 `YYYY-MM-DD`；不等于发表日期。
- `published_at`：原文发表日期或带时区时间。工具统一到 `Asia/Shanghai`，`known_by` 会排除预测起点之后才发表的记录。
- `title`、`summary`：准确转述原文，不能把猜测写成事实。
- `source_url`：可核查的 `http://` 或 `https://` 原始链接。无有效 URL 的行会被跳过。
- `region_code`：与 `region.yaml` 的地区编码相同，或 `CN`（全国性事件）。
- `sector`：可选产业标签。
- `cause_id`：可选，仅用于与诊断候选做**候选匹配**。目前可填写 `data_construction`、`spring_festival_shift`、`holiday_effect`、`weather_load`、`economic_activity`、`structural_change`。匹配仍不能证明因果。

使用：

```python
from powerecon.runtime import make_context
from powerecon.tools import dispatch

ctx = make_context("zhejiang")
result = dispatch("search_events", {
    "start": "2025-01", "end": "2025-01", "known_by": "2025-01"
}, ctx)
print(result.payload)
```

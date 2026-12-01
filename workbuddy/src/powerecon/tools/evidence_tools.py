"""事件资料与“假设—证据”核查；外部资料必须有日期和原始链接。"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
from pydantic import BaseModel, Field

from ..series_utils import parse_period
from .base import ToolContext, tool
from .diagnosis_tools import ExplainArgs, explain_anomaly


class SearchEventsArgs(BaseModel):
    start: str | None = Field(default=None, description="事件起始日期或月份。")
    end: str | None = Field(default=None, description="事件结束日期或月份。")
    query: str | None = Field(default=None, description="在事件标题、摘要和产业标签中查找关键词。")
    known_by: str | None = Field(default=None, description="仅保留此日之前已经发表的资料，预测时必须设置，防止未来信息泄露。")
    limit: int = Field(default=10, ge=1, le=50)


class EventRecord(BaseModel):
    event_id: str
    event_date: str
    published_at: str
    title: str
    summary: str
    source_url: str
    region_code: str
    sector: str | None = None
    cause_id: str | None = None


class EventSearchResult(BaseModel):
    available: bool
    source_path: str | None = None
    n_matches: int = 0
    events: list[EventRecord] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _end_of_period(label: str) -> pd.Timestamp:
    parsed = parse_period(label)
    if parsed is None:
        raise ValueError(f"无法解析期次或日期：{label}")
    text = str(label).strip()
    if len(text) == 7 and text[4] == "-":
        return parsed + pd.offsets.MonthEnd(0) + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    if "Q" in text.upper():
        return parsed + pd.offsets.QuarterEnd(0) + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    if len(text) == 10:
        return parsed + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    return parsed


def _local_timestamp(value: str) -> pd.Timestamp | None:
    parsed = parse_period(value)
    if parsed is not None and parsed.tzinfo is not None:
        return parsed.tz_convert("Asia/Shanghai").tz_localize(None)
    return parsed


@tool(
    name="search_events",
    description=(
        "搜索地区数据包 data/events.csv 中有原始 URL、发生日期和发表日期的新闻或政策。"
        "可以用时间、关键词以及 known_by 限制可见资料；预测时必须设置 known_by，"
        "保证不会使用预测起点之后才发表的新闻。检索命中只代表时间和主题相关，"
        "不能自动当成异常的因果证明。没有事件库时会明确返回 available=false。"
    ),
    args_model=SearchEventsArgs,
    returns="EventSearchResult：可核查的事件元数据与资料链接，或明确的资料缺口",
    tags=("knowledge", "events"),
)
def search_events(ctx: ToolContext, args: SearchEventsArgs) -> BaseModel:
    path: Path = ctx.region.pack_dir / "data" / "events.csv"
    if not path.is_file():
        return EventSearchResult(available=False, notes=[
            "该地区尚未配置 data/events.csv；没有独立新闻或政策资料，不能声称已完成外部取证。"
        ])
    df = pd.read_csv(path, dtype=str).fillna("")
    needed = {"event_id", "event_date", "published_at", "title", "summary", "source_url", "region_code"}
    missing = needed - set(df.columns)
    if missing:
        raise ValueError(f"events.csv 缺少列：{sorted(missing)}")
    start = parse_period(args.start) if args.start else None
    end = _end_of_period(args.end) if args.end else None
    known_by = _end_of_period(args.known_by) if args.known_by else None
    query = (args.query or "").strip().casefold()
    found: list[EventRecord] = []
    skipped = 0
    for row in df.to_dict(orient="records"):
        event_date = _local_timestamp(row["event_date"])
        published = _local_timestamp(row["published_at"])
        url = urlparse(row["source_url"])
        if event_date is None or published is None or url.scheme not in ("http", "https") or not url.netloc:
            skipped += 1
            continue
        if row["region_code"] not in (ctx.region.info.code, "CN"):
            continue
        if start is not None and event_date < start:
            continue
        if end is not None and event_date > end:
            continue
        if known_by is not None and published > known_by:
            continue
        if query and query not in " ".join((row["title"], row["summary"], row.get("sector", ""))).casefold():
            continue
        found.append(EventRecord(
            event_id=row["event_id"], event_date=str(event_date.date()),
            published_at=str(published.date()), title=row["title"], summary=row["summary"],
            source_url=row["source_url"], region_code=row["region_code"],
            sector=row.get("sector") or None, cause_id=row.get("cause_id") or None,
        ))
    found.sort(key=lambda x: (x.event_date, x.published_at), reverse=True)
    return EventSearchResult(
        available=True, source_path=str(path), n_matches=len(found), events=found[: args.limit],
        notes=[
            "事件只说明资料记录了相应事实；是否解释用电变化仍需统计和反证核查。",
            *( [f"跳过 {skipped} 条缺日期或有效来源 URL 的记录。"] if skipped else [] ),
        ],
    )


class AssessHypothesesArgs(BaseModel):
    dataset_id: str = Field(description="异常对应的用电量数据集 id。")
    period: str = Field(description="需要解释的异常期次，例如 2024-08。")


class HypothesisRecord(BaseModel):
    cause_id: str
    cause_name: str
    causal_status: str
    statistical_or_context_evidence: list[str]
    external_sources: list[str]
    counter_evidence: list[str]
    missing_evidence: list[str]
    verdict: str


class HypothesisAssessment(BaseModel):
    dataset_id: str
    period: str
    hypotheses: list[HypothesisRecord]
    external_evidence_available: bool
    notes: list[str]


@tool(
    name="assess_hypotheses",
    description=(
        "把异常诊断得到的每个候选原因拆成假设、已有统计或上下文证据、外部事件来源、反证和缺失证据。"
        "事件需在同月发生且经 source_url 追溯；event 表的 cause_id 必须显式匹配候选原因。"
        "即使命中事件，也只标为待验证的候选解释，不升级为已证因果。"
        "适合在 explain_anomaly 之后做最终结论的证据核查。"
    ),
    args_model=AssessHypothesesArgs,
    returns="HypothesisAssessment：逐项假设的支持、反证、缺口和外部来源",
    tags=("analysis", "evidence"),
)
def assess_hypotheses(ctx: ToolContext, args: AssessHypothesesArgs) -> BaseModel:
    explanation = explain_anomaly(ctx, ExplainArgs(dataset_id=args.dataset_id, period=args.period))
    events = search_events(ctx, SearchEventsArgs(start=args.period, end=args.period, limit=50))
    records: list[HypothesisRecord] = []
    for cause in explanation.event.candidate_causes:
        matched = [e.source_url for e in events.events if e.cause_id == cause.cause_id]
        supporting = [cause.evidence] if cause.evidence else []
        opposing = [cause.counter_evidence] if cause.counter_evidence else []
        missing = list(cause.required_evidence)
        if cause.cause_id in ("economic_activity", "structural_change") and not matched:
            missing.append("缺少与该地区、该期和该候选原因对应的独立新闻或政策原文。")
        records.append(HypothesisRecord(
            cause_id=cause.cause_id, cause_name=cause.cause_name,
            causal_status=cause.causal_status.value,
            statistical_or_context_evidence=supporting, external_sources=matched,
            counter_evidence=opposing, missing_evidence=missing,
            verdict="candidate_with_external_context" if matched else "candidate_unverified",
        ))
    return HypothesisAssessment(
        dataset_id=args.dataset_id, period=explanation.event.period,
        hypotheses=records, external_evidence_available=bool(events.events),
        notes=["候选原因与新闻同月出现只是时间相关，不构成因果证明。", *events.notes],
    )

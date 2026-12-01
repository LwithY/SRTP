"""验证研究借鉴后新增的关键判断边界。"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from powerecon.agent import AgentLoop, RulePlanner
from powerecon.ingest import _discover_datasets
from powerecon.runtime import make_context
from powerecon.tools import dispatch


def test_load_series_yoy_uses_same_month_last_year():
    ctx = make_context("zhejiang")
    result = dispatch("load_series", {"dataset_id": "electricity_monthly"}, ctx)
    assert result.ok, result.error
    df = ctx.region.series("electricity_monthly").sort_values("period")
    latest = df.iloc[-1]
    prior = df[df["period"] == latest["period"] - pd.DateOffset(years=1)].iloc[0]
    expected = (latest["value"] - prior["value"]) / abs(prior["value"])
    assert result.payload.yoy_pct == pytest.approx(expected)
    assert result.payload.mom_pct != pytest.approx(expected)


def test_forecast_backtest_does_not_read_after_as_of():
    ctx = make_context("zhejiang")
    result = dispatch("forecast_electricity", {
        "dataset_id": "electricity_monthly", "as_of": "2024-12", "horizon": 3,
    }, ctx)
    assert result.ok, result.error
    forecast = result.payload
    assert forecast.observed_through == "2024-12"
    assert [p.period for p in forecast.points] == ["2025-01", "2025-02", "2025-03"]
    assert forecast.backtest_origins >= 3
    assert forecast.backtest_mae[forecast.method] == min(forecast.backtest_mae.values())
    assert all(p.lower <= p.prediction <= p.upper for p in forecast.points)


def test_event_search_excludes_articles_published_after_known_by(tmp_path: Path):
    ctx = make_context("zhejiang")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "events.csv").write_text(
        "event_id,event_date,published_at,title,summary,source_url,region_code,sector,cause_id\n"
        "e1,2025-01-10,2025-01-11,测试事件甲,政策,http://example.org/one,CN-ZJ,工业,economic_activity\n"
        "e2,2025-01-10,2025-04-01,测试事件乙,政策,http://example.org/two,CN-ZJ,工业,economic_activity\n",
        encoding="utf-8",
    )
    ctx.region.pack_dir = tmp_path
    result = dispatch("search_events", {
        "start": "2025-01", "end": "2025-01", "known_by": "2025-01",
    }, ctx)
    assert result.ok, result.error
    assert [event.event_id for event in result.payload.events] == ["e1"]


def test_quality_gate_rejects_unobserved_tool_claim():
    ctx = make_context("zhejiang")
    ctx.cache_set("question", "测试")
    ctx.cache_set("tool_calls", [])
    ctx.cache_set("evidence_log", [])
    result = dispatch("submit_conclusion", {
        "conclusion": "测试结论", "causal_status": "observed", "confidence": 0.2,
        "evidence": [{"claim": "无来源的数字", "tool": "detect_anomaly", "value": "99"}],
        "counter_evidence": ["反证"], "uncertainty": ["数据不足"],
    }, ctx)
    assert not result.ok
    assert "未成功执行" in (result.error or "")


def test_repeated_tool_evidence_requires_specific_observation_id():
    ctx = make_context("zhejiang")
    ctx.cache_set("question", "测试重复工具")
    ctx.cache_set("tool_calls", ["load_series", "load_series"])
    ctx.cache_set("evidence_log", [
        {"tool": "load_series", "observation_id": "obs-001"},
        {"tool": "load_series", "observation_id": "obs-002"},
    ])
    arguments = {
        "conclusion": "测试结论", "causal_status": "observed", "confidence": 0.2,
        "evidence": [{"claim": "来自第一次查询", "tool": "load_series"}],
        "counter_evidence": ["反证"], "uncertainty": ["数据不足"],
    }
    ambiguous = dispatch("submit_conclusion", arguments, ctx)
    assert not ambiguous.ok
    assert "observation_id" in (ambiguous.error or "")
    arguments["evidence"][0]["observation_id"] = "obs-001"
    specific = dispatch("submit_conclusion", arguments, ctx)
    assert specific.ok, specific.error
    assert specific.payload.evidence[0].observation_id == "obs-001"


def test_rule_agent_writes_auditable_evidence_ledger(tmp_path: Path):
    ctx = make_context("zhejiang", artifacts_root=tmp_path)
    result = AgentLoop(ctx, RulePlanner(), trace_dir=tmp_path).run("2025年1月浙江用电同比下降是经济原因吗？")
    assert result.ok, result.error
    assert result.evidence_path is not None
    ledger = [json.loads(line) for line in Path(result.evidence_path).read_text(encoding="utf-8").splitlines()]
    ids = {item["observation_id"] for item in ledger}
    assert ledger and all(len(item["payload_sha256"]) == 64 for item in ledger)
    assert all(e.observation_id in ids for e in result.conclusion.evidence)
    assert "assess_hypotheses" in result.tool_sequence


def test_inspect_anomaly_compares_same_season_growth():
    ctx = make_context("zhejiang")
    result = dispatch("inspect_anomaly", {
        "dataset_id": "electricity_monthly", "period": "2025-01",
    }, ctx)
    assert result.ok, result.error
    review = result.payload
    df = ctx.region.series("electricity_monthly")
    current = float(df.loc[df["period"] == pd.Timestamp("2025-01-01"), "value"].iloc[0])
    previous = float(df.loc[df["period"] == pd.Timestamp("2024-01-01"), "value"].iloc[0])
    assert review.yoy_pct == pytest.approx((current - previous) / abs(previous))
    assert review.n_historical_yoy >= 3
    assert review.verdict in {"seasonal_growth_outlier", "not_confirmed_by_seasonal_growth", "insufficient_growth_history"}


def test_event_cutoff_handles_publication_timezone(tmp_path: Path):
    ctx = make_context("zhejiang")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "events.csv").write_text(
        "event_id,event_date,published_at,title,summary,source_url,region_code\n"
        "before,2025-01-31,2025-01-31T23:00:00+08:00,事前,摘要,https://example.org/a,CN-ZJ\n"
        "after,2025-01-31,2025-02-01T00:00:00+08:00,事后,摘要,https://example.org/b,CN-ZJ\n",
        encoding="utf-8",
    )
    ctx.region.pack_dir = tmp_path
    result = dispatch("search_events", {"known_by": "2025-01"}, ctx)
    assert result.ok, result.error
    assert [event.event_id for event in result.payload.events] == ["before"]


def test_events_file_is_not_misclassified_as_a_numeric_dataset(tmp_path: Path):
    ctx = make_context("jiangsu")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "events.csv").write_text(
        "event_id,event_date,published_at,title,summary,source_url,region_code\n"
        "one,2025-01-01,2025-01-02,政策,摘要,https://example.org/one,CN-JS\n",
        encoding="utf-8",
    )
    ctx.region.pack_dir = tmp_path
    assert _discover_datasets(ctx.region) == []


def test_current_forecast_refuses_stale_observations(tmp_path: Path):
    ctx = make_context("zhejiang", artifacts_root=tmp_path)
    result = AgentLoop(ctx, RulePlanner(), trace_dir=tmp_path).run("预测未来3个月浙江用电量")
    assert result.ok, result.error
    assert "forecast_electricity" not in result.tool_sequence
    assert "只到" in result.conclusion.conclusion
    assert "更新" in result.conclusion.conclusion

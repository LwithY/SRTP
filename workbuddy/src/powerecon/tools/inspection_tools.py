"""对粗筛异常做同季节历史对照，避免只凭 STL 一个分数下结论。"""

from __future__ import annotations

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from ..contract import Frequency
from ..series_utils import mad, parse_period, period_label
from .base import ToolContext, tool


class InspectAnomalyArgs(BaseModel):
    dataset_id: str = Field(description="先用 detect_anomaly 粗筛出的数据集。")
    period: str = Field(description="要复核的具体期次。")
    column: str | None = Field(default=None, description="覆盖数值列。")


class AnomalyInspection(BaseModel):
    dataset_id: str
    period: str
    observed: float
    seasonal_reference_median: float | None = None
    seasonal_peer_deviation_pct: float | None = None
    n_seasonal_references: int
    yoy_pct: float | None = None
    historical_yoy_median: float | None = None
    historical_yoy_scale: float | None = None
    n_historical_yoy: int = 0
    verdict: str
    notes: list[str]


@tool(
    name="inspect_anomaly",
    description=(
        "对 detect_anomaly 粗筛出的月度或季度期次，再与以前相同月份或季度的观测对照。"
        "返回同季节中位数、相对偏离，并比较该期同比与历史同季同比的稳健范围。"
        "同比对照可减少长期趋势造成的误报，但不是因果归因；短样本会明确标注。"
    ),
    args_model=InspectAnomalyArgs,
    returns="AnomalyInspection：同季节历史对照与证据是否足够的说明",
    tags=("analysis", "anomaly"),
)
def inspect_anomaly(ctx: ToolContext, args: InspectAnomalyArgs) -> BaseModel:
    info = ctx.region.datasets.get(args.dataset_id)
    if info is None:
        raise KeyError(f"没有数据集 {args.dataset_id}。")
    if info.frequency not in (Frequency.MONTHLY, Frequency.QUARTERLY):
        raise ValueError("当前复核只适用于月频或季频数据。")
    target = parse_period(args.period)
    if target is None:
        raise ValueError(f"无法解析期次 {args.period}")
    df = ctx.region.series(args.dataset_id, column=args.column).sort_values("period")
    matched = df[df["period"] == target]
    if len(matched) != 1:
        raise ValueError(f"{args.period} 不存在或重复，不能复核。")
    observed = float(matched.iloc[0]["value"])
    if info.frequency is Frequency.MONTHLY:
        peers = df[(df["period"].dt.month == target.month) & (df["period"] < target)]
    else:
        peers = df[(df["period"].dt.quarter == target.quarter) & (df["period"] < target)]
    reference = peers["value"].to_numpy(dtype=float)
    reference = reference[np.isfinite(reference)]
    label = period_label(target, info.frequency)
    if len(reference) < 3:
        return AnomalyInspection(
            dataset_id=args.dataset_id, period=label, observed=observed,
            n_seasonal_references=len(reference), verdict="insufficient_history",
            notes=["同季节历史不足 3 期，不能独立复核粗筛异常。"],
        )
    median = float(np.median(reference))
    deviation = (observed - median) / abs(median) if abs(median) > 1e-12 else None
    by_period = dict(zip(df["period"], df["value"], strict=True))
    prior = by_period.get(target - pd.DateOffset(years=1))
    yoy = (observed - prior) / abs(prior) if prior is not None and abs(prior) > 1e-12 else None
    historical_yoy = []
    for row in peers.itertuples(index=False):
        previous = by_period.get(row.period - pd.DateOffset(years=1))
        if previous is not None and abs(previous) > 1e-12:
            historical_yoy.append((float(row.value) - previous) / abs(previous))
    growth_median = float(np.median(historical_yoy)) if historical_yoy else None
    growth_scale = 1.4826 * mad(historical_yoy) if historical_yoy else None
    z = (abs(yoy - growth_median) / growth_scale
         if yoy is not None and growth_median is not None and growth_scale > 1e-12 else None)
    if len(historical_yoy) < 3 or z is None:
        verdict = "insufficient_growth_history"
    else:
        verdict = "seasonal_growth_outlier" if z >= 2.5 else "not_confirmed_by_seasonal_growth"
    return AnomalyInspection(
        dataset_id=args.dataset_id, period=label, observed=observed,
        seasonal_reference_median=median, seasonal_peer_deviation_pct=deviation,
        n_seasonal_references=len(reference), yoy_pct=yoy,
        historical_yoy_median=growth_median, historical_yoy_scale=growth_scale,
        n_historical_yoy=len(historical_yoy), verdict=verdict,
        notes=[
            "原始同季节水平对照含长期趋势，因此异常判定使用同季同比的历史分布。",
            f"历史同季同比 {len(historical_yoy)} 个；" + (f"偏离尺度比 {z:.2f}。" if z is not None else "样本或波动尺度不足，不能独立确认异常。"),
            "同比偏离仍不能直接归因于经济。",
        ],
    )

"""可回测的短期用电预测。只预测观测序列，不推断未来 GDP。"""

from __future__ import annotations

import numpy as np
from pydantic import BaseModel, Field

from ..contract import Frequency
from ..series_utils import expected_grid, parse_period, period_label, shift_period
from .base import ToolContext, tool


class ForecastArgs(BaseModel):
    dataset_id: str = Field(description="待预测的用电量序列 id。")
    column: str | None = Field(default=None, description="覆盖自动选出的数值列。")
    horizon: int = Field(default=3, ge=1, le=12, description="预测未来多少期，月频默认 3 个月。")
    as_of: str | None = Field(default=None, description="只使用截至此期的数据，用于无未来泄露的历史回测。")


class ForecastPoint(BaseModel):
    period: str
    prediction: float
    lower: float
    upper: float


class ForecastResult(BaseModel):
    dataset_id: str
    metric: str
    unit: str | None = None
    observed_through: str
    method: str
    seasonal_period: int
    backtest_mae: dict[str, float]
    backtest_origins: int
    interval_method: str
    points: list[ForecastPoint]
    notes: list[str]


def _predict_next(values: np.ndarray, method: str, season: int) -> float:
    if method == "seasonal_naive":
        return float(values[-season])
    if method == "seasonal_drift":
        # 与上一年同季相比的典型绝对增量；中位数减少极端月份的影响。
        changes = values[season:] - values[:-season]
        return float(values[-season] + np.median(changes[-min(len(changes), season):]))
    raise ValueError(method)


def _rolling_backtest(values: np.ndarray, season: int) -> tuple[str, dict[str, float], np.ndarray, int]:
    first_origin = max(2 * season, len(values) - max(season, 6))
    origins = list(range(first_origin, len(values)))
    if len(origins) < 3:
        raise ValueError(f"至少需要 {2 * season + 3} 期才能回测季节基线；当前只有 {len(values)} 期。")
    errors: dict[str, np.ndarray] = {}
    for method in ("seasonal_naive", "seasonal_drift"):
        errors[method] = np.asarray(
            [values[t] - _predict_next(values[:t], method, season) for t in origins],
            dtype=float,
        )
    mae = {method: float(np.mean(np.abs(err))) for method, err in errors.items()}
    winner = min(mae, key=mae.get)
    return winner, mae, errors[winner], len(origins)


@tool(
    name="forecast_electricity",
    description=(
        "对用电量序列做 1—12 期短期预测。只用 as_of 之前的观测做滚动回测，"
        "比较季节朴素法和季节增量法，按 MAE 选择方法；返回基于回测误差的经验范围。"
        "在回答未来用电量时调用。此工具不预测 GDP、不把相关新闻自动换算成数值冲击，"
        "经验范围也不是经过概率校准的置信区间。"
    ),
    args_model=ForecastArgs,
    returns="ForecastResult：预测值、经验误差范围、滚动回测 MAE 和数据限制",
    tags=("analysis", "forecast"),
)
def forecast_electricity(ctx: ToolContext, args: ForecastArgs) -> BaseModel:
    info = ctx.region.datasets.get(args.dataset_id)
    if info is None:
        raise KeyError(f"没有数据集 {args.dataset_id}。可用：{sorted(ctx.region.datasets)}")
    if "electricity" not in args.dataset_id.lower() and "用电" not in info.metric:
        raise ValueError("本工具只对用电量序列提供预测，不能把经济指标预测伪装成用电预测。")
    season = {Frequency.MONTHLY: 12, Frequency.QUARTERLY: 4}.get(info.frequency)
    if season is None:
        raise ValueError("目前只支持月频或季频用电量；该序列频率不适用。")

    df = ctx.region.series(args.dataset_id, column=args.column).sort_values("period")
    if args.as_of:
        cutoff = parse_period(args.as_of)
        if cutoff is None:
            raise ValueError(f"无法解析 as_of={args.as_of}")
        df = df[df["period"] <= cutoff]
    if df.empty:
        raise ValueError("截至指定期次没有观测值，不能预测。")
    df = df.reset_index(drop=True)
    periods = list(df["period"])
    values = df["value"].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("序列含非有限值，请先清洗数据。")
    if periods != expected_grid(periods[0], periods[-1], info.frequency):
        raise ValueError("序列有重复期次或缺期，请先修正时间网格，避免季节错位。")

    method, mae, errors, n_origins = _rolling_backtest(values, season)
    band = float(np.quantile(np.abs(errors), 0.8))
    history = list(values)
    points: list[ForecastPoint] = []
    for step in range(1, args.horizon + 1):
        prediction = _predict_next(np.asarray(history, dtype=float), method, season)
        next_period = shift_period(periods[-1], info.frequency, step)
        # 多步误差通常更大；sqrt(h) 是保守的启发式扩张，不宣称概率覆盖率。
        half_width = band * float(np.sqrt(step))
        points.append(ForecastPoint(
            period=period_label(next_period, info.frequency),
            prediction=prediction,
            lower=max(0.0, prediction - half_width),
            upper=prediction + half_width,
        ))
        history.append(prediction)

    return ForecastResult(
        dataset_id=args.dataset_id,
        metric=info.metric,
        unit=info.unit,
        observed_through=period_label(periods[-1], info.frequency),
        method=method,
        seasonal_period=season,
        backtest_mae={key: round(val, 4) for key, val in mae.items()},
        backtest_origins=n_origins,
        interval_method="rolling_one_step_absolute_error_p80_scaled_sqrt_h",
        points=points,
        notes=[
            "只预测用电量，不能据此直接预测 GDP 或判断经济走势。",
            "经验误差范围基于历史单步误差并随预测步数扩大；未校准为 80% 置信区间。",
            "未使用未来新闻、政策或天气预报；突发事件可能使预测失效。",
        ],
    )

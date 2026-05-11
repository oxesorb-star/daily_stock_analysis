# -*- coding: utf-8 -*-
"""Rule-based intraday hunter prefilter service."""

from __future__ import annotations

from typing import Any, Dict, List

from src.schemas import IntradayCompactFactBundleSchema, IntradayHunterDecisionSchema


def _safe_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return default
    if text.endswith("%"):
        text = text[:-1].strip()
        try:
            return float(text) / 100.0
        except ValueError:
            return default
    try:
        return float(text)
    except ValueError:
        return default


def _append_unique(items: List[str], text: str, *, limit: int = 4) -> None:
    value = str(text or "").strip()
    if not value or value in items or len(items) >= limit:
        return
    items.append(value)


class IntradayHunterService:
    """Rule-based prefilter for deciding whether a stock deserves deeper review."""

    _BULLISH_TRENDS = {"强势多头", "多头排列", "弱势多头"}
    _BEARISH_TRENDS = {"弱势空头", "空头排列", "强势空头"}
    _BUY_SIGNALS = {"强烈买入", "买入"}
    _SELL_SIGNALS = {"强烈卖出", "卖出"}

    def __init__(self, *, min_score: float = 0.55):
        self.min_score = max(0.0, min(1.0, float(min_score)))

    def evaluate(self, fact_bundle: Dict[str, Any]) -> Dict[str, Any]:
        bundle = IntradayCompactFactBundleSchema.model_validate(fact_bundle)

        trend = bundle.trend or {}
        realtime = bundle.realtime or {}
        chip = bundle.chip or {}

        reasons: List[str] = []
        risk_flags: List[str] = []
        data_gaps = list(bundle.data_gaps or [])

        signal_score = int(max(0, min(100, round(_safe_float(trend.get("signal_score"), 0.0)))))
        normalized_score = round(signal_score / 100.0, 4)
        buy_signal = str(trend.get("buy_signal") or "").strip()
        trend_status = str(trend.get("trend_status") or "").strip()
        volume_status = str(trend.get("volume_status") or "").strip()

        bias_ma5 = abs(_safe_float(trend.get("bias_ma5"), 999.0))
        realtime_change_pct = _safe_float(realtime.get("change_pct"), 0.0)
        realtime_volume_ratio = _safe_float(realtime.get("volume_ratio"), 0.0)
        support_ma5 = bool(trend.get("support_ma5"))
        support_ma10 = bool(trend.get("support_ma10"))
        chip_profit_ratio = _safe_float(chip.get("profit_ratio"), 1.0)
        chip_concentration = _safe_float(chip.get("concentration_90"), 1.0)

        signal_side = "none"
        if buy_signal in self._BUY_SIGNALS:
            signal_side = "buy"
        elif buy_signal in self._SELL_SIGNALS:
            signal_side = "sell"
        elif buy_signal == "持有":
            signal_side = "hold"

        bullish_pullback = False
        bearish_breakdown = False

        if trend_status in self._BULLISH_TRENDS:
            _append_unique(reasons, f"趋势保持 {trend_status}")
            if support_ma5 or support_ma10:
                bullish_pullback = True
                _append_unique(reasons, "价格仍贴近短均线支撑")
            if bias_ma5 <= 0.03:
                bullish_pullback = True
                _append_unique(reasons, "乖离率仍在可接受区间")

        if trend_status in self._BEARISH_TRENDS:
            bearish_breakdown = True
            _append_unique(risk_flags, f"趋势转弱：{trend_status}")

        if volume_status == "缩量回调":
            bullish_pullback = True
            _append_unique(reasons, "量能呈缩量回调形态")
        elif volume_status == "放量下跌":
            bearish_breakdown = True
            _append_unique(risk_flags, "量价呈放量下跌")

        if realtime_volume_ratio >= 1.2:
            _append_unique(reasons, "实时量比放大")

        if chip_profit_ratio < 0.85 and chip_concentration <= 0.2:
            _append_unique(reasons, "筹码结构仍相对健康")

        if bias_ma5 > 0.05:
            _append_unique(risk_flags, "价格偏离 MA5 过大")
        if abs(realtime_change_pct) >= 0.07:
            _append_unique(risk_flags, "日内涨跌幅偏大")

        actionable = False
        escalate_to_review = False

        if signal_side in {"buy", "sell"} and normalized_score >= self.min_score:
            actionable = True
            escalate_to_review = True
        elif signal_side == "hold" and bullish_pullback and normalized_score >= max(0.0, self.min_score - 0.08):
            escalate_to_review = True
        elif bearish_breakdown and normalized_score >= self.min_score:
            escalate_to_review = True

        priority = "low"
        if normalized_score >= max(0.8, self.min_score + 0.2):
            priority = "high"
        elif escalate_to_review:
            priority = "medium"

        decision = IntradayHunterDecisionSchema(
            code=bundle.code,
            signal_side=signal_side,
            priority=priority,
            actionable=actionable,
            escalate_to_review=escalate_to_review,
            signal_score=signal_score,
            normalized_score=normalized_score,
            reasons=reasons,
            risk_flags=risk_flags,
            data_gaps=data_gaps,
            state_transition="new_candidate" if escalate_to_review else "none",
        )
        return decision.model_dump()

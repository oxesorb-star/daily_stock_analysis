"""Intraday rule-only analyzer (Phase 3 Wave 5).

Build a deterministic :class:`AnalysisResult` from the intraday prefilter
snapshot (``compact_fact_bundle`` + ``hunter_decision`` + optional
``rule_execution_decision``) **without** invoking any LLM.

This is the live counterpart of the frozen dual-pool baseline: the rule
decision chain (`IntradayHunterService` → `IntradayRuleProxyGate`) decides
the intraday action; this module only shapes that decision into the
``AnalysisResult`` fields consumed downstream by the Feishu notification
builder, timeframe confirmation, stop monitor and history storage.

Out of scope:

* Post-analysis proxy veto (proxy_hard @ 55). That is applied by
  ``_push_intraday_watch_atomic_alerts`` after
  ``IntradayTimeframeConfirmationService`` produces ``quality_15m`` /
  ``timing_5m``. This module only carries the prefilter-stage
  ``hunter_decision`` so the downstream gate can reuse it.
* LLM fallback. Callers decide whether to use this path via
  ``INTRADAY_DISABLE_LLM_PATH`` (or an explicit ``rule_only=True`` kwarg);
  this module never calls any LLM.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, Mapping, Optional

from src.analyzer import AnalysisResult
from src.report_language import normalize_report_language

logger = logging.getLogger(__name__)


def _to_float(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _derive_trend_prediction(trend_status: str, signal_side: str) -> str:
    trend_status = (trend_status or "").strip()
    if trend_status == "强势多头":
        return "强烈看多"
    if trend_status in {"多头排列", "弱势多头"}:
        return "看多"
    if trend_status in {"强势空头", "空头排列"}:
        return "看空"
    if trend_status == "弱势空头":
        return "看空"
    side = (signal_side or "").strip().lower()
    if side == "buy":
        return "看多"
    if side == "sell":
        return "看空"
    return "震荡"


def _derive_operation_and_decision(
    hunter_decision: Mapping[str, Any],
) -> tuple[str, str]:
    actionable = bool(hunter_decision.get("actionable"))
    side = str(hunter_decision.get("signal_side") or "").strip().lower()
    if not actionable:
        return "观望", "hold"
    if side == "buy":
        return "买入", "buy"
    if side == "sell":
        return "卖出", "sell"
    return "观望", "hold"


def _derive_confidence(normalized_score: Optional[float]) -> str:
    if normalized_score is None:
        return "中"
    if normalized_score >= 0.70:
        return "高"
    if normalized_score <= 0.45:
        return "低"
    return "中"


def _format_summary(
    *,
    stock_name: str,
    trend: Mapping[str, Any],
    hunter_decision: Mapping[str, Any],
    realtime: Mapping[str, Any],
) -> str:
    parts: list[str] = []
    trend_status = str(trend.get("trend_status") or "").strip()
    volume_status = str(trend.get("volume_status") or "").strip()
    if trend_status:
        parts.append(f"趋势 {trend_status}")
    if volume_status:
        parts.append(f"量能 {volume_status}")
    normalized = hunter_decision.get("normalized_score")
    signal_score = hunter_decision.get("signal_score")
    priority = hunter_decision.get("priority")
    score_bits: list[str] = []
    if signal_score is not None:
        try:
            score_bits.append(f"signal={float(signal_score):.1f}")
        except (TypeError, ValueError):
            pass
    if normalized is not None:
        try:
            score_bits.append(f"norm={float(normalized):.2f}")
        except (TypeError, ValueError):
            pass
    if priority:
        score_bits.append(f"priority={priority}")
    if score_bits:
        parts.append(" ".join(score_bits))

    reasons = hunter_decision.get("reasons") or []
    if isinstance(reasons, (list, tuple)):
        reason_text = "；".join(str(r).strip() for r in reasons if str(r or "").strip())
        if reason_text:
            parts.append(reason_text)

    change_pct = realtime.get("change_pct")
    if change_pct is not None:
        try:
            parts.append(f"涨跌 {float(change_pct):+.2f}%")
        except (TypeError, ValueError):
            pass

    summary = "｜".join(parts) if parts else f"{stock_name} 规则链命中入场候选"
    # Keep the message short to fit Feishu's summary line.
    return summary[:240]


def _build_dashboard(
    *,
    sentiment_score: int,
    operation_advice: str,
    decision_type: str,
    summary: str,
    trend_prediction: str,
    current_price: Optional[float],
    trend: Mapping[str, Any],
) -> Dict[str, Any]:
    dashboard: Dict[str, Any] = {
        "core_conclusion": {
            "one_sentence": summary,
            "sentiment_score": sentiment_score,
            "operation_advice": operation_advice,
            "decision_type": decision_type,
            "trend_prediction": trend_prediction,
        },
        "data_perspective": {
            "price_position": {
                "current_price": current_price,
                "ma5": trend.get("ma5"),
                "ma10": trend.get("ma10"),
                "ma20": trend.get("ma20"),
                "bias_ma5": trend.get("bias_ma5"),
            },
        },
    }
    return dashboard


def build_rule_only_analysis_result(
    *,
    code: str,
    snapshot: Mapping[str, Any],
    query_id: Optional[str] = None,
    current_time: Optional[datetime] = None,
    report_language: Optional[str] = None,
) -> AnalysisResult:
    """Synthesize an :class:`AnalysisResult` from the prefilter snapshot.

    The snapshot is the dict registered by
    ``StockAnalysisPipeline.register_intraday_prefilter_snapshot`` and must
    carry ``compact_fact_bundle`` and ``hunter_decision``. When
    ``rule_execution_decision`` is present it is attached to
    ``agent_metadata`` for auditing.
    """
    fact_bundle: Mapping[str, Any] = snapshot.get("compact_fact_bundle") or {}
    hunter_decision: Mapping[str, Any] = snapshot.get("hunter_decision") or {}
    rule_execution_decision = snapshot.get("rule_execution_decision")

    stock_name = str(fact_bundle.get("stock_name") or code or "").strip() or code
    realtime: Mapping[str, Any] = fact_bundle.get("realtime") or {}
    trend: Mapping[str, Any] = fact_bundle.get("trend") or {}

    current_price = _to_float(realtime.get("price"))
    change_pct = _to_float(realtime.get("change_pct"))
    signal_side = str(hunter_decision.get("signal_side") or "").strip().lower()
    normalized = _to_float(hunter_decision.get("normalized_score"))

    operation_advice, decision_type = _derive_operation_and_decision(hunter_decision)
    trend_prediction = _derive_trend_prediction(
        str(trend.get("trend_status") or ""),
        signal_side,
    )
    confidence_level = _derive_confidence(normalized)

    # sentiment_score: prefer normalized (0-1) → 0-100, fallback to signal_score clip.
    if normalized is not None:
        sentiment_score = int(max(0.0, min(100.0, normalized * 100.0)))
    else:
        signal_score = _to_float(hunter_decision.get("signal_score")) or 0.0
        sentiment_score = int(max(0.0, min(100.0, signal_score)))

    summary = _format_summary(
        stock_name=stock_name,
        trend=trend,
        hunter_decision=hunter_decision,
        realtime=realtime,
    )

    lang = normalize_report_language(
        report_language or fact_bundle.get("report_language") or "zh"
    )

    result = AnalysisResult(
        code=str(code),
        name=stock_name,
        sentiment_score=sentiment_score,
        trend_prediction=trend_prediction,
        operation_advice=operation_advice,
        decision_type=decision_type,
        confidence_level=confidence_level,
        report_language=lang,
        dashboard=_build_dashboard(
            sentiment_score=sentiment_score,
            operation_advice=operation_advice,
            decision_type=decision_type,
            summary=summary,
            trend_prediction=trend_prediction,
            current_price=current_price,
            trend=trend,
        ),
        analysis_summary=summary,
        buy_reason=summary if decision_type == "buy" else "",
        current_price=current_price,
        change_pct=change_pct,
        query_id=query_id,
        success=True,
        error_message=None,
    )

    # Attach rule-only provenance so downstream consumers (notification /
    # storage / post-confirmation proxy gate) can tell this result was not
    # produced by an LLM.
    metadata: Dict[str, Any] = {
        "intraday_rule_only": {
            "source": "IntradayRuleExecutionGate+Hunter",
            "snapshot_time": fact_bundle.get("snapshot_time"),
            "signal_side": signal_side or None,
            "actionable": bool(hunter_decision.get("actionable")),
            "signal_score": hunter_decision.get("signal_score"),
            "normalized_score": hunter_decision.get("normalized_score"),
            "trend_status": trend.get("trend_status"),
            "volume_status": trend.get("volume_status"),
            "priority": hunter_decision.get("priority"),
            "reasons": list(hunter_decision.get("reasons") or []),
        },
    }
    if isinstance(rule_execution_decision, Mapping):
        metadata["intraday_rule_only"]["rule_execution"] = dict(rule_execution_decision)
    result.agent_metadata = metadata
    result.model_used = "rule_only/hunter+proxy_hard"
    return result

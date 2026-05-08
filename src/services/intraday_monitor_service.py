# -*- coding: utf-8 -*-
"""Intraday watchlist and position monitor helpers for schedule mode."""

from __future__ import annotations

import copy
import hashlib
import logging
import math
import os
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, time as dt_time
from typing import Any, Dict, List, Optional, Tuple

from data_provider import DataFetcherManager
from src.analyzer import AnalysisResult
from src.config import Config, parse_env_bool
from src.core.pipeline import StockAnalysisPipeline
from src.core.trading_calendar import (
    get_market_for_stock,
    get_market_now,
    is_market_open,
    is_market_session_active,
)
from src.notification import NotificationBuilder, NotificationService
from src.services.hunter_service import IntradayHunterService
from src.services.intraday_llm_veto_service import IntradayLLMVetoService
from src.services.intraday_local_review_service import IntradayLocalReviewService
from src.services.intraday_rule_execution_gate import (
    IntradayRuleExecutionGate,
    RuleExecutionGateConfig,
)
from src.services.intraday_rule_proxy_gate import IntradayRuleProxyGate
from src.services.intraday_timeframe_confirmation import IntradayTimeframeConfirmationService
from src.services.portfolio_service import PortfolioService

logger = logging.getLogger(__name__)


INTRADAY_PROXY_REVIEW_MODE_DEFAULT = "auto"
INTRADAY_PROXY_MIN_SCORE_DEFAULT = 55.0
INTRADAY_PROXY_RANK_TOPK_ENTRY_CAPITAL_PCT = 25.0
INTRADAY_PROXY_RANK_TOPK_MAX_TOTAL_EXPOSURE_PCT = 80.0
INTRADAY_SOFT_CONFIRM_ENTRY_TIMINGS = frozenset({"favorable", "neutral", "chase_risk"})
_SUPPORTED_INTRADAY_PROXY_REVIEW_MODES = {
    "off",
    "proxy_soft",
    "proxy_hard",
    "proxy_band_v1",
    "proxy_rank_topk_v1",
}


def _intraday_llm_path_disabled() -> bool:
    """Phase 3 Wave 1 kill-switch for the intraday LLM path.

    When INTRADAY_DISABLE_LLM_PATH=true (default), both the local 8B review and
    the LLM veto gate are skipped in the live watch-scan pipeline. The daily
    review LLM (market_analyzer) is unaffected. This mirrors the deterministic
    rule-only baseline documented in
    docs/intraday-rule-only-migration-plan-v1.md.
    """
    return parse_env_bool(os.getenv("INTRADAY_DISABLE_LLM_PATH"), default=True)


# 盘中 LLM 哨兵每日调用计数（进程内，跨交易日自动过期）
# 结构：{"YYYY-MM-DD": {"_total": int, "<code>": int}}
_VETO_DAILY_COUNTERS: Dict[str, Dict[str, int]] = {}
_INTRADAY_PREMARKET_DATA_CHECKS: Dict[str, bool] = {}


def _veto_counters_for_day(day_key: str) -> Dict[str, int]:
    # 丢弃非当日的历史数据，避免进程长期运行时字典无限增长
    stale = [k for k in _VETO_DAILY_COUNTERS if k != day_key]
    for k in stale:
        _VETO_DAILY_COUNTERS.pop(k, None)
    return _VETO_DAILY_COUNTERS.setdefault(day_key, {})


def _to_float(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_datetime(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _filter_codes_for_active_session(
    stock_codes: List[str],
    *,
    current_time: Optional[datetime] = None,
) -> List[str]:
    active_codes: List[str] = []
    for code in stock_codes:
        market = get_market_for_stock(code)
        if market and is_market_session_active(market, current_time=current_time):
            active_codes.append(code)
    return active_codes


def _should_run_previous_session_data_check(
    *,
    current_time: Optional[datetime] = None,
) -> bool:
    market_now = get_market_now("cn", current_time=current_time)
    if not is_market_open("cn", market_now.date()):
        return False
    current_clock = market_now.timetz().replace(tzinfo=None)
    return dt_time(8, 55) <= current_clock < dt_time(9, 30)


def _run_previous_session_data_check_if_needed(
    *,
    config: Config,
    stock_codes: List[str],
    current_time: Optional[datetime] = None,
    force: bool = False,
) -> None:
    if not force and not getattr(config, "trading_watch_confirm_enabled", False):
        return
    if not stock_codes:
        return
    if not force and not _should_run_previous_session_data_check(current_time=current_time):
        return

    market_now = get_market_now("cn", current_time=current_time)
    day_key = market_now.date().isoformat()
    stale_keys = [key for key in _INTRADAY_PREMARKET_DATA_CHECKS if key != day_key]
    for key in stale_keys:
        _INTRADAY_PREMARKET_DATA_CHECKS.pop(key, None)
    if _INTRADAY_PREMARKET_DATA_CHECKS.get(day_key):
        return

    try:
        confirmation_service = IntradayTimeframeConfirmationService()
        summary = confirmation_service.check_previous_session_data_readiness(
            stock_codes,
            current_time=current_time,
        )
    except Exception as exc:  # pragma: no cover - fail-open guard
        label = "启动上一交易日分钟线准备" if force else "盘前前日分钟线自检"
        logger.warning("[IntradayConfirm] %s失败（已降级跳过）: %s", label, exc)
        return

    checked_codes = int(summary.get("checked_codes") or 0)
    if checked_codes <= 0:
        return

    label = "启动上一交易日分钟线准备" if force else "盘前前日分钟线自检"
    period_summary = summary.get("periods") or {}
    logger.info(
        "[IntradayConfirm] %s完成: session=%s codes=%s 60m=%s/%s 15m=%s/%s 5m=%s/%s",
        label,
        summary.get("session_date") or "unknown",
        checked_codes,
        int((period_summary.get("60m") or {}).get("ok_codes") or 0),
        checked_codes,
        int((period_summary.get("15m") or {}).get("ok_codes") or 0),
        checked_codes,
        int((period_summary.get("5m") or {}).get("ok_codes") or 0),
        checked_codes,
    )

    failures = summary.get("failures") or []
    if failures:
        sample = "；".join(
            f"{item.get('code')}:{item.get('period')} rows={item.get('rows')} source={item.get('source')} reason={item.get('reason')}"
            for item in failures[:5]
        )
        logger.warning("[IntradayConfirm] %s存在缺口: %s", label, sample)

    _INTRADAY_PREMARKET_DATA_CHECKS[day_key] = True


def prepare_intraday_watch_scan_startup_data(
    *,
    config: Config,
    stock_codes: List[str],
    current_time: Optional[datetime] = None,
) -> None:
    """Fetch the previous completed session's minute bars once at schedule startup."""
    _run_previous_session_data_check_if_needed(
        config=config,
        stock_codes=stock_codes,
        current_time=current_time,
        force=True,
    )


def _normalize_intraday_push_mode(config: Config) -> str:
    mode = str(getattr(config, "intraday_push_mode", "report") or "report").strip().lower()
    return mode if mode in {"report", "atomic"} else "report"


def _is_buy_review_candidate(decision: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(decision, dict):
        return False
    if not decision.get("escalate_to_review"):
        return False
    signal_side = str(decision.get("signal_side") or "").strip().lower()
    return signal_side == "buy"


def _is_buy_full_review_candidate(decision: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(decision, dict):
        return False
    if not decision.get("escalate_to_full_analysis"):
        return False
    signal_side = str(decision.get("signal_side") or "").strip().lower()
    return signal_side == "buy"


def _prefilter_intraday_watch_candidates(
    *,
    pipeline: StockAnalysisPipeline,
    config: Optional[Config] = None,
    stock_codes: List[str],
    current_time: Optional[datetime] = None,
) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    runtime_config = config or getattr(pipeline, "config", None)
    hunter_enabled = getattr(runtime_config, "intraday_hunter_enabled", False) is True
    if not hunter_enabled:
        return list(stock_codes), {}

    build_bundle = getattr(pipeline, "build_intraday_compact_fact_bundle", None)
    register_snapshot = getattr(pipeline, "register_intraday_prefilter_snapshot", None)
    if not callable(build_bundle):
        logger.warning("[IntradayWatch] 当前 pipeline 不支持 fact bundle prefilter，回退到全量分析")
        return list(stock_codes), {}

    include_news = getattr(runtime_config, "intraday_hunter_include_news", False) is True
    try:
        min_score = float(getattr(runtime_config, "intraday_hunter_min_score", 0.55) or 0.55)
    except (TypeError, ValueError):
        min_score = 0.55
    hunter = IntradayHunterService(min_score=min_score)

    # Phase 3 Wave 5: when the kill-switch is on, route the prefilter through
    # IntradayRuleExecutionGate(skip_proxy=True) so the live path consolidates
    # on the verified rule chain (hunter → rule_proxy_gate). skip_proxy=True
    # mirrors Wave 4 parity: quality_15m/timing_5m are unavailable at
    # prefilter time, so the proxy_hard@55 check is deferred to the
    # post-timeframe-confirmation step in _push_intraday_watch_atomic_alerts.
    llm_path_disabled = _intraday_llm_path_disabled()
    rule_execution_gate: Optional[IntradayRuleExecutionGate] = None
    if llm_path_disabled:
        rule_execution_gate = IntradayRuleExecutionGate(
            config=RuleExecutionGateConfig(
                hunter_min_score=min_score,
                proxy_mode="proxy_hard",
                proxy_min_score=55.0,
                skip_proxy=True,
            ),
            hunter=hunter,
        )

    if llm_path_disabled:
        local_review = None
        if runtime_config is not None:
            logger.info("[IntradayWatch] INTRADAY_DISABLE_LLM_PATH=true，跳过本地 8B 复审")
    else:
        local_review = IntradayLocalReviewService(runtime_config) if runtime_config is not None else None
    max_workers = max(1, int(getattr(pipeline, "max_workers", 1) or 1))
    snapshots: Dict[str, Dict[str, Any]] = {}

    skipped_non_buy = 0
    skipped_prefilter_failures = 0

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_code = {
            executor.submit(
                build_bundle,
                code,
                current_time=current_time,
                include_news=include_news,
            ): code
            for code in stock_codes
        }

        selected_set = set()
        for future in as_completed(future_to_code):
            code = future_to_code[future]
            try:
                fact_bundle = future.result()
            except Exception as exc:  # pragma: no cover - fail-closed cost guard
                logger.warning("[IntradayWatch] %s hunter fact bundle 失败，按 fail-closed 跳过完整分析: %s", code, exc)
                skipped_prefilter_failures += 1
                continue

            if not isinstance(fact_bundle, dict):
                logger.warning("[IntradayWatch] %s hunter fact bundle 非字典结果，按 fail-closed 跳过完整分析", code)
                skipped_prefilter_failures += 1
                continue

            try:
                hunter_decision = hunter.evaluate(fact_bundle)
            except Exception as exc:  # pragma: no cover - fail-closed cost guard
                logger.warning("[IntradayWatch] %s hunter 评估失败，按 fail-closed 跳过完整分析: %s", code, exc)
                skipped_prefilter_failures += 1
                continue
            snapshots[code] = {
                "compact_fact_bundle": fact_bundle,
                "hunter_decision": hunter_decision,
            }

            # Phase 3 Wave 5: rule-only pickup via IntradayRuleExecutionGate.
            # We still persist hunter_decision above so downstream consumers
            # (local_review / veto / rule_only analyzer) keep working.
            if rule_execution_gate is not None:
                try:
                    rule_decision = rule_execution_gate.evaluate(
                        fact_bundle=fact_bundle,
                    )
                except Exception as exc:  # pragma: no cover - fail-closed
                    logger.warning(
                        "[IntradayWatch] %s rule_execution_gate 评估失败，按 fail-closed 跳过: %s",
                        code,
                        exc,
                    )
                    skipped_prefilter_failures += 1
                    continue
                snapshots[code]["rule_execution_decision"] = {
                    "passed": bool(rule_decision.passed),
                    "reason": rule_decision.reason,
                    "stage_failed": rule_decision.stage_failed,
                }
                if callable(register_snapshot):
                    register_snapshot(code, snapshots[code])
                if rule_decision.passed:
                    selected_set.add(code)
                else:
                    skipped_non_buy += 1
                continue

            if callable(register_snapshot):
                register_snapshot(code, snapshots[code])
            if _is_buy_review_candidate(hunter_decision):
                selected_set.add(code)
            else:
                skipped_non_buy += 1
    selected_codes = [code for code in stock_codes if code in selected_set]
    logger.info(
        "[IntradayWatch] hunter 预筛完成：%d -> %d 只进入完整分析（非 buy 跳过 %d，预筛失败跳过 %d）",
        len(stock_codes),
        len(selected_codes),
        skipped_non_buy,
        skipped_prefilter_failures,
    )
    if not selected_codes:
        return selected_codes, snapshots

    if local_review is not None and local_review.enabled:
        reviewed_codes: List[str] = []
        for code in selected_codes:
            snapshot = snapshots.get(code)
            if not isinstance(snapshot, dict):
                reviewed_codes.append(code)
                continue

            fact_bundle = snapshot.get("compact_fact_bundle")
            hunter_decision = snapshot.get("hunter_decision")
            if not isinstance(fact_bundle, dict) or not isinstance(hunter_decision, dict):
                reviewed_codes.append(code)
                continue

            try:
                review_decision = local_review.evaluate(fact_bundle, hunter_decision)
                snapshot["review_decision"] = review_decision
                if callable(register_snapshot):
                    register_snapshot(code, snapshot)
                if _is_buy_full_review_candidate(review_decision):
                    reviewed_codes.append(code)
                else:
                    logger.info("[IntradayWatch] %s 本地复审未给出 buy/full_review，跳过完整分析", code)
            except Exception as exc:  # pragma: no cover - fail-closed cost guard
                logger.warning("[IntradayWatch] %s 本地 8B 复审失败，按 fail-closed 跳过完整分析: %s", code, exc)

        logger.info(
            "[IntradayWatch] 本地 8B 复审完成：%d -> %d 进入完整分析",
            len(selected_codes),
            len(reviewed_codes),
        )
    else:
        reviewed_codes = list(selected_codes)

    if not reviewed_codes:
        return reviewed_codes, snapshots

    # 盘中 LLM 哨兵（B 方案）：窄触发否决门，fail-open；受每日预算与单标的频控约束
    if _intraday_llm_path_disabled():
        if runtime_config is not None:
            logger.info("[IntradayWatch] INTRADAY_DISABLE_LLM_PATH=true，跳过 LLM 否决门")
        return reviewed_codes, snapshots
    veto_service = IntradayLLMVetoService(runtime_config) if runtime_config is not None else None
    if veto_service is None or not veto_service.enabled:
        return reviewed_codes, snapshots

    reference_time = current_time or datetime.now()
    day_key = reference_time.strftime("%Y-%m-%d")
    day_counter = _veto_counters_for_day(day_key)
    daily_budget = veto_service.daily_budget
    per_code_limit = veto_service.per_code_daily_limit

    surviving_codes: List[str] = []
    vetoed = 0
    for code in reviewed_codes:
        snapshot = snapshots.get(code)
        if not isinstance(snapshot, dict):
            surviving_codes.append(code)
            continue

        fact_bundle = snapshot.get("compact_fact_bundle")
        hunter_decision = snapshot.get("hunter_decision")
        if not isinstance(fact_bundle, dict) or not isinstance(hunter_decision, dict):
            surviving_codes.append(code)
            continue

        review_decision = snapshot.get("review_decision")
        if isinstance(review_decision, dict):
            synth_status = "confirmed" if review_decision.get("escalate_to_full_analysis") else "pending"
        else:
            # 本地复审禁用时：hunter 已放行 → 视作 confirmed
            synth_status = "confirmed"
        synthetic_confirmation = {"status": synth_status}

        try:
            if not veto_service.should_invoke(hunter_decision, fact_bundle, synthetic_confirmation):
                surviving_codes.append(code)
                continue
        except Exception as exc:  # pragma: no cover - fail-open guard
            logger.warning("[IntradayWatch] %s LLM 哨兵 should_invoke 异常，保守放行: %s", code, exc)
            surviving_codes.append(code)
            continue

        total_used = int(day_counter.get("_total", 0))
        if daily_budget > 0 and total_used >= daily_budget:
            logger.info(
                "[IntradayWatch] LLM 哨兵当日预算 %d 已用尽，%s 保守放行",
                daily_budget,
                code,
            )
            surviving_codes.append(code)
            continue

        per_code_key = f"code:{code}"
        per_code_used = int(day_counter.get(per_code_key, 0))
        if per_code_limit > 0 and per_code_used >= per_code_limit:
            logger.info(
                "[IntradayWatch] LLM 哨兵 %s 当日触发上限 %d 已达，保守放行",
                code,
                per_code_limit,
            )
            surviving_codes.append(code)
            continue

        try:
            decision = veto_service.evaluate(fact_bundle, hunter_decision, synthetic_confirmation)
        except Exception as exc:  # pragma: no cover - fail-open guard
            logger.warning("[IntradayWatch] %s LLM 哨兵调用异常，保守放行: %s", code, exc)
            surviving_codes.append(code)
            continue

        day_counter["_total"] = total_used + 1
        day_counter[per_code_key] = per_code_used + 1

        if isinstance(decision, dict):
            snapshot["veto_decision"] = decision
            if callable(register_snapshot):
                register_snapshot(code, snapshot)

        action = str((decision or {}).get("action") or "pass").strip().lower()
        if action == "veto":
            vetoed += 1
            logger.warning(
                "[IntradayWatch] %s 被 LLM 哨兵否决，reasons=%s",
                code,
                (decision or {}).get("reasons"),
            )
            continue

        surviving_codes.append(code)

    if vetoed:
        logger.info(
            "[IntradayWatch] LLM 哨兵否决 %d 只：%d -> %d",
            vetoed,
            len(reviewed_codes),
            len(surviving_codes),
        )
    return surviving_codes, snapshots


def _resolve_intraday_watch_discipline(
    result: AnalysisResult,
    *,
    current_time: Optional[datetime] = None,
    created_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    resolver = getattr(result, "resolve_trading_discipline", None)
    current_discipline = (
        dict(result.trading_discipline or {})
        if isinstance(getattr(result, "trading_discipline", None), dict)
        else {}
    )
    discipline: Dict[str, Any] = {}
    if callable(resolver):
        try:
            discipline = resolver(
                query_id=getattr(result, "query_id", None),
                created_at=created_at.isoformat() if isinstance(created_at, datetime) else created_at,
                as_of=current_time,
            )
        except TypeError:
            discipline = resolver(query_id=getattr(result, "query_id", None))
    elif isinstance(getattr(result, "trading_discipline", None), dict):
        discipline = dict(result.trading_discipline or {})

    discipline = _preserve_intraday_timeframe_confirmation(discipline, current_discipline)

    if discipline:
        result.trading_discipline = dict(discipline)
    return discipline


def _preserve_intraday_timeframe_confirmation(
    discipline: Dict[str, Any],
    current_discipline: Dict[str, Any],
) -> Dict[str, Any]:
    """Keep the live minute-bar confirmation authoritative after snapshot rebuild."""
    confirmation = current_discipline.get("intraday_timeframe_confirmation")
    if not isinstance(confirmation, dict):
        return discipline

    merged = dict(discipline or {})
    merged["intraday_timeframe_confirmation"] = dict(confirmation)

    watch_status = str(confirmation.get("watch_status") or "").strip().lower()
    if watch_status in {"pending", "ready", "confirmed"}:
        merged["watch_confirm_status"] = watch_status

    gate_status = str(confirmation.get("gate_status") or "").strip().lower()
    if gate_status in {"open", "caution", "blocked"}:
        merged["gate_status"] = gate_status

    gate_reason = str(confirmation.get("gate_reason") or "").strip()
    if gate_reason:
        merged["gate_reason"] = gate_reason

    watch_mode = str(confirmation.get("watch_mode_recommendation") or "").strip().lower()
    if watch_mode:
        merged["watch_mode_recommendation"] = watch_mode

    observe_minutes = _to_float(confirmation.get("recommended_observe_minutes"))
    if observe_minutes is not None:
        merged["min_observe_minutes"] = int(max(0, observe_minutes))

    watch_note = str(confirmation.get("note") or "").strip()
    if watch_note:
        merged["watch_confirm_note"] = watch_note

    checklist = _dedupe_text_items(
        list(merged.get("watch_confirm_checks") or [])
        + list(confirmation.get("checklist") or [])
    )
    if checklist:
        merged["watch_confirm_checks"] = checklist[:6]

    no_position_advice = str(confirmation.get("position_advice_no_position") or "").strip()
    if no_position_advice:
        merged["position_advice_no_position"] = no_position_advice

    return merged


def _get_persistent_intraday_state(
    notifier: NotificationService,
    *,
    state_key: Optional[str] = None,
    cooldown_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    getter = getattr(notifier, "get_persistent_intraday_state", None)
    if not callable(getter):
        return None
    try:
        return getter(state_key=state_key, cooldown_key=cooldown_key)
    except TypeError:
        if state_key is not None:
            return getter(state_key=state_key)
        if cooldown_key is not None:
            return getter(cooldown_key=cooldown_key)
    return None


def _upsert_persistent_intraday_state(
    notifier: NotificationService,
    **kwargs: Any,
) -> Optional[Dict[str, Any]]:
    updater = getattr(notifier, "upsert_persistent_intraday_state", None)
    if not callable(updater):
        return None
    return updater(**kwargs)


def _build_intraday_watch_payload_hash(
    result: AnalysisResult,
    discipline: Dict[str, Any],
    *,
    action: Optional[str] = None,
) -> str:
    anchor = "|".join(
        [
            str(getattr(result, "code", "") or "").strip().upper(),
            str(action or "signal").strip().lower(),
            str(discipline.get("signal_id") or "").strip().lower(),
            str(discipline.get("watch_confirm_status") or "").strip().lower(),
            str(getattr(result, "decision_type", "") or "").strip().lower(),
            str(getattr(result, "operation_advice", "") or "").strip().lower(),
            " ".join(str(getattr(result, "analysis_summary", "") or "").split()).lower(),
        ]
    )
    return hashlib.sha1(anchor.encode("utf-8")).hexdigest()


def _dedupe_text_items(items: List[Any]) -> List[str]:
    deduped: List[str] = []
    seen = set()
    for item in items:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        deduped.append(text)
    return deduped


def _apply_intraday_timeframe_confirmation(
    result: AnalysisResult,
    *,
    action: Optional[str],
    confirmation_service: Optional[IntradayTimeframeConfirmationService],
    current_time: Optional[datetime] = None,
) -> None:
    if confirmation_service is None:
        return

    try:
        confirmation = confirmation_service.confirm(
            result,
            action=action,
            current_time=current_time,
        )
    except Exception as exc:  # pragma: no cover - fail-open guard
        logger.warning("[IntradayWatch] %s 分钟线确认失败，回退到原有纪律逻辑: %s", result.code, exc)
        return

    if not isinstance(confirmation, dict):
        return

    status = str(confirmation.get("status") or "").strip().lower()
    if status == "skipped":
        return

    discipline = dict(result.trading_discipline or {}) if isinstance(getattr(result, "trading_discipline", None), dict) else {}
    discipline["intraday_timeframe_confirmation"] = confirmation

    watch_status = str(confirmation.get("watch_status") or "").strip().lower()
    if watch_status in {"pending", "ready", "confirmed"}:
        discipline["watch_confirm_status"] = watch_status

    gate_status = str(confirmation.get("gate_status") or "").strip().lower()
    if gate_status in {"open", "caution", "blocked"}:
        discipline["gate_status"] = gate_status

    gate_reason = str(confirmation.get("gate_reason") or "").strip()
    if gate_reason:
        discipline["gate_reason"] = gate_reason

    watch_mode = str(confirmation.get("watch_mode_recommendation") or "").strip().lower()
    if watch_mode:
        discipline["watch_mode_recommendation"] = watch_mode

    observe_minutes = _to_float(confirmation.get("recommended_observe_minutes"))
    if observe_minutes is not None:
        if watch_status == "pending":
            current_minutes = _to_float(discipline.get("min_observe_minutes")) or 0.0
            discipline["min_observe_minutes"] = int(max(current_minutes, observe_minutes))
        else:
            discipline["min_observe_minutes"] = int(max(0, observe_minutes))

    watch_note = str(confirmation.get("note") or "").strip()
    if watch_note:
        discipline["watch_confirm_note"] = watch_note

    checklist = _dedupe_text_items(
        list(discipline.get("watch_confirm_checks") or [])
        + list(confirmation.get("checklist") or [])
    )
    if checklist:
        discipline["watch_confirm_checks"] = checklist[:6]

    no_position_advice = str(confirmation.get("position_advice_no_position") or "").strip()
    if no_position_advice:
        discipline["position_advice_no_position"] = no_position_advice

    result.trading_discipline = discipline


def _should_send_watch_signal(
    previous_state: Optional[Dict[str, Any]],
    *,
    current_status: str,
) -> Optional[bool]:
    normalized_status = str(current_status or "").strip().lower()
    if normalized_status not in {"pending", "ready", "confirmed"}:
        return None
    if not previous_state:
        return True

    prior_sent = bool(previous_state.get("first_sent_at") or previous_state.get("last_sent_at"))
    if not prior_sent:
        return True

    prior_status = str(previous_state.get("watch_confirm_status") or "").strip().lower()
    if prior_status == normalized_status:
        return False
    if normalized_status in {"ready", "confirmed"}:
        return True
    return False


def _is_final_buy_watch_state(discipline: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(discipline, dict):
        return False
    gate_status = str(discipline.get("gate_status") or "").strip().lower()
    watch_status = str(discipline.get("watch_confirm_status") or "").strip().lower()
    if watch_status not in {"ready", "confirmed"}:
        return False

    confirmation = discipline.get("intraday_timeframe_confirmation")
    timing_5m = confirmation.get("timing_5m") if isinstance(confirmation, dict) else None
    timing_status = ""
    if isinstance(timing_5m, dict):
        timing_status = str(timing_5m.get("timing") or "").strip().lower()
    if timing_status:
        return timing_status in INTRADAY_SOFT_CONFIRM_ENTRY_TIMINGS

    return gate_status == "open" and watch_status == "confirmed"


def _final_buy_watch_state_requirement_label() -> str:
    return "watch=ready/confirmed 且 5m=favorable/neutral/chase_risk"


def _format_intraday_confirmation_debug(discipline: Optional[Dict[str, Any]]) -> str:
    if not isinstance(discipline, dict):
        return ""

    confirmation = discipline.get("intraday_timeframe_confirmation")
    if not isinstance(confirmation, dict):
        return ""

    details: List[str] = []
    confirm_status = str(confirmation.get("status") or "").strip().lower()
    if confirm_status:
        details.append(f"confirm_status={confirm_status}")

    confirm_watch = str(confirmation.get("watch_status") or "").strip().lower()
    if confirm_watch:
        details.append(f"confirm_watch={confirm_watch}")

    confirm_gate = str(confirmation.get("gate_status") or "").strip().lower()
    if confirm_gate:
        details.append(f"confirm_gate={confirm_gate}")

    gate_reason = str(discipline.get("gate_reason") or confirmation.get("gate_reason") or "").strip()
    if gate_reason:
        details.append(f"gate_reason={gate_reason}")

    quality_15m = confirmation.get("quality_15m")
    if isinstance(quality_15m, dict) and quality_15m:
        quality_value = str(quality_15m.get("quality") or "").strip().lower()
        details.append(f"15m={quality_value or 'missing'}")
    elif confirm_status == "unavailable":
        details.append("15m=not_evaluated")
    else:
        details.append("15m=missing")

    timing_5m = confirmation.get("timing_5m")
    if isinstance(timing_5m, dict) and timing_5m:
        timing_value = str(timing_5m.get("timing") or "").strip().lower()
        details.append(f"5m={timing_value or 'missing'}")

        volume_ratio = _to_float(timing_5m.get("volume_ratio"))
        if volume_ratio is not None:
            details.append(f"vol_ratio={volume_ratio:.2f}")

        deviation_fast_pct = _to_float(timing_5m.get("deviation_fast_pct"))
        if deviation_fast_pct is not None:
            details.append(f"dev_fast={deviation_fast_pct:.2f}%")

        recent_return_pct = _to_float(timing_5m.get("recent_return_pct"))
        if recent_return_pct is not None:
            details.append(f"recent_ret={recent_return_pct:.2f}%")
    elif confirm_status == "unavailable":
        details.append("5m=not_evaluated")
    else:
        details.append("5m=missing")

    periods = confirmation.get("periods") or {}
    include_period_details = False
    if isinstance(periods, dict):
        for period in ("60m", "15m", "5m"):
            payload = periods.get(period)
            if not isinstance(payload, dict):
                include_period_details = True
                break
            rows = int(payload.get("rows") or 0)
            source = str(payload.get("source") or "none").strip() or "none"
            ok = bool(payload.get("ok"))
            error = str(payload.get("error") or "").strip()
            if not ok or rows <= 0 or source == "none" or error:
                include_period_details = True
                break

    if include_period_details and isinstance(periods, dict):
        for period in ("60m", "15m", "5m"):
            payload = periods.get(period)
            if not isinstance(payload, dict):
                continue
            rows = int(payload.get("rows") or 0)
            source = str(payload.get("source") or "none").strip() or "none"
            ok = bool(payload.get("ok"))
            token = f"{period}_rows={rows}@{source}"
            error = str(payload.get("error") or "").strip()
            if not ok and error:
                token = f"{token} err={error}"
            details.append(token)

    return "，".join(details)


def _format_intraday_proxy_review_label(mode: str, min_score: float) -> str:
    score_value = float(min_score)
    score_text = (
        str(int(score_value))
        if score_value.is_integer()
        else f"{score_value:.2f}".rstrip("0").rstrip(".")
    )
    return f"{mode}@{score_text}"


def _resolve_intraday_proxy_review_settings(config: Optional[Any]) -> Tuple[str, float]:
    raw_mode = str(
        getattr(config, "intraday_proxy_review_mode", INTRADAY_PROXY_REVIEW_MODE_DEFAULT)
        or INTRADAY_PROXY_REVIEW_MODE_DEFAULT
    ).strip().lower()

    if raw_mode == "auto":
        if bool(getattr(config, "intraday_sub_book_enabled", False)) and bool(
            getattr(config, "intraday_stop_monitor_enabled", False)
        ):
            mode = "proxy_rank_topk_v1"
        else:
            mode = "proxy_hard"
    else:
        mode = raw_mode

    if mode not in _SUPPORTED_INTRADAY_PROXY_REVIEW_MODES:
        logger.warning(
            "[IntradayWatch] 未知 INTRADAY_PROXY_REVIEW_MODE=%r，回退到 auto",
            raw_mode,
        )
        return _resolve_intraday_proxy_review_settings(None)

    min_score = _to_float(
        getattr(config, "intraday_proxy_min_score", INTRADAY_PROXY_MIN_SCORE_DEFAULT)
    )
    if min_score is None or min_score <= 0:
        min_score = INTRADAY_PROXY_MIN_SCORE_DEFAULT
    return mode, float(min_score)


def _evaluate_post_confirmation_proxy_gate(
    result: AnalysisResult,
    *,
    mode: str,
    min_score: float,
) -> Tuple[Optional[Any], Optional[str]]:
    """Evaluate the post-confirmation rule proxy and annotate the result."""
    discipline = getattr(result, "trading_discipline", None) or {}
    if not isinstance(discipline, dict):
        return None, None
    confirmation = discipline.get("intraday_timeframe_confirmation")
    if not isinstance(confirmation, dict):
        return None, None
    quality_15m = confirmation.get("quality_15m") or {}
    timing_5m = confirmation.get("timing_5m") or {}
    if not isinstance(quality_15m, dict) or not isinstance(timing_5m, dict):
        return None, None

    agent_meta = getattr(result, "agent_metadata", None) or {}
    rule_only_meta = agent_meta.get("intraday_rule_only") if isinstance(agent_meta, dict) else None
    if not isinstance(rule_only_meta, dict):
        return None, None

    trend_status = str(rule_only_meta.get("trend_status") or "").strip()
    volume_status = str(rule_only_meta.get("volume_status") or "").strip()

    fact_bundle: Dict[str, Any] = {
        "trend": {
            "signal_score": rule_only_meta.get("signal_score") or 0.0,
            "trend_status": trend_status,
            "volume_status": volume_status,
        },
    }
    dashboard = getattr(result, "dashboard", None) or {}
    data_perspective = (
        dashboard.get("data_perspective") if isinstance(dashboard, dict) else {}
    ) or {}
    price_position = (
        data_perspective.get("price_position") if isinstance(data_perspective, dict) else {}
    ) or {}
    if isinstance(price_position, dict):
        fact_bundle["trend"]["bias_ma5"] = price_position.get("bias_ma5") or 0.0

    hunter_decision: Dict[str, Any] = {
        "normalized_score": rule_only_meta.get("normalized_score") or 0.0,
        "signal_side": rule_only_meta.get("signal_side") or "buy",
        "actionable": rule_only_meta.get("actionable", True),
    }

    mode_label = _format_intraday_proxy_review_label(mode, min_score)
    try:
        proxy = IntradayRuleProxyGate.evaluate(
            fact_bundle=fact_bundle,
            hunter_decision=hunter_decision,
            quality_15m=quality_15m,
            timing_5m=timing_5m,
            mode=mode,
            min_score=min_score,
        )
    except Exception as exc:  # pragma: no cover - fail-open
        logger.warning(
            "[IntradayWatch] %s %s evaluate 异常，fail-open：%s",
            getattr(result, "code", "?"),
            mode_label,
            exc,
        )
        return None, None

    rule_only_meta["post_confirmation_proxy"] = {
        "mode": proxy.mode,
        "score": proxy.score,
        "passed": proxy.passed,
        "downgraded": proxy.downgraded,
        "reason": proxy.reason,
        "quality_15m": dict(quality_15m),
        "timing_5m": dict(timing_5m),
    }
    agent_meta["intraday_rule_only"] = rule_only_meta
    result.agent_metadata = agent_meta

    if proxy.passed:
        return proxy, None

    signal_score = _to_float(rule_only_meta.get("signal_score"))
    normalized_score = _to_float(rule_only_meta.get("normalized_score"))
    bias_ma5 = _to_float(fact_bundle["trend"].get("bias_ma5"))
    quality = str(quality_15m.get("quality") or "").strip() or "unknown"
    timing = str(timing_5m.get("timing") or "").strip() or "unknown"
    signal_score_text = "unavailable" if signal_score is None else f"{signal_score:.1f}"
    normalized_score_text = (
        "unavailable" if normalized_score is None else f"{normalized_score:.4f}"
    )
    bias_ma5_text = "unavailable" if bias_ma5 is None else f"{bias_ma5:.4f}"
    trend_status_text = trend_status or "unknown"
    volume_status_text = volume_status or "unknown"
    return proxy, (
        f"{mode_label} score={proxy.score:.1f} reason={proxy.reason} "
        f"signal_score={signal_score_text} normalized_score={normalized_score_text} "
        f"trend_status={trend_status_text} volume_status={volume_status_text} "
        f"quality_15m={quality} timing_5m={timing} bias_ma5={bias_ma5_text}"
    )


def _intraday_proxy_rank_topk_limit_for_snapshot(snapshot: Optional[Dict[str, Any]]) -> int:
    default_limit = int(
        math.ceil(
            INTRADAY_PROXY_RANK_TOPK_MAX_TOTAL_EXPOSURE_PCT
            / INTRADAY_PROXY_RANK_TOPK_ENTRY_CAPITAL_PCT
        )
    )
    if not isinstance(snapshot, dict):
        return default_limit

    total_equity = _to_float(snapshot.get("total_equity")) or 0.0
    total_market_value = _to_float(snapshot.get("total_market_value")) or 0.0
    if total_equity <= 0:
        return default_limit

    current_exposure_pct = (total_market_value / total_equity) * 100.0
    remaining_exposure_pct = max(
        0.0,
        INTRADAY_PROXY_RANK_TOPK_MAX_TOTAL_EXPOSURE_PCT - current_exposure_pct,
    )
    if remaining_exposure_pct <= 0:
        return 0
    return max(
        1,
        int(
            math.ceil(
                remaining_exposure_pct / INTRADAY_PROXY_RANK_TOPK_ENTRY_CAPITAL_PCT
            )
        ),
    )


def _apply_post_confirmation_proxy_veto(result: AnalysisResult) -> Optional[str]:
    """Apply the frozen-baseline proxy_hard@55 veto on a rule-only result.

    Must be called **after** ``_apply_intraday_timeframe_confirmation`` so the
    ``quality_15m`` / ``timing_5m`` dicts are present in
    ``result.trading_discipline['intraday_timeframe_confirmation']``.

    Returns None when the result passes (or when inputs are missing and we
    fail-open), or a reason string when the result should be suppressed.
    Also annotates ``result.agent_metadata['intraday_rule_only']`` with the
    proxy score/decision for audit.
    """
    _proxy, veto_reason = _evaluate_post_confirmation_proxy_gate(
        result,
        mode="proxy_hard",
        min_score=55.0,
    )
    return veto_reason


def _get_post_confirmation_proxy_summary(
    result: AnalysisResult,
) -> Tuple[Optional[float], str]:
    agent_meta = getattr(result, "agent_metadata", None) or {}
    if not isinstance(agent_meta, dict):
        return None, "unavailable"

    rule_only_meta = agent_meta.get("intraday_rule_only")
    if not isinstance(rule_only_meta, dict):
        return None, "unavailable"

    proxy_meta = rule_only_meta.get("post_confirmation_proxy")
    if not isinstance(proxy_meta, dict):
        return None, "unavailable"

    score = _to_float(proxy_meta.get("score"))
    reason = str(proxy_meta.get("reason") or "").strip() or "unknown"
    return score, reason


def _push_intraday_watch_atomic_alerts(
    *,
    notifier: NotificationService,
    results: List[Any],
    current_time: Optional[datetime] = None,
    confirmation_service: Optional[IntradayTimeframeConfirmationService] = None,
) -> int:
    sent_count = 0
    now = current_time or datetime.now()
    try:
        cfg = Config.get_instance()
    except Exception:
        cfg = None

    sandbox_parity = bool(getattr(cfg, "intraday_stop_monitor_enabled", False))
    proxy_review_mode, proxy_min_score = _resolve_intraday_proxy_review_settings(cfg)
    summary = {
        "candidates": 0,
        "non_actionable": 0,
        "ignored_add_reduce": 0,
        "held_position": 0,
        "exposure_cap": 0,
        "proxy_veto": 0,
        "proxy_rank_skipped": 0,
        "observe_only": 0,
        "cooldown_or_duplicate": 0,
        "send_failed": 0,
    }
    ranked_buy_candidates: List[Dict[str, Any]] = []

    def _dispatch_ready_intraday_watch_signal(bundle: Dict[str, Any]) -> None:
        nonlocal sent_count
        result = bundle["result"]
        action = bundle["action"]
        cooldown_key = bundle["cooldown_key"]
        state_key = bundle["state_key"]
        signal_id = bundle["signal_id"]
        thesis_id = bundle["thesis_id"]
        source_query_id = bundle["source_query_id"]
        payload_hash = bundle["payload_hash"]
        first_seen_at = bundle["first_seen_at"]
        current_status = bundle["current_status"]

        message = NotificationBuilder.build_intraday_signal_alert(result, action=action)
        if notifier.send(message, email_stock_codes=[result.code]):
            mark_sent = getattr(notifier, "mark_sent_with_cooldown", None)
            if callable(mark_sent):
                mark_sent(cooldown_key, current_time=now)
            _upsert_persistent_intraday_state(
                notifier,
                state_key=state_key,
                event_type="watch_signal",
                cooldown_key=cooldown_key,
                stock_code=result.code,
                signal_id=signal_id or None,
                thesis_id=thesis_id,
                action_or_trigger=action or "signal",
                watch_confirm_status=current_status or None,
                source_query_id=source_query_id,
                payload_hash=payload_hash,
                first_seen_at=first_seen_at,
                last_seen_at=now,
                last_sent_at=now,
            )
            sent_count += 1
        else:
            summary["send_failed"] += 1

    for result in results:
        if not isinstance(result, AnalysisResult) or not getattr(result, "success", False):
            continue
        summary["candidates"] += 1

        should_push = getattr(notifier, "should_push_result", None)
        if callable(should_push) and not should_push(result):
            summary["non_actionable"] += 1
            logger.info(
                "[IntradayWatch] %s 当前为非 actionable 结论，跳过原子推送",
                result.code,
            )
            continue

        action = None
        get_action = getattr(notifier, "get_notification_action", None)
        if callable(get_action):
            action = get_action(result)

        # Sandbox-parity: 主系统与沙盒 replay_config_dual_pool_*_w55m.json 对齐后，
        # 只保留单次入场 (buy) 与单次退出 (sell) 的绝对动作；加仓 / 减仓属于
        # "模糊建议"，交由 intraday_stop_monitor_service 的 tight_minus2 止盈止损
        # 统一管理退出节奏。生产只推"买入 X 股"与止损/止盈触发的"卖出 X 股"。
        if action in {"add", "reduce"}:
            if sandbox_parity:
                summary["ignored_add_reduce"] += 1
                logger.info(
                    "[IntradayWatch] %s action=%s 已在 sandbox-parity 模式下忽略（只推 buy/sell 绝对操作）",
                    result.code,
                    action,
                )
                continue

        # Sandbox-parity: 已持仓抑制。沙盒回放里同股加仓受三道闸（T+1、浮盈门槛、
        # close 在 max_high 1% 内）约束，绝大多数情况下不会在同日对已开仓股再开
        # 第二手。主系统 `compute_trade_action` 没有复刻这三道闸，会在消息体里把
        # 买入文案改写成"加仓 X 股"，导致用户买入几分钟后就收到加仓提醒。
        # 对齐沙盒"单次入场 + 单次退出"契约：只要该股在对应子账本已有仓位，
        # 买入侧的 watchlist 推送一律跳过，让 `intraday_stop_monitor_service`
        # 独占退出时机。
        #
        # 2026-04-21 追加：
        #   1. 已持仓判定必须读**该股票路由到的子账本** (pro30_book=3 /
        #      styleC30_book=4)，而不是默认 account_id=2。否则 book 里已持有
        #      的股票会因为默认账户查不到而漏放行（2026-04-21 实盘 13 条
        #      推送里 601138/002241/300454 就因此漏过了已持仓抑制）。
        #   2. 加一道组合层 exposure cap：对齐沙盒冻结基线
        #      `max_total_exposure_pct=80`，当该子账本
        #      `total_market_value >= total_equity × 80%` 时直接拒入。
        #      这是沙盒从 ~1000 confirm → 数百 buy 的最后一档降维，主系统
        #      此前完全没有这一层，导致 watchlist 在满仓附近仍然刷屏推送。
        _account_id: Optional[int] = None
        _routed_book_name: str = ""
        _snapshot: Optional[Dict[str, Any]] = None
        if action in {"buy", "add"}:
            if sandbox_parity:
                try:
                    from src.services.push_trade_action_service import (
                        DEFAULT_PUSH_ACCOUNT_ID,
                        _find_position_shares,
                        load_push_portfolio_snapshot,
                    )
                    _routed_account_id: Optional[int] = None
                    _routed_book_name: str = ""
                    try:
                        from src.services.intraday_sub_book_router import resolve_sub_book_for
                        if getattr(cfg, "intraday_sub_book_enabled", False):
                            _matched = resolve_sub_book_for(
                                result.code,
                                sub_books=getattr(cfg, "intraday_sub_books", ()) or (),
                            )
                            if _matched:
                                _routed_account_id = int(_matched.get("account_id"))
                                _routed_book_name = str(_matched.get("name") or "")
                    except Exception:
                        _routed_account_id = None
                        _routed_book_name = ""

                    _account_id = _routed_account_id or DEFAULT_PUSH_ACCOUNT_ID
                    _snapshot = load_push_portfolio_snapshot(account_id=_account_id)
                    _held = _find_position_shares(_snapshot or {}, result.code) if _snapshot else 0.0
                except Exception as _exc:  # pragma: no cover - fail-open
                    logger.debug(
                        "[IntradayWatch] %s 已持仓/暴露判定失败，放行本次推送: %s",
                        result.code,
                        _exc,
                    )
                    _snapshot = None
                    _held = 0.0
                if _held > 0:
                    summary["held_position"] += 1
                    logger.info(
                        "[IntradayWatch] %s 已持有 %s 股（book=%s, account_id=%s），sandbox-parity 模式下跳过买入侧推送（单次入场语义，退出由 stop monitor 接管）",
                        result.code,
                        _held,
                        _routed_book_name or "-",
                        _account_id,
                    )
                    continue

                # 组合层 exposure cap（沙盒 max_total_exposure_pct=80 冻结基线）
                if isinstance(_snapshot, dict) and proxy_review_mode != "proxy_rank_topk_v1":
                    try:
                        _total_equity = float(_snapshot.get("total_equity") or 0.0)
                        _total_mv = float(_snapshot.get("total_market_value") or 0.0)
                    except (TypeError, ValueError):
                        _total_equity = 0.0
                        _total_mv = 0.0
                    _cap = _total_equity * 0.80
                    if _total_equity > 0 and (_cap - _total_mv) <= 0:
                        summary["exposure_cap"] += 1
                        logger.info(
                            "[IntradayWatch] %s sandbox-parity 组合暴露已达 80%%（book=%s, account_id=%s, mv=%.2f / equity=%.2f），拒入买入推送",
                            result.code,
                            _routed_book_name or "-",
                            _account_id,
                            _total_mv,
                            _total_equity,
                        )
                        continue

        if action in {"buy", "add"}:
            if confirmation_service is None:
                confirmation_service = IntradayTimeframeConfirmationService()
            _apply_intraday_timeframe_confirmation(
                result,
                action=action,
                confirmation_service=confirmation_service,
                current_time=now,
            )

            # Phase 3 Wave 5: rule-only path applies the verified baseline
            # post-confirmation proxy review *after* timeframe confirmation so
            # quality_15m / timing_5m are populated. In sandbox-parity long-only
            # mode this can resolve to proxy_rank_topk_v1; legacy single-account
            # mode falls back to proxy_hard@55.
            agent_meta = getattr(result, "agent_metadata", None) or {}
            rule_only_meta = (
                agent_meta.get("intraday_rule_only")
                if isinstance(agent_meta, dict)
                else None
            )
            if isinstance(rule_only_meta, dict):
                _proxy_result, veto_reason = _evaluate_post_confirmation_proxy_gate(
                    result,
                    mode=proxy_review_mode,
                    min_score=proxy_min_score,
                )
                if veto_reason is not None:
                    summary["proxy_veto"] += 1
                    logger.info(
                        "[IntradayWatch] %s rule-only 候选未通过 %s 终审，不推送：%s",
                        result.code,
                        _format_intraday_proxy_review_label(proxy_review_mode, proxy_min_score),
                        veto_reason,
                    )
                    continue

        cooldown_key = f"schedule_intraday_watch_scan:{result.code}:{action or 'signal'}"
        initial_discipline = _resolve_intraday_watch_discipline(
            result,
            current_time=now,
        )
        signal_id = str(initial_discipline.get("signal_id") or "").strip()
        state_key = signal_id or cooldown_key
        previous_state = _get_persistent_intraday_state(notifier, state_key=state_key)

        first_seen_at = _to_datetime((previous_state or {}).get("first_seen_at"))
        if first_seen_at is not None:
            discipline = _resolve_intraday_watch_discipline(
                result,
                current_time=now,
                created_at=first_seen_at,
            )
        else:
            discipline = initial_discipline
            first_seen_at = now

        signal_id = str(discipline.get("signal_id") or signal_id or "").strip()
        thesis_id = str(discipline.get("thesis_id") or "").strip() or None
        source_query_id = str(discipline.get("source_query_id") or getattr(result, "query_id", "") or "").strip() or None
        state_key = signal_id or cooldown_key
        current_status = str(discipline.get("watch_confirm_status") or "").strip().lower()
        payload_hash = _build_intraday_watch_payload_hash(result, discipline, action=action)
        proxy_score, proxy_reason = _get_post_confirmation_proxy_summary(result)
        confirmation_debug = _format_intraday_confirmation_debug(discipline)

        if sandbox_parity and action == "buy" and not _is_final_buy_watch_state(discipline):
            summary["observe_only"] += 1
            final_buy_requirement = _final_buy_watch_state_requirement_label()
            if proxy_score is None:
                logger.info(
                    "[IntradayWatch] %s 尚未达到 sandbox-parity 最终买点（要求 %s），当前 gate=%s watch=%s%s，proxy_score=unavailable，跳过观察态提醒",
                    result.code,
                    final_buy_requirement,
                    str(discipline.get("gate_status") or "-").strip() or "-",
                    current_status or "-",
                    f"，{confirmation_debug}" if confirmation_debug else "",
                )
            else:
                logger.info(
                    "[IntradayWatch] %s 尚未达到 sandbox-parity 最终买点（要求 %s），当前 gate=%s watch=%s%s，proxy_score=%.1f reason=%s，跳过观察态提醒",
                    result.code,
                    final_buy_requirement,
                    str(discipline.get("gate_status") or "-").strip() or "-",
                    current_status or "-",
                    f"，{confirmation_debug}" if confirmation_debug else "",
                    proxy_score,
                    proxy_reason,
                )
            continue

        if sandbox_parity and action == "buy":
            if proxy_score is None:
                if proxy_review_mode == "proxy_rank_topk_v1":
                    logger.info(
                        "[IntradayWatch] %s 已达到 sandbox-parity 最终买点，gate=%s watch=%s，proxy_score=unavailable，进入 proxy_rank_topk_v1 候选池等待本轮终排",
                        result.code,
                        str(discipline.get("gate_status") or "-").strip() or "-",
                        current_status or "-",
                    )
                else:
                    logger.info(
                        "[IntradayWatch] %s 已达到 sandbox-parity 最终买点，gate=%s watch=%s，proxy_score=unavailable，准备发送最终买入提醒",
                        result.code,
                        str(discipline.get("gate_status") or "-").strip() or "-",
                        current_status or "-",
                    )
            else:
                if proxy_review_mode == "proxy_rank_topk_v1":
                    logger.info(
                        "[IntradayWatch] %s 已达到 sandbox-parity 最终买点，gate=%s watch=%s，proxy_score=%.1f reason=%s，进入 proxy_rank_topk_v1 候选池等待本轮终排",
                        result.code,
                        str(discipline.get("gate_status") or "-").strip() or "-",
                        current_status or "-",
                        proxy_score,
                        proxy_reason,
                    )
                else:
                    logger.info(
                        "[IntradayWatch] %s 已达到 sandbox-parity 最终买点，gate=%s watch=%s，proxy_score=%.1f reason=%s，准备发送最终买入提醒",
                        result.code,
                        str(discipline.get("gate_status") or "-").strip() or "-",
                        current_status or "-",
                        proxy_score,
                        proxy_reason,
                    )

        if signal_id and (previous_state is None or previous_state.get("state_key") != state_key):
            previous_state = _get_persistent_intraday_state(notifier, state_key=state_key)

        _upsert_persistent_intraday_state(
            notifier,
            state_key=state_key,
            event_type="watch_signal",
            cooldown_key=cooldown_key,
            stock_code=result.code,
            signal_id=signal_id or None,
            thesis_id=thesis_id,
            action_or_trigger=action or "signal",
            watch_confirm_status=current_status or None,
            source_query_id=source_query_id,
            payload_hash=payload_hash,
            first_seen_at=first_seen_at,
            last_seen_at=now,
        )

        send_watch_signal = _should_send_watch_signal(
            previous_state,
            current_status=current_status,
        )
        # Defense-in-depth: regardless of whether the signal_id-based gate
        # or the legacy cooldown_key gate is in charge, always honour the
        # configured intraday push cooldown. This prevents future regressions
        # from re-causing the 2026-04-21 spam incident where drifting signal
        # ids let the signal_id gate return True on every scan.
        should_send_cooldown = getattr(notifier, "should_send_with_cooldown", None)
        if send_watch_signal is None:
            if callable(should_send_cooldown) and not should_send_cooldown(cooldown_key, current_time=now):
                summary["cooldown_or_duplicate"] += 1
                logger.info("[IntradayWatch] %s 命中冷却窗口，跳过重复提醒", result.code)
                continue
        elif not send_watch_signal:
            summary["cooldown_or_duplicate"] += 1
            logger.info(
                "[IntradayWatch] %s 同一 signal_id=%s 当前仍为 %s，跳过重复提醒",
                result.code,
                signal_id or "-",
                current_status or "unknown",
            )
            continue
        else:
            if callable(should_send_cooldown) and not should_send_cooldown(cooldown_key, current_time=now):
                summary["cooldown_or_duplicate"] += 1
                logger.info(
                    "[IntradayWatch] %s signal_id=%s 命中冷却窗口，跳过重复提醒",
                    result.code,
                    signal_id or "-",
                )
                continue

        dispatch_bundle = {
            "result": result,
            "action": action,
            "cooldown_key": cooldown_key,
            "state_key": state_key,
            "signal_id": signal_id,
            "thesis_id": thesis_id,
            "source_query_id": source_query_id,
            "payload_hash": payload_hash,
            "first_seen_at": first_seen_at,
            "current_status": current_status,
        }

        if action == "buy" and proxy_review_mode == "proxy_rank_topk_v1":
            agent_meta = getattr(result, "agent_metadata", None) or {}
            rule_only_meta = (
                agent_meta.get("intraday_rule_only") if isinstance(agent_meta, dict) else None
            )
            ranked_buy_candidates.append(
                {
                    **dispatch_bundle,
                    "account_id": _account_id,
                    "book_name": _routed_book_name or "default",
                    "snapshot": _snapshot,
                    "proxy_score": float(proxy_score or 0.0),
                    "normalized_score": float(
                        (rule_only_meta or {}).get("normalized_score") or 0.0
                    ),
                    "priority": str((rule_only_meta or {}).get("priority") or "").strip().lower(),
                }
            )
            continue

        _dispatch_ready_intraday_watch_signal(dispatch_bundle)

    if ranked_buy_candidates:
        grouped_candidates: Dict[Tuple[Optional[int], str], List[Dict[str, Any]]] = {}
        for candidate in ranked_buy_candidates:
            key = (
                candidate.get("account_id"),
                str(candidate.get("book_name") or "default"),
            )
            grouped_candidates.setdefault(key, []).append(candidate)

        for (account_id, book_name), candidates in grouped_candidates.items():
            rank_slots = _intraday_proxy_rank_topk_limit_for_snapshot(
                candidates[0].get("snapshot") if candidates else None
            )
            candidates.sort(
                key=lambda item: (
                    float(item.get("proxy_score") or 0.0),
                    float(item.get("normalized_score") or 0.0),
                    1 if item.get("priority") == "high" else 0,
                ),
                reverse=True,
            )

            if rank_slots <= 0:
                summary["exposure_cap"] += len(candidates)
                for candidate in candidates:
                    result = candidate["result"]
                    logger.info(
                        "[IntradayWatch] %s book=%s account_id=%s proxy_rank_topk_v1 当前无剩余暴露槽位，跳过最终买入提醒",
                        result.code,
                        book_name,
                        account_id or "-",
                    )
                continue

            selected = candidates[:rank_slots]
            suppressed = candidates[rank_slots:]
            logger.info(
                "[IntradayWatch] book=%s account_id=%s proxy_rank_topk_v1 候选=%d，slots=%d，入选=%d，抑制=%d",
                book_name,
                account_id or "-",
                len(candidates),
                rank_slots,
                len(selected),
                len(suppressed),
            )

            for index, candidate in enumerate(selected, start=1):
                result = candidate["result"]
                logger.info(
                    "[IntradayWatch] %s book=%s proxy_rank_topk_v1 入选 top-k（rank=%d/%d，score=%.1f，normalized=%.4f，priority=%s），发送最终买入提醒",
                    result.code,
                    book_name,
                    index,
                    len(candidates),
                    float(candidate.get("proxy_score") or 0.0),
                    float(candidate.get("normalized_score") or 0.0),
                    str(candidate.get("priority") or "-") or "-",
                )
                _dispatch_ready_intraday_watch_signal(candidate)

            for index, candidate in enumerate(suppressed, start=rank_slots + 1):
                summary["proxy_rank_skipped"] += 1
                result = candidate["result"]
                logger.info(
                    "[IntradayWatch] %s book=%s proxy_rank_topk_v1 未入选 top-k（rank=%d/%d，slots=%d，score=%.1f，normalized=%.4f，priority=%s），跳过最终买入提醒",
                    result.code,
                    book_name,
                    index,
                    len(candidates),
                    rank_slots,
                    float(candidate.get("proxy_score") or 0.0),
                    float(candidate.get("normalized_score") or 0.0),
                    str(candidate.get("priority") or "-") or "-",
                )

    if summary["candidates"] > 0:
        logger.info(
            "[IntradayWatch] atomic 推送汇总：候选=%d，已推送=%d，proxy终审否决=%d，rank抑制=%d，观察态跳过=%d，已持仓跳过=%d，暴露上限跳过=%d，冷却/重复=%d，非actionable=%d，sandbox忽略add/reduce=%d，发送失败=%d",
            summary["candidates"],
            sent_count,
            summary["proxy_veto"],
            summary["proxy_rank_skipped"],
            summary["observe_only"],
            summary["held_position"],
            summary["exposure_cap"],
            summary["cooldown_or_duplicate"],
            summary["non_actionable"],
            summary["ignored_add_reduce"],
            summary["send_failed"],
        )

    return sent_count


def _run_intraday_watch_scan_atomic_once(
    *,
    pipeline: StockAnalysisPipeline,
    notifier: NotificationService,
    stock_codes: List[str],
    current_time: Optional[datetime] = None,
    overlay_universe_codes: Optional[List[str]] = None,
) -> List[Any]:
    """Run intraday watch scan and emit atomic alerts as soon as each stock finishes."""
    if not stock_codes:
        return []

    fetcher_manager = getattr(pipeline, "fetcher_manager", None)
    confirmation_service: Optional[IntradayTimeframeConfirmationService] = None
    if fetcher_manager is not None:
        try:
            if len(stock_codes) >= 5:
                prefetch_count = fetcher_manager.prefetch_realtime_quotes(stock_codes)
                if prefetch_count > 0:
                    logger.info(
                        "[IntradayWatch] atomic 模式启用批量预取：%d 只股票共享实时行情缓存",
                        len(stock_codes),
                    )
            fetcher_manager.prefetch_stock_names(stock_codes, use_bulk=False)
        except Exception as exc:  # pragma: no cover - fail-open guard
            logger.warning("[IntradayWatch] atomic 预取失败，回退到逐股处理: %s", exc)

    if getattr(getattr(pipeline, "config", None), "trading_watch_confirm_enabled", False):
        try:
            confirmation_service = IntradayTimeframeConfirmationService(
                fetcher_manager=fetcher_manager or DataFetcherManager()
            )
            confirmation_service.prefetch_periods(stock_codes)
        except Exception as exc:  # pragma: no cover - fail-open guard
            confirmation_service = None
            logger.warning(
                "[IntradayWatch] atomic 分钟线批量预取失败，回退到逐股确认: %s",
                exc,
            )

    report_type_str = str(getattr(getattr(pipeline, "config", None), "report_type", "brief") or "brief").strip().lower()
    if report_type_str == "full":
        report_type = pipeline._normalize_report_type("full") if hasattr(pipeline, "_normalize_report_type") else None
    elif report_type_str == "simple":
        report_type = pipeline._normalize_report_type("simple") if hasattr(pipeline, "_normalize_report_type") else None
    else:
        report_type = pipeline._normalize_report_type("brief") if hasattr(pipeline, "_normalize_report_type") else None

    if report_type is None:
        from src.enums import ReportType
        report_type = ReportType.from_str(report_type_str)

    max_workers = max(1, int(getattr(pipeline, "max_workers", 1) or 1))
    results: List[Any] = []
    rule_only_mode = _intraday_llm_path_disabled()
    if rule_only_mode:
        logger.info(
            "[IntradayWatch] INTRADAY_DISABLE_LLM_PATH=true，盘中分析走规则驱动路径（rule_only=True）"
        )

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_code = {
            executor.submit(
                pipeline.process_single_stock,
                code,
                skip_analysis=False,
                single_stock_notify=False,
                report_type=report_type,
                analysis_query_id=uuid.uuid4().hex,
                current_time=current_time,
                rule_only=rule_only_mode,
            ): code
            for code in stock_codes
        }

        for future in as_completed(future_to_code):
            code = future_to_code[future]
            try:
                result = future.result()
            except Exception as exc:  # pragma: no cover - process_single_stock already guards, keep outer safety
                logger.error("[IntradayWatch] %s atomic 任务执行失败: %s", code, exc)
                continue

            if not result:
                continue

            results.append(result)
            if not getattr(result, "success", False):
                logger.warning(
                    "[%s] 分析结果标记为失败，不发送 atomic 提醒: %s",
                    code,
                    getattr(result, "error_message", None) or "未知原因",
                )
                continue

            sent_count = _push_intraday_watch_atomic_alerts(
                notifier=notifier,
                results=[result],
                current_time=current_time,
                confirmation_service=confirmation_service,
            )
            if sent_count > 0:
                logger.info("[IntradayWatch] %s atomic 即时推送 %d 条", code, sent_count)

    return results


def run_intraday_watch_scan_once(
    *,
    config: Config,
    args: Any,
    stock_codes: Optional[List[str]] = None,
    current_time: Optional[datetime] = None,
) -> List[Any]:
    """Rescan the active watchlist during market session and push one stock per message."""
    if getattr(args, "no_notify", False):
        logger.info("[IntradayWatch] 已配置 no_notify，跳过盘中 watchlist 轮询")
        return []

    if not getattr(config, "intraday_watch_scan_enabled", True):
        logger.info("[IntradayWatch] 已禁用盘中 watchlist 轮询")
        return []

    runtime_codes = list(stock_codes or [])
    if stock_codes is None:
        config.refresh_stock_list()
        runtime_codes = list(getattr(config, "stock_list", []) or [])

    runtime_codes = list(dict.fromkeys(runtime_codes))
    if not runtime_codes:
        logger.info("[IntradayWatch] 当前无自选股，跳过盘中轮询")
        return []

    _run_previous_session_data_check_if_needed(
        config=config,
        stock_codes=runtime_codes,
        current_time=current_time,
    )

    proxy_review_mode, proxy_min_score = _resolve_intraday_proxy_review_settings(config)

    active_codes = _filter_codes_for_active_session(runtime_codes, current_time=current_time)
    if not active_codes:
        logger.info("[IntradayWatch] 当前无处于连续竞价时段的标的，跳过本轮")
        return []

    notifier = NotificationService()
    if not notifier.is_available():
        logger.info("[IntradayWatch] 未配置通知渠道，跳过盘中 watchlist 轮询")
        return []

    save_analysis_history = bool(getattr(config, "intraday_save_analysis_history", False))
    save_context_snapshot = None
    if getattr(args, "no_context_snapshot", False) or not save_analysis_history:
        save_context_snapshot = False

    push_mode = _normalize_intraday_push_mode(config)
    runtime_config = copy.copy(config)
    runtime_config.single_stock_notify = push_mode == "report"

    pipeline = StockAnalysisPipeline(
        config=runtime_config,
        max_workers=getattr(args, "workers", None),
        query_id=uuid.uuid4().hex,
        query_source="schedule_intraday_watch_scan",
        save_context_snapshot=save_context_snapshot,
        save_analysis_history=save_analysis_history,
        save_local_report=False,
    )
    pipeline.notifier = notifier

    logger.info(
        "[IntradayWatch] 启动盘中 watchlist 轮询：%d -> %d 只活跃标的（push_mode=%s，proxy_review=%s）",
        len(runtime_codes),
        len(active_codes),
        push_mode,
        _format_intraday_proxy_review_label(proxy_review_mode, proxy_min_score),
    )
    candidate_codes, _ = _prefilter_intraday_watch_candidates(
        pipeline=pipeline,
        config=config,
        stock_codes=active_codes,
        current_time=current_time,
    )
    if not candidate_codes:
        logger.info("[IntradayWatch] hunter 未筛出需要升级的标的，结束本轮")
        return []

    if push_mode == "atomic":
        results = _run_intraday_watch_scan_atomic_once(
            pipeline=pipeline,
            notifier=notifier,
            stock_codes=candidate_codes,
            current_time=current_time,
            overlay_universe_codes=active_codes,
        )
    else:
        results = pipeline.run(
            stock_codes=candidate_codes,
            dry_run=False,
            send_notification=True,
            merge_notification=False,
        )
    return results


def _resolve_position_price(
    fetcher_manager: DataFetcherManager,
    symbol: str,
    position: Dict[str, Any],
) -> Tuple[Optional[float], str]:
    quote = fetcher_manager.get_realtime_quote(symbol, log_final_failure=False)
    if quote is not None:
        price = _to_float(getattr(quote, "price", None))
        if price is not None and price > 0:
            return price, str(getattr(quote, "name", "") or "").strip()
    # During live-session stop/take checks, falling back to a stale portfolio
    # snapshot last_price can trigger false alerts. Missing live quote should
    # fail closed instead.
    return None, ""


def _resolve_sandbox_parity_account_ids(config: Config) -> frozenset[int]:
    if not getattr(config, "intraday_stop_monitor_enabled", False):
        return frozenset()
    if not getattr(config, "intraday_sub_book_enabled", False):
        return frozenset()

    account_ids = set()
    for book in getattr(config, "intraday_sub_books", ()) or ():
        try:
            if isinstance(book, dict):
                account_ids.add(int(book.get("account_id") or 0))
            elif isinstance(book, (list, tuple)) and len(book) >= 2:
                account_ids.add(int(book[1]))
        except (TypeError, ValueError):
            continue
    account_ids.discard(0)
    return frozenset(account_ids)


def _build_position_alert(
    *,
    account_key: str,
    account_name: str,
    symbol: str,
    display_name: str,
    quantity: float,
    avg_cost: Optional[float],
    current_price: float,
    threshold_price: float,
    trigger_type: str,
) -> Tuple[str, str, str, str]:
    if trigger_type == "stop_loss":
        title = f"{display_name}({symbol}) 触发止损线"
        cooldown_key = f"schedule_intraday_position:{account_key}:{symbol}:stop_loss"
        action_hint = "优先执行减仓或止损，避免纪律继续失效。"
        alert_type = "error"
        threshold_label = "止损线"
    else:
        title = f"{display_name}({symbol}) 触发止盈线"
        cooldown_key = f"schedule_intraday_position:{account_key}:{symbol}:take_profit"
        action_hint = "关注分批止盈或上移保护位，避免利润回撤。"
        alert_type = "warning"
        threshold_label = "止盈线"

    avg_cost_text = f"{avg_cost:.3f}" if avg_cost is not None else "-"
    content = "\n".join(
        [
            f"账户：{account_name}",
            f"仓位：{round(quantity, 4)}",
            f"现价：{current_price:.3f}",
            f"成本：{avg_cost_text}",
            f"{threshold_label}：{threshold_price:.3f}",
            f"建议：{action_hint}",
        ]
    )
    return title, content, cooldown_key, alert_type


def run_intraday_position_monitor_once(
    *,
    config: Config,
    current_time: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Check live portfolio prices and push per-stock stop-loss / take-profit alerts."""
    if not getattr(config, "intraday_position_monitor_enabled", True):
        logger.info("[IntradayPosition] 已禁用盘中持仓风控轮询")
        return []

    notifier = NotificationService()
    if not notifier.is_available():
        logger.info("[IntradayPosition] 未配置通知渠道，跳过盘中持仓轮询")
        return []

    portfolio_service = PortfolioService()
    fetcher_manager = DataFetcherManager()
    now = current_time or datetime.now()
    push_mode = _normalize_intraday_push_mode(config)
    sandbox_parity_account_ids = _resolve_sandbox_parity_account_ids(config)
    snapshot = portfolio_service.get_portfolio_snapshot(as_of=now.date())
    triggered_alerts: List[Dict[str, Any]] = []

    for account in snapshot.get("accounts", []):
        account_name = str(account.get("account_name") or account.get("account_id") or "portfolio")
        account_key = str(account.get("account_id") or account_name)
        try:
            account_id = int(account.get("account_id") or 0)
        except (TypeError, ValueError):
            account_id = 0
        if account_id and account_id in sandbox_parity_account_ids:
            logger.info(
                "[IntradayPosition] acc=%s 属于 sandbox-parity 子账本，legacy 静态止盈止损巡检跳过，本轮交由 intraday_stop_monitor_service 处理",
                account_id,
            )
            continue
        for position in account.get("positions", []):
            symbol = str(position.get("symbol") or "").strip().upper()
            if not symbol:
                continue

            market = position.get("market") or get_market_for_stock(symbol)
            if not is_market_session_active(market, current_time=now):
                continue

            quantity = _to_float(position.get("quantity")) or 0.0
            if quantity <= 0:
                continue

            current_price, quote_name = _resolve_position_price(fetcher_manager, symbol, position)
            if current_price is None or current_price <= 0:
                logger.info(
                    "[IntradayPosition] %s 缺少有效实时行情，跳过本轮阈值判定，避免使用旧价误报",
                    symbol,
                )
                continue

            stop_loss_price = _to_float(position.get("stop_loss_price"))
            take_profit_price = _to_float(position.get("take_profit_price"))
            avg_cost = _to_float(position.get("avg_cost"))
            display_name = quote_name or symbol

            trigger_type = None
            threshold_price = None
            if stop_loss_price is not None and current_price <= stop_loss_price:
                trigger_type = "stop_loss"
                threshold_price = stop_loss_price
            elif take_profit_price is not None and current_price >= take_profit_price:
                trigger_type = "take_profit"
                threshold_price = take_profit_price

            if trigger_type is None or threshold_price is None:
                continue

            title, content, cooldown_key, alert_type = _build_position_alert(
                account_key=account_key,
                account_name=account_name,
                symbol=symbol,
                display_name=display_name,
                quantity=quantity,
                avg_cost=avg_cost,
                current_price=current_price,
                threshold_price=threshold_price,
                trigger_type=trigger_type,
            )
            if not notifier.should_send_with_cooldown(cooldown_key, current_time=now):
                logger.info("[IntradayPosition] %s 命中冷却窗口，跳过重复提醒", symbol)
                continue

            if push_mode == "atomic":
                message = NotificationBuilder.build_intraday_position_alert(
                    account_name=account_name,
                    symbol=symbol,
                    display_name=display_name,
                    quantity=quantity,
                    avg_cost=avg_cost,
                    current_price=current_price,
                    threshold_price=threshold_price,
                    trigger_type=trigger_type,
                )
            else:
                message = NotificationBuilder.build_simple_alert(
                    title=title,
                    content=content,
                    alert_type=alert_type,
                )
            if notifier.send(message, email_stock_codes=[symbol]):
                notifier.mark_sent_with_cooldown(cooldown_key, current_time=now)
                triggered_alerts.append(
                    {
                        "account_name": account_name,
                        "symbol": symbol,
                        "trigger_type": trigger_type,
                        "current_price": current_price,
                        "threshold_price": threshold_price,
                    }
                )

    if triggered_alerts:
        logger.info("[IntradayPosition] 本轮触发 %d 条持仓提醒", len(triggered_alerts))
    return triggered_alerts

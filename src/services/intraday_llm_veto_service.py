# -*- coding: utf-8 -*-
"""Intraday LLM Veto Service — B 方案哨兵

只在"priority=high + 命中高严重度风险标签"时才调用 LLM，做一票否决。
失败 / 超时 / JSON 损坏 → 一律 fail-open 返回 action=pass。

调用顺序（在盘中 watch scan 链路）：
    hunter → (optional) IntradayLocalReviewService → confirmation → ★ veto → 推送

详见 docs/intraday-llm-veto-plan-b-20260419-v2.md § Phase 2。
"""

from __future__ import annotations

import copy
import json
import logging
from typing import Any, Dict, List, Mapping, Optional

from json_repair import repair_json

from src.agent.llm_adapter import LLMToolAdapter
from src.config import Config
from src.services.llm_cache_store import LLMCacheStore, build_default_store
from src.storage import persist_llm_usage

logger = logging.getLogger(__name__)


# 命中其一即可触发 LLM 调用的 risk_flags（高严重度硬标签）
_HIGH_SEVERITY_RISK_FLAGS = {
    "价格偏离 MA5 过大",
    "日内涨跌幅偏大",
    "量价呈放量下跌",
}

# 含此前缀的 risk_flag 也视为高严重度
_HIGH_SEVERITY_RISK_FLAG_PREFIXES = ("趋势转弱：",)

# news_card.category 命中时视为高严重度
_HIGH_SEVERITY_NEWS_CATEGORIES = {
    "问询函",
    "业绩雷",
    "立案",
    "停牌",
    "退市风险警示",
}


def _parse_json_object(raw_text: str) -> Dict[str, Any]:
    text = str(raw_text or "").strip()
    if not text:
        raise ValueError("empty response")
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError, json.JSONDecodeError):
        parsed = json.loads(repair_json(text))
    if not isinstance(parsed, dict):
        raise ValueError("response is not a JSON object")
    return parsed


def _truncate(value: Any, limit: int = 120) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _collect_reasons(value: Any) -> List[str]:
    if isinstance(value, (list, tuple)):
        items = list(value)
    elif isinstance(value, str):
        items = [value]
    else:
        items = []
    return [_truncate(item) for item in items[:3] if str(item or "").strip()]


def _matched_risk_tags(
    hunter_decision: Mapping[str, Any],
    fact_bundle: Mapping[str, Any],
) -> List[str]:
    """返回所有命中的高严重度风险标签，空列表表示未命中。"""
    matches: List[str] = []

    risk_flags_raw = hunter_decision.get("risk_flags")
    if isinstance(risk_flags_raw, (list, tuple)):
        for flag in risk_flags_raw:
            flag_text = str(flag or "").strip()
            if not flag_text:
                continue
            if flag_text in _HIGH_SEVERITY_RISK_FLAGS:
                matches.append(f"risk_flag:{flag_text}")
                continue
            if any(flag_text.startswith(prefix) for prefix in _HIGH_SEVERITY_RISK_FLAG_PREFIXES):
                matches.append(f"risk_flag:{flag_text}")

    realtime = fact_bundle.get("realtime") or {}
    if isinstance(realtime, Mapping):
        if realtime.get("is_st"):
            matches.append("realtime:is_st")
        if realtime.get("is_halt"):
            matches.append("realtime:is_halt")
        if realtime.get("is_delist_warning"):
            matches.append("realtime:is_delist_warning")

    news_cards = fact_bundle.get("news_cards")
    if isinstance(news_cards, (list, tuple)):
        for card in news_cards:
            if not isinstance(card, Mapping):
                continue
            severity = str(card.get("severity") or "").strip().lower()
            category = str(card.get("category") or "").strip()
            if severity == "high" and category in _HIGH_SEVERITY_NEWS_CATEGORIES:
                matches.append(f"news:{category}")

    return matches


class IntradayLLMVetoService:
    """窄触发、短超时、fail-open 的 LLM 否决器。"""

    SYSTEM_PROMPT = """你是盘中风险哨兵，只做一件事：判断当前这笔买入信号是否存在明显不该做的重大风险。

输入包含 hunter 已经通过预筛、多周期已经确认的一只候选股，以及命中的高严重度风险标签。
不要重新抓取数据，不要写长报告。

你的唯一任务：
- 如果证据支持"此刻不该买入"，输出 action="veto"
- 否则一律输出 action="pass"（允许放行）

默认倾向于 pass。只有证据明确指向"陷阱/黑天鹅"时才 veto。

只输出 JSON，不要任何多余文字：
{
  "action": "pass|veto",
  "confidence": 0.0,
  "reasons": ["最多3条，短句"]
}
"""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._model = str(
            getattr(config, "intraday_llm_veto_litellm_model", "") or ""
        ).strip()
        self._timeout_seconds = max(
            1, int(getattr(config, "intraday_llm_veto_timeout_seconds", 8) or 8)
        )
        self._max_output_tokens = max(
            64, int(getattr(config, "intraday_llm_veto_max_output_tokens", 256) or 256)
        )
        self._daily_budget = max(
            0, int(getattr(config, "intraday_llm_veto_daily_budget", 20) or 0)
        )
        self._per_code_daily_limit = max(
            0,
            int(getattr(config, "intraday_llm_veto_per_code_daily_limit", 1) or 0),
        )

        requested = bool(getattr(config, "intraday_llm_veto_enabled", False))
        self._adapter: Optional[LLMToolAdapter] = None
        if not requested:
            self._enabled = False
            return
        if not self._model:
            logger.warning(
                "[IntradayLLMVeto] enabled=True 但 intraday_llm_veto_litellm_model 为空，已强制禁用"
            )
            self._enabled = False
            return

        runtime_config = copy.copy(config)
        runtime_config.agent_litellm_model = self._model
        runtime_config.litellm_fallback_models = []
        runtime_config.agent_max_output_tokens = self._max_output_tokens
        adapter = LLMToolAdapter(config=runtime_config)
        if not adapter.is_available:
            logger.warning("[IntradayLLMVeto] 模型不可用，已禁用")
            self._enabled = False
            return
        self._adapter = adapter
        self._enabled = True
        self._cache: Optional[LLMCacheStore] = None
        try:
            self._cache = build_default_store("veto")
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug("[IntradayLLMVeto] cache init failed: %s", exc)
            self._cache = None

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def daily_budget(self) -> int:
        return self._daily_budget

    @property
    def per_code_daily_limit(self) -> int:
        return self._per_code_daily_limit

    @property
    def model(self) -> str:
        return self._model

    def should_invoke(
        self,
        hunter_decision: Mapping[str, Any],
        fact_bundle: Mapping[str, Any],
        timeframe_confirmation: Mapping[str, Any],
    ) -> bool:
        if not self._enabled:
            return False
        if not hunter_decision.get("escalate_to_review"):
            return False
        priority = str(hunter_decision.get("priority") or "").strip().lower()
        if priority != "high":
            return False
        status = str(timeframe_confirmation.get("status") or "").strip().lower()
        if status not in {"confirmed", "ready"}:
            return False
        return bool(_matched_risk_tags(hunter_decision, fact_bundle))

    def matched_tags(
        self,
        hunter_decision: Mapping[str, Any],
        fact_bundle: Mapping[str, Any],
    ) -> List[str]:
        return _matched_risk_tags(hunter_decision, fact_bundle)

    def evaluate(
        self,
        fact_bundle: Mapping[str, Any],
        hunter_decision: Mapping[str, Any],
        timeframe_confirmation: Mapping[str, Any],
    ) -> Dict[str, Any]:
        code = str(
            fact_bundle.get("code") or hunter_decision.get("code") or ""
        ).strip()
        matched = _matched_risk_tags(hunter_decision, fact_bundle)

        base_result: Dict[str, Any] = {
            "code": code,
            "action": "pass",
            "confidence": 0.0,
            "reasons": [],
            "model_used": self._model,
            "stage": "llm_veto",
            "version": "v1",
            "matched_risk_tags": matched,
        }

        if not self._enabled or self._adapter is None:
            base_result["reasons"] = ["service disabled"]
            return base_result

        realtime = (
            fact_bundle.get("realtime") if isinstance(fact_bundle, Mapping) else {}
        ) or {}
        payload = {
            "code": code,
            "stock_name": fact_bundle.get("stock_name"),
            "market": fact_bundle.get("market"),
            "matched_risk_tags": matched,
            "hunter": {
                "signal_side": hunter_decision.get("signal_side"),
                "priority": hunter_decision.get("priority"),
                "score": hunter_decision.get("score")
                or hunter_decision.get("normalized_score"),
                "risk_flags": hunter_decision.get("risk_flags"),
            },
            "realtime": {
                "price": realtime.get("price"),
                "change_pct": realtime.get("change_pct"),
                "volume": realtime.get("volume"),
                "turnover_rate": realtime.get("turnover_rate"),
                "is_st": realtime.get("is_st"),
                "is_halt": realtime.get("is_halt"),
                "is_delist_warning": realtime.get("is_delist_warning"),
            },
            "timeframe_confirmation": {
                "status": timeframe_confirmation.get("status"),
                "checks": timeframe_confirmation.get("checks"),
            },
            "news_cards": [
                {
                    "title": c.get("title") if isinstance(c, Mapping) else None,
                    "severity": c.get("severity") if isinstance(c, Mapping) else None,
                    "category": c.get("category") if isinstance(c, Mapping) else None,
                }
                for c in (fact_bundle.get("news_cards") or [])
                if isinstance(c, Mapping)
            ][:5],
        }

        try:
            messages = [
                {"role": "system", "content": self.SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        "仅输出 JSON：\n"
                        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                    ),
                },
            ]

            cache_key: Optional[str] = None
            cached_record: Optional[Dict[str, Any]] = None
            if self._cache is not None:
                try:
                    cache_key = self._cache.key(
                        messages=messages,
                        model=self._model,
                        temperature=0.0,
                        max_tokens=self._max_output_tokens,
                    )
                    cached_record = self._cache.get(cache_key)
                except Exception as exc:  # pragma: no cover - defensive
                    logger.debug("[IntradayLLMVeto] cache lookup failed: %s", exc)
                    cache_key = None
                    cached_record = None

            if cached_record is not None:
                raw_text = str(cached_record.get("content") or "")
                response_model = str(cached_record.get("model") or self._model)
                logger.debug(
                    "[IntradayLLMVeto] %s cache hit (key=%s...)",
                    code,
                    cache_key[:8] if cache_key else "",
                )
            else:
                response = self._adapter.call_text(
                    messages,
                    temperature=0.0,
                    max_tokens=self._max_output_tokens,
                    timeout=self._timeout_seconds,
                )
                if getattr(response, "provider", "") == "error":
                    logger.warning(
                        "[IntradayLLMVeto] %s 模型返回错误：%s，默认放行",
                        code,
                        getattr(response, "content", "")[:120],
                    )
                    base_result["reasons"] = ["model error"]
                    return base_result

                if isinstance(getattr(response, "usage", None), dict):
                    try:
                        persist_llm_usage(
                            response.usage,
                            response.model or self._model,
                            call_type="intraday_llm_veto",
                            stock_code=code,
                        )
                    except Exception as exc:  # noqa: BLE001
                        logger.debug(
                            "[IntradayLLMVeto] persist_llm_usage 失败：%s", exc
                        )

                raw_text = str(response.content or "")
                response_model = response.model or self._model
                if self._cache is not None and cache_key and raw_text:
                    try:
                        self._cache.put(
                            cache_key,
                            {
                                "content": raw_text,
                                "model": response_model,
                                "stock_code": code,
                            },
                        )
                    except Exception as exc:  # pragma: no cover - defensive
                        logger.debug(
                            "[IntradayLLMVeto] cache put failed: %s", exc
                        )
        except Exception as exc:  # fail-open
            logger.warning("[IntradayLLMVeto] %s 调用异常：%s，默认放行", code, exc)
            base_result["reasons"] = [f"call error: {exc}"]
            return base_result

        try:
            parsed = _parse_json_object(raw_text)
        except Exception as exc:  # fail-open
            logger.warning("[IntradayLLMVeto] %s JSON 解析失败：%s，默认放行", code, exc)
            base_result["reasons"] = ["json parse failed"]
            return base_result

        action = str(parsed.get("action") or "pass").strip().lower()
        if action not in {"pass", "veto"}:
            action = "pass"
        try:
            confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.0))))
        except (TypeError, ValueError):
            confidence = 0.0

        base_result.update(
            {
                "action": action,
                "confidence": confidence,
                "reasons": _collect_reasons(parsed.get("reasons")),
                "model_used": response_model,
            }
        )

        if action == "veto":
            logger.warning(
                "[IntradayLLMVeto] %s 被否决：reasons=%s tags=%s",
                code,
                base_result["reasons"],
                matched,
            )
        else:
            logger.info(
                "[IntradayLLMVeto] %s 放行：confidence=%.2f tags=%s",
                code,
                confidence,
                matched,
            )
        return base_result


__all__ = ["IntradayLLMVetoService"]

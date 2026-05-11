# -*- coding: utf-8 -*-
"""Optional local-model review gate for intraday compact fact bundles."""

from __future__ import annotations

import copy
import json
import logging
from typing import Any, Dict, Optional

from json_repair import repair_json

from src.agent.llm_adapter import LLMToolAdapter
from src.config import Config
from src.schemas import (
    IntradayCompactFactBundleSchema,
    IntradayHunterDecisionSchema,
    IntradayLocalReviewDecisionSchema,
)
from src.storage import persist_llm_usage

logger = logging.getLogger(__name__)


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


def _truncate_text(value: Any, *, limit: int = 160) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def _normalize_text_list(value: Any, *, limit: int = 90) -> list[str]:
    if isinstance(value, (str, bytes)):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        items = []
    return [
        _truncate_text(item, limit=limit)
        for item in items[:3]
        if str(item or "").strip()
    ]


class IntradayLocalReviewService:
    """Use a local/small LLM to decide whether a hunter candidate deserves full analysis."""

    SYSTEM_PROMPT = """你是盘中轻量复审器，只负责判断一只股票是否值得进入更昂贵的完整 AI 分析。

输入只有 compact fact bundle 和 hunter 决策结果。
不要重新抓取数据，不要写长报告，不要复述全部行情。

你的目标：
1. 判断这只股票现在是否真的值得升级到完整分析。
2. 如果不值得，明确是 skip 还是 watch。
3. 只输出 JSON，不输出额外解释。

输出 JSON 格式：
{
  "code": "股票代码",
  "signal_side": "buy|sell|hold|none",
  "priority": "high|medium|low",
  "action": "full_review|watch|skip",
  "confidence": 0.0,
  "escalate_to_full_analysis": true,
  "summary": "一句话结论，尽量短",
  "key_points": ["最多3条"],
  "risks": ["最多3条"],
  "next_focus": ["最多3条"],
  "state_transition": "upgrade_to_full_review|observe_pool|none"
}

规则：
- 只有在存在明确可执行机会或紧急风险，且值得更强模型继续深挖时，才使用 full_review。
- 有一定观察价值但暂不值得完整分析时，使用 watch。
- 明显噪音、证据不足或价值偏低时，使用 skip。
- confidence 使用 0.0 到 1.0。
"""

    def __init__(self, config: Config):
        self.config = config
        self.model = str(getattr(config, "intraday_local_review_litellm_model", "") or "").strip()
        self.timeout_seconds = max(1, int(getattr(config, "intraday_local_review_timeout_seconds", 45) or 45))
        self.max_output_tokens = max(128, int(getattr(config, "intraday_local_review_max_output_tokens", 900) or 900))
        self.enabled = bool(
            getattr(config, "intraday_local_review_enabled", False)
            and self.model
        )
        self._adapter: Optional[LLMToolAdapter] = None

        if not self.enabled:
            return

        runtime_config = copy.copy(config)
        runtime_config.agent_litellm_model = self.model
        runtime_config.litellm_fallback_models = []
        runtime_config.agent_max_output_tokens = self.max_output_tokens
        self._adapter = LLMToolAdapter(config=runtime_config)
        if not self._adapter.is_available:
            logger.warning("[IntradayLocalReview] 复审模型不可用，回退为不启用")
            self.enabled = False

    def evaluate(
        self,
        fact_bundle: Dict[str, Any],
        hunter_decision: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not self.enabled or self._adapter is None:
            raise RuntimeError("intraday local review is disabled")

        bundle = IntradayCompactFactBundleSchema.model_validate(fact_bundle)
        hunter = IntradayHunterDecisionSchema.model_validate(hunter_decision)
        payload = {
            "compact_fact_bundle": bundle.model_dump(),
            "hunter_decision": hunter.model_dump(),
        }
        response = self._adapter.call_text(
            [
                {"role": "system", "content": self.SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        "请基于下面的 JSON 输入给出盘中轻量复审结论，仅输出 JSON：\n"
                        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                    ),
                },
            ],
            temperature=0.1,
            max_tokens=self.max_output_tokens,
            timeout=self.timeout_seconds,
        )

        if response.provider == "error":
            raise RuntimeError(response.content or "local review call failed")
        if isinstance(response.usage, dict):
            persist_llm_usage(
                response.usage,
                response.model or self.model,
                call_type="intraday_local_review",
                stock_code=bundle.code,
            )

        parsed = _parse_json_object(response.content or "")
        action = str(parsed.get("action") or "").strip().lower()
        if action not in {"full_review", "watch", "skip"}:
            action = "full_review" if parsed.get("escalate_to_full_analysis") else "skip"

        escalate_to_full = bool(parsed.get("escalate_to_full_analysis"))
        if action == "full_review":
            escalate_to_full = True
        elif "escalate_to_full_analysis" not in parsed:
            escalate_to_full = False

        signal_side = str(parsed.get("signal_side") or hunter.signal_side or "none").strip().lower() or "none"
        priority = str(parsed.get("priority") or hunter.priority or "low").strip().lower() or "low"
        try:
            confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.0))))
        except (TypeError, ValueError):
            confidence = 0.0
        state_transition = str(parsed.get("state_transition") or "").strip().lower()
        if not state_transition:
            state_transition = "upgrade_to_full_review" if escalate_to_full else ("observe_pool" if action == "watch" else "none")

        decision = IntradayLocalReviewDecisionSchema(
            code=bundle.code,
            model_used=response.model or self.model,
            signal_side=signal_side,
            priority=priority,
            action=action,
            confidence=confidence,
            escalate_to_full_analysis=escalate_to_full,
            summary=_truncate_text(parsed.get("summary"), limit=180),
            key_points=_normalize_text_list(parsed.get("key_points"), limit=90),
            risks=_normalize_text_list(parsed.get("risks"), limit=90),
            next_focus=_normalize_text_list(parsed.get("next_focus"), limit=90),
            state_transition=state_transition,
        )
        return decision.model_dump()
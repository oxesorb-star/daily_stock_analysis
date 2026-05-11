"""Intraday Rule Proxy Gate (Phase 3 Wave 1).

This module exposes `IntradayRuleProxyGate`, a thin, deterministic
*rule-only* replacement for the pass-through LLM soft/hard review used inside
the replay engine. It is:

* Side-effect free and cheap (safe to call inside tight replay loops and
  inside production intraday watch scans).
* Numerically identical to the legacy function
    `src.services.intraday_replay_service._compute_model_proxy_score` so that
    both the historical dual-pool baselines (`dual_pool_52pct_20260418`,
    `dual_pool_2024_27pct_20260419`) and the current default rank baseline
    (`dual_pool_rank_topk_v1_4y_to_20260430_20260506`) keep producing
    bit-for-bit identical results after replay is wired to this gate.

The gate is intentionally *not* an LLM call: the sandbox `model_review_mode=
proxy_hard` configuration is a deterministic rule surface, and this module
makes that explicit by living outside `intraday_replay_service`.

See `docs/intraday-rule-only-migration-plan-v1.md` section 3.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


PROXY_BAND_V1_MARGIN_DEFAULT = 1.0


@dataclass(frozen=True)
class RuleProxyGateResult:
    """Outcome of a single rule-proxy evaluation."""

    score: float
    passed: bool
    mode: str  # "proxy_hard" | "proxy_soft" | "proxy_band_v1" | "proxy_rank_topk_v1" | "off"
    downgraded: bool  # only meaningful in proxy_soft
    reason: str


class IntradayRuleProxyGate:
    """Deterministic rule-only gate, parity with replay's internal function.

    The scoring formula mirrors
    :func:`src.services.intraday_replay_service._compute_model_proxy_score`.
    Any future evolution must update *both* sides or migrate replay to call
    this class (the latter is done in Phase 3 Wave 1).
    """

    @staticmethod
    def compute_score(
        *,
        fact_bundle: Mapping[str, Any],
        hunter_decision: Mapping[str, Any],
        quality_15m: Mapping[str, Any],
        timing_5m: Mapping[str, Any],
    ) -> float:
        trend = fact_bundle.get("trend") or {}
        signal_score = float(trend.get("signal_score") or 0.0)
        bias_ma5 = float(trend.get("bias_ma5") or 0.0)
        trend_status = str(trend.get("trend_status") or "")
        volume_status = str(trend.get("volume_status") or "")
        normalized = float(hunter_decision.get("normalized_score") or 0.0)
        quality = str(quality_15m.get("quality") or "")
        timing = str(timing_5m.get("timing") or "")

        score = signal_score * 0.6 + normalized * 100.0 * 0.2

        if trend_status == "强势多头":
            score += 8.0
        elif trend_status == "多头排列":
            score += 4.0
        elif trend_status == "弱势多头":
            score += 1.0
        elif trend_status in {"强势空头", "空头排列"}:
            score -= 6.0

        if volume_status == "放量上涨":
            score += 3.0
        elif volume_status == "放量下跌":
            score -= 4.0
        elif volume_status == "缩量回调":
            score += 1.5

        if quality == "confirmed_breakout":
            score += 4.0
        elif quality == "bear_trap_recovery":
            score += 2.0
        elif quality == "pullback_ready":
            score += 1.0

        if timing in {"entry_ready", "breakout_ready", "pullback_entry"}:
            score += 2.0

        if bias_ma5 > 0.06:
            score -= 4.0
        elif bias_ma5 > 0.04:
            score -= 2.0

        return max(0.0, min(100.0, score))

    @classmethod
    def evaluate(
        cls,
        *,
        fact_bundle: Mapping[str, Any],
        hunter_decision: Mapping[str, Any],
        quality_15m: Mapping[str, Any],
        timing_5m: Mapping[str, Any],
        mode: str,
        min_score: float,
    ) -> RuleProxyGateResult:
        """Return score + pass/downgrade decision for the given mode.

        `mode` mirrors `IntradayReplayConfig.model_review_mode`:
          - "proxy_hard": veto below threshold.
          - "proxy_soft": downgrade below threshold (caller decides tier).
                    - "proxy_band_v1": allow the 1-point gray zone below threshold
                        to pass with downgrade semantics, reject only below that band.
                    - "proxy_rank_topk_v1": always pass; caller ranks confirmed entries
                        by score instead of hard-vetoing them.
                    - anything else (including "off"): always pass.
        """
        score = cls.compute_score(
            fact_bundle=fact_bundle,
            hunter_decision=hunter_decision,
            quality_15m=quality_15m,
            timing_5m=timing_5m,
        )
        if mode == "proxy_hard":
            if score < min_score:
                return RuleProxyGateResult(
                    score=score, passed=False, mode=mode, downgraded=False,
                    reason=f"score<{min_score}",
                )
            return RuleProxyGateResult(
                score=score, passed=True, mode=mode, downgraded=False, reason="pass"
            )
        if mode == "proxy_band_v1":
            band_floor = max(0.0, float(min_score) - PROXY_BAND_V1_MARGIN_DEFAULT)
            if score < band_floor:
                return RuleProxyGateResult(
                    score=score,
                    passed=False,
                    mode=mode,
                    downgraded=False,
                    reason=f"band_reject<{band_floor}",
                )
            if score < min_score:
                return RuleProxyGateResult(
                    score=score,
                    passed=True,
                    mode=mode,
                    downgraded=True,
                    reason=f"band_downgrade<{min_score}",
                )
            return RuleProxyGateResult(
                score=score, passed=True, mode=mode, downgraded=False, reason="pass"
            )
        if mode == "proxy_rank_topk_v1":
            return RuleProxyGateResult(
                score=score,
                passed=True,
                mode=mode,
                downgraded=False,
                reason="rank_only",
            )
        if mode == "proxy_soft":
            if score < min_score:
                return RuleProxyGateResult(
                    score=score, passed=True, mode=mode, downgraded=True,
                    reason=f"downgrade<{min_score}",
                )
            return RuleProxyGateResult(
                score=score, passed=True, mode=mode, downgraded=False, reason="pass"
            )
        return RuleProxyGateResult(
            score=score, passed=True, mode=mode or "off",
            downgraded=False, reason="mode_disabled",
        )

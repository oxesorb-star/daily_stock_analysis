"""Intraday Rule Execution Gate (Phase 3 Wave 2).

Single entry point for the **rule-only prefilter decision** used by the
intraday watch-scan pipeline. It composes in a fixed, deterministic order:

    1. IntradayHunterService.evaluate(fact_bundle)
    2. IntradayRuleProxyGate.evaluate(fact_bundle, hunter_decision, ...)

and returns a uniform `RuleExecutionDecision` so that the live caller only
needs to call one method to get a yes/no prefilter verdict plus the raw
sub-decisions for logging/history.

Out of scope in this module (intentionally kept separate to avoid
divergence):

* The live multi-timeframe confirmation step
  (`IntradayTimeframeConfirmationService`) runs *after* the full-analysis
  stage against an `AnalysisResult`, not against a compact fact bundle, and
  therefore is a post-analysis step rather than a prefilter step. It stays
  at its current call site.
* Sizing (tier_a/b, max_total_exposure_pct, lot_size) is handled by
  `push_trade_action_service.compute_trade_action` and the sub-book router;
  it is not duplicated here.
* LLM services (`IntradayLocalReviewService`, `IntradayLLMVetoService`) are
  gated by `INTRADAY_DISABLE_LLM_PATH`; this module deliberately does not
  call them.

This module is **not yet wired into** `intraday_monitor_service` — it is
published as a ready-to-use rule gate. Wiring is a separate decision that
requires explicit opt-in.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

from src.services.hunter_service import IntradayHunterService
from src.services.intraday_rule_proxy_gate import (
    IntradayRuleProxyGate,
    RuleProxyGateResult,
)


@dataclass(frozen=True)
class RuleExecutionDecision:
    """Outcome of a single prefilter-stage rule chain evaluation."""

    passed: bool
    reason: str
    hunter_decision: Mapping[str, Any]
    proxy_result: Optional[RuleProxyGateResult]
    stage_failed: Optional[str]  # "hunter" | "proxy" | None when passed


@dataclass(frozen=True)
class RuleExecutionGateConfig:
    """Tunables for the gate; defaults mirror the frozen v2 baseline."""

    hunter_min_score: float = 0.55
    proxy_mode: str = "proxy_hard"
    proxy_min_score: float = 55.0
    require_buy_side: bool = True
    # When True the gate short-circuits after the hunter stage and returns
    # ``passed=True`` without consulting :class:`IntradayRuleProxyGate`.
    # This is the mode used by the live prefilter (Wave 4 opt-in), where
    # quality_15m / timing_5m are unavailable at prefilter time — running the
    # proxy stage with empty confirmation data would be misleading. The
    # deterministic replay path continues to enable the proxy stage.
    skip_proxy: bool = False


def _is_buy_side(hunter_decision: Mapping[str, Any]) -> bool:
    side = str(hunter_decision.get("signal_side") or "").strip().lower()
    if side == "buy":
        return True
    # Some upstream fact bundles carry action/decision hints; treat only
    # "buy" / "add" as entry candidates (sell/reduce never pass prefilter
    # entry gate).
    action = str(hunter_decision.get("action") or "").strip().lower()
    return action in {"buy", "add"}


class IntradayRuleExecutionGate:
    """Composite rule gate: hunter then RuleProxyGate, single method out."""

    def __init__(
        self,
        *,
        config: Optional[RuleExecutionGateConfig] = None,
        hunter: Optional[IntradayHunterService] = None,
    ) -> None:
        self.config = config or RuleExecutionGateConfig()
        self.hunter = hunter or IntradayHunterService(
            min_score=self.config.hunter_min_score
        )

    def evaluate(
        self,
        *,
        fact_bundle: Mapping[str, Any],
        quality_15m: Optional[Mapping[str, Any]] = None,
        timing_5m: Optional[Mapping[str, Any]] = None,
    ) -> RuleExecutionDecision:
        """Run hunter → RuleProxyGate in order; short-circuit on first reject."""
        # Stage 1: hunter prefilter.
        hunter_decision = self.hunter.evaluate(dict(fact_bundle))

        actionable = bool(hunter_decision.get("actionable"))
        if not actionable:
            return RuleExecutionDecision(
                passed=False,
                reason="hunter_not_actionable",
                hunter_decision=hunter_decision,
                proxy_result=None,
                stage_failed="hunter",
            )

        if self.config.require_buy_side and not _is_buy_side(hunter_decision):
            return RuleExecutionDecision(
                passed=False,
                reason="hunter_side_not_buy",
                hunter_decision=hunter_decision,
                proxy_result=None,
                stage_failed="hunter",
            )

        # Wave 4 opt-in: live prefilter uses skip_proxy=True because
        # quality_15m / timing_5m are post-analysis artifacts and running the
        # proxy stage against empty confirmations would produce spurious
        # rejects. The deterministic replay path keeps skip_proxy=False.
        if self.config.skip_proxy:
            return RuleExecutionDecision(
                passed=True,
                reason="hunter_passed_proxy_skipped",
                hunter_decision=hunter_decision,
                proxy_result=None,
                stage_failed=None,
            )

        # Stage 2: RuleProxyGate (deterministic scoring).
        proxy_result = IntradayRuleProxyGate.evaluate(
            fact_bundle=fact_bundle,
            hunter_decision=hunter_decision,
            quality_15m=quality_15m or {},
            timing_5m=timing_5m or {},
            mode=self.config.proxy_mode,
            min_score=self.config.proxy_min_score,
        )
        if not proxy_result.passed:
            return RuleExecutionDecision(
                passed=False,
                reason=f"rule_proxy_reject:{proxy_result.reason}",
                hunter_decision=hunter_decision,
                proxy_result=proxy_result,
                stage_failed="proxy",
            )

        return RuleExecutionDecision(
            passed=True,
            reason="rule_chain_passed",
            hunter_decision=hunter_decision,
            proxy_result=proxy_result,
            stage_failed=None,
        )

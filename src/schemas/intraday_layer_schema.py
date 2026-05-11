# -*- coding: utf-8 -*-
"""Schemas for intraday fact bundles and hunter-stage decisions."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class IntradayCompactFactBundleSchema(BaseModel):
    """Compact fact bundle shared by hunter/review/final stages."""

    model_config = ConfigDict(extra="allow")

    code: str
    stock_name: Optional[str] = None
    market: Optional[str] = None
    snapshot_time: Optional[str] = None
    report_language: Optional[str] = None
    realtime: Dict[str, Any] = Field(default_factory=dict)
    history_summary: Dict[str, Any] = Field(default_factory=dict)
    trend: Dict[str, Any] = Field(default_factory=dict)
    chip: Dict[str, Any] = Field(default_factory=dict)
    fundamental: Dict[str, Any] = Field(default_factory=dict)
    news_cards: List[Dict[str, Any]] = Field(default_factory=list)
    social_sentiment: Dict[str, Any] = Field(default_factory=dict)
    data_gaps: List[str] = Field(default_factory=list)


class IntradayHunterDecisionSchema(BaseModel):
    """Structured hunter-stage output used for prefilter decisions."""

    model_config = ConfigDict(extra="allow")

    code: str
    stage: str = "hunter"
    signal_side: str = "none"
    priority: str = "low"
    actionable: bool = False
    escalate_to_review: bool = False
    signal_score: int = 0
    normalized_score: float = 0.0
    reasons: List[str] = Field(default_factory=list)
    risk_flags: List[str] = Field(default_factory=list)
    data_gaps: List[str] = Field(default_factory=list)
    state_transition: str = "none"
    version: str = "v1"


class IntradayLocalReviewDecisionSchema(BaseModel):
    """Structured local-review output used before full AI escalation."""

    model_config = ConfigDict(extra="allow")

    code: str
    stage: str = "local_review"
    model_used: Optional[str] = None
    signal_side: str = "none"
    priority: str = "low"
    action: str = "skip"
    confidence: float = 0.0
    escalate_to_full_analysis: bool = False
    summary: str = ""
    key_points: List[str] = Field(default_factory=list)
    risks: List[str] = Field(default_factory=list)
    next_focus: List[str] = Field(default_factory=list)
    state_transition: str = "none"
    version: str = "v1"

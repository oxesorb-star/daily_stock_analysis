# -*- coding: utf-8 -*-
"""
===================================
股票智能分析系统 - 大盘复盘模块（支持 A 股 / 美股）
===================================

职责：
1. 根据 MARKET_REVIEW_REGION 配置选择市场区域（cn / us / both）
2. 执行大盘复盘分析并生成复盘报告
3. 保存和发送复盘报告
"""

import logging
from datetime import date, datetime
from typing import Optional

from src.config import get_config
from src.formatters import slice_at_max_bytes
from src.notification import NotificationService
from src.market_analyzer import MarketAnalyzer
from src.report_language import normalize_report_language
from src.search_service import SearchService
from src.analyzer import GeminiAnalyzer


logger = logging.getLogger(__name__)

_MARKET_REVIEW_PUSH_MAX_BYTES = 1500
_PREFERRED_PUSH_SECTION_KEYWORDS = {
    "en": ("Market Summary", "Outlook", "Strategy Plan", "Risk Alerts"),
    "zh": ("市场总结", "后市展望", "策略计划", "风险提示"),
}


def _get_market_review_text(language: str) -> dict[str, str]:
    normalized = normalize_report_language(language)
    if normalized == "en":
        return {
            "root_title": "# 🎯 Market Review",
            "push_title": "🎯 Market Review",
            "cn_title": "# A-share Market Recap",
            "us_title": "# US Market Recap",
            "separator": "> US market recap follows",
            "push_truncated_suffix": "\n\n...(Push condensed; see the saved report or Feishu doc for the full recap)",
        }
    return {
        "root_title": "# 🎯 大盘复盘",
        "push_title": "🎯 大盘复盘",
        "cn_title": "# A股大盘复盘",
        "us_title": "# 美股大盘复盘",
        "separator": "> 以下为美股大盘复盘",
        "push_truncated_suffix": "\n\n...(推送已压缩，完整复盘见本地报告或飞书文档)",
    }


def _summarize_market_review_lines(lines: list[str], *, max_lines: int = 2) -> str:
    summarized: list[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line in {"---", "***"}:
            continue
        if line.startswith("|"):
            continue
        if line.startswith(">"):
            line = line[1:].strip()
        if len(line) > 160:
            line = f"{line[:157].rstrip()}..."
        if not line:
            continue
        if not line.startswith(("- ", "* ")):
            line = f"- {line}"
        summarized.append(line)
        if len(summarized) >= max_lines:
            break
    return "\n".join(summarized)


def _parse_market_review_sections(review_report: str) -> tuple[str, list[dict[str, str | list[str]]]]:
    title = ""
    current_scope = ""
    current_heading = ""
    current_lines: list[str] = []
    sections: list[dict[str, str | list[str]]] = []

    def _flush_current_section() -> None:
        nonlocal current_heading, current_lines
        if not current_heading:
            return
        sections.append(
            {
                "scope": current_scope,
                "heading": current_heading,
                "lines": current_lines[:],
            }
        )
        current_heading = ""
        current_lines = []

    for raw_line in review_report.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            if current_heading:
                current_lines.append("")
            continue

        if stripped.startswith("# ") and not stripped.startswith("## "):
            _flush_current_section()
            current_scope = stripped
            continue

        if stripped.startswith("## "):
            if not title:
                title = stripped
            continue

        if stripped.startswith("### "):
            _flush_current_section()
            current_heading = stripped
            continue

        if current_heading:
            current_lines.append(stripped)

    _flush_current_section()
    return title, sections


def _select_market_review_push_sections(
    sections: list[dict[str, str | list[str]]],
    language: str,
) -> list[dict[str, str | list[str]]]:
    if not sections:
        return []

    normalized_language = normalize_report_language(language)
    preferred_keywords = _PREFERRED_PUSH_SECTION_KEYWORDS.get(
        normalized_language,
        _PREFERRED_PUSH_SECTION_KEYWORDS["zh"],
    )
    scopes = list(dict.fromkeys(str(section.get("scope") or "") for section in sections))
    has_multiple_scopes = len([scope for scope in scopes if scope]) > 1
    per_scope_limit = 2 if has_multiple_scopes else 4
    selected: list[dict[str, str | list[str]]] = []

    for scope in scopes:
        scoped_sections = [section for section in sections if str(section.get("scope") or "") == scope]
        scoped_selected: list[dict[str, str | list[str]]] = []
        used_indices: set[int] = set()

        for keyword in preferred_keywords:
            for index, section in enumerate(scoped_sections):
                heading = str(section.get("heading") or "")
                if index in used_indices or keyword.lower() not in heading.lower():
                    continue
                scoped_selected.append(section)
                used_indices.add(index)
                break
            if len(scoped_selected) >= per_scope_limit:
                break

        if scoped_selected:
            selected.extend(scoped_selected)
            continue

        if len(scoped_selected) < per_scope_limit:
            for index, section in enumerate(scoped_sections):
                if index in used_indices:
                    continue
                scoped_selected.append(section)
                used_indices.add(index)
                if len(scoped_selected) >= per_scope_limit:
                    break

        selected.extend(scoped_selected)

    return selected


def _build_market_review_push_fallback(review_report: str) -> str:
    lines: list[str] = []
    for raw_line in review_report.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped in {"---", "***"}:
            continue
        if stripped.startswith("#") or stripped.startswith("|"):
            continue
        if stripped.startswith(">"):
            stripped = stripped[1:].strip()
        if len(stripped) > 160:
            stripped = f"{stripped[:157].rstrip()}..."
        if not stripped:
            continue
        lines.append(f"- {stripped}" if not stripped.startswith(("- ", "* ")) else stripped)
        if len(lines) >= 4:
            break
    return "\n".join(lines)


def build_market_review_push_content(review_report: str, language: str = "zh") -> str:
    if not review_report:
        return ""

    review_text = _get_market_review_text(language)
    title, sections = _parse_market_review_sections(review_report)
    selected_sections = _select_market_review_push_sections(sections, language)

    blocks = [review_text["push_title"]]
    if title:
        blocks.extend(["", title])

    if selected_sections:
        last_scope = ""
        for section in selected_sections:
            scope = str(section.get("scope") or "")
            heading = str(section.get("heading") or "")
            body = _summarize_market_review_lines(list(section.get("lines") or []))
            if scope and scope != last_scope:
                blocks.extend(["", scope])
                last_scope = scope
            if heading and body:
                blocks.extend(["", heading, body])
    else:
        fallback = _build_market_review_push_fallback(review_report)
        if fallback:
            blocks.extend(["", fallback])

    content = "\n".join(blocks).strip()
    truncated, remaining = slice_at_max_bytes(content, _MARKET_REVIEW_PUSH_MAX_BYTES)
    if not remaining:
        return truncated

    suffix = review_text["push_truncated_suffix"]
    available_bytes = max(0, _MARKET_REVIEW_PUSH_MAX_BYTES - len(suffix.encode("utf-8")))
    truncated, _ = slice_at_max_bytes(content, available_bytes)
    return f"{truncated.rstrip()}{suffix}"


def run_market_review(
    notifier: NotificationService,
    analyzer: Optional[GeminiAnalyzer] = None,
    search_service: Optional[SearchService] = None,
    send_notification: bool = True,
    merge_notification: bool = False,
    override_region: Optional[str] = None,
    report_date: Optional[date] = None,
    notify_result: Optional[dict[str, bool]] = None,
) -> Optional[str]:
    """
    执行大盘复盘分析

    Args:
        notifier: 通知服务
        analyzer: AI分析器（可选）
        search_service: 搜索服务（可选）
        send_notification: 是否发送通知
        merge_notification: 是否合并推送（跳过本次推送，由 main 层合并个股+大盘后统一发送，Issue #190）
        override_region: 覆盖 config 的 market_review_region（Issue #373 交易日过滤后有效子集）
        report_date: 指定落盘文件日期（仅影响文件名，不影响分析行情日期）
        notify_result: 可选输出参数，返回本次是否实际完成了复盘通知发送

    Returns:
        复盘报告文本
    """
    logger.info("开始执行大盘复盘分析...")
    config = get_config()
    review_text = _get_market_review_text(getattr(config, "report_language", "zh"))
    region = (
        override_region
        if override_region is not None
        else (getattr(config, 'market_review_region', 'cn') or 'cn')
    )
    if region not in ('cn', 'us', 'both'):
        region = 'cn'

    notification_sent = False

    try:
        if region == 'both':
            # 顺序执行 A 股 + 美股，合并报告
            cn_analyzer = MarketAnalyzer(
                search_service=search_service, analyzer=analyzer, region='cn'
            )
            us_analyzer = MarketAnalyzer(
                search_service=search_service, analyzer=analyzer, region='us'
            )
            logger.info("生成 A 股大盘复盘报告...")
            cn_report = cn_analyzer.run_daily_review()
            logger.info("生成美股大盘复盘报告...")
            us_report = us_analyzer.run_daily_review()
            review_report = ''
            if cn_report:
                review_report = f"{review_text['cn_title']}\n\n{cn_report}"
            if us_report:
                if review_report:
                    review_report += f"\n\n---\n\n{review_text['separator']}\n\n"
                review_report += f"{review_text['us_title']}\n\n{us_report}"
            if not review_report:
                review_report = None
        else:
            market_analyzer = MarketAnalyzer(
                search_service=search_service,
                analyzer=analyzer,
                region=region,
            )
            review_report = market_analyzer.run_daily_review()
        
        if review_report:
            # 保存报告到文件
            target_date = report_date or datetime.now().date()
            date_str = target_date.strftime('%Y%m%d')
            report_filename = f"market_review_{date_str}.md"
            filepath = notifier.save_report_to_file(
                f"{review_text['root_title']}\n\n{review_report}",
                report_filename
            )
            logger.info(f"大盘复盘报告已保存: {filepath}")
            
            # 推送通知（合并模式下跳过，由 main 层统一发送）
            if merge_notification and send_notification:
                logger.info("合并推送模式：跳过大盘复盘单独推送，将在个股+大盘复盘后统一发送")
            elif send_notification and notifier.is_available():
                report_content = build_market_review_push_content(
                    review_report,
                    getattr(config, "report_language", "zh"),
                )

                success = notifier.send(report_content, email_send_to_all=True)
                if success:
                    notification_sent = True
                    logger.info("大盘复盘推送成功")
                else:
                    logger.warning("大盘复盘推送失败")
            elif not send_notification:
                logger.info("已跳过推送通知 (--no-notify)")

            if notify_result is not None:
                notify_result["notification_sent"] = notification_sent
            
            return review_report
        
    except Exception as e:
        logger.error(f"大盘复盘分析失败: {e}")

    if notify_result is not None:
        notify_result["notification_sent"] = notification_sent
    
    return None

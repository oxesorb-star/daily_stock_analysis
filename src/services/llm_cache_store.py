# -*- coding: utf-8 -*-
"""Shared LLM cache store.

基于 sha256 归一化键的轻量级 JSON 文件缓存，目标是在多次运行/重放时避免
对同一个 (prompt, model, 采样参数) 组合重复计费。

设计要点：
- 归一化键：对 messages 做排序/去抖（sort_keys，realtime 价格等浮点保留两位）。
- 命名空间：`veto/` `ensemble/` 等独立目录，按 UTC 日期分片，避免单目录膨胀。
- 原子写：写 `*.tmp` 后 rename；读失败视为 miss，不抛出。
- 失败静默：任何 IO 异常都不中断主流程。
- dry_run 模式：永远返回 miss 且不写盘，用于"只估算"场景。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

logger = logging.getLogger(__name__)

_DEFAULT_CACHE_DIR = "data/ai_cache"


def _normalize(value: Any) -> Any:
    """Recursively normalize a value so semantically-equal inputs produce
    the same cache key.

    - dict → sorted by keys
    - list/tuple → preserved order (order matters for messages)
    - float → rounded to 2 decimals (dampens realtime price jitter)
    - str/int/bool/None → as is
    """
    if isinstance(value, Mapping):
        return {str(k): _normalize(value[k]) for k in sorted(value.keys(), key=str)}
    if isinstance(value, (list, tuple)):
        return [_normalize(v) for v in value]
    if isinstance(value, float):
        # Round to 2dp to tolerate minor realtime quote drift.
        return round(value, 2)
    return value


class LLMCacheStore:
    """Shared LLM response cache.

    Thread-safe via a simple per-instance lock around directory creation and
    file writes. Reads are lock-free (best-effort).
    """

    def __init__(
        self,
        namespace: str,
        base_dir: Optional[Path] = None,
        *,
        enabled: bool = True,
        dry_run: bool = False,
    ) -> None:
        self.namespace = str(namespace or "default").strip() or "default"
        base = Path(base_dir) if base_dir else Path(
            os.getenv("LLM_CACHE_DIR", _DEFAULT_CACHE_DIR)
        )
        self.base_dir = base / self.namespace
        self.enabled = bool(enabled)
        self.dry_run = bool(dry_run)
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0
        self._writes = 0

    # ---- Key ----
    def key(
        self,
        *,
        messages: Any,
        model: str,
        temperature: float = 0.0,
        max_tokens: int = 0,
        extra: Optional[Mapping[str, Any]] = None,
    ) -> str:
        payload = {
            "messages": _normalize(messages),
            "model": str(model or "").strip(),
            "temperature": round(float(temperature or 0.0), 3),
            "max_tokens": int(max_tokens or 0),
            "extra": _normalize(extra or {}),
        }
        blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    # ---- Path ----
    def _path_for(self, key: str) -> Path:
        # 2-char shard prefix to avoid one-big-dir syndrome.
        return self.base_dir / key[:2] / f"{key}.json"

    # ---- Get ----
    def get(self, key: str) -> Optional[dict]:
        if not self.enabled or self.dry_run or not key:
            self._misses += 1
            return None
        path = self._path_for(key)
        if not path.is_file():
            self._misses += 1
            return None
        try:
            with path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            logger.debug("[LLMCache] read failed (%s): %s", path, exc)
            self._misses += 1
            return None
        if not isinstance(data, dict):
            self._misses += 1
            return None
        self._hits += 1
        return data

    # ---- Put ----
    def put(self, key: str, record: Mapping[str, Any]) -> bool:
        if not self.enabled or self.dry_run or not key:
            return False
        if not isinstance(record, Mapping):
            return False
        path = self._path_for(key)
        payload = dict(record)
        payload.setdefault(
            "cached_at", datetime.now(timezone.utc).isoformat(timespec="seconds")
        )
        payload.setdefault("namespace", self.namespace)
        try:
            with self._lock:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                with tmp.open("w", encoding="utf-8") as fh:
                    json.dump(payload, fh, ensure_ascii=False)
                os.replace(tmp, path)
            self._writes += 1
            return True
        except OSError as exc:
            logger.debug("[LLMCache] write failed (%s): %s", path, exc)
            return False

    # ---- Stats ----
    def stats(self) -> dict:
        return {
            "namespace": self.namespace,
            "hits": self._hits,
            "misses": self._misses,
            "writes": self._writes,
            "enabled": self.enabled,
            "dry_run": self.dry_run,
            "base_dir": str(self.base_dir),
        }


def build_default_store(namespace: str) -> LLMCacheStore:
    """Factory that reads env toggles."""
    enabled_raw = os.getenv("LLM_CACHE_ENABLED", "true").strip().lower()
    enabled = enabled_raw not in {"0", "false", "no", "off"}
    dry_raw = os.getenv("LLM_CACHE_DRY_RUN", "false").strip().lower()
    dry_run = dry_raw in {"1", "true", "yes", "on"}
    return LLMCacheStore(namespace=namespace, enabled=enabled, dry_run=dry_run)


__all__ = ["LLMCacheStore", "build_default_store"]

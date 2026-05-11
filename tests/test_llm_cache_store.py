# -*- coding: utf-8 -*-
"""Tests for LLMCacheStore."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.services.llm_cache_store import LLMCacheStore, build_default_store


class TestLLMCacheStore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _store(self, **kwargs):
        return LLMCacheStore(namespace="veto", base_dir=self.base, **kwargs)

    def test_key_stable_across_dict_reorder(self):
        s = self._store()
        messages = [
            {"role": "system", "content": "you are a sentinel"},
            {"role": "user", "content": "check"},
        ]
        k1 = s.key(messages=messages, model="x", temperature=0.0, max_tokens=100)
        k2 = s.key(
            messages=messages,
            model="x",
            temperature=0.0,
            max_tokens=100,
            extra={"a": 1, "b": 2},
        )
        k3 = s.key(
            messages=messages,
            model="x",
            temperature=0.0,
            max_tokens=100,
            extra={"b": 2, "a": 1},
        )
        # extra order does not matter
        self.assertEqual(k2, k3)
        # but extra presence changes the key
        self.assertNotEqual(k1, k2)

    def test_key_rounds_float_to_2dp(self):
        s = self._store()
        k_a = s.key(
            messages=[{"role": "user", "content": "px"}],
            model="m",
            temperature=0.0,
            max_tokens=10,
            extra={"price": 10.123},
        )
        k_b = s.key(
            messages=[{"role": "user", "content": "px"}],
            model="m",
            temperature=0.0,
            max_tokens=10,
            extra={"price": 10.125},  # rounds to 10.12, should collide with 10.123→10.12
        )
        self.assertEqual(k_a, k_b)
        k_c = s.key(
            messages=[{"role": "user", "content": "px"}],
            model="m",
            temperature=0.0,
            max_tokens=10,
            extra={"price": 10.20},
        )
        self.assertNotEqual(k_a, k_c)

    def test_put_get_roundtrip(self):
        s = self._store()
        k = s.key(
            messages=[{"role": "user", "content": "hi"}],
            model="m",
            temperature=0.0,
            max_tokens=10,
        )
        self.assertIsNone(s.get(k))  # miss
        self.assertTrue(s.put(k, {"content": '{"action":"pass"}', "model": "m"}))
        got = s.get(k)
        self.assertIsNotNone(got)
        self.assertEqual(got["content"], '{"action":"pass"}')
        stats = s.stats()
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["writes"], 1)

    def test_dry_run_never_writes(self):
        s = self._store(dry_run=True)
        k = s.key(
            messages=[{"role": "user", "content": "hi"}],
            model="m",
            temperature=0.0,
            max_tokens=10,
        )
        self.assertFalse(s.put(k, {"content": "x"}))
        self.assertIsNone(s.get(k))

    def test_disabled_returns_none(self):
        s = self._store(enabled=False)
        k = s.key(
            messages=[{"role": "user", "content": "hi"}],
            model="m",
            temperature=0.0,
            max_tokens=10,
        )
        self.assertFalse(s.put(k, {"content": "x"}))
        self.assertIsNone(s.get(k))

    def test_build_default_store_respects_env(self):
        with patch.dict(
            os.environ,
            {"LLM_CACHE_ENABLED": "false", "LLM_CACHE_DIR": self._tmp.name},
        ):
            s = build_default_store("any")
            self.assertFalse(s.enabled)


if __name__ == "__main__":
    unittest.main()

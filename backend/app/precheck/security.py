"""规范化序列化、哈希与回执印章。

回执在预检提交时落库，之后即使模板原文暂时不可读，法务仍可凭回执内的
快照、内容哈希与 HMAC 印章复核旧版预检证据。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Any

SEAL_SECRET = os.environ.get(
    "PRECHECK_SEAL_SECRET", "local-template-precheck-secret-2026"
)


def canonical_json(obj: Any) -> str:
    """稳定的规范化 JSON：键排序、无空白、中文不转义，供哈希与验签使用。"""
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_canonical(obj: Any) -> str:
    return sha256_text(canonical_json(obj))


def seal_payload(payload: dict[str, Any]) -> str:
    """对回执签名载荷计算 HMAC-SHA256。"""
    digest = hmac.new(
        SEAL_SECRET.encode("utf-8"),
        canonical_json(payload).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"hmac-sha256:{digest}"


def verify_seal(payload: dict[str, Any], seal: str | None) -> bool:
    if not seal or not isinstance(seal, str) or not seal.startswith("hmac-sha256:"):
        return False
    expected = seal_payload(payload)
    return hmac.compare_digest(expected, seal)

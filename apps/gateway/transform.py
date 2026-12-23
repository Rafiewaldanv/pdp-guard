"""Transformasi payload: redact, block, tokenize RAM-only satu request.

Peta token ke nilai asli hanya hidup di memori selama satu request
(tokenize_request_only) untuk detokenisasi response. Tidak ada vault
eksternal pada Fase 1; mode yang membutuhkan vault eksternal ditolak
fail-closed oleh router.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from apps.gateway.inspection.base import Detector
from packages.domain.entities import ENTITY_LABEL
from packages.domain.policy import EntityAction, Policy

# Kunci struktural yang tidak dipindai: bukan konten user.
_SKIP_KEYS = frozenset(
    {
        "model", "role", "type", "object", "id", "finish_reason", "index",
        "created", "system_fingerprint",
    }
)


@dataclass
class TransformResult:
    payload: Any
    entity_counts: Counter[str] = field(default_factory=Counter)
    blocked_entities: Counter[str] = field(default_factory=Counter)
    token_map: dict[str, str] = field(default_factory=dict)


class _Transformer:
    def __init__(self, detector: Detector, policy: Policy, shadow: bool) -> None:
        self.detector = detector
        self.policy = policy
        self.shadow = shadow
        self.counts: Counter[str] = Counter()
        self.blocked: Counter[str] = Counter()
        self.token_map: dict[str, str] = {}
        self._token_by_value: dict[tuple[str, str], str] = {}
        self._counters: Counter[str] = Counter()

    def _placeholder(self, entity_type: str, original: str, tokenize: bool) -> str:
        label = ENTITY_LABEL.get(entity_type, entity_type.removeprefix("CUSTOM_"))
        if entity_type == "SECRET_HIGH_ENT" and not tokenize:
            return "[SECRET_REDACTED]"
        key = (entity_type, original)
        if tokenize and key in self._token_by_value:
            return self._token_by_value[key]
        self._counters[label] += 1
        number = self._counters[label]
        if tokenize:
            token = f"[[PDP:{label}:{number}]]"
            self.token_map[token] = original
            self._token_by_value[key] = token
            return token
        return f"[{label}_{number}]"

    def transform_text(self, text: str, *, response_side: bool = False) -> str:
        findings = self.detector.scan(text)
        if not findings:
            return text
        pieces: list[str] = []
        cursor = 0
        for finding in findings:
            rule = self.policy.rule_for(finding.entity_type)
            if rule is None or not rule.enabled or rule.action is EntityAction.ALLOW:
                continue
            self.counts[finding.entity_type] += 1
            if self.shadow and not response_side:
                continue
            if rule.action is EntityAction.BLOCK_REQUEST and not response_side:
                self.blocked[finding.entity_type] += 1
                continue
            # Sisi response: entitas block tetap diredaksi, bukan diteruskan.
            tokenize = (
                rule.action is EntityAction.TOKENIZE_REQUEST_ONLY
                and not response_side
            )
            pieces.append(text[cursor:finding.start])
            pieces.append(
                self._placeholder(finding.entity_type, finding.text, tokenize)
            )
            cursor = finding.end
        if not pieces:
            return text
        pieces.append(text[cursor:])
        return "".join(pieces)

    def transform_value(self, value: Any, *, response_side: bool = False) -> Any:
        if isinstance(value, str):
            return self.transform_text(value, response_side=response_side)
        if isinstance(value, list):
            return [
                self.transform_value(item, response_side=response_side)
                for item in value
            ]
        if isinstance(value, dict):
            return {
                key: (
                    item
                    if key in _SKIP_KEYS
                    else self.transform_value(item, response_side=response_side)
                )
                for key, item in value.items()
            }
        return value


def transform_request(
    payload: dict[str, Any], detector: Detector, policy: Policy
) -> TransformResult:
    """Pindai dan transformasi seluruh string konten pada request.

    Mencakup semua messages[].role, content parts, tool_calls arguments,
    definisi tools, dan field user. DetectorError diteruskan ke pemanggil
    untuk fail-closed.
    """
    transformer = _Transformer(detector, policy, shadow=policy.mode == "shadow")
    transformed = transformer.transform_value(payload)
    return TransformResult(
        payload=transformed,
        entity_counts=transformer.counts,
        blocked_entities=transformer.blocked,
        token_map=transformer.token_map,
    )


def transform_response(
    payload: dict[str, Any],
    detector: Detector,
    policy: Policy,
    token_map: dict[str, str],
) -> TransformResult:
    """Redaksi temuan pada response, lalu detokenisasi token request ini.

    Urutan penting: pindai dulu (placeholder token tidak cocok pola PII),
    baru kembalikan nilai asli tokenize_request_only ke klien pemilik data.
    """
    transformer = _Transformer(detector, policy, shadow=False)
    transformed = transformer.transform_value(payload, response_side=True)
    if token_map:
        transformed = _detokenize(transformed, token_map)
    return TransformResult(
        payload=transformed,
        entity_counts=transformer.counts,
        blocked_entities=transformer.blocked,
        token_map={},
    )


def _detokenize(value: Any, token_map: dict[str, str]) -> Any:
    if isinstance(value, str):
        result = value
        for token, original in token_map.items():
            if token in result:
                result = result.replace(token, original)
        return result
    if isinstance(value, list):
        return [_detokenize(item, token_map) for item in value]
    if isinstance(value, dict):
        return {key: _detokenize(item, token_map) for key, item in value.items()}
    return value

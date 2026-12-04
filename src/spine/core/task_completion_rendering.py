"""Ordinary title-only rendering for a lifecycle reminder; no due-date interpretation."""

import json
import re
from collections.abc import Mapping
from typing import Any

from spine.core.canonical_json import canonical_json_text
from spine.core.errors import SpineValidationError
from spine.core.hashing import hash_canonical_json
from spine.core.notification_rendering import CANONICAL_JSON_VERSION, MAX_BODY_SCALARS, NotificationRendering, _normalized_text, _utc
from spine.core.task_completion_contracts import RENDER

RENDERING_CONTRACT, RENDERING_PROFILE, INPUT_NORMALIZATION_VERSION = RENDER
_VERSIONS = {
    "rendering_contract": RENDERING_CONTRACT,
    "rendering_profile": RENDERING_PROFILE,
    "input_normalization_version": INPUT_NORMALIZATION_VERSION,
    "canonical_json_version": CANONICAL_JSON_VERSION,
}
_IDENTIFIERS = ("attempt_id", "work_instance_id", "notification_opportunity_id", "notification_intent_id", "item_id")
_SOURCE = {*_IDENTIFIERS, "attempted_at_utc", "eligible_at_utc", "rendered_item_version", "item_type", "anchor_role", "title"}


class LifecycleRendering(NotificationRendering):
    def as_view(self) -> dict[str, Any]:
        return {
            **_VERSIONS,
            "notification_rendering_id": self.notification_rendering_id,
            "rendering_input_hash": self.rendering_input_hash,
            "rendered_content_hash": self.rendered_content_hash,
            "body_text": self.body_text,
            "phrase_kind": self.phrase_kind,
            "source_input": self.source_input,
            "phrase_facts": self.phrase_facts,
        }

    def as_persistence(self) -> dict[str, Any]:
        value = self.as_view()
        return {
            **{k: v for k, v in value.items() if k not in ("source_input", "phrase_facts")},
            **{k: self.source_input[k] for k in (*_IDENTIFIERS, "eligible_at_utc", "attempted_at_utc")},
            "rendered_item_version": self.rendered_item_version,
            "created_at_utc": self.attempted_at_utc,
            "source_input_json": canonical_json_text(self.source_input),
            "phrase_facts_json": canonical_json_text(self.phrase_facts),
        }


def render_lifecycle(source: Mapping[str, Any]) -> LifecycleRendering:
    if (
        not isinstance(source, Mapping)
        or set(source) != _SOURCE
        or (source["item_type"], source["anchor_role"]) != ("task", "task_lifecycle")
    ):
        raise SpineValidationError("notification_rendering_source_unresolved", "invalid lifecycle reminder source")
    if (
        not all(isinstance(source[k], str) and source[k].strip() for k in _IDENTIFIERS)
        or not isinstance(source["rendered_item_version"], str)
        or re.fullmatch(r"[1-9][0-9]*", source["rendered_item_version"]) is None
    ):
        raise SpineValidationError("notification_rendering_source_unresolved", "invalid lifecycle reminder identity")
    normalized = {**source, "title": _normalized_text(source["title"], "title")}
    for key in ("attempted_at_utc", "eligible_at_utc"):
        normalized[key] = _utc(source[key], key)
    body = "Reminder: " + normalized["title"]
    if len(body) > MAX_BODY_SCALARS:
        raise SpineValidationError("notification_rendering_output_too_large", "rendered notification exceeds 1024 Unicode scalar values")
    inputs = {"derivation_version": "spine.notification-rendering-input-hash.v1", **_VERSIONS, "source_input": normalized}
    input_hash = hash_canonical_json(inputs)
    content = {
        "derivation_version": "spine.notification-rendering-content-hash.v1",
        **_VERSIONS,
        "rendering_input_hash": input_hash,
        "phrase_kind": "task_title",
        "phrase_facts": {},
        "body_text": body,
    }
    content_hash = hash_canonical_json(content)
    identity = {
        "derivation_version": "spine.notification-rendering-id.v1",
        **_VERSIONS,
        "attempt_id": normalized["attempt_id"],
        "rendering_input_hash": input_hash,
        "rendered_content_hash": content_hash,
    }
    return LifecycleRendering(
        notification_rendering_id=f"notification_rendering_{hash_canonical_json(identity)}",
        attempt_id=normalized["attempt_id"],
        work_instance_id=normalized["work_instance_id"],
        rendering_input_hash=input_hash,
        rendered_content_hash=content_hash,
        body_text=body,
        phrase_kind="task_title",
        source_input=normalized,
        phrase_facts={},
        input_hash_preimage=inputs,
        content_hash_preimage=content,
        id_preimage=identity,
    )


def decode_lifecycle(value: Mapping[str, Any]) -> LifecycleRendering:
    """Recompute evidence; reject damaged, noncanonical or inconsistent historical rows."""
    try:
        source = value["source_input"] if "source_input" in value else json.loads(value["source_input_json"])
        rendered = render_lifecycle(source)
        persistence, view = rendered.as_persistence(), rendered.as_view()
        # Either one full wire view, one SQL row, or that row with its two
        # canonical JSON columns already decoded by the ledger reader.
        decoded_keys = persistence.keys() - {"source_input_json", "phrase_facts_json"} | {"source_input", "phrase_facts"}
        if value.keys() not in (persistence.keys(), view.keys(), decoded_keys):
            raise ValueError
        expected = persistence | view
        for key in expected.keys() & value.keys():
            if key == "rendered_item_version" and str(value[key]) == rendered.source_input[key]:
                continue
            if value[key] != expected[key]:
                raise ValueError
        return rendered
    except (KeyError, TypeError, ValueError, SpineValidationError) as exc:
        raise SpineValidationError("notification_rendering_persistence_conflict", "invalid immutable lifecycle rendering") from exc

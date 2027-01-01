"""Compiled command-to-runtime-contract authority."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from spine import IMPLEMENTED_CONTRACT_VERSIONS
from spine.core.task_completion_contracts import RENDER as _TITLE_RENDERING
from spine.core.task_completion_contracts import REQUIREMENTS as _TASK_COMPLETION_REQUIREMENTS

COMMAND_RUNTIME_CONTRACT_REGISTRY_ID = "spine.command-runtime-contract-registry.v1"
CANONICAL_JSON_CONTRACT = "spine.canonical-json.v1"


@dataclass(frozen=True)
class CommandContractEntry:
    command: str
    access_mode: Literal["read", "write"]
    required_contract_versions: tuple[str, ...]


_READ_COMMANDS = frozenset(
    {
        "agenda.show",
        "item.list",
        "item.occurrences",
        "item.show",
        "item_archetype.list",
        "item_archetype.show",
        "notification.opportunities",
        "notification_profile.binding.list",
        "notification_profile.list",
        "notification_profile.resolve",
        "notification_profile.show",
        "owner_scope.list",
        "relation.list",
        "schedule.binding.list",
        "schedule.build",
        "schedule.show",
        "subject_timezone.show",
        "subject_timezone.resolve",
        "subject_timezone.display",
        "system.info",
        "notification_rendering_definition.show",
        "notification_rendering_definition.list",
        "notification_rendering_disclosure.show",
        "notification_rendering_disclosure.list",
        "web_access.plan",
        "facet_schema.show",
        "facet_schema.revision.show",
        "facet_schema.list",
        "item_archetype.facet_binding.list",
        "item.facets.show",
        "item.facets.query",
        "people.list",
        "item.people.show",
    }
)

_READ_COMMANDS |= frozenset({"schedule.related_task_rule.list", "schedule.related_task_rule.show"})

RECURRING_TASK_COMMANDS = frozenset({
    "schedule.related_task_rule.create",
    "schedule.related_task_rule.update",
    "schedule.related_task_rule.retire",
    "schedule.related_task_rule.assignment.suppress",
    "schedule.related_task_rule.reconcile",
    "schedule.related_task_rule.list",
    "schedule.related_task_rule.show",
})
RECURRING_TASK_REQUIRED_CONTRACTS = (
    "spine.canonical-json.v1",
    "spine.item-archetypes.v1",
    "spine.ledger-instance.v1",
    "spine.normalized-temporal-binding-revision-hash.v1",
    "spine.notification-opportunities.v1",
    "spine.notification-profile-application.v2",
    "spine.notification-profile-bindings.v1",
    "spine.notification-profiles.v2",
    "spine.notification-rendering-integration.v1",
    "spine.notification-schedule-authoring.v1",
    "spine.notification-schedule.contract.v1",
    "spine.notification-schedule.normalization.v1",
    "spine.ownership-access-state.v1",
    "spine.people-and-responsibility.v1",
    "spine.people-notification-continuity.v1",
    "spine.recurrence-authoring.v1",
    "spine.recurrence.contract.v1",
    "spine.recurrence.normalization.v1",
    "spine.recurring-related-tasks-response.v1",
    "spine.recurring-related-tasks.cursor.v1",
    "spine.recurring-related-tasks.normalization.v1",
    "spine.recurring-related-tasks.v1",
    "spine.relative-temporal-binding-normalization.v1",
    "spine.relative-temporal-binding.v1",
    "spine.schedule-cancel.v1",
    "spine.schedule-create-normalization.v1",
    "spine.schedule-create.v4",
    "spine.schedule-operations-normalization.v1",
    "spine.schedule-primary-location-authoring.v1",
    "spine.schedule-primary-location-normalization.v1",
    "spine.schedule-primary-location-view.v1",
    "spine.schedule-primary-location.v1",
    "spine.schedule-update.v4",
    "spine.temporal-binding-catalog.v1",
)

_BASE_COMMANDS = {
    "subject.upsert",
    "subject_group.upsert",
    "delivery_target.upsert",
    "item.show",
    "item.list",
    "item.archive",
    "event.create",
    "event.update",
    "event.reschedule",
    "event.cancel",
    "task.create",
    "task.update",
    "task.complete",
    "task.cancel",
    "relation.create",
    "relation.list",
}

_ADDITIONAL_REQUIREMENTS: dict[str, tuple[str, ...]] = {command: () for command in _BASE_COMMANDS}


def _requirements(commands: set[str], *versions: str) -> None:
    for command in commands:
        _ADDITIONAL_REQUIREMENTS[command] = versions


_requirements({"web_access.plan", "web_access.apply"}, "spine.trusted-web-provisioning.v1")
_requirements({"web_access.plan", "web_access.apply"}, "spine.trusted-web-provisioning.v2")
_requirements({"web_access.plan", "web_access.apply"}, "spine.trusted-web-provisioning.v2",
              "spine.trusted-web-provisioning.v3", "spine.ownership-access-state.v1")
_requirements({"facet_schema.create", "facet_schema.publish", "facet_schema.retire", "facet_schema.show"}, "spine.facet-schemas.v1")
_requirements({"facet_schema.list"}, "spine.facet-schemas.v1", "spine.facet-cursor.v1")
_requirements({"facet_schema.revision.show"}, "spine.facet-schema-revision-readback.v1", "spine.facet-schemas.v1")
_requirements({"item_archetype.facet_binding.set", "item_archetype.facet_binding.remove"}, "spine.archetype-facet-bindings.v1")
_requirements({"item_archetype.facet_binding.list"}, "spine.archetype-facet-bindings.v1", "spine.facet-cursor.v1")
_requirements({"item.facets.update"}, "spine.item-facets.v1", "spine.facet-notification-continuity.v1")
_requirements({"item.facets.show"}, "spine.item-facets.v1")
_requirements({"item.facets.query"}, "spine.item-facet-query.v1", "spine.facet-cursor.v1")
_requirements({"system.info"}, "spine.system-info.v3", "spine.ledger-instance.v1", "spine.tickerd-compatibility.v1")
_requirements(
    {"owner_scope.list"},
    "spine.owner-scope-discovery.v2",
    "spine.owner-scope-list-response.v2",
    "spine.owner-scope-list-cursor.v2",
)
_requirements({"item.occurrences"}, "spine.recurrence.contract.v1", "spine.item-occurrences.recurrence.v1")
_requirements(
    {"recurrence.instance.add", "recurrence.instance.remove", "recurrence.instance.override", "recurrence.series.edit"},
    "spine.recurrence-authoring.v1",
    "spine.recurrence.contract.v1",
    "spine.recurrence.normalization.v1",
)
_requirements(
    {"occurrence_provenance.regenerate"},
    "spine.recurrence.contract.v1",
    "spine.recurrence.normalization.v1",
)
_requirements(
    {"reminder.create", "reminder.edit", "reminder.disable"},
    "spine.notification-schedule-authoring.v1",
    "spine.notification-schedule.contract.v1",
    "spine.notification-schedule.normalization.v1",
)
_requirements(
    {"notification.opportunities", "notification_work.materialize"},
    "spine.notification-schedule-authoring.v1",
    "spine.notification-schedule.contract.v1",
    "spine.notification-schedule.normalization.v1",
    "spine.notification-opportunities.v1",
)
_requirements(
    {"schedule.build"},
    "spine.schedule-create.v2",
    "spine.schedule-create-normalization.v1",
    "spine.schedule-countdown-builder.v1",
    "spine.schedule-countdown-builder-response.v1",
    "spine.notification-schedule.contract.v1",
)
_requirements(
    {"schedule.create"},
    "spine.schedule-create.v2",
    "spine.schedule-create-normalization.v1",
    "spine.schedule-create-response.v2",
    "spine.schedule-create-receipt.v2",
    "spine.recurrence-authoring.v1",
    "spine.recurrence.contract.v1",
    "spine.recurrence.normalization.v1",
    "spine.notification-schedule-authoring.v1",
    "spine.notification-schedule.contract.v1",
    "spine.notification-schedule.normalization.v1",
    "spine.notification-opportunities.v1",
    "spine.schedule-primary-location.v1",
    "spine.schedule-primary-location-authoring.v1",
    "spine.schedule-primary-location-view.v1",
    "spine.schedule-primary-location-normalization.v1",
    "spine.item-archetypes.v1",
    "spine.notification-profiles.v1",
    "spine.notification-profile-bindings.v1",
    "spine.notification-profile-application.v1",
)
_requirements(
    {"schedule.show"},
    "spine.schedule-show.v1",
    "spine.schedule-compact.v1",
    "spine.schedule-primary-location.v1",
    "spine.schedule-primary-location-view.v1",
    "spine.relative-temporal-binding.v1",
    "spine.notification-rendering.v1",
    "spine.notification-rendering.concise-en-ca.v1",
    "spine.notification-rendering-input.v1",
)
_requirements(
    {"agenda.show"},
    "spine.schedule-operations-normalization.v1",
    "spine.schedule-agenda.v1",
    "spine.schedule-agenda-response.v1",
    "spine.schedule-primary-location.v1",
    "spine.schedule-primary-location-view.v1",
    "spine.relative-temporal-binding.v1",
)
_requirements(
    {"schedule.update"},
    "spine.schedule-operations-normalization.v1",
    "spine.schedule-update.v2",
    "spine.schedule-update-response.v2",
    "spine.schedule-update-receipt.v2",
    "spine.recurrence-authoring.v1",
    "spine.recurrence.contract.v1",
    "spine.recurrence.normalization.v1",
    "spine.notification-schedule-authoring.v1",
    "spine.notification-schedule.contract.v1",
    "spine.notification-schedule.normalization.v1",
    "spine.notification-opportunities.v1",
    "spine.schedule-primary-location.v1",
    "spine.schedule-primary-location-authoring.v1",
    "spine.schedule-primary-location-view.v1",
    "spine.schedule-primary-location-normalization.v1",
    "spine.relative-temporal-binding.v1",
    "spine.item-archetypes.v1",
    "spine.notification-profiles.v1",
    "spine.notification-profile-bindings.v1",
    "spine.notification-profile-application.v1",
)
_requirements(
    {"schedule.cancel"},
    "spine.schedule-operations-normalization.v1",
    "spine.schedule-cancel.v1",
    "spine.schedule-cancel-response.v1",
    "spine.schedule-cancel-receipt.v1",
    "spine.notification-schedule.contract.v1",
    "spine.relative-temporal-binding.v1",
)
_requirements(
    {"schedule.related_task.create"},
    "spine.relative-temporal-binding.v1",
    "spine.relative-temporal-binding-normalization.v1",
    "spine.normalized-temporal-binding-revision-hash.v1",
    "spine.temporal-binding-catalog.v1",
    "spine.schedule-related-task-create.v1",
    "spine.schedule-related-task-create-response.v1",
    "spine.schedule-related-task-create-receipt.v1",
    "spine.notification-schedule-authoring.v1",
    "spine.notification-schedule.contract.v1",
    "spine.notification-schedule.normalization.v1",
    "spine.notification-opportunities.v1",
)
_requirements(
    {"schedule.binding.list"},
    "spine.relative-temporal-binding.v1",
    "spine.temporal-binding-catalog.v1",
    "spine.schedule-binding-list.v1",
    "spine.schedule-binding-list-response.v1",
    "spine.schedule-binding-list-cursor.v1",
)
_requirements(
    {"schedule.binding.reconcile"},
    "spine.relative-temporal-binding.v1",
    "spine.relative-temporal-binding-normalization.v1",
    "spine.normalized-temporal-binding-revision-hash.v1",
    "spine.temporal-binding-catalog.v1",
    "spine.schedule-binding-reconcile.v1",
    "spine.schedule-binding-reconcile-response.v1",
    "spine.schedule-binding-reconcile-receipt.v1",
)
_requirements(
    {
        "item_archetype.create",
        "item_archetype.revise",
        "item_archetype.retire",
        "item_archetype.show",
        "item_archetype.list",
    },
    "spine.item-archetypes.v1",
    "spine.notification-profile-readback.v1",
    "spine.notification-profile-catalog-cursor.v1",
)
_requirements(
    {
        "notification_profile.create",
        "notification_profile.revise",
        "notification_profile.retire",
        "notification_profile.show",
        "notification_profile.list",
    },
    "spine.notification-profiles.v1",
    "spine.notification-profile-readback.v1",
    "spine.notification-profile-catalog-cursor.v1",
)
_requirements(
    {"notification_profile.metadata.update"},
    "spine.notification-profiles.v1",
    "spine.notification-profile-metadata-update.v1",
    "spine.notification-profile-readback.v1",
    "spine.notification-profile-catalog-cursor.v1",
)
_requirements(
    {
        "notification_profile.binding.set",
        "notification_profile.binding.remove",
        "notification_profile.binding.list",
        "notification_profile.resolve",
    },
    "spine.item-archetypes.v1",
    "spine.notification-profiles.v1",
    "spine.notification-profile-bindings.v1",
    "spine.notification-profile-readback.v1",
    "spine.notification-profile-catalog-cursor.v1",
)


_requirements(
    {
        "notification_rendering_definition.create",
        "notification_rendering_definition.publish",
        "notification_rendering_definition.retire",
        "notification_rendering_definition.show",
    },
    "spine.notification-rendering-definitions.v1",
)
_requirements(
    {"notification_rendering_definition.list"}, "spine.notification-rendering-definitions.v1", "spine.notification-rendering-cursor.v1"
)
_requirements(
    {"notification_rendering_disclosure.provision", "notification_rendering_disclosure.revoke", "notification_rendering_disclosure.show"},
    "spine.notification-rendering-disclosures.v1",
    "spine.notification-rendering-disclosures.v2",
)
_requirements(
    {"notification_rendering_disclosure.list"}, "spine.notification-rendering-disclosures.v1",
    "spine.notification-rendering-disclosures.v2", "spine.notification-rendering-cursor.v1"
)
_SUCCESSOR_REQUIREMENTS = {
    "schedule.create": (
        "spine.schedule-create.v3",
        "spine.schedule-create-response.v3",
        "spine.schedule-create-receipt.v3",
        "spine.notification-profile-application.v2",
    ),
    "schedule.update": (
        "spine.schedule-update.v3",
        "spine.schedule-update-response.v3",
        "spine.schedule-update-receipt.v3",
        "spine.notification-profile-application.v2",
    ),
    "schedule.show": ("spine.schedule-show.v2", "spine.notification-profile-readback.v2", "spine.notification-rendering.v2"),
    **{
        c: ("spine.notification-profiles.v2",)
        for c in ("notification_profile.create", "notification_profile.revise", "notification_profile.show", "notification_profile.list")
    },
    **{c: ("spine.notification-schedule-authoring.v2",) for c in ("reminder.create", "reminder.edit")},
}
for _command, _versions in _SUCCESSOR_REQUIREMENTS.items():
    _ADDITIONAL_REQUIREMENTS[_command] += _versions
for _command in _ADDITIONAL_REQUIREMENTS:
    _ADDITIONAL_REQUIREMENTS[_command] += ("spine.notification-rendering-integration.v1",)

# Additive local successors. Frozen web families continue to use their original
# exact prerequisites rather than inheriting these separately reviewed pins.
_PEOPLE_SUCCESSOR_REQUIREMENTS = {
    "schedule.create": ("spine.people-and-responsibility.v1", "spine.schedule-create.v4",
                        "spine.schedule-create-response.v4", "spine.schedule-create-receipt.v4"),
    "schedule.update": ("spine.people-and-responsibility.v1", "spine.people-notification-continuity.v1",
                        "spine.schedule-update.v4", "spine.schedule-update-response.v4", "spine.schedule-update-receipt.v4"),
}
for _command, _versions in _PEOPLE_SUCCESSOR_REQUIREMENTS.items():
    _ADDITIONAL_REQUIREMENTS[_command] += _versions
for _command, _versions in _TASK_COMPLETION_REQUIREMENTS.items():
    _ADDITIONAL_REQUIREMENTS[_command] += _versions
_requirements({"people.list"}, "spine.people-and-responsibility.v1", "spine.people-cursor.v1")
_requirements({"item.people.show"}, "spine.people-and-responsibility.v1")
_requirements({"item.people.update"}, "spine.people-and-responsibility.v1", "spine.item-people-receipt.v1",
              "spine.people-notification-continuity.v1", "spine.facet-notification-continuity.v1",
              "spine.notification-rendering-integration.v1")


_requirements(set(RECURRING_TASK_COMMANDS), *RECURRING_TASK_REQUIRED_CONTRACTS)

# Local v6 and v4 extend existing entries without changing the prerequisites
# published by the predecessor web registries. A required key *contract* does
# not require an installed key for requests that use no cursor or guard.
_TIMEZONES = "spine.subject-timezones.v1"
_TIMEZONE_ACCESS = "spine.subject-timezone-access.v1"
_TIMEZONE_KEYS = "spine.subject-timezone-keys.v1"
_TIMEZONE_PROVIDER = "spine.timezone-compatibility.v1"
_TIMEZONE_PROVISIONING = (_TIMEZONES, _TIMEZONE_ACCESS, "spine.trusted-web-provisioning.v4")
SUBJECT_TIMEZONE_SUCCESSOR_REQUIREMENTS = MappingProxyType({
    "schedule.create": (
        _TIMEZONES,
        _TIMEZONE_ACCESS,
        _TIMEZONE_KEYS,
        _TIMEZONE_PROVIDER,
        "spine.ledger-instance.v1",
        "spine.ownership-access-state.v1",
        "spine.subject-timezone-resolution-evidence.v1",
        "spine.schedule-create.v6",
        "spine.schedule-create-response.v6",
        "spine.schedule-create-receipt.v6",
    ),
    "web_access.plan": _TIMEZONE_PROVISIONING,
    "web_access.apply": _TIMEZONE_PROVISIONING,
})
for _command, _versions in SUBJECT_TIMEZONE_SUCCESSOR_REQUIREMENTS.items():
    _ADDITIONAL_REQUIREMENTS[_command] += _versions

SUBJECT_TIMEZONE_COMMANDS = frozenset({
    "subject_timezone.update", "subject_timezone.show", "subject_timezone.resolve", "subject_timezone.display",
})
_requirements({"subject_timezone.update"}, _TIMEZONES, _TIMEZONE_ACCESS, _TIMEZONE_PROVIDER)
_requirements({"subject_timezone.show"}, _TIMEZONES, _TIMEZONE_ACCESS, _TIMEZONE_KEYS, "spine.ledger-instance.v1")
_requirements({"subject_timezone.display"}, _TIMEZONES, _TIMEZONE_ACCESS, _TIMEZONE_PROVIDER, "spine.ownership-access-state.v1")
_requirements({"subject_timezone.resolve"}, *_ADDITIONAL_REQUIREMENTS["schedule.create"])


_OWNED_CREATE = (
    "spine.schedule-owner-resolve.v1",
    "spine.owned-schedule-create.v1",
    "spine.owned-schedule-create-response.v1",
    "spine.owned-schedule-create-receipt.v1",
    "spine.schedule-owner-access.v1",
)
OWNED_SCHEDULE_REQUIREMENTS = MappingProxyType({
    "schedule.create": _OWNED_CREATE,
    "subject_timezone.resolve": _OWNED_CREATE,
    "schedule.show": ("spine.owned-schedule-show.v1",),
})
for _command, _versions in OWNED_SCHEDULE_REQUIREMENTS.items():
    _ADDITIONAL_REQUIREMENTS[_command] += _versions


def timezone_request(command: str, request: Mapping[str, object]) -> bool:
    """Select only the local successors without loading their runtime for predecessor lanes."""
    selector = request.get("contract_version")
    return (
        command in SUBJECT_TIMEZONE_COMMANDS
        or command == "schedule.create" and selector == "spine.schedule-create.v6"
        or command in {"web_access.plan", "web_access.apply"} and selector == "spine.trusted-web-provisioning.v4"
    )


def _entry(command: str, additional: tuple[str, ...]) -> CommandContractEntry:
    return CommandContractEntry(
        command=command,
        access_mode="read" if command in _READ_COMMANDS else "write",
        required_contract_versions=tuple(sorted({CANONICAL_JSON_CONTRACT, *additional})),
    )


def frozen_web_required_contract_versions(command: str) -> tuple[str, ...]:
    """Preserve exact HTTP-family pins while admitting the larger local runtime.

    Only this release's explicitly local additions are subtracted. A changed
    prerequisite outside that closed set still invalidates the frozen registry.
    """
    local = {*OWNED_SCHEDULE_REQUIREMENTS.get(command, ()), "spine.notification-rendering-integration.v1",
             *_SUCCESSOR_REQUIREMENTS.get(command, ()),
             *_PEOPLE_SUCCESSOR_REQUIREMENTS.get(command, ()), *_TASK_COMPLETION_REQUIREMENTS.get(command, ()),
             *SUBJECT_TIMEZONE_SUCCESSOR_REQUIREMENTS.get(command, ())}
    return tuple(v for v in COMMAND_RUNTIME_CONTRACT_REGISTRY[command].required_contract_versions if v not in local)


COMMAND_RUNTIME_CONTRACT_REGISTRY: Mapping[str, CommandContractEntry] = MappingProxyType(
    {command: _entry(command, additional) for command, additional in sorted(_ADDITIONAL_REQUIREMENTS.items())}
)
MVP_COMMANDS = frozenset(COMMAND_RUNTIME_CONTRACT_REGISTRY)
WRITE_COMMANDS = frozenset(command for command, entry in COMMAND_RUNTIME_CONTRACT_REGISTRY.items() if entry.access_mode == "write")

WORKER_COMMANDS = (
    "schedule.related_task_rule.reconcile",
    "notification_work.materialize",
    "occurrence_provenance.regenerate",
    "schedule.binding.reconcile",
)
WORKER_REQUIRED_CONTRACT_VERSIONS = tuple(
    sorted(
        {version for command in WORKER_COMMANDS for version in COMMAND_RUNTIME_CONTRACT_REGISTRY[command].required_contract_versions}
        | {
            *_TITLE_RENDERING,
            "spine.notification-rendering.v1",
            "spine.notification-rendering.concise-en-ca.v1",
            "spine.notification-rendering-input.v1",
            "spine.notification-rendering-disclosures.v2",
            "spine.tickerd-compatibility.v1",
        }
    )
)


def missing_runtime_contract_versions(
    command: str,
    implemented_versions: frozenset[str] | None = None,
) -> tuple[str, ...]:
    versions = IMPLEMENTED_CONTRACT_VERSIONS if implemented_versions is None else implemented_versions
    return tuple(version for version in COMMAND_RUNTIME_CONTRACT_REGISTRY[command].required_contract_versions if version not in versions)


def missing_worker_runtime_contract_versions(
    implemented_versions: frozenset[str] | None = None,
) -> tuple[str, ...]:
    versions = IMPLEMENTED_CONTRACT_VERSIONS if implemented_versions is None else implemented_versions
    return tuple(version for version in WORKER_REQUIRED_CONTRACT_VERSIONS if version not in versions)

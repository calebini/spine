"""Exact trusted-local selectors and prerequisites. No additional command names."""

AUTHORING = "spine.notification-schedule-authoring.v3"
CONTRACT = "spine.notification-schedule.contract.v2"
NORMALIZATION = "spine.notification-schedule.normalization.v2"
FAMILY = "spine.task-completion-reminders.v1"
TITLE_RENDERING = "spine.notification-rendering.task-lifecycle.v1"
RENDER = (TITLE_RENDERING, "spine.notification-rendering.title-only.v1", "spine.notification-rendering.task-lifecycle-input.v1")
_DIRECT = (AUTHORING, "spine.notification-schedule-authoring-response.v3")
_CONTRACTS = {
    "reminder.create": _DIRECT,
    "reminder.edit": _DIRECT,
    "reminder.disable": _DIRECT,
    "notification.opportunities": ("spine.notification-opportunities.v2",),
    "notification_work.materialize": ("spine.notification-work-materialize.v2", "spine.notification-opportunities.v2"),
    "schedule.create": ("spine.schedule-create.v5", "spine.schedule-create-response.v5", "spine.schedule-create-receipt.v5",
                        "spine.notification-work-materialize.v2", "spine.notification-opportunities.v2"),
    "schedule.update": ("spine.schedule-update.v5", "spine.schedule-update-response.v5", "spine.schedule-update-receipt.v5",
                        "spine.notification-work-materialize.v2", "spine.notification-opportunities.v2"),
    "schedule.show": ("spine.schedule-show.v3", *RENDER),
}
SELECTORS = {name: versions[0] for name, versions in _CONTRACTS.items()}
REQUIREMENTS = {name: (FAMILY, CONTRACT, NORMALIZATION, *versions) for name, versions in _CONTRACTS.items()}
VERSIONS = frozenset(v for versions in REQUIREMENTS.values() for v in versions)

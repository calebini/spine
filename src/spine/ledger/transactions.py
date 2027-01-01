"""An outer command transaction that absorbs existing helper context managers."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from types import TracebackType
from typing import Any, Literal

from spine.core.errors import SpineValidationError
from spine.ledger.mutation_state import OwnershipMutationState, TransactionMutationState

REGISTERED_VERSION_PRODUCERS = frozenset({"item_create", "item_version_from_draft"})


class LedgerConnection(sqlite3.Connection):
    """Normal SQLite behavior locally; an explicit service scope owns commit."""

    _command_transaction: bool = False
    _command_write: bool = False
    _lifecycle_renderings_enabled: bool = False

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._mutation_state = TransactionMutationState()

    @property
    def mutation_state(self) -> TransactionMutationState:
        """The one state owner; callers cannot replace it across checkpoints."""
        return self._mutation_state

    def enable_recurring_tasks(self) -> None:
        """Internal candidate only: validate touched new-family rows at commit."""
        if getattr(self, "_recurring_tasks_enabled", False):
            return
        from spine.ledger.recurring_tasks import TABLE_KEYS

        self._recurring_tasks_enabled = True
        self.create_function("spine_touch_recurring_task", 3, self._touch_recurring_task)
        for table, keys in TABLE_KEYS.items():
            for operation in ("INSERT", "UPDATE", "DELETE"):
                record = "OLD" if operation == "DELETE" else "NEW"
                second = f"{record}.{keys[1]}" if len(keys) == 2 else "NULL"
                self.execute(f"""CREATE TEMP TRIGGER spine_rrt_{table}_{operation} AFTER {operation} ON main.{table}
                    BEGIN SELECT spine_touch_recurring_task('{table}',{record}.{keys[0]},{second}); END""")

    def _touch_recurring_task(self, table: str, first: str, second: str | None) -> int:
        self.mutation_state.recurring.rows.add((table, str(first), None if second is None else str(second)))
        return 0

    def enable_calendar_index(self) -> None:
        """Track canonical item/owner/relation mutations for derived calendar postings."""
        if getattr(self, "_calendar_index_enabled", False):
            return
        self._calendar_index_enabled = True
        self.create_function("spine_touch_calendar_item", 1, self._touch_calendar_item)
        self.create_function("spine_touch_calendar_owner", 1, self._touch_calendar_owner)
        self.create_function("spine_touch_calendar_relation", 1, self._touch_calendar_relation)
        for table, column in (
            ("coordination_items", "item_id"),
            ("event_details", "item_id"),
            ("task_details", "item_id"),
            ("recurrence_sets", "source_item_id"),
            ("relative_temporal_bindings", "target_item_id"),
        ):
            for operation in ("INSERT", "UPDATE", "DELETE"):
                record = "OLD" if operation == "DELETE" else "NEW"
                self.execute(
                    f"CREATE TEMP TRIGGER IF NOT EXISTS spine_cal_{table}_{operation} AFTER {operation} ON main.{table} "
                    f"BEGIN SELECT spine_touch_calendar_item({record}.{column}); END"
                )
        for operation in ("INSERT", "UPDATE", "DELETE"):
            record = "OLD" if operation == "DELETE" else "NEW"
            self.execute(
                f"CREATE TEMP TRIGGER IF NOT EXISTS spine_cal_owner_{operation} AFTER {operation} ON main.item_access_owners "
                f"BEGIN SELECT spine_touch_calendar_owner({record}.item_id); END"
            )
            self.execute(
                f"CREATE TEMP TRIGGER IF NOT EXISTS spine_cal_relation_{operation} AFTER {operation} ON main.coordination_item_relations "
                f"BEGIN SELECT spine_touch_calendar_relation({record}.relation_id); END"
            )
        self.execute(
            """CREATE TEMP TRIGGER IF NOT EXISTS spine_cal_anchor_UPDATE AFTER UPDATE ON main.temporal_anchors
               BEGIN
                 SELECT spine_touch_calendar_item(item_id) FROM event_details
                   WHERE start_anchor_id = NEW.anchor_id OR end_anchor_id = NEW.anchor_id;
                 SELECT spine_touch_calendar_item(item_id) FROM task_details
                   WHERE due_anchor_id = NEW.anchor_id OR defer_until_anchor_id = NEW.anchor_id;
               END"""
        )

    def _touch_calendar_item(self, item_id: str | None) -> int:
        if item_id:
            self.mutation_state.calendar.items.add(str(item_id))
        return 0

    def _touch_calendar_owner(self, item_id: str | None) -> int:
        if item_id:
            self.mutation_state.calendar.owner_items.add(str(item_id))
        return 0

    def _touch_calendar_relation(self, relation_id: str | None) -> int:
        if relation_id:
            self.mutation_state.calendar.relations.add(str(relation_id))
        return 0

    def enable_renderings(self) -> None:
        """Candidate storage tracking, armed only when explicitly installed."""
        if getattr(self, "_renderings_enabled", False):
            return
        self.enable_facets()
        self._renderings_enabled = True
        self.create_function("spine_touch_policy", 2, self._touch_policy)
        self.create_function("spine_touch_rendering", 2, self._touch_rendering)
        self.create_function("spine_touch_rendering_profile", 1, self._touch_rendering_profile)
        self.create_function("spine_touch_rendering_attempt", 1, self._touch_rendering_attempt)
        self.execute("""CREATE TEMP TRIGGER spine_rendering_attempt_insert AFTER INSERT ON main.notification_renderings
            BEGIN SELECT spine_touch_rendering_attempt(NEW.attempt_id); END""")
        self.execute("""CREATE TEMP TRIGGER spine_rendering_profile_insert AFTER INSERT ON main.notification_profile_revisions
            BEGIN SELECT spine_touch_rendering_profile(NEW.notification_profile_revision_id); END""")
        self.execute("""CREATE TEMP TRIGGER spine_rendering_profile_marker AFTER INSERT ON main.notification_profile_rendering_revisions
            BEGIN SELECT spine_touch_rendering_profile(NEW.notification_profile_revision_id); END""")
        self.execute("""CREATE TEMP TRIGGER spine_rendering_profile_template AFTER INSERT ON main.notification_profile_template_renderings
            BEGIN SELECT spine_touch_rendering_profile(notification_profile_revision_id)
              FROM notification_profile_templates WHERE notification_profile_template_id=NEW.notification_profile_template_id; END""")
        for operation in ("INSERT", "UPDATE", "DELETE"):
            record = "OLD" if operation == "DELETE" else "NEW"
            self.execute(f"""CREATE TEMP TRIGGER spine_rendering_policy_{operation} AFTER {operation} ON main.notification_policies
                BEGIN SELECT spine_touch_policy({record}.item_id,{record}.version); END""")
        for table, kind, column, operations in (
            ("notification_rendering_definitions", "root", "notification_rendering_definition_id", ("INSERT", "UPDATE")),
            ("notification_rendering_definition_revisions", "revision", "notification_rendering_definition_revision_id", ("INSERT",)),
        ):
            for operation in operations:
                self.execute(f"""CREATE TEMP TRIGGER spine_rendering_{table}_{operation} AFTER {operation} ON main.{table}
                    BEGIN SELECT spine_touch_rendering('{kind}',NEW.{column}); END""")
        self.arm_rendering_disclosure_tracking()
        if self.execute("SELECT 1 FROM sqlite_schema WHERE name='task_completion_renderings' AND type='table'").fetchone():
            self.arm_task_completion_rendering_tracking()
            self._lifecycle_renderings_enabled = True

    def arm_task_completion_rendering_tracking(self) -> None:
        # Also touch the attempt itself: a commit without its rendering must
        # fail, even if an internal caller neglected to insert the evidence.
        self.execute("""CREATE TEMP TRIGGER IF NOT EXISTS spine_track_lifecycle_attempt AFTER INSERT ON main.side_effect_attempts
            WHEN EXISTS (SELECT 1 FROM work_instances WHERE work_instance_id=NEW.work_instance_id AND work_origin_policy_id IS NOT NULL)
            BEGIN SELECT spine_touch_rendering_attempt(NEW.attempt_id); END""")
        self.execute("""CREATE TEMP TRIGGER IF NOT EXISTS spine_track_lifecycle_rendering AFTER INSERT ON main.task_completion_renderings
            BEGIN SELECT spine_touch_rendering_attempt(NEW.attempt_id); END""")

    def arm_rendering_disclosure_tracking(self) -> None:
        """Restore connection-local guards after an offline table rebuild."""
        for operation in ("INSERT", "UPDATE"):
            self.execute(f"""CREATE TEMP TRIGGER IF NOT EXISTS spine_rendering_notification_rendering_disclosures_{operation}
                AFTER {operation} ON main.notification_rendering_disclosures
                BEGIN SELECT spine_touch_rendering('disclosure',NEW.disclosure_authorization_id); END""")

    def _touch_policy(self, item_id: str, version: int) -> int:
        self.mutation_state.renderings.versions.add((item_id, version))
        return 0

    def _touch_rendering(self, kind: str, identity: str) -> int:
        self.mutation_state.renderings.catalog.add((kind, identity))
        return 0

    def _touch_rendering_profile(self, identity: str) -> int:
        self.mutation_state.renderings.profiles.add(identity)
        return 0

    def _touch_rendering_attempt(self, identity: str) -> int:
        self.mutation_state.renderings.attempts.add(identity)
        return 0

    def enable_facets(self) -> None:
        """Install connection-local write tracking; no persistent runtime tables."""
        if getattr(self, "_facets_enabled", False):
            return
        self._facets_enabled = True
        self._facet_producer: str | None = None
        self._allow_commit = False
        self.create_function("spine_track_version", 2, self._track_version)
        self.create_function("spine_track_facet", 2, self._track_facet)
        self.create_function("spine_touch_snapshot", 2, self._touch_snapshot)
        self.execute("""CREATE TEMP TRIGGER spine_track_version_insert AFTER INSERT ON main.coordination_item_versions
                        BEGIN SELECT spine_track_version(NEW.item_id, NEW.version); END""")
        for table, kind, column in (
            ("facet_schemas", "root", "facet_schema_id"),
            ("facet_schema_revisions", "root", "facet_schema_id"),
            ("archetype_facet_bindings", "binding", "facet_binding_id"),
            ("item_facet_current_values", "item", "item_id"),
            ("item_archetype_assignments", "item", "item_id"),
        ):
            for operation in ("INSERT", "UPDATE", "DELETE"):
                record = "OLD" if operation == "DELETE" else "NEW"
                self.execute(f"""CREATE TEMP TRIGGER spine_track_{table}_{operation} AFTER {operation} ON main.{table}
                    BEGIN SELECT spine_track_facet('{kind}', {record}.{column}); END""")
        self.set_authorizer(self._authorize_commit)
        for table in ("item_facet_snapshots", "item_facet_entries", "item_facet_references"):
            self.execute(f"""CREATE TEMP TRIGGER spine_touch_{table} AFTER INSERT ON main.{table}
                BEGIN SELECT spine_touch_snapshot(NEW.item_id,NEW.item_version); END""")
        self.execute("""CREATE TEMP TRIGGER spine_touch_fields AFTER INSERT ON main.facet_schema_fields
            BEGIN SELECT spine_track_facet('definition',NEW.facet_schema_revision_id);
            SELECT spine_track_facet('root',facet_schema_id) FROM facet_schema_revisions
            WHERE facet_schema_revision_id=NEW.facet_schema_revision_id; END""")
        self.execute("""CREATE TEMP TRIGGER spine_touch_shell AFTER UPDATE OF current_version ON main.coordination_items
            BEGIN SELECT spine_track_facet('item',NEW.item_id); END""")

    def _authorize_commit(self, action: int, first: str | None, second: str | None, database: str | None, trigger: str | None) -> int:
        if action == sqlite3.SQLITE_TRANSACTION and first == "COMMIT" and not self._allow_commit:
            return sqlite3.SQLITE_DENY
        # Releasing an outermost savepoint is an implicit commit. Savepoints are
        # therefore allowed only inside the transaction whose finalizer owns commit.
        if action == sqlite3.SQLITE_SAVEPOINT and not self._command_transaction:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def _track_version(self, item_id: str, version: int) -> int:
        if self._facet_producer is None:
            raise SpineValidationError("environment_failure:facets", "unregistered item version allocation")
        self.mutation_state.facets.versions.add((item_id, version))
        self.mutation_state.facets.allocations.add((item_id, version))
        self.mutation_state.facets.items.add(item_id)
        return 0

    def _touch_snapshot(self, item_id: str, version: int) -> int:
        self.mutation_state.facets.versions.add((item_id, version))
        self.mutation_state.facets.items.add(item_id)
        return 0

    def _track_facet(self, kind: str, identity: str) -> int:
        facets = self.mutation_state.facets
        {"root": facets.roots, "item": facets.items, "binding": facets.bindings, "definition": facets.definitions}[kind].add(identity)
        return 0

    @contextmanager
    def version_allocation(self, producer: str) -> Iterator[None]:
        if producer not in REGISTERED_VERSION_PRODUCERS or self._facet_producer is not None:
            raise SpineValidationError("environment_failure:facets", "unregistered or nested item version allocation")
        self._facet_producer = producer
        try:
            yield
        finally:
            self._facet_producer = None

    def _finalize_pending(self) -> None:
        """Validate touched state without granting commit (also used by previews)."""
        self.mutation_state.finalize(self)

    def _commit_checked(self) -> None:
        try:
            self._finalize_pending()
            if getattr(self, "_facets_enabled", False):
                self._allow_commit = True
                self.set_authorizer(self._authorize_commit)
            super().commit()
        except BaseException:
            super().rollback()
            raise
        finally:
            if getattr(self, "_facets_enabled", False):
                self._allow_commit = False
                self.set_authorizer(self._authorize_commit)
            self.mutation_state.reset()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> Literal[False]:
        if self._command_transaction:
            return False
        if (getattr(self, "_facets_enabled", False) or self.mutation_state.propagation.bindings
                or self.mutation_state.propagation.owners or self.mutation_state.propagation.relations
                or self.mutation_state.propagation.recurrences or self.mutation_state.propagation.items
                or self.mutation_state.propagation.policies or self.mutation_state.calendar.has_pending()):
            if exc_type is not None:
                self.rollback()
            else:
                self._commit_checked()
            return False
        try:
            return super().__exit__(exc_type, exc, traceback)
        finally:
            self.mutation_state.reset()

    def commit(self) -> None:
        if self._command_transaction:
            raise RuntimeError("only the outer command transaction may commit")
        self._commit_checked()

    def rollback(self) -> None:
        if self._command_transaction:
            raise RuntimeError("only the outer command transaction may roll back")
        super().rollback()
        self.mutation_state.reset()

    def executescript(self, sql_script: str, /) -> sqlite3.Cursor:
        if self._command_transaction or (getattr(self, "_facets_enabled", False) and self.in_transaction):
            raise RuntimeError("scripts are forbidden inside command transactions")
        return super().executescript(sql_script)

    @contextmanager
    def command_unit(self, *, nested: bool = False) -> Iterator[None]:
        """Rollback one trial unit without losing the owning command's trackers.

        This savepoint cannot commit independently. Python finalizer state must
        roll back with SQLite because TEMP trigger callbacks are not transactional.
        Nesting remains opt-in for the internal page's retained whole-unit stack;
        each scope must close in LIFO order before its owning command can finish.
        """
        depth = getattr(self, "_command_unit_depth", 0)
        if not self._command_transaction or not self.in_transaction or (depth and not nested):
            raise RuntimeError("unit savepoint requires an owning command and cannot nest")
        snapshot = self.mutation_state.checkpoint()
        name = f"spine_command_unit_{depth}"
        self.execute(f"SAVEPOINT {name}")
        self._command_unit_depth = depth + 1
        self._command_unit_active = True
        try:
            yield
            self.execute(f"RELEASE SAVEPOINT {name}")
        except BaseException:
            # SQLITE_INTERRUPT can already have rolled back the entire SQLite
            # transaction. Preserve that original error, not a missing-savepoint
            # error from an attempted second rollback.
            if self.in_transaction:
                self.execute(f"ROLLBACK TO SAVEPOINT {name}")
                self.execute(f"RELEASE SAVEPOINT {name}")
                self.mutation_state.restore(snapshot)
            else:
                self.mutation_state.reset()
            raise
        finally:
            self._command_unit_depth = depth
            self._command_unit_active = bool(depth)

    @contextmanager
    def atomic_command(self, *, write: bool = True) -> Iterator[None]:
        if self.in_transaction or self._command_transaction:
            raise RuntimeError("command transaction requires an idle connection")
        self.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        self._command_transaction = True
        self._command_write = write
        self.mutation_state.ownership.restore(OwnershipMutationState())
        try:
            yield
            # A deferred foreign key failure here also rolls the whole command back.
            self._commit_checked()
        except BaseException:
            super().rollback()
            self.mutation_state.reset()
            raise
        finally:
            self._command_transaction = False
            self._command_write = False
            self.mutation_state.ownership.restore(OwnershipMutationState())

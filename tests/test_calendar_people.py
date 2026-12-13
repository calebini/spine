"""Private CAL3: a complete managed-role set and authorization of labels are independent."""

from types import SimpleNamespace

from spine.commands import handle
from spine.services.people_directory import PeopleDirectory
from spine.web.calendar_people import _CalendarDirectory
from tests.test_application_calendar_read import AT, CalendarReadCase, MeasuredBudget, instant


class CalendarPeopleTests(CalendarReadCase):
    def task(self, name):
        return self.create(name, "task", due_anchor=instant("2026-12-12T10:00:00Z"))

    def roles(self, *rows):
        with self.db:
            self.db.executemany("INSERT INTO item_subject_roles VALUES(?,?,1,?,?,?,?)", [(*row, AT) for row in rows])

    def people(self, **kwargs):
        data = self.read(include=["people"], **kwargs)
        return {r["item_id"]: r["sections"]["people"] for r in data.entries}

    def test_assignment_survives_hidden_label_and_task_event_roles_are_distinct(self):
        assigned, inactive, empty = (self.task(name) for name in ("assigned", "inactive", "empty"))
        lesson = self.appointment("lesson", instant("2026-12-12T11:00:00Z"))
        self.own(assigned, inactive, empty, lesson)
        self.roles(
            ("one", assigned, "owner", "assignee", "inactive"),
            ("two", assigned, "other", "assignee", "active"),
            ("three", inactive, "other", "assignee", "inactive"),
            ("four", inactive, "owner", "participant", "active"),
            ("five", lesson, "owner", "participant", "active"),
            ("six", lesson, "other", "assignee", "active"),
        )
        with self.db:
            self.db.execute("UPDATE subjects SET display_name='Private name' WHERE subject_id='other'")
        sections = self.people()
        self.assertNotIn("Private name", str(sections))
        value = sections[assigned]["value"]
        self.assertEqual(value["responsibility_state"], "assigned")
        roles = value["projection"]["associations"]
        self.assertEqual([r["item_subject_role_id"] for r in roles], ["two", "one"])
        people = value["projection"]["subjects"]
        self.assertEqual(people[0], {"subject_id": "other", "label": {"availability": "not_disclosed"}})
        self.assertEqual(people[1]["label"]["display_name"], "owner")
        for identity in inactive, empty:
            self.assertEqual(sections[identity]["value"]["responsibility_state"], "unassigned")
        self.assertEqual(sections[empty]["value"]["projection"]["associations"], [])
        self.assertEqual(len(sections[inactive]["value"]["projection"]["associations"]), 1)
        event = sections[lesson]["value"]
        self.assertIsNone(event["responsibility_state"])
        self.assertEqual([r["role"] for r in event["projection"]["associations"]], ["participant"])

    def test_label_authority_is_current_and_roles_are_for_the_exact_version(self):
        task = self.task("pack")
        self.own(task)
        self.roles(("one", task, "other", "assignee", "active"))
        before = self.people()[task]["value"]["projection"]
        self.assertEqual(before["subjects"][0]["label"], {"availability": "not_disclosed"})
        self.ok(
            handle(
                "subject_group.upsert",
                dict(command_id="group", actor_subject_id="owner", group_id="group", display_name="Our group", updated_at_utc=AT),
                self.ctx,
            )
        )
        self.provision(
            memberships=[
                dict(operation="create", group_id="group", subject_id=s, role=r, starts_at_utc=AT)
                for s, r in (("owner", "owner"), ("other", "member"))
            ]
        )
        after = self.people()[task]["value"]["projection"]
        self.assertEqual(before["associations"], after["associations"])
        self.assertEqual(after["subjects"][0]["label"]["display_name"], "other")
        self.ok(
            handle(
                "item.people.update",
                dict(
                    contract_version="spine.people-and-responsibility.v1",
                    command_id="clear",
                    actor_subject_id="owner",
                    item_id=task,
                    target_version="1",
                    updated_at_utc=AT,
                    people={"assignees": []},
                ),
                self.ctx,
            )
        )
        current = self.people()[task]["value"]
        self.assertEqual(current["responsibility_state"], "unassigned")
        self.assertEqual(current["projection"], dict(item_id=task, item_type="task", item_version="2", associations=[], subjects=[]))

    def test_total_role_sentinel_is_local_and_never_means_unassigned(self):
        task, other = self.task("full"), self.task("other-item")
        self.own(task, other)
        with self.db:
            self.db.executemany(
                "INSERT INTO subjects VALUES(?,'person',?,'active',?,?)",
                [(f"person-{i}", f"Person {i}", AT, AT) for i in range(101)],
            )
        self.roles(*[(f"role-{i}", task, f"person-{i}", "watcher", "active") for i in range(100)])
        self.assertEqual(self.people()[task]["value"]["responsibility_state"], "unassigned")
        self.roles(("overflow", task, "person-100", "watcher", "inactive"))
        sections = self.people()
        self.assertEqual(sections[task]["availability"], "unavailable")
        self.assertNotIn("value", sections[task])
        self.assertEqual(sections[other]["value"]["responsibility_state"], "unassigned")

    def test_bad_visible_evidence_never_fabricates_a_hidden_label_or_partial_set(self):
        broken, hidden = self.task("mixed"), self.task("separate")
        self.own(broken, hidden)
        self.roles(
            ("one", broken, "owner", "assignee", "active"),
            ("two", broken, "other", "assignee", "active"),
            ("three", hidden, "other", "assignee", "active"),
        )
        # Both subjects have unusable directory metadata. Only the caller's
        # authorized label is consulted, and only that scope is unavailable.
        with self.db:
            self.db.execute("UPDATE subjects SET display_name=?", ("x" * 513,))
        sections = self.people()
        self.assertEqual(sections[broken]["availability"], "unavailable")
        self.assertNotIn("value", sections[broken])
        self.assertEqual(sections[hidden]["value"]["projection"]["subjects"][0]["label"], {"availability": "not_disclosed"})

    def test_batched_role_probes_and_one_directory_decision_per_shared_subject(self):
        tasks = [self.task(f"task-{i}") for i in range(40)]
        self.own(*tasks)
        self.roles(*[(f"role-{i}", task, "other", "assignee", "active") for i, task in enumerate(tasks)])
        budget = MeasuredBudget(self.reads, self.service.config)
        for _ in range(2):
            sections = self.people(budget=budget)
            self.assertEqual(len(sections), 40)
            self.assertTrue(all(s["value"]["responsibility_state"] == "assigned" for s in sections.values()))
        sql = [q for q in budget.sql if "item_subject_roles" in q and "WITH requested" in q]
        self.assertEqual(len(sql), 2)
        self.assertIn("LIMIT 101", sql[0])
        plan = [r[3] for r in self.db.execute("EXPLAIN QUERY PLAN " + sql[0])]
        self.assertTrue(any("SEARCH s USING" in row and "(item_id=? AND version=?)" in row for row in plan), plan)
        self.assertTrue(any("SEARCH r USING INTEGER PRIMARY KEY" in row for row in plan), plan)
        self.assertEqual(len([q for q in budget.sql if "SELECT subject_id FROM subjects WHERE subject_id IN" in q]), 2)
        self.assertLessEqual(budget.steps["optional"], 25_000)

    def test_many_distinct_assignees_still_require_only_one_directory_batch(self):
        tasks = [self.task(f"task-{i}") for i in range(40)]
        people = [f"person-{i}" for i in range(len(tasks))]
        self.own(*tasks)
        with self.db:
            self.db.executemany("INSERT INTO subjects VALUES(?,'person',?,'active',?,?)", [(p, p, AT, AT) for p in people])
        self.roles(*[(f"role-{i}", task, people[i], "assignee", "active") for i, task in enumerate(tasks)])
        self.ok(
            handle(
                "subject_group.upsert",
                dict(command_id="shared", actor_subject_id="owner", group_id="shared", display_name="Our group", updated_at_utc=AT),
                self.ctx,
            )
        )
        self.provision(
            memberships=[
                dict(operation="create", group_id="shared", subject_id=s, role="owner" if s == "owner" else "member", starts_at_utc=AT)
                for s in ["owner", *people]
            ]
        )
        budget = MeasuredBudget(self.reads, self.service.config)
        sections = self.people(budget=budget)
        for item, name in zip(tasks, people, strict=True):
            projection = sections[item]["value"]["projection"]
            self.assertEqual(projection["subjects"][0]["label"]["display_name"], name)
        self.assertEqual(len([q for q in budget.sql if "FROM subjects WHERE subject_id" in q]), 2)
        self.assertEqual(len([q for q in budget.sql if "FROM subject_memberships" in q]), 4)  # includes admission
        self.assertLessEqual(budget.steps["optional"], 12_500)

    def test_batched_proofs_and_transitions_match_shared_directory(self):
        with self.db:
            self.db.executemany(
                "INSERT INTO subject_groups VALUES(?,?,'active',?,?)", [(g, g, AT, AT) for g in ("active", "future", "pending")]
            )
            self.db.executemany(
                """INSERT INTO subject_memberships(membership_id,group_id,subject_id,role,status,starts_at_utc)
                   VALUES(?,?,?,'member','active',?)""",
                [
                    ("a", "active", "owner", AT),
                    ("b", "active", "other", AT),
                    ("c", "future", "owner", "2026-09-10T00:00:00Z"),
                    ("d", "pending", "owner", AT),
                    ("e", "pending", "other", "2026-09-05T00:00:00Z"),
                ],
            )
        budget = MeasuredBudget(self.reads, self.service.config)
        reference = PeopleDirectory(self.db, budget, observed_at_utc=AT, subject="owner")
        batch = _CalendarDirectory(SimpleNamespace(db=self.db, budget=budget, permissions=SimpleNamespace(now=AT, subject="owner")))
        subjects = ["owner", "other"]
        batch.prepare(subjects)
        for subject in subjects:
            self.assertEqual(batch.label(subject), reference.label(subject))
        self.assertEqual(batch.proof(), reference.proof())
        self.assertEqual(batch.metadata, reference.metadata)
        self.assertEqual(batch.transitions, reference.transitions)
        self.assertEqual(batch.valid_until, "2026-09-05T00:00:00Z")

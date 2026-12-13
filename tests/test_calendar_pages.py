"""Private CAL4 end-to-end proofs on disposable ledgers; no HTTP activation."""

import json
from unittest.mock import patch

from spine.core.canonical_json import canonical_json_bytes
from spine.web.calendar_pages import CalendarPager
from spine.web.errors import WebError
from spine.web.read_pages import ReadPager
from tests import test_independent_activity_read_assembly as assembly
from tests import test_independent_activity_read_release as release
from tests.test_application_calendar_read import CalendarReadCase, MeasuredBudget, instant
from tests.test_trusted_web_runtime import AT

LATER = "2026-09-01T09:05:00Z"
EXPIRES = "2026-09-01T09:15:00Z"


class CalendarPageTests(CalendarReadCase):
    recurring = assembly.IndependentReadAssemblyTests.recurring
    grant = release.IndependentReadReleaseTests.grant

    def setUp(self):
        super().setUp()
        self.store = ReadPager(self.service.config, self.reads)
        self.pages = CalendarPager(self.store, self.schemas)
        self.selected = (self.accounts["owner"], "selection")
        self.at = AT

    def page(self, body, **kwargs):
        kwargs.setdefault("selection", lambda: self.selected)
        kwargs.setdefault("now", lambda: self.at)
        return self.pages.read(body, **kwargs)

    def rejected(self, code, body, **kwargs):
        with self.assertRaises(WebError) as caught:
            self.page(body, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def events(self, count=3):
        ids = [self.appointment(f"row-{i}", instant(f"2026-12-12T{8 + i:02}:00:00Z")) for i in range(count)]
        self.own(*ids)
        return ids

    def mutate(self, sql, *params):
        with self.db:
            self.db.execute(sql, params)

    def test_consumer_chain_reassembles_same_result_with_one_request_budget(self):
        case, _, ids, prep, lesson, _, edge = self.seed_example()
        self.at = case["evaluated_at_utc"]
        complete = []
        for query in case["queries"]:
            body = self.body(include=case["include"], limit=query["limit"])
            chain = []
            seen = set()
            while True:
                budget = MeasuredBudget(self.reads, self.service.config)
                with patch("spine.web.calendar_pages.CalendarBudget", return_value=budget):
                    page = json.loads(self.page(body, encode=canonical_json_bytes))["result"]
                self.assertEqual(budget.proof_rows, 84)
                self.assertEqual(len(budget.resources), 41)
                self.assertLessEqual(budget.steps["core"], 75000)
                self.assertLessEqual(budget.steps["optional"], 25000)
                self.assertEqual(sum("AS recurring" in q for q in budget.sql), 2)
                self.assertFalse(any(q.startswith(("INSERT", "UPDATE", "DELETE")) for q in budget.sql))
                seen.add(page["source_snapshot_hash"])
                chain.extend(page["entries"])
                linked = any(r["item_id"] in (prep, lesson) for r in page["entries"])
                self.assertEqual([r["relation_id"] for r in page["link_map"]["relations"]], [edge] if linked else [])
                self.assertNotIn("cursor", page["query"])
                if not page["has_more"]:
                    self.assertIsNone(page["next_cursor"])
                    break
                self.assertTrue(page["entries"])
                body["request"]["cursor"] = page["next_cursor"]
            self.assertEqual(len(seen), 1)
            self.assertEqual([r["item_id"] for r in chain], ids)
            complete.append(chain)
        self.assertEqual(complete[0], complete[1])

    def test_cursor_original_times_and_expiry_at_release(self):
        self.events()
        body = self.body(limit="1", include=["people", "actions"])
        tokens = []
        for at in (AT, LATER):
            self.at = at
            result = self.page(body)["result"]
            self.assertEqual(result["evaluated_at_utc"], AT)
            token = result["next_cursor"]
            body["request"].update(cursor=token, include=["actions", "people"])
            tokens.append(self.pages.codec.decode(token))
        self.assertNotEqual(tokens[0]["last_key"], tokens[1]["last_key"])
        for payload in tokens:
            self.assertEqual(payload["issued_at_utc"], AT)
            self.assertEqual(payload["expires_at_utc"], EXPIRES)
        self.assertEqual(len(self.store._proofs), 1)
        self.rejected("access_changed", body, before_release=lambda: setattr(self, "at", EXPIRES))
        self.rejected("access_changed", body)

    def test_occurrence_paging_crosses_to_unplaced_once_without_hidden_support(self):
        series = self.recurring()
        source = self.appointment("private-source", instant("2026-12-12T10:00:00Z"))
        self.adopt(source, "other")
        tasks = [self.related(source, command_id=f"unplaced-{i}") for i in range(2)]
        self.own(*tasks)
        body = self.body(start_date="2026-08-14", end_date_exclusive="2026-08-18", limit="1", include=["linked_items"])
        dated, unknown = [], []
        for i in range(5):
            page = self.page(body)["result"]
            self.assertNotIn(source, json.dumps(page))
            self.assertEqual(page["coverage"], "incomplete")
            self.assertEqual(page["has_more"], i < 4)
            dated.extend(page["entries"])
            unknown.extend(page["unplaced_items"])
            if i < 4:
                token = body["request"]["cursor"] = page["next_cursor"]
                payload = self.pages.codec.decode(token)
                self.assertEqual(payload["stream"], "resolved" if i < 3 else "unplaced")
                self.assertNotIn(source, json.dumps(payload))
            if i == 0:
                self.mutate("UPDATE coordination_item_versions SET title='invisible' WHERE item_id=?", source)
        self.assertEqual([r["item_id"] for r in dated], [series] * 3)
        self.assertEqual(len({r["placement"]["occurrence"]["occurrence_id"] for r in dated}), 3)
        self.assertEqual([r["item_id"] for r in unknown], sorted(tasks))
        self.assertEqual(page["entries"], [])
        self.assertIsNone(page["next_cursor"])

    def test_clock_only_grant_activation_and_expiry(self):
        first, second, future = self.events()
        self.grant(first, ends="2026-09-01T09:08:00Z")
        self.grant(second)
        self.grant(future, starts=LATER)
        self.selected = (self.accounts["other"], "selection")
        body = self.body(limit="1")
        token = self.page(body)["result"]["next_cursor"]
        self.assertEqual(self.pages.codec.decode(token)["authorization_valid_until_utc"], LATER)
        body["request"]["cursor"] = token
        self.rejected("access_changed", body, before_release=lambda: setattr(self, "at", LATER))
        self.rejected("access_changed", body)
        del body["request"]["cursor"]
        token = self.page(body)["result"]["next_cursor"]
        self.assertEqual(self.pages.codec.decode(token)["authorization_valid_until_utc"], "2026-09-01T09:08:00Z")
        self.at = "2026-09-01T09:08:00Z"
        body["request"]["cursor"] = token
        self.rejected("access_changed", body)

    def test_freeze_defer_evaluation_but_recheck_upcoming_label_disclosure(self):
        self.events(1)
        task = self.create("prep", "task", due_anchor=instant("2026-12-12T10:00:00Z"), defer_until_anchor=instant(LATER))
        self.own(task)
        with self.db:
            self.db.execute("INSERT INTO item_subject_roles VALUES('role',?,1,'other','assignee','active',?)", (task, AT))
            self.db.execute("INSERT INTO subject_groups VALUES('g','Group','active',?,?)", (AT, AT))
            self.db.executemany(
                """INSERT INTO subject_memberships(membership_id,group_id,subject_id,role,status,starts_at_utc)
                   VALUES(?,'g',?,'member','active',?)""",
                [("a", "owner", AT), ("b", "other", LATER)],
            )
        body = self.body(limit="1", include=["people"])
        first = self.page(body)
        body["request"]["cursor"] = first["result"]["next_cursor"]
        self.assertEqual(self.pages.codec.decode(body["request"]["cursor"])["authorization_valid_until_utc"], LATER)
        self.rejected("invalid_request", dict(body, expected_access_epoch=first["access_epoch"]))
        plain = self.body(limit="1")
        plain["request"]["cursor"] = self.page(plain)["result"]["next_cursor"]
        self.at = LATER
        self.rejected("access_changed", body)
        prior = self.page(plain)["result"]["entries"][0]
        self.assertEqual(prior["placement"]["defer"]["state"], "deferred")
        current = self.page(self.body())["result"]["entries"][-1]
        self.assertEqual(current["placement"]["defer"]["state"], "defer_elapsed")

    def test_lost_proof_before_release_does_not_recreate_it(self):
        self.events()
        body = self.body(limit="1")
        body["request"]["cursor"] = self.page(body)["result"]["next_cursor"]

        def forget():
            with self.store._lock:
                self.store._prune(EXPIRES)

        self.rejected("access_changed", body, before_release=forget)
        self.assertFalse(self.store._proofs)

    def test_selection_admission_query_guard_and_tamper_precedence(self):
        self.events()
        epoch = str(self.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0])
        body = dict(self.body(limit="1"), expected_access_epoch=epoch)
        token = self.page(body)["result"]["next_cursor"]
        body["request"]["cursor"] = token
        for selected, code in (
            (None, "identity_unavailable"),
            ((self.accounts["owner"], "new"), "access_changed"),
            ((self.accounts["other"], "selection"), "access_changed"),
        ):
            with self.subTest(selected=selected):
                self.rejected(code, body, selection=lambda selected=selected: selected)
                self.rejected(code, body, selection=iter([self.selected, selected]).__next__)
        self.mutate("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
        self.rejected("access_changed", body)
        self.rejected("access_changed", dict(self.body(), expected_access_epoch=epoch))
        self.rejected("invalid_request", {"contract_version": body["contract_version"], "request": body["request"]})
        self.rejected("invalid_request", dict(body, expected_access_epoch=str(int(epoch) + 1)))
        self.rejected("invalid_request", dict(body, request=dict(body["request"], limit="2")))
        self.rejected("invalid_request", dict(body, request=dict(body["request"], timezone_database_version="missing")))
        body["request"]["cursor"] = token[:-3] + ("A" if token[-3] != "A" else "B") + token[-2:]
        self.rejected("invalid_request", body)
        self.mutate("UPDATE subjects SET status='inactive' WHERE subject_id='owner'")
        self.rejected("identity_unavailable", body)

    def test_equal_counts_and_unchanged_public_hash_cannot_replace_private_proof(self):
        for name in ("event-a", "event-b"):
            self.run_command("schedule.create", self.event(name))
        body = self.body(start_date="2026-08-14", end_date_exclusive="2026-08-15", limit="1", include=["work"])
        first = self.page(body)["result"]
        self.assertTrue(first["has_more"])
        chain = dict(body, request=dict(body["request"], cursor=first["next_cursor"]))
        original = self.db.execute("SELECT updated_at_utc,work_instance_id FROM work_instances").fetchall()

        def change():
            self.mutate("UPDATE work_instances SET updated_at_utc=?", LATER)

        self.rejected("access_changed", chain, before_release=change)
        self.rejected("access_changed", chain)
        # No same-second overwrite on an otherwise identical new first page.
        self.rejected("access_changed", body)
        self.assertEqual(len(self.store._proofs), 1)
        with self.db:
            self.db.executemany("UPDATE work_instances SET updated_at_utc=? WHERE work_instance_id=?", original)
        self.assertFalse(self.page(chain)["result"]["has_more"])

    def test_first_release_rechecks_off_page_and_out_of_range_data_and_authority(self):
        _, _, last = self.events()
        outside = self.appointment("outside", instant("2027-01-02T10:00:00Z"))
        self.own(outside)
        body = self.body(limit="1")
        encoded = []

        def encode(page):
            encoded.append(page["result"]["source_snapshot_hash"])
            return canonical_json_bytes(page)

        def rename(item):
            self.mutate("UPDATE coordination_item_versions SET title=title||'!' WHERE item_id=?", item)

        self.rejected("access_changed", body, before_release=lambda: rename(last), encode=encode)
        self.rejected("access_changed", body, before_release=lambda: rename(outside), encode=encode)
        self.assertFalse(self.store._proofs)
        first = self.page(body)["result"]
        self.assertNotEqual(first["source_snapshot_hash"], encoded[0])
        self.assertEqual(first["source_snapshot_hash"], encoded[1])
        self.assertNotIn(outside, json.dumps(self.pages.codec.decode(first["next_cursor"])))
        body["request"]["cursor"] = first["next_cursor"]
        rename(outside)
        self.rejected("access_changed", body)
        self.rejected(
            "access_changed", self.body(), before_release=lambda: self.mutate("UPDATE ledger_access_state SET access_epoch=access_epoch+1")
        )
        self.rejected(
            "identity_unavailable",
            self.body(),
            before_release=lambda: self.mutate("UPDATE web_operators SET eligible=0 WHERE account_id=?", self.selected[0]),
        )

    def test_inaccessible_follower_does_not_change_cursor_but_authorized_discovery_does(self):
        source, _ = self.events(2)
        body = self.body(limit="1", include=["actions", "linked_items"])
        first = self.page(body)["result"]
        body["request"]["cursor"] = first["next_cursor"]
        hidden = self.related(source)
        following = self.page(body)["result"]
        self.assertEqual(following["source_snapshot_hash"], first["source_snapshot_hash"])
        self.assertNotIn(hidden, json.dumps(following))
        self.own(hidden)
        self.rejected("access_changed", body)
        del body["request"]["cursor"]
        fresh = self.page(body)["result"]
        self.assertIn(hidden, json.dumps(fresh["link_map"]))

    def test_no_stateless_fallback_or_eviction_and_terminal_needs_no_proof(self):
        self.events()
        self.store = ReadPager(self.service.config, self.reads, max_proofs=1)
        self.pages = CalendarPager(self.store, self.schemas)
        key = self.pages.codec._key
        body = self.body(limit="1")
        token = self.page(body)["result"]["next_cursor"]
        self.rejected("capacity_exceeded", self.body(limit="2"))
        self.assertFalse(self.page(self.body())["result"]["has_more"])
        body["request"]["cursor"] = token
        self.assertTrue(self.page(body)["result"]["has_more"])
        self.at = EXPIRES
        self.assertTrue(self.page(self.body(limit="2"))["result"]["has_more"])
        self.assertEqual(len(self.store._proofs), 1)
        self.at = AT
        self.store = ReadPager(self.service.config, self.reads, max_proof_bytes=1)
        self.pages = CalendarPager(self.store, self.schemas, cursor_key=key)
        self.rejected("access_changed", body)
        self.rejected("capacity_exceeded", self.body(limit="1"))
        self.assertFalse(self.store._proofs)
        self.pages = CalendarPager(self.store, self.schemas)
        self.rejected("invalid_request", body)

    def test_calendar_and_independent_reads_share_one_quota(self):
        self.recurring()
        self.store = ReadPager(self.service.config, self.reads, max_proofs=1)
        self.pages = CalendarPager(self.store, self.schemas)
        request = assembly.IndependentReadAssemblyTests.agenda_request(self, limit="1")
        query = {"contract_version": "spine.trusted-web-api.v2", "request": request}
        options = dict(selection=lambda: self.selected, now=lambda: self.at)
        agenda = self.store.read("agenda", query, **options)["result"]
        request["cursor"] = agenda["next_cursor"]
        calendar = self.body(start_date="2026-08-14", end_date_exclusive="2026-08-18", limit="1")
        self.rejected("capacity_exceeded", calendar)
        self.assertTrue(self.store.read("agenda", query, **options)["result"]["has_more"])
        self.at = EXPIRES
        self.assertTrue(self.page(calendar)["result"]["has_more"])
        del request["cursor"]
        with self.assertRaises(WebError) as caught:
            self.store.read("agenda", query, **options)
        self.assertEqual(caught.exception.code, "capacity_exceeded")

    def test_final_deadline_and_buffer_failures_cannot_issue_proofs(self):
        self.events()
        body = self.body(limit="1")
        self.rejected("access_changed", body, now=iter([AT, AT, EXPIRES]).__next__)
        self.rejected("capacity_exceeded", body, encode=lambda _: b"x" * (4 * 1024 * 1024 + 1))
        elapsed = 0

        def delayed():
            nonlocal elapsed
            elapsed = 6

        self.rejected("capacity_exceeded", body, clock=lambda: elapsed, before_release=delayed)
        self.assertFalse(self.store._proofs)

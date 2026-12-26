"""Private SPINE-114 write, recovery and release fences; synthetic host, no transport."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from copy import deepcopy
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from spine import timezones
from spine.commands.trusted_agent_travel import PrivateTravelAdapter
from spine.core.trusted_agent_travel_contracts import REPLY
from spine.ledger import connect
from spine.ledger.trusted_agent_travel_storage import verify_private_storage
from tests import travel_grant_rehearsal as grants
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.travel_history_rehearsal import WIRE
from tests.travel_host import Host, send, setup_db, start
from tests.travel_storage_rehearsal import MESSAGES, TRAVEL, rows


class PrivateTravelRaces(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        self.link = deepcopy(WIRE["add"])
        self.admission = self.link["proposal"]["request"]["admission"]

    def wal_fixture(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "travel.sqlite"
        with closing(setup_db()) as db, closing(connect(path)) as target:
            db.backup(target)
        return path

    @contextmanager
    def pending(self, db):
        host = Host(self.admission)
        owner, adapter = start(db, host)
        try:
            self.assertTrue(send(adapter, self.link))
            self.assertEqual([r["outcome"] for r in host.replies], ["summary"])
            yield owner, adapter
        finally:
            owner.disable()

    def check_commits(self, db, count):
        self.assertFalse(db.in_transaction)
        with db.atomic_command(write=False):
            verify_private_storage(db)
        snapshot = rows(db)
        self.assertEqual(len(snapshot[TRAVEL]), count)
        self.assertEqual(len(snapshot[MESSAGES]), 2 * count)
        self.assertEqual(len(snapshot["subject_timezone_audit"]), 1 + count)
        self.assertEqual(len(snapshot["subject_timezone_revisions"]), 1 + count)
        self.assertEqual(len(snapshot["subject_timezone_period_revisions"]), count)
        self.assertEqual(len(snapshot["subject_timezone_periods"]), count)
        for table in ("coordination_items", "work_instances", "side_effect_attempts", "subject_timezone_resolutions"):
            self.assertFalse(snapshot[table])

    def test_competing_decisions_on_two_wal_connections_only_one_can_win(self):
        path = self.wal_fixture()
        barrier = Barrier(2)

        def compete(decision):
            with closing(connect(path)) as connection:
                self.assertEqual(connection.execute("PRAGMA journal_mode").fetchone()[0], "wal")
                host = Host(self.admission)
                adapter = PrivateTravelAdapter(connection, host, owner)
                source = deepcopy(self.link)
                source["approval"]["admission"]["observation"]["message_ref"] = "ref_" + decision
                barrier.wait(timeout=10)
                delivered = send(adapter, source, decision)
                self.assertEqual(delivered, bool(host.replies))
                return [r["outcome"] for r in host.replies]

        with closing(connect(path)) as db, self.pending(db) as (owner, adapter), ThreadPoolExecutor(max_workers=2) as pool:
            winner = list(pool.map(compete, ("approve", "decline")))
            self.assertIn(winner, ([["receipt"], []], [[], ["declined"]]))
            # A third decision cannot reopen the first proposal.
            self.assertFalse(send(adapter, self.link, "approve"))
        with closing(connect(path)) as db:
            self.check_commits(db, int(bool(winner[0])))

    def test_restart_discards_pending_even_for_a_fresh_approval(self):
        path = self.wal_fixture()
        with closing(connect(path)) as db, self.pending(db) as (_, adapter):
            through = adapter.host.at
            before = rows(db)
        with closing(connect(path)) as db:
            host = Host(self.admission)
            owner, adapter = start(db, host, at=through)
            self.addCleanup(owner.disable)
            self.assertFalse(send(adapter, self.link))
            self.assertFalse(send(adapter, self.link, "approve"))
            self.assertEqual(host.replies, [])
            self.assertEqual(rows(db), before)

    def test_restart_recovers_lost_reply_from_either_message_not_pending_state(self):
        path = self.wal_fixture()
        with closing(connect(path)) as db, self.pending(db) as (_, adapter):
            with patch.object(adapter.host, "handoff", side_effect=TimeoutError) as lost:
                self.assertFalse(send(adapter, self.link, "approve"))
            self.assertEqual(lost.call_count, 1)
            attempted = lost.call_args.args[1]
            self.assertEqual(attempted["outcome"], "receipt")
            through = adapter.host.at
            before = rows(db)
        with closing(connect(path)) as db:
            host = Host(self.admission)
            host.at = through
            owner, adapter = start(db, host, at=through)
            self.addCleanup(owner.disable)
            for key in ("approve", None):
                self.assertTrue(send(adapter, self.link, key))
            self.assertEqual(host.replies, [{**attempted, "outcome": "historical_receipt"}] * 2)
            self.assertEqual(rows(db), before)
            self.check_commits(db, 1)

    def test_expiry_after_last_claim_but_before_commit_rolls_back(self):
        end = "2027-01-01T16:02:00Z"
        with patch.dict(grants._FIXTURE["plan"]["grants"][0], ends_at_utc=end):
            db = self.enterContext(closing(setup_db()))
        with self.pending(db) as (_, adapter):
            before = rows(db)
            db.create_function("expire", 0, lambda: setattr(adapter.host, "at", end))
            db.execute(f"""CREATE TEMP TRIGGER expire_grant AFTER INSERT ON main.{MESSAGES}
                           WHEN NEW.role='confirmation' BEGIN SELECT expire(); END""")
            self.assertTrue(send(adapter, self.link, "approve"))
            self.assertEqual(adapter.host.at, end)
            self.assertEqual(rows(db), before)
            self.assertFalse(db.in_transaction)
            self.assertEqual(adapter.host.replies[1:], [{"contract_version": REPLY, "outcome": "denied"}])

    def test_expiry_at_final_release_sample_withholds_committed_receipt(self):
        end = "2027-01-01T16:02:00Z"
        with patch.dict(grants._FIXTURE["plan"]["grants"][0], ends_at_utc=end):
            db = self.enterContext(closing(setup_db()))
        with self.pending(db) as (_, adapter):
            samples = 0

            def clock():
                nonlocal samples
                if not db.in_transaction and db.execute(f"SELECT 1 FROM {TRAVEL}").fetchone():
                    samples += 1
                    if samples == 2:  # After projection, before handoff.
                        adapter.host.at = end
                return adapter.host.at

            with patch.object(adapter.host, "now", side_effect=clock):
                self.assertTrue(send(adapter, self.link, "approve"))
            self.assertGreaterEqual(samples, 2)
            self.assertEqual(adapter.host.replies[1:], [{"contract_version": REPLY, "outcome": "denied"}])
            self.check_commits(db, 1)

    def test_revocation_prevents_writing_or_prevents_release_not_both(self):
        for committed in (False, True):
            with self.subTest(committed=committed), closing(setup_db()) as db, self.pending(db) as (_, adapter):
                self.revoke_at_fence(db, adapter, committed)

    def revoke_at_fence(self, db, adapter, committed):
        host = adapter.host
        revoked = []

        def revoke():
            if bool(db.execute(f"SELECT 1 FROM {TRAVEL}").fetchone()) != committed:
                return
            host.after = None
            self.assertFalse(db.in_transaction)
            with db:
                db.execute("UPDATE access_grants SET status='revoked',current_revision=2 WHERE grant_id=?", (grants.GRANT,))
                grants._seal(db, "revoke-at-fence", host.at)
            revoked.append(True)

        host.after = revoke
        self.assertTrue(send(adapter, self.link, "approve"))
        self.assertEqual(revoked, [True])
        self.check_commits(db, int(committed))
        # Neither the attempted release nor a later retry can expose the receipt.
        before = rows(db)
        send(adapter, self.link, "approve")
        self.assertEqual(host.replies[1:], [{"contract_version": REPLY, "outcome": "denied"}] * (1 + int(committed)))
        self.assertEqual(rows(db), before)

    def test_every_insert_including_both_claim_roles_rolls_back_all_rows(self):
        targets = [
            ("command_receipts", "1"),
            ("subject_timezone_audit", "1"),
            ("subject_timezone_revisions", "1"),
            ("subject_timezone_period_revisions", "1"),
            ("subject_timezone_periods", "1"),
            (TRAVEL, "1"),
            (MESSAGES, "NEW.role='origin'"),
            (MESSAGES, "NEW.role='confirmation'"),
        ]
        for table, condition in targets:
            with self.subTest(table=table, condition=condition), closing(setup_db()) as db, self.pending(db) as (_, adapter):
                before = rows(db)
                reached = []
                db.create_function("reached", 0, lambda reached=reached: reached.append(True))
                db.execute(f"""CREATE TEMP TRIGGER fail_write AFTER INSERT ON main.{table} WHEN {condition}
                                BEGIN SELECT reached(); SELECT RAISE(ABORT,'rollback test'); END""")
                self.assertTrue(send(adapter, self.link, "approve"))
                self.assertEqual(reached, [True])
                self.assertFalse(db.in_transaction)
                self.assertEqual(rows(db), before)
                self.assertEqual(adapter.host.replies[1:], [{"contract_version": REPLY, "outcome": "denied"}])
                db.execute("DROP TRIGGER temp.fail_write")
                # A failed decision is consumed even though neither claim committed.
                self.assertFalse(send(adapter, self.link, "approve"))
                self.assertEqual(rows(db), before)

"""Recovery qualification with an externally supplied host fence, never a live restore command."""

import tempfile
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from spine import timezones
from spine.commands.trusted_agent_travel import PrivateTravelAdapter
from spine.commands.trusted_agent_travel_host import TravelChoices, consume
from spine.core.errors import SpineValidationError
from spine.ledger import connect
from spine.ledger.identity import read_ledger_instance_id
from spine.ledger.migrate import verify_schema
from spine.ledger.trusted_agent_travel_migration import qualify_travel_chain
from spine.services.trusted_agent_timezone_messages import MessageOwner
from tests.test_subject_timezone_management import FIXTURES as ZONES
from tests.test_travel_host_qualification import ADMISSION, ORIGIN, event
from tests.test_trusted_agent_timezone_messages import origin
from tests.travel_host import Host, start
from tests.travel_operator import grant, operator_db
from tests.travel_storage_rehearsal import AT, MESSAGES, TRAVEL, rows


def instant(seconds):
    return event("ref_clock", seconds).occurred_at_utc


class TravelHostRecoveryTests(unittest.TestCase):
    def test_matched_restore_cannot_turn_lost_writes_into_fresh_operations(self):
        # The external, single-owner ingress is simulated. Neither the restored
        # SQLite file nor a wall clock is evidence of the original traffic bound.
        self.enterContext(patch.object(timezones, "TZPATH", (str(ZONES.parent / "2026e"),)))
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        backup = directory / "matched.sqlite"
        target = directory / "restored.sqlite"
        choose = Mock(return_value=TravelChoices("Lynn", deepcopy(ORIGIN["instruction"])))
        old_host = Host(ADMISSION)
        first = event("ref_lost_write", 1)
        approve = event("ref_original_yes", 10, "approve", target=first.message_ref)
        pending = event("ref_lost_pending", 5)
        with closing(operator_db()) as db:
            grant(db)
            snapshot = rows(db)
            ledger = read_ledger_instance_id(db)
            with closing(connect(backup)) as saved:
                db.backup(saved)
            owner, old = start(db, old_host)
            self.addCleanup(owner.disable)
            for source in (first, pending, approve):
                old_host.at = source.occurred_at_utc
                consume(old, source, choose if source.kind == "request" else None)
            self.assertEqual([r["outcome"] for r in old_host.replies], ["summary", "summary", "receipt"])
            self.assertEqual(len(rows(db)[TRAVEL]), 1)
            # A rejected future observation must survive loss of the owner.
            consume(old, event("ref_future", 120), choose)
            owner.disable()
            through = owner.watermark
            self.assertEqual(through, instant(120))
            consume(old, event("ref_old_callback", 17), choose)
            self.assertEqual(choose.call_count, 2)
            self.assertEqual(len(old_host.replies), 3)

        with closing(connect(backup)) as saved, closing(connect(target)) as restored:
            verify_schema(saved, expected_version=28)
            self.assertEqual(read_ledger_instance_id(saved), ledger)
            saved.backup(restored)
        with closing(connect(target)) as db:
            self.assertEqual(qualify_travel_chain(db, applied_at_utc=AT).applied_versions, ())
            self.assertEqual(rows(db), snapshot)
            self.assertFalse(snapshot[MESSAGES])
            # Simulate the external restore authority allocating a fresh
            # generation, independently of the abandoned and restored copies.
            with db:
                db.execute("UPDATE ledger_access_state SET recovery_epoch=3")
            replacement = MessageOwner(ledger, now=instant(20), recovered_through=through)
            self.addCleanup(replacement.disable)
            self.assertEqual(replacement.watermark, instant(120))
            host = Host(ADMISSION)
            adapter = PrivateTravelAdapter(db, host, replacement)
            state = rows(db)
            for source in (first, approve, pending):
                host.at = instant(20)
                consume(adapter, source, choose if source.kind == "request" else None)
            host.at = instant(120)
            consume(adapter, event("ref_future", 120), choose)
            # Scheduling shares the exact same fence, including equality.
            cross = origin("ref_foreign_lane")
            cross["origin"]["occurred_at_utc"] = instant(120)
            with self.assertRaises(SpineValidationError), replacement.admit(cross, None, now=host.now, lookup=lambda _: None):
                self.fail("restored observation dispatched via scheduling")
            self.assertFalse(host.replies)
            host.at = instant(121)
            consume(adapter, event("ref_stale_binding", 121), choose)
            self.assertEqual(choose.call_count, 2)
            denied = {"contract_version": "spine.trusted-agent-travel-reply.v1", "outcome": "denied"}
            self.assertEqual(host.replies, [denied])
            fresh = deepcopy(ADMISSION)
            fresh["binding"].update(recovery_epoch="3", generation="4")
            host.select(fresh)
            host.at = instant(122)
            consume(adapter, event("ref_stale_yes", 122, "approve", target=pending.message_ref))
            self.assertEqual(host.replies, [denied])
            self.assertEqual(rows(db), state)
            host.at = instant(123)
            consume(adapter, event("ref_fresh", 123), choose)
            host.at = instant(124)
            consume(adapter, event("ref_new_yes", 124, "approve", target="ref_fresh"))
            self.assertEqual([r["outcome"] for r in host.replies], ["denied", "summary", "receipt"])
            self.assertEqual({r[2] for r in rows(db)[MESSAGES]}, {"ref_fresh", "ref_new_yes"})
            self.assertEqual(len(rows(db)[TRAVEL]), 1)
            verify_schema(db, expected_version=28)

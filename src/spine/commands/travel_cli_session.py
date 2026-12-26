"""One opt-in, volatile CLI owner. No proposals, raw handles or trip data on disk.

Use a private runtime directory, not the ledger directory. One pre-provisioned
file is both the cross-process lock and the bounded set of keyed markers. Loss
or a torn update stops the lane; a client cannot bootstrap or recover it.
"""

import hmac
import json
import os
import re
import secrets
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from spine.commands.subject_timezone_admission import denied
from spine.commands.subject_timezone_keys import read_private_object
from spine.commands.trusted_agent_travel import TravelBinding
from spine.core import trusted_agent_travel_contracts as contract
from spine.core.canonical_json import canonical_json_bytes
from spine.core.request_values import require_utc_z
from spine.services.trusted_agent_timezone_messages import Facts

CONFIG = "spine.travel-cli-config.v1"
_MAX_STATE = 256 * 1024


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def expires(source: str) -> str:
    return (datetime.fromisoformat(require_utc_z("source", source)) + timedelta(seconds=900)).isoformat().replace("+00:00", "Z")


def _config(path: str) -> Facts:
    data = read_private_object(path)
    if (
        data.keys() != {"contract_version", "secret_hex", "binding", "audience_ref", "mappings", "started_at_utc", "state_path"}
        or data["contract_version"] != CONFIG
        or not re.fullmatch("[0-9a-f]{64}", data["secret_hex"])
        or require_utc_z("start", data["started_at_utc"]) > now()
        or not isinstance(data["mappings"], list)
        or not 1 <= len(data["mappings"]) <= 256
    ):
        raise denied()
    state = Path(data["state_path"])
    parent = state.parent.stat()
    if not state.is_absolute() or state.parent.is_symlink() or parent.st_uid != os.getuid() or stat.S_IMODE(parent.st_mode) != 0o700:
        raise denied()
    binding = data["binding"]
    # Distinguish the agent-attested lane in every v1 evidence row.
    binding["binding_id"] = "cli:" + binding["binding_id"]
    senders: set[str] = set()
    for requester in data["mappings"]:
        sender = requester["sender_ref"]
        if sender in senders:
            raise denied()
        senders.add(sender)
        contract.validate(
            "admission",
            {
                "binding": binding,
                "requester": requester,
                "audience_ref": data["audience_ref"],
                "observation": {
                    "integration_ref": binding["integration_ref"],
                    "conversation_ref": binding["conversation_ref"],
                    "sender_ref": sender,
                    "message_ref": "ref_config_check",
                    "occurred_at_utc": data["started_at_utc"],
                },
            },
        )
    return data


def _mac(config: Facts, value: object) -> str:
    return hmac.digest(bytes.fromhex(config["secret_hex"]), canonical_json_bytes([CONFIG, value]), "sha256").hex()


def _save(file: BinaryIO, config: Facts, state: Facts) -> None:
    raw = canonical_json_bytes({"state": state, "mac": _mac(config, ["state", config, state])})
    if len(raw) > _MAX_STATE:
        raise denied()
    file.seek(0)
    file.write(raw)
    file.truncate()
    file.flush()
    os.fsync(file.fileno())


def initialize_session(config_path: str) -> None:
    """Operator-only, once per fenced session. Never invoked by spine-command."""
    config = _config(config_path)
    fd = os.open(config["state_path"], os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as file:
        _save(file, config, {"epoch": secrets.token_hex(32), "last": now(), "rows": {}})


class Session:
    def __init__(self, path: str, file: BinaryIO, config: Facts, state: Facts):
        self.path, self.file, self.config, self.state = path, file, config, state
        self.selected = TravelBinding(config["binding"], config["audience_ref"], tuple(config["mappings"]))
        self.start: str = config["started_at_utc"]
        self.rows: Facts = state["rows"]

    def check(self) -> None:
        current = os.stat(self.config["state_path"], follow_symlinks=False)
        if not os.path.samestat(current, os.fstat(self.file.fileno())) or _config(self.path) != self.config:
            raise denied()

    def clock(self) -> str:
        value = now()
        if value < self.state["last"]:
            raise denied()
        self.state["last"] = value
        return value

    def sign(self, domain: str, *parts: object) -> str:
        return _mac(self.config, [self.state["epoch"], domain, *parts])

    def save(self) -> None:
        self.check()
        self.clock()
        _save(self.file, self.config, self.state)

    def reserve(self, body: Facts) -> tuple[Facts, bool]:
        """Reserve even a subsequently rejected decision. Never retarget a retry."""
        at = self.clock()
        source = body["occurred_at_utc"]
        end = expires(source)
        if not self.start < source <= at < end:
            raise denied()
        key = self.sign("message", body["message_ref"])
        digest = self.sign("input", body)
        if key in self.rows:
            row: Facts = self.rows[key]
            if row["input"] != digest:
                raise denied()
            return row, False
        if len(self.rows) >= 256:
            raise denied()
        row = {"input": digest, "expires": end, "sender": self.sign("sender", body["sender_ref"])}
        self.rows[key] = row
        self.save()
        return row, True


@contextmanager
def locked_session(path: str) -> Iterator[Session]:
    import fcntl

    config = _config(path)
    fd = os.open(config["state_path"], os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r+b") as file:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
            raise denied()
        fcntl.flock(fd, fcntl.LOCK_EX)
        raw = file.read(_MAX_STATE + 1)
        if len(raw) > _MAX_STATE:
            raise denied()
        envelope = json.loads(raw)
        state = envelope["state"]
        if not hmac.compare_digest(envelope["mac"], _mac(config, ["state", config, state])):
            raise denied()
        owner = Session(path, file, config, state)
        owner.check()
        at = owner.clock()
        for key in list(owner.rows):
            if owner.rows[key]["expires"] <= at:
                del owner.rows[key]
        yield owner
        owner.save()

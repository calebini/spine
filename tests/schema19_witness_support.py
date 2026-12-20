"""Keep pre-R4 byte witnesses on their original schema; never rewrite baselines."""

import shutil
import struct
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch


def schema19():
    return historical_schema(19)


@contextmanager
def historical_schema(version):
    # RF1-RF3 ledger dumps include the resolved system_current version.
    # Recreate that test provider independently of the host's tzdata upgrades.
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        shutil.copytree(Path(__file__).parent / "fixtures/timezones/2026e", root, dirs_exist_ok=True)
        (root / "tzdata.zi").write_text("# version 2026e-rearguard\n", encoding="ascii")
        # The binding witness also uses UTC, absent from the bundled zones.
        header = b"TZif\0" + b"\0" * 15 + struct.pack(">6I", 0, 0, 0, 0, 1, 4)
        (root / "UTC").write_bytes(header + struct.pack(">iBB", 0, 0, 0) + b"UTC\0")
        stack.enter_context(patch("spine.timezones.TZPATH", (str(root),)))
        for target in ("spine.ledger.sqlite.IMPLEMENTED_LEDGER_SCHEMA_VERSION",
                       "spine.commands.core.IMPLEMENTED_LEDGER_SCHEMA_VERSION",
                       "spine.commands.temporal_bindings.IMPLEMENTED_LEDGER_SCHEMA_VERSION",
                       "spine.ledger.preflight.CURRENT_SCHEMA_VERSION"):
            stack.enter_context(patch(target, version))
        yield

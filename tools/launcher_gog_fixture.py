"""Synthetic game folder for source-only launcher tests."""
from contextlib import contextmanager
import json
from unittest.mock import patch


@contextmanager
def installation(game, original):
    import core

    frame = b"synthetic geometry for the launch check"
    with (game / core.gog.MANIFEST).open("x", encoding="utf-8-sig") as file:
        json.dump({"gameId": core.gog.GAME_ID, "rootGameId": core.gog.GAME_ID}, file)
    data = game / "DATA"
    data.mkdir()
    for name in core.gog.REQUIRED:
        (data / name).write_bytes(frame)
    with patch.object(core.patch_clash95_hd, "EXPECTED_SHA256", core.sha256_bytes(original)), \
            patch.object(core.gog, "FRAME_SHA256", core.sha256_bytes(frame)):
        yield

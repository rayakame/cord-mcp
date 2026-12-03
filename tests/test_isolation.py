from __future__ import annotations

from pathlib import Path

import pytest

from cord_mcp.discord.impl import client_properties


def test_client_state_goes_to_a_temporary_directory(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(client_properties, "_data_dir", None)

    client_properties._installation_id()

    written = Path(client_properties.os.environ["XDG_DATA_HOME"]) / "cord-mcp" / "installation_id"
    assert written.is_relative_to(tmp_path_factory.getbasetemp())
    assert written.exists()

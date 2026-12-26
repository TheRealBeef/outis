"""APIKeyManager.save() atomic write."""
import pytest
from unittest.mock import patch
from src.integrations.api_keys import APIKeyManager


def test_save_preserves_original_on_write_failure(tmp_path):
    """Failed temp write leaves original keys file intact."""
    mgr = APIKeyManager(str(tmp_path / "api_keys.json"), str(tmp_path / ".key"))
    mgr.save("openai", "sk-original")

    with patch("builtins.open", side_effect=OSError("disk full")):
        with pytest.raises(OSError, match="disk full"):
            mgr.save("anthropic", "sk-new")

    loaded = mgr.load()
    assert loaded == {"openai": "sk-original"}
    assert "anthropic" not in loaded

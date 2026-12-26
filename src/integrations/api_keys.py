import os
import json
import logging
from typing import Dict
from cryptography.fernet import Fernet, InvalidToken

from core.platform_compat import safe_chmod
from src.constants import API_KEY_SECRET_FILE, API_KEYS_FILE

logger = logging.getLogger(__name__)

class APIKeyManager:
    def __init__(self, api_keys_file: str = API_KEYS_FILE, key_file: str = API_KEY_SECRET_FILE):
        self.api_keys_file = api_keys_file
        self.key_file = key_file
        
    def get_or_create_key(self) -> bytes:
        """Get or create API-key encryption key."""
        if os.path.exists(self.key_file):
            safe_chmod(self.key_file, 0o600)
            with open(self.key_file, 'rb') as f:
                return f.read()
        else:
            key = Fernet.generate_key()
            with open(self.key_file, 'wb') as f:
                f.write(key)
            safe_chmod(self.key_file, 0o600)
            return key
    
    def encrypt_api_key(self, api_key: str) -> str:
        if not api_key:
            return ""
        f = Fernet(self.get_or_create_key())
        return f.encrypt(api_key.encode()).decode()
    
    def decrypt_api_key(self, encrypted_key: str) -> str:
        if not encrypted_key:
            return ""
        f = Fernet(self.get_or_create_key())
        return f.decrypt(encrypted_key.encode()).decode()
    
    def _load_raw(self) -> Dict[str, str]:
        """Raw still-encrypted keys dict. Missing / corrupt / bad shape -> {}."""
        if not os.path.exists(self.api_keys_file):
            return {}
        try:
            with open(self.api_keys_file, 'r', encoding="utf-8") as f:
                encrypted_keys = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            # Corrupt file must not crash startup load().
            logger.warning("Failed to read API keys file: %s", e)
            return {}
        if not isinstance(encrypted_keys, dict):
            logger.warning("API keys file has unexpected shape (%s); ignoring", type(encrypted_keys).__name__)
            return {}

        return {
            str(provider): key
            for provider, key in encrypted_keys.items()
            if isinstance(key, str)
        }

    def save(self, provider: str, api_key: str):
        """Save one encrypted key atomically; raw dict keeps others encrypted."""
        keys = self._load_raw()
        keys[provider] = self.encrypt_api_key(api_key)
        tmp_file = self.api_keys_file + ".tmp"
        try:
            with open(tmp_file, 'w', encoding="utf-8") as f:
                json.dump(keys, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_file, self.api_keys_file)
        except OSError:
            try:
                os.remove(tmp_file)
            except OSError:
                pass
            raise

    def load(self) -> Dict[str, str]:
        encrypted_keys = self._load_raw()
        decrypted = {}
        for provider, key in encrypted_keys.items():
            try:
                decrypted[provider] = self.decrypt_api_key(key)
            except (InvalidToken, ValueError) as e:
                logger.warning("Failed to decrypt API key for %s: %s", provider, e)
        return decrypted

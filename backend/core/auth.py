"""
Lightweight Local Session Authentication Store for MultiDub AI Workspace.
Uses Python stdlib PBKDF2-HMAC-SHA256 password hashing and cryptographically
random session tokens persisted in local JSON storage.
"""
import json
import hmac
import hashlib
import secrets
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, Optional, Tuple

from backend.config import STORAGE_DIR

logger = logging.getLogger(__name__)

AUTH_STORE_PATH = STORAGE_DIR / "auth_store.json"


class AuthStore:
    def __init__(self, store_path: Path = AUTH_STORE_PATH):
        self.store_path = store_path
        self.data: Dict[str, Any] = {"users": {}, "sessions": {}}
        self._load()

    def _load(self):
        if self.store_path.exists():
            try:
                with open(self.store_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    self.data["users"] = loaded.get("users", {})
                    self.data["sessions"] = loaded.get("sessions", {})
            except Exception as e:
                logger.warning(f"Failed to read auth store ({e}); starting empty.")

    def _save(self):
        try:
            self.store_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.store_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to persist auth store: {e}")

    @staticmethod
    def _hash_password(password: str, salt_hex: str) -> str:
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            120_000,
        )
        return dk.hex()

    @staticmethod
    def _public_user(user: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "created_at": user.get("created_at"),
        }

    def register(self, name: str, email: str, password: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        norm_email = email.strip().lower()
        clean_name = name.strip()
        if not clean_name or len(clean_name) < 2:
            return False, "Please enter your full name (at least 2 characters).", None
        if "@" not in norm_email or "." not in norm_email.split("@")[-1]:
            return False, "Please enter a valid email address.", None
        if len(password) < 6:
            return False, "Password must be at least 6 characters long.", None
        if norm_email in self.data["users"]:
            return False, "An account with this email already exists. Please sign in instead.", None

        salt_hex = secrets.token_hex(16)
        user_record = {
            "id": secrets.token_hex(6),
            "name": clean_name,
            "email": norm_email,
            "salt": salt_hex,
            "password_hash": self._hash_password(password, salt_hex),
            "created_at": datetime.now().isoformat(),
        }
        self.data["users"][norm_email] = user_record
        token = self._create_session(norm_email)
        return True, "Account created successfully.", {"token": token, "user": self._public_user(user_record)}

    def login(self, email: str, password: str) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        norm_email = email.strip().lower()
        user = self.data["users"].get(norm_email)
        if not user:
            return False, "Invalid email or password.", None
        candidate_hash = self._hash_password(password, user["salt"])
        if not hmac.compare_digest(candidate_hash, user["password_hash"]):
            return False, "Invalid email or password.", None
        token = self._create_session(norm_email)
        return True, "Signed in successfully.", {"token": token, "user": self._public_user(user)}

    def _create_session(self, email: str) -> str:
        token = secrets.token_urlsafe(32)
        self.data["sessions"][token] = {
            "email": email,
            "created_at": datetime.now().isoformat(),
        }
        self._save()
        return token

    def get_user_by_token(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        session = self.data["sessions"].get(token)
        if not session:
            return None
        user = self.data["users"].get(session["email"])
        return self._public_user(user) if user else None

    def logout(self, token: Optional[str]):
        if token and token in self.data["sessions"]:
            del self.data["sessions"][token]
            self._save()

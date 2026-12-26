"""Email routes: per-account writing style, inline-image and auto-reply settings."""

from datetime import datetime
from fastapi import HTTPException
from ..route_helpers import _load_settings, _save_settings


def _email_style_key(account_id: str | None) -> str:
    return str(account_id or "").strip()


def _get_email_writing_style_for_account(settings: dict, account_id: str | None = None) -> str:
    key = _email_style_key(account_id)
    by_account = settings.get("email_writing_styles_by_account") or {}
    if key and isinstance(by_account, dict):
        val = by_account.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return str(settings.get("email_writing_style") or "")


def _set_email_writing_style_for_account(settings: dict, style: str, account_id: str | None = None) -> None:
    key = _email_style_key(account_id)
    style = str(style or "")
    if key:
        by_account = settings.get("email_writing_styles_by_account")
        if not isinstance(by_account, dict):
            by_account = {}
        by_account[key] = style
        settings["email_writing_styles_by_account"] = by_account
        return
    settings["email_writing_style"] = style


def _get_email_view_inline_images(settings: dict, account_id: str | None = None) -> bool:
    """Mailbox pref: auto-show embedded images."""
    key = _email_style_key(account_id)
    by_account = settings.get("email_view_inline_images_by_account") or {}
    if key and isinstance(by_account, dict) and key in by_account:
        return bool(by_account[key])
    return bool(settings.get("email_view_inline_images", True))


def _set_email_view_inline_images(settings: dict, enabled: bool, account_id: str | None = None) -> None:
    key = _email_style_key(account_id)
    if key:
        by_account = settings.get("email_view_inline_images_by_account")
        if not isinstance(by_account, dict):
            by_account = {}
        by_account[key] = bool(enabled)
        settings["email_view_inline_images_by_account"] = by_account
    else:
        settings["email_view_inline_images"] = bool(enabled)


_AUTO_REPLY_BOOL_KEYS = {
    "email_auto_reply",
    "email_auto_reply_exclude_automated",
    "email_auto_reply_pause_notifications",
}
_AUTO_REPLY_TEXT_KEYS = {
    "email_auto_reply_start",
    "email_auto_reply_end",
    "email_auto_reply_subject",
    "email_auto_reply_message",
    "email_auto_reply_cooldown",
    "email_auto_reply_scope",
    "email_auto_reply_account_id",
    "email_auto_reply_enabled_at",
}
_AUTO_REPLY_KEYS = _AUTO_REPLY_BOOL_KEYS | _AUTO_REPLY_TEXT_KEYS


def _get_auto_reply_settings_for_account(settings: dict, account_id: str | None = None) -> dict:
    key = _email_style_key(account_id)
    out = {k: settings.get(k) for k in _AUTO_REPLY_KEYS if k in settings}
    by_account = settings.get("email_auto_reply_by_account") or {}
    if key and isinstance(by_account, dict) and isinstance(by_account.get(key), dict):
        out.update({k: v for k, v in by_account[key].items() if k in _AUTO_REPLY_KEYS})
    return out


def _set_auto_reply_settings_for_account(settings: dict, data: dict, account_id: str | None = None) -> tuple[bool, bool]:
    key = _email_style_key(account_id)
    target = _get_auto_reply_settings_for_account(settings, account_id) if key else settings
    prev_auto_reply = bool(target.get("email_auto_reply", False))
    for name in _AUTO_REPLY_BOOL_KEYS:
        if name in data:
            target[name] = bool(data[name])
    for name in _AUTO_REPLY_TEXT_KEYS - {"email_auto_reply_enabled_at"}:
        if name in data:
            target[name] = str(data.get(name) or "").strip()
    if "email_auto_reply" in data:
        next_auto_reply = bool(target.get("email_auto_reply", False))
        if next_auto_reply and (not prev_auto_reply or not str(target.get("email_auto_reply_enabled_at") or "").strip()):
            target["email_auto_reply_enabled_at"] = datetime.utcnow().isoformat()
        elif not next_auto_reply:
            target.pop("email_auto_reply_enabled_at", None)
    if key:
        by_account = settings.get("email_auto_reply_by_account")
        if not isinstance(by_account, dict):
            by_account = {}
        by_account[key] = {k: target.get(k) for k in _AUTO_REPLY_KEYS if k in target}
        by_account[key]["email_auto_reply_account_id"] = key
        by_account[key]["email_auto_reply_scope"] = "account"
        settings["email_auto_reply_by_account"] = by_account
    return prev_auto_reply, bool(target.get("email_auto_reply", False))


def _update_email_settings(mutate) -> dict:
    """Settings.json read-modify-write under settings lock."""
    from src.settings.store import settings_lock
    with settings_lock():
        settings = _load_settings()
        mutate(settings)
        _save_settings(settings)
        return settings


def _require_admin_for_global_email_settings(owner: str, data: dict, keys: dict) -> None:
    """non-admin may resend global email settings unchanged, not change."""
    from src.trust.security import owner_is_admin_or_single_user
    if owner_is_admin_or_single_user((owner or "").strip() or None):
        return
    saved = _load_settings()
    from src.settings.store import DEFAULT_SETTINGS
    for field, key in keys.items():
        if field not in data:
            continue
        current = saved.get(key, DEFAULT_SETTINGS.get(key))
        sent = data[field]
        if isinstance(current, bool) or isinstance(sent, bool) or key in _AUTO_REPLY_BOOL_KEYS:
            changed = bool(sent) != bool(current)
        else:
            changed = str(sent or "").strip() != str(current or "").strip()
        if changed:
            raise HTTPException(403, "Only an admin can change the email settings shared by every account "
                                     f"({key}); pick your account to change its own.")

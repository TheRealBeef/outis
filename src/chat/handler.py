"""Chat endpoint operations."""
import os
import asyncio
import logging
from typing import Dict, List, Optional, Any

from fastapi import HTTPException

from core import private_chats

from src.constants import (
    MAX_CONTEXT_MESSAGES,
    DEFAULT_TEMPERATURE,
    DEFAULT_MAX_TOKENS,
    UPLOAD_DIR,
)
from src.chat.helpers import extract_urls, model_supports_vision
from src.documents.processor import build_user_content, analyze_image_with_vl_result
from src.documents.youtube import (
    is_youtube_url, extract_youtube_id, extract_transcript_async, format_transcript_for_context,
    fetch_youtube_comments, format_comments_for_context, YOUTUBE_INSTRUCTION_PROMPT,
)
from src.settings.read import setting

logger = logging.getLogger(__name__)


def _caption_source(file_info: Dict[str, Any], text: str) -> Optional[str]:
    """Cached caption / OCR author: ``user`` / ``other`` / ``vision`` / None."""
    try:
        from src.trust import upload_trust
        return upload_trust.caption_source(file_info, text)
    except Exception:
        return None


def _caption_label(source: Optional[str]) -> str:
    """Caption context label: only owner's own edit is authoritative."""
    from src.gallery import trust as gallery_trust
    if source == gallery_trust.USER:
        return "[User-corrected caption / OCR for this image; treat as authoritative]"
    if source == gallery_trust.OTHER:
        return "[Caption / OCR for this image written by another account; not the user's own]"
    return "[Earlier vision-model description of this image]"


def _sync_upload_vision_to_gallery(file_info: Dict[str, Any], owner: Optional[str], text: str,
                                   source: Optional[str] = None) -> None:
    file_hash = (file_info or {}).get("hash")
    if not file_hash or not text:
        return
    try:
        from core.database import GalleryImage, SessionLocal
        with SessionLocal() as db:
            try:
                q = db.query(GalleryImage).filter(
                    GalleryImage.file_hash == file_hash,
                    GalleryImage.is_active == True,  # noqa: E712
                )
                if owner:
                    q = q.filter(GalleryImage.owner == owner)
                img = q.first()
                if not img:
                    return
                from src.gallery import trust as gallery_trust
                if source not in (gallery_trust.USER, gallery_trust.OTHER):
                    source = gallery_trust.vision_source(file_info, owner)
                gallery_trust.set_caption(img, text, source)
                db.commit()
            except Exception:
                db.rollback()
                raise
    except Exception as e:
        logger.warning("Failed to sync upload vision text to gallery: %s", e)


def _set_operating_prompt_mode(mode) -> None:
    """See src.agent.prompt.system_prompt.set_preset_mode."""
    try:
        from src.agent.prompt.system_prompt import set_preset_mode
        set_preset_mode(mode)
    except Exception:
        logger.debug("operating prompt preset mode not set", exc_info=True)


def _set_persona_active(active) -> None:
    """See src.agent.prompt.system_prompt.set_persona_active."""
    try:
        from src.agent.prompt.system_prompt import set_persona_active
        set_persona_active(active)
    except Exception:
        logger.debug("operating prompt persona flag not set", exc_info=True)


class ChatHandler:
    """Chat ops for streaming and non-streaming endpoints."""

    def __init__(
        self,
        session_manager,
        memory_manager,
        chat_processor,
        research_handler,
        preset_manager,
        upload_handler,
    ):
        self.session_manager = session_manager
        self.memory_manager = memory_manager
        self.chat_processor = chat_processor
        self.research_handler = research_handler
        self.preset_manager = preset_manager
        self.upload_handler = upload_handler


    def validate_and_extract_preset(self, preset_id: Optional[str], owner: Optional[str] = None) -> tuple:
        """Returns (temperature, max_tokens, preset_system_prompt)."""
        from src.agent.personas import registry as _personas
        _personas.set_request_preferences(())
        _personas.set_current(None)
        _set_operating_prompt_mode("inherit")
        _set_persona_active(False)
        if _personas.is_persona_id(preset_id):
            persona = _personas.resolve(preset_id, self.preset_manager)
            _personas.set_request_preferences(persona.get("preferred_categories") or ())
            _personas.set_current(persona)
            _set_operating_prompt_mode(persona.get("operating_prompt") or "inherit")
            prompt = _personas.persona_prompt(persona, _personas.roster_for(persona, self.preset_manager, owner)) or None
            _set_persona_active(bool(str(persona.get("prompt") or "").strip()))
            temperature = persona.get("temperature", DEFAULT_TEMPERATURE)
            max_tokens = persona.get("max_tokens", DEFAULT_MAX_TOKENS)
            logger.info("Persona %s: temp=%s, max_tokens=%s", persona.get("id"), temperature, max_tokens)
            return temperature, max_tokens, prompt
        if preset_id and preset_id not in self.preset_manager.presets:
            raise HTTPException(400, f"Invalid preset_id: {preset_id}")

        temperature = DEFAULT_TEMPERATURE
        max_tokens = DEFAULT_MAX_TOKENS
        preset_system_prompt = None
        preset = self.preset_manager.presets.get(preset_id) if preset_id else None
        if isinstance(preset, dict):
            if preset.get("enabled") is False:
                logger.info(f"Preset {preset_id} is disabled, using defaults")
                return temperature, max_tokens, preset_system_prompt
            preset_system_prompt = str(preset.get("system_prompt") or "").strip() or None
            if "temperature" in preset:
                temperature = preset["temperature"]
            if "max_tokens" in preset:
                max_tokens = preset["max_tokens"]

        _set_persona_active(bool(preset_system_prompt))
        logger.info(f"Preset {preset_id}: temp={temperature}, max_tokens={max_tokens}")
        return temperature, max_tokens, preset_system_prompt

    def enhance_message_if_needed(self, message: str) -> str:
        """CoT enhancement off; models reason natively."""
        return message


    async def preprocess_message(
        self,
        message: str,
        att_ids: List[str],
        sess,
        auto_opened_docs: Optional[List[Dict[str, Any]]] = None,
        allow_tool_preprocessing: bool = True,
    ) -> tuple:
        """Shared preprocessing for both chat endpoints.

        Returns (enhanced_message, user_content, text_for_context, youtube_transcripts, attachment_meta).
        """
        enhanced_message = message
        attachment_meta: List[Dict[str, Any]] = []

        youtube_transcripts: List[str] = []

        files_by_id: Dict[str, Dict] = {}
        owner = getattr(sess, "owner", None)
        effective_att_ids = att_ids if allow_tool_preprocessing else []
        if effective_att_ids:
            for att_id in effective_att_ids:
                fi = self.upload_handler.resolve_upload(att_id, owner=owner)
                if fi:
                    files_by_id[att_id] = fi

            for att_id in effective_att_ids:
                fi = files_by_id.get(att_id)
                if fi:
                    attachment_meta.append({
                        "id": fi["id"],
                        "name": fi.get("name") or fi.get("original_name") or fi["id"],
                        "mime": fi.get("mime", ""),
                        "size": fi.get("size", 0),
                        "checksum_sha256": fi.get("checksum_sha256") or fi.get("hash"),
                        "created_at": fi.get("created_at") or fi.get("uploaded_at"),
                        "width": fi.get("width"),
                        "height": fi.get("height"),
                    })

        vision_enabled = False
        main_is_vision = False
        if effective_att_ids:
            vision_enabled = setting("vision_enabled")
            if vision_enabled:
                main_is_vision = await asyncio.to_thread(
                    model_supports_vision,
                    sess.model or "",
                    getattr(sess, "endpoint_url", "") or "",
                )

        if effective_att_ids and vision_enabled:
            meta_by_id = {m["id"]: m for m in attachment_meta}
            for att_id in effective_att_ids:
                file_info = files_by_id.get(att_id)
                if file_info and self.upload_handler.is_image_file(
                    file_info["name"], file_info.get("mime", "")
                ):
                    if main_is_vision:
                        enhanced_message = f"{enhanced_message}\n\n[Image attached: {file_info['name']}]"
                        _m = meta_by_id.get(att_id)
                        if _m is not None:
                            _m["vision_model"] = sess.model or ""
                        _vcache = os.path.join(UPLOAD_DIR, ".vision", att_id + ".txt")
                        if os.path.exists(_vcache):
                            try:
                                with open(_vcache, encoding="utf-8") as _vf:
                                    _vtext = _vf.read().strip()
                                if _vtext:
                                    _vsrc = _caption_source(file_info, _vtext)
                                    enhanced_message += f"\n{_caption_label(_vsrc)}:\n{_vtext}"
                                    _sync_upload_vision_to_gallery(file_info, owner, _vtext, _vsrc)
                                    _m = meta_by_id.get(att_id)
                                    if _m is not None:
                                        _m["vision"] = _vtext
                            except Exception:
                                pass
                    else:
                        _vcache = os.path.join(UPLOAD_DIR, ".vision", att_id + ".txt")
                        vl_desc = None
                        vl_model = setting("vision_model") or ""
                        if os.path.exists(_vcache):
                            try:
                                with open(_vcache, encoding="utf-8") as _vf:
                                    cached_desc = _vf.read().strip()
                                if cached_desc and not cached_desc.startswith("["):
                                    vl_desc = cached_desc
                                    _sync_upload_vision_to_gallery(file_info, owner, vl_desc,
                                                                   _caption_source(file_info, vl_desc))
                            except Exception:
                                vl_desc = None
                        if not vl_desc:
                            vl_result = await asyncio.to_thread(
                                analyze_image_with_vl_result, file_info["path"], owner=owner)
                            vl_desc = vl_result.get("text", "")
                            vl_model = vl_result.get("model", "")
                            if vl_desc and not vl_desc.startswith("[") and not private_chats.private_work():
                                try:
                                    os.makedirs(os.path.join(UPLOAD_DIR, ".vision"), exist_ok=True)
                                    with open(_vcache, "w", encoding="utf-8") as _vf:
                                        _vf.write(vl_desc)
                                    from src.gallery import trust as gallery_trust
                                    from src.trust import upload_trust
                                    upload_trust.set_caption_source(att_id, vl_desc, gallery_trust.VISION,
                                                                    self.upload_handler)
                                    _sync_upload_vision_to_gallery(file_info, owner, vl_desc)
                                except Exception:
                                    pass
                        enhanced_message = f"{enhanced_message}\n\n[Image: {file_info['name']}]\n(Automatic description, not the user's words)\n{vl_desc}"
                        _m = meta_by_id.get(att_id)
                        if _m is not None:
                            _m["vision"] = vl_desc
                            _m["vision_model"] = vl_model

        user_content = await asyncio.to_thread(
            build_user_content,
            enhanced_message, effective_att_ids, UPLOAD_DIR, self.upload_handler,
            session_id=getattr(sess, "id", None),
            auto_opened_docs=auto_opened_docs,
            owner=owner,
            resolved_uploads=files_by_id,
        )

        if not vision_enabled and isinstance(user_content, list):
            text_parts = [
                item.get("text", "") for item in user_content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            user_content = "\n".join(text_parts).strip() if text_parts else enhanced_message
        elif not main_is_vision and isinstance(user_content, list):
            text_parts = [
                item.get("text", "") for item in user_content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            user_content = "\n".join(text_parts).strip() if text_parts else enhanced_message

        if isinstance(user_content, list):
            text_for_context = next(
                (item["text"] for item in user_content if item.get("type") == "text"),
                enhanced_message,
            )
        else:
            text_for_context = user_content

        return enhanced_message, user_content, text_for_context, youtube_transcripts, attachment_meta


    def update_session_name_if_needed(self, session, message: str):
        if not session.name:
            derived = " ".join(message.split()[:5])
            session.name = "Chat: " + derived if derived else "Chat"

    def trim_history_if_needed(self, session):
        if len(session.history) > MAX_CONTEXT_MESSAGES:
            session.history = session.history[-MAX_CONTEXT_MESSAGES:]

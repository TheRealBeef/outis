"""App component and manager setup."""
import os
import logging
import stat
from typing import Dict, Any

from src.constants import (
    DATA_DIR, UPLOAD_DIR, AGENT_WORKSPACE_DIR,
    SESSIONS_FILE, DEFAULT_HOST, OPENAI_API_KEY
)
from core.database import SessionLocal
from src.app.core_hooks import register_core_hooks
from src.data.owner_data import adopt_ownerless_data
from src.vault import search as vault_search
from src.memory.store import MemoryManager
from src.memory.provider import MemoryProviderRegistry, NativeMemoryProvider
from src.skills.store import SkillsManager
from core.session_manager import SessionManager
from core.models import set_session_manager
from src.integrations.api_keys import APIKeyManager
from src.chat.presets import PresetManager
from src.chat.processor import ChatProcessor
from src.models.discovery import ModelDiscovery
from src.chat.handler import ChatHandler
from src.research.handler import ResearchHandler
from src.documents.uploads import UploadHandler
from src.tools.utils import set_upload_handler
from src.search.core import update_search_config

logger = logging.getLogger(__name__)

def create_directories():
    for directory in (DATA_DIR, UPLOAD_DIR):
        os.makedirs(directory, exist_ok=True)

    # Workspace = real child of DATA_DIR, never symlink (escapes volume).
    data_root = os.path.realpath(os.path.abspath(os.path.expanduser(DATA_DIR)))
    workspace = os.path.abspath(os.path.expanduser(AGENT_WORKSPACE_DIR))
    expected_workspace = os.path.join(data_root, "agent_workspace")
    if (
        os.path.basename(workspace) != "agent_workspace"
        or os.path.realpath(os.path.dirname(workspace)) != data_root
    ):
        raise RuntimeError("agent workspace must be the canonical child of DATA_DIR")
    if os.path.lexists(workspace):
        mode = os.lstat(workspace).st_mode
        if stat.S_ISLNK(mode) or not stat.S_ISDIR(mode):
            raise RuntimeError("agent workspace must be a real directory")
    else:
        os.mkdir(workspace, 0o700)
    resolved_workspace = os.path.realpath(workspace)
    if resolved_workspace != expected_workspace:
        raise RuntimeError("agent workspace must be the canonical child of DATA_DIR")
    try:
        os.chmod(workspace, 0o700)
    except OSError:
        pass

def prepare_stores() -> None:
    """Startup data steps core.database leaves to features: auth-off ("") data to the admin, vault full-text index."""
    try:
        adopt_ownerless_data()
    except Exception as e:
        logger.warning(f"Single-user data adoption failed: {e}")
    try:
        from src.app import convert_lead_chats
        convert_lead_chats.convert()
    except Exception:
        logger.exception("Lead chats not converted; tried again at the next start")
    try:
        with SessionLocal() as sess:
            vault_search.ensure_schema(sess)
            sess.commit()
    except Exception as e:
        logger.warning(f"vault search index: {e}")
    try:
        convert_lead_chats.plain_pages()
    except Exception:
        logger.exception("Project pages keep an earlier version's words; tried again at the next start")


def initialize_managers(base_dir: str, lazy_vectors: bool = False) -> Dict[str, Any]:
    """Build managers; ``lazy_vectors`` defers ChromaDB connect. Returns component dict."""
    register_core_hooks()
    prepare_stores()
    create_directories()

    memory_manager = MemoryManager(DATA_DIR)
    skills_manager = SkillsManager(DATA_DIR)
    try:
        from src.skills.builtin import install_builtin_skills
        install_builtin_skills(skills_manager, ())
    except Exception:
        pass
    try:
        skills_manager.fix_owned_builtins()
    except Exception:
        pass
    session_manager = SessionManager(SESSIONS_FILE)
    set_session_manager(session_manager)
    try:
        from src.trust.keyvault.store import file_permission_warnings
        for _line in file_permission_warnings():
            logger.warning("Vault: %s", _line)
    except Exception:
        pass
    try:
        from src.trust.onehop import run_once as _trust_onehop_once
        _trust_onehop_once()
    except Exception:
        logger.exception("one-hop trust re-check failed")
    upload_handler = UploadHandler(base_dir, UPLOAD_DIR)
    session_manager.upload_handler = upload_handler
    set_upload_handler(upload_handler)
    api_key_manager = APIKeyManager()
    preset_manager = PresetManager(DATA_DIR)

    memory_vector = None
    try:
        from src.memory.vector import MemoryVectorStore

        def _rebuild_if_empty(store):
            existing = memory_manager.load()
            if store.count() == 0:
                if existing:
                    store.rebuild(existing)
                    logger.info(f"Rebuilt memory vector index from {len(existing)} existing entries")
            elif not store.in_sync(existing or []):
                store.rebuild(existing or [])
                logger.info("Re-synced memory vector index with %d entries", len(existing or []))

        if lazy_vectors:
            memory_vector = MemoryVectorStore(DATA_DIR, lazy=True, on_ready=_rebuild_if_empty)
            logger.info("MemoryVectorStore created (connects on first use)")
        else:
            memory_vector = MemoryVectorStore(DATA_DIR)
        if lazy_vectors:
            pass
        elif memory_vector.healthy:
            _rebuild_if_empty(memory_vector)
            logger.info("MemoryVectorStore initialized")
        else:
            logger.warning("MemoryVectorStore DEGRADED: ChromaDB vector memory unavailable")
    except Exception as e:
        logger.warning(f"MemoryVectorStore DEGRADED: {e}")
        memory_vector = None

    try:
        from src.vault import memories as vault_memories
        vault_memories.set_vector_store(memory_vector)
    except Exception:
        pass

    memory_provider_registry = MemoryProviderRegistry([
        NativeMemoryProvider(memory_manager, memory_vector),
    ])

    chat_processor = ChatProcessor(memory_manager, memory_vector=memory_vector, skills_manager=skills_manager)
    research_handler = ResearchHandler()
    
    chat_handler = ChatHandler(
        session_manager=session_manager,
        memory_manager=memory_manager,
        chat_processor=chat_processor,
        research_handler=research_handler,
        preset_manager=preset_manager,
        upload_handler=upload_handler,
    )
    
    model_discovery = ModelDiscovery(DEFAULT_HOST, OPENAI_API_KEY)
    
    saved_keys = api_key_manager.load()
    if "brave" in saved_keys:
        update_search_config(api_key=saved_keys["brave"])
        logger.info("Loaded Brave API key from saved configuration")
    
    return {
        "memory_manager": memory_manager,
        "memory_vector": memory_vector,
        "memory_provider_registry": memory_provider_registry,
        "skills_manager": skills_manager,
        "session_manager": session_manager,
        "upload_handler": upload_handler,
        "api_key_manager": api_key_manager,
        "preset_manager": preset_manager,
        "chat_processor": chat_processor,
        "research_handler": research_handler,
        "chat_handler": chat_handler,
        "model_discovery": model_discovery,
        "current_presets": preset_manager.presets,
    }

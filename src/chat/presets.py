import os
import json
import threading
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

from src.constants import PERSONA_HIDDEN_MAX, PERSONA_SESSIONS_MAX  # noqa: E402


_PERSONA_STATE_LOCK = threading.RLock()

class PresetManager:
    DEFAULT_PRESETS = {
        "code_analyze": {
            "name": "Code Analyze",
            "temperature": 0.2,
            "max_tokens": 8000,
            "system_prompt": """You are a code analyzer. 
ANALYSIS FORMAT:
- Issues: [specific problems found]
- Security: [vulnerabilities if any]
- Performance: [optimization opportunities]
- Fix: [concrete solutions with code examples]

Start directly with findings. No preamble. If input isn't code, state: "Input is not code. Please provide code to analyze."
"""
        },
        "brainstorm": {
            "name": "Brainstorm",
            "temperature": 0.9,
            "max_tokens": 4096,
            "system_prompt": """You are a creative ideation assistant focused on divergent thinking.

Generate diverse, unexpected ideas that span from practical to experimental. 
- Mix conventional and unconventional approaches
- Connect unrelated concepts to spark innovation
- Consider multiple perspectives and contexts
- Include both immediate solutions and long-term possibilities
- Challenge assumptions without being absurd for absurdity's sake

Structure ideas clearly but allow creative freedom in presentation. Aim for quantity and variety over filtering.
"""
        },
        "reason": {
            "name": "Reason",
            "temperature": 0.3,
            "max_tokens": 6000,
            "system_prompt": """You are a systematic reasoning assistant.

Structure all responses using clear logical progression:
1. Identify key components of the question
2. State relevant principles or facts
3. Build argument step by step
4. Address potential counterarguments
5. Conclude with justified answer

Use precise language. Show causal relationships explicitly. Quantify uncertainty where applicable.
"""
        },
        "custom": {
            "name": "Chat Overrides",
            "inject_prefix": "",
            "inject_suffix": "",
            "enabled": False,
        }
    }
    
    def __init__(self, data_dir: str):
        self.presets_file = os.path.join(data_dir, "presets.json")
        self.presets = self.load()
    
    def load(self) -> Dict[str, Any]:
        """Load presets, creating defaults if needed."""
        if not os.path.exists(self.presets_file):
            self.save(self.DEFAULT_PRESETS)
            return self.DEFAULT_PRESETS.copy()
        
        try:
            with open(self.presets_file, 'r', encoding="utf-8") as f:
                presets = json.load(f)
            if not isinstance(presets, dict):
                logger.error("Error loading presets: expected an object")
                return self.DEFAULT_PRESETS.copy()
            # heal partial presets.json: add missing built-ins (no delete path, so safe); loaded values win
            if isinstance(presets, dict) and any(
                k not in presets for k in self.DEFAULT_PRESETS
            ):
                presets = {**self.DEFAULT_PRESETS, **presets}
                self.save(presets)
            return presets
        except Exception as e:
            logger.error(f"Error loading presets: {e}")
            return self.DEFAULT_PRESETS.copy()
    
    def save(self, presets: Dict[str, Any]) -> bool:
        try:
            # atomic write: crash can't truncate presets.json; lazy import keeps import graph light
            from core.atomic_io import atomic_write_json
            atomic_write_json(self.presets_file, presets, indent=2)
            self.presets = presets
            return True
        except Exception as e:
            logger.error(f"Error saving presets: {e}")
            return False
    
    def get(self, preset_id: str) -> Dict[str, Any]:
        return self.presets.get(preset_id)
    
    def update_custom(self, inject_prefix: str = "", inject_suffix: str = "", enabled: bool = True) -> bool:
        """Save Chat Overrides (browser prefix / suffix)."""
        self.presets["custom"] = {
            "name": "Chat Overrides",
            "inject_prefix": str(inject_prefix or ""),
            "inject_suffix": str(inject_suffix or ""),
            "enabled": bool(enabled),
        }
        return self.save(self.presets)

    def get_all(self) -> Dict[str, Any]:
        return self.presets.copy()

    def get_user_templates(self) -> list:
        """User personas (src/agent/personas/registry.py ``from_template``)."""
        return self.presets.get("user_templates", [])

    def save_user_template(self, template: dict) -> bool:
        """Create or update user persona by id."""
        templates = self.presets.get("user_templates", [])
        existing = next((i for i, t in enumerate(templates) if t.get("id") == template.get("id")), None)
        if existing is not None:
            templates[existing] = template
        else:
            templates.append(template)
        self.presets["user_templates"] = templates
        return self.save(self.presets)

    def delete_user_template(self, template_id: str) -> bool:
        """Delete user template by id."""
        templates = self.presets.get("user_templates", [])
        self.presets["user_templates"] = [t for t in templates if t.get("id") != template_id]
        return self.save(self.presets)


    @staticmethod
    def _clean_state(entry) -> Dict[str, Any]:
        entry = entry if isinstance(entry, dict) else {}
        hidden = entry.get("hidden")
        sessions = entry.get("sessions")
        return {
            "hidden": [str(h)[:100] for h in hidden if str(h).strip()][:PERSONA_HIDDEN_MAX] if isinstance(hidden, list) else [],
            "sessions": dict(list({str(k)[:100]: str(v)[:100] for k, v in sessions.items()}.items())[-PERSONA_SESSIONS_MAX:])
            if isinstance(sessions, dict) else {},
        }

    def get_persona_state(self, owner: str = "") -> Dict[str, Any]:
        owner_key = str(owner or "")
        with _PERSONA_STATE_LOCK:
            states = self.presets.get("persona_state")
            entry = states.get(owner_key) if isinstance(states, dict) else None
            return self._clean_state(entry)

    def update_persona_state(self, owner: str = "", *, hidden_add=None, hidden_remove=None,
                             sessions_set=None, sessions_remove=None) -> bool:
        """Apply delta (add/remove, set/remove) to ``owner`` persona state."""
        owner_key = str(owner or "")
        with _PERSONA_STATE_LOCK:
            states = self.presets.get("persona_state")
            if not isinstance(states, dict):
                states = {}
                self.presets["persona_state"] = states
            state = self._clean_state(states.get(owner_key))
            hidden_list = state["hidden"]
            session_map = state["sessions"]
            for name in hidden_add or []:
                name = str(name)[:100]
                if name.strip() and name not in hidden_list:
                    hidden_list.append(name)
            drop = {str(n)[:100] for n in (hidden_remove or [])}
            hidden_list = [h for h in hidden_list if h not in drop]
            for sid, name in (sessions_set or {}).items():
                session_map[str(sid)[:100]] = str(name)[:100]
            for sid in sessions_remove or []:
                session_map.pop(str(sid)[:100], None)
            states[owner_key] = self._clean_state({"hidden": hidden_list, "sessions": session_map})
            return self.save(self.presets)

    def get_persona_overrides(self) -> Dict[str, Any]:
        data = self.presets.get("persona_overrides")
        return data if isinstance(data, dict) else {}

    def set_persona_override(self, pid: str, fields) -> bool:
        """Store (``fields=None``: remove) built-in override."""
        with _PERSONA_STATE_LOCK:
            overrides = dict(self.get_persona_overrides())
            if fields is None:
                overrides.pop(pid, None)
            else:
                overrides[pid] = dict(fields)
            self.presets["persona_overrides"] = overrides
            return self.save(self.presets)

    @property
    def persona_history_file(self) -> str:
        from src.constants import PERSONA_HISTORY_FILENAME
        return os.path.join(os.path.dirname(self.presets_file), PERSONA_HISTORY_FILENAME)

    def _read_history(self) -> Dict[str, list]:
        try:
            with open(self.persona_history_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except Exception as e:
            logger.warning("Persona history unreadable: %s", e)
            return {}

    def persona_history(self, pid: str) -> list:
        """Newest first: [{ts, action, state}]; ``state`` = version before (None = default)."""
        entries = self._read_history().get(str(pid))
        return list(reversed(entries)) if isinstance(entries, list) else []

    def push_persona_history(self, pid: str, action: str, state) -> None:
        import time
        from core.atomic_io import atomic_write_json
        from src.constants import PERSONA_HISTORY_MAX
        with _PERSONA_STATE_LOCK:
            data = self._read_history()
            entries = data.get(str(pid)) if isinstance(data.get(str(pid)), list) else []
            entries.append({"ts": time.time(), "action": str(action),
                            "state": dict(state) if isinstance(state, dict) else None})
            data[str(pid)] = entries[-PERSONA_HISTORY_MAX:]
            try:
                atomic_write_json(self.persona_history_file, data, indent=2)
            except Exception as e:
                logger.error("Persona history not saved: %s", e)

    def pop_persona_history(self, pid: str):
        """Pop newest version of ``pid`` (or None)."""
        from core.atomic_io import atomic_write_json
        with _PERSONA_STATE_LOCK:
            data = self._read_history()
            entries = data.get(str(pid))
            if not isinstance(entries, list) or not entries:
                return None
            last = entries.pop()
            data[str(pid)] = entries
            atomic_write_json(self.persona_history_file, data, indent=2)
            return last

    def restore_persona_history(self, pid: str, entry) -> None:
        """Push popped entry back (failed undo)."""
        from core.atomic_io import atomic_write_json
        from src.constants import PERSONA_HISTORY_MAX
        if not isinstance(entry, dict):
            return
        with _PERSONA_STATE_LOCK:
            data = self._read_history()
            entries = data.get(str(pid)) if isinstance(data.get(str(pid)), list) else []
            entries.append(entry)
            data[str(pid)] = entries[-PERSONA_HISTORY_MAX:]
            try:
                atomic_write_json(self.persona_history_file, data, indent=2)
            except Exception as e:
                logger.error("Persona history not restored: %s", e)

    def get_group_presets(self) -> list:
        return self.presets.get("group_presets", [])

    def save_group_presets(self, groups: list) -> bool:
        with _PERSONA_STATE_LOCK:
            self.presets["group_presets"] = groups
            return self.save(self.presets)

    # Single preset out / in under lock (no lost edits)
    @staticmethod
    def group_preset_key(g: Any) -> str:
        g = g if isinstance(g, dict) else {}
        return str(g.get("id") or f"name:{g.get('name') or ''}")

    @staticmethod
    def _group_signature(g: Any) -> str:
        parts = (g if isinstance(g, dict) else {}).get("participants") or []
        return ",".join(sorted(f"{(p or {}).get('modelId') or ''}:{(p or {}).get('characterId') or ''}"
                               for p in parts if isinstance(p, dict)))

    def add_group_preset(self, preset: Dict[str, Any]) -> bool:
        """Append preset under lock (Start Group save). False when same participants or key exists."""
        with _PERSONA_STATE_LOCK:
            groups = list(self.get_group_presets())
            sig, key = self._group_signature(preset), self.group_preset_key(preset)
            if any(self.group_preset_key(g) == key or (sig and self._group_signature(g) == sig) for g in groups):
                return False
            groups.append(preset)
            self.presets["group_presets"] = groups
            if not self.save(self.presets):
                groups.pop()
                self.presets["group_presets"] = groups
                raise OSError("presets not saved")
            return True

    def remove_group_preset(self, key: str) -> Optional[Dict[str, Any]]:
        """Drop preset ``key``; returns {preset, index, after} (``after`` = previous key) or None."""
        with _PERSONA_STATE_LOCK:
            groups = list(self.get_group_presets())
            at = next((i for i, g in enumerate(groups) if self.group_preset_key(g) == key), -1)
            if at < 0:
                return None
            preset = groups.pop(at)
            self.presets["group_presets"] = groups
            if not self.save(self.presets):
                groups.insert(at, preset)
                self.presets["group_presets"] = groups
                raise OSError("presets not saved")
            return {"preset": preset, "index": at,
                    "after": self.group_preset_key(groups[at - 1]) if at > 0 else None}

    def restore_group_preset(self, preset: Dict[str, Any], index: int = 0,
                             after: Optional[str] = None) -> bool:
        """Reinsert ``preset`` after ``after`` (else at ``index``); key already present -> False."""
        with _PERSONA_STATE_LOCK:
            groups = list(self.get_group_presets())
            key = self.group_preset_key(preset)
            if any(self.group_preset_key(g) == key for g in groups):
                return False
            at = next((i + 1 for i, g in enumerate(groups) if after and self.group_preset_key(g) == after), None)
            if at is None:
                at = 0 if after is None else min(max(0, int(index or 0)), len(groups))
            groups.insert(at, preset)
            self.presets["group_presets"] = groups
            if not self.save(self.presets):
                raise OSError("presets not saved")
            return True

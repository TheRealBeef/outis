"""Bounded automatic review queue for user skills."""
import time

from src.skills.store import is_trusted_builtin


def automatic_audit_candidates(skills, limit=8, now=None, priority=()):
    """Retry transient checks daily, failed repairs weekly.

    ``priority`` names first.
    """
    now = time.time() if now is None else now
    first = set(priority or ())
    pending = []
    for skill in skills:
        if not skill.get("name") or is_trusted_builtin(skill) or skill.get("status") == "binned":
            continue
        if skill["name"] in first:
            pending.append(skill)
            continue
        verdict = skill.get("audit_verdict")
        if verdict in {"pass", "skipped"}:
            continue
        checked = float(skill.get("audited_at") or 0)
        delay = 7 * 86400 if verdict in {"fail", "needs_work"} else 86400
        if not verdict or now - checked >= delay:
            pending.append(skill)
    def _patched_since(skill) -> bool:
        try:
            return float(skill.get("last_patched_at") or 0) > float(skill.get("last_audit_at") or 0)
        except (TypeError, ValueError):
            return False
    pending.sort(key=lambda skill: (skill["name"] not in first, not _patched_since(skill),
                                    float(skill.get("audited_at") or 0)))
    return pending[:max(1, limit)]

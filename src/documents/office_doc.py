"""Office attachment -> Document row, pageable by agent."""

import logging
import uuid
from typing import Optional

logger = logging.getLogger(__name__)


def create_office_document(
    session_id: str,
    upload_id: str,
    title: str,
    body_text: Optional[str] = None,
    language: str = "markdown",
    *,
    owner: Optional[str] = None,
) -> Optional[str]:
    """Create Document for Office attachment, set active. Returns doc_id or None."""
    from core.database import SessionLocal, Document, DocumentVersion, Session as DbSession
    from src.tools.impl.document_tools import set_active_document
    from src.documents.wiki import upload_version_source

    if not body_text or not body_text.strip():
        return None

    with SessionLocal() as db:
        try:
            doc_id = str(uuid.uuid4())
            ver_id = str(uuid.uuid4())
            sess = db.query(DbSession).filter(DbSession.id == session_id).first()
            if owner and sess and sess.owner != owner:
                raise ValueError("Office document session belongs to a different owner")
            doc = Document(
                id=doc_id,
                session_id=session_id,
                title=title,
                language=language or "markdown",
                current_content=body_text,
                version_count=1,
                is_active=True,
                owner=owner or (sess.owner if sess else None),
            )
            ver = DocumentVersion(
                id=ver_id,
                document_id=doc_id,
                version_number=1,
                content=body_text,
                summary="Imported from Office attachment",
                source=upload_version_source(doc.owner, upload_id),
            )
            db.add(doc)
            db.add(ver)
            db.commit()
            set_active_document(doc_id)
            return doc_id
        except Exception as e:
            db.rollback()
            logger.error("Failed to create office document: %s", e)
            return None

"""In-memory SQLAlchemy endpoint table for owner-scope tests (real filters, not fakes)."""
from __future__ import annotations

from sqlalchemy import Boolean, Column, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base

_Base = declarative_base()


class Endpoint(_Base):
    """ModelEndpoint stand-in: the columns owner-scope lookups read."""
    __tablename__ = "endpoints"
    pk = Column(Integer, primary_key=True, autoincrement=True)
    id = Column(String, default="")
    name = Column(String, default="")
    base_url = Column(String, default="")
    model_type = Column(String, default="image")
    is_enabled = Column(Boolean, default=True)
    owner = Column(String, nullable=True)
    api_key = Column(String, default="")
    created_at = Column(Integer, default=0)


def endpoint_db(rows) -> Session:
    """Session over a fresh table holding ``rows`` (dicts of Endpoint columns), insert order kept."""
    engine = create_engine("sqlite://")
    _Base.metadata.create_all(engine)
    db = Session(engine, expire_on_commit=False)
    db.add_all([Endpoint(created_at=i, **row) for i, row in enumerate(rows)])
    db.commit()
    return db

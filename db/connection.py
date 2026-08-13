"""
Database engine and session management (SQLAlchemy + psycopg).
"""

from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from config import DATABASE_URL

# Create the engine (psycopg3 driver)
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    echo=False,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

Base = declarative_base()


@contextmanager
def get_session():
    """Yield a SQLAlchemy session, committing on success, rolling back on error."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db():
    """Create all tables (for dev; use alembic in production)."""
    from db import models  # noqa: F401  (register models)
    Base.metadata.create_all(bind=engine)

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    with SessionLocal() as session:
        # Modifica a un progetto: ogni transazione dice ai trigger dello storico a quale richiesta appartiene.
        context = getattr(request.state, "change_context", None)
        if context:
            event.listen(
                session,
                "after_begin",
                lambda _s, _t, conn: conn.execute(text("SELECT set_config('ftth.request', :c, true)"), {"c": context}),
            )
        yield session

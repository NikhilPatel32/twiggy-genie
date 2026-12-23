from datetime import datetime
from uuid import UUID

from sqlalchemy import String, ForeignKey, DateTime, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base
from app.models.user import utcnow


class AgentConversation(Base):
    __tablename__ = "agent_conversations"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    state: Mapped[dict] = mapped_column(JSONB)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )


class AgentTurn(Base):
    __tablename__ = "agent_turns"

    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING','DONE')",
            name="ck_agent_turn_status",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    request_id: Mapped[UUID] = mapped_column(primary_key=True)

    input_hash: Mapped[str] = mapped_column(String(64))

    status: Mapped[str] = mapped_column(String(10))

    response: Mapped[dict | None] = mapped_column(JSONB)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )

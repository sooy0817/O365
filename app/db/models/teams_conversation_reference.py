from datetime import datetime

from sqlalchemy import Column, DateTime, String, Text, Boolean
from app.db.database import Base


class TeamsConversationReference(Base):
    __tablename__ = "teams_conversation_references"

    user_id = Column(String(100), primary_key=True)  # AAD Object ID
    teams_user_id = Column(String(255), nullable=False)  # 29:xxxx
    user_name = Column(String(200), nullable=True)

    conversation_id = Column(Text, nullable=False)
    service_url = Column(Text, nullable=False)
    channel_id = Column(String(50), nullable=False, default="msteams")
    tenant_id = Column(String(100), nullable=True)

    bot_id = Column(String(255), nullable=True)

    is_active = Column(Boolean, nullable=False, default=True)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )
from datetime import datetime

from sqlalchemy import Column, DateTime, String, Integer, Text, Boolean
from app.db.database import Base


class NotificationLog(Base):
    __tablename__ = "notification_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)

    user_id = Column(String(100), nullable=False, index=True)
    rule_id = Column(Integer, nullable=True, index=True)

    rule_type = Column(String(100), nullable=False)
    channel = Column(String(50), nullable=False)

    status = Column(String(50), nullable=False)
    # SENT / FAILED / SKIPPED

    message = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)

    sent_at = Column(DateTime, nullable=False, default=datetime.utcnow)
from datetime import datetime

from sqlalchemy import Column, DateTime, String, Boolean, Integer, Time
from app.db.database import Base


class NotificationRule(Base):
    __tablename__ = "notification_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)

    user_id = Column(String(100), nullable=False, index=True)

    rule_type = Column(String(100), nullable=False)
    title = Column(String(200), nullable=False)

    send_time = Column(Time, nullable=False)
    timezone = Column(String(50), nullable=False, default="Asia/Seoul")

    days_of_week = Column(String(50), nullable=True)

    channel = Column(String(50), nullable=False, default="TEAMS")

    is_active = Column(Boolean, nullable=False, default=True)
    is_default = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(
        DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )
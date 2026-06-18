from datetime import datetime

from sqlalchemy.orm import Session

from app.db.models.calendar_todo_mapping import CalendarTodoMapping


class CalendarTodoRepository:
    def __init__(self, db: Session):
        self.db = db

    def save_mapping(
        self,
        user_id: str,
        calendar_event_id: str,
        todo_list_id: str,
        todo_task_id: str,
        status: str = "ACTIVE",
        sync_status: str = "SYNCED",
    ) -> CalendarTodoMapping:
        mapping = CalendarTodoMapping(
            user_id=user_id,
            calendar_event_id=calendar_event_id,
            todo_list_id=todo_list_id,
            todo_task_id=todo_task_id,
            status=status,
            sync_status=sync_status,
            is_deleted=False,
        )

        self.db.add(mapping)
        self.db.commit()
        self.db.refresh(mapping)

        return mapping

    def find_by_event_id(
        self,
        user_id: str,
        calendar_event_id: str,
    ) -> CalendarTodoMapping | None:
        return (
            self.db.query(CalendarTodoMapping)
            .filter(
                CalendarTodoMapping.user_id == user_id,
                CalendarTodoMapping.calendar_event_id == calendar_event_id,
                CalendarTodoMapping.is_deleted.is_(False),
            )
            .first()
        )

    def find_by_task_id(
        self,
        user_id: str,
        todo_task_id: str,
    ) -> CalendarTodoMapping | None:
        return (
            self.db.query(CalendarTodoMapping)
            .filter(
                CalendarTodoMapping.user_id == user_id,
                CalendarTodoMapping.todo_task_id == todo_task_id,
                CalendarTodoMapping.is_deleted.is_(False),
            )
            .first()
        )

    def mark_completed(
        self,
        user_id: str,
        calendar_event_id: str,
    ) -> CalendarTodoMapping | None:
        mapping = self.find_by_event_id(user_id, calendar_event_id)

        if not mapping:
            return None

        mapping.status = "COMPLETED"
        mapping.updated_at = datetime.now()

        self.db.commit()
        self.db.refresh(mapping)

        return mapping

    def soft_delete_by_event_id(
        self,
        user_id: str,
        calendar_event_id: str,
    ) -> CalendarTodoMapping | None:
        mapping = self.find_by_event_id(user_id, calendar_event_id)

        if not mapping:
            return None

        mapping.is_deleted = True
        mapping.status = "CANCELLED"
        mapping.deleted_at = datetime.now()
        mapping.updated_at = datetime.now()

        self.db.commit()
        self.db.refresh(mapping)

        return mapping
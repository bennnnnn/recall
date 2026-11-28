"""Request and response schemas for to-dos with optional due dates."""

from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.schemas.page import Page
from app.models.schemas.text import UserText

# The longest to-do text; the chat and voice readers cut a title to it too.
TODO_TEXT_MAX_CHARS = 1000

# The most sub-tasks one to-do holds; a list longer than this is refused (422).
TODO_SUBTASKS_MAX = 30

RecurrenceRule = Literal["daily", "weekdays", "weekly", "monthly"]


def _not_blank(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("content cannot be blank")
    return value


class SubtaskOut(BaseModel):
    model_config = ConfigDict(title="SubtaskOut")

    id: UUID
    content: str
    checked: bool


class SubtaskIn(BaseModel):
    """One checklist line as the phone sends it; one without an id is new, and the server
    names it."""

    model_config = ConfigDict(title="SubtaskIn")

    id: UUID | None = None
    content: UserText = Field(min_length=1, max_length=TODO_TEXT_MAX_CHARS)
    checked: bool = False

    @field_validator("content")
    @classmethod
    def content_cannot_be_blank(cls, value: str) -> str:
        return _not_blank(value)


def _distinct_ids(subtasks: list[SubtaskIn] | None) -> list[SubtaskIn] | None:
    ids = [item.id for item in subtasks or [] if item.id is not None]
    if len(ids) != len(set(ids)):
        raise ValueError("subtask ids must be unique")
    return subtasks


class TodoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, title="TodoOut")

    id: UUID
    content: str
    topic: str
    checked: bool
    due_at: datetime | None = None
    # False: a date alone (due_at at the start of its day), with no reminder.
    due_has_time: bool = True
    # A date alone's day on the user's clock, where the server holds it: the phone shows
    # this day, not the day due_at falls on in its own zone. Null for a time or no date.
    due_date: date | None = None
    recurrence_rule: RecurrenceRule | None = None
    sort_order: int | None = None
    chat_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    # When its reminder goes out (the user's lead time, after their quiet hours), the moment
    # push sends it and the one the phone schedules its own alert at; null: none.
    notify_at: datetime | None = None
    # Its checklist, in the order stored; empty when it has none.
    subtasks: list[SubtaskOut] = Field(default_factory=list)

    @field_validator("subtasks", mode="before")
    @classmethod
    def _none_is_no_subtasks(cls, value: object) -> object:
        # A row not yet flushed (a chat card's planned add) has none set.
        return [] if value is None else value

    @field_validator("recurrence_rule", mode="before")
    @classmethod
    def _coerce_recurrence_rule(cls, value: object) -> RecurrenceRule | None:
        if value in ("daily", "weekdays", "weekly", "monthly"):
            return value
        return None

    @field_validator("due_date", mode="before")
    @classmethod
    def _a_day_or_none(cls, value: object) -> object:
        # A row has no due_date: the API works it out (``api._todo_out``).
        if isinstance(value, str) or (isinstance(value, date) and not isinstance(value, datetime)):
            return value
        return None


class ReminderPreviewOut(BaseModel):
    model_config = ConfigDict(title="ReminderPreviewOut")

    # When the reminder of a to-do with that due time would go out if saved now; null: none.
    notify_at: datetime | None = None


class TodoPageOut(Page[TodoOut]):
    # Asked for recent completed rows only: the first page says whether older ones exist.
    older_completed: bool = False


class ClearDoneOut(BaseModel):
    """How many done to-dos "Clear all done to-dos" deleted."""

    deleted: int


class TodoCreate(BaseModel):
    model_config = ConfigDict(title="TodoCreate")

    content: UserText = Field(min_length=1, max_length=TODO_TEXT_MAX_CHARS)
    topic: UserText = Field(default="General", min_length=1, max_length=200)
    chat_id: UUID | None = None
    due_at: datetime | None = None
    # False: only due_at's day counts (on the user's clock), and nothing reminds of it.
    due_has_time: bool = True
    recurrence_rule: RecurrenceRule | None = None
    # The phone's id for this create, the same on each retry of it: a create the server
    # already made under it returns that to-do and adds nothing.
    client_id: UUID | None = None
    subtasks: list[SubtaskIn] = Field(default_factory=list, max_length=TODO_SUBTASKS_MAX)

    @field_validator("content")
    @classmethod
    def content_cannot_be_blank(cls, value: str) -> str:
        return _not_blank(value)

    @field_validator("subtasks")
    @classmethod
    def subtask_ids_distinct(cls, value: list[SubtaskIn]) -> list[SubtaskIn]:
        _distinct_ids(value)
        return value

    @model_validator(mode="after")
    def recurrence_needs_due(self) -> Self:
        if self.recurrence_rule is not None and self.due_at is None:
            raise ValueError("recurrence_rule requires due_at")
        return self


class TodoUpdate(BaseModel):
    model_config = ConfigDict(title="TodoUpdate")

    content: UserText | None = Field(default=None, min_length=1, max_length=TODO_TEXT_MAX_CHARS)
    topic: UserText | None = Field(default=None, min_length=1, max_length=200)
    checked: bool | None = None
    due_at: datetime | None = None
    # Left out with a new due_at: a time, as every app before date-only to-dos meant.
    due_has_time: bool | None = None
    recurrence_rule: RecurrenceRule | None = None
    sort_order: int | None = Field(default=None, ge=0)
    # The whole checklist, replacing the stored one; left out or null leaves it unchanged.
    subtasks: list[SubtaskIn] | None = Field(default=None, max_length=TODO_SUBTASKS_MAX)

    @field_validator("subtasks")
    @classmethod
    def subtask_ids_distinct(cls, value: list[SubtaskIn] | None) -> list[SubtaskIn] | None:
        return _distinct_ids(value)

    @field_validator("content", "topic", "checked", "due_has_time")
    @classmethod
    def supplied_value_cannot_be_null(cls, value: str | bool | None) -> str | bool:
        if value is None:
            raise ValueError("field cannot be null")
        return value

    @field_validator("content")
    @classmethod
    def content_cannot_be_blank(cls, value: str | None) -> str | None:
        return _not_blank(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def recurrence_needs_due(self) -> Self:
        if (
            self.recurrence_rule is not None
            and "due_at" in self.model_fields_set
            and self.due_at is None
        ):
            raise ValueError("recurrence_rule requires due_at")
        return self


class TodoActionItem(BaseModel):
    model_config = ConfigDict(title="TodoActionItem")

    action: Literal[
        "add",
        "complete",
        "uncheck",
        "delete",
        "set_due",
        "clear_due",
    ]
    # Creates may omit a topic; the server selects General or Reminders from due_at.
    topic: str = Field(default="", max_length=200)
    content: str = Field(default="", max_length=TODO_TEXT_MAX_CHARS)
    due_at: datetime | None = None
    recurrence_rule: RecurrenceRule | None = None

    @model_validator(mode="after")
    def validate_action_fields(self) -> Self:
        if not self.content.strip():
            raise ValueError("content is required for this action")
        if self.action == "set_due" and self.due_at is None:
            raise ValueError("set_due requires due_at")
        if self.recurrence_rule is not None and self.due_at is None:
            raise ValueError("recurrence_rule requires due_at")
        if self.action == "add":
            return self
        if not self.topic.strip():
            raise ValueError("topic is required for this action")
        return self

from datetime import time
from typing import Literal, Optional
from pydantic import BaseModel, Field, model_validator

DayOfWeek = Literal["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


# --- Shared Schedule Entry Model ---
class ScheduleEntryOut(BaseModel):
    entry_id: Optional[int] = None
    term_id: int
    subject_id: int
    section_id: int
    faculty_id: Optional[int] = None
    room_id: Optional[int] = None
    day_of_week: DayOfWeek
    start_time: str = Field(..., examples=["07:00:00"])
    end_time: str = Field(..., examples=["09:00:00"])
    status: str = Field(..., examples=["draft"])
    is_pinned: bool = False


# --- 1. POST /api/v1/schedule/auto-plot ---
class AssignmentItem(BaseModel):
    section_id: int = Field(..., gt=0)
    subject_id: int = Field(..., gt=0)


class AutoPlotRequest(BaseModel):
    term_id: int = Field(..., gt=0)
    assignments: list[AssignmentItem] = Field(..., min_length=1)
    save_draft: bool = Field(
        default=True,
        description="If true, clears unpinned draft rows for the term and saves the newly generated draft entries.",
    )
    time_limit_seconds: float = Field(default=10.0, gt=0, le=60.0)


class AutoPlotResponse(BaseModel):
    status: str = Field(..., examples=["OPTIMAL"])
    objective_score: Optional[int] = None
    pinned_count: int
    generated_count: int
    saved: bool
    reason: Optional[str] = None
    entries: list[ScheduleEntryOut]


# --- 2. POST /api/v1/schedule/validate ---
class ValidateScheduleRequest(BaseModel):
    entry_id: Optional[int] = Field(
        default=None,
        description="Provide when validating an edit to an existing entry so it doesn't conflict with itself.",
    )
    term_id: int = Field(..., gt=0)
    subject_id: int = Field(..., gt=0)
    section_id: int = Field(..., gt=0)
    faculty_id: int = Field(..., gt=0)
    room_id: int = Field(..., gt=0)
    day_of_week: DayOfWeek
    start_time: time = Field(..., examples=["09:00:00"])
    end_time: time = Field(..., examples=["11:00:00"])

    @model_validator(mode="after")
    def check_time_order(self) -> "ValidateScheduleRequest":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be strictly after start_time.")
        return self


class ConflictDetail(BaseModel):
    type: Literal[
        "room_clash",
        "faculty_clash",
        "section_clash",
        "room_type_mismatch",
        "faculty_unavailable",
        "faculty_load_exceeded",
    ]
    message: str
    conflicting_entry_id: Optional[int] = None


class ValidateScheduleResponse(BaseModel):
    is_valid: bool
    conflicts: list[ConflictDetail]


# --- 3. POST /api/v1/schedule/publish ---
class PublishScheduleRequest(BaseModel):
    term_id: int = Field(..., gt=0)


class PublishScheduleResponse(BaseModel):
    term_id: int
    published_count: int
    status: str = "published"
    message: str
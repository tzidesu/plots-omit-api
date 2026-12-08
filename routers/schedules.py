from datetime import time
from fastapi import APIRouter, Depends, HTTPException, status
from database import supabase
from auth import require_admin_role
from services.solver import generate_schedule
from schemas import (
    AutoPlotRequest,
    AutoPlotResponse,
    ValidateScheduleRequest,
    ValidateScheduleResponse,
    ConflictDetail,
    PublishScheduleRequest,
    PublishScheduleResponse,
)

router = APIRouter(prefix="/api/v1/schedule", tags=["Schedule"])


def _to_time(val: str | time) -> time:
    """Convert a Postgres 'HH:MM:SS' string into a Python time object."""
    if isinstance(val, time):
        return val
    parts = [int(p) for p in str(val).split(":")]
    return time(parts[0], parts[1], parts[2] if len(parts) > 2 else 0)


def _duration_hours(start: time, end: time) -> float:
    start_mins = start.hour * 60 + start.minute
    end_mins = end.hour * 60 + end.minute
    return (end_mins - start_mins) / 60.0


def _times_overlap(s1: time, e1: time, s2: time, e2: time) -> bool:
    """Half-open interval overlap check: back-to-back (09:00-10:00 and 10:00-11:00) is False."""
    return s1 < e2 and s2 < e1


# --- 1. AUTO-PLOT ENDPOINT ---
@router.post("/auto-plot", response_model=AutoPlotResponse)
def auto_plot_schedule(
    payload: AutoPlotRequest,
    current_user: dict = Depends(require_admin_role),
):
    # Verify term exists
    term_res = (
        supabase.table("term")
        .select("term_id")
        .eq("term_id", payload.term_id)
        .limit(1)
        .execute()
    )
    if not term_res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Term {payload.term_id} not found.",
        )

    # Fetch solver input tables
    rooms = supabase.table("room").select("*").execute().data
    subjects = supabase.table("subject").select("*").execute().data
    sections = supabase.table("section").select("*").execute().data
    faculty = supabase.table("faculty").select("*").execute().data
    availability = supabase.table("faculty_availability").select("*").execute().data
    specializations = supabase.table("faculty_specialization").select("*").execute().data

    # Validate that requested section_ids and subject_ids exist
    valid_section_ids = {s["section_id"] for s in sections}
    valid_subject_ids = {s["subject_id"] for s in subjects}
    for item in payload.assignments:
        if item.section_id not in valid_section_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid section_id: {item.section_id}",
            )
        if item.subject_id not in valid_subject_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid subject_id: {item.subject_id}",
            )

    # Treat pinned drafts AND already-published blocks as fixed obstacles
    active_entries = (
        supabase.table("schedule_entry")
        .select("*")
        .eq("term_id", payload.term_id)
        .execute()
        .data
    )
    fixed_entries = [
        e for e in active_entries
        if e.get("is_pinned") or (e.get("status") or "").lower() == "published"
    ]

    result = generate_schedule(
        term_id=payload.term_id,
        assignments=[item.model_dump() for item in payload.assignments],
        rooms=rooms,
        subjects=subjects,
        sections=sections,
        faculty=faculty,
        availability=availability,
        specializations=specializations,
        pinned_entries=fixed_entries,
        time_limit_seconds=payload.time_limit_seconds,
    )

    if result["status"] not in ("OPTIMAL", "FEASIBLE"):
        return AutoPlotResponse(
            status=result["status"],
            objective_score=None,
            pinned_count=len(fixed_entries),
            generated_count=0,
            saved=False,
            reason=result.get("reason"),
            entries=fixed_entries,
        )

    generated_entries = result["entries"]
    saved = False

    if payload.save_draft:
        # Clear old unpinned drafts for this term before inserting fresh ones
        (
            supabase.table("schedule_entry")
            .delete()
            .eq("term_id", payload.term_id)
            .eq("status", "draft")
            .eq("is_pinned", False)
            .execute()
        )
        if generated_entries:
            insert_res = (
                supabase.table("schedule_entry")
                .insert(generated_entries)
                .execute()
            )
            generated_entries = insert_res.data
        saved = True

    return AutoPlotResponse(
        status=result["status"],
        objective_score=result.get("objective_score"),
        pinned_count=len(fixed_entries),
        generated_count=len(generated_entries),
        saved=saved,
        entries=fixed_entries + generated_entries,
    )


# --- 2. VALIDATE ENDPOINT ---
@router.post("/validate", response_model=ValidateScheduleResponse)
def validate_schedule_entry(
    payload: ValidateScheduleRequest,
    current_user: dict = Depends(require_admin_role),
):
    conflicts: list[ConflictDetail] = []

    # 1. Verify referenced room, subject, and faculty exist
    room_res = supabase.table("room").select("*").eq("room_id", payload.room_id).limit(1).execute()
    subject_res = supabase.table("subject").select("*").eq("subject_id", payload.subject_id).limit(1).execute()
    faculty_res = supabase.table("faculty").select("*").eq("faculty_id", payload.faculty_id).limit(1).execute()

    if not room_res.data:
        raise HTTPException(status_code=404, detail=f"Room {payload.room_id} not found.")
    if not subject_res.data:
        raise HTTPException(status_code=404, detail=f"Subject {payload.subject_id} not found.")
    if not faculty_res.data:
        raise HTTPException(status_code=404, detail=f"Faculty {payload.faculty_id} not found.")

    room = room_res.data[0]
    subject = subject_res.data[0]
    faculty_member = faculty_res.data[0]

    # 2. Check room, faculty, and section time overlaps on the same day
    term_entries = (
        supabase.table("schedule_entry")
        .select("*")
        .eq("term_id", payload.term_id)
        .execute()
        .data
    )

    active_entries = [
        e for e in term_entries
        if (e.get("status") or "").lower() in ("draft", "published")
        and e["entry_id"] != payload.entry_id
    ]

    for entry in active_entries:
        if entry["day_of_week"] != payload.day_of_week:
            continue
        e_start = _to_time(entry["start_time"])
        e_end = _to_time(entry["end_time"])
        if not _times_overlap(payload.start_time, payload.end_time, e_start, e_end):
            continue

        if entry.get("room_id") == payload.room_id:
            conflicts.append(
                ConflictDetail(
                    type="room_clash",
                    message=f"Room {room['room_name']} is already booked on {payload.day_of_week} ({entry['start_time']}-{entry['end_time']}).",
                    conflicting_entry_id=entry["entry_id"],
                )
            )
        if entry.get("faculty_id") == payload.faculty_id:
            conflicts.append(
                ConflictDetail(
                    type="faculty_clash",
                    message=f"{faculty_member['full_name']} already has a class on {payload.day_of_week} ({entry['start_time']}-{entry['end_time']}).",
                    conflicting_entry_id=entry["entry_id"],
                )
            )
        if entry.get("section_id") == payload.section_id:
            conflicts.append(
                ConflictDetail(
                    type="section_clash",
                    message=f"Section {payload.section_id} already has a class on {payload.day_of_week} ({entry['start_time']}-{entry['end_time']}).",
                    conflicting_entry_id=entry["entry_id"],
                )
            )

    # 3. Check room type matches subject's lecture/lab hours
    room_type = (room.get("room_type") or "").lower()
    if "lab" in room_type and int(subject.get("lab_hours") or 0) == 0:
        conflicts.append(
            ConflictDetail(
                type="room_type_mismatch",
                message=f"Subject {subject['subject_code']} has 0 lab hours and cannot be placed in lab room {room['room_name']}.",
            )
        )
    elif "lec" in room_type and int(subject.get("lec_hours") or 0) == 0:
        conflicts.append(
            ConflictDetail(
                type="room_type_mismatch",
                message=f"Subject {subject['subject_code']} has 0 lecture hours and cannot be placed in lecture room {room['room_name']}.",
            )
        )

    # 4. Check faculty availability window
    avail_rows = (
        supabase.table("faculty_availability")
        .select("*")
        .eq("faculty_id", payload.faculty_id)
        .eq("day_of_week", payload.day_of_week)
        .execute()
        .data
    )
    fits_window = any(
        _to_time(av["start_time"]) <= payload.start_time
        and payload.end_time <= _to_time(av["end_time"])
        for av in avail_rows
    )
    if not fits_window:
        conflicts.append(
            ConflictDetail(
                type="faculty_unavailable",
                message=f"{faculty_member['full_name']} is not available on {payload.day_of_week} from {payload.start_time} to {payload.end_time}.",
            )
        )

    # 5. Check faculty max teaching hours (load_limit_hrs)
    existing_hours = sum(
        _duration_hours(_to_time(e["start_time"]), _to_time(e["end_time"]))
        for e in active_entries
        if e.get("faculty_id") == payload.faculty_id
    )
    proposed_hours = _duration_hours(payload.start_time, payload.end_time)
    total_hours = existing_hours + proposed_hours
    limit_hrs = float(faculty_member["load_limit_hrs"])

    if total_hours > limit_hrs:
        conflicts.append(
            ConflictDetail(
                type="faculty_load_exceeded",
                message=f"{faculty_member['full_name']} would reach {total_hours:g} hrs, exceeding their {limit_hrs:g} hr limit.",
            )
        )

    return ValidateScheduleResponse(
        is_valid=len(conflicts) == 0,
        conflicts=conflicts,
    )


# --- 3. PUBLISH ENDPOINT ---
@router.post("/publish", response_model=PublishScheduleResponse)
def publish_schedule(
    payload: PublishScheduleRequest,
    current_user: dict = Depends(require_admin_role),
):
    term_res = (
        supabase.table("term")
        .select("term_id")
        .eq("term_id", payload.term_id)
        .limit(1)
        .execute()
    )
    if not term_res.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Term {payload.term_id} not found.",
        )

    updated = (
        supabase.table("schedule_entry")
        .update({"status": "published"})
        .eq("term_id", payload.term_id)
        .eq("status", "draft")
        .execute()
        .data
    )

    count = len(updated)
    message = (
        f"Published {count} schedule entries for term {payload.term_id}."
        if count > 0
        else f"No draft schedule entries found to publish for term {payload.term_id}."
    )

    return PublishScheduleResponse(
        term_id=payload.term_id,
        published_count=count,
        status="published",
        message=message,
    )
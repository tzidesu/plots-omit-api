from fastapi.testclient import TestClient
from main import app
from auth import get_current_user, require_admin_role
from services.solver import generate_schedule

client = TestClient(app)


# --- Sample In-Memory Dataset for Solver Unit Tests ---
def _sample_solver_data():
    rooms = [
        {"room_id": 1, "room_name": "RM-101", "room_type": "lecture", "capacity": 40, "building": "Main"},
        {"room_id": 2, "room_name": "CLAB-1", "room_type": "lab", "capacity": 40, "building": "Annex"},
    ]
    subjects = [
        {"subject_id": 1, "subject_code": "IT101", "title": "Intro to Computing", "units": 3, "lec_hours": 2, "lab_hours": 3},
        {"subject_id": 2, "subject_code": "OM101", "title": "Office Mgmt", "units": 3, "lec_hours": 3, "lab_hours": 0},
    ]
    sections = [
        {"section_id": 1, "program": "DIT", "year_level": 1, "section_name": "DIT 1-1", "shift": "AM"},
    ]
    faculty = [
        {"faculty_id": 1, "full_name": "Prof. Santos", "faculty_type": "full-time", "load_limit_hrs": 18, "preferred_shift": "morning"},
    ]
    availability = [
        {"faculty_id": 1, "day_of_week": d, "start_time": "07:00:00", "end_time": "17:00:00"}
        for d in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    ]
    specializations = [
        {"faculty_id": 1, "subject_id": 1},
        {"faculty_id": 1, "subject_id": 2},
    ]
    pinned = [
        {
            "term_id": 1,
            "subject_id": 1,
            "section_id": 1,
            "faculty_id": 1,
            "room_id": 1,
            "day_of_week": "Monday",
            "start_time": "07:00:00",
            "end_time": "09:00:00",
            "status": "draft",
            "is_pinned": True,
        }
    ]
    assignments = [
        {"section_id": 1, "subject_id": 1},
        {"section_id": 1, "subject_id": 2},
    ]
    return rooms, subjects, sections, faculty, availability, specializations, pinned, assignments


# 1. Solver Unit Test: Zero Clashes, Room-Type Match, Pinned Preservation, Load Limit
def test_solver_generates_conflict_free_schedule_and_preserves_pinned():
    rooms, subjects, sections, faculty, availability, specializations, pinned, assignments = _sample_solver_data()
    rooms_by_id = {r["room_id"]: r for r in rooms}

    result = generate_schedule(
        term_id=1,
        assignments=assignments,
        rooms=rooms,
        subjects=subjects,
        sections=sections,
        faculty=faculty,
        availability=availability,
        specializations=specializations,
        pinned_entries=pinned,
    )

    assert result["status"] in ("OPTIMAL", "FEASIBLE")
    # IT101 lec is pinned -> solver should only generate IT101 lab (3h) + OM101 lec (3h) = 2 entries
    assert len(result["entries"]) == 2

    all_entries = pinned + result["entries"]
    room_slots, faculty_slots, section_slots = set(), set(), set()
    total_hours = 0

    for entry in all_entries:
        start_h = int(entry["start_time"].split(":")[0])
        end_h = int(entry["end_time"].split(":")[0])
        total_hours += end_h - start_h

        for h in range(start_h, end_h):
            r_key = (entry["day_of_week"], h, entry["room_id"])
            f_key = (entry["day_of_week"], h, entry["faculty_id"])
            s_key = (entry["day_of_week"], h, entry["section_id"])
            assert r_key not in room_slots, "Room double-booking detected"
            assert f_key not in faculty_slots, "Faculty double-booking detected"
            assert s_key not in section_slots, "Section double-booking detected"
            room_slots.add(r_key)
            faculty_slots.add(f_key)
            section_slots.add(s_key)

        # Verify OM101 (0 lab hours) is never placed in a lab room
        if entry["subject_id"] == 2:
            assert rooms_by_id[entry["room_id"]]["room_type"] == "lecture"

    assert total_hours <= faculty[0]["load_limit_hrs"]


# 2. Solver Unit Test: Infeasible Load Limit Rejection
def test_solver_rejects_exceeded_load_limit():
    rooms, subjects, sections, faculty, availability, specializations, pinned, assignments = _sample_solver_data()
    faculty[0]["load_limit_hrs"] = 1  # Less than the 2-hour pinned block

    result = generate_schedule(
        term_id=1,
        assignments=assignments,
        rooms=rooms,
        subjects=subjects,
        sections=sections,
        faculty=faculty,
        availability=availability,
        specializations=specializations,
        pinned_entries=pinned,
    )

    assert result["status"] == "INFEASIBLE"
    assert result["entries"] == []


# 3. Security Test: Missing JWT Rejected
def test_protected_endpoints_reject_missing_token():
    for path in (
        "/api/v1/schedule/auto-plot",
        "/api/v1/schedule/validate",
        "/api/v1/schedule/publish",
    ):
        res = client.post(path, json={})
        assert res.status_code in (401, 403)


# 4. RBAC Test: Faculty Role Blocked from Admin Schedule Endpoints
def test_faculty_role_is_forbidden():
    app.dependency_overrides[get_current_user] = lambda: {
        "user_id": 99,
        "username": "faculty_tester",
        "role": "faculty",
    }
    try:
        res = client.post("/api/v1/schedule/publish", json={"term_id": 1})
        assert res.status_code == 403
    finally:
        app.dependency_overrides.clear()


# 5. Pydantic Validation Test: Invalid Time Order & Empty Assignments
def test_pydantic_validation_blocks_bad_payloads():
    app.dependency_overrides[require_admin_role] = lambda: {
        "user_id": 1,
        "username": "admin_tester",
        "role": "dept_head",
    }
    try:
        # end_time before start_time -> 422
        res_validate = client.post(
            "/api/v1/schedule/validate",
            json={
                "term_id": 1,
                "subject_id": 1,
                "section_id": 1,
                "faculty_id": 1,
                "room_id": 1,
                "day_of_week": "Monday",
                "start_time": "11:00:00",
                "end_time": "09:00:00",
            },
        )
        assert res_validate.status_code == 422

        # empty assignments -> 422
        res_auto = client.post(
            "/api/v1/schedule/auto-plot",
            json={"term_id": 1, "assignments": []},
        )
        assert res_auto.status_code == 422
    finally:
        app.dependency_overrides.clear()


# 6. Contract Test: OpenAPI Spec Matches API_CONTRACT.md
def test_openapi_spec_matches_contract():
    res = client.get("/openapi.json")
    assert res.status_code == 200
    spec = res.json()

    expected_paths = {
        "/api/v1/schedule/auto-plot",
        "/api/v1/schedule/validate",
        "/api/v1/schedule/publish",
    }
    assert expected_paths.issubset(spec["paths"].keys())

    for path in expected_paths:
        assert "post" in spec["paths"][path]
        assert "security" in spec["paths"][path]["post"]

    schemas = spec["components"]["schemas"]
    for model_name in ("AutoPlotResponse", "ValidateScheduleResponse", "PublishScheduleResponse"):
        assert model_name in schemas
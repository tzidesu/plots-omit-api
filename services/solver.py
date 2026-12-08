from collections import defaultdict
from ortools.sat.python import cp_model

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
START_HOUR = 7   # 07:00
END_HOUR = 19    # 19:00 (last 1-hr slot is 18:00-19:00)


def _parse_hour(time_str: str) -> int:
    """Convert '07:00:00' or '07:00' to integer hour 7."""
    return int(str(time_str).split(":")[0])


def _format_hour(hour: int) -> str:
    """Convert integer hour 7 to PostgreSQL time string '07:00:00'."""
    return f"{hour:02d}:00:00"


def _room_matches_type(room_type: str, session_type: str) -> bool:
    rt = (room_type or "").lower()
    if session_type == "lab":
        return "lab" in rt
    return "lec" in rt


def _fits_section_shift(shift: str, start_h: int, duration: int) -> bool:
    s = (shift or "any").lower()
    end_h = start_h + duration
    if s == "am":
        return 7 <= start_h and end_h <= 13
    if s == "pm":
        return 13 <= start_h and end_h <= 19
    return START_HOUR <= start_h and end_h <= END_HOUR


def generate_schedule(
    term_id: int,
    assignments: list[dict],
    rooms: list[dict],
    subjects: list[dict],
    sections: list[dict],
    faculty: list[dict],
    availability: list[dict],
    specializations: list[dict],
    pinned_entries: list[dict],
    time_limit_seconds: float = 10.0,
) -> dict:
    """
    Runs the Google OR-Tools CP-SAT solver to generate a conflict-free schedule
    while preserving pinned blocks and optimizing soft constraints.
    """
    rooms_by_id = {r["room_id"]: r for r in rooms}
    subjects_by_id = {s["subject_id"]: s for s in subjects}
    sections_by_id = {sec["section_id"]: sec for sec in sections}
    faculty_by_id = {f["faculty_id"]: f for f in faculty}

    # --- 1. Index Specializations & Availability ---
    spec_set = {(sp["faculty_id"], sp["subject_id"]) for sp in specializations}

    avail_windows = defaultdict(list)
    for av in availability:
        avail_windows[(av["faculty_id"], av["day_of_week"])].append(
            (_parse_hour(av["start_time"]), _parse_hour(av["end_time"]))
        )

    def faculty_is_available(f_id: int, day: str, start_h: int, duration: int) -> bool:
        end_h = start_h + duration
        for win_start, win_end in avail_windows.get((f_id, day), []):
            if win_start <= start_h and end_h <= win_end:
                return True
        return False

    # --- 2. Process Pinned Blocks as Fixed Obstacles ---
    pinned_room_slots = set()
    pinned_faculty_slots = set()
    pinned_section_slots = set()
    pinned_faculty_hours = defaultdict(int)
    pinned_faculty_bldg = {}  # (f_id, day, hour) -> building
    already_pinned_sessions = set()  # (section_id, subject_id, session_type)

    for entry in pinned_entries:
        day = entry["day_of_week"]
        s_h = _parse_hour(entry["start_time"])
        e_h = _parse_hour(entry["end_time"])
        duration = e_h - s_h
        r_id = entry.get("room_id")
        f_id = entry.get("faculty_id")
        sec_id = entry["section_id"]
        sub_id = entry["subject_id"]

        bldg = rooms_by_id.get(r_id, {}).get("building") if r_id else None
        room_type = rooms_by_id.get(r_id, {}).get("room_type", "") if r_id else ""
        sess_type = "lab" if "lab" in room_type.lower() else "lecture"
        already_pinned_sessions.add((sec_id, sub_id, sess_type))

        if f_id is not None:
            pinned_faculty_hours[f_id] += duration

        for h in range(s_h, e_h):
            if r_id is not None:
                pinned_room_slots.add((day, h, r_id))
            if f_id is not None:
                pinned_faculty_slots.add((day, h, f_id))
                if bldg:
                    pinned_faculty_bldg[(f_id, day, h)] = bldg
            pinned_section_slots.add((day, h, sec_id))

    # --- 3. Build Unpinned Tasks (Split Lecture & Lab Sessions) ---
    tasks = []
    for item in assignments:
        sec_id = item["section_id"]
        sub_id = item["subject_id"]
        sub = subjects_by_id[sub_id]

        if sub.get("lec_hours", 0) > 0 and (sec_id, sub_id, "lecture") not in already_pinned_sessions:
            tasks.append({
                "task_id": len(tasks),
                "section_id": sec_id,
                "subject_id": sub_id,
                "session_type": "lecture",
                "duration": int(sub["lec_hours"]),
            })

        if sub.get("lab_hours", 0) > 0 and (sec_id, sub_id, "lab") not in already_pinned_sessions:
            tasks.append({
                "task_id": len(tasks),
                "section_id": sec_id,
                "subject_id": sub_id,
                "session_type": "lab",
                "duration": int(sub["lab_hours"]),
            })

    if not tasks:
        return {"status": "OPTIMAL", "objective_score": 0, "entries": []}

    # --- 4. Create CP-SAT Model & Pre-Filtered Decision Variables ---
    model = cp_model.CpModel()

    task_vars = defaultdict(list)          # task_id -> [(var, meta_dict)]
    room_hour_vars = defaultdict(list)     # (day, hour, room_id) -> [var]
    faculty_hour_vars = defaultdict(list)  # (day, hour, faculty_id) -> [var]
    section_hour_vars = defaultdict(list)  # (day, hour, section_id) -> [var]
    faculty_load_terms = defaultdict(list) # faculty_id -> [duration * var]
    faculty_bldg_vars = defaultdict(list)  # (faculty_id, day, hour, building) -> [var]
    objective_terms = []

    for task in tasks:
        t_id = task["task_id"]
        sec_id = task["section_id"]
        sub_id = task["subject_id"]
        sess_type = task["session_type"]
        dur = task["duration"]
        sec_shift = sections_by_id[sec_id].get("shift", "any")

        valid_rooms = [r for r in rooms if _room_matches_type(r["room_type"], sess_type)]
        valid_faculty = [f for f in faculty if (f["faculty_id"], sub_id) in spec_set]

        for day in DAYS:
            for start_h in range(START_HOUR, END_HOUR - dur + 1):
                if not _fits_section_shift(sec_shift, start_h, dur):
                    continue

                # Skip if section is already occupied by a pinned block
                if any((day, h, sec_id) in pinned_section_slots for h in range(start_h, start_h + dur)):
                    continue

                for r in valid_rooms:
                    r_id = r["room_id"]
                    if any((day, h, r_id) in pinned_room_slots for h in range(start_h, start_h + dur)):
                        continue

                    for f in valid_faculty:
                        f_id = f["faculty_id"]
                        if not faculty_is_available(f_id, day, start_h, dur):
                            continue
                        if any((day, h, f_id) in pinned_faculty_slots for h in range(start_h, start_h + dur)):
                            continue

                        var = model.new_bool_var(f"t{t_id}_{day}_h{start_h}_r{r_id}_f{f_id}")
                        meta = {
                            "term_id": term_id,
                            "subject_id": sub_id,
                            "section_id": sec_id,
                            "faculty_id": f_id,
                            "room_id": r_id,
                            "day_of_week": day,
                            "start_time": _format_hour(start_h),
                            "end_time": _format_hour(start_h + dur),
                            "status": "draft",
                            "is_pinned": False,
                        }
                        task_vars[t_id].append((var, meta))
                        faculty_load_terms[f_id].append(dur * var)

                        bldg = r.get("building")
                        for h in range(start_h, start_h + dur):
                            room_hour_vars[(day, h, r_id)].append(var)
                            faculty_hour_vars[(day, h, f_id)].append(var)
                            section_hour_vars[(day, h, sec_id)].append(var)
                            if bldg:
                                faculty_bldg_vars[(f_id, day, h, bldg)].append(var)

                        # Soft Constraint 1: Faculty preferred shift (+10 reward)
                        pref = (f.get("preferred_shift") or "any").lower()
                        if (pref == "morning" and start_h < 12) or (pref == "afternoon" and start_h >= 12):
                            objective_terms.append(10 * var)

        # Fail fast if a task has zero valid slots
        if not task_vars[t_id]:
            sub_code = subjects_by_id[sub_id]["subject_code"]
            sec_name = sections_by_id[sec_id]["section_name"]
            return {
                "status": "INFEASIBLE",
                "reason": f"No valid slots for {sec_name} - {sub_code} ({sess_type}). Check rooms, faculty availability, or specializations.",
                "entries": [],
            }

    # --- 5. Hard Constraints ---
    # 5a. Each task must be scheduled in exactly one slot
    for t_id in range(len(tasks)):
        model.add_exactly_one([v for v, _ in task_vars[t_id]])

    # 5b. Zero-Tolerance: No room, faculty, or section double-booking
    for vars_at_slot in room_hour_vars.values():
        model.add_at_most_one(vars_at_slot)
    for vars_at_slot in faculty_hour_vars.values():
        model.add_at_most_one(vars_at_slot)
    for vars_at_slot in section_hour_vars.values():
        model.add_at_most_one(vars_at_slot)

    # 5c. Max teaching hours per faculty (pinned + newly scheduled)
    for f_id, f in faculty_by_id.items():
        limit = int(f["load_limit_hrs"])
        used_pinned = pinned_faculty_hours[f_id]
        if used_pinned > limit:
            return {
                "status": "INFEASIBLE",
                "reason": f"{f['full_name']} already exceeds load_limit_hrs ({used_pinned}h > {limit}h) from pinned blocks.",
                "entries": [],
            }
        if faculty_load_terms[f_id]:
            model.add(sum(faculty_load_terms[f_id]) + used_pinned <= limit)

    # --- 6. Soft Constraints (Quality of Life) ---
    buildings = sorted({r["building"] for r in rooms if r.get("building")})

    for f_id in faculty_by_id:
        for day in DAYS:
            # Build hourly busy expressions (1, LinearExpr, or None if idle)
            busy = {}
            for h in range(START_HOUR, END_HOUR):
                if (day, h, f_id) in pinned_faculty_slots:
                    busy[h] = 1
                elif faculty_hour_vars[(day, h, f_id)]:
                    busy[h] = sum(faculty_hour_vars[(day, h, f_id)])
                else:
                    busy[h] = None

            # Soft Constraint 2: Penalize 1-hour awkward gaps (-15)
            for h in range(START_HOUR, END_HOUR - 2):
                if busy[h] is not None and busy[h + 2] is not None:
                    mid_busy = 0 if busy[h + 1] is None else busy[h + 1]
                    gap = model.new_bool_var(f"gap_f{f_id}_{day}_h{h}")
                    model.add(gap >= busy[h] + busy[h + 2] - mid_busy - 1)
                    objective_terms.append(-15 * gap)

            # Soft Constraint 3: Penalize back-to-back distant building hops (-20)
            if len(buildings) > 1:
                for h in range(START_HOUR, END_HOUR - 1):
                    for b1 in buildings:
                        if pinned_faculty_bldg.get((f_id, day, h)) == b1:
                            expr1 = 1
                        elif faculty_bldg_vars[(f_id, day, h, b1)]:
                            expr1 = sum(faculty_bldg_vars[(f_id, day, h, b1)])
                        else:
                            expr1 = None
                        if expr1 is None:
                            continue

                        for b2 in buildings:
                            if b1 == b2:
                                continue
                            if pinned_faculty_bldg.get((f_id, day, h + 1)) == b2:
                                expr2 = 1
                            elif faculty_bldg_vars[(f_id, day, h + 1, b2)]:
                                expr2 = sum(faculty_bldg_vars[(f_id, day, h + 1, b2)])
                            else:
                                expr2 = None
                            if expr2 is None:
                                continue

                            hop = model.new_bool_var(f"hop_f{f_id}_{day}_h{h}_{b1}_{b2}")
                            model.add(hop >= expr1 + expr2 - 1)
                            objective_terms.append(-20 * hop)

    # --- 7. Solve ---
    if objective_terms:
        model.maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    status_code = solver.solve(model)
    status_name = solver.status_name(status_code)

    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {
            "status": status_name,
            "reason": "No conflict-free timetable satisfies all hard constraints.",
            "entries": [],
        }

    generated = []
    for t_id in range(len(tasks)):
        for var, meta in task_vars[t_id]:
            if solver.value(var) == 1:
                generated.append(meta)
                break

    return {
        "status": status_name,
        "objective_score": int(solver.objective_value),
        "entries": generated,
    }


# --- Quick Local Test Runner ---
if __name__ == "__main__":
    from database import supabase

    term = supabase.table("term").select("*").limit(1).execute().data[0]
    rooms = supabase.table("room").select("*").execute().data
    subjects = supabase.table("subject").select("*").execute().data
    sections = supabase.table("section").select("*").execute().data
    faculty = supabase.table("faculty").select("*").execute().data
    availability = supabase.table("faculty_availability").select("*").execute().data
    specializations = supabase.table("faculty_specialization").select("*").execute().data
    pinned = (
        supabase.table("schedule_entry")
        .select("*")
        .eq("term_id", term["term_id"])
        .eq("is_pinned", True)
        .execute()
        .data
    )

    # Request: DIT 1-1 takes IT101, IT102, OM101; DOMT 1-1 takes IT101, OM101
    sub_id = {s["subject_code"]: s["subject_id"] for s in subjects}
    sec_id = {s["section_name"]: s["section_id"] for s in sections}
    sample_assignments = [
        {"section_id": sec_id["DIT 1-1"], "subject_id": sub_id["IT101"]},
        {"section_id": sec_id["DIT 1-1"], "subject_id": sub_id["IT102"]},
        {"section_id": sec_id["DIT 1-1"], "subject_id": sub_id["OM101"]},
        {"section_id": sec_id["DOMT 1-1"], "subject_id": sub_id["IT101"]},
        {"section_id": sec_id["DOMT 1-1"], "subject_id": sub_id["OM101"]},
    ]

    result = generate_schedule(
        term_id=term["term_id"],
        assignments=sample_assignments,
        rooms=rooms,
        subjects=subjects,
        sections=sections,
        faculty=faculty,
        availability=availability,
        specializations=specializations,
        pinned_entries=pinned,
    )

    print(f"Solver Status: {result['status']} | Score: {result.get('objective_score')}")
    if result["entries"]:
        r_name = {r["room_id"]: r["room_name"] for r in rooms}
        s_code = {s["subject_id"]: s["subject_code"] for s in subjects}
        sec_name = {s["section_id"]: s["section_name"] for s in sections}
        f_name = {f["faculty_id"]: f["full_name"] for f in faculty}

        print("\n--- PINNED BLOCKS (PRESERVED) ---")
        for p in pinned:
            print(f"[PINNED] {sec_name[p['section_id']]} | {s_code[p['subject_id']]} | {p['day_of_week']} {p['start_time']}-{p['end_time']} | {r_name[p['room_id']]} | {f_name[p['faculty_id']]}")

        print("\n--- AUTO-PLOTTED BLOCKS ---")
        for e in result["entries"]:
            print(f"[AUTO]   {sec_name[e['section_id']]} | {s_code[e['subject_id']]} | {e['day_of_week']} {e['start_time']}-{e['end_time']} | {r_name[e['room_id']]} | {f_name[e['faculty_id']]}")
    else:
        print("Reason:", result.get("reason"))
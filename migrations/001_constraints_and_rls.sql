-- ============================================================================
-- Migration 001: Schedule Constraints, Indexes, Soft-Constraint Columns & RLS
-- ============================================================================

-- 1. Enable btree_gist for exclusion constraints
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- 2. Add Pin & Re-Roll column and default status to 'draft'
ALTER TABLE public.schedule_entry
  ADD COLUMN IF NOT EXISTS is_pinned boolean NOT NULL DEFAULT false;

ALTER TABLE public.schedule_entry
  ALTER COLUMN status SET DEFAULT 'draft';

-- 3. Add soft-constraint columns for OR-Tools Quality of Life rules
ALTER TABLE public.room
  ADD COLUMN IF NOT EXISTS building varchar(100);

ALTER TABLE public.faculty
  ADD COLUMN IF NOT EXISTS preferred_shift varchar(20) DEFAULT 'any';

-- 4. CHECK constraints
ALTER TABLE public.schedule_entry
  ADD CONSTRAINT check_valid_time_range CHECK (end_time > start_time),
  ADD CONSTRAINT check_valid_status CHECK (LOWER(status) IN ('draft', 'published', 'archived', 'cancelled'));

-- 5. Zero-Tolerance Exclusion Constraints (Room, Faculty, Section)
ALTER TABLE public.schedule_entry
  ADD CONSTRAINT no_room_double_booking
  EXCLUDE USING gist (
    term_id WITH =,
    room_id WITH =,
    day_of_week WITH =,
    tsrange(date '2000-01-01' + start_time, date '2000-01-01' + end_time, '[)') WITH &&
  )
  WHERE (LOWER(status) IN ('draft', 'published'));

ALTER TABLE public.schedule_entry
  ADD CONSTRAINT no_faculty_double_booking
  EXCLUDE USING gist (
    term_id WITH =,
    faculty_id WITH =,
    day_of_week WITH =,
    tsrange(date '2000-01-01' + start_time, date '2000-01-01' + end_time, '[)') WITH &&
  )
  WHERE (LOWER(status) IN ('draft', 'published'));

ALTER TABLE public.schedule_entry
  ADD CONSTRAINT no_section_double_booking
  EXCLUDE USING gist (
    term_id WITH =,
    section_id WITH =,
    day_of_week WITH =,
    tsrange(date '2000-01-01' + start_time, date '2000-01-01' + end_time, '[)') WITH &&
  )
  WHERE (LOWER(status) IN ('draft', 'published'));

-- 6. Performance Indexes
CREATE INDEX IF NOT EXISTS idx_schedule_term_status ON public.schedule_entry (term_id, status);
CREATE INDEX IF NOT EXISTS idx_schedule_faculty ON public.schedule_entry (faculty_id);
CREATE INDEX IF NOT EXISTS idx_schedule_room ON public.schedule_entry (room_id);
CREATE INDEX IF NOT EXISTS idx_schedule_section ON public.schedule_entry (section_id);
CREATE INDEX IF NOT EXISTS idx_availability_faculty ON public.faculty_availability (faculty_id);

-- 7. Role-Based RLS Policies (Published-only view for Faculty)
DROP POLICY IF EXISTS "Authenticated users can view schedule_entry" ON public.schedule_entry;
CREATE POLICY "Faculty can view published schedules only" ON public.schedule_entry
FOR SELECT TO authenticated
USING (
  public.get_my_role() IN ('user', 'faculty')
  AND LOWER(status) = 'published'
);

DROP POLICY IF EXISTS "Admin and Superadmin full access on schedule_entry" ON public.schedule_entry;
CREATE POLICY "Admins and Dept Head full access on schedule_entry" ON public.schedule_entry
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));
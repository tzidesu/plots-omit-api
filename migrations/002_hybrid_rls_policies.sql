-- ============================================================================
-- Migration 002: Expand RLS policies for dept_head and faculty roles (Hybrid)
-- ============================================================================

-- 1. Include dept_head in admin full-access policies across supporting tables
DROP POLICY IF EXISTS "Admin and Superadmin full access on faculty" ON public.faculty;
DROP POLICY IF EXISTS "Admins and Dept Head full access on faculty" ON public.faculty;
CREATE POLICY "Admins and Dept Head full access on faculty" ON public.faculty
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on faculty_availability" ON public.faculty_availability;
DROP POLICY IF EXISTS "Admins and Dept Head full access on faculty_availability" ON public.faculty_availability;
CREATE POLICY "Admins and Dept Head full access on faculty_availability" ON public.faculty_availability
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on faculty_specialization" ON public.faculty_specialization;
DROP POLICY IF EXISTS "Admins and Dept Head full access on faculty_specialization" ON public.faculty_specialization;
CREATE POLICY "Admins and Dept Head full access on faculty_specialization" ON public.faculty_specialization
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on room" ON public.room;
DROP POLICY IF EXISTS "Admins and Dept Head full access on room" ON public.room;
CREATE POLICY "Admins and Dept Head full access on room" ON public.room
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on rule" ON public.rule;
DROP POLICY IF EXISTS "Admins and Dept Head full access on rule" ON public.rule;
CREATE POLICY "Admins and Dept Head full access on rule" ON public.rule
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on schedule_request" ON public.schedule_request;
DROP POLICY IF EXISTS "Admins and Dept Head full access on schedule_request" ON public.schedule_request;
CREATE POLICY "Admins and Dept Head full access on schedule_request" ON public.schedule_request
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on schedule_review" ON public.schedule_review;
DROP POLICY IF EXISTS "Admins and Dept Head full access on schedule_review" ON public.schedule_review;
CREATE POLICY "Admins and Dept Head full access on schedule_review" ON public.schedule_review
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on section" ON public.section;
DROP POLICY IF EXISTS "Admins and Dept Head full access on section" ON public.section;
CREATE POLICY "Admins and Dept Head full access on section" ON public.section
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on subject" ON public.subject;
DROP POLICY IF EXISTS "Admins and Dept Head full access on subject" ON public.subject;
CREATE POLICY "Admins and Dept Head full access on subject" ON public.subject
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on term" ON public.term;
DROP POLICY IF EXISTS "Admins and Dept Head full access on term" ON public.term;
CREATE POLICY "Admins and Dept Head full access on term" ON public.term
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

DROP POLICY IF EXISTS "Admin and Superadmin full access on user_account" ON public.user_account;
DROP POLICY IF EXISTS "Admins and Dept Head full access on user_account" ON public.user_account;
CREATE POLICY "Admins and Dept Head full access on user_account" ON public.user_account
FOR ALL TO authenticated
USING (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'))
WITH CHECK (public.get_my_role() IN ('superadmin', 'admin', 'dept_head'));

-- 2. Include 'faculty' alongside 'user' in read-only lookup policies
DROP POLICY IF EXISTS "Authenticated users can view faculty" ON public.faculty;
CREATE POLICY "Authenticated users can view faculty" ON public.faculty
FOR SELECT TO authenticated
USING (public.get_my_role() IN ('user', 'faculty'));

DROP POLICY IF EXISTS "Authenticated users can view faculty_specialization" ON public.faculty_specialization;
CREATE POLICY "Authenticated users can view faculty_specialization" ON public.faculty_specialization
FOR SELECT TO authenticated
USING (public.get_my_role() IN ('user', 'faculty'));

DROP POLICY IF EXISTS "Authenticated users can view room" ON public.room;
CREATE POLICY "Authenticated users can view room" ON public.room
FOR SELECT TO authenticated
USING (public.get_my_role() IN ('user', 'faculty'));

DROP POLICY IF EXISTS "Authenticated users can view rule" ON public.rule;
CREATE POLICY "Authenticated users can view rule" ON public.rule
FOR SELECT TO authenticated
USING (public.get_my_role() IN ('user', 'faculty'));

DROP POLICY IF EXISTS "Authenticated users can view schedule_review" ON public.schedule_review;
CREATE POLICY "Authenticated users can view schedule_review" ON public.schedule_review
FOR SELECT TO authenticated
USING (public.get_my_role() IN ('user', 'faculty'));

DROP POLICY IF EXISTS "Authenticated users can view section" ON public.section;
CREATE POLICY "Authenticated users can view section" ON public.section
FOR SELECT TO authenticated
USING (public.get_my_role() IN ('user', 'faculty'));

DROP POLICY IF EXISTS "Authenticated users can view subject" ON public.subject;
CREATE POLICY "Authenticated users can view subject" ON public.subject
FOR SELECT TO authenticated
USING (public.get_my_role() IN ('user', 'faculty'));

DROP POLICY IF EXISTS "Authenticated users can view term" ON public.term;
CREATE POLICY "Authenticated users can view term" ON public.term
FOR SELECT TO authenticated
USING (public.get_my_role() IN ('user', 'faculty'));

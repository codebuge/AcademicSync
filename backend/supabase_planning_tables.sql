-- Run once in the Supabase SQL editor, before the first student uses the app.
--
-- academic_goals and planned_courses were first created from an early design
-- and do not have the columns the backend uses, so the dashboard, goals,
-- planner and marks pages fail. Stops without changing anything if either
-- table already holds data.
begin;

do $$
begin
    if exists (select 1 from public.academic_goals) or exists (select 1 from public.planned_courses) then
        raise exception 'academic_goals or planned_courses is not empty; migrate the rows first';
    end if;
end $$;

drop index if exists public.academic_goals_one_active_per_student;
alter table public.academic_goals rename column target_cgpa to target_gpa;
alter table public.academic_goals
    drop column goal_type,
    drop column is_active,
    add column target_type text not null check (target_type in ('semester', 'cumulative')),
    add column achieved_at timestamptz;

alter table public.planned_courses rename column expected_semester to semester;
alter table public.planned_courses
    drop constraint planned_courses_status_check,
    drop column course_code,  -- also drops the unique rule that used it
    drop column semester_order,
    drop column difficulty_tag,
    drop column linked_mark_id,
    add column expected_grade_min text,
    add column expected_grade_max text,
    add constraint planned_courses_status_check check (status in ('planned', 'converted_to_real', 'dropped'));

-- The backend has more kinds of notification than the early design listed.
alter table public.notifications drop constraint notifications_type_check;

-- Grading scales may go above 4.0 (an A+ worth 4.33, or a 5.0 scale).
alter table public.gpa_history
    drop constraint gpa_history_gpa_check,
    drop constraint check_cgpa_range,
    add constraint gpa_history_gpa_check check (gpa >= 0),
    add constraint check_cgpa_range check (cgpa_at_time is null or cgpa_at_time >= 0);

commit;

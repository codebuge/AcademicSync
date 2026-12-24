/**
 * Types for the AI Academic Planning & GPA Prediction module.
 *
 * These mirror the backend Pydantic schemas in
 * `backend/app/models/schemas.py` exactly. Keep them in sync — or generate
 * from the FastAPI OpenAPI spec at /api/openapi.json if drift becomes a
 * problem (design.md section 4).
 */

import type { CoursePart } from '@/lib/finalGrade';

export interface CourseImpact {
  course_id: string;
  course_name: string;
  semester: string;
  credit_hours: number;
  grade_points: number;
  letter_grade: string;
  /** CGPA points this course costs versus a perfect record. */
  impact_score: number;
  rationale: string;
}

export type GoalType = 'semester' | 'cumulative';

export interface AcademicGoal {
  id: string;
  student_id: string;
  target_gpa: number;
  target_type: GoalType;
  target_semester: string | null;
  achieved_at: string | null;
  created_at: string;
}

export interface ScenarioResult {
  achievable: boolean;
  already_exceeded: boolean;
  /** null when there are no remaining credit hours to require anything of. */
  required_avg_grade_points: number | null;
  projected_gpa: number;
  assumed_grade_points: number;
}

export interface ProjectionScenarios {
  current_gpa: number;
  target_gpa: number;
  completed_credit_hours: number;
  remaining_credit_hours: number;
  has_remaining_courses: boolean;
  best_case: ScenarioResult;
  expected_case: ScenarioResult;
  worst_case: ScenarioResult;
}

export type PlannedCourseStatus = 'planned' | 'converted_to_real' | 'dropped';

export interface PlannedCourse {
  id: string;
  student_id: string;
  semester: string;
  course_name: string;
  credit_hours: number;
  expected_grade_min: string | null;
  expected_grade_max: string | null;
  status: PlannedCourseStatus;
  parts: CoursePart[];
  created_at: string;
}

export type LoadFlag = 'balanced' | 'heavy' | 'light';

export interface LoadAssessment {
  semester: string;
  planned_credit_hours: number;
  baseline_credit_hours: number;
  /** True when there's no completed semester to compare against. */
  baseline_is_estimated: boolean;
  course_count: number;
  flag: LoadFlag;
}

export interface SimulatedCourse {
  planned_course_id: string;
  course_name: string;
  credit_hours: number;
  hypothetical_grade: string;
  grade_points: number;
}

export interface SimulationResult {
  current_gpa: number;
  projected_gpa: number;
  delta_from_current: number;
  simulated_credit_hours: number;
  courses: SimulatedCourse[];
  /** Ids that weren't the student's own planned courses. */
  ignored_course_ids: string[];
}

export interface SavedPlan {
  id: string;
  student_id: string;
  name: string;
  scenario: Record<string, string>;
  projected_gpa: number | null;
  created_at: string;
}

export type NotificationType =
  | 'add_courses_reminder'
  | 'enter_grades_reminder'
  | 'falling_behind_target'
  | 'milestone_reached'
  | 'target_at_risk'
  | 'academic_probation_warning'
  | 'honors_eligible'
  | 'due_soon';

export interface AppNotification {
  id: string;
  student_id: string;
  type: NotificationType;
  payload: Record<string, unknown> & { message?: string };
  read_at: string | null;
  created_at: string;
}

export interface Recommendation {
  course_id: string;
  course_name: string;
  semester: string;
  priority_rank: number;
  credit_hours: number;
  current_grade_points: number;
  current_letter_grade: string;
  max_grade_points: number;
  /** null when no goal is set, or the course already meets the requirement. */
  points_needed_for_goal: number | null;
  gpa_delta_if_improved: number;
}

export interface CoachAdvice {
  advice: string[];
  /**
   * False means the coach failed closed — every number in `recommendations`
   * is still engine-computed, but no prose was validated, so none is shown.
   */
  source_validated: boolean;
  reason: string | null;
  recommendations: Recommendation[];
}

export interface GpaTrendPoint {
  semester: string;
  gpa: number;
  cumulative_gpa: number;
  credit_hours: number;
}

export interface DashboardSummary {
  current_cgpa: number;
  total_credit_hours: number;
  completed_semesters: number;
  target_gpa: number | null;
  goal_id: string | null;
  projected_graduation_gpa: number | null;
  goal_progress_percent: number | null;
  scenarios: ProjectionScenarios | null;
  gpa_trend: GpaTrendPoint[];
  top_recommendations: Recommendation[];
  unread_notifications: number;
}

/** Letter grades that carry grade points — excluded codes are not offered. */
export const SELECTABLE_GRADES = [
  'A+', 'A', 'A-', 'B+', 'B', 'B-', 'C+', 'C', 'C-', 'D+', 'D', 'D-', 'F',
] as const;

/** Per-semester comparison — GET /api/gpa/history */
export interface SemesterComparison {
  semester: string;
  gpa: number;
  cumulative_gpa: number;
  credit_hours: number;
  course_count: number;
  /** letter grade -> course count */
  grade_distribution: Record<string, number>;
}

export interface GpaHistoryComparison {
  semesters: SemesterComparison[];
  overall_cgpa: number;
  total_credit_hours: number;
  grade_distribution: Record<string, number>;
}

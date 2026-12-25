export type ApiScheduleEntry = {
  day: string;
  period: string;
  start_time: string;
  end_time: string;
  class_id: number;
  class_name: string;
  department: string;
  semester: number;
  subject_id?: number;
  subject_code: string;
  subject_name: string;
  faculty_id?: number;
  faculty_name: string;
  room_id?: number;
  room_name: string;
  room_type: string;
  occurrence: number;
  campus?: string | null;
  building?: string | null;
  combined_group?: string | null;
  elective_basket?: string | null;
  session_key?: string | null;
};

export type ValidationReport = {
  is_valid: boolean;
  total_clashes: number;
  faculty_clashes: number;
  room_clashes: number;
  section_clashes: number;
  eligibility_violations: number;
  rule_violations?: number;
  details: {
    faculty_clashes: string[];
    room_clashes: string[];
    section_clashes: string[];
    eligibility_violations: string[];
    rule_violations?: string[];
  };
  verified: boolean;
  curriculum_gaps?: string[];
};

export type ConstraintCount = { key: string; label: string; count: number };

export type Quality = {
  hard_violations: number;
  soft_penalty: number;
  hard?: ConstraintCount[];
  soft: ConstraintCount[];
  seat_use_percent: number | null;
  rooms_used: number;
  rooms_available: number;
};

/** A generated timetable, as returned by a job or stored as a draft. */
export type TimetableDocument = GenerateResponse & {
  draft_id?: number;
  title?: string;
  algorithm?: string;
  algorithm_name?: string;
  quality?: Quality;
  class_id?: number | null;
  department?: string | null;
  semester?: number | null;
  edited?: boolean;
};

export type Job<Result = TimetableDocument> = {
  id: string;
  kind: "generate" | "compare";
  status: "queued" | "running" | "done" | "failed";
  phase: string;
  elapsed_seconds: number;
  budget_seconds: number;
  hard_violations: number | null;
  soft_penalty: number | null;
  history: [number, number, number][];
  result: Result | null;
  error: string | null;
};

export type DraftSummary = {
  id: number;
  title: string;
  updated_at: string;
  sections: number;
  sessions: number;
  soft_penalty: number | null;
  algorithm_name: string | null;
  is_valid: boolean | null;
};

export type MoveOption = {
  day: string;
  start_time: string;
  end_time: string;
  is_current: boolean;
  allowed: boolean;
  reasons: string[];
  rooms: string[];
};

export type MoveOptions = {
  session_key: string;
  subject_code: string;
  subject_name: string;
  sections: string[];
  faculty: string[];
  periods: number;
  grid: { start_time: string; end_time: string }[];
  options: MoveOption[];
  rooms: { id: number; name: string; capacity: number; campus: string | null; is_current: boolean }[];
};

export type AlgorithmInfo = {
  key: string;
  name: string;
  kind: "proposed" | "exact" | "baseline";
  description: string;
};

export type LiveTimetable = {
  status: "success" | "not_published";
  schedule: ApiScheduleEntry[];
  version: number | null;
  title: string | null;
  published_at: string | null;
  effective_from?: string | null;
};

export type Term = {
  id: number;
  name: string;
  start_date: string;
  end_date: string;
  holidays: string[];
  is_current: boolean;
};

export type GenerateResponse = {
  status: string;
  solver_status: "optimal" | "feasible";
  solve_time_seconds?: number;
  required_sessions_count?: number;
  scheduled_sessions_count?: number;
  scope: string;
  working_hours: string;
  scheduled_span?: string;
  configuration_status?: "saved" | "fallback" | "custom_request" | "mixed";
  is_custom_configured?: boolean;
  configured_semesters?: number[];
  unconfigured_semesters?: number[];
  sections_scheduled: number;
  weekly_sessions_scheduled: number;
  schedule: ApiScheduleEntry[];
  notes: string[];
  validation?: ValidationReport;
};

export type ScheduleEntry = {
  day: string;
  period: number;
  periodName: string;
  startTime: string;
  endTime: string;
  subject: string;
  faculty: string;
  room: string;
  type: "Lecture" | "Lab" | "Tutorial";
  className: string;
  subjectCode: string;
  department?: string;
  semester?: number;
};

export type Section = {
  id: number;
  name: string;
  department: string;
  academic_year: number;
  semester: number;
  student_count?: number | null;
  campus?: string | null;
  is_active: boolean;
  offerings_count?: number;
};

export type Subject = {
  id: number;
  code: string;
  name: string;
  department: string;
  qualifications_count?: number;
  offerings_count?: number;
};

export type Room = {
  id: number;
  name: string;
  room_type: "classroom" | "lab" | "lecture_hall" | string;
  capacity: number;
  building?: string | null;
  campus?: string | null;
  is_active: boolean;
};

export type CourseOffering = {
  id: number;
  class_id: number;
  class_name?: string;
  department?: string;
  semester?: number;
  subject_id: number;
  subject_code?: string;
  subject_name?: string;
  faculty_id: number;
  faculty_name?: string;
  weekly_periods: number;
  requires_lab: boolean;
  session_length?: number | null;
  combined_group?: string | null;
  elective_basket?: string | null;
  expected_students?: number | null;
};

export type FacultyMember = {
  id: number;
  employee_id: string;
  name: string;
  email: string;
  department: string;
  is_active: boolean;
  weekly_workload: number;
  max_periods_per_day?: number | null;
  max_periods_per_week?: number | null;
  qualifications: {
    subject_id: number;
    code: string;
    name: string;
    department: string;
  }[];
};

export type FacultySubjectMapping = {
  id: number;
  faculty_id: number;
  faculty_name?: string;
  employee_id?: string;
  subject_id: number;
  subject_code?: string;
  subject_name?: string;
};

export type AcademicOverview = {
  sections_count: number;
  active_sections_count: number;
  subjects_count: number;
  faculty_count: number;
  active_faculty_count: number;
  rooms_count: number;
  classrooms_count: number;
  labs_count: number;
  qualifications_count: number;
  offerings_count: number;
  departments: string[];
  ready_for_scheduling: boolean;
  readiness_details: string[];
};

export type CsvImportPreviewResult = {
  entity: string;
  total_rows: number;
  valid_count: number;
  invalid_count: number;
  valid_rows: Array<{
    row: number;
    model_data: Record<string, unknown>;
    display?: Record<string, unknown>;
  }>;
  invalid_rows: Array<{
    row: number;
    data: Record<string, unknown>;
    errors: string[];
  }>;
  can_import: boolean;
  summary: string;
};

export type User = {
  id: string; // 26-character ULID
  id_str?: string;
  email: string;
  role: "admin" | "faculty" | "student";
  name?: string | null;
  is_active?: boolean;
  created_at?: string | null;
  updated_at?: string | null;
};

export type SystemStatus = {
  status: string;
  service: string;
  version: string;
  timestamp: string;
  database: {
    connected: boolean;
    engine: string;
  };
  password_policy: {
    min_length: number;
    hashing_algorithm: string;
    enforced_roles: string[];
  };
  analytics: {
    total_users: number;
    admins: number;
    faculty_users: number;
    student_users: number;
    sections: number;
    subjects: number;
    faculty_members: number;
    rooms: number;
    course_offerings: number;
    timetable_configs: number;
    published_timetables: number;
  };
};

export type AuthLoginResponse = {
  status: string;
  message: string;
  user: User;
  target_dashboard: string;
};

export type FacultyAvailability = {
  id: number;
  faculty_id: number;
  faculty_name?: string;
  employee_id?: string;
  day: string;
  start_time: string;
  end_time: string;
  is_available: boolean;
  reason?: string | null;
};

export type PublishedTimetable = {
  id: number;
  title: string;
  version: number;
  scope: string;
  class_id?: number | null;
  department?: string | null;
  semester?: number | null;
  working_hours: string;
  solver_status: string;
  solve_time_seconds?: number | null;
  sections_scheduled: number;
  weekly_sessions_scheduled: number;
  is_active: boolean;
  published_by?: string | null;
  algorithm?: string | null;
  quality?: Quality | null;
  effective_from?: string | null;
  effective_to?: string | null;
  created_at: string;
  schedule?: ApiScheduleEntry[];
};


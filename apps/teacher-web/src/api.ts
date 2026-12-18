const API_BASE_URL = "http://127.0.0.1:8000";
const TOKEN_STORAGE_KEY = "arcova_teacher_token";

export interface UserInstitutionSummary {
  institution_id: string;
  institution_name: string;
  institution_code: string;
  role_label: string | null;
}

export interface UserMe {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  roles: string[];
  institutions: UserInstitutionSummary[];
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_minutes: number;
  user: UserMe;
}

export interface TeacherOverviewResponse {
  total_assigned_students: number;
  active_students: number;
  assigned_courses: number;
  average_course_completion_percent: number;
  average_assessment_score_percent: number;
  students_needing_attention: number;
  last_updated: string;
}

export interface TeacherCourseSummary {
  id: string;
  institution_id: string;
  title: string;
  description: string | null;
  status: string;
  published_at: string | null;
  assigned_students: number;
  total_lessons: number;
  average_completion_percent: number;
  average_score_percent: number | null;
}

export interface LessonPerformanceItem {
  lesson_id: string;
  title: string;
  sequence_index: number;
  completed_students: number;
  completion_percent: number;
  average_assessment_score_percent: number | null;
}

export interface TeacherCoursePerformanceResponse {
  course_id: string;
  course_title: string;
  assigned_students: number;
  average_completion_percent: number;
  average_score_percent: number | null;
  lessons: LessonPerformanceItem[];
  last_updated: string;
}

export interface TeacherStudentSummary {
  student_id: string;
  full_name: string;
  email: string;
  institution_identifier: string | null;
  courses_assigned: number;
  completed_lessons: number;
  average_completion_percent: number;
  average_assessment_score_percent: number | null;
  last_activity_at: string | null;
  status: string;
}

export interface StudentCourseProgressItem {
  course_id: string;
  course_title: string;
  completed_lessons: number;
  total_lessons: number;
  progress_percent: number;
}

export interface StudentAssessmentAttemptItem {
  attempt_id: string;
  assessment_id: string;
  assessment_title: string;
  lesson_id: string | null;
  score: number;
  max_score: number;
  score_percent: number;
  submitted_at: string;
}

export interface TeacherStudentPerformanceResponse {
  student_id: string;
  full_name: string;
  email: string;
  institution_identifier: string | null;
  courses: StudentCourseProgressItem[];
  assessment_attempts: StudentAssessmentAttemptItem[];
  last_activity_at: string | null;
  last_updated: string;
}

export interface TeacherAssessmentResultItem {
  attempt_id: string;
  student_id: string;
  student_name: string;
  course_id: string;
  assessment_id: string;
  assessment_title: string;
  score: number;
  max_score: number;
  score_percent: number;
  submitted_at: string;
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, token);
}

export function clearStoredToken(): void {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
}

function buildQuery(params: Record<string, string | undefined>): string {
  const usp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v) usp.set(k, v);
  }
  const qs = usp.toString();
  return qs ? `?${qs}` : "";
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };

  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errData = await response.json();
      if (typeof errData.detail === "string") {
        message = errData.detail;
      } else if (Array.isArray(errData.detail) && errData.detail.length > 0) {
        message = errData.detail[0]?.msg ?? message;
      }
    } catch {
      // keep default message
    }
    throw new Error(message);
  }

  return (await response.json()) as T;
}

export async function login(email: string, password: string): Promise<TokenResponse> {
  const data = await request<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  setStoredToken(data.access_token);
  return data;
}

export async function fetchMe(): Promise<UserMe> {
  return request<UserMe>("/auth/me");
}

export async function fetchTeacherOverview(
  dateFrom?: string,
  dateTo?: string
): Promise<TeacherOverviewResponse> {
  const qs = buildQuery({ date_from: dateFrom, date_to: dateTo });
  return request<TeacherOverviewResponse>(`/teacher/dashboard/overview${qs}`);
}

export async function fetchTeacherCourses(): Promise<TeacherCourseSummary[]> {
  return request<TeacherCourseSummary[]>("/teacher/courses");
}

export async function fetchTeacherCoursePerformance(
  courseId: string
): Promise<TeacherCoursePerformanceResponse> {
  return request<TeacherCoursePerformanceResponse>(
    `/teacher/courses/${courseId}/performance`
  );
}

export async function fetchTeacherStudents(
  dateFrom?: string,
  dateTo?: string
): Promise<TeacherStudentSummary[]> {
  const qs = buildQuery({ date_from: dateFrom, date_to: dateTo });
  return request<TeacherStudentSummary[]>(`/teacher/students${qs}`);
}

export async function fetchTeacherStudentPerformance(
  studentId: string,
  dateFrom?: string,
  dateTo?: string
): Promise<TeacherStudentPerformanceResponse> {
  const qs = buildQuery({ date_from: dateFrom, date_to: dateTo });
  return request<TeacherStudentPerformanceResponse>(
    `/teacher/students/${studentId}/performance${qs}`
  );
}

export async function fetchTeacherAssessmentResults(
  courseId?: string,
  dateFrom?: string,
  dateTo?: string
): Promise<TeacherAssessmentResultItem[]> {
  const qs = buildQuery({
    course_id: courseId,
    date_from: dateFrom,
    date_to: dateTo,
  });
  return request<TeacherAssessmentResultItem[]>(
    `/teacher/reports/assessment-results${qs}`
  );
}
const API_BASE_URL = "http://127.0.0.1:8000";
const TOKEN_STORAGE_KEY = "arcova_student_token";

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

export interface LessonSummary {
  id: string;
  course_id: string;
  module_id: string;
  title: string;
  summary: string | null;
  sequence_index: number;
  target_duration_ms: number | null;
  audio_asset_key: string | null;
  video_asset_key: string | null;
  subtitle_asset_key: string | null;
  is_completed: boolean;
}

export interface ModuleWithLessons {
  id: string;
  course_id: string;
  title: string;
  sequence_index: number;
  lessons: LessonSummary[];
}

export interface CourseSummary {
  id: string;
  institution_id: string;
  title: string;
  description: string | null;
  status: string;
  published_at: string | null;
  total_lessons: number;
  completed_lessons: number;
  progress_percent: number;
}

export interface CourseDetail {
  id: string;
  institution_id: string;
  title: string;
  description: string | null;
  status: string;
  published_at: string | null;
  modules: ModuleWithLessons[];
  progress_percent: number;
}

export interface ScenePublic {
  id: string;
  scene_id: string;
  sequence_index: number;
  narration_text: string;
  target_duration_ms: number | null;
  duration_ms: number | null;
  audio_url: string | null;
  video_url: string | null;
  subtitle_url: string | null;
  word_timings_url: string | null;
  source_refs: unknown[] | null;
}

export interface LessonDetail {
  id: string;
  course_id: string;
  module_id: string;
  title: string;
  summary: string | null;
  sequence_index: number;
  target_duration_ms: number | null;
  audio_asset_key: string | null;
  video_asset_key: string | null;
  subtitle_asset_key: string | null;

  learning_objective: string | null;
  worked_example: string | null;
  recap_text: string | null;
  xp_reward: number;
  audio_url: string | null;
  video_url: string | null;
  subtitle_url: string | null;
  scenes: ScenePublic[];

  is_completed: boolean;
  progress_percent: number;
  completed_at: string | null;
  assessments: string[];
}

export interface LessonCompleteResponse {
  lesson_id: string;
  course_id: string;
  status: string;
  progress_percent: number;
  completed_at: string | null;
  xp_awarded: number;
  total_xp: number;
}

export interface QuestionPublic {
  id: string;
  sequence_index: number;
  prompt: string;
  question_type: string;
  options_json: string[] | null;
  points: number;
  hint: string | null;
}

export interface AssessmentDetail {
  id: string;
  course_id: string;
  lesson_id: string | null;
  title: string;
  max_score: number;
  questions: QuestionPublic[];
}

export interface AnswerSubmission {
  question_id: string;
  response_text: string;
}

export interface AssessmentSubmitRequest {
  answers: AnswerSubmission[];
}

export interface AnswerResult {
  question_id: string;
  response_text: string;
  is_correct: boolean;
  points_earned: number;
  correct_answer: string;
  explanation: string | null;
}

export interface AssessmentSubmitResponse {
  attempt_id: string;
  assessment_id: string;
  score: number;
  max_score: number;
  submitted_at: string;
  results: AnswerResult[];
  xp_awarded: number;
  total_xp: number;
}

export interface StudentResultItem {
  attempt_id: string;
  assessment_id: string;
  assessment_title: string;
  course_id: string;
  lesson_id: string | null;
  score: number;
  max_score: number;
  submitted_at: string;
}

// Stage 2: Home / Practice / Rewards / Profile

export interface HomeCourseProgressItem {
  course_id: string;
  course_title: string;
  total_lessons: number;
  completed_lessons: number;
  progress_percent: number;
  next_lesson_id: string | null;
  next_lesson_title: string | null;
}

export interface StudentHomeResponse {
  student_name: string;
  daily_xp_goal: number;
  xp_earned_today: number;
  total_xp: number;
  current_streak: number;
  continue_course_id: string | null;
  continue_course_title: string | null;
  continue_lesson_id: string | null;
  continue_lesson_title: string | null;
  courses: HomeCourseProgressItem[];
}

export interface PracticeItem {
  assessment_id: string;
  assessment_title: string;
  course_id: string;
  course_title: string;
  lesson_id: string | null;
  lesson_title: string | null;
  question_count: number;
  max_score: number;
  attempts_count: number;
  best_score: number | null;
  latest_score: number | null;
}

export interface PracticeResponse {
  items: PracticeItem[];
}

export interface XpLedgerItem {
  id: string;
  rule_code: string;
  points: number;
  course_id: string | null;
  lesson_id: string | null;
  assessment_id: string | null;
  payload_json: Record<string, unknown> | null;
  created_at: string;
}

export interface StudentBadgeItem {
  badge_id: string;
  code: string;
  title: string;
  description: string | null;
  icon: string | null;
  awarded_at: string;
}

export interface RewardsResponse {
  total_xp: number;
  daily_xp_goal: number;
  xp_earned_today: number;
  rank_title: string;
  rank_level: number;
  next_rank_title: string | null;
  next_rank_xp: number | null;
  xp_to_next_rank: number | null;
  current_streak: number;
  longest_streak: number;
  alby_stage: string;
  badges: StudentBadgeItem[];
  recent_xp: XpLedgerItem[];
}

export interface ProfileInstitutionItem {
  institution_id: string;
  institution_name: string;
  institution_code: string;
  role_label: string | null;
}

export interface StudentProfileResponse {
  id: string;
  email: string;
  full_name: string;
  institution_identifier: string | null;
  member_since: string;
  roles: string[];
  institutions: ProfileInstitutionItem[];
  total_xp: number;
  lessons_completed: number;
  assessments_taken: number;
  recent_results: StudentResultItem[];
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

export async function fetchStudentCourses(): Promise<CourseSummary[]> {
  return request<CourseSummary[]>("/student/courses");
}

export async function fetchStudentCourse(courseId: string): Promise<CourseDetail> {
  return request<CourseDetail>(`/student/courses/${courseId}`);
}

export async function fetchStudentLesson(lessonId: string): Promise<LessonDetail> {
  return request<LessonDetail>(`/student/lessons/${lessonId}`);
}

export async function completeStudentLesson(
  lessonId: string
): Promise<LessonCompleteResponse> {
  return request<LessonCompleteResponse>(`/student/lessons/${lessonId}/complete`, {
    method: "POST",
  });
}

export async function fetchStudentAssessment(
  assessmentId: string
): Promise<AssessmentDetail> {
  return request<AssessmentDetail>(`/student/assessments/${assessmentId}`);
}

export async function submitStudentAssessment(
  assessmentId: string,
  payload: AssessmentSubmitRequest
): Promise<AssessmentSubmitResponse> {
  return request<AssessmentSubmitResponse>(
    `/student/assessments/${assessmentId}/submit`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export async function fetchStudentResults(): Promise<StudentResultItem[]> {
  return request<StudentResultItem[]>("/student/results");
}

export async function fetchStudentHome(): Promise<StudentHomeResponse> {
  return request<StudentHomeResponse>("/student/home");
}

export async function fetchStudentPractice(): Promise<PracticeResponse> {
  return request<PracticeResponse>("/student/practice");
}

export async function fetchStudentRewards(): Promise<RewardsResponse> {
  return request<RewardsResponse>("/student/rewards");
}

export async function fetchStudentProfile(): Promise<StudentProfileResponse> {
  return request<StudentProfileResponse>("/student/profile");
}
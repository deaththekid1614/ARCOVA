const API_BASE_URL = "http://127.0.0.1:8000";
const TOKEN_STORAGE_KEY = "arcova_developer_token";

export interface UserMe {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  mfa_enabled: boolean;
  roles: string[];
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in_minutes: number;
  user: UserMe;
}

export interface SourceDocumentSummary {
  id: string;
  institution_id: string | null;
  uploaded_by_id: string | null;
  course_id: string | null;
  original_filename: string;
  file_type: string;
  file_size_bytes: number;
  checksum_sha256: string;
  storage_key: string;
  module_title: string;
  subject: string | null;
  language: string;
  target_student_level: string | null;
  teacher_contact_email: string | null;
  copyright_confirmed: boolean;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface SourceReferenceItem {
  id: string;
  ref_type: string;
  ref_label: string;
  excerpt: string | null;
  sequence_index: number;
}

export interface DocumentExtractionResponse {
  id: string;
  source_document_id: string;
  status: string;
  raw_text: string | null;
  structure_json: Record<string, unknown> | null;
  page_count: number | null;
  slide_count: number | null;
  created_at: string;
  references: SourceReferenceItem[];
}

export interface UploadModuleResponse {
  source_document: SourceDocumentSummary;
  job_id: string | null;
  message: string;
}

export interface GenerationAttemptItem {
  id: string;
  attempt_number: number;
  stage: string;
  status: string;
  error_message: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface GenerationJobEventItem {
  id: string;
  from_status: string | null;
  to_status: string;
  stage: string | null;
  actor_id: string | null;
  message: string | null;
  payload_json: Record<string, unknown> | null;
  created_at: string;
}

export interface GenerationJobSummary {
  id: string;
  source_document_id: string;
  institution_id: string | null;
  created_by_id: string | null;
  course_id: string | null;
  status: string;
  current_stage: string | null;
  error_message: string | null;
  attempt_count: number;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface AudioQaItem {
  code: string;
  passed: boolean;
  message: string;
  scene_id: string | null;
}

export interface GenerationJobDetail {
  job: GenerationJobSummary;
  events: GenerationJobEventItem[];
  attempts: GenerationAttemptItem[];
  quality_checks: { code: string; passed: boolean; message: string }[];
  audio_qa: AudioQaItem[];
  assembly: Record<string, unknown> | null;
  telemetry: Record<string, unknown> | null;
}

export interface StartJobResponse {
  job: GenerationJobSummary;
  message: string;
}

export interface ProcessStuckResponse {
  processed: number;
  job_ids: string[];
  message: string;
}

export interface DeveloperSceneItem {
  id: string;
  scene_id: string;
  sequence_index: number;
  narration_text: string;
  target_duration_ms: number | null;
  duration_ms: number | null;
  voice_asset_key: string | null;
  visual_asset_key: string | null;
  subtitle_asset_key: string | null;
  word_timings_key: string | null;
  source_refs: unknown[] | null;
  audio_provider: string | null;
  audio_model: string | null;
  audio_cache_key: string | null;
  audio_url: string | null;
  video_url: string | null;
  subtitle_url: string | null;
  audio_qa: AudioQaItem[];
  director_metadata: Record<string, unknown> | null;
}

export interface DeveloperQuestionItem {
  id: string;
  sequence_index: number;
  prompt: string;
  question_type: string;
  correct_answer: string;
  points: number;
  hint: string | null;
  explanation: string | null;
}

export interface DeveloperAssessmentItem {
  id: string;
  title: string;
  max_score: number;
  questions: DeveloperQuestionItem[];
}

export interface DeveloperLessonItem {
  id: string;
  module_id: string;
  title: string;
  summary: string | null;
  sequence_index: number;
  learning_objective: string | null;
  worked_example: string | null;
  recap_text: string | null;
  xp_reward: number;
  audio_asset_key: string | null;
  video_asset_key: string | null;
  subtitle_asset_key: string | null;
  video_url: string | null;
  subtitle_url: string | null;
  scenes: DeveloperSceneItem[];
  assessments: DeveloperAssessmentItem[];
}

export interface DeveloperModuleItem {
  id: string;
  title: string;
  sequence_index: number;
  lessons: DeveloperLessonItem[];
}

export interface DeveloperCoursePreviewResponse {
  id: string;
  institution_id: string;
  title: string;
  description: string | null;
  status: string;
  published_at: string | null;
  modules: DeveloperModuleItem[];
  latest_review_decision: string | null;
  latest_review_notes: string | null;
  latest_review_at: string | null;
  latest_job_status: string | null;
}

export interface DeveloperCourseListItem {
  id: string;
  institution_id: string;
  title: string;
  description: string | null;
  status: string;
  published_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  module_count: number;
  lesson_count: number;
  assigned_teachers_count: number;
  enrolled_students_count: number;
  latest_review_decision: string | null;
  latest_review_notes: string | null;
  latest_review_at: string | null;
  latest_job_status: string | null;
}

export interface AssignedTeacherItem {
  assignment_id: string;
  teacher_id: string;
  email: string;
  full_name: string;
  institution_id: string;
  class_id: string | null;
  created_at: string;
}

export interface EnrolledStudentItem {
  enrollment_id: string;
  student_id: string;
  email: string;
  full_name: string;
  institution_identifier: string | null;
  institution_id: string;
  class_id: string | null;
  status: string;
  enrolled_at: string;
}

export interface DeveloperCourseAccessResponse {
  course_id: string;
  course_title: string;
  course_status: string;
  teachers: AssignedTeacherItem[];
  students: EnrolledStudentItem[];
}

export interface AccessRemovalResponse {
  removed: boolean;
  message: string;
}

export interface RegenerateSceneAudioResponse {
  scene_row_id: string;
  scene_id: string;
  duration_ms: number | null;
  voice_asset_key: string | null;
  subtitle_asset_key: string | null;
  word_timings_key: string | null;
  visual_asset_key: string | null;
  audio_cache_key: string | null;
  audio_qa: AudioQaItem[];
  message: string;
}

export interface RegenerateSceneVisualResponse {
  scene_row_id: string;
  scene_id: string;
  visual_asset_key: string;
  video_url: string | null;
  duration_ms: number;
  checksum_sha256: string;
  cached: boolean;
  message: string;
}

export interface ReviewDecisionResponse {
  review_id: string;
  course_id: string;
  job_id: string | null;
  decision: string;
  course_status: string;
  message: string;
}

export interface PublishActionResponse {
  course_id: string;
  status: string;
  message: string;
}

export interface AssignTeacherResponse {
  assignment_id: string;
  teacher_id: string;
  course_id: string;
  message: string;
}

export interface EnrollStudentResponse {
  enrollment_id: string;
  student_id: string;
  course_id: string;
  message: string;
}

export interface AuditLogItem {
  id: string;
  actor_id: string | null;
  action: string;
  entity_type: string;
  entity_id: string | null;
  metadata_json: Record<string, unknown> | null;
  created_at: string;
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

  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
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
      // keep default
    }
    throw new Error(message);
  }

  return (await response.json()) as T;
}

export async function loginOperator(
  email: string,
  password: string,
  otpCode: string
): Promise<TokenResponse> {
  const data = await request<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password, otp_code: otpCode }),
  });
  setStoredToken(data.access_token);
  return data;
}

export async function fetchMe(): Promise<UserMe> {
  return request<UserMe>("/auth/me");
}

export async function uploadSourceModule(params: {
  file: File;
  moduleTitle: string;
  subject?: string;
  language?: string;
  targetStudentLevel?: string;
  teacherContactEmail?: string;
  copyrightConfirmed: boolean;
  institutionId?: string;
  startJob?: boolean;
}): Promise<UploadModuleResponse> {
  const fd = new FormData();
  fd.append("file", params.file);
  fd.append("module_title", params.moduleTitle);
  if (params.subject) fd.append("subject", params.subject);
  fd.append("language", params.language || "en");
  if (params.targetStudentLevel) fd.append("target_student_level", params.targetStudentLevel);
  if (params.teacherContactEmail) fd.append("teacher_contact_email", params.teacherContactEmail);
  fd.append("copyright_confirmed", String(params.copyrightConfirmed));
  if (params.institutionId) fd.append("institution_id", params.institutionId);
  fd.append("start_job", String(params.startJob ?? true));

  return request<UploadModuleResponse>("/developer/sources/upload", {
    method: "POST",
    body: fd,
  });
}

export async function listSources(): Promise<SourceDocumentSummary[]> {
  return request<SourceDocumentSummary[]>("/developer/sources");
}

export async function getSourceDetail(sourceId: string): Promise<{
  source_document: SourceDocumentSummary;
  extraction: DocumentExtractionResponse | null;
}> {
  return request(`/developer/sources/${sourceId}`);
}

export async function processStuckJobs(): Promise<ProcessStuckResponse> {
  return request<ProcessStuckResponse>("/developer/jobs/process-stuck", {
    method: "POST",
  });
}

export async function listJobs(): Promise<GenerationJobSummary[]> {
  return request<GenerationJobSummary[]>("/developer/jobs");
}

export async function getJobDetail(jobId: string): Promise<GenerationJobDetail> {
  return request<GenerationJobDetail>(`/developer/jobs/${jobId}`);
}

export async function deleteGenerationJob(jobId: string): Promise<{ message: string }> {
  return request<{ message: string }>(`/developer/jobs/${jobId}`, { method: "DELETE" });
}

export async function startJob(jobId: string): Promise<StartJobResponse> {
  return request<StartJobResponse>(`/developer/jobs/${jobId}/start`, { method: "POST" });
}

export async function retryJob(jobId: string): Promise<StartJobResponse> {
  return request<StartJobResponse>(`/developer/jobs/${jobId}/retry`, { method: "POST" });
}

export async function listDeveloperCourses(): Promise<DeveloperCourseListItem[]> {
  return request<DeveloperCourseListItem[]>("/developer/courses");
}

export async function previewCourse(courseId: string): Promise<DeveloperCoursePreviewResponse> {
  return request<DeveloperCoursePreviewResponse>(`/developer/courses/${courseId}/preview`);
}

export async function updateLesson(
  lessonId: string,
  payload: Partial<{
    title: string;
    summary: string;
    learning_objective: string;
    worked_example: string;
    recap_text: string;
    xp_reward: number;
  }>
): Promise<DeveloperLessonItem> {
  return request<DeveloperLessonItem>(`/developer/lessons/${lessonId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function updateScene(
  sceneRowId: string,
  payload: { narration_text: string }
): Promise<DeveloperSceneItem> {
  return request<DeveloperSceneItem>(`/developer/scenes/${sceneRowId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function regenerateSceneAudio(
  sceneRowId: string
): Promise<RegenerateSceneAudioResponse> {
  return request<RegenerateSceneAudioResponse>(
    `/developer/scenes/${sceneRowId}/regenerate-audio`,
    { method: "POST" }
  );
}

export async function regenerateSceneVisual(
  sceneRowId: string
): Promise<RegenerateSceneVisualResponse> {
  return request<RegenerateSceneVisualResponse>(
    `/developer/scenes/${sceneRowId}/regenerate-visual`,
    { method: "POST" }
  );
}

export async function updateQuestion(
  questionId: string,
  payload: Partial<{
    prompt: string;
    correct_answer: string;
    hint: string;
    explanation: string;
    points: number;
  }>
): Promise<DeveloperQuestionItem> {
  return request<DeveloperQuestionItem>(`/developer/questions/${questionId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function reviewCourse(
  courseId: string,
  decision: "approved" | "rejected" | "needs_regeneration",
  notes?: string
): Promise<ReviewDecisionResponse> {
  return request<ReviewDecisionResponse>(`/developer/courses/${courseId}/review`, {
    method: "POST",
    body: JSON.stringify({ decision, notes }),
  });
}

export async function publishCourse(courseId: string): Promise<PublishActionResponse> {
  return request<PublishActionResponse>(`/developer/courses/${courseId}/publish`, {
    method: "POST",
  });
}

export async function unpublishCourse(courseId: string): Promise<PublishActionResponse> {
  return request<PublishActionResponse>(`/developer/courses/${courseId}/unpublish`, {
    method: "POST",
  });
}

export async function archiveCourse(courseId: string): Promise<PublishActionResponse> {
  return request<PublishActionResponse>(`/developer/courses/${courseId}/archive`, {
    method: "POST",
  });
}

export async function assignTeacher(
  courseId: string,
  teacherEmail: string
): Promise<AssignTeacherResponse> {
  return request<AssignTeacherResponse>(`/developer/courses/${courseId}/assign-teacher`, {
    method: "POST",
    body: JSON.stringify({ teacher_email: teacherEmail }),
  });
}

export async function unassignTeacher(
  courseId: string,
  assignmentId: string
): Promise<AccessRemovalResponse> {
  return request<AccessRemovalResponse>(
    `/developer/courses/${courseId}/assign-teacher/${assignmentId}`,
    { method: "DELETE" }
  );
}

export async function enrollStudent(
  courseId: string,
  studentEmail: string
): Promise<EnrollStudentResponse> {
  return request<EnrollStudentResponse>(`/developer/courses/${courseId}/enroll-student`, {
    method: "POST",
    body: JSON.stringify({ student_email: studentEmail }),
  });
}

export async function unenrollStudent(
  courseId: string,
  enrollmentId: string
): Promise<AccessRemovalResponse> {
  return request<AccessRemovalResponse>(
    `/developer/courses/${courseId}/enroll-student/${enrollmentId}`,
    { method: "DELETE" }
  );
}

export async function getCourseAccess(
  courseId: string
): Promise<DeveloperCourseAccessResponse> {
  return request<DeveloperCourseAccessResponse>(`/developer/courses/${courseId}/access`);
}

export async function fetchAuditLogs(limit = 100): Promise<AuditLogItem[]> {
  return request<AuditLogItem[]>(`/developer/audit-logs?limit=${limit}`);
}

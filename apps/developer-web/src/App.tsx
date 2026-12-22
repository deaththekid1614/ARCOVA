import { FormEvent, useEffect, useRef, useState } from "react";
import {
  archiveCourse,
  assignTeacher,
  AudioQaItem,
  AuditLogItem,
  clearStoredToken,
  DeveloperCourseAccessResponse,
  DeveloperCourseListItem,
  DeveloperCoursePreviewResponse,
  DeveloperLessonItem,
  DeveloperQuestionItem,
  DeveloperSceneItem,
  enrollStudent,
  fetchAuditLogs,
  fetchMe,
  GenerationJobDetail,
  GenerationJobSummary,
  getCourseAccess,
  getJobDetail,
  getSourceDetail,
  getStoredToken,
  listDeveloperCourses,
  listJobs,
  listSources,
  loginOperator,
  previewCourse,
  publishCourse,
  regenerateSceneAudio,
  retryJob,
  reviewCourse,
  SourceDocumentSummary,
  startJob,
  unassignTeacher,
  unenrollStudent,
  unpublishCourse,
  updateLesson,
  updateQuestion,
  updateScene,
  uploadSourceModule,
  UserMe,
} from "./api";

type TabKey = "upload" | "jobs" | "courses" | "audit";

const DEV_ROLES = ["developer_operator", "platform_admin", "platform_owner"];

function statusPillClass(status: string): string {
  if (["published", "approved", "awaiting_review", "completed", "active"].includes(status))
    return "pill pill-ok";
  if (["failed", "rejected", "archived", "inactive"].includes(status)) return "pill pill-danger";
  if (["needs_regeneration", "quality_check", "assembling", "draft"].includes(status))
    return "pill pill-warn";
  if (
    [
      "extracting",
      "planning",
      "generating_voice_and_visuals",
      "validating",
      "received",
      "uploaded",
    ].includes(status)
  )
    return "pill pill-info";
  return "pill";
}

export default function App() {
  const [user, setUser] = useState<UserMe | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);

  // Login
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loginBusy, setLoginBusy] = useState(false);

  // Shell
  const [tab, setTab] = useState<TabKey>("upload");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Upload & sources
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [moduleTitle, setModuleTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [language, setLanguage] = useState("en");
  const [targetLevel, setTargetLevel] = useState("beginner");
  const [teacherEmail, setTeacherEmail] = useState("teacher1@arcova.edu");
  const [copyrightConfirmed, setCopyrightConfirmed] = useState(false);
  const [startJobImmediately, setStartJobImmediately] = useState(true);
  const [sources, setSources] = useState<SourceDocumentSummary[]>([]);
  const [selectedSourceDetail, setSelectedSourceDetail] = useState<{
    source_document: SourceDocumentSummary;
    extraction: {
      raw_text: string | null;
      page_count: number | null;
      slide_count: number | null;
      references: { id: string; ref_label: string; excerpt: string | null }[];
    } | null;
  } | null>(null);

  // Jobs
  const [jobs, setJobs] = useState<GenerationJobSummary[]>([]);
  const [selectedJob, setSelectedJob] = useState<GenerationJobDetail | null>(null);

  // Courses
  const [courses, setCourses] = useState<DeveloperCourseListItem[]>([]);
  const [selectedCourse, setSelectedCourse] = useState<DeveloperCoursePreviewResponse | null>(null);
  const [courseAccess, setCourseAccess] = useState<DeveloperCourseAccessResponse | null>(null);
  const [assignEmail, setAssignEmail] = useState("teacher1@arcova.edu");
  const [enrollEmail, setEnrollEmail] = useState("student1@arcova.edu");
  const [lessonEditDraft, setLessonEditDraft] = useState<
    Record<string, { title: string; xp_reward: number; summary: string }>
  >({});
  const [sceneDraft, setSceneDraft] = useState<Record<string, string>>({});
  const [questionDraft, setQuestionDraft] = useState<
    Record<string, { prompt: string; correct_answer: string; hint: string; explanation: string }>
  >({});
  const [reviewNotes, setReviewNotes] = useState("");
  const [regenBusySceneId, setRegenBusySceneId] = useState<string | null>(null);

  // Audit
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);

  useEffect(() => {
    async function restore() {
      const token = getStoredToken();
      if (!token) {
        setCheckingAuth(false);
        return;
      }
      try {
        const me = await fetchMe();
        if (me.roles.some((r) => DEV_ROLES.includes(r))) {
          setUser(me);
        } else {
          clearStoredToken();
        }
      } catch {
        clearStoredToken();
      } finally {
        setCheckingAuth(false);
      }
    }
    restore();
  }, []);

  async function refreshSources() {
    try {
      setSources(await listSources());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sources");
    }
  }

  async function refreshJobs() {
    try {
      setJobs(await listJobs());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load jobs");
    }
  }

  async function refreshCourses() {
    try {
      setCourses(await listDeveloperCourses());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load courses");
    }
  }

  async function refreshAudit() {
    try {
      setAuditLogs(await fetchAuditLogs(200));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit logs");
    }
  }

  async function refreshAccess(courseId: string) {
    try {
      setCourseAccess(await getCourseAccess(courseId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load course access");
    }
  }

  useEffect(() => {
    if (!user) return;
    if (tab === "upload") refreshSources();
    if (tab === "jobs") refreshJobs();
    if (tab === "courses") refreshCourses();
    if (tab === "audit") refreshAudit();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, tab]);

  useEffect(() => {
    if (!user || tab !== "jobs") return;
    const timer = setInterval(() => {
      refreshJobs();
      if (selectedJob) {
        getJobDetail(selectedJob.job.id)
          .then((d) => setSelectedJob(d))
          .catch(() => {});
      }
    }, 2500);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, tab, selectedJob?.job.id]);

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setLoginError(null);
    setLoginBusy(true);
    try {
      const data = await loginOperator(email.trim(), password, otpCode.trim());
      if (!data.user.roles.some((r) => DEV_ROLES.includes(r))) {
        clearStoredToken();
        setLoginError("This account does not have internal operator access.");
        return;
      }
      setUser(data.user);
      setTab("upload");
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoginBusy(false);
    }
  }

  function handleLogout() {
    clearStoredToken();
    setUser(null);
    setSources([]);
    setJobs([]);
    setCourses([]);
    setSelectedJob(null);
    setSelectedCourse(null);
    setCourseAccess(null);
    setAuditLogs([]);
  }

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const file = fileInputRef.current?.files?.[0];
    if (!file) {
      setError("Please choose a PDF, DOCX, or PPTX file.");
      return;
    }
    if (!moduleTitle.trim()) {
      setError("Module title is required.");
      return;
    }
    if (!copyrightConfirmed) {
      setError("Please confirm copyright/permission before uploading.");
      return;
    }
    setBusy(true);
    try {
      const res = await uploadSourceModule({
        file,
        moduleTitle: moduleTitle.trim(),
        subject: subject.trim() || undefined,
        language,
        targetStudentLevel: targetLevel.trim() || undefined,
        teacherContactEmail: teacherEmail.trim() || undefined,
        copyrightConfirmed,
        startJob: startJobImmediately,
      });
      setNotice(`${res.message} Job ID: ${res.job_id ?? "none"}`);
      setModuleTitle("");
      setSubject("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      await refreshSources();
      await refreshJobs();
      setTab("jobs");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  }

  async function openSourceDetail(sourceId: string) {
    setError(null);
    try {
      setSelectedSourceDetail(await getSourceDetail(sourceId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load source detail");
    }
  }

  async function openJobDetail(jobId: string) {
    setError(null);
    try {
      setSelectedJob(await getJobDetail(jobId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load job detail");
    }
  }

  async function handleStartJob(jobId: string) {
    setBusy(true);
    setError(null);
    try {
      const res = await startJob(jobId);
      setNotice(res.message);
      await refreshJobs();
      await openJobDetail(jobId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start job");
    } finally {
      setBusy(false);
    }
  }

  async function handleRetryJob(jobId: string) {
    setBusy(true);
    setError(null);
    try {
      const res = await retryJob(jobId);
      setNotice(res.message);
      await refreshJobs();
      await openJobDetail(jobId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to retry job");
    } finally {
      setBusy(false);
    }
  }

  async function openCoursePreview(courseId: string) {
    setError(null);
    setNotice(null);
    try {
      const [preview, access] = await Promise.all([
        previewCourse(courseId),
        getCourseAccess(courseId),
      ]);
      setSelectedCourse(preview);
      setCourseAccess(access);

      const lDraft: Record<string, { title: string; xp_reward: number; summary: string }> = {};
      const sDraft: Record<string, string> = {};
      const qDraft: Record<
        string,
        { prompt: string; correct_answer: string; hint: string; explanation: string }
      > = {};

      for (const mod of preview.modules) {
        for (const lesson of mod.lessons) {
          lDraft[lesson.id] = {
            title: lesson.title,
            xp_reward: lesson.xp_reward,
            summary: lesson.summary ?? "",
          };
          for (const scene of lesson.scenes) {
            sDraft[scene.id] = scene.narration_text;
          }
          for (const assessment of lesson.assessments) {
            for (const q of assessment.questions) {
              qDraft[q.id] = {
                prompt: q.prompt,
                correct_answer: q.correct_answer,
                hint: q.hint ?? "",
                explanation: q.explanation ?? "",
              };
            }
          }
        }
      }
      setLessonEditDraft(lDraft);
      setSceneDraft(sDraft);
      setQuestionDraft(qDraft);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load course preview");
    }
  }

  async function handleSaveLesson(lesson: DeveloperLessonItem) {
    const draft = lessonEditDraft[lesson.id];
    if (!draft) return;
    setError(null);
    setBusy(true);
    try {
      await updateLesson(lesson.id, {
        title: draft.title,
        summary: draft.summary,
        xp_reward: draft.xp_reward,
      });
      setNotice("Lesson updated.");
      if (selectedCourse) await openCoursePreview(selectedCourse.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lesson update failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveScene(scene: DeveloperSceneItem) {
    const text = sceneDraft[scene.id] ?? "";
    if (!text.trim()) {
      setError("Narration cannot be empty.");
      return;
    }
    setError(null);
    setBusy(true);
    try {
      await updateScene(scene.id, { narration_text: text });
      setNotice("Scene updated and media re-synthesized/reassembled.");
      if (selectedCourse) await openCoursePreview(selectedCourse.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scene update failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleRegenerateSceneAudio(scene: DeveloperSceneItem) {
    setError(null);
    setBusy(true);
    setRegenBusySceneId(scene.id);
    try {
      const res = await regenerateSceneAudio(scene.id);
      setNotice(res.message);
      if (selectedCourse) await openCoursePreview(selectedCourse.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Regenerate audio failed");
    } finally {
      setRegenBusySceneId(null);
      setBusy(false);
    }
  }

  async function handleSaveQuestion(q: DeveloperQuestionItem) {
    const draft = questionDraft[q.id];
    if (!draft) return;
    setError(null);
    setBusy(true);
    try {
      await updateQuestion(q.id, {
        prompt: draft.prompt,
        correct_answer: draft.correct_answer,
        hint: draft.hint,
        explanation: draft.explanation,
      });
      setNotice("Question updated.");
      if (selectedCourse) await openCoursePreview(selectedCourse.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Question update failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleReview(decision: "approved" | "rejected" | "needs_regeneration") {
    if (!selectedCourse) return;
    setError(null);
    setBusy(true);
    try {
      const res = await reviewCourse(selectedCourse.id, decision, reviewNotes);
      setNotice(res.message);
      setReviewNotes("");
      await openCoursePreview(selectedCourse.id);
      await refreshCourses();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Review decision failed");
    } finally {
      setBusy(false);
    }
  }

  async function handlePublishAction(action: "publish" | "unpublish" | "archive") {
    if (!selectedCourse) return;
    setError(null);
    setBusy(true);
    try {
      let res;
      if (action === "publish") res = await publishCourse(selectedCourse.id);
      else if (action === "unpublish") res = await unpublishCourse(selectedCourse.id);
      else res = await archiveCourse(selectedCourse.id);
      setNotice(res.message);
      await openCoursePreview(selectedCourse.id);
      await refreshCourses();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} course`);
    } finally {
      setBusy(false);
    }
  }

  async function handleAssignTeacher() {
    if (!selectedCourse || !assignEmail.trim()) return;
    setError(null);
    setBusy(true);
    try {
      const res = await assignTeacher(selectedCourse.id, assignEmail.trim());
      setNotice(res.message);
      await refreshAccess(selectedCourse.id);
      await refreshCourses();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Assign teacher failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleEnrollStudent() {
    if (!selectedCourse || !enrollEmail.trim()) return;
    setError(null);
    setBusy(true);
    try {
      const res = await enrollStudent(selectedCourse.id, enrollEmail.trim());
      setNotice(res.message);
      await refreshAccess(selectedCourse.id);
      await refreshCourses();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Enroll student failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleUnassignTeacher(assignmentId: string) {
    if (!selectedCourse) return;
    setError(null);
    setBusy(true);
    try {
      const res = await unassignTeacher(selectedCourse.id, assignmentId);
      setNotice(res.message);
      await refreshAccess(selectedCourse.id);
      await refreshCourses();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Remove teacher failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleUnenrollStudent(enrollmentId: string) {
    if (!selectedCourse) return;
    setError(null);
    setBusy(true);
    try {
      const res = await unenrollStudent(selectedCourse.id, enrollmentId);
      setNotice(res.message);
      await refreshAccess(selectedCourse.id);
      await refreshCourses();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Remove student failed");
    } finally {
      setBusy(false);
    }
  }

  function publishBlockReason(course: DeveloperCoursePreviewResponse): string | null {
    const totalLessons = course.modules.reduce((sum, m) => sum + m.lessons.length, 0);
    if (totalLessons === 0) return "Cannot publish: course has 0 lessons.";
    if (course.latest_job_status && course.latest_review_decision !== "approved") {
      return "Approve this course in review first (generated from a job).";
    }
    return null;
  }

  function renderAudioQaList(items: AudioQaItem[], compact = false) {
    if (!items || items.length === 0) return null;
    const failed = items.filter((i) => !i.passed);
    return (
      <div className="quality-list">
        {items.map((item, idx) => (
          <div key={`${item.code}-${item.scene_id ?? "global"}-${idx}`} className="quality-row">
            <span className="mono">{item.code}</span>
            <span>{item.message}</span>
            <span className={item.passed ? "pill pill-ok" : "pill pill-danger"}>
              {item.passed ? "PASS" : "FAIL"}
            </span>
          </div>
        ))}
        {compact && failed.length > 0 && (
          <div className="error-box" style={{ marginTop: 6, marginBottom: 0 }}>
            {failed.length} audio QA check(s) failed.
          </div>
        )}
      </div>
    );
  }

  if (checkingAuth) {
    return (
      <div className="app-shell">
        <div className="main-container">
          <p className="muted">Checking session...</p>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="app-shell">
        <div className="main-container">
          <div className="login-wrap">
            <h1>ARCOVA Internal Ops</h1>
            <p className="login-sub">
              Operator sign-in with email, password, and 6-digit authenticator code.
            </p>
            {loginError && <div className="error-box">{loginError}</div>}
            <form onSubmit={handleLogin}>
              <div className="field">
                <label htmlFor="dev-email">Email</label>
                <input
                  id="dev-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="operator1@arcova.edu"
                />
              </div>
              <div className="field">
                <label htmlFor="dev-password">Password</label>
                <input
                  id="dev-password"
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="dev-otp">Authenticator code (6 digits)</label>
                <input
                  id="dev-otp"
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  required
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value)}
                  placeholder="123456"
                />
              </div>
              <button
                type="submit"
                className="btn btn-primary"
                style={{ width: "100%" }}
                disabled={loginBusy}
              >
                {loginBusy ? "Signing in..." : "Sign in"}
              </button>
            </form>
          </div>
        </div>
      </div>
    );
  }

  const blockReason = selectedCourse ? publishBlockReason(selectedCourse) : null;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-badge">ARCOVA</span>
          <span>Internal Content Ops</span>
        </div>
        <div className="topbar-user">
          <a
            className="btn btn-secondary btn-small"
            href="http://localhost:5173"
            target="_blank"
            rel="noreferrer"
          >
            Student Portal ↗
          </a>
          <a
            className="btn btn-secondary btn-small"
            href="http://localhost:5174"
            target="_blank"
            rel="noreferrer"
          >
            Teacher Portal ↗
          </a>
          <span>
            {user.full_name} ({user.email}) · MFA {user.mfa_enabled ? "ON" : "OFF"}
          </span>
          <button className="btn btn-danger btn-small" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      <main className="main-container">
        {error && <div className="error-box">{error}</div>}
        {notice && <div className="ok-box">{notice}</div>}

        <div className="tabs">
          {(
            [
              ["upload", "Upload & Intake"],
              ["jobs", "Jobs & Pipeline"],
              ["courses", "Courses & Publishing"],
              ["audit", "Audit Logs"],
            ] as [TabKey, string][]
          ).map(([k, label]) => (
            <button
              key={k}
              className={`tab-btn ${tab === k ? "tab-btn-active" : ""}`}
              onClick={() => setTab(k)}
            >
              {label}
            </button>
          ))}
        </div>

        {/* UPLOAD & INTAKE */}
        {tab === "upload" && (
          <div>
            <h2 className="section-title">Upload Teacher Module</h2>
            <div className="card">
              <form onSubmit={handleUpload}>
                <div className="upload-grid">
                  <div className="field">
                    <label htmlFor="module-file">Source file (PDF / DOCX / PPTX)</label>
                    <input id="module-file" ref={fileInputRef} type="file" accept=".pdf,.docx,.pptx" required />
                  </div>
                  <div className="field">
                    <label htmlFor="module-title">Module title</label>
                    <input
                      id="module-title"
                      type="text"
                      required
                      value={moduleTitle}
                      onChange={(e) => setModuleTitle(e.target.value)}
                      placeholder="e.g. Python Basics Module"
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="module-subject">Subject</label>
                    <input
                      id="module-subject"
                      type="text"
                      value={subject}
                      onChange={(e) => setSubject(e.target.value)}
                      placeholder="e.g. Python"
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="module-language">Language</label>
                    <input
                      id="module-language"
                      type="text"
                      value={language}
                      onChange={(e) => setLanguage(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="module-level">Target student level</label>
                    <input
                      id="module-level"
                      type="text"
                      value={targetLevel}
                      onChange={(e) => setTargetLevel(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="module-teacher">Teacher contact email</label>
                    <input
                      id="module-teacher"
                      type="email"
                      value={teacherEmail}
                      onChange={(e) => setTeacherEmail(e.target.value)}
                    />
                  </div>
                </div>

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={copyrightConfirmed}
                    onChange={(e) => setCopyrightConfirmed(e.target.checked)}
                  />
                  I confirm the teacher module has permission/copyright clearance for ARCOVA processing.
                </label>

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={startJobImmediately}
                    onChange={(e) => setStartJobImmediately(e.target.checked)}
                  />
                  Start AI generation job immediately after upload.
                </label>

                <button className="btn btn-primary" type="submit" disabled={busy}>
                  {busy ? "Uploading..." : "Upload module"}
                </button>
              </form>
            </div>

            <h2 className="section-title">Uploaded Sources</h2>
            {sources.length === 0 ? (
              <p className="muted">No source modules uploaded yet.</p>
            ) : (
              <div className="card">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Filename</th>
                      <th>Type</th>
                      <th>Size</th>
                      <th>Title</th>
                      <th>Status</th>
                      <th>Uploaded</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {sources.map((s) => (
                      <tr key={s.id}>
                        <td>{s.original_filename}</td>
                        <td>{s.file_type}</td>
                        <td>{Math.round(s.file_size_bytes / 1024)} KB</td>
                        <td>{s.module_title}</td>
                        <td>
                          <span className={statusPillClass(s.status)}>{s.status}</span>
                        </td>
                        <td>{new Date(s.created_at).toLocaleString()}</td>
                        <td>
                          <button className="btn btn-small" onClick={() => openSourceDetail(s.id)}>
                            Inspect
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {selectedSourceDetail && (
              <div className="card">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <h3 style={{ marginTop: 0 }}>
                    Source: {selectedSourceDetail.source_document.original_filename}
                  </h3>
                  <button
                    className="btn btn-secondary btn-small"
                    onClick={() => setSelectedSourceDetail(null)}
                  >
                    Close
                  </button>
                </div>
                <div className="muted" style={{ fontSize: 13, marginBottom: 10 }}>
                  Checksum:{" "}
                  <span className="mono">{selectedSourceDetail.source_document.checksum_sha256}</span>
                </div>
                {selectedSourceDetail.extraction ? (
                  <div>
                    <div className="muted" style={{ fontSize: 13 }}>
                      Pages: {selectedSourceDetail.extraction.page_count ?? "—"} · Slides:{" "}
                      {selectedSourceDetail.extraction.slide_count ?? "—"} · References:{" "}
                      {selectedSourceDetail.extraction.references.length}
                    </div>
                    {selectedSourceDetail.extraction.references.length > 0 && (
                      <div style={{ marginTop: 10 }}>
                        {selectedSourceDetail.extraction.references.map((r) => (
                          <div key={r.id} className="preview-scene">
                            <strong>{r.ref_label}</strong>: {r.excerpt ?? "(no excerpt)"}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ) : (
                  <p className="muted">No extraction yet (run the job first).</p>
                )}
              </div>
            )}
          </div>
        )}

        {/* JOBS & PIPELINE */}
        {tab === "jobs" && (
          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 className="section-title">Generation Jobs</h2>
              <button className="btn btn-secondary btn-small" onClick={refreshJobs}>
                Refresh
              </button>
            </div>
            {jobs.length === 0 ? (
              <p className="muted">No generation jobs yet.</p>
            ) : (
              <div className="card">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Job ID</th>
                      <th>Status</th>
                      <th>Stage</th>
                      <th>Attempts</th>
                      <th>Course</th>
                      <th>Created</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {jobs.map((j) => (
                      <tr key={j.id}>
                        <td className="mono" style={{ fontSize: 12 }}>
                          {j.id.slice(0, 8)}...
                        </td>
                        <td>
                          <span className={statusPillClass(j.status)}>{j.status}</span>
                        </td>
                        <td>{j.current_stage ?? "—"}</td>
                        <td>{j.attempt_count}</td>
                        <td>{j.course_id ? `${j.course_id.slice(0, 8)}...` : "—"}</td>
                        <td>{new Date(j.created_at).toLocaleString()}</td>
                        <td>
                          <button className="btn btn-small" onClick={() => openJobDetail(j.id)}>
                            Open
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {selectedJob && (
              <div className="card">
                <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                  <div>
                    <h3 style={{ margin: 0 }}>Job {selectedJob.job.id.slice(0, 8)}...</h3>
                    <div className="muted" style={{ fontSize: 13 }}>
                      Status:{" "}
                      <span className={statusPillClass(selectedJob.job.status)}>
                        {selectedJob.job.status}
                      </span>{" "}
                      · Stage: {selectedJob.job.current_stage ?? "—"} · Attempts:{" "}
                      {selectedJob.job.attempt_count}
                    </div>
                    {selectedJob.job.error_message && (
                      <div className="error-box" style={{ marginTop: 10, marginBottom: 0 }}>
                        {selectedJob.job.error_message}
                      </div>
                    )}
                  </div>
                  <div className="action-row" style={{ marginTop: 0 }}>
                    {(selectedJob.job.status === "received" || selectedJob.job.status === "uploaded") && (
                      <button
                        className="btn btn-primary btn-small"
                        disabled={busy}
                        onClick={() => handleStartJob(selectedJob.job.id)}
                      >
                        Start job
                      </button>
                    )}
                    {["failed", "needs_regeneration", "rejected"].includes(selectedJob.job.status) && (
                      <button
                        className="btn btn-warn btn-small"
                        disabled={busy}
                        onClick={() => handleRetryJob(selectedJob.job.id)}
                      >
                        Retry job
                      </button>
                    )}
                    {selectedJob.job.course_id && (
                      <button
                        className="btn btn-small"
                        onClick={() => {
                          setTab("courses");
                          openCoursePreview(selectedJob.job.course_id as string);
                        }}
                      >
                        Preview / Review Course
                      </button>
                    )}
                    <button className="btn btn-secondary btn-small" onClick={() => setSelectedJob(null)}>
                      Close
                    </button>
                  </div>
                </div>

                <h4 style={{ marginBottom: 6 }}>Quality Checks</h4>
                {selectedJob.quality_checks.length === 0 ? (
                  <p className="muted" style={{ fontSize: 13 }}>
                    No quality checks yet.
                  </p>
                ) : (
                  <div className="quality-list">
                    {selectedJob.quality_checks.map((c) => (
                      <div key={c.code} className="quality-row">
                        <span className="mono">{c.code}</span>
                        <span>{c.message}</span>
                        <span className={c.passed ? "pill pill-ok" : "pill pill-danger"}>
                          {c.passed ? "PASS" : "FAIL"}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                {selectedJob.audio_qa.length > 0 && (
                  <>
                    <h4 style={{ marginTop: 16, marginBottom: 6 }}>Audio QA</h4>
                    {renderAudioQaList(selectedJob.audio_qa)}
                  </>
                )}

                {selectedJob.telemetry && (
                  <>
                    <h4 style={{ marginTop: 16, marginBottom: 6 }}>Telemetry</h4>
                    <div className="quality-row">
                      <span className="mono">{JSON.stringify(selectedJob.telemetry)}</span>
                    </div>
                  </>
                )}

                {selectedJob.assembly && (
                  <>
                    <h4 style={{ marginTop: 16, marginBottom: 6 }}>Assembly</h4>
                    <div className="quality-row">
                      <span className="mono">{JSON.stringify(selectedJob.assembly)}</span>
                    </div>
                  </>
                )}

                <h4 style={{ marginTop: 16, marginBottom: 6 }}>Events</h4>
                <div className="event-list">
                  {selectedJob.events.map((ev) => (
                    <div key={ev.id} className="event-row">
                      <span>
                        {ev.from_status ? `${ev.from_status} → ` : ""}
                        <strong>{ev.to_status}</strong>
                        {ev.message ? ` — ${ev.message}` : ""}
                      </span>
                      <span className="muted">{new Date(ev.created_at).toLocaleTimeString()}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* COURSES & PUBLISHING */}
        {tab === "courses" && (
          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 className="section-title">Courses & Publishing</h2>
              <button className="btn btn-secondary btn-small" onClick={refreshCourses}>
                Refresh
              </button>
            </div>
            {courses.length === 0 ? (
              <p className="muted">No courses yet.</p>
            ) : (
              <div className="card">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Title</th>
                      <th>Status</th>
                      <th>Lessons</th>
                      <th>Teachers</th>
                      <th>Students</th>
                      <th>Review</th>
                      <th>Published</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {courses.map((c) => (
                      <tr key={c.id}>
                        <td>{c.title}</td>
                        <td>
                          <span className={statusPillClass(c.status)}>{c.status}</span>
                        </td>
                        <td>{c.lesson_count}</td>
                        <td>{c.assigned_teachers_count}</td>
                        <td>{c.enrolled_students_count}</td>
                        <td>
                          {c.latest_review_decision ? (
                            <span className={statusPillClass(c.latest_review_decision)}>
                              {c.latest_review_decision}
                            </span>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                        <td>
                          {c.published_at ? new Date(c.published_at).toLocaleString() : "—"}
                        </td>
                        <td>
                          <button className="btn btn-small" onClick={() => openCoursePreview(c.id)}>
                            Preview / Review
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {selectedCourse && (
              <div className="card">
                <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                  <div>
                    <h3 style={{ margin: 0 }}>{selectedCourse.title}</h3>
                    <div className="muted" style={{ fontSize: 13 }}>
                      Status:{" "}
                      <span className={statusPillClass(selectedCourse.status)}>
                        {selectedCourse.status}
                      </span>{" "}
                      · Modules: {selectedCourse.modules.length} · Latest review:{" "}
                      {selectedCourse.latest_review_decision ?? "none"}
                      {selectedCourse.latest_job_status
                        ? ` · Latest job: ${selectedCourse.latest_job_status}`
                        : ""}
                    </div>
                    {selectedCourse.status !== "published" && (
                      <div className="error-box" style={{ marginTop: 10, marginBottom: 0 }}>
                        Not published — hidden from Student and Teacher portals until approved &amp; published.
                      </div>
                    )}
                    {selectedCourse.latest_review_notes && (
                      <div className="muted" style={{ fontSize: 13, marginTop: 6 }}>
                        Last review note: "{selectedCourse.latest_review_notes}"
                      </div>
                    )}
                  </div>
                  <button className="btn btn-secondary btn-small" onClick={() => setSelectedCourse(null)}>
                    Close
                  </button>
                </div>

                <div className="field" style={{ marginTop: 12 }}>
                  <label htmlFor="review-notes">Review notes (optional)</label>
                  <textarea
                    id="review-notes"
                    rows={2}
                    value={reviewNotes}
                    onChange={(e) => setReviewNotes(e.target.value)}
                    placeholder="Optional reviewer notes..."
                  />
                </div>

                <div className="action-row">
                  <button
                    className="btn btn-ok btn-small"
                    disabled={busy}
                    onClick={() => handleReview("approved")}
                  >
                    Approve
                  </button>
                  <button
                    className="btn btn-warn btn-small"
                    disabled={busy}
                    onClick={() => handleReview("needs_regeneration")}
                  >
                    Needs Regeneration
                  </button>
                  <button
                    className="btn btn-danger btn-small"
                    disabled={busy}
                    onClick={() => handleReview("rejected")}
                  >
                    Reject (unpublish)
                  </button>
                  <button
                    className="btn btn-primary btn-small"
                    disabled={busy || selectedCourse.status === "published" || Boolean(blockReason)}
                    onClick={() => handlePublishAction("publish")}
                  >
                    Publish
                  </button>
                  <button
                    className="btn btn-small"
                    disabled={busy || selectedCourse.status !== "published"}
                    onClick={() => handlePublishAction("unpublish")}
                  >
                    Unpublish
                  </button>
                  <button
                    className="btn btn-small"
                    disabled={busy}
                    onClick={() => handlePublishAction("archive")}
                  >
                    Archive
                  </button>
                </div>
                {blockReason && (
                  <div className="muted" style={{ fontSize: 13, marginTop: 8 }}>
                    {blockReason}
                  </div>
                )}

                {/* ACCESS MANAGEMENT */}
                <div style={{ marginTop: 20 }}>
                  <h4 style={{ marginBottom: 8 }}>Course Access</h4>
                  <div className="upload-grid">
                    <div className="field">
                      <label htmlFor="assign-email">Assign teacher by email</label>
                      <div className="inline-edit-row" style={{ marginTop: 0 }}>
                        <input
                          id="assign-email"
                          type="email"
                          value={assignEmail}
                          onChange={(e) => setAssignEmail(e.target.value)}
                        />
                        <button className="btn btn-small" disabled={busy} onClick={handleAssignTeacher}>
                          Assign
                        </button>
                      </div>
                    </div>
                    <div className="field">
                      <label htmlFor="enroll-email">Enroll student by email</label>
                      <div className="inline-edit-row" style={{ marginTop: 0 }}>
                        <input
                          id="enroll-email"
                          type="email"
                          value={enrollEmail}
                          onChange={(e) => setEnrollEmail(e.target.value)}
                        />
                        <button className="btn btn-small" disabled={busy} onClick={handleEnrollStudent}>
                          Enroll
                        </button>
                      </div>
                    </div>
                  </div>

                  {courseAccess ? (
                    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14, marginTop: 8 }}>
                      <div>
                        <div className="muted" style={{ fontSize: 12, marginBottom: 4 }}>
                          Assigned Teachers ({courseAccess.teachers.length})
                        </div>
                        {courseAccess.teachers.length === 0 ? (
                          <p className="muted" style={{ fontSize: 13, margin: 0 }}>
                            No teachers assigned.
                          </p>
                        ) : (
                          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                            {courseAccess.teachers.map((t) => (
                              <div key={t.assignment_id} className="quality-row">
                                <span>
                                  {t.full_name} ({t.email})
                                </span>
                                <button
                                  className="btn btn-danger btn-small"
                                  disabled={busy}
                                  onClick={() => handleUnassignTeacher(t.assignment_id)}
                                >
                                  Remove
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>

                      <div>
                        <div className="muted" style={{ fontSize: 12, marginBottom: 4 }}>
                          Enrolled Students ({courseAccess.students.length})
                        </div>
                        {courseAccess.students.length === 0 ? (
                          <p className="muted" style={{ fontSize: 13, margin: 0 }}>
                            No active students enrolled.
                          </p>
                        ) : (
                          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                            {courseAccess.students.map((s) => (
                              <div key={s.enrollment_id} className="quality-row">
                                <span>
                                  {s.full_name} ({s.email})
                                </span>
                                <button
                                  className="btn btn-danger btn-small"
                                  disabled={busy}
                                  onClick={() => handleUnenrollStudent(s.enrollment_id)}
                                >
                                  Remove
                                </button>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  ) : (
                    <p className="muted" style={{ fontSize: 13 }}>
                      Loading course access...
                    </p>
                  )}
                </div>

                <h4 style={{ marginTop: 18 }}>Generated Content (Preview &amp; Edit)</h4>
                {selectedCourse.modules.map((mod) => (
                  <div key={mod.id} style={{ marginBottom: 16 }}>
                    <div className="mono" style={{ fontSize: 13, color: "var(--accent)", marginBottom: 6 }}>
                      Module {mod.sequence_index}: {mod.title}
                    </div>

                    {mod.lessons.map((lesson) => {
                      const lDraft = lessonEditDraft[lesson.id] ?? {
                        title: lesson.title,
                        xp_reward: lesson.xp_reward,
                        summary: lesson.summary ?? "",
                      };
                      return (
                        <div key={lesson.id} className="preview-lesson">
                          <div className="inline-edit-row" style={{ marginTop: 0 }}>
                            <input
                              value={lDraft.title}
                              onChange={(e) =>
                                setLessonEditDraft((prev) => ({
                                  ...prev,
                                  [lesson.id]: { ...lDraft, title: e.target.value },
                                }))
                              }
                              placeholder="Lesson title"
                              style={{ minWidth: 220 }}
                            />
                            <input
                              type="number"
                              value={lDraft.xp_reward}
                              onChange={(e) =>
                                setLessonEditDraft((prev) => ({
                                  ...prev,
                                  [lesson.id]: { ...lDraft, xp_reward: Number(e.target.value) || 0 },
                                }))
                              }
                              style={{ width: 80 }}
                              title="XP reward"
                            />
                            <button
                              className="btn btn-small"
                              disabled={busy}
                              onClick={() => handleSaveLesson(lesson)}
                            >
                              Save lesson
                            </button>
                          </div>

                          <div className="field" style={{ marginTop: 8, marginBottom: 8 }}>
                            <label>Summary</label>
                            <input
                              value={lDraft.summary}
                              onChange={(e) =>
                                setLessonEditDraft((prev) => ({
                                  ...prev,
                                  [lesson.id]: { ...lDraft, summary: e.target.value },
                                }))
                              }
                            />
                          </div>

                          <div className="muted" style={{ fontSize: 12, marginBottom: 4 }}>
                            Scenes ({lesson.scenes.length})
                          </div>
                          {lesson.scenes.map((scene) => (
                            <div key={scene.id} className="preview-scene">
                              <div className="mono" style={{ fontSize: 12, marginBottom: 4 }}>
                                {scene.scene_id} · {scene.duration_ms ?? scene.target_duration_ms ?? 0} ms ·{" "}
                                {scene.voice_asset_key ?? "no audio"}
                              </div>
                              <div className="muted" style={{ fontSize: 12, marginBottom: 4 }}>
                                Provider: {scene.audio_provider ?? "—"} · Model:{" "}
                                {scene.audio_model ?? "—"} · Cache:{" "}
                                {scene.audio_cache_key ? scene.audio_cache_key.slice(0, 8) : "—"}
                              </div>
                              <textarea
                                rows={2}
                                style={{ width: "100%" }}
                                value={sceneDraft[scene.id] ?? scene.narration_text}
                                onChange={(e) =>
                                  setSceneDraft((prev) => ({ ...prev, [scene.id]: e.target.value }))
                                }
                              />
                              <div className="inline-edit-row">
                                <button
                                  className="btn btn-small"
                                  disabled={busy}
                                  onClick={() => handleSaveScene(scene)}
                                >
                                  Save scene
                                </button>
                                <button
                                  className="btn btn-small"
                                  disabled={busy || regenBusySceneId === scene.id}
                                  onClick={() => handleRegenerateSceneAudio(scene)}
                                >
                                  {regenBusySceneId === scene.id
                                    ? "Regenerating..."
                                    : "Regenerate audio"}
                                </button>
                              </div>
                              {scene.audio_qa && scene.audio_qa.length > 0 && (
                                <div style={{ marginTop: 6 }}>
                                  {renderAudioQaList(scene.audio_qa, true)}
                                </div>
                              )}
                            </div>
                          ))}

                          {lesson.assessments.map((assessment) => (
                            <div key={assessment.id} style={{ marginTop: 10 }}>
                              <div className="muted" style={{ fontSize: 12, marginBottom: 4 }}>
                                Assessment: {assessment.title} (max {assessment.max_score})
                              </div>
                              {assessment.questions.map((q) => {
                                const qDraft = questionDraft[q.id] ?? {
                                  prompt: q.prompt,
                                  correct_answer: q.correct_answer,
                                  hint: q.hint ?? "",
                                  explanation: q.explanation ?? "",
                                };
                                return (
                                  <div key={q.id} className="preview-scene">
                                    <div className="field" style={{ marginBottom: 6 }}>
                                      <label>Question {q.sequence_index} prompt</label>
                                      <input
                                        value={qDraft.prompt}
                                        onChange={(e) =>
                                          setQuestionDraft((prev) => ({
                                            ...prev,
                                            [q.id]: { ...qDraft, prompt: e.target.value },
                                          }))
                                        }
                                      />
                                    </div>
                                    <div className="inline-edit-row" style={{ marginTop: 0 }}>
                                      <input
                                        value={qDraft.correct_answer}
                                        onChange={(e) =>
                                          setQuestionDraft((prev) => ({
                                            ...prev,
                                            [q.id]: { ...qDraft, correct_answer: e.target.value },
                                          }))
                                        }
                                        placeholder="Correct answer"
                                      />
                                      <input
                                        value={qDraft.hint}
                                        onChange={(e) =>
                                          setQuestionDraft((prev) => ({
                                            ...prev,
                                            [q.id]: { ...qDraft, hint: e.target.value },
                                          }))
                                        }
                                        placeholder="Hint"
                                      />
                                      <input
                                        value={qDraft.explanation}
                                        onChange={(e) =>
                                          setQuestionDraft((prev) => ({
                                            ...prev,
                                            [q.id]: { ...qDraft, explanation: e.target.value },
                                          }))
                                        }
                                        placeholder="Explanation"
                                      />
                                      <button
                                        className="btn btn-small"
                                        disabled={busy}
                                        onClick={() => handleSaveQuestion(q)}
                                      >
                                        Save question
                                      </button>
                                    </div>
                                  </div>
                                );
                              })}
                            </div>
                          ))}
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* AUDIT LOGS */}
        {tab === "audit" && (
          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <h2 className="section-title">Audit Logs</h2>
              <button className="btn btn-secondary btn-small" onClick={refreshAudit}>
                Refresh
              </button>
            </div>
            {auditLogs.length === 0 ? (
              <p className="muted">No audit logs yet.</p>
            ) : (
              <div>
                {auditLogs.map((log) => (
                  <div key={log.id} className="audit-row">
                    <div>
                      <strong>{log.action}</strong>{" "}
                      <span className="muted">
                        on {log.entity_type} {log.entity_id ? `(${log.entity_id.slice(0, 8)}...)` : ""}
                      </span>
                      {log.metadata_json && (
                        <div className="muted mono" style={{ fontSize: 12, marginTop: 2 }}>
                          {JSON.stringify(log.metadata_json)}
                        </div>
                      )}
                    </div>
                    <span className="muted" style={{ whiteSpace: "nowrap" }}>
                      {new Date(log.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
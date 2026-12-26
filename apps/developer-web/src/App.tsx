import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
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
  deleteGenerationJob,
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
  processStuckJobs,
  publishCourse,
  regenerateSceneAudio,
  regenerateSceneVisual,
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

type TabKey = "upload" | "jobs" | "studio" | "audit";
type StudioTab = "content" | "access";
type ToastState = { type: "ok" | "error"; text: string } | null;

const DEV_ROLES = ["developer_operator", "platform_admin", "platform_owner"];
const LS_TAB = "arcova_dev_tab_v2";
const LS_COURSE = "arcova_dev_course_v2";
const LS_JOB = "arcova_dev_job_v2";

const PIPELINE_STEPS = [
  { key: "uploaded", label: "Upload" },
  { key: "validating", label: "Validate" },
  { key: "extracting", label: "Extract" },
  { key: "planning", label: "Plan lessons" },
  { key: "generating_voice_and_visuals", label: "Build media" },
  { key: "assembling", label: "Assemble" },
  { key: "quality_check", label: "Quality check" },
  { key: "awaiting_review", label: "Review" },
  { key: "published", label: "Published" },
];

const ACTIVE_JOB_STATUSES = [
  "received", "uploaded", "validating", "extracting", "planning",
  "awaiting_generation", "generating_voice_and_visuals", "assembling", "quality_check",
];

function readableStatus(status: string | null | undefined): string {
  if (!status) return "Not started";
  return status.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function statusPill(status: string): string {
  const s = (status || "").toLowerCase();
  if (["published", "approved", "awaiting_review", "completed", "active", "processed"].includes(s)) {
    return "pill pill-ok";
  }
  if (["failed", "rejected", "archived", "inactive"].includes(s)) {
    return "pill pill-danger";
  }
  if (["needs_regeneration", "draft", "quality_check", "assembling"].includes(s)) {
    return "pill pill-warn";
  }
  if (s === "uploaded" || s === "received" || s === "extracting" || s === "planning" || s === "generating_voice_and_visuals" || s === "validating") {
    return "pill pill-info";
  }
  return "pill";
}

function formatDuration(ms: number | null | undefined): string {
  if (!ms || ms <= 0) return "0s";
  const sec = ms / 1000;
  if (sec < 60) return `${sec.toFixed(1)}s`;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return `${m}m ${s}s`;
}

function formatJsonEntries(obj: Record<string, unknown> | null | undefined): [string, string][] {
  if (!obj) return [];
  return Object.entries(obj).map(([k, v]) => {
    let val = "";
    if (v === null || v === undefined) val = "—";
    else if (typeof v === "object") val = JSON.stringify(v);
    else val = String(v);
    return [k, val];
  });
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

  // UI shell
  const [tab, setTab] = useState<TabKey>("upload");
  const [toast, setToast] = useState<ToastState>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  // Upload & sources
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [selectedFileName, setSelectedFileName] = useState("");
  const [moduleTitle, setModuleTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [language, setLanguage] = useState("en");
  const [targetLevel, setTargetLevel] = useState("beginner");
  const [teacherEmail, setTeacherEmail] = useState("teacher1@arcova.edu");
  const [copyrightConfirmed, setCopyrightConfirmed] = useState(false);
  const [startJobImmediately, setStartJobImmediately] = useState(true);
  const [sources, setSources] = useState<SourceDocumentSummary[]>([]);
  const [sourcesLoading, setSourcesLoading] = useState(false);
  const [sourceSearch, setSourceSearch] = useState("");
  const [inspectSource, setInspectSource] = useState<{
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
  const [jobsLoading, setJobsLoading] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [selectedJob, setSelectedJob] = useState<GenerationJobDetail | null>(null);
  const [jobInnerTab, setJobInnerTab] = useState<"checks" | "assembly" | "events">("checks");

  // Courses
  const [courses, setCourses] = useState<DeveloperCourseListItem[]>([]);
  const [coursesLoading, setCoursesLoading] = useState(false);
  const [courseSearch, setCourseSearch] = useState("");
  const [courseFilter, setCourseFilter] = useState<"all" | "published" | "draft">("all");
  const [selectedCourseId, setSelectedCourseId] = useState<string | null>(null);
  const [selectedCourse, setSelectedCourse] = useState<DeveloperCoursePreviewResponse | null>(null);
  const [courseAccess, setCourseAccess] = useState<DeveloperCourseAccessResponse | null>(null);
  const [studioTab, setStudioTab] = useState<StudioTab>("content");
  const [reviewNotes, setReviewNotes] = useState("");
  const [assignEmail, setAssignEmail] = useState("teacher1@arcova.edu");
  const [enrollEmail, setEnrollEmail] = useState("student1@arcova.edu");

  // Drafts
  const [lessonDrafts, setLessonDrafts] = useState<Record<string, { title: string; summary: string; xp_reward: number }>>({});
  const [sceneDrafts, setSceneDrafts] = useState<Record<string, string>>({});
  const [questionDrafts, setQuestionDrafts] = useState<
    Record<string, { prompt: string; correct_answer: string; hint: string; explanation: string }>
  >({});

  // Audit
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [auditSearch, setAuditSearch] = useState("");

  const restoredRef = useRef(false);

  function showToast(type: "ok" | "error", text: string) {
    setToast({ type, text });
  }

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 5500);
    return () => clearTimeout(t);
  }, [toast]);

  function selectTab(next: TabKey) {
    setTab(next);
    localStorage.setItem(LS_TAB, next);
  }

  useEffect(() => {
    async function restoreAuth() {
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
    restoreAuth();
  }, []);

  async function refreshSources(silent = false) {
    if (!silent) setSourcesLoading(true);
    try {
      setSources(await listSources());
    } catch (err) {
      if (!silent) showToast("error", err instanceof Error ? err.message : "Failed to load sources");
    } finally {
      setSourcesLoading(false);
    }
  }

  async function refreshJobs(silent = false) {
    if (!silent) setJobsLoading(true);
    try {
      setJobs(await listJobs());
    } catch (err) {
      if (!silent) showToast("error", err instanceof Error ? err.message : "Failed to load jobs");
    } finally {
      setJobsLoading(false);
    }
  }

  async function refreshCourses(silent = false) {
    if (!silent) setCoursesLoading(true);
    try {
      setCourses(await listDeveloperCourses());
    } catch (err) {
      if (!silent) showToast("error", err instanceof Error ? err.message : "Failed to load courses");
    } finally {
      setCoursesLoading(false);
    }
  }

  async function refreshAudit() {
    try {
      setAuditLogs(await fetchAuditLogs(200));
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to load audit logs");
    }
  }

  function hydrateCourseDrafts(preview: DeveloperCoursePreviewResponse) {
    const lDraft: Record<string, { title: string; summary: string; xp_reward: number }> = {};
    const sDraft: Record<string, string> = {};
    const qDraft: Record<string, { prompt: string; correct_answer: string; hint: string; explanation: string }> = {};
    for (const mod of preview.modules) {
      for (const lesson of mod.lessons) {
        lDraft[lesson.id] = {
          title: lesson.title,
          summary: lesson.summary ?? "",
          xp_reward: lesson.xp_reward,
        };
        for (const scene of lesson.scenes) {
          sDraft[scene.id] = scene.narration_text;
        }
        for (const a of lesson.assessments) {
          for (const q of a.questions) {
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
    setLessonDrafts(lDraft);
    setSceneDrafts(sDraft);
    setQuestionDrafts(qDraft);
  }

  async function openCourse(courseId: string, silent = false) {
    try {
      const [preview, access] = await Promise.all([
        previewCourse(courseId),
        getCourseAccess(courseId),
      ]);
      setSelectedCourseId(courseId);
      localStorage.setItem(LS_COURSE, courseId);
      setSelectedCourse(preview);
      setCourseAccess(access);
      hydrateCourseDrafts(preview);
    } catch (err) {
      if (!silent) showToast("error", err instanceof Error ? err.message : "Failed to open course");
      if (silent && localStorage.getItem(LS_COURSE) === courseId) {
        localStorage.removeItem(LS_COURSE);
      }
    }
  }

  async function openJob(jobId: string, silent = false) {
    try {
      const detail = await getJobDetail(jobId);
      setSelectedJobId(jobId);
      localStorage.setItem(LS_JOB, jobId);
      setSelectedJob(detail);
    } catch (err) {
      if (!silent) showToast("error", err instanceof Error ? err.message : "Failed to open job");
      if (silent && localStorage.getItem(LS_JOB) === jobId) {
        localStorage.removeItem(LS_JOB);
      }
    }
  }

  // Restore persisted tab/course/job after login
  useEffect(() => {
    if (!user) {
      restoredRef.current = false;
      return;
    }
    if (restoredRef.current) return;
    restoredRef.current = true;

    const savedTab = localStorage.getItem(LS_TAB) as TabKey | null;
    if (savedTab && ["upload", "jobs", "studio", "audit"].includes(savedTab)) {
      setTab(savedTab);
    }
    refreshSources(true);
    refreshJobs(true);
    refreshCourses(true);

    const savedCourse = localStorage.getItem(LS_COURSE);
    if (savedCourse) openCourse(savedCourse, true);
    const savedJob = localStorage.getItem(LS_JOB);
    if (savedJob) openJob(savedJob, true);
  }, [user]);

  useEffect(() => {
    if (!user) return;
    if (tab === "upload") refreshSources(true);
    if (tab === "jobs") refreshJobs(true);
    if (tab === "studio") refreshCourses(true);
    if (tab === "audit") refreshAudit();
  }, [user, tab]);

  // Auto-poll active jobs
  const hasActiveJobs = useMemo(
    () =>
      jobs.some((j) =>
        ["received", "uploaded", "validating", "extracting", "planning", "awaiting_generation", "generating_voice_and_visuals", "assembling", "quality_check"].includes(
          j.status
        )
      ),
    [jobs]
  );

  useEffect(() => {
    if (!user) return;
    if (!hasActiveJobs && !(selectedJob && ["received", "uploaded", "validating", "extracting", "planning", "awaiting_generation", "generating_voice_and_visuals", "assembling", "quality_check"].includes(selectedJob.job.status))) {
      return;
    }
    const timer = setInterval(() => {
      refreshJobs(true);
      if (selectedJobId) {
        getJobDetail(selectedJobId)
          .then((d) => setSelectedJob(d))
          .catch(() => {});
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [user, hasActiveJobs, selectedJobId, selectedJob?.job.status]);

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
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoginBusy(false);
    }
  }

  function handleLogout() {
    clearStoredToken();
    setUser(null);
    setSelectedCourse(null);
    setSelectedCourseId(null);
    setSelectedJob(null);
    setSelectedJobId(null);
    setSources([]);
    setJobs([]);
    setCourses([]);
    setAuditLogs([]);
  }

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    const file = fileInputRef.current?.files?.[0];
    if (!file) return showToast("error", "Choose a PDF, DOCX, or PPTX file.");
    if (!moduleTitle.trim()) return showToast("error", "Module title is required.");
    if (!copyrightConfirmed) return showToast("error", "Confirm copyright/permission first.");

    setBusyKey("upload");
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
      showToast("ok", `${res.message}${res.job_id ? ` (job ${res.job_id.slice(0, 8)})` : ""}`);
      setModuleTitle("");
      setSubject("");
      setSelectedFileName("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      await Promise.all([refreshSources(true), refreshJobs(true), refreshCourses(true)]);
      if (res.job_id) {
        await openJob(res.job_id, true);
        selectTab("jobs");
      }
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleInspectSource(sourceId: string) {
    try {
      const detail = await getSourceDetail(sourceId);
      setInspectSource(detail);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to inspect source");
    }
  }

  async function handleStartOrRetryJob(jobId: string, isRetry: boolean) {
    setBusyKey(`job-${jobId}`);
    try {
      const res = isRetry ? await retryJob(jobId) : await startJob(jobId);
      showToast("ok", res.message);
      await refreshJobs(true);
      await openJob(jobId, true);
      await refreshCourses(true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Job action failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDeleteJob() {
    const job = selectedJob?.job;
    if (!job) return;
    const source = sources.find((item) => item.id === job.source_document_id);
    const label = source?.module_title || source?.original_filename || `Job ${job.id.slice(0, 8)}`;
    const confirmed = window.confirm(
      `Delete the generation job for '${label}'? Its pipeline events and attempt history will be removed. The uploaded source and any course content will remain.`
    );
    if (!confirmed) return;

    setBusyKey(`delete-job-${job.id}`);
    try {
      const result = await deleteGenerationJob(job.id);
      setSelectedJob(null);
      setSelectedJobId(null);
      localStorage.removeItem(LS_JOB);
      await Promise.all([refreshJobs(true), refreshSources(true), refreshCourses(true)]);
      showToast("ok", result.message);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Job deletion failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleProcessStuckJobs() {
    setBusyKey("process-stuck");
    try {
      const res = await processStuckJobs();
      showToast("ok", res.message);
      await Promise.all([refreshJobs(true), refreshCourses(true), refreshSources(true)]);
      if (selectedJobId) await openJob(selectedJobId, true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Failed to process stuck jobs");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleSaveLesson(lesson: DeveloperLessonItem) {
    const d = lessonDrafts[lesson.id];
    if (!d) return;
    setBusyKey(`lesson-${lesson.id}`);
    try {
      await updateLesson(lesson.id, {
        title: d.title,
        summary: d.summary,
        xp_reward: d.xp_reward,
      });
      showToast("ok", "Lesson saved.");
      if (selectedCourseId) await openCourse(selectedCourseId, true);
      await refreshCourses(true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Lesson save failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleSaveScene(scene: DeveloperSceneItem) {
    const text = sceneDrafts[scene.id] ?? "";
    if (!text.trim()) return showToast("error", "Narration cannot be empty.");
    setBusyKey(`scene-save-${scene.id}`);
    try {
      await updateScene(scene.id, { narration_text: text });
      showToast("ok", "Scene narration saved and audio re-synthesized.");
      if (selectedCourseId) await openCourse(selectedCourseId, true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Scene update failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleRegenScene(scene: DeveloperSceneItem) {
    setBusyKey(`scene-regen-${scene.id}`);
    try {
      const res = await regenerateSceneAudio(scene.id);
      showToast("ok", res.message);
      if (selectedCourseId) await openCourse(selectedCourseId, true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Regenerate audio failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleRegenSceneVisual(scene: DeveloperSceneItem) {
    setBusyKey(`scene-visual-${scene.id}`);
    try {
      const res = await regenerateSceneVisual(scene.id);
      showToast("ok", res.message);
      if (selectedCourseId) await openCourse(selectedCourseId, true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Visual regeneration failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleSaveQuestion(q: DeveloperQuestionItem) {
    const d = questionDrafts[q.id];
    if (!d) return;
    setBusyKey(`q-${q.id}`);
    try {
      await updateQuestion(q.id, {
        prompt: d.prompt,
        correct_answer: d.correct_answer,
        hint: d.hint,
        explanation: d.explanation,
      });
      showToast("ok", "Question saved.");
      if (selectedCourseId) await openCourse(selectedCourseId, true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Question save failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleReview(decision: "approved" | "rejected" | "needs_regeneration") {
    if (!selectedCourseId) return;
    setBusyKey(`review-${decision}`);
    try {
      const res = await reviewCourse(selectedCourseId, decision, reviewNotes);
      showToast("ok", res.message);
      setReviewNotes("");
      await openCourse(selectedCourseId, true);
      await refreshCourses(true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Review failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handlePublishAction(action: "publish" | "unpublish" | "archive") {
    if (!selectedCourseId) return;
    setBusyKey(`pub-${action}`);
    try {
      const res =
        action === "publish"
          ? await publishCourse(selectedCourseId)
          : action === "unpublish"
          ? await unpublishCourse(selectedCourseId)
          : await archiveCourse(selectedCourseId);
      showToast("ok", res.message);
      await openCourse(selectedCourseId, true);
      await refreshCourses(true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : `Failed to ${action}`);
    } finally {
      setBusyKey(null);
    }
  }

  async function handleAssignTeacher() {
    if (!selectedCourseId || !assignEmail.trim()) return;
    setBusyKey("assign-teacher");
    try {
      const res = await assignTeacher(selectedCourseId, assignEmail.trim());
      showToast("ok", res.message);
      await openCourse(selectedCourseId, true);
      await refreshCourses(true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Assign teacher failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleEnrollStudent() {
    if (!selectedCourseId || !enrollEmail.trim()) return;
    setBusyKey("enroll-student");
    try {
      const res = await enrollStudent(selectedCourseId, enrollEmail.trim());
      showToast("ok", res.message);
      await openCourse(selectedCourseId, true);
      await refreshCourses(true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Enroll student failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleUnassignTeacher(assignmentId: string) {
    if (!selectedCourseId) return;
    setBusyKey(`unassign-${assignmentId}`);
    try {
      const res = await unassignTeacher(selectedCourseId, assignmentId);
      showToast("ok", res.message);
      await openCourse(selectedCourseId, true);
      await refreshCourses(true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Remove teacher failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleUnenrollStudent(enrollmentId: string) {
    if (!selectedCourseId) return;
    setBusyKey(`unenroll-${enrollmentId}`);
    try {
      const res = await unenrollStudent(selectedCourseId, enrollmentId);
      showToast("ok", res.message);
      await openCourse(selectedCourseId, true);
      await refreshCourses(true);
    } catch (err) {
      showToast("error", err instanceof Error ? err.message : "Remove student failed");
    } finally {
      setBusyKey(null);
    }
  }

  const filteredSources = useMemo(() => {
    const q = sourceSearch.trim().toLowerCase();
    if (!q) return sources;
    return sources.filter(
      (s) =>
        s.original_filename.toLowerCase().includes(q) ||
        s.module_title.toLowerCase().includes(q) ||
        s.status.toLowerCase().includes(q)
    );
  }, [sources, sourceSearch]);

  const filteredCourses = useMemo(() => {
    const q = courseSearch.trim().toLowerCase();
    return courses.filter((c) => {
      if (courseFilter === "published" && c.status !== "published") return false;
      if (courseFilter === "draft" && c.status !== "draft") return false;
      if (!q) return true;
      return c.title.toLowerCase().includes(q) || (c.description ?? "").toLowerCase().includes(q);
    });
  }, [courses, courseSearch, courseFilter]);

  const filteredAudit = useMemo(() => {
    const q = auditSearch.trim().toLowerCase();
    if (!q) return auditLogs;
    return auditLogs.filter(
      (l) =>
        l.action.toLowerCase().includes(q) ||
        l.entity_type.toLowerCase().includes(q) ||
        (l.entity_id ?? "").toLowerCase().includes(q)
    );
  }, [auditLogs, auditSearch]);

  const activeJobCount = useMemo(
    () =>
      jobs.filter((j) => ACTIVE_JOB_STATUSES.includes(j.status)).length,
    [jobs]
  );

  const reviewQueueCount = useMemo(
    () => jobs.filter((job) => job.status === "awaiting_review").length,
    [jobs]
  );
  const attentionCount = useMemo(
    () => jobs.filter((job) => ["failed", "needs_regeneration", "rejected"].includes(job.status)).length,
    [jobs]
  );

  const pageCopy: Record<TabKey, { eyebrow: string; title: string; description: string }> = {
    upload: {
      eyebrow: "CONTENT WORKSPACE · INTAKE",
      title: "Create a course from a module",
      description: "Upload your teaching material. ARCOVA will extract it, build lessons and media, then leave the course ready for your review.",
    },
    jobs: {
      eyebrow: "CONTENT WORKSPACE · GENERATION",
      title: "Follow each generation job",
      description: "See what is running, where it is in the pipeline, and whether anything needs attention.",
    },
    studio: {
      eyebrow: "CONTENT WORKSPACE · COURSE STUDIO",
      title: "Review and prepare courses",
      description: "Edit lesson content, preview media, manage access and publish approved courses.",
    },
    audit: {
      eyebrow: "CONTENT WORKSPACE · ACTIVITY",
      title: "Review operator activity",
      description: "Search the recorded changes made to source documents, jobs and courses.",
    },
  };
  const currentPage = pageCopy[tab];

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
            <p className="login-sub">Sign in with your operator account. Enter an authenticator code if MFA is enabled.</p>
            {loginError && <div className="error-box">{loginError}</div>}
            <form onSubmit={handleLogin}>
              <div className="field">
                <label>Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="operator1@arcova.edu"
                />
              </div>
              <div className="field">
                <label>Password</label>
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <div className="field">
                <label>Authenticator code (6 digits)</label>
                <input
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  required
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value)}
                  placeholder="123456"
                />
              </div>
              <button className="btn btn-primary" type="submit" style={{ width: "100%" }} disabled={loginBusy}>
                {loginBusy ? <><span className="spinner" /> Signing in...</> : "Sign in"}
              </button>
            </form>
          </div>
        </div>
      </div>
    );
  }

  const publishBlockReason = (() => {
    if (!selectedCourse) return null;
    const totalLessons = selectedCourse.modules.reduce((s, m) => s + m.lessons.length, 0);
    if (totalLessons === 0) return "Cannot publish: 0 lessons.";
    if (selectedCourse.latest_job_status && selectedCourse.latest_review_decision !== "approved") {
      return "Approve in review first.";
    }
    return null;
  })();

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-badge">ARCOVA</span>
          <span className="brand-name">Content Studio</span>
        </div>
        <div className="topbar-right">
          <a className="btn btn-ghost btn-sm" href="http://localhost:5173" target="_blank" rel="noreferrer">Student ↗</a>
          <a className="btn btn-ghost btn-sm" href="http://localhost:5174" target="_blank" rel="noreferrer">Teacher ↗</a>
          <span className="pill pill-ok">MFA {user.mfa_enabled ? "ON" : "OFF"}</span>
          <span>{user.email}</span>
          <button className="btn btn-danger btn-sm" onClick={handleLogout}>Sign out</button>
        </div>
      </header>

      <main className="main-container">
        <section className="page-intro">
          <div>
            <div className="eyebrow">{currentPage.eyebrow}</div>
            <h1>{currentPage.title}</h1>
            <p>{currentPage.description}</p>
          </div>
          <div className="workspace-live"><span className="live-dot" /> Workspace connected</div>
        </section>

        <section className="overview-grid" aria-label="Workspace overview">
          <button className="overview-card" onClick={() => selectTab("jobs")}>
            <span className="overview-icon overview-blue">↻</span>
            <span className="overview-copy"><span className="overview-label">Active jobs</span><strong>{activeJobCount}</strong><small>Running or queued</small></span>
          </button>
          <button className="overview-card" onClick={() => selectTab("jobs")}>
            <span className="overview-icon overview-green">✓</span>
            <span className="overview-copy"><span className="overview-label">Ready for review</span><strong>{reviewQueueCount}</strong><small>Waiting on your decision</small></span>
          </button>
          <button className="overview-card" onClick={() => selectTab("jobs")}>
            <span className="overview-icon overview-orange">!</span>
            <span className="overview-copy"><span className="overview-label">Needs attention</span><strong>{attentionCount}</strong><small>Failed or needs changes</small></span>
          </button>
          <button className="overview-card" onClick={() => { setCourseFilter("published"); selectTab("studio"); }}>
            <span className="overview-icon overview-purple">▣</span>
            <span className="overview-copy"><span className="overview-label">Published courses</span><strong>{courses.filter((course) => course.status === "published").length}</strong><small>Available to assigned learners</small></span>
          </button>
        </section>

        <nav className="nav-bar workspace-nav" aria-label="Content workspace">
          <button className={`nav-item ${tab === "upload" ? "nav-item-active" : ""}`} aria-current={tab === "upload" ? "page" : undefined} onClick={() => selectTab("upload")}>
            <span className="nav-step">01</span> New module
          </button>
          <button className={`nav-item ${tab === "jobs" ? "nav-item-active" : ""}`} aria-current={tab === "jobs" ? "page" : undefined} onClick={() => selectTab("jobs")}>
            <span className="nav-step">02</span> Generation {activeJobCount > 0 && <span className="nav-count">{activeJobCount}</span>}
          </button>
          <button className={`nav-item ${tab === "studio" ? "nav-item-active" : ""}`} aria-current={tab === "studio" ? "page" : undefined} onClick={() => selectTab("studio")}>
            <span className="nav-step">03</span> Course studio
          </button>
          <button className={`nav-item ${tab === "audit" ? "nav-item-active" : ""}`} aria-current={tab === "audit" ? "page" : undefined} onClick={() => selectTab("audit")}>
            <span className="nav-step">04</span> Activity log
          </button>
        </nav>

        {/* UPLOAD & INTAKE */}
        {tab === "upload" && (
          <div className="upload-layout">
            <div className="panel upload-form-panel">
              <div className="panel-header">
                <div>
                  <span className="section-kicker">STEP 1 · SOURCE</span>
                  <h2 className="panel-title">Add your teaching material</h2>
                </div>
                <span className="required-note">Required fields marked *</span>
              </div>
              <p className="panel-description">Upload the material you want ARCOVA to explain. You can check the generated lessons before publishing.</p>
              <form onSubmit={handleUpload}>
                <div className="field">
                  <label>Module file *</label>
                  <div className="file-picker">
                    <span className="file-picker-icon">↑</span>
                    <div className="file-picker-copy"><strong>{selectedFileName || "Choose a file from your computer"}</strong><span>{selectedFileName ? "Selected and ready to upload" : "PDF, DOCX or PPTX · up to 20 MB"}</span></div>
                    <input ref={fileInputRef} type="file" accept=".pdf,.docx,.pptx" required aria-label="Choose module file" onChange={(event) => setSelectedFileName(event.target.files?.[0]?.name ?? "")} />
                  </div>
                </div>
                <div className="field">
                  <label>Module title *</label>
                  <input value={moduleTitle} onChange={(e) => setModuleTitle(e.target.value)} placeholder="e.g. Python Basics Module" required />
                </div>
                <details className="advanced-fields">
                  <summary>More course details <span>Optional · subject, language, level and teacher</span></summary>
                  <div className="upload-grid">
                  <div className="field">
                    <label>Subject</label>
                    <input value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="e.g. Computer Science" />
                  </div>
                  <div className="field">
                    <label>Language</label>
                    <input value={language} onChange={(e) => setLanguage(e.target.value)} />
                  </div>
                  <div className="field">
                    <label>Target level</label>
                    <input value={targetLevel} onChange={(e) => setTargetLevel(e.target.value)} />
                  </div>
                  <div className="field">
                    <label>Teacher email</label>
                    <input type="email" value={teacherEmail} onChange={(e) => setTeacherEmail(e.target.value)} />
                  </div>
                  </div>
                </details>
                <div className="upload-confirmations">
                  <label className="checkbox-row">
                    <input type="checkbox" checked={copyrightConfirmed} onChange={(e) => setCopyrightConfirmed(e.target.checked)} />
                    <span><strong>I have permission to use this material.</strong><small>Confirm copyright and usage clearance before processing.</small></span>
                  </label>
                  <label className="checkbox-row">
                    <input type="checkbox" checked={startJobImmediately} onChange={(e) => setStartJobImmediately(e.target.checked)} />
                    <span><strong>Start generation after upload</strong><small>Turn this off to upload now and start from Generation later.</small></span>
                  </label>
                </div>
                <div className="upload-submit-row">
                  <span className="muted">Nothing is published automatically.</span>
                  <button className="btn btn-primary upload-submit" type="submit" disabled={busyKey === "upload"}>
                    {busyKey === "upload" ? <><span className="spinner" /> Uploading module...</> : startJobImmediately ? "Upload and generate →" : "Upload module →"}
                  </button>
                </div>
              </form>
            </div>

            <aside className="upload-aside">
              <div className="panel next-steps-panel">
                <span className="section-kicker">WHAT HAPPENS NEXT</span>
                <div className="next-step"><span>1</span><div><strong>Read the module</strong><small>Text and page or slide references are extracted.</small></div></div>
                <div className="next-step"><span>2</span><div><strong>Build lessons and media</strong><small>Concepts become narrated scenes and visuals.</small></div></div>
                <div className="next-step"><span>3</span><div><strong>Review before publishing</strong><small>Generated content stays a draft until approved.</small></div></div>
              </div>
            <div className="panel source-panel">
              <div className="panel-header">
                <div><span className="section-kicker">LIBRARY</span><h2 className="panel-title">Uploaded sources <span className="count-badge">{filteredSources.length}</span></h2></div>
                <button className="btn btn-ghost btn-sm" onClick={() => refreshSources()}>Refresh</button>
              </div>
              <div className="field source-search">
                <input
                  value={sourceSearch}
                  onChange={(e) => setSourceSearch(e.target.value)}
                  placeholder="Search files or module titles..."
                  aria-label="Search uploaded sources"
                />
              </div>
              {sourcesLoading ? (
                <p className="muted">Loading sources...</p>
              ) : filteredSources.length === 0 ? (
                <div className="empty-state">No uploaded sources yet.</div>
              ) : (
                <div className="list-scroll">
                  {filteredSources.map((s) => (
                    <button type="button" key={s.id} className="list-item source-list-item" onClick={() => handleInspectSource(s.id)}>
                      <div className="list-title">{s.original_filename}</div>
                      <div className="list-meta">
                        <span className={statusPill(s.status)}>{readableStatus(s.status)}</span>
                        <span>{s.module_title}</span>
                        <span>{s.file_type.toUpperCase()} · {Math.round(s.file_size_bytes / 1024)} KB</span>
                      </div>
                      <div className="source-date">Added {new Date(s.created_at).toLocaleDateString()}</div>
                    </button>
                  ))}
                </div>
              )}
            </div>
            </aside>
          </div>
        )}

        {/* JOBS & PIPELINE */}
        {tab === "jobs" && (
          <div className="split-layout">
            <div className="panel">
              <div className="panel-header">
                <h2 className="panel-title">Jobs ({jobs.length})</h2>
                <div className="inline-row">
                  {activeJobCount > 0 && (
                    <button className="btn btn-secondary btn-sm" disabled={busyKey === "process-stuck"} onClick={handleProcessStuckJobs} title="Ask the backend to pick up active jobs that may need recovery.">
                      {busyKey === "process-stuck" ? "Checking jobs..." : `Check active jobs (${activeJobCount})`}
                    </button>
                  )}
                  <button className="btn btn-ghost btn-sm" onClick={() => refreshJobs()}>Refresh</button>
                </div>
              </div>
              {jobsLoading ? (
                <p className="muted">Loading jobs...</p>
              ) : jobs.length === 0 ? (
                <div className="empty-state">No jobs yet.</div>
              ) : (
                <div className="list-scroll">
                  {jobs.map((j) => (
                    <button
                      type="button"
                      key={j.id}
                      className={`list-item job-list-item ${selectedJobId === j.id ? "list-item-active" : ""}`}
                      onClick={() => openJob(j.id)}
                    >
                      {(() => {
                        const source = sources.find((item) => item.id === j.source_document_id);
                        return <div className="list-title">{source?.module_title || source?.original_filename || `Generation ${j.id.slice(0, 8)}`}</div>;
                      })()}
                      <div className="list-meta">
                        <span className={statusPill(j.status)}>{readableStatus(j.status)}</span>
                        <span>{readableStatus(j.current_stage)}</span>
                        <span>{j.attempt_count} {j.attempt_count === 1 ? "attempt" : "attempts"}</span>
                      </div>
                      <div className="source-date">Started {new Date(j.created_at).toLocaleString()}</div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="panel">
              {!selectedJob ? (
                <div className="empty-state">Select a job on the left to inspect pipeline status, audio QA, and assembly.</div>
              ) : (
                <>
                  <div className="panel-header">
                    <div>
                      <h2 className="panel-title">Job {selectedJob.job.id.slice(0, 8)}</h2>
                      <div className="muted" style={{ fontSize: 12 }}>
                        Status: <span className={statusPill(selectedJob.job.status)}>{readableStatus(selectedJob.job.status)}</span>{" "}
                        · Stage: {readableStatus(selectedJob.job.current_stage)} · Attempts: {selectedJob.job.attempt_count}
                      </div>
                    </div>
                    <div className="inline-row">
                      {["received", "uploaded"].includes(selectedJob.job.status) && (
                        <button
                          className="btn btn-primary btn-sm"
                          disabled={busyKey === `job-${selectedJob.job.id}`}
                          onClick={() => handleStartOrRetryJob(selectedJob.job.id, false)}
                        >
                          {busyKey === `job-${selectedJob.job.id}` ? <><span className="spinner" /> Running...</> : "Run Pipeline"}
                        </button>
                      )}
                      {["failed", "needs_regeneration", "rejected"].includes(selectedJob.job.status) && (
                        <button
                          className="btn btn-warn btn-sm"
                          disabled={busyKey === `job-${selectedJob.job.id}`}
                          onClick={() => handleStartOrRetryJob(selectedJob.job.id, true)}
                        >
                          {busyKey === `job-${selectedJob.job.id}` ? <><span className="spinner" /> Retrying...</> : "Retry Pipeline"}
                        </button>
                      )}
                      {selectedJob.job.course_id && (
                        <button
                          className="btn btn-sm"
                          onClick={() => {
                            selectTab("studio");
                            openCourse(selectedJob.job.course_id as string);
                          }}
                        >
                          Open in Studio →
                        </button>
                      )}
                      <button
                        className="btn btn-danger btn-sm"
                        disabled={
                          busyKey === `delete-job-${selectedJob.job.id}` ||
                          (ACTIVE_JOB_STATUSES.includes(selectedJob.job.status) &&
                            !("received uploaded validating".split(" ").includes(selectedJob.job.status) &&
                              selectedJob.job.attempt_count === 0 &&
                              !selectedJob.job.started_at))
                        }
                        title={
                          ACTIVE_JOB_STATUSES.includes(selectedJob.job.status) &&
                          !("received uploaded validating".split(" ").includes(selectedJob.job.status) &&
                            selectedJob.job.attempt_count === 0 &&
                            !selectedJob.job.started_at)
                            ? "Wait for active generation to finish before deleting."
                            : "Delete this job and its pipeline history."
                        }
                        onClick={handleDeleteJob}
                      >
                        {busyKey === `delete-job-${selectedJob.job.id}` ? "Deleting..." : "Delete Job"}
                      </button>
                    </div>
                  </div>

                  {selectedJob.job.error_message && <div className="error-box">{selectedJob.job.error_message}</div>}

                  {/* Visual timeline */}
                  <div className="timeline">
                    {PIPELINE_STEPS.map((step, idx) => {
                      const isFail = ["failed", "rejected", "needs_regeneration"].includes(selectedJob.job.status) && selectedJob.job.current_stage === step.key;
                      const currentKey = selectedJob.job.current_stage || (selectedJob.job.status === "awaiting_generation" ? "generating_voice_and_visuals" : selectedJob.job.status);
                      const isCurrent = currentKey === step.key;
                      const currentIdx = PIPELINE_STEPS.findIndex((item) => item.key === currentKey);
                      const isDone = selectedJob.job.status === "published" || currentIdx > idx || (selectedJob.job.status === "awaiting_review" && idx < PIPELINE_STEPS.length - 1);
                      return (
                        <div
                          key={step.key}
                          className={`timeline-step ${isFail ? "timeline-step-fail" : isCurrent ? "timeline-step-current" : isDone ? "timeline-step-done" : ""}`}
                        >
                          <span className="timeline-step-label">{step.label}</span>
                          <span>{isFail ? "failed" : isCurrent ? "active" : isDone ? "done" : "pending"}</span>
                        </div>
                      );
                    })}
                  </div>

                  {selectedJob.telemetry && (
                    <div className="stat-grid">
                      <div className="stat-card">
                        <div className="stat-label">Lessons / Scenes</div>
                        <div className="stat-value">{String(selectedJob.telemetry.lesson_count ?? 0)} / {String(selectedJob.telemetry.scene_count ?? 0)}</div>
                      </div>
                      <div className="stat-card">
                        <div className="stat-label">Total Audio</div>
                        <div className="stat-value">{formatDuration(Number(selectedJob.telemetry.total_audio_ms ?? 0))}</div>
                      </div>
                      <div className="stat-card">
                        <div className="stat-label">Cache Hits / Misses</div>
                        <div className="stat-value">{String(selectedJob.telemetry.cache_hits ?? 0)} / {String(selectedJob.telemetry.cache_misses ?? 0)}</div>
                      </div>
                      <div className="stat-card">
                        <div className="stat-label">Audio QA</div>
                        <div className="stat-value" style={{ color: selectedJob.telemetry.audio_qa_passed ? "var(--ok)" : "var(--danger)" }}>
                          {selectedJob.telemetry.audio_qa_passed ? "PASS" : "FAIL"}
                        </div>
                      </div>
                    </div>
                  )}

                  <div className="tabs">
                    <button className={`tab ${jobInnerTab === "checks" ? "tab-active" : ""}`} onClick={() => setJobInnerTab("checks")}>
                      Quality & Audio QA
                    </button>
                    <button className={`tab ${jobInnerTab === "assembly" ? "tab-active" : ""}`} onClick={() => setJobInnerTab("assembly")}>
                      Assembly & Telemetry
                    </button>
                    <button className={`tab ${jobInnerTab === "events" ? "tab-active" : ""}`} onClick={() => setJobInnerTab("events")}>
                      Events ({selectedJob.events.length})
                    </button>
                  </div>

                  {jobInnerTab === "checks" && (
                    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                      <div>
                        <h4 style={{ margin: "0 0 6px", fontSize: 13 }}>Quality Checks ({selectedJob.quality_checks.length})</h4>
                        {selectedJob.quality_checks.length === 0 ? (
                          <p className="muted" style={{ margin: 0 }}>No checks recorded.</p>
                        ) : (
                          <div className="qa-list">
                            {selectedJob.quality_checks.map((c, idx) => (
                              <div key={`${c.code}-${idx}`} className={`qa-row ${c.passed ? "" : "qa-row-fail"}`}>
                                <span className="mono">{c.code}</span>
                                <span style={{ flex: 1 }}>{c.message}</span>
                                <span className={c.passed ? "pill pill-ok" : "pill pill-danger"}>{c.passed ? "PASS" : "FAIL"}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                      <div>
                        <h4 style={{ margin: "0 0 6px", fontSize: 13 }}>Audio QA ({selectedJob.audio_qa.length})</h4>
                        {selectedJob.audio_qa.length === 0 ? (
                          <p className="muted" style={{ margin: 0 }}>No audio QA items.</p>
                        ) : (
                          <div className="qa-list">
                            {selectedJob.audio_qa.map((item: AudioQaItem, idx: number) => (
                              <div key={`${item.code}-${item.scene_id ?? "g"}-${idx}`} className={`qa-row ${item.passed ? "" : "qa-row-fail"}`}>
                                <span className="mono">{item.scene_id ? `${item.scene_id} · ` : ""}{item.code}</span>
                                <span style={{ flex: 1 }}>{item.message}</span>
                                <span className={item.passed ? "pill pill-ok" : "pill pill-danger"}>{item.passed ? "PASS" : "FAIL"}</span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  {jobInnerTab === "assembly" && (
                    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                      <div>
                        <h4 style={{ margin: "0 0 6px", fontSize: 13 }}>Telemetry</h4>
                        {!selectedJob.telemetry ? (
                          <p className="muted" style={{ margin: 0 }}>No telemetry yet.</p>
                        ) : (
                          <div className="kv-grid">
                            {formatJsonEntries(selectedJob.telemetry).map(([k, v]) => (
                              <div key={k} className="kv-item">
                                <div className="kv-key">{k}</div>
                                <div className="kv-val">{v}</div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                      <div>
                        <h4 style={{ margin: "0 0 6px", fontSize: 13 }}>Assembly</h4>
                        {!selectedJob.assembly ? (
                          <p className="muted" style={{ margin: 0 }}>No assembly info yet.</p>
                        ) : (
                          <div className="kv-grid">
                            {formatJsonEntries(selectedJob.assembly).map(([k, v]) => (
                              <div key={k} className="kv-item">
                                <div className="kv-key">{k}</div>
                                <div className="kv-val">{v}</div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  {jobInnerTab === "events" && (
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
                  )}
                </>
              )}
            </div>
          </div>
        )}

        {/* COURSES & STUDIO */}
        {tab === "studio" && (
          <div className="split-layout">
            <div className="panel">
              <div className="panel-header">
                <h2 className="panel-title">Courses ({filteredCourses.length})</h2>
                <button className="btn btn-ghost btn-sm" onClick={() => refreshCourses()}>Refresh</button>
              </div>
              <div className="field" style={{ marginBottom: 8 }}>
                <input value={courseSearch} onChange={(e) => setCourseSearch(e.target.value)} placeholder="Search courses..." />
              </div>
              <div className="inline-row" style={{ marginBottom: 10 }}>
                {(["all", "published", "draft"] as const).map((f) => (
                  <button
                    key={f}
                    className={`btn btn-sm ${courseFilter === f ? "btn-primary" : "btn-ghost"}`}
                    onClick={() => setCourseFilter(f)}
                  >
                    {f}
                  </button>
                ))}
              </div>
              {coursesLoading ? (
                <p className="muted">Loading courses...</p>
              ) : filteredCourses.length === 0 ? (
                <div className="empty-state">No courses found.</div>
              ) : (
                <div className="list-scroll">
                  {filteredCourses.map((c) => (
                    <button
                      type="button"
                      key={c.id}
                      className={`list-item course-list-item ${selectedCourseId === c.id ? "list-item-active" : ""}`}
                      onClick={() => openCourse(c.id)}
                    >
                      <div className="list-title">{c.title}</div>
                      <div className="list-meta">
                        <span className={statusPill(c.status)}>{readableStatus(c.status)}</span>
                        {c.latest_review_decision && <span className={statusPill(c.latest_review_decision)}>{readableStatus(c.latest_review_decision)}</span>}
                        <span>{c.lesson_count} lessons</span>
                        <span>{c.assigned_teachers_count} T · {c.enrolled_students_count} S</span>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="panel">
              {!selectedCourse ? (
                <div className="empty-state">Select a course on the left to edit content, preview audio, review, and publish.</div>
              ) : (
                <>
                  <div className="panel-header">
                    <div>
                      <h2 className="panel-title">{selectedCourse.title}</h2>
                      <div className="muted" style={{ fontSize: 12 }}>
                        Status: <span className={statusPill(selectedCourse.status)}>{readableStatus(selectedCourse.status)}</span>{" "}
                        · Review: {readableStatus(selectedCourse.latest_review_decision)}
                        {selectedCourse.latest_job_status ? ` · Job: ${readableStatus(selectedCourse.latest_job_status)}` : ""}
                      </div>
                    </div>
                    <button className="btn btn-ghost btn-sm" onClick={() => { setSelectedCourse(null); setSelectedCourseId(null); localStorage.removeItem(LS_COURSE); }}>
                      Close
                    </button>
                  </div>

                  {selectedCourse.status !== "published" && (
                    <div className="muted" style={{ fontSize: 12, marginBottom: 10 }}>
                      Not published — students/teachers will not see this course until approved and published.
                    </div>
                  )}
                  <div className="tabs">
                    <button className={`tab ${studioTab === "content" ? "tab-active" : ""}`} onClick={() => setStudioTab("content")}>
                      Content & Audio
                    </button>
                    <button className={`tab ${studioTab === "access" ? "tab-active" : ""}`} onClick={() => setStudioTab("access")}>
                      Publishing & Access
                    </button>
                  </div>

                  {studioTab === "content" && (
                    <div>
                      {selectedCourse.modules.length === 0 ? (
                        <div className="empty-state">No lessons/modules generated yet.</div>
                      ) : (
                        selectedCourse.modules.map((mod) => (
                          <div key={mod.id} style={{ marginBottom: 16 }}>
                            <div className="mono" style={{ fontSize: 12, color: "var(--accent)", marginBottom: 8 }}>
                              Module {mod.sequence_index}: {mod.title}
                            </div>
                            {mod.lessons.map((lesson, lIdx) => {
                              const ld = lessonDrafts[lesson.id] ?? { title: lesson.title, summary: lesson.summary ?? "", xp_reward: lesson.xp_reward };
                              return (
                                <details key={lesson.id} className="lesson-card" open={lIdx === 0}>
                                  <summary>
                                    <span>{lesson.sequence_index}. {lesson.title}</span>
                                    <span className="list-meta">
                                      <span className="pill">⚡ {lesson.xp_reward} XP</span>
                                      <span className="pill">{lesson.scenes.length} scenes</span>
                                    </span>
                                  </summary>
                                  <div className="lesson-body">
                                    <div className="inline-row">
                                      <div className="field" style={{ flex: 1, marginBottom: 0 }}>
                                        <label>Lesson title</label>
                                        <input
                                          value={ld.title}
                                          onChange={(e) => setLessonDrafts((p) => ({ ...p, [lesson.id]: { ...ld, title: e.target.value } }))}
                                        />
                                      </div>
                                      <div className="field" style={{ width: 110, marginBottom: 0 }}>
                                        <label>XP</label>
                                        <input
                                          type="number"
                                          value={ld.xp_reward}
                                          onChange={(e) => setLessonDrafts((p) => ({ ...p, [lesson.id]: { ...ld, xp_reward: Number(e.target.value) || 0 } }))}
                                        />
                                      </div>
                                      <button className="btn btn-primary btn-sm" disabled={busyKey === `lesson-${lesson.id}`} onClick={() => handleSaveLesson(lesson)}>
                                        {busyKey === `lesson-${lesson.id}` ? "Saving..." : "Save Lesson"}
                                      </button>
                                    </div>
                                    <div className="field" style={{ marginBottom: 0 }}>
                                      <label>Summary</label>
                                      <input
                                        value={ld.summary}
                                        onChange={(e) => setLessonDrafts((p) => ({ ...p, [lesson.id]: { ...ld, summary: e.target.value } }))}
                                      />
                                    </div>

                                    {lesson.video_url && (
                                      <div className="lesson-video-review">
                                        <div className="muted" style={{ fontSize: 12, marginBottom: 6, fontWeight: 600 }}>
                                          Complete lesson preview
                                        </div>
                                        <video controls preload="metadata" src={lesson.video_url}>
                                          {lesson.subtitle_url && (
                                            <track
                                              kind="subtitles"
                                              src={lesson.subtitle_url}
                                              label="Lesson subtitles"
                                              default
                                            />
                                          )}
                                        </video>
                                      </div>
                                    )}

                                    <div>
                                      <div className="muted" style={{ fontSize: 12, marginBottom: 6, fontWeight: 600 }}>Scenes, visuals & narration ({lesson.scenes.length})</div>
                                      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                                        {lesson.scenes.map((scene) => {
                                          const text = sceneDrafts[scene.id] ?? scene.narration_text;
                                          const failedQa = scene.audio_qa.filter((q) => !q.passed);
                                          const visualSpec = scene.director_metadata?.visual_spec as
                                            | { title?: unknown; description?: unknown; visual_type?: unknown }
                                            | undefined;
                                          return (
                                            <div key={scene.id} className="scene-card">
                                              <div className="scene-head">
                                                <span>{scene.scene_id} · {formatDuration(scene.duration_ms ?? scene.target_duration_ms)}</span>
                                                <span>
                                                  {scene.audio_provider ?? "—"} / {scene.audio_model ?? "—"}
                                                  {scene.audio_cache_key ? ` · cache ${scene.audio_cache_key.slice(0, 8)}` : ""}
                                                </span>
                                              </div>
                                              <textarea
                                                rows={2}
                                                value={text}
                                                onChange={(e) => setSceneDrafts((p) => ({ ...p, [scene.id]: e.target.value }))}
                                                style={{ width: "100%" }}
                                              />
                                              {((scene.source_refs?.length ?? 0) > 0 || typeof visualSpec?.description === "string") && (
                                                <div className="scene-grounding">
                                                  {Boolean(scene.source_refs?.length) && (
                                                    <div>
                                                      <strong>Sources:</strong>{" "}
                                                      {scene.source_refs?.map((ref) => String(ref)).join(", ")}
                                                    </div>
                                                  )}
                                                  {typeof visualSpec?.description === "string" && (
                                                    <div>
                                                      <strong>Visual plan:</strong>{" "}
                                                      {typeof visualSpec.title === "string" ? `${visualSpec.title} — ` : ""}
                                                      {visualSpec.description}
                                                    </div>
                                                  )}
                                                </div>
                                              )}
                                              {scene.video_url && (
                                                <video
                                                  className="scene-video-preview"
                                                  controls
                                                  muted
                                                  playsInline
                                                  preload="metadata"
                                                  src={scene.video_url}
                                                />
                                              )}
                                              {scene.audio_url && (
                                                <audio className="audio-preview" controls preload="metadata" src={scene.audio_url} />
                                              )}
                                              {scene.audio_provider === "local_synth" && (
                                                <div className="audio-placeholder-notice" role="status">
                                                  This scene has a test tone instead of spoken narration. Use “Regenerate Audio” to create speech.
                                                </div>
                                              )}
                                              <div className="list-meta">
                                                <span className={failedQa.length === 0 ? "pill pill-ok" : "pill pill-danger"}>
                                                  QA {scene.audio_qa.length - failedQa.length}/{scene.audio_qa.length} pass
                                                </span>
                                                {failedQa.map((f) => (
                                                  <span key={f.code} className="pill pill-danger" title={f.message}>
                                                    {f.code}: {f.message}
                                                  </span>
                                                ))}
                                              </div>
                                              <div className="inline-row">
                                                <button
                                                  className="btn btn-sm"
                                                  disabled={Boolean(busyKey)}
                                                  onClick={() => handleRegenSceneVisual(scene)}
                                                >
                                                  {busyKey === `scene-visual-${scene.id}` ? <><span className="spinner" /> Regenerating...</> : "Regenerate Visual"}
                                                </button>
                                                <button
                                                  className="btn btn-sm"
                                                  disabled={Boolean(busyKey)}
                                                  onClick={() => handleSaveScene(scene)}
                                                >
                                                  {busyKey === `scene-save-${scene.id}` ? "Saving..." : "Save & Re-synth"}
                                                </button>
                                                <button
                                                  className="btn btn-regen btn-sm"
                                                  disabled={Boolean(busyKey)}
                                                  onClick={() => handleRegenScene(scene)}
                                                >
                                                  {busyKey === `scene-regen-${scene.id}` ? <><span className="spinner" /> Regenerating...</> : "Regenerate Audio"}
                                                </button>
                                              </div>
                                            </div>
                                          );
                                        })}
                                      </div>
                                    </div>

                                    {lesson.assessments.map((assessment) => (
                                      <div key={assessment.id}>
                                        <div className="muted" style={{ fontSize: 12, marginBottom: 6, fontWeight: 600 }}>
                                          Assessment: {assessment.title} (max {assessment.max_score})
                                        </div>
                                        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                                          {assessment.questions.map((q) => {
                                            const qd = questionDrafts[q.id] ?? {
                                              prompt: q.prompt,
                                              correct_answer: q.correct_answer,
                                              hint: q.hint ?? "",
                                              explanation: q.explanation ?? "",
                                            };
                                            return (
                                              <div key={q.id} className="scene-card" style={{ borderLeftColor: "var(--accent)" }}>
                                                <div className="field" style={{ marginBottom: 0 }}>
                                                  <label>Q{q.sequence_index} Prompt</label>
                                                  <input
                                                    value={qd.prompt}
                                                    onChange={(e) => setQuestionDrafts((p) => ({ ...p, [q.id]: { ...qd, prompt: e.target.value } }))}
                                                  />
                                                </div>
                                                <div className="upload-grid">
                                                  <div className="field" style={{ marginBottom: 0 }}>
                                                    <label>Correct answer</label>
                                                    <input
                                                      value={qd.correct_answer}
                                                      onChange={(e) => setQuestionDrafts((p) => ({ ...p, [q.id]: { ...qd, correct_answer: e.target.value } }))}
                                                    />
                                                  </div>
                                                  <div className="field" style={{ marginBottom: 0 }}>
                                                    <label>Hint</label>
                                                    <input
                                                      value={qd.hint}
                                                      onChange={(e) => setQuestionDrafts((p) => ({ ...p, [q.id]: { ...qd, hint: e.target.value } }))}
                                                    />
                                                  </div>
                                                  <div className="field" style={{ marginBottom: 0 }}>
                                                    <label>Explanation</label>
                                                    <input
                                                      value={qd.explanation}
                                                      onChange={(e) => setQuestionDrafts((p) => ({ ...p, [q.id]: { ...qd, explanation: e.target.value } }))}
                                                    />
                                                  </div>
                                                </div>
                                                <div className="inline-row">
                                                  <button className="btn btn-sm" disabled={busyKey === `q-${q.id}`} onClick={() => handleSaveQuestion(q)}>
                                                    {busyKey === `q-${q.id}` ? "Saving..." : "Save Question"}
                                                  </button>
                                                </div>
                                              </div>
                                            );
                                          })}
                                        </div>
                                      </div>
                                    ))}
                                  </div>
                                </details>
                              );
                            })}
                          </div>
                        ))
                      )}
                    </div>
                  )}

                  {studioTab === "access" && (
                    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
                      <section className="review-panel">
                        <div className="review-panel-heading">
                          <div><span className="section-kicker">REVIEW AND PUBLISH</span><h3>Decide what happens next</h3></div>
                          <span className={statusPill(selectedCourse.status)}>{readableStatus(selectedCourse.status)}</span>
                        </div>
                        <p className="panel-description">Approve the course, request changes, or reject it. Publishing makes the approved course available to assigned learners.</p>
                        <label className="review-notes-label" htmlFor="review-notes">Review note <span>Optional</span></label>
                        <textarea
                          id="review-notes"
                          rows={2}
                          placeholder="Add a note for the course record..."
                          value={reviewNotes}
                          onChange={(e) => setReviewNotes(e.target.value)}
                          className="review-notes-input"
                        />
                        {selectedCourse.latest_review_notes && <div className="last-review-note"><strong>Previous note</strong><span>{selectedCourse.latest_review_notes}</span></div>}
                        {publishBlockReason && <div className="review-block-reason">{publishBlockReason}</div>}
                        <div className="review-actions">
                          <div className="review-action-group"><span>Review decision</span>
                            <div className="inline-row">
                              <button className="btn btn-ok btn-sm" disabled={Boolean(busyKey)} onClick={() => handleReview("approved")}>
                                {busyKey === "review-approved" ? <><span className="spinner" /> Approving...</> : "Approve"}
                              </button>
                              <button className="btn btn-warn btn-sm" disabled={Boolean(busyKey)} onClick={() => handleReview("needs_regeneration")}>Request changes</button>
                              <button className="btn btn-danger btn-sm" disabled={Boolean(busyKey)} onClick={() => handleReview("rejected")}>
                                {busyKey === "review-rejected" ? "Rejecting..." : "Reject"}
                              </button>
                            </div>
                          </div>
                          <div className="review-action-group"><span>Publication</span>
                            <div className="inline-row">
                              <button className="btn btn-primary btn-sm" disabled={Boolean(busyKey) || selectedCourse.status === "published" || Boolean(publishBlockReason)} onClick={() => handlePublishAction("publish")}>
                                {busyKey === "pub-publish" ? <><span className="spinner" /> Publishing...</> : "Publish course"}
                              </button>
                              {selectedCourse.status === "published" && <button className="btn btn-sm" disabled={Boolean(busyKey)} onClick={() => handlePublishAction("unpublish")}>Unpublish</button>}
                              <button className="btn btn-ghost btn-sm" disabled={Boolean(busyKey)} onClick={() => handlePublishAction("archive")}>Archive</button>
                            </div>
                          </div>
                        </div>
                      </section>

                      <div className="upload-grid">
                        <div className="panel" style={{ background: "var(--surface-2)" }}>
                          <div className="muted" style={{ fontSize: 12, fontWeight: 600, marginBottom: 8 }}>Assign Teacher</div>
                          <div className="inline-row">
                            <input
                              type="email"
                              value={assignEmail}
                              onChange={(e) => setAssignEmail(e.target.value)}
                              placeholder="teacher1@arcova.edu"
                              style={{ flex: 1, background: "var(--bg)", color: "var(--text)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}
                            />
                            <button className="btn btn-primary btn-sm" disabled={busyKey === "assign-teacher"} onClick={handleAssignTeacher}>
                              {busyKey === "assign-teacher" ? "Assigning..." : "Assign"}
                            </button>
                          </div>
                          <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 6 }}>
                            {courseAccess?.teachers.length ? (
                              courseAccess.teachers.map((t) => (
                                <div key={t.assignment_id} className="qa-row">
                                  <span>{t.full_name} ({t.email})</span>
                                  <button className="btn btn-danger btn-sm" disabled={Boolean(busyKey)} onClick={() => handleUnassignTeacher(t.assignment_id)}>
                                    Remove
                                  </button>
                                </div>
                              ))
                            ) : (
                              <div className="muted" style={{ fontSize: 12 }}>No teachers assigned.</div>
                            )}
                          </div>
                        </div>

                        <div className="panel" style={{ background: "var(--surface-2)" }}>
                          <div className="muted" style={{ fontSize: 12, fontWeight: 600, marginBottom: 8 }}>Enroll Student</div>
                          <div className="inline-row">
                            <input
                              type="email"
                              value={enrollEmail}
                              onChange={(e) => setEnrollEmail(e.target.value)}
                              placeholder="student1@arcova.edu"
                              style={{ flex: 1, background: "var(--bg)", color: "var(--text)", border: "1px solid var(--border)", borderRadius: 8, padding: "8px 10px" }}
                            />
                            <button className="btn btn-primary btn-sm" disabled={busyKey === "enroll-student"} onClick={handleEnrollStudent}>
                              {busyKey === "enroll-student" ? "Enrolling..." : "Enroll"}
                            </button>
                          </div>
                          <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 6 }}>
                            {courseAccess?.students.length ? (
                              courseAccess.students.map((s) => (
                                <div key={s.enrollment_id} className="qa-row">
                                  <span>{s.full_name} ({s.email})</span>
                                  <button className="btn btn-danger btn-sm" disabled={Boolean(busyKey)} onClick={() => handleUnenrollStudent(s.enrollment_id)}>
                                    Remove
                                  </button>
                                </div>
                              ))
                            ) : (
                              <div className="muted" style={{ fontSize: 12 }}>No active students enrolled.</div>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        )}

        {/* AUDIT LOGS */}
        {tab === "audit" && (
          <div className="panel">
            <div className="panel-header">
              <h2 className="panel-title">Audit Logs ({filteredAudit.length})</h2>
              <button className="btn btn-ghost btn-sm" onClick={refreshAudit}>Refresh</button>
            </div>
            <div className="field" style={{ marginBottom: 10 }}>
              <input value={auditSearch} onChange={(e) => setAuditSearch(e.target.value)} placeholder="Filter by action or entity..." />
            </div>
            {filteredAudit.length === 0 ? (
              <div className="empty-state">No audit logs yet.</div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {filteredAudit.map((log) => (
                  <div key={log.id} className="qa-row" style={{ alignItems: "flex-start" }}>
                    <div>
                      <strong>{log.action}</strong>{" "}
                      <span className="muted">on {log.entity_type} {log.entity_id ? `(${log.entity_id.slice(0, 8)})` : ""}</span>
                      {log.metadata_json && (
                        <div className="mono muted" style={{ fontSize: 11, marginTop: 2 }}>
                          {JSON.stringify(log.metadata_json)}
                        </div>
                      )}
                    </div>
                    <span className="muted" style={{ whiteSpace: "nowrap", fontSize: 11 }}>
                      {new Date(log.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </main>

      {inspectSource && (
        <div className="modal-backdrop" onClick={() => setInspectSource(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3 style={{ margin: 0 }}>Source: {inspectSource.source_document.original_filename}</h3>
              <button className="btn btn-ghost btn-sm" onClick={() => setInspectSource(null)}>Close</button>
            </div>
            <div className="kv-grid" style={{ marginBottom: 12 }}>
              <div className="kv-item"><div className="kv-key">Title</div><div className="kv-val">{inspectSource.source_document.module_title}</div></div>
              <div className="kv-item"><div className="kv-key">Type / Size</div><div className="kv-val">{inspectSource.source_document.file_type} · {Math.round(inspectSource.source_document.file_size_bytes / 1024)} KB</div></div>
              <div className="kv-item"><div className="kv-key">Status</div><div className="kv-val">{inspectSource.source_document.status}</div></div>
              <div className="kv-item"><div className="kv-key">Checksum</div><div className="kv-val">{inspectSource.source_document.checksum_sha256.slice(0, 24)}...</div></div>
            </div>
            {inspectSource.extraction ? (
              <>
                <div className="muted" style={{ fontSize: 12, marginBottom: 8 }}>
                  Pages: {inspectSource.extraction.page_count ?? "—"} · Slides: {inspectSource.extraction.slide_count ?? "—"} · References: {inspectSource.extraction.references.length}
                </div>
                <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 300, overflowY: "auto" }}>
                  {inspectSource.extraction.references.map((r) => (
                    <div key={r.id} className="kv-item">
                      <div className="kv-key">{r.ref_label}</div>
                      <div className="kv-val">{r.excerpt ?? "(no excerpt)"}</div>
                    </div>
                  ))}
                </div>
              </>
            ) : (
              <p className="muted">No extraction yet.</p>
            )}
          </div>
        </div>
      )}

      {toast && (
        <div className={`toast ${toast.type === "ok" ? "toast-ok" : "toast-error"}`} onClick={() => setToast(null)}>
          {toast.text}
        </div>
      )}
    </div>
  );
}

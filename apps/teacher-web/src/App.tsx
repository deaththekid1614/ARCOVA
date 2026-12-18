import { FormEvent, useEffect, useState } from "react";
import {
  clearStoredToken,
  fetchMe,
  fetchTeacherAssessmentResults,
  fetchTeacherCoursePerformance,
  fetchTeacherCourses,
  fetchTeacherOverview,
  fetchTeacherStudentPerformance,
  fetchTeacherStudents,
  getStoredToken,
  login,
  TeacherAssessmentResultItem,
  TeacherCoursePerformanceResponse,
  TeacherCourseSummary,
  TeacherOverviewResponse,
  TeacherStudentPerformanceResponse,
  TeacherStudentSummary,
  UserMe,
} from "./api";

type TabKey = "overview" | "courses" | "students" | "reports";

export default function App() {
  const [user, setUser] = useState<UserMe | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);

  // Login state
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loginBusy, setLoginBusy] = useState(false);

  // Dashboard state
  const [tab, setTab] = useState<TabKey>("overview");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const [overview, setOverview] = useState<TeacherOverviewResponse | null>(null);
  const [courses, setCourses] = useState<TeacherCourseSummary[]>([]);
  const [selectedCoursePerf, setSelectedCoursePerf] =
    useState<TeacherCoursePerformanceResponse | null>(null);

  const [students, setStudents] = useState<TeacherStudentSummary[]>([]);
  const [selectedStudentPerf, setSelectedStudentPerf] =
    useState<TeacherStudentPerformanceResponse | null>(null);

  const [reportCourseId, setReportCourseId] = useState("");
  const [reportRows, setReportRows] = useState<TeacherAssessmentResultItem[]>([]);

  useEffect(() => {
    async function restore() {
      const token = getStoredToken();
      if (!token) {
        setCheckingAuth(false);
        return;
      }
      try {
        const me = await fetchMe();
        if (me.roles.includes("teacher")) {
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

  function toIsoOrUndefined(val: string): string | undefined {
    if (!val) return undefined;
    const d = new Date(val);
    if (Number.isNaN(d.getTime())) return undefined;
    return d.toISOString();
  }

  async function loadTabData(targetTab: TabKey = tab) {
    setError(null);
    setLoading(true);
    const fromIso = toIsoOrUndefined(dateFrom);
    const toIso = toIsoOrUndefined(dateTo);
    try {
      if (targetTab === "overview") {
        const [ov, cs] = await Promise.all([
          fetchTeacherOverview(fromIso, toIso),
          fetchTeacherCourses(),
        ]);
        setOverview(ov);
        setCourses(cs);
      } else if (targetTab === "courses") {
        const cs = await fetchTeacherCourses();
        setCourses(cs);
        if (selectedCoursePerf) {
          const perf = await fetchTeacherCoursePerformance(
            selectedCoursePerf.course_id
          );
          setSelectedCoursePerf(perf);
        }
      } else if (targetTab === "students") {
        const st = await fetchTeacherStudents(fromIso, toIso);
        setStudents(st);
        if (selectedStudentPerf) {
          const perf = await fetchTeacherStudentPerformance(
            selectedStudentPerf.student_id,
            fromIso,
            toIso
          );
          setSelectedStudentPerf(perf);
        }
      } else if (targetTab === "reports") {
        const rows = await fetchTeacherAssessmentResults(
          reportCourseId || undefined,
          fromIso,
          toIso
        );
        setReportRows(rows);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load data");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (user) {
      loadTabData(tab);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user, tab]);

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setLoginError(null);
    setLoginBusy(true);
    try {
      const data = await login(email.trim(), password);
      if (!data.user.roles.includes("teacher")) {
        clearStoredToken();
        setLoginError("This account is not a teacher account.");
        return;
      }
      setUser(data.user);
      setTab("overview");
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoginBusy(false);
    }
  }

  function handleLogout() {
    clearStoredToken();
    setUser(null);
    setOverview(null);
    setCourses([]);
    setSelectedCoursePerf(null);
    setStudents([]);
    setSelectedStudentPerf(null);
    setReportRows([]);
  }

  async function openCoursePerformance(courseId: string) {
    setError(null);
    try {
      const perf = await fetchTeacherCoursePerformance(courseId);
      setSelectedCoursePerf(perf);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load course performance");
    }
  }

  async function openStudentPerformance(studentId: string) {
    setError(null);
    try {
      const perf = await fetchTeacherStudentPerformance(
        studentId,
        toIsoOrUndefined(dateFrom),
        toIsoOrUndefined(dateTo)
      );
      setSelectedStudentPerf(perf);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load student performance");
    }
  }

  if (checkingAuth) {
    return (
      <div className="app-shell">
        <div className="main-container">
          <p>Checking session...</p>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="app-shell">
        <div className="main-container">
          <div className="login-wrap">
            <h1>ARCOVA Teacher</h1>
            <p className="login-sub">
              Sign in with your registered teacher email and password.
            </p>
            {loginError && <div className="error-box">{loginError}</div>}
            <form onSubmit={handleLogin}>
              <div className="field">
                <label htmlFor="teacher-email">Email</label>
                <input
                  id="teacher-email"
                  type="email"
                  autoComplete="username"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="teacher1@arcova.edu"
                />
              </div>
              <div className="field">
                <label htmlFor="teacher-password">Password</label>
                <input
                  id="teacher-password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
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

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-badge">ARCOVA</span>
          <span>Teacher Portal</span>
        </div>
        <div className="topbar-user">
          <span>
            {user.full_name} ({user.email})
          </span>
          <button className="btn btn-danger btn-small" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      <main className="main-container">
        {error && <div className="error-box">{error}</div>}

        <div className="tabs">
          {(
            [
              ["overview", "Overview"],
              ["courses", "Course Performance"],
              ["students", "Students"],
              ["reports", "Assessment Reports"],
            ] as [TabKey, string][]
          ).map(([key, label]) => (
            <button
              key={key}
              className={`tab-btn ${tab === key ? "tab-btn-active" : ""}`}
              onClick={() => setTab(key)}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Filter bar for date-scoped tabs */}
        {(tab === "overview" || tab === "students" || tab === "reports") && (
          <div className="filter-bar">
            <div className="field">
              <label htmlFor="date-from">From date</label>
              <input
                id="date-from"
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="date-to">To date</label>
              <input
                id="date-to"
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
              />
            </div>
            {tab === "reports" && (
              <div className="field">
                <label htmlFor="report-course">Course</label>
                <select
                  id="report-course"
                  value={reportCourseId}
                  onChange={(e) => setReportCourseId(e.target.value)}
                  style={{
                    background: "var(--bg)",
                    border: "1px solid var(--border)",
                    borderRadius: 8,
                    color: "var(--text)",
                    padding: "10px 12px",
                    fontSize: 15,
                  }}
                >
                  <option value="">All assigned courses</option>
                  {courses.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <button
              className="btn btn-primary btn-small"
              onClick={() => loadTabData(tab)}
              disabled={loading}
            >
              {loading ? "Loading..." : "Apply filters"}
            </button>
          </div>
        )}

        {/* OVERVIEW */}
        {tab === "overview" && overview && (
          <div>
            <h2 className="section-title">Overview</h2>
            <div className="updated-note">
              Last updated: {new Date(overview.last_updated).toLocaleString()}
            </div>
            <div className="metrics-grid">
              <div className="metric-card">
                <div className="metric-label">Assigned Students</div>
                <div className="metric-value">{overview.total_assigned_students}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Active Students</div>
                <div className="metric-value">{overview.active_students}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Assigned Courses</div>
                <div className="metric-value">{overview.assigned_courses}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Avg Course Completion</div>
                <div className="metric-value">
                  {overview.average_course_completion_percent}%
                </div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Avg Assessment Score</div>
                <div className="metric-value">
                  {overview.average_assessment_score_percent}%
                </div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Needs Attention</div>
                <div className="metric-value metric-value-warn">
                  {overview.students_needing_attention}
                </div>
              </div>
            </div>

            <h3 className="section-title" style={{ fontSize: 16 }}>
              Assigned Courses Snapshot
            </h3>
            {courses.length === 0 ? (
              <p className="muted">No courses assigned to you yet.</p>
            ) : (
              <div className="card">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Course</th>
                      <th>Status</th>
                      <th>Students</th>
                      <th>Lessons</th>
                      <th>Avg Completion</th>
                      <th>Avg Score</th>
                    </tr>
                  </thead>
                  <tbody>
                    {courses.map((c) => (
                      <tr key={c.id}>
                        <td>{c.title}</td>
                        <td>
                          <span className="pill pill-ok">{c.status}</span>
                        </td>
                        <td>{c.assigned_students}</td>
                        <td>{c.total_lessons}</td>
                        <td>{c.average_completion_percent}%</td>
                        <td>
                          {c.average_score_percent === null
                            ? "No attempts"
                            : `${c.average_score_percent}%`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* COURSES */}
        {tab === "courses" && (
          <div>
            <h2 className="section-title">Course Performance</h2>
            {courses.length === 0 ? (
              <p className="muted">No assigned courses.</p>
            ) : (
              <div className="card">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Course</th>
                      <th>Students</th>
                      <th>Lessons</th>
                      <th>Avg Completion</th>
                      <th>Avg Score</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {courses.map((c) => (
                      <tr key={c.id}>
                        <td>{c.title}</td>
                        <td>{c.assigned_students}</td>
                        <td>{c.total_lessons}</td>
                        <td>{c.average_completion_percent}%</td>
                        <td>
                          {c.average_score_percent === null
                            ? "No attempts"
                            : `${c.average_score_percent}%`}
                        </td>
                        <td>
                          <button
                            className="btn btn-small"
                            onClick={() => openCoursePerformance(c.id)}
                          >
                            View details
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {selectedCoursePerf && (
              <div className="card">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <h3 style={{ marginTop: 0 }}>{selectedCoursePerf.course_title}</h3>
                  <button
                    className="btn btn-secondary btn-small"
                    onClick={() => setSelectedCoursePerf(null)}
                  >
                    Close
                  </button>
                </div>
                <p className="muted" style={{ marginTop: 0 }}>
                  Assigned students: {selectedCoursePerf.assigned_students} · Avg completion:{" "}
                  {selectedCoursePerf.average_completion_percent}% · Avg score:{" "}
                  {selectedCoursePerf.average_score_percent === null
                    ? "No attempts"
                    : `${selectedCoursePerf.average_score_percent}%`}
                </p>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Lesson</th>
                      <th>Completed Students</th>
                      <th>Completion %</th>
                      <th>Avg Assessment Score</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedCoursePerf.lessons.map((l) => (
                      <tr key={l.lesson_id}>
                        <td>{l.sequence_index}</td>
                        <td>{l.title}</td>
                        <td>{l.completed_students}</td>
                        <td>{l.completion_percent}%</td>
                        <td>
                          {l.average_assessment_score_percent === null
                            ? "No attempts"
                            : `${l.average_assessment_score_percent}%`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* STUDENTS */}
        {tab === "students" && (
          <div>
            <h2 className="section-title">Assigned Students</h2>
            {students.length === 0 ? (
              <p className="muted">No students assigned to your courses.</p>
            ) : (
              <div className="card">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Student</th>
                      <th>ID</th>
                      <th>Courses</th>
                      <th>Completed Lessons</th>
                      <th>Avg Completion</th>
                      <th>Avg Score</th>
                      <th>Last Activity</th>
                      <th>Status</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {students.map((s) => (
                      <tr key={s.student_id}>
                        <td>
                          <div>{s.full_name}</div>
                          <div className="muted" style={{ fontSize: 12 }}>
                            {s.email}
                          </div>
                        </td>
                        <td>{s.institution_identifier ?? "—"}</td>
                        <td>{s.courses_assigned}</td>
                        <td>{s.completed_lessons}</td>
                        <td>{s.average_completion_percent}%</td>
                        <td>
                          {s.average_assessment_score_percent === null
                            ? "No attempts"
                            : `${s.average_assessment_score_percent}%`}
                        </td>
                        <td>
                          {s.last_activity_at
                            ? new Date(s.last_activity_at).toLocaleString()
                            : "None"}
                        </td>
                        <td>
                          <span
                            className={`pill ${
                              s.status === "completed"
                                ? "pill-ok"
                                : s.status === "in_progress"
                                ? "pill-warn"
                                : ""
                            }`}
                          >
                            {s.status}
                          </span>
                        </td>
                        <td>
                          <button
                            className="btn btn-small"
                            onClick={() => openStudentPerformance(s.student_id)}
                          >
                            View
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {selectedStudentPerf && (
              <div className="card">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <div>
                    <h3 style={{ margin: 0 }}>{selectedStudentPerf.full_name}</h3>
                    <div className="muted" style={{ fontSize: 13 }}>
                      {selectedStudentPerf.email} · ID:{" "}
                      {selectedStudentPerf.institution_identifier ?? "—"}
                    </div>
                  </div>
                  <button
                    className="btn btn-secondary btn-small"
                    onClick={() => setSelectedStudentPerf(null)}
                  >
                    Close
                  </button>
                </div>

                <h4 style={{ marginBottom: 8 }}>Course Progress</h4>
                {selectedStudentPerf.courses.length === 0 ? (
                  <p className="muted">No course progress yet.</p>
                ) : (
                  <table className="data-table" style={{ marginBottom: 18 }}>
                    <thead>
                      <tr>
                        <th>Course</th>
                        <th>Completed</th>
                        <th>Total Lessons</th>
                        <th>Progress</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedStudentPerf.courses.map((c) => (
                        <tr key={c.course_id}>
                          <td>{c.course_title}</td>
                          <td>{c.completed_lessons}</td>
                          <td>{c.total_lessons}</td>
                          <td>{c.progress_percent}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}

                <h4 style={{ marginBottom: 8 }}>Assessment Attempts</h4>
                {selectedStudentPerf.assessment_attempts.length === 0 ? (
                  <p className="muted">No assessment attempts yet.</p>
                ) : (
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Assessment</th>
                        <th>Score</th>
                        <th>Percent</th>
                        <th>Submitted</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selectedStudentPerf.assessment_attempts.map((a) => (
                        <tr key={a.attempt_id}>
                          <td>{a.assessment_title}</td>
                          <td>
                            {a.score} / {a.max_score}
                          </td>
                          <td>{a.score_percent}%</td>
                          <td>{new Date(a.submitted_at).toLocaleString()}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}
          </div>
        )}

        {/* REPORTS */}
        {tab === "reports" && (
          <div>
            <h2 className="section-title">Assessment Results Report</h2>
            {reportRows.length === 0 ? (
              <p className="muted">No assessment attempts match the current filters.</p>
            ) : (
              <div className="card">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Student</th>
                      <th>Assessment</th>
                      <th>Score</th>
                      <th>Percent</th>
                      <th>Submitted</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reportRows.map((r) => (
                      <tr key={r.attempt_id}>
                        <td>{r.student_name}</td>
                        <td>{r.assessment_title}</td>
                        <td>
                          {r.score} / {r.max_score}
                        </td>
                        <td>{r.score_percent}%</td>
                        <td>{new Date(r.submitted_at).toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
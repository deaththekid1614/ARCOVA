import { useEffect, useState } from "react";
import {
  AssessmentDetail,
  AssessmentSubmitResponse,
  completeStudentLesson,
  CourseDetail,
  CourseSummary,
  fetchStudentAssessment,
  fetchStudentCourse,
  fetchStudentCourses,
  fetchStudentLesson,
  fetchStudentResults,
  LessonDetail,
  StudentResultItem,
  submitStudentAssessment,
  UserMe,
} from "../api";

interface LearnProps {
  user: UserMe;
}

type TabKey = "courses" | "results";

export default function Learn({ user }: LearnProps) {
  const [tab, setTab] = useState<TabKey>("courses");
  const [courses, setCourses] = useState<CourseSummary[]>([]);
  const [results, setResults] = useState<StudentResultItem[]>([]);
  const [loadingCourses, setLoadingCourses] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedCourse, setSelectedCourse] = useState<CourseDetail | null>(null);
  const [selectedLesson, setSelectedLesson] = useState<LessonDetail | null>(null);
  const [selectedAssessment, setSelectedAssessment] = useState<AssessmentDetail | null>(null);
  const [assessmentAnswers, setAssessmentAnswers] = useState<Record<string, string>>({});
  const [submitResult, setSubmitResult] = useState<AssessmentSubmitResponse | null>(null);
  const [busyAction, setBusyAction] = useState(false);

  async function loadCourses() {
    setLoadingCourses(true);
    setError(null);
    try {
      const data = await fetchStudentCourses();
      setCourses(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load courses");
    } finally {
      setLoadingCourses(false);
    }
  }

  async function loadResults() {
    setError(null);
    try {
      const data = await fetchStudentResults();
      setResults(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load results");
    }
  }

  useEffect(() => {
    loadCourses();
    loadResults();
  }, []);

  async function openCourse(courseId: string) {
    setError(null);
    setSelectedLesson(null);
    setSelectedAssessment(null);
    setSubmitResult(null);
    try {
      const detail = await fetchStudentCourse(courseId);
      setSelectedCourse(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open course");
    }
  }

  async function openLesson(lessonId: string) {
    setError(null);
    setSelectedAssessment(null);
    setSubmitResult(null);
    try {
      const detail = await fetchStudentLesson(lessonId);
      setSelectedLesson(detail);
      if (detail.assessments.length > 0) {
        const assessment = await fetchStudentAssessment(detail.assessments[0]);
        setSelectedAssessment(assessment);
        setAssessmentAnswers({});
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open lesson");
    }
  }

  async function handleCompleteLesson() {
    if (!selectedLesson) return;
    setError(null);
    setBusyAction(true);
    try {
      await completeStudentLesson(selectedLesson.id);
      const updatedLesson = await fetchStudentLesson(selectedLesson.id);
      setSelectedLesson(updatedLesson);
      if (selectedCourse) {
        const updatedCourse = await fetchStudentCourse(selectedCourse.id);
        setSelectedCourse(updatedCourse);
      }
      await loadCourses();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to complete lesson");
    } finally {
      setBusyAction(false);
    }
  }

  async function handleSubmitAssessment() {
    if (!selectedAssessment) return;
    setError(null);
    setBusyAction(true);
    try {
      const answers = selectedAssessment.questions.map((q) => ({
        question_id: q.id,
        response_text: (assessmentAnswers[q.id] ?? "").trim(),
      }));
      if (answers.some((a) => !a.response_text)) {
        setError("Please answer every question before submitting.");
        return;
      }
      const res = await submitStudentAssessment(selectedAssessment.id, { answers });
      setSubmitResult(res);
      await loadResults();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit assessment");
    } finally {
      setBusyAction(false);
    }
  }

  function backToCourses() {
    setSelectedCourse(null);
    setSelectedLesson(null);
    setSelectedAssessment(null);
    setSubmitResult(null);
  }

  return (
    <div>
      <div className="alby-box">
        <div className="alby-avatar" aria-hidden="true">
          🦉
        </div>
        <div>
          <strong>ALBY (2D Retro Mode)</strong>
          <p style={{ margin: "4px 0 0", color: "var(--muted)", fontSize: 14 }}>
            Welcome, {user.full_name}. Pick a published course below and continue learning.
          </p>
        </div>
      </div>

      {error && <div className="error-box">{error}</div>}

      <div className="tabs">
        <button
          className={`tab-btn ${tab === "courses" ? "tab-btn-active" : ""}`}
          onClick={() => {
            setTab("courses");
            backToCourses();
          }}
        >
          Learn
        </button>
        <button
          className={`tab-btn ${tab === "results" ? "tab-btn-active" : ""}`}
          onClick={() => {
            setTab("results");
            loadResults();
          }}
        >
          Results
        </button>
      </div>

      {tab === "courses" && !selectedCourse && (
        <div>
          <h2 className="section-title">Your Courses</h2>
          {loadingCourses ? (
            <p>Loading courses...</p>
          ) : courses.length === 0 ? (
            <p style={{ color: "var(--muted)" }}>No published courses are assigned to you yet.</p>
          ) : (
            <div className="card-grid">
              {courses.map((course) => (
                <div key={course.id} className="card">
                  <h3>{course.title}</h3>
                  <p>{course.description ?? "Published ARCOVA module."}</p>
                  <div className="progress-bar">
                    <div
                      className="progress-fill"
                      style={{ width: `${Math.min(course.progress_percent, 100)}%` }}
                    />
                  </div>
                  <div className="meta-row">
                    <span>
                      {course.completed_lessons}/{course.total_lessons} lessons
                    </span>
                    <span>{course.progress_percent}%</span>
                  </div>
                  <button className="btn btn-primary btn-small" onClick={() => openCourse(course.id)}>
                    Open course
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "courses" && selectedCourse && (
        <div>
          <button className="btn btn-secondary btn-small" onClick={backToCourses} style={{ marginBottom: 14 }}>
            ← Back to courses
          </button>
          <h2 className="section-title">{selectedCourse.title}</h2>
          <p style={{ color: "var(--muted)", marginTop: 0 }}>{selectedCourse.description}</p>

          <div className="lesson-grid">
            {selectedCourse.modules.map((mod) => (
              <div key={mod.id} className="card">
                <h3>{mod.title}</h3>
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {mod.lessons.map((lesson) => (
                    <div
                      key={lesson.id}
                      className={`lesson-item ${lesson.is_completed ? "lesson-item-done" : ""}`}
                    >
                      <div>
                        <strong>
                          {lesson.sequence_index}. {lesson.title}
                        </strong>
                        <div style={{ fontSize: 13, color: "var(--muted)" }}>
                          {lesson.is_completed ? "Completed" : "Not completed"}
                        </div>
                      </div>
                      <button
                        className="btn btn-small"
                        onClick={() => openLesson(lesson.id)}
                      >
                        Open
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === "courses" && selectedLesson && (
        <div style={{ marginTop: 22 }}>
          <button
            className="btn btn-secondary btn-small"
            onClick={() => {
              setSelectedLesson(null);
              setSelectedAssessment(null);
              setSubmitResult(null);
            }}
            style={{ marginBottom: 14 }}
          >
            ← Back to course lessons
          </button>

          <div className="card">
            <h2 className="section-title" style={{ marginBottom: 6 }}>
              {selectedLesson.title}
            </h2>
            <p style={{ color: "var(--muted)", marginTop: 0 }}>{selectedLesson.summary}</p>

            <div className="player-placeholder">
              <h4>LESSON MEDIA PLACEHOLDER (2D RETRO / AUDIO STAGE)</h4>
              <p style={{ color: "var(--muted)", margin: "6px 0 0", fontSize: 14 }}>
                {selectedLesson.audio_asset_key
                  ? `Audio key: ${selectedLesson.audio_asset_key}`
                  : "Audio asset will plug in via Stage 4 audio pipeline."}
              </p>
            </div>

            <button
              className="btn btn-primary"
              disabled={busyAction || selectedLesson.is_completed}
              onClick={handleCompleteLesson}
            >
              {selectedLesson.is_completed ? "Lesson completed ✓" : "Mark lesson complete"}
            </button>
          </div>

          {selectedAssessment && (
            <div className="assessment-box">
              <h3 style={{ marginTop: 0 }}>{selectedAssessment.title}</h3>
              <p style={{ color: "var(--muted)", fontSize: 14 }}>
                Max score: {selectedAssessment.max_score}
              </p>

              {selectedAssessment.questions.map((q) => (
                <div key={q.id} className="question-item">
                  <label htmlFor={`q-${q.id}`}>
                    {q.sequence_index}. {q.prompt} ({q.points} pts)
                  </label>
                  <input
                    id={`q-${q.id}`}
                    type="text"
                    value={assessmentAnswers[q.id] ?? ""}
                    onChange={(e) =>
                      setAssessmentAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))
                    }
                    placeholder="Type your answer..."
                  />
                </div>
              ))}

              <button
                className="btn btn-primary"
                disabled={busyAction}
                onClick={handleSubmitAssessment}
              >
                {busyAction ? "Submitting..." : "Submit assessment"}
              </button>

              {submitResult && (
                <div style={{ marginTop: 16 }}>
                  <div className="ok-box">
                    Score: {submitResult.score} / {submitResult.max_score}
                  </div>
                  <div className="result-list">
                    {submitResult.results.map((r) => (
                      <div
                        key={r.question_id}
                        className={`result-row ${
                          r.is_correct ? "result-correct" : "result-wrong"
                        }`}
                      >
                        <span>
                          Answer: "{r.response_text}" {r.is_correct ? "✓" : "✗"}
                        </span>
                        <span>
                          +{r.points_earned} pts (expected: "{r.correct_answer}")
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {tab === "results" && (
        <div>
          <h2 className="section-title">Your Assessment Results</h2>
          {results.length === 0 ? (
            <p style={{ color: "var(--muted)" }}>No assessment attempts yet.</p>
          ) : (
            <div className="result-list">
              {results.map((item) => (
                <div key={item.attempt_id} className="result-row">
                  <div>
                    <strong>{item.assessment_title}</strong>
                    <div style={{ fontSize: 12, color: "var(--muted)" }}>
                      {new Date(item.submitted_at).toLocaleString()}
                    </div>
                  </div>
                  <div>
                    {item.score} / {item.max_score}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
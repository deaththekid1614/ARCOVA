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
import AlbyMentor from "../components/AlbyMentor";
import LessonPlayer from "../components/LessonPlayer";

interface LearnProps {
  user: UserMe;
  initialLessonId?: string | null;
  onClearInitialLesson?: () => void;
}

type TabKey = "courses" | "results";

export default function Learn({
  user,
  initialLessonId,
  onClearInitialLesson,
}: LearnProps) {
  const [tab, setTab] = useState<TabKey>("courses");
  const [courses, setCourses] = useState<CourseSummary[]>([]);
  const [results, setResults] = useState<StudentResultItem[]>([]);
  const [loadingCourses, setLoadingCourses] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [xpNotice, setXpNotice] = useState<string | null>(null);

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

  // If Home asked to open a specific lesson, open it once courses load
  useEffect(() => {
    if (initialLessonId) {
      openLesson(initialLessonId);
      if (onClearInitialLesson) onClearInitialLesson();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialLessonId]);

  async function openCourse(courseId: string) {
    setError(null);
    setXpNotice(null);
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
    setXpNotice(null);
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
      // also load parent course structure for back navigation context if not loaded
      if (!selectedCourse || selectedCourse.id !== detail.course_id) {
        try {
          const courseDetail = await fetchStudentCourse(detail.course_id);
          setSelectedCourse(courseDetail);
        } catch {
          // lesson still works even if course detail fails
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open lesson");
    }
  }

  async function handleCompleteLesson() {
    if (!selectedLesson) return;
    setError(null);
    setXpNotice(null);
    setBusyAction(true);
    try {
      const res = await completeStudentLesson(selectedLesson.id);
      if (res.xp_awarded > 0) {
        setXpNotice(`+${res.xp_awarded} XP earned! Total XP: ${res.total_xp}`);
      }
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
    setXpNotice(null);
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
      if (res.xp_awarded > 0) {
        setXpNotice(`+${res.xp_awarded} XP earned! Total XP: ${res.total_xp}`);
      }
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
    setXpNotice(null);
  }

  return (
    <div>
      {!selectedLesson && (
        <AlbyMentor
          message={`Welcome, ${user.full_name}. Choose a published course or jump into a lesson to continue learning.`}
        />
      )}

      {error && <div className="error-box">{error}</div>}
      {xpNotice && <div className="ok-box">{xpNotice}</div>}

      {!selectedLesson && (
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
      )}

      {tab === "courses" && !selectedLesson && !selectedCourse && (
        <div>
          <h2 className="section-title">Your Courses</h2>
          {loadingCourses ? (
            <p>Loading courses...</p>
          ) : courses.length === 0 ? (
            <p style={{ color: "var(--muted)" }}>
              No published courses are assigned to you yet.
            </p>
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
                  <button
                    className="btn btn-primary btn-small"
                    onClick={() => openCourse(course.id)}
                  >
                    Open course
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "courses" && selectedCourse && !selectedLesson && (
        <div>
          <button
            className="btn btn-secondary btn-small"
            onClick={backToCourses}
            style={{ marginBottom: 14 }}
          >
            ← Back to courses
          </button>
          <h2 className="section-title">{selectedCourse.title}</h2>
          <p style={{ color: "var(--muted)", marginTop: 0 }}>
            {selectedCourse.description}
          </p>

          <div className="lesson-grid">
            {selectedCourse.modules.map((mod) => (
              <div key={mod.id} className="card">
                <h3>{mod.title}</h3>
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {mod.lessons.map((lesson) => (
                    <div
                      key={lesson.id}
                      className={`lesson-item ${
                        lesson.is_completed ? "lesson-item-done" : ""
                      }`}
                    >
                      <div>
                        <strong>
                          {lesson.sequence_index}. {lesson.title}
                        </strong>
                        <div style={{ fontSize: 13, color: "var(--muted)" }}>
                          {lesson.is_completed ? "Completed ✓" : "Not completed"}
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

      {selectedLesson && (
        <div style={{ marginTop: 10 }}>
          <button
            className="btn btn-secondary btn-small"
            onClick={() => {
              setSelectedLesson(null);
              setSelectedAssessment(null);
              setSubmitResult(null);
              setXpNotice(null);
            }}
            style={{ marginBottom: 14 }}
          >
            ← Back to course lessons
          </button>

          <LessonPlayer
            lesson={selectedLesson}
            onCompleteLesson={handleCompleteLesson}
            completing={busyAction}
          />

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
                      setAssessmentAnswers((prev) => ({
                        ...prev,
                        [q.id]: e.target.value,
                      }))
                    }
                    placeholder="Type your answer..."
                  />
                  {q.hint && <div className="question-hint">Hint: {q.hint}</div>}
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
                        <div>
                          <div>
                            Answer: "{r.response_text}" {r.is_correct ? "✓" : "✗"}
                          </div>
                          {r.explanation && (
                            <div className="result-explanation">
                              {r.explanation}
                            </div>
                          )}
                        </div>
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

      {tab === "results" && !selectedLesson && (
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
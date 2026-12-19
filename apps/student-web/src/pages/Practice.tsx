import { useEffect, useState } from "react";
import {
  AssessmentDetail,
  AssessmentSubmitResponse,
  fetchStudentAssessment,
  fetchStudentPractice,
  PracticeItem,
  submitStudentAssessment,
  UserMe,
} from "../api";
import AlbyMentor from "../components/AlbyMentor";

interface PracticeProps {
  user: UserMe;
}

export default function Practice({ user }: PracticeProps) {
  const [items, setItems] = useState<PracticeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [xpNotice, setXpNotice] = useState<string | null>(null);

  const [activeAssessment, setActiveAssessment] = useState<AssessmentDetail | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [submitResult, setSubmitResult] = useState<AssessmentSubmitResponse | null>(null);
  const [busy, setBusy] = useState(false);

  async function loadPractice() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchStudentPractice();
      setItems(data.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load practice items");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadPractice();
  }, []);

  async function startPractice(assessmentId: string) {
    setError(null);
    setXpNotice(null);
    setSubmitResult(null);
    try {
      const detail = await fetchStudentAssessment(assessmentId);
      setActiveAssessment(detail);
      setAnswers({});
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load assessment");
    }
  }

  async function handleSubmit() {
    if (!activeAssessment) return;
    setError(null);
    setXpNotice(null);
    setBusy(true);
    try {
      const payloadAnswers = activeAssessment.questions.map((q) => ({
        question_id: q.id,
        response_text: (answers[q.id] ?? "").trim(),
      }));
      if (payloadAnswers.some((a) => !a.response_text)) {
        setError("Please answer every question before submitting.");
        return;
      }
      const res = await submitStudentAssessment(activeAssessment.id, {
        answers: payloadAnswers,
      });
      setSubmitResult(res);
      if (res.xp_awarded > 0) {
        setXpNotice(`+${res.xp_awarded} XP earned! Total XP: ${res.total_xp}`);
      }
      await loadPractice();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit assessment");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      {!activeAssessment && (
        <AlbyMentor
          message={`Practice makes progress, ${user.full_name}. Retries are free — no XP penalties ever.`}
        />
      )}

      {error && <div className="error-box">{error}</div>}
      {xpNotice && <div className="ok-box">{xpNotice}</div>}

      {!activeAssessment && (
        <div>
          <h2 className="section-title">Practice & Knowledge Checks</h2>
          {loading ? (
            <p className="muted">Loading practice items...</p>
          ) : items.length === 0 ? (
            <p className="muted">No practice assessments available yet.</p>
          ) : (
            <div className="card-grid">
              {items.map((item) => (
                <div key={item.assessment_id} className="card">
                  <div className="alby-caption">{item.course_title}</div>
                  <h3>{item.assessment_title}</h3>
                  <p>
                    {item.lesson_title ? `Lesson: ${item.lesson_title}` : "Course-level check"}
                  </p>
                  <div className="meta-row">
                    <span>{item.question_count} questions</span>
                    <span>Max: {item.max_score}</span>
                  </div>
                  <div className="meta-row" style={{ marginBottom: 14 }}>
                    <span>Attempts: {item.attempts_count}</span>
                    <span>
                      {item.best_score !== null
                        ? `Best: ${item.best_score}%`
                        : "Not attempted"}
                    </span>
                  </div>
                  <button
                    className="btn btn-primary btn-small"
                    onClick={() => startPractice(item.assessment_id)}
                  >
                    {item.attempts_count > 0 ? "Practice again" : "Start practice"}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {activeAssessment && (
        <div className="assessment-box" style={{ marginTop: 0 }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
            <div>
              <div className="alby-caption">Practice Assessment</div>
              <h3 style={{ margin: "4px 0" }}>{activeAssessment.title}</h3>
              <div className="muted" style={{ fontSize: 14 }}>
                Max score: {activeAssessment.max_score} · Hints are free
              </div>
            </div>
            <button
              className="btn btn-secondary btn-small"
              onClick={() => {
                setActiveAssessment(null);
                setSubmitResult(null);
                setXpNotice(null);
              }}
            >
              ← Back to practice list
            </button>
          </div>

          <div style={{ marginTop: 16 }}>
            {activeAssessment.questions.map((q) => (
              <div key={q.id} className="question-item">
                <label htmlFor={`practice-q-${q.id}`}>
                  {q.sequence_index}. {q.prompt} ({q.points} pts)
                </label>
                <input
                  id={`practice-q-${q.id}`}
                  type="text"
                  value={answers[q.id] ?? ""}
                  onChange={(e) =>
                    setAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))
                  }
                  placeholder="Type your answer..."
                />
                {q.hint && <div className="question-hint">Hint: {q.hint}</div>}
              </div>
            ))}
          </div>

          <button
            className="btn btn-primary"
            disabled={busy}
            onClick={handleSubmit}
          >
            {busy ? "Submitting..." : "Submit practice"}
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
                        <div className="result-explanation">{r.explanation}</div>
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
  );
}
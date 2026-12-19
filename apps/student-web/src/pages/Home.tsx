import { useEffect, useState } from "react";
import { fetchStudentHome, StudentHomeResponse, UserMe } from "../api";
import AlbyMentor from "../components/AlbyMentor";

interface HomeProps {
  user: UserMe;
  onContinueLesson: (lessonId: string) => void;
  onOpenLearn: () => void;
}

export default function Home({
  user,
  onContinueLesson,
  onOpenLearn,
}: HomeProps) {
  const [home, setHome] = useState<StudentHomeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadHome() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchStudentHome();
      setHome(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load home");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadHome();
  }, []);

  const dailyPercent =
    home && home.daily_xp_goal > 0
      ? Math.min(100, Math.round((home.xp_earned_today / home.daily_xp_goal) * 100))
      : 0;

  return (
    <div>
      <AlbyMentor
        stage={home ? `ALBY ${home.current_streak > 0 ? "Active" : "Awakening"}` : "ALBY 2D Retro"}
        message={`Welcome back, ${user.full_name}! Pick up where you left off and keep your learning streak alive.`}
      />

      {error && <div className="error-box">{error}</div>}

      {loading && !home ? (
        <p className="muted">Loading your learning dashboard...</p>
      ) : home ? (
        <>
          <div className="home-hero">
            <h2>Daily Goal</h2>
            <div className="home-stats">
              <span className="xp-pill">⚡ {home.total_xp} Total XP</span>
              <span className="xp-pill">🎯 {home.xp_earned_today}/{home.daily_xp_goal} XP today</span>
              <span className="streak-pill">🔥 {home.current_streak} day streak</span>
            </div>
            <div className="progress-bar" aria-label="Daily XP progress">
              <div
                className="progress-fill-xp"
                style={{ width: `${dailyPercent}%` }}
              />
            </div>
            <div className="meta-row" style={{ marginBottom: 0 }}>
              <span>{dailyPercent}% of daily goal</span>
              <span>
                {home.xp_earned_today >= home.daily_xp_goal
                  ? "Daily goal complete! 🎉"
                  : `${Math.max(0, home.daily_xp_goal - home.xp_earned_today)} XP remaining`}
              </span>
            </div>
          </div>

          {home.continue_lesson_id && (
            <div className="continue-card">
              <div>
                <div className="alby-caption">Continue Learning</div>
                <h3 style={{ margin: "4px 0" }}>
                  {home.continue_lesson_title ?? "Next lesson"}
                </h3>
                <div className="muted" style={{ fontSize: 14 }}>
                  {home.continue_course_title ?? "Course"}
                </div>
              </div>
              <button
                className="btn btn-primary"
                onClick={() => onContinueLesson(home.continue_lesson_id as string)}
              >
                Resume lesson →
              </button>
            </div>
          )}

          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <h2 className="section-title">Your Courses</h2>
            <button className="btn btn-secondary btn-small" onClick={onOpenLearn}>
              Open Learn tab
            </button>
          </div>

          {home.courses.length === 0 ? (
            <p className="muted">No published courses assigned yet.</p>
          ) : (
            <div className="card-grid">
              {home.courses.map((c) => (
                <div key={c.course_id} className="card">
                  <h3>{c.course_title}</h3>
                  <div className="progress-bar">
                    <div
                      className="progress-fill"
                      style={{ width: `${Math.min(c.progress_percent, 100)}%` }}
                    />
                  </div>
                  <div className="meta-row">
                    <span>
                      {c.completed_lessons}/{c.total_lessons} lessons
                    </span>
                    <span>{c.progress_percent}%</span>
                  </div>
                  {c.next_lesson_title ? (
                    <>
                      <p style={{ marginBottom: 10 }}>
                        Next up: <strong>{c.next_lesson_title}</strong>
                      </p>
                      {c.next_lesson_id && (
                        <button
                          className="btn btn-primary btn-small"
                          onClick={() => onContinueLesson(c.next_lesson_id as string)}
                        >
                          Continue
                        </button>
                      )}
                    </>
                  ) : (
                    <span className="pill pill-ok">All lessons complete</span>
                  )}
                </div>
              ))}
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
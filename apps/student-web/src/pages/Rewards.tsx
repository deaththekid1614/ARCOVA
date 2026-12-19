import { useEffect, useState } from "react";
import { fetchStudentRewards, RewardsResponse, UserMe } from "../api";
import AlbyMentor from "../components/AlbyMentor";

interface RewardsProps {
  user: UserMe;
}

function formatRuleLabel(ruleCode: string): string {
  if (ruleCode === "lesson_completed") return "Lesson completed";
  if (ruleCode === "assessment_submitted") return "Assessment submitted";
  return ruleCode.replace(/_/g, " ");
}

export default function Rewards({ user }: RewardsProps) {
  const [rewards, setRewards] = useState<RewardsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadRewards() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchStudentRewards();
      setRewards(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load rewards");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadRewards();
  }, []);

  const dailyPercent =
    rewards && rewards.daily_xp_goal > 0
      ? Math.min(100, Math.round((rewards.xp_earned_today / rewards.daily_xp_goal) * 100))
      : 0;

  return (
    <div>
      <AlbyMentor
        stage={rewards ? rewards.alby_stage : "ALBY 2D Retro"}
        message={`Nice work, ${user.full_name}! Every lesson and assessment moves ALBY forward with you.`}
      />

      {error && <div className="error-box">{error}</div>}

      {loading && !rewards ? (
        <p className="muted">Loading your rewards...</p>
      ) : rewards ? (
        <>
          <h2 className="section-title">Your Progress & Rewards</h2>

          <div className="rewards-grid">
            <div className="reward-card">
              <div className="reward-label">Total XP</div>
              <div className="reward-value">⚡ {rewards.total_xp}</div>
              <div className="reward-sub">
                Today: {rewards.xp_earned_today} / {rewards.daily_xp_goal} XP
              </div>
              <div className="progress-bar" style={{ marginTop: 10 }}>
                <div
                  className="progress-fill-xp"
                  style={{ width: `${dailyPercent}%` }}
                />
              </div>
            </div>

            <div className="reward-card">
              <div className="reward-label">Current Rank</div>
              <div className="reward-value" style={{ fontSize: 20 }}>
                {rewards.rank_title}
              </div>
              <div className="reward-sub">
                Level {rewards.rank_level} · {rewards.alby_stage}
              </div>
              {rewards.next_rank_title && rewards.xp_to_next_rank !== null && (
                <div className="reward-sub" style={{ marginTop: 6 }}>
                  Next: <strong>{rewards.next_rank_title}</strong> ({rewards.xp_to_next_rank} XP to go)
                </div>
              )}
            </div>

            <div className="reward-card">
              <div className="reward-label">Streak</div>
              <div className="reward-value">🔥 {rewards.current_streak}</div>
              <div className="reward-sub">
                Longest streak: {rewards.longest_streak} day(s)
              </div>
            </div>

            <div className="reward-card">
              <div className="reward-label">Badges Earned</div>
              <div className="reward-value">{rewards.badges.length}</div>
              <div className="reward-sub">Keep learning to unlock more</div>
            </div>
          </div>

          <h3 className="section-title" style={{ fontSize: 17 }}>
            Badges
          </h3>
          {rewards.badges.length === 0 ? (
            <p className="muted">
              No badges yet — complete a lesson or assessment to earn your first one.
            </p>
          ) : (
            <div className="badge-grid" style={{ marginBottom: 24 }}>
              {rewards.badges.map((b) => (
                <div key={b.badge_id} className="badge-card">
                  <div className="badge-icon" aria-hidden="true">
                    {b.icon ?? "🏅"}
                  </div>
                  <div>
                    <div className="badge-title">{b.title}</div>
                    {b.description && (
                      <div className="badge-desc">{b.description}</div>
                    )}
                    <div className="badge-desc" style={{ marginTop: 2 }}>
                      Awarded {new Date(b.awarded_at).toLocaleDateString()}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          <h3 className="section-title" style={{ fontSize: 17 }}>
            Recent XP Activity
          </h3>
          {rewards.recent_xp.length === 0 ? (
            <p className="muted">No XP activity recorded yet.</p>
          ) : (
            <div>
              {rewards.recent_xp.map((entry) => (
                <div key={entry.id} className="ledger-row">
                  <div>
                    <strong>{formatRuleLabel(entry.rule_code)}</strong>
                    <div className="muted" style={{ fontSize: 12 }}>
                      {new Date(entry.created_at).toLocaleString()}
                    </div>
                  </div>
                  <div className="ledger-points">+{entry.points} XP</div>
                </div>
              ))}
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
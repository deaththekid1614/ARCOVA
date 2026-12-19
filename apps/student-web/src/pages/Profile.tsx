import { useEffect, useState } from "react";
import { fetchStudentProfile, StudentProfileResponse, UserMe } from "../api";
import AlbyMentor from "../components/AlbyMentor";

interface ProfileProps {
  user: UserMe;
}

export default function Profile({ user }: ProfileProps) {
  const [profile, setProfile] = useState<StudentProfileResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function loadProfile() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchStudentProfile();
      setProfile(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load profile");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadProfile();
  }, []);

  return (
    <div>
      <AlbyMentor
        message={`Here is your ARCOVA profile, ${user.full_name}. Your progress and XP live in one shared backend record.`}
      />

      {error && <div className="error-box">{error}</div>}

      {loading && !profile ? (
        <p className="muted">Loading profile...</p>
      ) : profile ? (
        <>
          <h2 className="section-title">Profile & Account</h2>

          <div className="card" style={{ marginBottom: 18 }}>
            <div className="alby-caption" style={{ marginBottom: 6 }}>
              Student Account
            </div>
            <h3 style={{ margin: "0 0 8px" }}>{profile.full_name}</h3>
            <div style={{ display: "flex", flexDirection: "column", gap: 6, fontSize: 14 }}>
              <div>
                <span className="muted">Email: </span>
                {profile.email}
              </div>
              <div>
                <span className="muted">Institution ID: </span>
                {profile.institution_identifier ?? "Not provided"}
              </div>
              <div>
                <span className="muted">Member since: </span>
                {new Date(profile.member_since).toLocaleDateString()}
              </div>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4 }}>
                {profile.roles.map((role) => (
                  <span key={role} className="pill pill-ok">
                    {role}
                  </span>
                ))}
              </div>
            </div>
          </div>

          <div className="rewards-grid" style={{ marginBottom: 18 }}>
            <div className="reward-card">
              <div className="reward-label">Total XP</div>
              <div className="reward-value">⚡ {profile.total_xp}</div>
            </div>
            <div className="reward-card">
              <div className="reward-label">Lessons Completed</div>
              <div className="reward-value">{profile.lessons_completed}</div>
            </div>
            <div className="reward-card">
              <div className="reward-label">Assessments Taken</div>
              <div className="reward-value">{profile.assessments_taken}</div>
            </div>
          </div>

          <div className="card" style={{ marginBottom: 18 }}>
            <div className="alby-caption" style={{ marginBottom: 8 }}>
              Institution Memberships
            </div>
            {profile.institutions.length === 0 ? (
              <p className="muted" style={{ margin: 0 }}>
                No institution membership recorded.
              </p>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {profile.institutions.map((inst) => (
                  <div
                    key={inst.institution_id}
                    className="result-row"
                    style={{ alignItems: "center" }}
                  >
                    <div>
                      <strong>{inst.institution_name}</strong>
                      <div className="muted" style={{ fontSize: 12 }}>
                        Code: {inst.institution_code}
                      </div>
                    </div>
                    <span className="pill">{inst.role_label ?? "member"}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="card" style={{ marginBottom: 18 }}>
            <div className="alby-caption" style={{ marginBottom: 8 }}>
              Recent Assessment History
            </div>
            {profile.recent_results.length === 0 ? (
              <p className="muted" style={{ margin: 0 }}>
                No assessment attempts yet.
              </p>
            ) : (
              <div className="result-list" style={{ marginTop: 0 }}>
                {profile.recent_results.map((r) => (
                  <div key={r.attempt_id} className="result-row">
                    <div>
                      <strong>{r.assessment_title}</strong>
                      <div className="muted" style={{ fontSize: 12 }}>
                        {new Date(r.submitted_at).toLocaleString()}
                      </div>
                    </div>
                    <div>
                      {r.score} / {r.max_score}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="card">
            <div className="alby-caption" style={{ marginBottom: 8 }}>
              Privacy & Learning Data Summary
            </div>
            <p className="muted" style={{ margin: 0, fontSize: 14 }}>
              ARCOVA records only learning activity needed to deliver the course and show
              progress to your assigned teacher: lesson completion, assessment attempts,
              scores, and XP. It does not perform covert screen recording or unrelated
              device tracking. Your progress is stored once in the shared backend and is
              visible only to you and teachers assigned to your enrolled courses.
            </p>
          </div>
        </>
      ) : null}
    </div>
  );
}
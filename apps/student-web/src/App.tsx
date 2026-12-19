import { useCallback, useEffect, useState } from "react";
import {
  clearStoredToken,
  fetchMe,
  fetchStudentRewards,
  getStoredToken,
  RewardsResponse,
  UserMe,
} from "./api";
import Home from "./pages/Home";
import Learn from "./pages/Learn";
import Login from "./pages/Login";
import Practice from "./pages/Practice";
import Profile from "./pages/Profile";
import Rewards from "./pages/Rewards";

type NavTab = "home" | "learn" | "practice" | "rewards" | "profile";

const NAV_ITEMS: { key: NavTab; label: string; icon: string }[] = [
  { key: "home", label: "Home", icon: "🏠" },
  { key: "learn", label: "Learn", icon: "📚" },
  { key: "practice", label: "Practice", icon: "🧪" },
  { key: "rewards", label: "Rewards", icon: "🏆" },
  { key: "profile", label: "Profile", icon: "👤" },
];

export default function App() {
  const [user, setUser] = useState<UserMe | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [tab, setTab] = useState<NavTab>("home");
  const [initialLessonId, setInitialLessonId] = useState<string | null>(null);
  const [topRewards, setTopRewards] = useState<RewardsResponse | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const refreshTopRewards = useCallback(async () => {
    try {
      const r = await fetchStudentRewards();
      setTopRewards(r);
    } catch {
      // topbar XP is non-critical; ignore transient errors
    }
  }, []);

  useEffect(() => {
    async function restoreSession() {
      const token = getStoredToken();
      if (!token) {
        setCheckingAuth(false);
        return;
      }
      try {
        const me = await fetchMe();
        if (me.roles.includes("student")) {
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
    restoreSession();
  }, []);

  useEffect(() => {
    if (user) {
      refreshTopRewards();
    }
  }, [user, refreshTick, refreshTopRewards]);

  function handleLogout() {
    clearStoredToken();
    setUser(null);
    setTopRewards(null);
    setTab("home");
    setInitialLessonId(null);
  }

  function handleContinueLesson(lessonId: string) {
    setInitialLessonId(lessonId);
    setTab("learn");
  }

  function handleNavClick(nextTab: NavTab) {
    if (nextTab !== "learn") {
      setInitialLessonId(null);
    }
    setTab(nextTab);
    if (nextTab === "home" || nextTab === "rewards") {
      setRefreshTick((t) => t + 1);
    }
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
          <Login onLogin={setUser} />
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span className="brand-badge">ARCOVA</span>
          <span>Student Portal</span>
        </div>
        <div className="topbar-user">
          {topRewards && (
            <>
              <span className="xp-pill" title="Total XP">
                ⚡ {topRewards.total_xp} XP
              </span>
              <span className="streak-pill" title="Current learning streak">
                🔥 {topRewards.current_streak}
              </span>
            </>
          )}
          <span>{user.full_name}</span>
          <button className="btn btn-danger btn-small" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      <main className="main-container">
        <nav className="nav-tabs" aria-label="Student portal navigation">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.key}
              type="button"
              className={`nav-tab ${tab === item.key ? "nav-tab-active" : ""}`}
              aria-current={tab === item.key ? "page" : undefined}
              onClick={() => handleNavClick(item.key)}
            >
              <span aria-hidden="true">{item.icon}</span>
              {item.label}
            </button>
          ))}
        </nav>

        {tab === "home" && (
          <Home
            key={`home-${refreshTick}`}
            user={user}
            onContinueLesson={handleContinueLesson}
            onOpenLearn={() => handleNavClick("learn")}
          />
        )}

        {tab === "learn" && (
          <Learn
            user={user}
            initialLessonId={initialLessonId}
            onClearInitialLesson={() => setInitialLessonId(null)}
          />
        )}

        {tab === "practice" && (
          <Practice
            user={user}
          />
        )}

        {tab === "rewards" && (
          <Rewards
            key={`rewards-${refreshTick}`}
            user={user}
          />
        )}

        {tab === "profile" && <Profile user={user} />}
      </main>
    </div>
  );
}
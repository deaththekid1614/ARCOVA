import { useEffect, useState } from "react";
import { clearStoredToken, fetchMe, getStoredToken, UserMe } from "./api";
import Learn from "./pages/Learn";
import Login from "./pages/Login";

export default function App() {
  const [user, setUser] = useState<UserMe | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);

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

  function handleLogout() {
    clearStoredToken();
    setUser(null);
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
          <span>
            {user.full_name} ({user.email})
          </span>
          <button className="btn btn-danger btn-small" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      <main className="main-container">
        <Learn user={user} />
      </main>
    </div>
  );
}
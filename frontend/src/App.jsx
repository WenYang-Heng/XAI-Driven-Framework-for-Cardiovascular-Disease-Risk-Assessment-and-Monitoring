import { useEffect, useRef, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { AdminAIMonitoringPanel } from "./pages/admin";
import { AuthPage } from "./pages/auth";
import { ClinicianApp } from "./pages/domain-expert";
import { PatientDashboard } from "./pages/patient";
import { clearChatbotConversation } from "./pages/patient/chatbot/chatbotStorage";
import { recordSignIn } from "./lib/activity";
import { sessionHeaders, supabase, workspaceRole } from "./lib/supabase";
import { API_BASE_URL } from "./pages/domain-expert/constants";

function App() {
  const [currentPage, setCurrentPage] = useState(() =>
    isPasswordRecoveryUrl() ? "reset-password" : "login",
  );
  const [currentUser, setCurrentUser] = useState(null);
  // Wait for the saved session before deciding what to show, so a refresh keeps the current URL.
  const [isRestoring, setIsRestoring] = useState(true);
  const navigate = useNavigate();
  const location = useLocation();
  // The page asked for before signing in, to return to afterwards (e.g. a shared /assessments/:id link).
  const requestedPath = useRef(`${location.pathname}${location.search}`);

  useEffect(() => {
    let mounted = true;

    function handleRecoveryUrl() {
      if (isPasswordRecoveryUrl()) {
        setCurrentUser(null);
        setCurrentPage("reset-password");
      }
    }

    async function restoreSession() {
      if (isPasswordRecoveryUrl()) {
        setCurrentPage("reset-password");
        return;
      }

      // A saved session can predate the admin's decision. Restore the current Auth role.
      const user = (await supabase?.auth.getUser())?.data?.user;
      if (!mounted || !user) {
        return;
      }

      const profile = await loadProfile(user.id);
      if (!mounted) return;
      const role = workspaceRole(user.app_metadata?.role);
      const restoredUser = {
        id: user.id,
        email: user.email ?? "",
        fullName: profile?.full_name ?? user.user_metadata?.full_name,
        role,
        expertRequested: user.user_metadata?.requested_role === "DOMAIN_EXPERT",
      };
      setCurrentUser(restoredUser);
      setCurrentPage(pageForRole(role));

      if (window.location.hash) {
        window.history.replaceState(null, "", window.location.pathname);
      }
    }

    restoreSession().finally(() => mounted && setIsRestoring(false));
    window.addEventListener("hashchange", handleRecoveryUrl);
    window.addEventListener("popstate", handleRecoveryUrl);
    const authListener = supabase?.auth.onAuthStateChange((event) => {
      if (event === "PASSWORD_RECOVERY") {
        setCurrentUser(null);
        setCurrentPage("reset-password");
      }
    });

    return () => {
      mounted = false;
      window.removeEventListener("hashchange", handleRecoveryUrl);
      window.removeEventListener("popstate", handleRecoveryUrl);
      authListener?.data.subscription.unsubscribe();
    };
  }, []);

  async function logout() {
    clearChatbotConversation();
    await recordSignIn("logout"); // needs the session, so before it ends
    await supabase?.auth.signOut();
    setCurrentUser(null);
    setCurrentPage("login");
    requestedPath.current = "/home";
    navigate("/login", { replace: true });
  }

  if (isRestoring) {
    return <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] text-sm text-slate-500">Loading CardioXAI…</div>;
  }

  if (currentPage === "domain-expert") {
    return <ClinicianApp currentUser={currentUser} onLogout={logout} />;
  }

  // Admin and patient apps each live under their own URL prefix.
  if (currentPage === "admin") {
    return location.pathname.startsWith("/admin") ? <AdminAIMonitoringPanel currentUser={currentUser} onLogout={logout} /> : <Navigate to="/admin" replace />;
  }

  if (currentPage === "patient") {
    return location.pathname.startsWith("/me") ? (
      <PatientDashboard currentUser={currentUser} onLogout={logout} />
    ) : (
      <Navigate to="/me" replace />
    );
  }

  if (currentPage === "login" && location.pathname !== "/login") {
    return <Navigate to="/login" replace />;
  }

  return (
    <AuthPage
      initialMode={currentPage === "reset-password" ? "reset-password" : "login"}
      onAuthenticated={(role, user) => {
        setCurrentUser(user);
        setCurrentPage(pageForRole(role));
        recordSignIn("login");
        const wanted = requestedPath.current;
        const returnToAdmin = role === "admin" && /^\/admin(?:[/?]|$)/.test(wanted);
        const returnToClinician = role === "domain-expert" && !["/", "/login"].includes(wanted);
        navigate(returnToAdmin || returnToClinician ? wanted : "/", { replace: true });
      }}
      onPasswordResetComplete={() => {
        setCurrentUser(null);
        setCurrentPage("login");
        window.history.replaceState(null, "", window.location.pathname);
      }}
    />
  );
}

function pageForRole(role) {
  return role === "general-user" ? "patient" : role === "admin" ? "admin" : "domain-expert";
}

function isPasswordRecoveryUrl() {
  const params = new URLSearchParams(`${window.location.search}&${window.location.hash.slice(1)}`);
  return params.get("type") === "recovery";
}

async function loadProfile(userId) {
  try {
    const response = await fetch(`${API_BASE_URL}/api/profile/${userId}`, { headers: await sessionHeaders() });
    if (!response.ok) {
      return null;
    }
    const data = await response.json();
    return data.profile ?? null;
  } catch {
    return null;
  }
}

export default App;

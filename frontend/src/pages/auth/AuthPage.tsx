import { useEffect, useState } from "react";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  Lock,
  Mail,
  ShieldCheck,
  Stethoscope,
  User,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { API_BASE_URL } from "../domain-expert/constants";
import { sessionHeaders, supabase, supabaseConfigured, workspaceRole } from "../../lib/supabase";

type AuthMode = "login" | "register" | "forgot-password" | "reset-password";
export type UserRole = "general-user" | "domain-expert" | "admin";
type AccountType = Exclude<UserRole, "admin">;
const registrationOptions = [
  { type: "general-user", label: "Patient", icon: User, detail: "Start a risk assessment right away." },
  { type: "domain-expert", label: "Domain Expert", icon: Stethoscope, detail: "Requires admin approval." },
] as const;
export type AuthenticatedUser = {
  id: string;
  email: string;
  fullName?: string;
  role: UserRole;
  expertRequested?: boolean;
};

export function AuthPage({
  onAuthenticated,
  initialMode = "login",
  onPasswordResetComplete,
}: {
  onAuthenticated?: (role: UserRole, user: AuthenticatedUser) => void;
  initialMode?: Extract<AuthMode, "login" | "reset-password">;
  onPasswordResetComplete?: () => void;
}) {
  const [mode, setMode] = useState<AuthMode>(initialMode);
  const [accountType, setAccountType] = useState<AccountType>("general-user");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const isRegister = mode === "register";
  const isForgotPassword = mode === "forgot-password";
  const isResetPassword = mode === "reset-password";
  const isCredentialMode = mode === "login" || mode === "register";
  const pageCopy = getAuthPageCopy(mode);

  useEffect(() => {
    setMode(initialMode);
  }, [initialMode]);

  return (
    <main className="min-h-screen bg-[#F8FAFC] text-slate-950">
      <div className="flex min-h-screen flex-col">
        <header className="border-b border-slate-200 bg-white/85 px-5 py-4 shadow-sm backdrop-blur sm:px-8">
          <div className="mx-auto flex max-w-7xl items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-slate-950 text-cyan-200">
                <Activity className="h-6 w-6" />
              </div>
              <div>
                <h1 className="text-xl font-bold tracking-tight">CardioXAI</h1>
                <p className="text-sm font-medium text-slate-500">
                  Health intelligence access portal
                </p>
              </div>
            </div>
            <Badge tone="cyan">Secure Access</Badge>
          </div>
        </header>

        <section className="flex flex-1 items-center justify-center px-5 py-10 sm:px-8">
          <div className="w-full max-w-[760px]">
            <Card className="p-6 sm:p-8 lg:p-10">
              {isCredentialMode ? (
                <div className="flex rounded-[18px] bg-slate-100 p-1">
                  <AuthTab
                    active={mode === "login"}
                    label="Login"
                    onClick={() => {
                      setMode("login");
                      resetFeedback(setError, setNotice);
                    }}
                  />
                  <AuthTab
                    active={mode === "register"}
                    label="Register"
                    onClick={() => {
                      setMode("register");
                      resetFeedback(setError, setNotice);
                    }}
                  />
                </div>
              ) : null}

              <CardHeader
                className={isCredentialMode ? "mt-8" : ""}
                title={pageCopy.title}
                subtitle={pageCopy.subtitle}
                action={
                  <div className="hidden h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cyan-50 text-cyan-700 sm:flex">
                    <ShieldCheck className="h-6 w-6" />
                  </div>
                }
              />


              {/* Submitting the form (Login button or Enter in any field) runs the current mode's action. */}
              <form
                className="mt-7 space-y-5"
                onSubmit={async (event) => {
                  event.preventDefault();
                  if (isLoading) return;
                  setIsLoading(true);
                  setError(null);
                  setNotice(null);
                  try {
                    const result = await authenticate({
                      mode,
                      accountType,
                      fullName,
                      email,
                      password,
                      confirmPassword,
                    });
                    if (result.status === "reset_email_sent") {
                      setNotice(result.message);
                      return;
                    }
                    if (result.status === "password_updated") {
                      setNotice(result.message);
                      setPassword("");
                      setConfirmPassword("");
                      setMode("login");
                      onPasswordResetComplete?.();
                      return;
                    }
                    onAuthenticated?.(result.user.role, result.user);
                  } catch (authError) {
                    setError(authError instanceof Error ? authError.message : "Authentication failed.");
                  } finally {
                    setIsLoading(false);
                  }
                }}
              >
                {isRegister ? (
                  <fieldset disabled={isLoading}>
                    <legend className="mb-2 text-sm font-semibold text-slate-700">Register as</legend>
                    <div className="grid gap-3 sm:grid-cols-2">
                      {registrationOptions.map(({ type, label, detail, icon: Icon }) => (
                        <label key={type} className={`flex cursor-pointer items-start gap-3 rounded-2xl border p-4 transition focus-within:ring-4 focus-within:ring-cyan-100 ${
                          accountType === type ? "border-cyan-600 bg-cyan-50" : "border-slate-200 bg-white hover:border-cyan-300"
                        }`}>
                          <Icon className="mt-0.5 h-5 w-5 shrink-0 text-cyan-700" aria-hidden="true" />
                          <span className="flex-1">
                            <span className="block text-sm font-bold">{label}</span>
                            <span className="mt-1 block text-xs leading-5 text-slate-600">{detail}</span>
                          </span>
                          <input type="radio" name="accountType" aria-label={label} value={type}
                            checked={accountType === type} onChange={() => setAccountType(type)}
                            className="mt-1 h-4 w-4 shrink-0 accent-cyan-700" />
                        </label>
                      ))}
                    </div>
                    {accountType === "domain-expert" && (
                      <p role="status" className="mt-3 text-sm leading-5 text-slate-600">
                        You can use the patient dashboard while an admin reviews your request. Check your status there.
                      </p>
                    )}
                  </fieldset>
                ) : null}
                {isRegister ? (
                  <AuthField
                    label="Full name"
                    type="text"
                    placeholder="Dr. Jane Doe"
                    icon={User}
                    value={fullName}
                    onChange={setFullName}
                  />
                ) : null}
                {!isResetPassword ? (
                  <AuthField
                    label="Email address"
                    type="email"
                    placeholder="name@cardioxai.org"
                    icon={Mail}
                    value={email}
                    onChange={setEmail}
                  />
                ) : null}
                {!isForgotPassword ? (
                  <AuthField
                    label={isResetPassword ? "New password" : "Password"}
                    type="password"
                    placeholder={isResetPassword ? "Enter a new password" : "Enter your password"}
                    icon={Lock}
                    value={password}
                    onChange={setPassword}
                  />
                ) : null}
                {isRegister || isResetPassword ? (
                  <AuthField
                    label={isResetPassword ? "Confirm new password" : "Confirm password"}
                    type="password"
                    placeholder={isResetPassword ? "Re-enter your new password" : "Re-enter your password"}
                    icon={Lock}
                    value={confirmPassword}
                    onChange={setConfirmPassword}
                  />
                ) : null}

                {mode === "login" ? (
                  <div className="flex flex-col gap-3 pt-2 sm:flex-row sm:items-center sm:justify-between">
                    <label className="flex items-center gap-3 text-sm font-medium text-slate-600">
                      <input
                        type="checkbox"
                        className="h-4 w-4 rounded border-slate-300 text-cyan-600 focus:ring-cyan-100"
                      />
                      Remember this device
                    </label>
                    <button
                      type="button"
                      onClick={() => {
                        setMode("forgot-password");
                        setPassword("");
                        setConfirmPassword("");
                        resetFeedback(setError, setNotice);
                      }}
                      className="text-left text-sm font-semibold text-cyan-700 hover:text-cyan-800"
                    >
                      Forgot password?
                    </button>
                  </div>
                ) : null}

                {error ? (
                  <p className="rounded-2xl border border-red-100 bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">
                    {error}
                  </p>
                ) : null}
                {notice ? (
                  <p className="rounded-2xl border border-cyan-100 bg-cyan-50 px-4 py-3 text-sm font-semibold text-cyan-800">
                    {notice}
                  </p>
                ) : null}

                <Button className="mt-2 w-full" type="submit" disabled={isLoading}>
                  {isLoading ? "Working..." : isRegister && accountType === "domain-expert" ? "Create account and request access" : pageCopy.buttonLabel}
                  <ArrowRight className="h-4 w-4" />
                </Button>

                {!isCredentialMode ? (
                  <Button
                    className="w-full"
                    type="button"
                    variant="secondary"
                    disabled={isLoading}
                    onClick={() => {
                      setMode("login");
                      setPassword("");
                      setConfirmPassword("");
                      resetFeedback(setError, setNotice);
                    }}
                  >
                    <ArrowLeft className="h-4 w-4" />
                    Back to login
                  </Button>
                ) : null}
              </form>

            </Card>
          </div>
        </section>
      </div>
    </main>
  );
}

function getAuthPageCopy(mode: AuthMode) {
  if (mode === "register") {
    return {
      title: "Create your account",
      subtitle: "Enter your details to create an account.",
      buttonLabel: "Create Account",
    };
  }

  if (mode === "forgot-password") {
    return {
      title: "Reset your password",
      subtitle: "Enter your email and we will send a password reset link.",
      buttonLabel: "Send reset link",
    };
  }

  if (mode === "reset-password") {
    return {
      title: "Choose a new password",
      subtitle: "Enter a new password for your CardioXAI account.",
      buttonLabel: "Update password",
    };
  }

  return {
    title: "Welcome back",
    subtitle: "Sign in to open your workspace.",
    buttonLabel: "Login",
  };
}

function resetFeedback(
  setError: (value: string | null) => void,
  setNotice: (value: string | null) => void,
) {
  setError(null);
  setNotice(null);
}

function AuthTab({
  active,
  label,
  onClick,
}: {
  active: boolean;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`min-h-11 flex-1 rounded-2xl px-4 text-sm font-bold transition focus:outline-none focus:ring-4 focus:ring-cyan-100 ${
        active
          ? "bg-white text-slate-950 shadow-sm"
          : "text-slate-500 hover:text-slate-950"
      }`}
    >
      {label}
    </button>
  );
}

function AuthField({
  label,
  type,
  placeholder,
  icon: Icon,
  value,
  onChange,
}: {
  label: string;
  type: string;
  placeholder: string;
  icon: LucideIcon;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="text-sm font-semibold text-slate-700">{label}</span>
      <div className="mt-2 flex min-h-12 items-center gap-3 rounded-2xl border border-slate-200 bg-white px-4 transition focus-within:border-cyan-400 focus-within:ring-4 focus-within:ring-cyan-100">
        <Icon className="h-5 w-5 shrink-0 text-slate-400" />
        <input
          className="min-h-11 w-full bg-transparent text-sm font-medium text-slate-900 outline-none placeholder:text-slate-400"
          type={type}
          placeholder={placeholder}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      </div>
    </label>
  );
}

export async function authenticate({
  mode,
  accountType = "general-user",
  fullName,
  email,
  password,
  confirmPassword,
}: {
  mode: AuthMode;
  accountType?: AccountType;
  fullName: string;
  email: string;
  password: string;
  confirmPassword: string;
}): Promise<
  | { status: "authenticated"; user: AuthenticatedUser }
  | { status: "reset_email_sent"; message: string }
  | { status: "password_updated"; message: string }
> {
  if (!supabaseConfigured || !supabase) {
    throw new Error("Supabase is not configured.");
  }

  if (mode === "forgot-password") {
    if (!email) {
      throw new Error("Enter your email address.");
    }

    const resetResponse = await supabase.auth.resetPasswordForEmail(email, {
      redirectTo: `${window.location.origin}${window.location.pathname}`,
    });
    if (resetResponse.error) {
      throw resetResponse.error;
    }

    return {
      status: "reset_email_sent",
      message: "Password reset link sent. Check your email to continue.",
    };
  }

  if (mode === "reset-password") {
    if (!password || !confirmPassword) {
      throw new Error("Enter and confirm your new password.");
    }

    if (password !== confirmPassword) {
      throw new Error("Passwords do not match.");
    }

    const updateResponse = await supabase.auth.updateUser({ password });
    if (updateResponse.error) {
      throw updateResponse.error;
    }

    await supabase.auth.signOut();
    return {
      status: "password_updated",
      message: "Password updated. Please log in with your new password.",
    };
  }

  if (!email || !password) {
    throw new Error("Enter your email and password.");
  }

  if (mode === "register" && password !== confirmPassword) {
    throw new Error("Passwords do not match.");
  }

  const requestingExpert = mode === "register" && accountType === "domain-expert";
  if (requestingExpert && !fullName.trim()) {
    throw new Error("Enter your full name for the administrator reviewing your request.");
  }
  // Supabase records this preference during signup. Only app_metadata grants a workspace.
  const authResponse = mode === "register"
    ? await supabase.auth.signUp({ email, password, options: { data: {
        full_name: fullName.trim(),
        ...(requestingExpert ? { requested_role: "DOMAIN_EXPERT" } : {}),
      } } })
    : await supabase.auth.signInWithPassword({ email, password });
  if (authResponse.error) {
    throw authResponse.error;
  }

  // A signup response can include a user without a usable session.
  const user = authResponse.data.session?.user;
  if (!user) {
    throw new Error(mode === "register"
      ? "Registration did not start a session. Ask the project administrator to check the signup settings."
      : "Your session could not be started. Please try signing in again.");
  }

  let profile = mode === "register" ? null : await loadProfile(user.id);
  if (!profile) {
    try {
      profile = await upsertProfile({
        userId: user.id,
        fullName: user.user_metadata?.full_name || fullName.trim() || email,
        email: user.email ?? email,
      });
    } catch (error) {
      if (mode !== "register") throw error;
      throw new Error("Your account was created, but we couldn't save your profile. Sign in again to finish setup.");
    }
  }
  const appRole = workspaceRole(user.app_metadata?.role);

  return {
    status: "authenticated",
    user: {
      id: user.id,
      email: user.email ?? email,
      fullName: profile?.full_name ?? user.user_metadata?.full_name,
      role: appRole,
      expertRequested: requestingExpert || user.user_metadata?.requested_role === "DOMAIN_EXPERT",
    },
  };
}

async function upsertProfile({
  userId,
  fullName,
  email,
}: {
  userId: string;
  fullName: string;
  email: string;
}) {
  const profileResponse = await fetch(`${API_BASE_URL}/api/profile`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...await sessionHeaders() },
    body: JSON.stringify({
      user_id: userId,
      full_name: fullName,
      email,
    }),
  });

  if (!profileResponse.ok) {
    throw new Error("We couldn't save your profile. Please try signing in again later.");
  }
  const data = (await profileResponse.json()) as { profile?: { full_name?: string } };
  return data.profile ?? null;
}

async function loadProfile(userId: string): Promise<{ full_name?: string } | null> {
  const response = await fetch(`${API_BASE_URL}/api/profile/${userId}`, { headers: await sessionHeaders() });
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error("We couldn't load your profile. Please try signing in again later.");
  }
  const data = (await response.json()) as { profile?: { full_name?: string } };
  return data.profile ?? null;
}

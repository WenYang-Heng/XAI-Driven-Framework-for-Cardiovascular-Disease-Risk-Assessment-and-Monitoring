/**
 * SMTP settings for the reminder processor (e.g. a project Gmail account with an app password).
 * Same rules as server-api's email_service.py. No imports, so `node --test` can run it.
 */

export type SmtpConfig = { host: string; port: number; user: string; password: string; from: string };

type Env = (name: string) => string | undefined;

/** Null when SMTP_USER or SMTP_PASSWORD is missing. */
export function emailConfig(env: Env): SmtpConfig | null {
  const get = (name: string) => (env(name) ?? "").trim();
  const user = get("SMTP_USER");
  const password = get("SMTP_PASSWORD").replaceAll(" ", ""); // Gmail shows app passwords in groups of 4
  if (!user || !password) {
    return null;
  }
  return {
    host: get("SMTP_HOST") || "smtp.gmail.com",
    port: Number(get("SMTP_PORT") || "465"),
    user,
    password,
    // Gmail only sends as the signed-in account (or a verified alias).
    from: get("REMINDER_EMAIL_FROM") || `CardioXAI <${user}>`,
  };
}

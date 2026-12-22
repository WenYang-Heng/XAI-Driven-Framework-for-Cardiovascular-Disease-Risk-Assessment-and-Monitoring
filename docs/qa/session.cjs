// Signs a test account in for direct API calls. Uses the browser's public key only (frontend/.env).
const fs = require("fs"); const path = require("path");
const env = Object.fromEntries(fs.readFileSync(path.join(__dirname, "../../frontend/.env"), "utf8").split(/\r?\n/)
  .map((line) => line.match(/^\s*([A-Z_]+)\s*=\s*(.*?)\s*$/)).filter(Boolean).map(([, name, value]) => [name, value.replace(/^["']|["']$/g, "")]));

let headers;
/** JSON headers with a session token; signs in once per run. */
async function jsonHeaders(email, password) {
  if (headers) return headers;
  const response = await fetch(`${env.VITE_SUPABASE_URL}/auth/v1/token?grant_type=password`, {
    method: "POST", headers: { apikey: env.VITE_SUPABASE_PUBLISHABLE_KEY, "Content-Type": "application/json" }, body: JSON.stringify({ email, password }),
  });
  if (!response.ok) throw new Error(`test account sign-in failed: ${response.status}`);
  return (headers = { "Content-Type": "application/json", Authorization: `Bearer ${(await response.json()).access_token}` });
}
module.exports = { jsonHeaders };

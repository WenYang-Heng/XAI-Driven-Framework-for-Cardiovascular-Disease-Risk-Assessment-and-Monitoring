# Deploy CardioXAI on AWS Lightsail in Malaysia

For a small FYP demo, use one Ubuntu instance in **Asia Pacific (Malaysia)** (`ap-southeast-5`). You can share `https://YOUR_STATIC_IP/login` without buying a domain. The existing **CardioXAI-FYP** Supabase project remains in Singapore. Use fictional patients and demo accounts.

The public IPv4 Linux bundle with 2 vCPUs, 4 GB RAM and 80 GB SSD is [listed at US$24/month](https://aws.amazon.com/lightsail/pricing/). AWS bills by the hour up to the monthly cap. Check the price in the console, your [credits and expiration date](https://docs.aws.amazon.com/accounts/latest/reference/bcm-lite-free-tier-track.html), and other running resources. An attached static IP is included. [AWS billing details](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-frequently-asked-questions-faq-billing-and-account-management.html)

## 1. Create the instance

1. Open [Lightsail](https://lightsail.aws.amazon.com/). If Malaysia is missing, choose **Account → Profile → Supported opt-in Regions → Start opt-in**. Follow **Manage AWS profile**, select **Asia Pacific (Malaysia)** and choose **Enable**. Wait for **Enabled** in Lightsail. [AWS region instructions](https://docs.aws.amazon.com/lightsail/latest/userguide/opt-in-regions-for-lightsail-enable.html)
2. Choose **Create instance → Malaysia → Linux/Unix → OS only → Ubuntu 24.04 LTS**. Select **Dual-stack**, the **4 GB** plan, and name it `cardioxai-fyp`. Use a dedicated instance. Skip extra services and automatic snapshots for this temporary demo. Creating an instance starts billing.
3. Download the private key matching this instance from **Account → SSH keys** and keep it on your Mac. With the regional default key, choose Malaysia. [AWS SSH instructions](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-ssh-using-terminal.html)
4. Open the instance's **Networking** tab, [attach a static IPv4 address](https://docs.aws.amazon.com/lightsail/latest/userguide/lightsail-create-static-ip.html) and copy that address.
5. Check the [Lightsail firewall](https://docs.aws.amazon.com/lightsail/latest/userguide/understanding-firewall-and-port-mappings-in-amazon-lightsail.html). Remove any broader SSH rule when narrowing access. IPv4 and IPv6 rules are separate. This setup only needs IPv4 inbound.

| Inbound TCP | Source | Purpose |
| --- | --- | --- |
| 22 | Your current public IPv4 address only | Deploy from your Mac |
| 80 | All IPv4 addresses | Certificate issuance, renewal and HTTPS redirect |
| 443 | Your testers' public IPv4 addresses, or all IPv4 for a public demo | Website and API |

Leave 8000, 8001 and 5432 closed. The ML container has only an internal Docker network. The API reaches Supabase over an outbound connection.

## 2. Deploy from your Mac

Run these commands in Terminal from the project folder. Substitute the attached IP and actual downloaded key filename.

```bash
cd /path/to/CardioXAI
IP="YOUR_STATIC_IP"
KEY="$HOME/Downloads/LightsailDefaultKey-ap-southeast-5.pem"
chmod 400 "$KEY"
python3 deploy/lightsail/deploy.py --dry-run
python3 deploy/lightsail/deploy.py "$IP" --key "$KEY"
```

The dry run is offline. To test the packaging rules separately, run `python3 -m unittest discover -s deploy/lightsail`. On first connection, check the SSH host fingerprint before accepting it. The deployment command uses SSH, installs [Docker Engine and Compose](https://docs.docker.com/engine/install/ubuntu/) on a fresh Ubuntu server, and builds the app there. You only need Python 3, SSH and curl on your Mac. Keep the terminal open for the build. The first build trains the five Framingham models and calculates five global SHAP charts. The Tehran model is already trained.

The upload includes application source, the Framingham teaching CSV, the Tehran model with its reduced study table (CC BY 4.0) and the patient score card. It reads only the project URL and publishable key from `frontend/.env.local`. Your private SSH key, local backend environment, model backups, reports and Git history stay on your Mac. No AWS access keys are needed.

## GitHub Actions and releases

Use the existing [GitHub repository](https://github.com/WenYang-Heng/XAI-Driven-Framework-for-Cardiovascular-Disease-Risk-Assessment-and-Monitoring). Its public code can run on [standard GitHub-hosted Ubuntu runners for free](https://docs.github.com/en/billing/concepts/product-billing/github-actions). The [workflow](../../.github/workflows/cardioxai.yml) uses read-only repository access. It needs no AWS keys, SSH keys, hosted database password, or GitHub Actions secrets.

1. Push the reviewed app, tests, deployment files and workflow on a feature branch. Open a pull request to your integration branch, currently `dev-wy`. If GitHub Actions is disabled, ask the repository owner to enable it in **Settings → Actions → General**.
2. Check [Actions](https://github.com/WenYang-Heng/XAI-Driven-Framework-for-Cardiovascular-Disease-Risk-Assessment-and-Monitoring/actions) or the pull request's **Checks** tab. The workflow runs on pull requests and pushes to `dev-wy` and `main`. It tests the frontend, reminder schedule, API and ML service, builds all three images, validates Caddy and checks a prediction and the charts over Docker's internal network. The PostgreSQL tests run against a fresh service with an Auth table stub. They skip Supabase's hosted email scheduler. Never point these tests at a shared database because they truncate test tables.
3. After review and merge, wait for the **push** run on the target branch to pass. Use the same `IP` and `KEY` as the first deployment. Select `main` once the release is merged there.

```bash
BRANCH=dev-wy
python3 deploy/lightsail/deploy.py --github-branch "$BRANCH" --dry-run
python3 deploy/lightsail/deploy.py "$IP" --key "$KEY" --github-branch "$BRANCH"
```

The first command checks GitHub and prepares a package without contacting AWS. The second command repeats the checks, uploads that verified revision and runs the live health checks. A failed, pending or missing run stops the release before SSH. A pull request check or a manual workflow run alone cannot approve a release. Re-run the failed push job from the Actions tab after resolving a transient failure.

**This command is a manual release.** GitHub tests changes automatically. A person with the private key starts the release from an allowed IP address. To release without a command, set up [automatic releases](#automatic-releases). The checked code comes from a temporary clone, so local edits stay off the server. The command without `--github-branch` sends the local working copy and skips GitHub checks. Use it for initial setup or a deliberate local deployment.

The first build can take tens of minutes while it computes the charts on 300 examples per model. Keep Docker's build cache on the instance to reuse these results for frontend changes. The instance continues to incur its normal AWS charges during CI and between demos.

## Automatic releases

A timer on the server can release for you. Every 5 minutes it looks at `main`. If there is a new commit and its push run passed, the server downloads it, builds it with [setup.sh](setup.sh) and checks scoring, the login page and the API. If any of this fails, the previous containers come back. GitHub needs no key and no port has to be opened.

**Merging into `main` is the release.** Keep daily work on `dev-wy`. Apply any new Supabase migration before merging, because the timer does not touch the database. The Tehran model has two: apply `20261228020000_tehran_model.sql` before merging, and `20261228020100_tehran_model_default.sql` once the release is live. The older version cannot run the new default. The patient side needs one more, `20261230120000_patient_tehran_inputs.sql`: apply it **before** merging, or patients can't save a check-in. To go back to the patient score card without a new release, set `PATIENT_RISK_MODEL=fasterrisk_score_card` in the API's environment and restart it.

Install once after a normal release, from the project folder on your Mac. This leaves the timer off:

```bash
ssh -i "$KEY" "ubuntu@$IP" 'mkdir -p ~/cardioxai/auto'
scp -i "$KEY" deploy/lightsail/{auto_deploy.py,deploy.py,cardioxai-auto-deploy.service,cardioxai-auto-deploy.timer} "ubuntu@$IP:cardioxai/auto/"
ssh -i "$KEY" "ubuntu@$IP" 'sudo cp ~/cardioxai/auto/cardioxai-auto-deploy.* /etc/systemd/system/ && sudo systemctl daemon-reload && python3 ~/cardioxai/auto/auto_deploy.py --dry-run'
```

Run the rest on the server:

| To | Command |
| --- | --- |
| Turn it on | `sudo systemctl enable --now cardioxai-auto-deploy.timer` |
| Turn it off, for example before a user test | `sudo systemctl disable --now cardioxai-auto-deploy.timer` |
| See what happened | `journalctl -u cardioxai-auto-deploy -n 40` |
| See the last live and failed commits | `cat ~/cardioxai/auto-deploy.json` |
| Try a failed commit again | `python3 ~/cardioxai/auto/auto_deploy.py --retry` |

- Turning it off does not stop a release that has already started.
- A failed commit is not repeated. Push a fix, or use `--retry` if the cause was temporary.
- Nobody is notified of a failure. If the site has not changed about 15 minutes after the tests pass, check the log. A build that recalculates the charts takes longer.
- If the server restarts during a release, nothing is undone. Check the site and release by hand.
- The scripts in `~/cardioxai/auto` do not update themselves. Run the `scp` line again after changing them.

## 3. Connect sign-in and check the demo

1. Wait for **HTTPS and API ready**. The script checks a synthetic prediction, SHAP, LIME, the four charts, the public login page and the HTTPS health endpoint. It also reports the current Supabase signup setting without creating an account. [Caddy](https://caddyserver.com/docs/automatic-https) manages the [short-lived IP certificate](https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability). Keep port 80 reachable and the static IP attached throughout the demo.
2. In [Supabase URL Configuration](https://supabase.com/dashboard/project/_/auth/url-configuration), use `https://YOUR_STATIC_IP` as the Site URL and add `https://YOUR_STATIC_IP/login` to Redirect URLs. Keep `http://localhost:5173/login` if you also test locally. [Supabase redirect guidance](https://supabase.com/docs/guides/auth/redirect-urls)
3. For instant demo registration, turn off **Confirm email** in [Sign In / Providers](https://supabase.com/dashboard/project/_/auth/providers) and save. Supabase then [accepts unverified email addresses](https://supabase.com/docs/guides/auth/general-configuration). Password reset still needs working email delivery.
4. Apply the [Domain Expert migration](../../supabase/migrations/20261221155333_domain_expert_applications.sql) to the same Supabase project as the frontend and API. Keep `cardioxai_access` outside the exposed Data API schemas. For initial Admin setup, follow the [account guide](../../README.md#accounts-and-existing-records).
5. Open `https://YOUR_STATIC_IP/login`, register a **Patient**, complete a check-in and refresh to check the history. In a separate session, register a **Domain Expert**. Verify that they see a pending request and keep patient access. After verifying their identity, open **Admin → Domain Expert Requests**, approve and confirm. Use **Check status** on the applicant's dashboard and open the clinician workspace.

**Storage matters for your presentation.** Supabase Auth keeps the login. The default API stores application records in memory. Restarting or replacing the API loses those records. With an approved backend database login, put its SSL-enabled `DATABASE_URL` only in `~/cardioxai/api.env` on the instance. The [Supabase Session pooler](https://supabase.com/docs/guides/database/connecting-to-postgres) supports IPv4. The database must have the project migrations applied. Use one unquoted `NAME=value` per line, with special characters in the database password URL-encoded. Keep all server secrets out of the frontend.

For the [direct PostgreSQL endpoint](https://supabase.com/docs/guides/database/connecting-to-postgres#direct-connection), the dual-stack instance can use IPv6. Place the project's [public CA certificate](https://supabase.com/docs/guides/platform/ssl-enforcement) at `~/cardioxai/supabase-ca.crt` on Ubuntu and make it readable by the API container. Deployment detects this file and enables [the direct connection](compose.direct.yaml) for the API only. Use `sslmode=verify-full&sslrootcert=/etc/ssl/cardioxai-ca.crt&connect_timeout=10` in the connection URL. The deployment check verifies TLS and the database hostname. Keep the password in the server's owner-only `api.env`. No database port is exposed on Lightsail.

For an API database role with no direct access to `auth.users`, set `CARDIOXAI_CLINICIAN_DIRECTORY=limited` in `api.env` after providing the private `cardioxai_backend.clinician_directory` view. It should expose only `id` and `created_at` for accounts whose administrator-assigned role is `DOMAIN_EXPERT`. Keep this schema outside the Data API and restrict access to the server role. The [disposable database setup](../../.github/scripts/prepare_postgres.py) shows the view definition.

Optional OpenAI and SMTP credentials are also server-only. Leave them unset for a low-cost demo using fallback responses and in-app reminders. No email scheduler is deployed.

### Turn on the AI chatbot and action plans

Release a version that has the [usage limit](../../server-api/app/services/ai_usage_limit.py) first, because the chatbot works without signing in. Then create a separate OpenAI key for this server, set a budget on its project, and run this on your Mac:

```bash
python3 deploy/lightsail/set_openai_key.py "$IP" --key "$KEY"
```

Paste the OpenAI key at the hidden prompt. The script saves it in the server's `api.env`, restarts the API and sends one short test message. Run it again to replace the key. To turn AI off, delete the `OPENAI_API_KEY` line from `~/cardioxai/api.env` and restart the API as shown below.

| Setting in `api.env` | Default | Meaning |
| --- | --- | --- |
| `AI_LIMIT_PER_PERSON` | 30 | Chat messages, new plans and swaps in 10 minutes, per account, or per IP address when signed out |
| `AI_LIMIT_PER_DAY` | 500 | The same, for everyone together in 24 hours |
| `AI_BUDGET_RM` | 20 | Monthly budget shown on the admin's **AI Assistant** page, which warns at 80%. It never stops requests |

`0` turns a limit or the budget off. Restarting the API starts both counts again. Emergency messages are always answered. People on the same Wi-Fi share one IP address, so ask testers to sign in. The chatbot's guideline index is not deployed, so live answers cite no guidelines.

The [AI Assistant page](../../docs/ai-assistant-monitoring.md) needs the [AI counts migration](../../supabase/migrations/20261227090000_ai_events.sql). Apply it before releasing that version. If the API uses a restricted database role, also give that role `select` and `insert` on `ai_events` and a row level security policy, as its other tables have. Without the table or that access, the chatbot still answers, but nothing is counted and the page shows an error. Without `DATABASE_URL`, the counts are lost at each restart.

## Update, troubleshoot and clean up

Run the same Mac deployment command after code changes. The script keeps `~/cardioxai/api.env` and the TLS volume across releases. To check the server, SSH in from the Mac and then run the remaining commands in the Ubuntu shell.

```bash
ssh -i "$KEY" "ubuntu@$IP"
cd ~/cardioxai/current
sudo docker compose ps
sudo docker compose logs --tail 60 web api ml
```

- If SSH times out, check your current IP against the port 22 rule. If authentication fails, check the selected instance key and region.
- If HTTPS is pending, verify the attached **static IPv4**, check TCP ports 80 and 443 and inspect the web logs. Wait for a trusted certificate before entering credentials.
- If the build fails before the first launch, inspect the error in the Mac terminal. The `current` link is updated after the internal service checks pass. A retry uses cached Docker layers.
- After editing `~/cardioxai/api.env` on Ubuntu, run `sudo docker compose up -d --force-recreate --wait api` from `~/cardioxai/current`. Check that an assessment survives another API restart before relying on persistence.

**After the presentation**, save anything needed, then delete the Lightsail instance and release the static IP. Review any snapshots and remaining resources in Billing. [Stopped instances still incur charges](https://docs.aws.amazon.com/lightsail/latest/userguide/amazon-lightsail-frequently-asked-questions-faq-billing-and-account-management.html). Remove the old IP from Supabase Site URL and Redirect URLs before someone else can be assigned that IP.

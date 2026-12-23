"""Ship a minimal CardioXAI build context to an existing Ubuntu Lightsail instance."""
import argparse
from contextlib import contextmanager
import io
import ipaddress
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
DEPLOY = Path("deploy/lightsail")
REPOSITORY = "WenYang-Heng/XAI-Driven-Framework-for-Cardiovascular-Disease-Risk-Assessment-and-Monitoring"
WORKFLOW = "cardioxai.yml"
RELEASE_BRANCHES = ("main", "dev-wy")
INSTALL = """set -eu
umask 077
mkdir -p "$HOME/cardioxai"
release=$(mktemp -d "$HOME/cardioxai/release.XXXXXXXX")
umask 022
tar -xzf - --no-same-owner -C "$release"
cd "$release/deploy/lightsail"
bash setup.sh </dev/null
"""


def public_config(root, address):
    path = root / "frontend/.env.local"
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key.strip() in ("VITE_SUPABASE_URL", "VITE_SUPABASE_PUBLISHABLE_KEY"):
            values[key.strip()] = value.strip().strip("\"'")
    url = values.get("VITE_SUPABASE_URL", "").rstrip("/")
    key = values.get("VITE_SUPABASE_PUBLISHABLE_KEY", "")
    if not re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co", url):
        raise ValueError(f"Check VITE_SUPABASE_URL in {path}.")
    if not re.fullmatch(r"sb_publishable_[a-zA-Z0-9_-]+", key):
        raise ValueError(f"Use a Supabase publishable key in {path}. Secret keys are never accepted.")
    return f"PUBLIC_IP={address}\nSUPABASE_URL={url}\nSUPABASE_PUBLISHABLE_KEY={key}\n".encode()


def build_files(root):
    # The Docker allowlist also controls the SSH archive. Include uncommitted app fixes.
    names = {DEPLOY / name for name in (
        "Dockerfile", "Dockerfile.dockerignore", "compose.yaml", "compose.direct.yaml", "setup.sh", "smoke.py"
    )}
    for line in (root / DEPLOY / "Dockerfile.dockerignore").read_text().splitlines():
        if line.startswith("!"):
            pattern = line[1:]
            if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
                raise ValueError("Build inputs must be inside the checkout")
            matches = list(root.glob(pattern))
            if not matches:
                raise ValueError(f"Missing build input {line[1:]}")
            names.update(item.relative_to(root) for item in matches)
    for name in sorted(names):
        path = root / name
        if not path.is_file() or path.resolve() != path or any(p.startswith(".") for p in name.parts):
            raise ValueError(f"Invalid build input {name}")
        yield name


def package(root, address, destination, *, public_root=None):
    public = public_config(public_root or root, address)
    names = list(build_files(root))
    with tarfile.open(fileobj=destination, mode="w:gz") as archive:
        for name in names:
            # Use deterministic, container-readable modes even on a Mac with a private umask.
            info = tarfile.TarInfo(name.as_posix())
            info.mode = 0o644
            info.size = (root / name).stat().st_size
            with (root / name).open("rb") as source:
                archive.addfile(info, source)
        config = tarfile.TarInfo((DEPLOY / ".env").as_posix())
        config.mode = 0o600
        config.size = len(public)
        archive.addfile(config, io.BytesIO(public))
    size = destination.tell()
    destination.seek(0)
    print(f"Prepared {len(names)} build inputs and public settings ({size // 1024} KiB).", flush=True)


def check_push_run(branch, sha):
    """Only the latest push run for this exact commit on the selected branch counts."""
    if branch not in RELEASE_BRANCHES or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Invalid release branch or Git commit")
    # A workflow introduced on dev-wy may not exist on the default branch yet.
    url = (f"https://api.github.com/repos/{REPOSITORY}/actions/runs"
           f"?branch={branch}&event=push&head_sha={sha}&per_page=100")
    request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "CardioXAI-release"})
    try:
        with urlopen(request, timeout=20) as response:
            runs = json.load(response).get("workflow_runs", [])
    except HTTPError as error:
        error.close()
        raise RuntimeError(f"GitHub returned HTTP {error.code}. Check {WORKFLOW} on {branch} and Actions access.") from error
    except URLError as error:
        raise RuntimeError("Could not reach GitHub to verify CI.") from error
    run = next((r for r in runs if r.get("path") == f".github/workflows/{WORKFLOW}"), None)
    if not run:
        raise RuntimeError(f"No push run for {branch} at {sha[:12]}. Check the Actions tab after merging.")
    if (run.get("head_sha") != sha or run.get("head_branch") != branch or run.get("event") != "push"
            or (run.get("head_repository") or {}).get("full_name") != REPOSITORY):
        raise RuntimeError("The CI run does not match this repository, workflow, branch and commit.")
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        raise RuntimeError(f"CI has not passed for {sha[:12]} ({run.get('conclusion') or run.get('status')}).")
    print(f"GitHub Actions passed for {branch} at {sha}.", flush=True)


@contextmanager
def release_source(branch):
    if not branch:
        yield ROOT
        return
    # Keep local edits intact. Fetch once and deploy precisely the checked revision.
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp).resolve() / "source"
        subprocess.run(["git", "clone", "--quiet", "--no-checkout", "--no-tags", "--depth=1", f"--branch={branch}",
                        f"https://github.com/{REPOSITORY}.git", str(source)], check=True)
        git = ["git", "-C", str(source)]
        sha = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
        check_push_run(branch, sha)
        subprocess.run([*git, "checkout", "--quiet", "--detach", sha], check=True)
        yield source


def verify_https(address, *, local=False):
    url = f"https://{address}"
    print("Checking HTTPS, the login page and the API...", flush=True)
    curl = ["curl", "-q", "-fsS", "--max-time", "6"]
    if local:
        # On the server itself, skip the firewall but still check the real certificate.
        curl += ["--connect-to", f"{address}:443:127.0.0.1:443"]
    for _ in range(45):
        response = subprocess.run([*curl, url + "/api/health"], capture_output=True)
        if response.returncode == 0:
            try:
                if json.loads(response.stdout) == {"status": "ok", "service": "server-api"}:
                    page = subprocess.run([*curl, url + "/login"], capture_output=True)
                    if page.returncode == 0 and b'id="root"' in page.stdout and b'/assets/' in page.stdout:
                        print(f"HTTPS and API ready. Open {url}/login")
                        return
            except ValueError:
                pass
        time.sleep(3)
    raise RuntimeError("HTTPS is not ready. Check the attached IP, TCP 80/443 and the web logs in the guide.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ip", nargs="?", help="Attached Lightsail static public IPv4 address")
    parser.add_argument("--key", type=Path, help="Path to the Lightsail private SSH key on this computer")
    parser.add_argument("--dry-run", action="store_true", help="Check the package without connecting to Lightsail")
    parser.add_argument("--github-branch", choices=RELEASE_BRANCHES, help="Fetch the branch and require passing GitHub CI")
    args = parser.parse_args()
    if not args.dry_run and not (args.ip and args.key):
        parser.error("provide the static IP and --key, or run --dry-run")
    address = ipaddress.IPv4Address(args.ip or "203.0.113.10")
    if not args.dry_run and (not address.is_global or address.is_multicast):
        parser.error("use the instance's public IPv4 address")

    with tempfile.TemporaryFile() as payload:
        with release_source(args.github_branch) as source:
            package(source, address, payload, public_root=ROOT)
        if args.dry_run:
            print("Dry run passed. No Lightsail connection made.")
            return
        key = args.key.expanduser().resolve()
        if not key.is_file() or key.stat().st_mode & 0o077:
            raise ValueError("Check the SSH key path and restrict it with chmod 400 on your Mac.")
        subprocess.run(
            ["ssh", "-T", "-o", "IdentitiesOnly=yes", "-o", "ServerAliveInterval=30", "-i", str(key),
             f"ubuntu@{address}", INSTALL],
            stdin=payload, check=True,
        )
    verify_https(address)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Deployment stopped. {error}")

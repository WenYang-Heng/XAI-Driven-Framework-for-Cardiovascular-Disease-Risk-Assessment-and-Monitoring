"""Release the newest tested commit on main. A timer runs this on the Lightsail server.

If the new version does not start or answer, the previous one is put back.
"""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import deploy


BRANCH = "main"
REMOTE = f"https://github.com/{deploy.REPOSITORY}.git"
BASE = Path.home() / "cardioxai"
SERVICES = ("web", "api", "ml")


def run(*command, cwd=None):
    return subprocess.run(command, cwd=cwd, check=True, text=True, stdout=subprocess.PIPE).stdout.strip()


def docker(*arguments, cwd=None):
    return run("sudo", "-n", "docker", *arguments, cwd=cwd)


def read_state():
    """`live` is the last commit released here. `failed` is one that must not be repeated by the timer."""
    path = BASE / "auto-deploy.json"
    return json.loads(path.read_text()) if path.exists() else {}


def save_state(**state):
    draft = BASE / "auto-deploy.json.new"
    draft.write_text(json.dumps(state))
    draft.replace(BASE / "auto-deploy.json")


@contextmanager
def release_lock():
    """Shared with setup.sh, so a manual release and an automatic one cannot overlap."""
    with (BASE / "release.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def running_images(folder):
    images = {}
    for service in SERVICES:
        container = docker("compose", "ps", "-q", service, cwd=folder)
        if not container:
            raise RuntimeError(f"{service} is not running. Check the site and release by hand.")
        images[service] = docker("inspect", "--format", "{{.Image}}", container)
    return images


def download(sha, settings):
    release = Path(tempfile.mkdtemp(prefix="release.", dir=BASE))
    try:
        run("git", "clone", "--quiet", "--no-tags", "--depth=1", f"--branch={BRANCH}", REMOTE, str(release))
        if run("git", "rev-parse", "HEAD", cwd=release) != sha:
            raise RuntimeError(f"{BRANCH} changed during the download. The next check will pick it up.")
        folder = release / deploy.DEPLOY
        (folder / ".env").touch(mode=0o600)
        (folder / ".env").write_text(settings)
        return folder
    except BaseException:
        shutil.rmtree(release)
        raise


def undo(folder, images, address):
    for service, image in images.items():
        docker("tag", image, f"cardioxai-{service}:latest")
    docker("compose", "up", "-d", "--no-build", "--wait", "--wait-timeout", "180", cwd=folder)
    # Compose decides from its own labels whether to replace a container, so check what really runs.
    if running_images(folder) != images:
        raise RuntimeError("The new version is still running.")
    link = BASE / "current.new"
    link.unlink(missing_ok=True)
    link.symlink_to(folder)
    link.replace(BASE / "current")
    deploy.verify_https(address, local=True)


def release(sha, state):
    live = (BASE / "current").resolve(strict=True)
    settings = (live / ".env").read_text()
    address = dict(line.split("=", 1) for line in settings.splitlines() if "=" in line)["PUBLIC_IP"]
    # Start only from a working site. Otherwise there is nothing good to go back to.
    deploy.verify_https(address, local=True)
    images = running_images(live)
    folder = download(sha, settings)
    # Recorded first, so a release cut off by a restart is not repeated every few minutes.
    save_state(**{**state, "failed": sha})
    for service, image in images.items():
        docker("tag", image, f"cardioxai-{service}:previous")
    print(f"Releasing {sha[:12]}.", flush=True)
    try:
        subprocess.run(["bash", "setup.sh"], cwd=folder, stdin=subprocess.DEVNULL, check=True,
                       env={**os.environ, "CARDIOXAI_RELEASE_LOCKED": "1"})
        deploy.verify_https(address, local=True)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Release failed. {error} Putting the previous version back.", flush=True)
        try:
            undo(live, images, address)
        except (OSError, RuntimeError, subprocess.CalledProcessError) as problem:
            raise RuntimeError(f"{sha[:12]} failed and the previous version could not be restored. "
                               f"Release by hand now. {problem}") from error
        raise RuntimeError(f"{sha[:12]} failed. The previous version is back.") from error
    save_state(live=sha)
    print(f"{sha[:12]} is live.", flush=True)


def update(*, retry=False, dry_run=False):
    with release_lock() as free:
        if not free:
            print("Another release is running.")
            return
        state = read_state()
        sha = run("git", "ls-remote", "--exit-code", REMOTE, f"refs/heads/{BRANCH}").split()[0]
        done = sha == state.get("live") or (sha == state.get("failed") and not retry)
        if dry_run:
            print(f"Newest on {BRANCH}: {sha[:12]}. Recorded here: {state or 'nothing yet'}.")
        if done:
            return
        try:
            deploy.check_push_run(BRANCH, sha)
        except RuntimeError as reason:
            print(f"Not releasing yet. {reason}")
            return
        if dry_run:
            print("This commit would be released.")
            return
        release(sha, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Say what would happen without releasing")
    parser.add_argument("--retry", action="store_true", help="Try the newest commit again after it failed")
    args = parser.parse_args()
    update(retry=args.retry, dry_run=args.dry_run)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Automatic release stopped. {error}")

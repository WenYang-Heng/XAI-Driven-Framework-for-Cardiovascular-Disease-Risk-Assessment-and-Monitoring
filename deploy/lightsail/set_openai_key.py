"""Put your OpenAI key on the Lightsail server and check that it works.

Run on your Mac. You paste the key at a hidden prompt. It goes over SSH into the server's private api.env and is never
printed, saved on this computer or passed as a command argument.
"""
import argparse
from getpass import getpass
import ipaddress
from pathlib import Path
import re
import subprocess
import sys


# Reads the key from standard input. Every other line of api.env is kept.
INSTALL = r"""set -eu
umask 077
base="$HOME/cardioxai"
IFS= read -r key
exec 9>>"$base/release.lock"
if ! flock -n 9; then
  echo 'A release is running. Nothing was changed. Try again when it has finished.' >&2
  exit 1
fi
touch "$base/api.env"
draft=$(mktemp "$base/api.env.XXXXXXXX")
trap 'rm -f "$draft"' EXIT
awk '!/^OPENAI_API_KEY=/' "$base/api.env" > "$draft"
printf 'OPENAI_API_KEY=%s\n' "$key" >> "$draft"
mv "$draft" "$base/api.env"
cd "$base/current"
echo 'Key saved. Restarting the API...'
sudo docker compose up -d --force-recreate --wait api </dev/null
sudo docker compose exec -T api python -c '
import sys
from app.services.chatbot_ai_service import generate_ai_reply
try:
    generate_ai_reply("Hello", {}, [])
except Exception as error:
    # The message can repeat part of the key, so only the kind of error is shown.
    reason = getattr(error, "code", None) or type(error).__name__
    sys.exit(f"The key is saved, but OpenAI did not answer: {reason}")
' </dev/null
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ip", type=ipaddress.IPv4Address, help="Attached Lightsail static public IPv4 address")
    parser.add_argument("--key", type=Path, required=True, help="Path to the Lightsail private SSH key on this computer")
    args = parser.parse_args()
    pem = args.key.expanduser().resolve()
    if not pem.is_file():
        raise ValueError(f"No SSH key at {pem}.")
    secret = getpass("Paste your OpenAI key (nothing will show), then press Enter: ").strip()
    if not re.fullmatch(r"sk-[A-Za-z0-9_-]{20,}", secret):
        raise ValueError("That does not look like an OpenAI key. It starts with sk- and has no spaces. Nothing was sent.")
    subprocess.run(["ssh", "-T", "-o", "IdentitiesOnly=yes", "-i", str(pem), f"ubuntu@{args.ip}", INSTALL],
                   input=f"{secret}\n", text=True, check=True)
    print("The AI chatbot is on. OpenAI answered a test message.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        sys.exit("Stopped. The reason is above.")
    except (OSError, ValueError) as error:
        sys.exit(f"Stopped. {error}")

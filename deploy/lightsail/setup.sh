#!/usr/bin/env bash
# Run by deploy.py in a fresh release directory on a dedicated Ubuntu host.
set -euo pipefail
cd "$(dirname "$0")"
source /etc/os-release
if [[ "$ID" != ubuntu ]]; then
  echo 'Choose the Ubuntu 24.04 LTS operating-system-only blueprint.' >&2
  exit 1
fi

# auto_deploy.py already holds this lock when it calls setup.sh.
if [[ -z "${CARDIOXAI_RELEASE_LOCKED:-}" ]]; then
  exec 9>>"$HOME/cardioxai/release.lock"
  if ! flock -n 9; then
    echo 'Another release is running. Try again when it has finished.' >&2
    exit 1
  fi
fi

if ! command -v docker >/dev/null; then
  # Wait for initial package setup on a newly launched Lightsail instance.
  if command -v cloud-init >/dev/null; then
    cloud-init status --wait || [[ $? == 2 ]]
  fi
  sudo apt-get update
  sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y ca-certificates curl
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
  sudo apt-get update
  sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
sudo systemctl enable --now docker
sudo docker compose version

base="$HOME/cardioxai"
touch "$base/api.env"
chmod 600 "$base/api.env"
ln -sfn "$base/api.env" api.env
if [[ -f "$base/supabase-ca.crt" ]]; then
  ln -sfn "$base/supabase-ca.crt" supabase-ca.crt
  ln -sfn compose.direct.yaml compose.override.yaml
fi
sudo docker compose config --quiet
# Limit parallel builds on the 4 GB instance. Keep the current app up during builds.
sudo docker compose --parallel 1 build
sudo docker compose up -d --no-build --wait --wait-timeout 180

# Exercise the internal network, real scoring and chart data without saving a record.
sudo docker compose exec -T api python - < smoke.py
ln -sfnT "$PWD" "$base/current"

#!/usr/bin/env bash
# One-command deployment of the Nexus suite on an Ubuntu VPS behind Cloudflare.
#
# Prerequisites (prepare BEFORE running):
#   - DNS @ and www -> VPS IP, Cloudflare proxy ON (orange cloud).
#   - Cloudflare Origin Certificate at deploy/certs/origin.pem + origin.key.
#   - Filled .env.production (copy .env.production.example; no secrets in Git).
#   - Your current public IP for SSH admin access.
#
# Usage:
#   sudo bash deploy/vps/deploy.sh --domain nexus.example.com --admin-ip 203.0.113.5
#   sudo bash deploy/vps/deploy.sh --domain nexus.example.com --admin-ip 203.0.113.5 --dry-run
set -euo pipefail

DOMAIN=""
ADMIN_IP=""
REPO="https://github.com/wakewake88/nexus-lead-suite.git"
DIR="/opt/nexus-lead-suite"
DRY_RUN=0
TUNNEL=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain) DOMAIN="${2:-}"; shift 2 ;;
    --admin-ip) ADMIN_IP="${2:-}"; shift 2 ;;
    --repo) REPO="${2:-}"; shift 2 ;;
    --dir) DIR="${2:-}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --tunnel) TUNNEL=1; shift ;;
    *) echo "unknown argument: $1" >&2; echo "usage: $0 --domain <domain> [--admin-ip <ip>] [--repo <url>] [--dir <path>] [--tunnel] [--dry-run]" >&2; exit 2 ;;
  esac
done

if [[ -z "$DOMAIN" ]]; then
  echo "--domain is required" >&2
  exit 2
fi
if [[ $TUNNEL -eq 0 && -z "$ADMIN_IP" ]]; then
  echo "--admin-ip is required unless --tunnel is used" >&2
  exit 2
fi
if ! [[ "$DOMAIN" =~ ^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$ ]]; then
  echo "invalid domain: $DOMAIN" >&2
  exit 2
fi
if [[ -n "$ADMIN_IP" ]] && ! [[ "$ADMIN_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "invalid admin IPv4: $ADMIN_IP" >&2
  exit 2
fi

run() {
  if [[ $DRY_RUN -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

say() { echo; echo "==> $*"; }

MODE="Cloudflare Tunnel (no open ports)"
[[ $TUNNEL -eq 0 ]] && MODE="Cloudflare Proxy + origin firewall"
say " repository: $REPO | domain: $DOMAIN | mode: $MODE | admin SSH: ${ADMIN_IP:-none} | dry-run: $DRY_RUN"

# ---------------------------------------------------------------------------
# 0) Base tools (idempotent).
# ---------------------------------------------------------------------------
if ! command -v git >/dev/null 2>&1 || ! command -v python3 >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1; then
  run apt-get update
  run apt-get install -y git python3 curl ca-certificates
fi

if ! command -v docker >/dev/null 2>&1; then
  say "installing Docker CE + Compose plugin"
  run apt-get update
  run apt-get install -y ca-certificates curl gnupg
  run install -m 0755 -d /etc/apt/keyrings
  run bash -c 'curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg'
  run chmod a+r /etc/apt/keyrings/docker.gpg
  run bash -c 'echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list'
  run apt-get update
  run apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

# ---------------------------------------------------------------------------
# 1) Fetch/update source.
# ---------------------------------------------------------------------------
if [[ -d "$DIR/.git" ]]; then
  say "updating $DIR"
  run git -C "$DIR" pull --ff-only
else
  say "cloning into $DIR"
  run git clone "$REPO" "$DIR"
fi
cd "$DIR"

# ---------------------------------------------------------------------------
# 2) Preflight — fail loudly instead of deploying an insecure setup.
# ---------------------------------------------------------------------------
say "preflight checks"
[[ -f .env.production ]] || { echo "missing .env.production — copy .env.production.example and fill it" >&2; exit 2; }
if [[ $TUNNEL -eq 1 ]]; then
  grep -Eq '^TUNNEL_TOKEN=.+$' .env.production || { echo "set TUNNEL_TOKEN from Cloudflare Zero Trust → Networks → Tunnels" >&2; exit 2; }
else
  [[ -f deploy/certs/origin.pem && -f deploy/certs/origin.key ]] || { echo "missing Cloudflare Origin Certificate in deploy/certs/" >&2; exit 2; }
fi
grep -Eq '^NEXUS_(API_TOKEN|JWT_SECRET)=.+$' .env.production || { echo "set NEXUS_API_TOKEN or NEXUS_JWT_SECRET in .env.production" >&2; exit 2; }
grep -Eq '^POSTGRES_PASSWORD=.+$' .env.production || { echo "set POSTGRES_PASSWORD in .env.production" >&2; exit 2; }
grep -q "NEXUS_CORS_ORIGINS=https://$DOMAIN" .env.production || { echo "NEXUS_CORS_ORIGINS must include https://$DOMAIN" >&2; exit 2; }
grep -q '^NEXUS_DELIVERY_MODE=demo' .env.production && echo "note: delivery_mode=demo — no real WhatsApp sends until Meta approves templates" || true
echo "preflight OK"

# ---------------------------------------------------------------------------
# 3) Generate origin config + Cloudflare ranges, then apply the firewall.
# ---------------------------------------------------------------------------
if [[ $TUNNEL -eq 0 ]]; then
  say "generating origin config and Cloudflare IP ranges"
  run python3 tools/build_origin_config.py
  run python3 tools/fetch_cloudflare_ips.py

  say "firewall (Cloudflare-only 80/443, SSH from $ADMIN_IP)"
  run bash deploy/vps/harden-origin.sh --dry-run --admin-ip "$ADMIN_IP"
  if [[ $DRY_RUN -eq 0 ]]; then
    run bash deploy/vps/harden-origin.sh --admin-ip "$ADMIN_IP"
  fi
else
  say "tunnel mode: no published ports, no origin certificate, no firewall changes"
fi

# ---------------------------------------------------------------------------
# 4) Start the stack.
# ---------------------------------------------------------------------------
if [[ $TUNNEL -eq 1 ]]; then
  COMPOSE=(docker compose --env-file .env.production -f deploy/docker-compose.yml -f deploy/docker-compose.tunnel.yml)
else
  COMPOSE=(docker compose --env-file .env.production -f deploy/docker-compose.yml -f deploy/docker-compose.prod.yml)
fi
if [[ $DRY_RUN -eq 1 ]]; then
  echo "[dry-run] ${COMPOSE[@]} up -d --build"
  echo "[dry-run] curl -fsS https://$DOMAIN/health"
  echo "dry run complete — nothing was applied"
  exit 0
fi

say "building and starting containers"
"${COMPOSE[@]}" up -d --build

say "health check through Cloudflare"
curl -fsS "https://$DOMAIN/health"
echo

say "integration flags"
curl -fsS "https://$DOMAIN/api/v1/integrations/status" || true
echo

say "done"
echo "UI:      https://$DOMAIN/screens/index.html"
echo "Privacy: https://$DOMAIN/legal/privacy.html"
echo "Terms:   https://$DOMAIN/legal/terms.html"
if [[ $TUNNEL -eq 0 ]]; then
  echo "Refresh Cloudflare ranges monthly: python3 tools/fetch_cloudflare_ips.py && sudo bash deploy/vps/harden-origin.sh --admin-ip $ADMIN_IP"
else
  echo "Tunnel mode: rotate TUNNEL_TOKEN in Cloudflare Zero Trust when needed; no IP ranges to refresh."
fi

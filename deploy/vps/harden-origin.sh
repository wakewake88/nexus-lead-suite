#!/usr/bin/env bash
# Restrict origin ports 80/443 to Cloudflare ranges only.
# Usage:  sudo bash deploy/vps/harden-origin.sh --admin-ip 203.0.113.5
#         bash deploy/vps/harden-origin.sh --dry-run --admin-ip 203.0.113.5
#
# Requires: ufw, and deploy/vps/cloudflare-ips.txt from tools/fetch_cloudflare_ips.py
# WARNING: set the DNS record to Cloudflare "Proxied" (orange cloud) BEFORE running this.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
IPS_FILE="$ROOT/deploy/vps/cloudflare-ips.txt"
DRY_RUN=0
ADMIN_IP=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --admin-ip)
      ADMIN_IP="${2:-}"
      shift 2
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    *)
      echo "unknown argument: $1" >&2
      echo "usage: $0 [--dry-run] --admin-ip <your-public-ip>" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$ADMIN_IP" ]]; then
  echo "--admin-ip is required so SSH is not locked out" >&2
  exit 2
fi
if [[ ! -f "$IPS_FILE" ]]; then
  echo "missing $IPS_FILE — run: python tools/fetch_cloudflare_ips.py" >&2
  exit 2
fi
if ! command -v ufw >/dev/null 2>&1; then
  echo "ufw is not installed. Install it first: sudo apt-get update && sudo apt-get install -y ufw" >&2
  exit 2
fi

mapfile -t RANGES < <(grep -E '^[0-9a-fA-F:.]+/[0-9]+$' "$IPS_FILE" || true)
if [[ ${#RANGES[@]} -eq 0 ]]; then
  echo "no CIDR ranges found in $IPS_FILE" >&2
  exit 2
fi

run() {
  if [[ $DRY_RUN -eq 1 ]]; then
    echo "[dry-run] $*"
  else
    "$@"
  fi
}

echo "Cloudflare ranges: ${#RANGES[@]} | admin SSH: $ADMIN_IP | dry-run: $DRY_RUN"
run ufw default deny incoming
run ufw default allow outgoing
run ufw allow from "$ADMIN_IP" to any port 22 proto tcp comment 'nexus-admin-ssh'
for cidr in "${RANGES[@]}"; do
  run ufw allow from "$cidr" to any port 80 proto tcp comment 'nexus-cloudflare-http'
  run ufw allow from "$cidr" to any port 443 proto tcp comment 'nexus-cloudflare-https'
done
if [[ $DRY_RUN -eq 1 ]]; then
  echo "Dry run complete. Re-run without --dry-run as root to apply."
else
  run ufw --force enable
  ufw status verbose | head -40
  echo "Applied. Refresh ranges monthly: python tools/fetch_cloudflare_ips.py && sudo bash $0 --admin-ip $ADMIN_IP"
fi

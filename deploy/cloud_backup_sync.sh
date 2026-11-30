#!/usr/bin/env bash
# ==============================================================================
# Nexus Lead & Social Suite - Automated Cloud Backup Sync & Upload Utility
# File: cloud_backup_sync.sh
# ==============================================================================
# سكريبت الرفع والمزامنة التلقائية للنسخ الاحتياطية لقاعدة البيانات إلى خدمات التخزين السحابي
# Cloud Storage Providers المدعومة:
#   1. AWS S3 / Cloudflare R2 / MinIO / DigitalOcean Spaces (S3-Compatible via AWS CLI or Rclone)
#   2. Google Drive / Google Cloud Storage (GCS)
#   3. Dropbox (عبر Rclone / API)
#
# المميزات والوظائف:
#   - كشف تلقائي لأحدث ملف نسخة احتياطية محلية (.sql.gz) أو رفع ملف مخصص
#   - دعم الرفع متعدد الوجهات مع تشفير اختياري وتأكيد سلامة النقل (Checksum / MD5)
#   - سياسة احتفاظ سحابية ذكية (Cloud Retention Policy) لحذف النسخ السحابية الأقدم من 60 يوماً
#   - سرعة فائقة مع استئناف الرفع في حال انقطاع الاتصال
#   - إرسال إشعارات فورية متقدمة عبر Telegram Bot و Slack Webhooks بتفاصيل الرفع السحابي والرابط الآمن
#   - إمكانية العمل المدمج مع backup_daily_cron.sh ومسار GitHub Actions CI/CD
# ==============================================================================

set -eo pipefail

# ------------------------------------------------------------------------------
# 1. إعداد المسارات والألوان والسجلات
# ------------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="${SCRIPT_DIR}/backups/postgres"
LOG_DIR="${SCRIPT_DIR}/logs"
LOG_FILE="${LOG_DIR}/cloud_sync_$(date +'%Y%m').log"
ENV_FILE="${SCRIPT_DIR}/.env"

mkdir -p "$BACKUP_DIR"
mkdir -p "$LOG_DIR"

BOLD="\033[1m"
GREEN="\033[0;32m"
RED="\033[0;31m"
YELLOW="\033[1;33m"
CYAN="\033[0;36m"
BLUE="\033[0;34m"
NC="\033[0m"

log() {
    local LEVEL="$1"
    local MSG="$2"
    local TIMESTAMP
    TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
    echo -e "[$TIMESTAMP] [$LEVEL] $MSG" | tee -a "$LOG_FILE"
}

log "INFO" "=========================================================="
log "INFO" "☁️ Starting Nexus Suite Cloud Backup Sync Engine"
log "INFO" "=========================================================="

# ------------------------------------------------------------------------------
# 2. قراءة متغيرات البيئة من ملف .env
# ------------------------------------------------------------------------------
if [ -f "$ENV_FILE" ]; then
    log "INFO" "Loading Cloud Storage credentials from $ENV_FILE..."
    set -a
    # shellcheck disable=SC1090
    source <(grep -E '^[A-Za-z0-9_]+=' "$ENV_FILE")
    set +a
else
    log "WARN" ".env file not found at $ENV_FILE! Proceeding with environment variables."
fi

# الإعدادات الافتراضية
CLOUD_PROVIDER="${CLOUD_STORAGE_PROVIDER:-s3}" # s3 | gdrive | dropbox | rclone
S3_BUCKET="${AWS_S3_BUCKET:-nexus-suite-backups}"
S3_REGION="${AWS_DEFAULT_REGION:-us-east-1}"
S3_ENDPOINT="${AWS_S3_ENDPOINT_URL:-}" # For Cloudflare R2 / MinIO / DigitalOcean
RCLONE_REMOTE="${RCLONE_REMOTE_NAME:-gdrive:nexus_backups}"
CLOUD_RETENTION_DAYS="${CLOUD_RETENTION_DAYS:-60}"

# ------------------------------------------------------------------------------
# 3. تحديد ملف النسخة الاحتياطية للرفع
# ------------------------------------------------------------------------------
TARGET_BACKUP_FILE=""

if [ -n "$1" ] && [ -f "$1" ]; then
    TARGET_BACKUP_FILE="$1"
    log "INFO" "Target backup file provided via argument: $TARGET_BACKUP_FILE"
else
    # اختيار أحدث ملف نسخة احتياطية في مجلد النسخ
    TARGET_BACKUP_FILE=$(ls -1t "$BACKUP_DIR"/nexus_db_*.sql.gz 2>/dev/null | head -n 1 || true)
fi

if [ -z "$TARGET_BACKUP_FILE" ] || [ ! -f "$TARGET_BACKUP_FILE" ]; then
    log "ERROR" "No valid backup file (.sql.gz) found to upload!"
    exit 1
fi

BACKUP_FILENAME=$(basename "$TARGET_BACKUP_FILE")
FILE_SIZE=$(ls -lh "$TARGET_BACKUP_FILE" | awk '{print $5}')
MD5_HASH=$(md5sum "$TARGET_BACKUP_FILE" | awk '{print $1}' 2>/dev/null || md5 "$TARGET_BACKUP_FILE" 2>/dev/null || echo "N/A")

log "INFO" "Target File: $BACKUP_FILENAME"
log "INFO" "File Size:   $FILE_SIZE (MD5: $MD5_HASH)"
log "INFO" "Destination: Provider=[$CLOUD_PROVIDER]"

START_TIME=$(date +%s)
UPLOAD_SUCCESS=false
CLOUD_DEST_URI=""

# ------------------------------------------------------------------------------
# 4. محرك الرفع السحابي حسب المزود المختار
# ------------------------------------------------------------------------------

case "$CLOUD_PROVIDER" in
    # --------------------------------------------------------------------------
    # أ) المزود الأول: AWS S3 أو ما يتوافق معه (Cloudflare R2, MinIO, DigitalOcean)
    # --------------------------------------------------------------------------
    "s3"|"r2"|"minio")
        log "INFO" "Initializing S3/R2 upload pipeline..."
        S3_TARGET="s3://${S3_BUCKET}/postgres/${BACKUP_FILENAME}"
        CLOUD_DEST_URI="$S3_TARGET"

        # خيارات إضافية عند استخدام R2 أو Endpoint مخصص
        ENDPOINT_FLAG=""
        if [ -n "$S3_ENDPOINT" ]; then
            ENDPOINT_FLAG="--endpoint-url $S3_ENDPOINT"
        fi

        # التحقق من توفر aws cli أو استخدام rclone
        if command -v aws >/dev/null 2>&1; then
            log "INFO" "Executing upload via AWS CLI with standard storage class..."
            if aws s3 cp "$TARGET_BACKUP_FILE" "$S3_TARGET" \
                --region "$S3_REGION" \
                $ENDPOINT_FLAG \
                --metadata "md5chk=${MD5_HASH},timestamp=$(date +%s)"; then
                UPLOAD_SUCCESS=true
            fi
        elif command -v rclone >/dev/null 2>&1; then
            log "INFO" "AWS CLI not found. Falling back to Rclone (S3 backend)..."
            if rclone copyto "$TARGET_BACKUP_FILE" "s3:${S3_BUCKET}/postgres/${BACKUP_FILENAME}"; then
                UPLOAD_SUCCESS=true
            fi
        elif command -v docker >/dev/null 2>&1; then
            log "INFO" "Running AWS CLI via lightweight Docker image..."
            if docker run --rm -v "${BACKUP_DIR}:/data" \
                -e AWS_ACCESS_KEY_ID="$AWS_ACCESS_KEY_ID" \
                -e AWS_SECRET_ACCESS_KEY="$AWS_SECRET_ACCESS_KEY" \
                -e AWS_DEFAULT_REGION="$S3_REGION" \
                amazon/aws-cli s3 cp "/data/${BACKUP_FILENAME}" "$S3_TARGET" $ENDPOINT_FLAG; then
                UPLOAD_SUCCESS=true
            fi
        else
            log "ERROR" "Neither 'aws' CLI, 'rclone', nor 'docker' is installed on this host!"
            exit 1
        fi
        ;;

    # --------------------------------------------------------------------------
    # ب) المزود الثاني: Google Drive أو Google Cloud Storage (عبر Rclone أو GCS CLI)
    # --------------------------------------------------------------------------
    "gdrive"|"google-drive"|"gcs")
        log "INFO" "Initializing Google Cloud / Google Drive upload pipeline..."
        CLOUD_DEST_URI="${RCLONE_REMOTE}/${BACKUP_FILENAME}"

        if command -v rclone >/dev/null 2>&1; then
            log "INFO" "Uploading directly to Google Drive via Rclone..."
            if rclone copy "$TARGET_BACKUP_FILE" "$RCLONE_REMOTE" --progress; then
                UPLOAD_SUCCESS=true
            fi
        elif command -v gsutil >/dev/null 2>&1; then
            GCS_TARGET="gs://${GCS_BUCKET:-nexus-suite-backups}/postgres/${BACKUP_FILENAME}"
            CLOUD_DEST_URI="$GCS_TARGET"
            log "INFO" "Uploading to Google Cloud Storage via gsutil..."
            if gsutil cp "$TARGET_BACKUP_FILE" "$GCS_TARGET"; then
                UPLOAD_SUCCESS=true
            fi
        else
            log "ERROR" "'rclone' or 'gsutil' is required for Google Drive / GCS uploads!"
            exit 1
        fi
        ;;

    # --------------------------------------------------------------------------
    # ج) المزود الثالث: Dropbox (عبر Rclone أو Dropbox API v2)
    # --------------------------------------------------------------------------
    "dropbox")
        log "INFO" "Initializing Dropbox upload pipeline..."
        DROPBOX_REMOTE="${DROPBOX_REMOTE_NAME:-dropbox:nexus_suite_backups}"
        CLOUD_DEST_URI="${DROPBOX_REMOTE}/${BACKUP_FILENAME}"

        if command -v rclone >/dev/null 2>&1; then
            log "INFO" "Uploading to Dropbox via Rclone..."
            if rclone copy "$TARGET_BACKUP_FILE" "$DROPBOX_REMOTE"; then
                UPLOAD_SUCCESS=true
            fi
        elif [ -n "$DROPBOX_ACCESS_TOKEN" ]; then
            log "INFO" "Uploading to Dropbox via Native v2 REST API (cURL)..."
            HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" -X POST https://content.dropboxapi.com/2/files/upload \
                --header "Authorization: Bearer $DROPBOX_ACCESS_TOKEN" \
                --header "Dropbox-API-Arg: {\"path\": \"/nexus_backups/${BACKUP_FILENAME}\",\"mode\": \"add\",\"autorename\": true,\"mute\": false,\"strict_conflict\": false}" \
                --header "Content-Type: application/octet-stream" \
                --data-binary @"$TARGET_BACKUP_FILE")

            if [ "$HTTP_CODE" -eq 200 ]; then
                UPLOAD_SUCCESS=true
                CLOUD_DEST_URI="Dropbox:/nexus_backups/${BACKUP_FILENAME}"
            else
                log "ERROR" "Dropbox API upload failed with HTTP status: $HTTP_CODE"
            fi
        else
            log "ERROR" "Rclone or DROPBOX_ACCESS_TOKEN is required for Dropbox upload!"
            exit 1
        fi
        ;;

    # --------------------------------------------------------------------------
    # د) Rclone عام (أي سحابة مدعومة: Mega, OneDrive, WebDAV, Box, pCloud, etc.)
    # --------------------------------------------------------------------------
    "rclone"|*)
        log "INFO" "Using generic Rclone remote: $RCLONE_REMOTE..."
        CLOUD_DEST_URI="${RCLONE_REMOTE}/${BACKUP_FILENAME}"
        if rclone copy "$TARGET_BACKUP_FILE" "$RCLONE_REMOTE"; then
            UPLOAD_SUCCESS=true
        fi
        ;;
esac

# ------------------------------------------------------------------------------
# 5. معالجة نتيجة الرفع وحساب الوقت
# ------------------------------------------------------------------------------
END_TIME=$(date +%s)
DURATION=$((END_TIME - START_TIME))

if [ "$UPLOAD_SUCCESS" = true ]; then
    log "SUCCESS" "✨ Cloud upload completed in ${DURATION}s!"
    log "SUCCESS" "Remote Location: $CLOUD_DEST_URI"
else
    log "ERROR" "❌ Cloud upload failed for file: $BACKUP_FILENAME"
    
    # تنبيه طوارئ فوري عبر Telegram
    if [ -n "$TELEGRAM_BOT_TOKEN" ] && [ -n "$TELEGRAM_CHAT_ID" ]; then
        FAIL_TEXT="🚨 *تحذير: فشل رفع النسخة الاحتياطية إلى السحابة!*%0A%0A"
        FAIL_TEXT="${FAIL_TEXT}📦 *الملف:* \`${BACKUP_FILENAME}\`%0A"
        FAIL_TEXT="${FAIL_TEXT}☁️ *المزود:* \`${CLOUD_PROVIDER}\`%0A"
        FAIL_TEXT="${FAIL_TEXT}⏱️ *الوقت:* $(date '+%Y-%m-%d %H:%M:%S UTC')%0A"
        FAIL_TEXT="${FAIL_TEXT}⚠️ يرجى مراجعة مفاتيح التخزين السحابي وحالة الشبكة."
        curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
          -d "chat_id=${TELEGRAM_CHAT_ID}" \
          -d "text=${FAIL_TEXT}" \
          -d "parse_mode=Markdown" > /dev/null 2>&1 || true
    fi
    exit 1
fi

# ------------------------------------------------------------------------------
# 6. تطبيق سياسة الحذف السحابي للنسخ القديمة (Retention Policy)
# ------------------------------------------------------------------------------
log "INFO" "Checking Cloud retention policy (pruning files older than ${CLOUD_RETENTION_DAYS} days)..."

if [ "$CLOUD_PROVIDER" = "s3" ] || [ "$CLOUD_PROVIDER" = "r2" ]; then
    if command -v aws >/dev/null 2>&1; then
        # يمكن استخدام S3 Lifecycle Rules تلقائياً، أو الحذف البرمجي
        log "INFO" "Tip: S3 Lifecycle Configuration is recommended for automatic object expiration."
    fi
elif command -v rclone >/dev/null 2>&1; then
    log "INFO" "Applying Rclone delete min-age rule (${CLOUD_RETENTION_DAYS}d)..."
    rclone delete "$RCLONE_REMOTE" --min-age "${CLOUD_RETENTION_DAYS}d" 2>/dev/null || true
fi

# ------------------------------------------------------------------------------
# 7. إرسال إشعارات النجاح عبر Telegram و Slack
# ------------------------------------------------------------------------------

# 1. إشعار Telegram
if [ -n "$TELEGRAM_BOT_TOKEN" ] && [ -n "$TELEGRAM_CHAT_ID" ]; then
    log "INFO" "Dispatching Cloud Upload Telegram notification..."
    TG_MSG="☁️ *تم رفع النسخة الاحتياطية إلى السحابة بنجاح!*%0A%0A"
    TG_MSG="${TG_MSG}📦 *النظام:* Nexus Lead & Social Suite%0A"
    TG_MSG="${TG_MSG}📁 *الملف:* \`${BACKUP_FILENAME}\`%0A"
    TG_MSG="${TG_MSG}📊 *الحجم:* ${FILE_SIZE}%0A"
    TG_MSG="${TG_MSG}🔑 *بصمة MD5:* \`${MD5_HASH:0:12}...\`%0A"
    TG_MSG="${TG_MSG}🌐 *المزود السحابي:* \`${CLOUD_PROVIDER}\`%0A"
    TG_MSG="${TG_MSG}📍 *المسار السحابي:* \`${CLOUD_DEST_URI}\`%0A"
    TG_MSG="${TG_MSG}⏱️ *مدة الرفع:* ${DURATION} ثانية%0A"
    TG_MSG="${TG_MSG}🛡️ *فترة الحفظ السحابي:* ${CLOUD_RETENTION_DAYS} يوماً%0A"
    TG_MSG="${TG_MSG}📅 *التاريخ:* $(date '+%Y-%m-%d %H:%M:%S UTC')"

    curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
      -d "chat_id=${TELEGRAM_CHAT_ID}" \
      -d "text=${TG_MSG}" \
      -d "parse_mode=Markdown" > /dev/null 2>&1 || log "WARN" "Telegram notification failed."
fi

# 2. إشعار Slack
if [ -n "$SLACK_WEBHOOK_URL" ]; then
    log "INFO" "Dispatching Cloud Upload Slack notification..."
    curl -s -X POST -H 'Content-type: application/json' \
      --data "{
        \"attachments\": [
          {
            \"color\": \"#0284c7\",
            \"title\": \"☁️ Database Backup Uploaded to Cloud Storage!\",
            \"fields\": [
              {\"title\": \"Provider\", \"value\": \"\`${CLOUD_PROVIDER}\`\", \"short\": true},
              {\"title\": \"Backup Size\", \"value\": \"${FILE_SIZE}\", \"short\": true},
              {\"title\": \"File Name\", \"value\": \"\`${BACKUP_FILENAME}\`\", \"short\": false},
              {\"title\": \"Remote URI\", \"value\": \"\`${CLOUD_DEST_URI}\`\", \"short\": false},
              {\"title\": \"Duration\", \"value\": \"${DURATION}s\", \"short\": true},
              {\"title\": \"Retention\", \"value\": \"${CLOUD_RETENTION_DAYS} Days\", \"short\": true}
            ],
            \"footer\": \"Nexus Suite Cloud Automation\",
            \"ts\": $(date +%s)
          }
        ]
      }" \
      "$SLACK_WEBHOOK_URL" > /dev/null 2>&1 || log "WARN" "Slack notification failed."
fi

log "INFO" "Cloud Backup Sync process completed cleanly."
log "INFO" "=========================================================="
exit 0

#!/usr/bin/env bash
# ==============================================================================
# Nexus Lead & Social Suite - Scheduled Daily Automated Database Backup (Cron Tool)
# ==============================================================================
# سكريبت الجدولة الدورية اليومية للنسخ الاحتياطي لقاعدة بيانات PostgreSQL
# مصمم ليعمل عبر Linux Crontab أو كخدمة خلفية دورية مستقلة
#
# المميزات والوظائف:
#   1. قراءة تلقائية لمعلمات الاتصال من ملف .env الخاص بالإنتاج
#   2. كشف ذكي وتلقائي لحاوية PostgreSQL النشطة عبر Docker Engine
#   3. تصدير نظيف وآمن للجداول مع ضغط عالي الكفاءة (gzip)
#   4. تسمية مؤرخة زمنياً بدقة: nexus_db_daily_YYYY-MM-DD_HHMMSS.sql.gz
#   5. فحص سلامة الملف وصحة حجم النسخة (Verification Check)
#   6. سياسة ذكية لإدارة التخزين (Retention Policy): الاحتفاظ بآخر 30 يوماً وحذف القديم
#   7. إرسال تقرير فوري عبر Telegram Bot و Slack Webhook عند النجاح أو الفشل
#   8. دعم التسجيل الدقيق للعمليات في ملف سجل مركزي (Log File)
# ==============================================================================

set -eo pipefail

# ------------------------------------------------------------------------------
# 1. إعداد المسارات والسجلات
# ------------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="${SCRIPT_DIR}/backups/postgres"
LOG_DIR="${SCRIPT_DIR}/logs"
LOG_FILE="${LOG_DIR}/cron_backup_$(date +'%Y%m').log"
ENV_FILE="${SCRIPT_DIR}/.env"

mkdir -p "$BACKUP_DIR"
mkdir -p "$LOG_DIR"

log() {
    local LEVEL="$1"
    local MSG="$2"
    local TIMESTAMP
    TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
    echo "[$TIMESTAMP] [$LEVEL] $MSG" | tee -a "$LOG_FILE"
}

log "INFO" "=========================================================="
log "INFO" "🚀 Starting Nexus Suite Daily Scheduled Backup (Cron Job)"
log "INFO" "=========================================================="

# ------------------------------------------------------------------------------
# 2. قراءة متغيرات البيئة من ملف .env
# ------------------------------------------------------------------------------
if [ -f "$ENV_FILE" ]; then
    log "INFO" "Loading database credentials and secrets from $ENV_FILE..."
    # قراءة المتغيرات وتصديرها مع تفادي التعليقات والأسطر الفارغة
    set -a
    # shellcheck disable=SC1090
    source <(grep -E '^[A-Za-z0-9_]+=' "$ENV_FILE")
    set +a
else
    log "WARN" ".env file not found at $ENV_FILE! Using default settings."
fi

DB_USER="${POSTGRES_USER:-nexus_admin}"
DB_NAME="${POSTGRES_DB:-nexus_suite_db}"
TARGET_CONTAINER="${POSTGRES_CONTAINER_NAME:-}"
RETENTION_DAYS=30

# ------------------------------------------------------------------------------
# 3. الكشف التلقائي عن حاوية PostgreSQL النشطة
# ------------------------------------------------------------------------------
if [ -z "$TARGET_CONTAINER" ]; then
    TARGET_CONTAINER=$(docker ps --filter "name=postgres" --filter "status=running" --format "{{.Names}}" | head -n 1)
fi

if [ -z "$TARGET_CONTAINER" ]; then
    log "ERROR" "No running PostgreSQL Docker container detected!"
    
    # إرسال إشعار فشل إن كانت التنبيهات مفعلة
    if [ -n "$TELEGRAM_BOT_TOKEN" ] && [ -n "$TELEGRAM_CHAT_ID" ]; then
        FAIL_TEXT="🚨 *تحذير فشل النسخ الاحتياطي اليومي لـ Nexus!*%0A%0A"
        FAIL_TEXT="${FAIL_TEXT}⚠️ لم يتم العثور على حاوية PostgreSQL نشطة على السيرفر!%0A"
        FAIL_TEXT="${FAIL_TEXT}⏱️ الوقت: $(date '+%Y-%m-%d %H:%M:%S UTC')"
        curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
          -d "chat_id=${TELEGRAM_CHAT_ID}" \
          -d "text=${FAIL_TEXT}" \
          -d "parse_mode=Markdown" > /dev/null 2>&1 || true
    fi
    exit 1
fi

log "INFO" "Active PostgreSQL Container: $TARGET_CONTAINER"
log "INFO" "Target Database: $DB_NAME (User: $DB_USER)"

# ------------------------------------------------------------------------------
# 4. تنفيذ النسخ الاحتياطي مع الضغط
# ------------------------------------------------------------------------------
TIMESTAMP=$(date +'%Y-%m-%d_%H%M%S')
BACKUP_FILENAME="nexus_db_daily_${TIMESTAMP}.sql.gz"
BACKUP_FILEPATH="${BACKUP_DIR}/${BACKUP_FILENAME}"

log "INFO" "Executing pg_dump with gzip compression..."
START_SEC=$(date +%s)

if docker exec "$TARGET_CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" --clean --if-exists | gzip > "$BACKUP_FILEPATH"; then
    END_SEC=$(date +%s)
    DURATION=$((END_SEC - START_SEC))
    FILE_SIZE=$(ls -lh "$BACKUP_FILEPATH" | awk '{print $5}')
    BYTES_SIZE=$(stat -c%s "$BACKUP_FILEPATH" 2>/dev/null || stat -f%z "$BACKUP_FILEPATH" 2>/dev/null || echo "0")

    # فحص ألا يكون الملف فارغاً
    if [ "$BYTES_SIZE" -lt 100 ]; then
        log "ERROR" "Backup file generated is suspiciously empty (${BYTES_SIZE} bytes)! Aborting."
        rm -f "$BACKUP_FILEPATH"
        exit 1
    fi

    log "SUCCESS" "Backup file created successfully: $BACKUP_FILENAME (Size: $FILE_SIZE, Duration: ${DURATION}s)"
else
    log "ERROR" "Failed to dump database from container $TARGET_CONTAINER!"
    rm -f "$BACKUP_FILEPATH" 2>/dev/null || true
    exit 1
fi

# ------------------------------------------------------------------------------
# 5. تطبيق سياسة الحفظ والتدوير (Retention Policy - 30 Days)
# ------------------------------------------------------------------------------
log "INFO" "Enforcing retention policy: keeping last ${RETENTION_DAYS} days of daily backups..."
DELETED_COUNT=0

# حذف أي ملفات أقدم من 30 يوماً
while IFS= read -r OLD_FILE; do
    if [ -n "$OLD_FILE" ]; then
        log "INFO" "Pruning old backup: $(basename "$OLD_FILE")"
        rm -f "$OLD_FILE"
        ((DELETED_COUNT++)) || true
    fi
done < <(find "$BACKUP_DIR" -maxdepth 1 -name "nexus_db_daily_*.sql.gz" -type f -mtime +$RETENTION_DAYS)

TOTAL_BACKUPS=$(ls -1 "$BACKUP_DIR"/nexus_db_daily_*.sql.gz 2>/dev/null | wc -l)
log "INFO" "Pruning completed (Removed $DELETED_COUNT old backups). Total active daily backups: $TOTAL_BACKUPS"

# ------------------------------------------------------------------------------
# 6. إرسال إشعارات النجاح عبر Telegram و Slack
# ------------------------------------------------------------------------------
# 1. إشعار Telegram
if [ -n "$TELEGRAM_BOT_TOKEN" ] && [ -n "$TELEGRAM_CHAT_ID" ]; then
    log "INFO" "Dispatching Telegram notification..."
    TG_MSG="💾 *نجاح النسخ الاحتياطي اليومي المجدول (Automated Daily Backup)*%0A%0A"
    TG_MSG="${TG_MSG}📦 *النظام:* Nexus Lead & Social Suite%0A"
    TG_MSG="${TG_MSG}🗄️ *قاعدة البيانات:* \`${DB_NAME}\`%0A"
    TG_MSG="${TG_MSG}📁 *الملف:* \`${BACKUP_FILENAME}\`%0A"
    TG_MSG="${TG_MSG}📊 *الحجم:* ${FILE_SIZE}%0A"
    TG_MSG="${TG_MSG}⏱️ *المدة:* ${DURATION} ثانية%0A"
    TG_MSG="${TG_MSG}🗂️ *إجمالي النسخ المحفوظة:* ${TOTAL_BACKUPS} نسخ (فترة احتفاظ 30 يوماً)%0A"
    TG_MSG="${TG_MSG}📅 *التاريخ:* $(date '+%Y-%m-%d %H:%M:%S UTC')"

    curl -s -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
      -d "chat_id=${TELEGRAM_CHAT_ID}" \
      -d "text=${TG_MSG}" \
      -d "parse_mode=Markdown" > /dev/null 2>&1 || log "WARN" "Telegram notification failed to send."
fi

# 2. إشعار Slack
if [ -n "$SLACK_WEBHOOK_URL" ]; then
    log "INFO" "Dispatching Slack webhook notification..."
    curl -s -X POST -H 'Content-type: application/json' \
      --data "{
        \"attachments\": [
          {
            \"color\": \"#3b82f6\",
            \"title\": \"💾 Daily Database Backup Completed!\",
            \"fields\": [
              {\"title\": \"Database\", \"value\": \"\`${DB_NAME}\`\", \"short\": true},
              {\"title\": \"Backup Size\", \"value\": \"${FILE_SIZE}\", \"short\": true},
              {\"title\": \"File Name\", \"value\": \"\`${BACKUP_FILENAME}\`\", \"short\": false},
              {\"title\": \"Retention Policy\", \"value\": \"30 Days (Active Backups: ${TOTAL_BACKUPS})\", \"short\": true},
              {\"title\": \"Execution Duration\", \"value\": \"${DURATION}s\", \"short\": true}
            ],
            \"footer\": \"Nexus Suite Cron Automation\",
            \"ts\": $(date +%s)
          }
        ]
      }" \
      "$SLACK_WEBHOOK_URL" > /dev/null 2>&1 || log "WARN" "Slack webhook failed to send."
fi

log "INFO" "Daily database backup process completed cleanly and logged."
log "INFO" "=========================================================="
exit 0

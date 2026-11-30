#!/usr/bin/env bash
# ==============================================================================
# Nexus Lead & Social Suite - Automated Database Restore Tool (restore_db.sh)
# ==============================================================================
# سكريبت استعادة قاعدة بيانات PostgreSQL من النسخ الاحتياطية المضغوطة (.sql.gz)
# المميزات:
#   1. فحص المتطلبات والتأكد من وجود حاوية PostgreSQL النشطة
#   2. قراءة تلقائية لمتغيرات البيئة من ملف .env
#   3. قائمة تفاعلية مرقمة لاختيار أحدث نسخة احتياطية بسهولة
#   4. إمكانية تمرير مسار ملف النسخة كمعامل مباشر (CLI argument)
#   5. إنشاء نسخة أمان احتياطية فورية (Safety Snapshot) قبل تطبيق الاسترجاع
#   6. قطع الاتصالات النشطة لمنع تضارب الجداول أثناء الاستعادة
#   7. دعم الاستعادة من الملفات المضغوطة (.sql.gz) أو العادية (.sql) عبر خط أنابيب آمن
#   8. التحقق الصحي من جاهزية وسلامة الجداول بعد الاستعادة
# ==============================================================================

set -eo pipefail

# ------------------------------------------------------------------------------
# الألوان والتنسيقات للواجهة الطرفية (Terminal Styling)
# ------------------------------------------------------------------------------
BOLD="\033[1m"
GREEN="\033[0;32m"
RED="\033[0;31m"
YELLOW="\033[1;33m"
CYAN="\033[0;36m"
BLUE="\033[0;34m"
NC="\033[0m" # No Color

# ------------------------------------------------------------------------------
# المسارات والإعدادات الافتراضية
# ------------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_DIR="${SCRIPT_DIR}/backups/postgres"
ENV_FILE="${SCRIPT_DIR}/.env"

echo -e "\n${BLUE}${BOLD}==============================================================================${NC}"
echo -e "${CYAN}${BOLD}       🚀 Nexus Lead & Social Suite - Database Restore Utility                ${NC}"
echo -e "${BLUE}${BOLD}==============================================================================${NC}\n"

# ------------------------------------------------------------------------------
# 1. قراءة متغيرات البيئة من ملف .env
# ------------------------------------------------------------------------------
if [ -f "$ENV_FILE" ]; then
    echo -e "${BLUE}[INFO]${NC} Loading configuration from ${BOLD}.env${NC}..."
    export $(grep -v '^#' "$ENV_FILE" | xargs -d '\n' 2>/dev/null || true)
else
    echo -e "${YELLOW}[WARN]${NC} File ${BOLD}.env${NC} not found in current directory. Falling back to default credentials."
fi

DB_USER="${POSTGRES_USER:-nexus_admin}"
DB_NAME="${POSTGRES_DB:-nexus_suite_db}"
TARGET_CONTAINER="${POSTGRES_CONTAINER_NAME:-}"

# ------------------------------------------------------------------------------
# 2. تحديد حاوية PostgreSQL والتأكد من أنها قيد التشغيل
# ------------------------------------------------------------------------------
echo -e "${BLUE}[INFO]${NC} Detecting running PostgreSQL Docker container..."

if [ -z "$TARGET_CONTAINER" ]; then
    TARGET_CONTAINER=$(docker ps --filter "name=postgres" --filter "status=running" --format "{{.Names}}" | head -n 1)
fi

if [ -z "$TARGET_CONTAINER" ]; then
    echo -e "${RED}[ERROR]${NC} No active PostgreSQL container found running!"
    echo -e "       Please verify docker services with: ${BOLD}docker compose ps${NC}"
    exit 1
fi

echo -e "${GREEN}[OK]${NC} Target Container: ${BOLD}${TARGET_CONTAINER}${NC}"
echo -e "${GREEN}[OK]${NC} Target Database:  ${BOLD}${DB_NAME}${NC} (User: ${DB_USER})"

# ------------------------------------------------------------------------------
# 3. تحديد ملف النسخة الاحتياطية المستهدف (CLI Argument أو اختيار تفاعلي)
# ------------------------------------------------------------------------------
SELECTED_BACKUP=""

if [ -n "$1" ]; then
    # إذا تم تمرير مسار ملف عبر سطر الأوامر
    if [ -f "$1" ]; then
        SELECTED_BACKUP="$1"
        echo -e "${BLUE}[INFO]${NC} Using specified backup file: ${BOLD}${SELECTED_BACKUP}${NC}"
    else
        echo -e "${RED}[ERROR]${NC} Specified file not found: ${BOLD}$1${NC}"
        exit 1
    fi
else
    # وضع الاختيار التفاعلي من مجلد النسخ الاحتياطية
    if [ ! -d "$BACKUP_DIR" ]; then
        echo -e "${RED}[ERROR]${NC} Backup directory does not exist: ${BOLD}${BACKUP_DIR}${NC}"
        exit 1
    fi

    # جلب كافة ملفات النسخ الاحتياطية مرتبة بالأحدث
    mapfile -t BACKUP_FILES < <(ls -1t "$BACKUP_DIR"/nexus_db_*.sql.gz "$BACKUP_DIR"/*.sql.gz "$BACKUP_DIR"/*.sql 2>/dev/null || true)

    if [ ${#BACKUP_FILES[@]} -eq 0 ]; then
        echo -e "${RED}[ERROR]${NC} No backup files (.sql.gz or .sql) found in ${BOLD}${BACKUP_DIR}${NC}!"
        exit 1
    fi

    echo -e "\n${BOLD}Available Backups in: ${BACKUP_DIR}${NC}"
    echo -e "${CYAN}------------------------------------------------------------------------------${NC}"
    printf "%-4s | %-42s | %-10s | %-19s\n" "#" "File Name" "Size" "Modified Date"
    echo -e "${CYAN}------------------------------------------------------------------------------${NC}"

    INDEX=1
    for FILE in "${BACKUP_FILES[@]}"; do
        FNAME=$(basename "$FILE")
        FSIZE=$(ls -lh "$FILE" | awk '{print $5}')
        FDATE=$(date -r "$FILE" "+%Y-%m-%d %H:%M:%S" 2>/dev/null || stat -c "%y" "$FILE" 2>/dev/null | cut -d'.' -f1)
        printf "${BOLD}%-4s${NC} | %-42s | %-10s | %-19s\n" "[$INDEX]" "$FNAME" "$FSIZE" "$FDATE"
        ((INDEX++))
    done
    echo -e "${CYAN}------------------------------------------------------------------------------${NC}"

    echo -e "\n${YELLOW}Please select the backup number to restore [1-${#BACKUP_FILES[@]}] (Default: 1):${NC} "
    read -r -p "Enter number > " CHOICE
    CHOICE=${CHOICE:-1}

    if ! [[ "$CHOICE" =~ ^[0-9]+$ ]] || [ "$CHOICE" -lt 1 ] || [ "$CHOICE" -gt "${#BACKUP_FILES[@]}" ]; then
        echo -e "${RED}[ERROR]${NC} Invalid selection. Aborting."
        exit 1
    fi

    SELECTED_BACKUP="${BACKUP_FILES[$((CHOICE-1))]}"
fi

echo -e "\n${GREEN}[SELECTED]${NC} Selected Backup: ${BOLD}$(basename "$SELECTED_BACKUP")${NC}"
echo -e "           Path: $SELECTED_BACKUP"
echo -e "           Size: $(ls -lh "$SELECTED_BACKUP" | awk '{print $5}')"

# ------------------------------------------------------------------------------
# 4. تأكيد المستخدم الحرج قبل البدء (Safety Confirmation Prompt)
# ------------------------------------------------------------------------------
echo -e "\n${RED}${BOLD}⚠️  CRITICAL WARNING:${NC}"
echo -e "This operation will ${RED}${BOLD}OVERWRITE${NC} existing data in database '${BOLD}${DB_NAME}${NC}'."
echo -e "All active connections to '${DB_NAME}' will be terminated during restore."
echo -e "Are you sure you want to proceed? (${BOLD}yes${NC}/${BOLD}no${NC}): "
read -r -p "> " CONFIRM

if [[ "$CONFIRM" != "yes" && "$CONFIRM" != "y" ]]; then
    echo -e "${YELLOW}[CANCELLED]${NC} Restore operation aborted by user."
    exit 0
fi

# ------------------------------------------------------------------------------
# 5. أخذ نسخة أمان احتياطية فورية قبل تطبيق الاسترجاع (Safety Pre-Restore Dump)
# ------------------------------------------------------------------------------
mkdir -p "$BACKUP_DIR"
SAFETY_BACKUP="$BACKUP_DIR/safety_pre_restore_$(date +'%Y%m%d_%H%M%S').sql.gz"
echo -e "\n${BLUE}[INFO]${NC} Creating safety snapshot of current database state..."
echo -e "       Snapshot file: ${BOLD}$(basename "$SAFETY_BACKUP")${NC}"

if docker exec "$TARGET_CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" --clean --if-exists 2>/dev/null | gzip > "$SAFETY_BACKUP"; then
    SAFETY_SIZE=$(ls -lh "$SAFETY_BACKUP" | awk '{print $5}')
    echo -e "${GREEN}[OK]${NC} Safety snapshot created successfully (Size: ${SAFETY_SIZE})"
else
    echo -e "${YELLOW}[WARN]${NC} Could not create safety snapshot (Database might be empty or uninitialized). Continuing..."
    rm -f "$SAFETY_BACKUP" 2>/dev/null || true
fi

# ------------------------------------------------------------------------------
# 6. فصل الاتصالات النشطة بقاعدة البيانات لمنع أخطاء الحجز (Terminate Active Connections)
# ------------------------------------------------------------------------------
echo -e "\n${BLUE}[INFO]${NC} Terminating active connections to '${DB_NAME}'..."
docker exec -i "$TARGET_CONTAINER" psql -U "$DB_USER" -d postgres -c \
  "SELECT pg_terminate_backend(pg_stat_activity.pid) FROM pg_stat_activity WHERE pg_stat_activity.datname = '${DB_NAME}' AND pid <> pg_backend_pid();" > /dev/null 2>&1 || true

# ------------------------------------------------------------------------------
# 7. فك الضغط وتطبيق الاسترجاع (Restore Execution Pipeline)
# ------------------------------------------------------------------------------
echo -e "${BLUE}[INFO]${NC} Restoring database from backup file..."
START_TIME=$(date +%s)

if [[ "$SELECTED_BACKUP" == *.gz ]]; then
    # فك الضغط اللحظي والتمرير مباشرة إلى psql عبر خط الأنابيب (Streaming)
    gunzip -c "$SELECTED_BACKUP" | docker exec -i "$TARGET_CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" --quiet > /dev/null
else
    # في حال كان ملف SQL عادي بدون ضغط
    cat "$SELECTED_BACKUP" | docker exec -i "$TARGET_CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" --quiet > /dev/null
fi

END_TIME=$(date +%s)
DURATION=$((END_TIME - START_TIME))

echo -e "${GREEN}[OK]${NC} Database restored successfully in ${BOLD}${DURATION} seconds${NC}!"

# ------------------------------------------------------------------------------
# 8. فحص الصحة والتحقق من سلامة الجداول وسجلات النظام بعد الاستعادة
# ------------------------------------------------------------------------------
echo -e "\n${BLUE}[INFO]${NC} Running post-restore verification..."

TABLE_COUNT=$(docker exec -i "$TARGET_CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -t -c \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public';")

echo -e "${GREEN}[OK]${NC} Total Public Tables Restored: ${BOLD}${TABLE_COUNT// /}${NC}"

# فحص عينات من الجداول الأساسية لمنظومة Nexus
echo -e "${CYAN}------------------------------------------------------------------------------${NC}"
printf "%-25s | %-15s\n" "Table Name" "Row Count"
echo -e "${CYAN}------------------------------------------------------------------------------${NC}"

for TBL in "residential_proxies" "social_accounts" "scraping_tasks" "extracted_leads" "whatsapp_channels" "whatsapp_campaigns"; do
    EXISTS=$(docker exec -i "$TARGET_CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -t -c \
      "SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_schema = 'public' AND table_name = '$TBL');" 2>/dev/null || echo "f")
    
    if [[ "$EXISTS" =~ "t" ]]; then
        ROWS=$(docker exec -i "$TARGET_CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -t -c "SELECT count(*) FROM $TBL;" 2>/dev/null || echo "0")
        printf "%-25s | ${GREEN}%-15s${NC}\n" "$TBL" "${ROWS// /} rows"
    else
        printf "%-25s | ${YELLOW}%-15s${NC}\n" "$TBL" "Not Found / Optional"
    fi
done
echo -e "${CYAN}------------------------------------------------------------------------------${NC}"

echo -e "\n${GREEN}${BOLD}🎉 SUCCESS: Database restoration process completed cleanly!${NC}\n"

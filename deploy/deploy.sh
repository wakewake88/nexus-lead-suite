#!/usr/bin/env bash
# ==============================================================================
# Nexus Lead & Social Suite - Automated Production Setup & Deployment Script (deploy.sh)
# ==============================================================================
# يقوم هذا السكريبت التلقائي ببناء الهيكل الدليلي الكامل وتوزيع جميع الملفات
# (Docker Compose, Nginx, PostgreSQL Init, Dockerfiles, Requirements, .env)
# وضبط الصلاحيات الأمنية وتشغيل الحاويات بضغطة زر واحدة.
#
# طريقة الاستخدام:
#   chmod +x deploy.sh
#   ./deploy.sh
# ==============================================================================

set -euo pipefail

# ألوان التنسيق لمخرجات الطرفية (Terminal Output)
GREEN='\033[0;32m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${CYAN}====================================================================${NC}"
echo -e "${CYAN}   🚀 Nexus Lead & Social Suite - Automated Stack Deployment 🚀     ${NC}"
echo -e "${CYAN}====================================================================${NC}"

# ------------------------------------------------------------------------------
# 1. التحقق من تثبيت المتطلبات الأساسية (Docker & Docker Compose)
# ------------------------------------------------------------------------------
echo -e "\n${BLUE}[1/6] التحقق من المتطلبات البرمجية الأساسية للنظام...${NC}"

if ! command -v docker &> /dev/null; then
    echo -e "${RED}❌ خطأ: Docker غير مثبت على هذا الجهاز/الخادم.${NC}"
    echo -e "يرجى تثبيت Docker أولاً عبر الرابط: https://docs.docker.com/engine/install/"
    exit 1
fi

if docker compose version &> /dev/null; then
    DOCKER_COMPOSE_CMD="docker compose"
elif command -v docker-compose &> /dev/null; then
    DOCKER_COMPOSE_CMD="docker-compose"
else
    echo -e "${RED}❌ خطأ: Docker Compose غير مثبت.${NC}"
    exit 1
fi

echo -e "${GREEN}✓ محرك Docker جاهز: $(docker --version)${NC}"
echo -e "${GREEN}✓ أداة Docker Compose جاهزة: $($DOCKER_COMPOSE_CMD version)${NC}"

# ------------------------------------------------------------------------------
# 2. إنشاء الهيكل الدليلي للمجلدات (Directory Structure)
# ------------------------------------------------------------------------------
echo -e "\n${BLUE}[2/6] إنشاء هيكلية المجلدات للمشروع والخدمات المصغرة...${NC}"

BASE_DIR="$(pwd)"
SERVICES_DIR="$BASE_DIR/services"
TASK1_DIR="$SERVICES_DIR/task1_proxy_gateway"
TASK2_DIR="$SERVICES_DIR/task2_scraping_queues"
TASK2_TASKS_DIR="$TASK2_DIR/tasks"
TASK3_DIR="$SERVICES_DIR/task3_whatsapp_farm"
EXPORTS_DIR="$BASE_DIR/data/exports"
POSTGRES_INIT_DIR="$BASE_DIR/docker-entrypoint-initdb.d"
LOGS_DIR="$BASE_DIR/logs"

mkdir -p "$TASK1_DIR"
mkdir -p "$TASK2_TASKS_DIR"
mkdir -p "$TASK3_DIR"
mkdir -p "$EXPORTS_DIR"
mkdir -p "$POSTGRES_INIT_DIR"
mkdir -p "$LOGS_DIR"

echo -e "${GREEN}✓ تم إنشاء مسارات الخدمات: task1_proxy_gateway, task2_scraping_queues, task3_whatsapp_farm${NC}"

# ------------------------------------------------------------------------------
# 3. توليد ملفات التكوين الأساسية (.env, docker-compose.yml, nginx.conf, init_db.sql)
# ------------------------------------------------------------------------------
echo -e "\n${BLUE}[3/6] إنشاء وتوليد ملفات الضبط والبنية التحتية...${NC}"

# 3.1 إنشاء ملف .env إذا لم يكن موجوداً
if [ ! -f "$BASE_DIR/.env" ]; then
    echo -e "${YELLOW}⚙️ إنشاء ملف البيئة الافتراضي (.env)...${NC}"
    cat << 'EOF' > "$BASE_DIR/.env"
# Nexus Lead & Social Suite - Environment Configuration
PROJECT_NAME="Nexus Lead & Social Suite"
APP_ENV=production
DEBUG=false
SECRET_KEY=nexus_super_secret_jwt_and_encryption_key_2025_change_in_production
ALLOWED_HOSTS=*
TIMEZONE=Asia/Riyadh
DEFAULT_LOCALE=ar_SA

NGINX_HTTP_PORT=80
NGINX_HTTPS_PORT=443

POSTGRES_USER=nexus_admin
POSTGRES_PASSWORD=nexus_secure_password_2025
POSTGRES_DB=nexus_suite_db
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
DATABASE_URL=postgresql://nexus_admin:nexus_secure_password_2025@postgres:5432/nexus_suite_db
ASYNC_DATABASE_URL=postgresql+asyncpg://nexus_admin:nexus_secure_password_2025@postgres:5432/nexus_suite_db

REDIS_HOST=redis
REDIS_PORT=6379
REDIS_PASSWORD=nexus_secret_redis_pass
REDIS_DB=0
CELERY_BROKER_URL=redis://:nexus_secret_redis_pass@redis:6379/0
CELERY_RESULT_BACKEND=redis://:nexus_secret_redis_pass@redis:6379/0
CELERY_WORKER_CONCURRENCY=8

SERVICE_TASK1_NAME=proxy_gateway
TASK1_PORT=8000
TASK1_INTERNAL_URL=http://task1_proxy_gateway:8000
RESIDENTIAL_PROXY_ROTATE_INTERVAL_SEC=300
PROXY_DEFAULT_TIMEOUT_SEC=15
PROXY_DEFAULT_PROTOCOL=SOCKS5
MAX_PROXY_FAIL_RETRIES=3
ENCRYPTION_MASTER_KEY=nexus_256bit_aes_master_session_key_example==

SERVICE_TASK2_NAME=scraping_engine
TASK2_PORT=8001
TASK2_INTERNAL_URL=http://task2_scraping_api:8001
HEADLESS_BROWSER=true
BROWSER_TIMEOUT_MS=30000
PLAYWRIGHT_CONCURRENCY_WORKERS=8
DEFAULT_SCRAPING_SPEED_PER_MIN=85
TURBO_MODE_SPEED_PER_MIN=280
TURBO_ALLOCATED_PROXIES_COUNT=12
EXPORTS_STORAGE_PATH=/tmp/nexus_exports
MAX_EXPORT_ROWS_LIMIT=50000

SERVICE_TASK3_NAME=whatsapp_farm_dispatcher
TASK3_PORT=8002
TASK3_INTERNAL_URL=http://task3_whatsapp_farm:8002
WARM_CHANNELS_COUNT=8
MAX_DAILY_MESSAGES_PER_CHANNEL=250
MIN_CHANNEL_HEALTH_THRESHOLD=85.0
HUMAN_JITTER_MIN_SEC=15
HUMAN_JITTER_MAX_SEC=35
AI_SNATCHER_CAPTURE_INTERVAL_SEC=1.5
SNATCHER_DEFAULT_KEYWORDS="بكم,السعر,خاص,تفاصيل,التوصيل,مقايسة"
AUTO_BRIDGE_SNATCHED_LEADS_TO_CRM=true
WS_HEARTBEAT_INTERVAL_SEC=25
WS_FEED_PATH=/ws/v1/live-feed
EOF
    echo -e "${GREEN}✓ تم إنشاء ملف .env بنجاح.${NC}"
else
    echo -e "${CYAN}ℹ️ ملف .env موجود مسبقاً، تم الإبقاء عليه دون تعديل.${NC}"
fi

# 3.2 إنشاء ملف docker-compose.yml
echo -e "${YELLOW}⚙️ كتابة ملف docker-compose.yml المجمع...${NC}"
cat << 'EOF' > "$BASE_DIR/docker-compose.yml"
version: '3.8'

services:
  redis:
    image: redis:7.2-alpine
    container_name: nexus_redis
    restart: always
    command: redis-server --appendonly yes --requirepass nexus_secret_redis_pass
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data
    networks:
      - nexus_network
    healthcheck:
      test: ["CMD", "redis-cli", "-a", "nexus_secret_redis_pass", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5

  postgres:
    image: postgres:16-alpine
    container_name: nexus_postgres
    restart: always
    environment:
      POSTGRES_USER: nexus_admin
      POSTGRES_PASSWORD: nexus_secure_password_2025
      POSTGRES_DB: nexus_suite_db
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./init_db.sql:/docker-entrypoint-initdb.d/init_db.sql:ro
    networks:
      - nexus_network
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U nexus_admin -d nexus_suite_db"]
      interval: 10s
      timeout: 5s
      retries: 5

  task1_proxy_gateway:
    build:
      context: ./services/task1_proxy_gateway
      dockerfile: Dockerfile
    container_name: nexus_task1_proxy_gateway
    restart: always
    environment:
      - SERVICE_NAME=proxy_gateway
      - SERVICE_PORT=8000
      - REDIS_HOST=redis
      - REDIS_PORT=6379
      - REDIS_PASSWORD=nexus_secret_redis_pass
      - DATABASE_URL=postgresql://nexus_admin:nexus_secure_password_2025@postgres:5432/nexus_suite_db
    ports:
      - "8000:8000"
    depends_on:
      redis:
        condition: service_healthy
      postgres:
        condition: service_healthy
    networks:
      - nexus_network

  task2_scraping_api:
    build:
      context: ./services/task2_scraping_queues
      dockerfile: Dockerfile
    container_name: nexus_task2_scraping_api
    restart: always
    environment:
      - SERVICE_NAME=scraping_engine
      - SERVICE_PORT=8001
      - REDIS_HOST=redis
      - REDIS_PORT=6379
      - REDIS_PASSWORD=nexus_secret_redis_pass
      - CELERY_BROKER_URL=redis://:nexus_secret_redis_pass@redis:6379/0
      - CELERY_RESULT_BACKEND=redis://:nexus_secret_redis_pass@redis:6379/0
      - PROXY_GATEWAY_URL=http://task1_proxy_gateway:8000
      - DATABASE_URL=postgresql://nexus_admin:nexus_secure_password_2025@postgres:5432/nexus_suite_db
    ports:
      - "8001:8001"
    depends_on:
      redis:
        condition: service_healthy
      task1_proxy_gateway:
        condition: service_started
    networks:
      - nexus_network

  task2_celery_worker:
    build:
      context: ./services/task2_scraping_queues
      dockerfile: Dockerfile
    container_name: nexus_task2_celery_worker
    restart: always
    command: celery -A tasks.celery_app worker --loglevel=info --concurrency=8 -Q scraping_priority_queue,scraping_standard_queue
    environment:
      - REDIS_HOST=redis
      - REDIS_PORT=6379
      - REDIS_PASSWORD=nexus_secret_redis_pass
      - CELERY_BROKER_URL=redis://:nexus_secret_redis_pass@redis:6379/0
      - CELERY_RESULT_BACKEND=redis://:nexus_secret_redis_pass@redis:6379/0
      - PROXY_GATEWAY_URL=http://task1_proxy_gateway:8000
      - DATABASE_URL=postgresql://nexus_admin:nexus_secure_password_2025@postgres:5432/nexus_suite_db
    depends_on:
      redis:
        condition: service_healthy
      task2_scraping_api:
        condition: service_started
    networks:
      - nexus_network

  task3_whatsapp_farm:
    build:
      context: ./services/task3_whatsapp_farm
      dockerfile: Dockerfile
    container_name: nexus_task3_whatsapp_farm
    restart: always
    environment:
      - SERVICE_NAME=whatsapp_farm_dispatcher
      - SERVICE_PORT=8002
      - REDIS_HOST=redis
      - REDIS_PORT=6379
      - REDIS_PASSWORD=nexus_secret_redis_pass
      - PROXY_GATEWAY_URL=http://task1_proxy_gateway:8000
      - DATABASE_URL=postgresql://nexus_admin:nexus_secure_password_2025@postgres:5432/nexus_suite_db
    ports:
      - "8002:8002"
    depends_on:
      redis:
        condition: service_healthy
      task1_proxy_gateway:
        condition: service_started
    networks:
      - nexus_network

  nginx_gateway:
    image: nginx:1.25-alpine
    container_name: nexus_nginx_gateway
    restart: always
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf:ro
    depends_on:
      - task1_proxy_gateway
      - task2_scraping_api
      - task3_whatsapp_farm
    networks:
      - nexus_network

networks:
  nexus_network:
    driver: bridge
    name: nexus_internal_network

volumes:
  redis_data:
    driver: local
  postgres_data:
    driver: local
EOF
echo -e "${GREEN}✓ تم إنشاء docker-compose.yml بنجاح.${NC}"

# 3.3 إنشاء ملف nginx.conf
echo -e "${YELLOW}⚙️ كتابة ملف بوابة التوجيه nginx.conf...${NC}"
cat << 'EOF' > "$BASE_DIR/nginx.conf"
user  nginx;
worker_processes  auto;
error_log  /var/log/nginx/error.log warn;
pid        /var/run/nginx.pid;

events {
    worker_connections  2048;
    multi_accept        on;
    use                 epoll;
}

http {
    include       /etc/nginx/mime.types;
    default_type  application/octet-stream;

    log_format  nexus_gateway  '$remote_addr - $remote_user [$time_local] "$request" '
                               '$status $body_bytes_sent "$http_referer" '
                               '"$http_user_agent" upstream_time: $upstream_response_time '
                               'host: $host target_service: $upstream_addr';

    access_log  /var/log/nginx/access.log  nexus_gateway;

    sendfile        on;
    tcp_nopush      on;
    tcp_nodelay     on;
    keepalive_timeout  65;
    types_hash_max_size 2048;
    server_tokens   off;

    gzip on;
    gzip_vary on;
    gzip_proxied any;
    gzip_comp_level 6;
    gzip_types text/plain text/css text/xml text/javascript application/json application/javascript image/svg+xml;

    client_max_body_size 64M;
    client_body_buffer_size 128k;

    map $http_upgrade $connection_upgrade {
        default upgrade;
        ''      close;
    }

    upstream upstream_task1_proxy {
        server task1_proxy_gateway:8000 max_fails=3 fail_timeout=10s;
        keepalive 32;
    }

    upstream upstream_task2_scraper {
        server task2_scraping_api:8001 max_fails=3 fail_timeout=15s;
        keepalive 32;
    }

    upstream upstream_task3_whatsapp_farm {
        server task3_whatsapp_farm:8002 max_fails=3 fail_timeout=10s;
        keepalive 64;
    }

    server {
        listen 80;
        listen [::]:80;
        server_name localhost _;

        add_header X-Frame-Options "SAMEORIGIN" always;
        add_header X-XSS-Protection "1; mode=block" always;
        add_header X-Content-Type-Options "nosniff" always;
        add_header Referrer-Policy "strict-origin-when-cross-origin" always;

        location /health {
            access_log off;
            return 200 '{"status":"healthy","service":"nexus_nginx_gateway"}\n';
            add_header Content-Type application/json;
        }

        location /api/v1/security/ {
            proxy_pass http://upstream_task1_proxy;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_connect_timeout 5s;
            proxy_read_timeout 60s;
        }

        location /api/v1/accounts/ {
            proxy_pass http://upstream_task1_proxy;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_connect_timeout 5s;
            proxy_read_timeout 60s;
        }

        location /api/v1/scraper/ {
            proxy_pass http://upstream_task2_scraper;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_connect_timeout 10s;
            proxy_send_timeout 300s;
            proxy_read_timeout 300s;
            proxy_buffering off;
        }

        location /api/v1/tasks/ {
            proxy_pass http://upstream_task2_scraper;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_connect_timeout 5s;
            proxy_read_timeout 60s;
        }

        location /api/v1/whatsapp/ {
            proxy_pass http://upstream_task3_whatsapp_farm;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_connect_timeout 10s;
            proxy_read_timeout 180s;
        }

        location /api/v1/farm/ {
            proxy_pass http://upstream_task3_whatsapp_farm;
            proxy_http_version 1.1;
            proxy_set_header Connection "";
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_connect_timeout 10s;
            proxy_read_timeout 180s;
        }

        location /ws/ {
            proxy_pass http://upstream_task3_whatsapp_farm;
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection $connection_upgrade;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_buffering off;
            proxy_read_timeout 86400s;
            proxy_send_timeout 86400s;
        }

        location /docs/task1/ {
            rewrite ^/docs/task1/(.*)$ /docs/$1 break;
            proxy_pass http://upstream_task1_proxy;
        }
        location /docs/task2/ {
            rewrite ^/docs/task2/(.*)$ /docs/$1 break;
            proxy_pass http://upstream_task2_scraper;
        }
        location /docs/task3/ {
            rewrite ^/docs/task3/(.*)$ /docs/$1 break;
            proxy_pass http://upstream_task3_whatsapp_farm;
        }
    }
}
EOF
echo -e "${GREEN}✓ تم إنشاء nginx.conf بنجاح.${NC}"

# 3.4 إنشاء ملف init_db.sql
echo -e "${YELLOW}⚙️ كتابة ملف تهيئة قواعد البيانات init_db.sql...${NC}"
cat << 'EOF' > "$BASE_DIR/init_db.sql"
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE IF NOT EXISTS proxy_nodes (
    id VARCHAR(64) PRIMARY KEY,
    ip_address VARCHAR(45) NOT NULL,
    port INTEGER NOT NULL DEFAULT 8080,
    protocol VARCHAR(16) NOT NULL DEFAULT 'SOCKS5',
    country_code VARCHAR(8) NOT NULL DEFAULT 'SA',
    city VARCHAR(64) NOT NULL DEFAULT 'Riyadh',
    isp VARCHAR(64) NOT NULL DEFAULT 'STC',
    ping_ms INTEGER NOT NULL DEFAULT 28,
    status VARCHAR(20) NOT NULL DEFAULT 'active',
    total_rotations BIGINT NOT NULL DEFAULT 0,
    last_checked_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS social_accounts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    platform VARCHAR(32) NOT NULL,
    account_identifier VARCHAR(128) NOT NULL,
    username VARCHAR(128),
    phone_number VARCHAR(32),
    assigned_proxy_id VARCHAR(64) REFERENCES proxy_nodes(id) ON DELETE SET NULL,
    totp_secret VARCHAR(128),
    session_cookies JSONB DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    account_status VARCHAR(32) NOT NULL DEFAULT 'ready',
    health_score NUMERIC(5,2) DEFAULT 98.50,
    daily_actions_count INTEGER DEFAULT 0,
    max_daily_actions INTEGER DEFAULT 250,
    last_action_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS scraping_tasks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    task_code VARCHAR(32) NOT NULL UNIQUE,
    platform VARCHAR(32) NOT NULL,
    keywords TEXT NOT NULL,
    country VARCHAR(8) NOT NULL DEFAULT 'SA',
    city VARCHAR(64) NOT NULL DEFAULT 'الرياض',
    district VARCHAR(64),
    target_count INTEGER NOT NULL DEFAULT 500,
    processed_count INTEGER NOT NULL DEFAULT 0,
    successful_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    speed_per_minute INTEGER NOT NULL DEFAULT 85,
    progress_percentage NUMERIC(5,2) NOT NULL DEFAULT 0.00,
    status VARCHAR(24) NOT NULL DEFAULT 'queued',
    is_turbo_mode BOOLEAN NOT NULL DEFAULT FALSE,
    filters_config JSONB DEFAULT '{"require_phone": true, "min_rating": 4.0, "filter_whatsapp_business": true}'::jsonb,
    celery_task_id VARCHAR(64),
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS b2b_leads (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    task_id UUID REFERENCES scraping_tasks(id) ON DELETE CASCADE,
    source_platform VARCHAR(32) NOT NULL,
    business_name VARCHAR(255) NOT NULL,
    category VARCHAR(128),
    country VARCHAR(64) NOT NULL DEFAULT 'Saudi Arabia',
    city VARCHAR(64) NOT NULL,
    district VARCHAR(128),
    address TEXT,
    phone VARCHAR(32),
    whatsapp_available BOOLEAN NOT NULL DEFAULT TRUE,
    whatsapp_type VARCHAR(20) DEFAULT 'business',
    email VARCHAR(128),
    website VARCHAR(255),
    rating NUMERIC(3,2) DEFAULT 4.80,
    reviews_count INTEGER DEFAULT 0,
    commercial_record_verified BOOLEAN DEFAULT FALSE,
    extra_metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS whatsapp_channels (
    channel_id VARCHAR(32) PRIMARY KEY,
    sender_phone VARCHAR(32) NOT NULL UNIQUE,
    channel_name VARCHAR(128) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'warm',
    daily_limit INTEGER NOT NULL DEFAULT 250,
    sent_today INTEGER NOT NULL DEFAULT 0,
    health_score NUMERIC(5,2) NOT NULL DEFAULT 99.40,
    cooldown_until TIMESTAMP WITH TIME ZONE,
    assigned_proxy_id VARCHAR(64) REFERENCES proxy_nodes(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS whatsapp_campaigns (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(255) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'queued',
    target_count INTEGER NOT NULL DEFAULT 0,
    sent_count INTEGER NOT NULL DEFAULT 0,
    delivered_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0,
    progress_percentage NUMERIC(5,2) NOT NULL DEFAULT 0.00,
    message_template TEXT NOT NULL,
    media_url TEXT,
    human_jitter_min_sec INTEGER NOT NULL DEFAULT 15,
    human_jitter_max_sec INTEGER NOT NULL DEFAULT 35,
    allocated_channels JSONB DEFAULT '[]'::jsonb,
    started_at TIMESTAMP WITH TIME ZONE,
    completed_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS whatsapp_campaign_recipients (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    campaign_id UUID NOT NULL REFERENCES whatsapp_campaigns(id) ON DELETE CASCADE,
    recipient_name VARCHAR(128),
    company_name VARCHAR(128),
    phone VARCHAR(32) NOT NULL,
    personalized_message TEXT,
    sent_via_channel_id VARCHAR(32) REFERENCES whatsapp_channels(channel_id) ON DELETE SET NULL,
    delivery_status VARCHAR(24) NOT NULL DEFAULT 'pending',
    jitter_delay_applied_sec INTEGER DEFAULT 0,
    error_message TEXT,
    sent_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS competitor_snatched_leads (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    task_id VARCHAR(64) NOT NULL,
    platform VARCHAR(32) NOT NULL,
    competitor_account_or_url TEXT NOT NULL,
    snatched_username VARCHAR(128) NOT NULL,
    phone VARCHAR(32),
    matched_keyword VARCHAR(64) NOT NULL,
    original_comment TEXT,
    is_auto_forwarded_to_whatsapp BOOLEAN NOT NULL DEFAULT TRUE,
    crm_lead_id UUID REFERENCES b2b_leads(id) ON DELETE SET NULL,
    captured_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_b2b_leads_task_id ON b2b_leads(task_id);
CREATE INDEX IF NOT EXISTS idx_b2b_leads_city ON b2b_leads(city);
CREATE INDEX IF NOT EXISTS idx_b2b_leads_category ON b2b_leads(category);
CREATE INDEX IF NOT EXISTS idx_b2b_leads_phone ON b2b_leads(phone);
CREATE INDEX IF NOT EXISTS idx_scraping_tasks_status ON scraping_tasks(status);
CREATE INDEX IF NOT EXISTS idx_wa_recipients_campaign_id ON whatsapp_campaign_recipients(campaign_id);

INSERT INTO proxy_nodes (id, ip_address, port, protocol, country_code, city, isp, ping_ms, status)
VALUES
    ('proxy-node-01', '185.190.140.11', 8080, 'SOCKS5', 'SA', 'Riyadh', 'STC', 26, 'active'),
    ('proxy-node-02', '185.190.140.12', 8080, 'SOCKS5', 'SA', 'Jeddah', 'Mobily', 29, 'active'),
    ('proxy-node-03', '185.190.140.13', 8080, 'SOCKS5', 'SA', 'Riyadh', 'STC', 25, 'active'),
    ('proxy-node-04', '185.190.140.14', 8080, 'SOCKS5', 'SA', 'Dammam', 'Mobily', 32, 'active')
ON CONFLICT (id) DO NOTHING;

INSERT INTO whatsapp_channels (channel_id, sender_phone, channel_name, status, daily_limit, sent_today, health_score, assigned_proxy_id)
VALUES
    ('wa-node-01', '+966550001001', 'قناة الإرسال الدافئة #1', 'warm', 250, 42, 99.40, 'proxy-node-01'),
    ('wa-node-02', '+966550001002', 'قناة الإرسال الدافئة #2', 'warm', 250, 54, 99.00, 'proxy-node-02')
ON CONFLICT (channel_id) DO NOTHING;
EOF
echo -e "${GREEN}✓ تم إنشاء init_db.sql بنجاح.${NC}"

# ------------------------------------------------------------------------------
# 4. توزيع ملفات Dockerfile و requirements.txt لكل خدمة مصغرة
# ------------------------------------------------------------------------------
echo -e "\n${BLUE}[4/6] توزيع ملفات Dockerfile والاعتماديات لكل خدمة مصغرة...${NC}"

# 4.1 Task 1: Proxy Gateway
cat << 'EOF' > "$TASK1_DIR/Dockerfile"
FROM python:3.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl gcc libpq-dev && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -m -u 1001 nexususer && chown -R nexususer:nexususer /app
USER nexususer
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 CMD curl -f http://localhost:8000/docs || exit 1
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
EOF

cat << 'EOF' > "$TASK1_DIR/requirements.txt"
fastapi>=0.110.0
uvicorn[standard]>=0.28.0
pydantic>=2.6.0
pydantic-settings>=2.2.0
httpx[socks]>=0.27.0
redis>=5.0.0
asyncpg>=0.29.0
sqlalchemy[asyncio]>=2.0.28
pyotp>=2.9.0
cryptography>=42.0.0
python-multipart>=0.0.9
EOF

# 4.2 Task 2: Scraping Queues & Engine
cat << 'EOF' > "$TASK2_DIR/Dockerfile"
FROM mcr.microsoft.com/playwright/python:v1.42.0-jammy AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl libpq-dev gcc && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN playwright install chromium
RUN mkdir -p /tmp/nexus_exports && chmod 777 /tmp/nexus_exports
COPY . .
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD curl -f http://localhost:8001/docs || exit 1
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "2"]
EOF

cat << 'EOF' > "$TASK2_DIR/requirements.txt"
fastapi>=0.110.0
uvicorn[standard]>=0.28.0
celery[redis]>=5.3.6
redis>=5.0.0
playwright>=1.42.0
playwright-stealth>=1.0.6
beautifulsoup4>=4.12.3
pandas>=2.2.1
openpyxl>=3.1.2
asyncpg>=0.29.0
sqlalchemy[asyncio]>=2.0.28
vobject>=0.9.6.1
httpx>=0.27.0
pydantic>=2.6.0
EOF

# 4.3 Task 3: WhatsApp Farm Dispatcher
cat << 'EOF' > "$TASK3_DIR/Dockerfile"
FROM python:3.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl gcc libpq-dev && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd -m -u 1003 nexus_wa && chown -R nexus_wa:nexus_wa /app
USER nexus_wa
EXPOSE 8002
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 CMD curl -f http://localhost:8002/docs || exit 1
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002", "--loop", "uvloop", "--http", "httptools"]
EOF

cat << 'EOF' > "$TASK3_DIR/requirements.txt"
fastapi>=0.110.0
uvicorn[standard]>=0.28.0
websockets>=12.0
uvloop>=0.19.0
httptools>=0.6.1
redis>=5.0.0
asyncpg>=0.29.0
sqlalchemy[asyncio]>=2.0.28
httpx>=0.27.0
pydantic>=2.6.0
phonenumbers>=8.13.32
EOF

echo -e "${GREEN}✓ تم إنشاء وتوزيع كافة ملفات Dockerfile و requirements.txt بنجاح.${NC}"

# ------------------------------------------------------------------------------
# 5. ضبط الصلاحيات والأمان (Permissions Setup)
# ------------------------------------------------------------------------------
echo -e "\n${BLUE}[5/6] ضبط الصلاحيات الأمنية للملفات والمجلدات المؤقتة...${NC}"

chmod -R 755 "$BASE_DIR/services"
chmod 600 "$BASE_DIR/.env"
chmod 644 "$BASE_DIR/nginx.conf"
chmod 644 "$BASE_DIR/docker-compose.yml"
chmod 644 "$BASE_DIR/init_db.sql"
chmod 777 "$EXPORTS_DIR"

echo -e "${GREEN}✓ تم ضبط صلاحيات القراءة والتنفيذ بنجاح.${NC}"

# ------------------------------------------------------------------------------
# 6. التشغيل الاختياري للبيئة بواسطة Docker Compose
# ------------------------------------------------------------------------------
echo -e "\n${BLUE}[6/6] جاهزية الحاويات والتشغيل...${NC}"
echo -e "${YELLOW}هل ترغب في تشغيل بيئة العمل فوراً الآن وبناء الحاويات (Build & Run)؟ [y/N]${NC}"
read -r -p "خيارك: " RUN_NOW || RUN_NOW="y"

if [[ "$RUN_NOW" =~ ^[Yy]$ ]]; then
    echo -e "\n${CYAN}🚀 جاري بناء وتشغيل الحاويات في الخلفية عبر $DOCKER_COMPOSE_CMD up -d --build ...${NC}"
    $DOCKER_COMPOSE_CMD up -d --build

    echo -e "\n${GREEN}====================================================================${NC}"
    echo -e "${GREEN}   ✨ تم تشغيل منصة Nexus Lead & Social Suite بنجاح! ✨            ${NC}"
    echo -e "${GREEN}====================================================================${NC}"
    echo -e "🔗 بوابة الدخول الموحدة (Nginx Gateway): http://localhost"
    echo -e "📘 توثيق المهمة 1 (Proxy & Anti-Ban API): http://localhost/docs/task1/"
    echo -e "📗 توثيق المهمة 2 (Scraping & B2B API):  http://localhost/docs/task2/"
    echo -e "📙 توثيق المهمة 3 (WhatsApp Farm API):   http://localhost/docs/task3/"
    echo -e "⚡ دفق الـ WebSocket المباشر:             ws://localhost/ws/v1/live-feed"
    echo -e "--------------------------------------------------------------------"
    echo -e "لمشاهدة سجلات التشغيل:   $DOCKER_COMPOSE_CMD logs -f"
    echo -e "لإيقاف الخدمات:          $DOCKER_COMPOSE_CMD down"
else
    echo -e "\n${GREEN}✓ تم تجهيز وإعداد كافة الملفات والمجلدات بنجاح دون تشغيل.${NC}"
    echo -e "يمكنك تشغيل الحاويات يدوياً في أي وقت بتنفيذ الأمر:"
    echo -e "   ${CYAN}docker compose up -d --build${NC}"
fi

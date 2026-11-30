#!/usr/bin/env python3
"""
Nexus Lead & Social Suite - Automated Project Bundle Generator
ينشئ هذا السكريبت كافة ملفات المشروع والمجلدات تلقائياً بضغطة زر واحدة.
"""

import os
import sys

# تعريف هيكل الملفات والمحتوى
PROJECT_FILES = {
    # 1. البيئة والتهيئة العامة
    ".env.example": """# Nexus Lead Suite Environment Variables
POSTGRES_USER=postgres
POSTGRES_PASSWORD=secret_password_here
POSTGRES_DB=nexus_lead_suite
POSTGRES_HOST=postgres
POSTGRES_PORT=5432

REDIS_HOST=redis
REDIS_PORT=6379

JWT_SECRET_KEY=super_secret_jwt_key_change_in_production
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=1440

ANTI_BAN_SERVICE_URL=http://anti_ban_service:8001
SCRAPING_SERVICE_URL=http://scraping_service:8002
WHATSAPP_SERVICE_URL=http://whatsapp_service:8003

TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
SLACK_WEBHOOK_URL=
S3_BUCKET_NAME=nexus-backups
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_DEFAULT_REGION=eu-central-1
""",

    "README.md": """# Nexus Lead & Social Suite
Enterprise Social Automation, B2B Lead Scraping & Cyber Sentinel Hub.

## التشغيل السريع:
```bash
docker compose -f deploy/docker-compose.yml up -d --build
```
ثم افتح المتصفح على `http://localhost/`
""",

    # 2. ملفات النشر والـ DevOps
    "deploy/docker-compose.yml": """version: '3.8'

services:
  postgres:
    image: postgres:16-alpine
    container_name: nexus_postgres
    restart: always
    environment:
      POSTGRES_USER: ${POSTGRES_USER:-postgres}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-secret_password_here}
      POSTGRES_DB: ${POSTGRES_DB:-nexus_lead_suite}
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ../database/init_db.sql:/docker-entrypoint-initdb.d/init_db.sql:ro
    ports:
      - "5432:5432"

  redis:
    image: redis:7-alpine
    container_name: nexus_redis
    restart: always
    command: redis-server --appendonly yes
    volumes:
      - redis_data:/data
    ports:
      - "6379:6379"

  anti_ban_gateway:
    build:
      context: ../backend/services/anti_ban_gateway
    container_name: nexus_anti_ban
    restart: always
    environment:
      - DATABASE_URL=postgresql://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-secret_password_here}@postgres:5432/${POSTGRES_DB:-nexus_lead_suite}
      - REDIS_URL=redis://redis:6379/0
    depends_on:
      - postgres
      - redis

  scraping_queues:
    build:
      context: ../backend/services/scraping_queues
    container_name: nexus_scraping
    restart: always
    environment:
      - DATABASE_URL=postgresql://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-secret_password_here}@postgres:5432/${POSTGRES_DB:-nexus_lead_suite}
      - REDIS_URL=redis://redis:6379/0
    depends_on:
      - postgres
      - redis

  whatsapp_dispatcher:
    build:
      context: ../backend/services/whatsapp_dispatcher
    container_name: nexus_whatsapp
    restart: always
    environment:
      - DATABASE_URL=postgresql://${POSTGRES_USER:-postgres}:${POSTGRES_PASSWORD:-secret_password_here}@postgres:5432/${POSTGRES_DB:-nexus_lead_suite}
      - REDIS_URL=redis://redis:6379/0
    depends_on:
      - postgres
      - redis

  nginx:
    image: nginx:alpine
    container_name: nexus_nginx
    restart: always
    ports:
      - "80:80"
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf:ro
      - ../frontend/screens:/usr/share/nginx/html:ro
    depends_on:
      - anti_ban_gateway
      - scraping_queues
      - whatsapp_dispatcher

volumes:
  postgres_data:
  redis_data:
""",

    "deploy/nginx.conf": """events {
    worker_connections 1024;
}

http {
    include       /etc/nginx/mime.types;
    default_type  application/octet-stream;
    sendfile        on;
    keepalive_timeout  65;

    upstream anti_ban_upstream {
        server anti_ban_gateway:8001;
    }

    upstream scraping_upstream {
        server scraping_queues:8002;
    }

    upstream whatsapp_upstream {
        server whatsapp_dispatcher:8003;
    }

    server {
        listen 80;
        server_name localhost;

        # Frontend Screens
        location / {
            root /usr/share/nginx/html;
            index 01_dashboard.html;
            try_files $uri $uri/ /01_dashboard.html;
        }

        # API Routing
        location /api/v1/anti-ban/ {
            proxy_pass http://anti_ban_upstream/;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
        }

        location /api/v1/scraping/ {
            proxy_pass http://scraping_upstream/;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
        }

        location /api/v1/whatsapp/ {
            proxy_pass http://whatsapp_upstream/;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
        }

        # WebSocket Streaming
        location /ws/ {
            proxy_pass http://whatsapp_upstream/ws/;
            proxy_http_version 1.1;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection "upgrade";
            proxy_set_header Host $host;
            proxy_read_timeout 86400s;
        }
    }
}
""",

    # 3. قاعدة البيانات
    "database/init_db.sql": """-- Nexus Lead Suite Initial Schema
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email VARCHAR(255) UNIQUE NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS proxies (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    ip VARCHAR(45) NOT NULL,
    port INTEGER NOT NULL,
    protocol VARCHAR(10) DEFAULT 'http',
    country VARCHAR(3),
    is_active BOOLEAN DEFAULT TRUE,
    latency_ms INTEGER DEFAULT 0,
    health_score NUMERIC(5,2) DEFAULT 100.00,
    last_checked TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS scraping_tasks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    platform VARCHAR(50) NOT NULL,
    target_query TEXT NOT NULL,
    status VARCHAR(20) DEFAULT 'pending',
    extracted_count INTEGER DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS whatsapp_campaigns (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    title VARCHAR(255) NOT NULL,
    message_template TEXT NOT NULL,
    total_recipients INTEGER DEFAULT 0,
    sent_count INTEGER DEFAULT 0,
    failed_count INTEGER DEFAULT 0,
    status VARCHAR(20) DEFAULT 'draft',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- إدراج بيانات تجريبية أولية
INSERT INTO proxies (ip, port, protocol, country, latency_ms, health_score) 
VALUES ('178.135.92.14', 8080, 'http', 'SA', 18, 99.8)
ON CONFLICT DO NOTHING;
""",

    # 4. أكواد الخدمات الخلفية (FastAPI Services)
    "backend/services/anti_ban_gateway/main.py": """from fastapi import FastAPI
import uvicorn

app = FastAPI(title="Nexus Anti-Ban & Proxy Gateway")

@app.get("/")
def health_check():
    return {"service": "anti_ban_gateway", "status": "operational", "active_proxies": 24}

@app.get("/proxies")
def get_proxies():
    return [
        {"ip": "178.135.92.14", "country": "SA", "latency": "18ms", "status": "active"},
        {"ip": "194.26.29.11", "country": "AE", "latency": "24ms", "status": "active"}
    ]

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)
""",

    "backend/services/anti_ban_gateway/requirements.txt": """fastapi==0.110.0
uvicorn[standard]==0.28.0
asyncpg==0.29.0
redis==5.0.3
pydantic==2.6.4
""",

    "backend/services/anti_ban_gateway/Dockerfile": """FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8001
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
""",

    "backend/services/scraping_queues/main.py": """from fastapi import FastAPI
import uvicorn

app = FastAPI(title="Nexus Distributed Scraping Queues")

@app.get("/")
def health_check():
    return {"service": "scraping_queues", "status": "running", "active_crawlers": 12}

@app.post("/tasks")
def create_task(platform: str, query: str):
    return {"task_id": "task-uuid-sample", "platform": platform, "status": "queued"}

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8002)
""",

    "backend/services/scraping_queues/requirements.txt": """fastapi==0.110.0
uvicorn[standard]==0.28.0
celery==5.3.6
redis==5.0.3
beautifulsoup4==4.12.3
requests==2.31.0
playwright==1.42.0
""",

    "backend/services/scraping_queues/Dockerfile": """FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8002
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002"]
""",

    "backend/services/whatsapp_dispatcher/main.py": """from fastapi import FastAPI, WebSocket, WebSocketDisconnect
import asyncio
import json
import uvicorn

app = FastAPI(title="Nexus WhatsApp & Farm Dispatcher")

@app.get("/")
def health_check():
    return {"service": "whatsapp_dispatcher", "status": "online"}

@app.websocket("/ws/campaigns/stream")
async def websocket_campaign_stream(websocket: WebSocket):
    await websocket.accept()
    try:
        count = 0
        while True:
            await asyncio.sleep(2)
            count += 1
            payload = {
                "event": "MESSAGE_SENT",
                "campaign_id": "camp_ramadan_2025",
                "recipient": f"+96650{count:06d}",
                "status": "DELIVERED",
                "speed": "4.2 msg/sec"
            }
            await websocket.send_text(json.dumps(payload))
    except WebSocketDisconnect:
        pass

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8003)
""",

    "backend/services/whatsapp_dispatcher/requirements.txt": """fastapi==0.110.0
uvicorn[standard]==0.28.0
websockets==12.0
redis==5.0.3
""",

    "backend/services/whatsapp_dispatcher/Dockerfile": """FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8003
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8003"]
""",

    # 5. سكريبتات الأتمتة (Bash Scripts)
    "deploy/deploy.sh": """#!/bin/bash
set -e
echo "🚀 جاري تشغيل بيئة نكسس..."
if [ ! -f .env ]; then
    cp .env.example .env
fi
docker compose -f deploy/docker-compose.yml up -d --build
echo "✅ تم تشغيل المنظومة بنجاح على http://localhost:80"
""",

    # 6. واجهات الـ HTML الأساسية (Dashboard Screen)
    "frontend/screens/01_dashboard.html": """<!DOCTYPE html>
<html lang="ar" dir="rtl" class="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>نكسس برو | لوحة التحكم المركزية</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://unpkg.com/lucide@latest"></script>
  <link href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;900&display=swap" rel="stylesheet">
  <style>body { font-family: 'Cairo', sans-serif; background-color: #0a0e18; }</style>
</head>
<body class="text-slate-100 flex justify-center pb-24">
  <div class="w-full max-w-md min-h-screen bg-[#0f131d] border-x border-slate-800 p-4">
    <header class="flex justify-between items-center mb-6">
      <h1 class="text-base font-black text-indigo-400">نكسس برو | لوحة التحكم</h1>
      <span class="text-xs bg-emerald-500/20 text-emerald-400 px-2 py-0.5 rounded-full">البروكسي نشط</span>
    </header>
    <div class="grid grid-cols-2 gap-3 mb-6">
      <div class="p-3 bg-slate-800/50 rounded-xl border border-slate-700">
        <div class="text-xs text-slate-400">البيانات اليوم</div>
        <div class="text-xl font-black mt-1">184,921</div>
      </div>
      <div class="p-3 bg-slate-800/50 rounded-xl border border-slate-700">
        <div class="text-xs text-slate-400">الحسابات النشطة</div>
        <div class="text-xl font-black mt-1">48</div>
      </div>
    </div>
    <div class="space-y-2">
      <button class="w-full py-3 bg-indigo-600 rounded-xl font-bold text-sm">بدء استخراج جديد</button>
      <button class="w-full py-3 bg-slate-800 border border-slate-700 rounded-xl font-bold text-sm">فحص البروكسي والأمان</button>
    </div>
  </div>
  <script>lucide.createIcons();</script>
</body>
</html>
"""
}

def create_project(base_path="nexus-lead-suite"):
    print(f"🚀 بدء توليد مجلدات وملفات مشروع Nexus Lead Suite في: {base_path}...")
    
    os.makedirs(base_path, exist_ok=True)
    
    total_files = len(PROJECT_FILES)
    for index, (relative_path, content) in enumerate(PROJECT_FILES.items(), 1):
        full_path = os.path.join(base_path, relative_path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)
            
        print(f"[{index}/{total_files}] تم إنشاء: {relative_path}")
        
    print("\n✨ تم اكتمال بناء المشروع بنجاح 100%!")
    print(f"👉 للدخول والتشغيل في OpenCode أو الطرفية:\n   cd {base_path}\n   docker compose -f deploy/docker-compose.yml up -d --build\n")

if __name__ == "__main__":
    target_dir = sys.argv[1] if len(sys.argv) > 1 else "nexus-lead-suite"
    create_project(target_dir)
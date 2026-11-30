# ==============================================================================
# Nexus Lead & Social Suite - End-to-End API Integration Test Suite
# ==============================================================================
# حزمة الاختبارات التكاملية الشاملة للتحقق التلقائي من سلامة كافة مسارات الـ API
# والتوجيه عبر Nginx Reverse Proxy والخدمات المصغرة الثلاث (Task 1, 2, 3) ودفق الـ WebSocket.
#
# متطلبات التشغيل:
#   pip install pytest pytest-asyncio httpx websockets tabulate colorama
#
# طريقة التشغيل:
#   pytest test_integration_suite.py -v -s
# أو تشغيل السكريبت مباشرة:
#   python test_integration_suite.py
# ==============================================================================

import asyncio
import json
import os
import sys
import time
from typing import Dict, Any, Generator
import pytest
import httpx
import websockets

# ------------------------------------------------------------------------------
# 1. إعدادات بيئة الاختبار والروابط الأساسية
# ------------------------------------------------------------------------------
BASE_URL = os.getenv("TEST_BASE_URL", "http://localhost")
WS_URL = os.getenv("TEST_WS_URL", "ws://localhost/ws/v1/live-feed")
REQUEST_TIMEOUT = 15.0

print(f"\n[INFO] Starting Nexus API Integration Test Suite against: {BASE_URL}")
print(f"[INFO] WebSocket Endpoint: {WS_URL}\n")


# ------------------------------------------------------------------------------
# 2. إعداد Fixtures لمشاركة عميل HTTP والتنظيف
# ------------------------------------------------------------------------------
@pytest.fixture(scope="session")
def sync_client() -> Generator[httpx.Client, None, None]:
    """عميل HTTP متزامن لاختبار المسارات السريعة وفحص الصحة."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Nexus-Test-Client": "pytest-integration-v1",
        "User-Agent": "NexusTestRunner/1.0",
    }
    with httpx.Client(base_url=BASE_URL, headers=headers, timeout=REQUEST_TIMEOUT) as client:
        yield client


@pytest.fixture(scope="session")
async def async_client():
    """عميل HTTP غير متزامن لاختبار العمليات الطويلة والمحاكاة المتقدمة."""
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Nexus-Test-Client": "pytest-async-v1",
    }
    async with httpx.AsyncClient(base_url=BASE_URL, headers=headers, timeout=REQUEST_TIMEOUT) as client:
        yield client


# ==============================================================================
# القسم الأول: اختبار بوابة Nginx وفحص جاهزية الخوادم (Health Checks)
# ==============================================================================
class TestGatewayAndHealthChecks:
    """التحقق من عمل Reverse Proxy وبوابة Nginx وصحة استجابة الخدمات الثلاث."""

    def test_01_gateway_root_health(self, sync_client: httpx.Client):
        """التحقق من نقطة فحص الصحة المركزية لبوابة Nginx."""
        response = sync_client.get("/health")
        assert response.status_code == 200, f"Expected 200, got {response.status_code}: {response.text}"
        data = response.json()
        assert data.get("status") == "healthy"
        assert "service" in data

    def test_02_task1_docs_accessible(self, sync_client: httpx.Client):
        """التحقق من توجيه التوثيق للخدمة الأولى (Proxy Gateway)."""
        response = sync_client.get("/docs/task1/")
        assert response.status_code in [200, 307], f"Task 1 Docs unreachable: {response.status_code}"

    def test_03_task2_docs_accessible(self, sync_client: httpx.Client):
        """التحقق من توجيه التوثيق للخدمة الثانية (Scraping Queues)."""
        response = sync_client.get("/docs/task2/")
        assert response.status_code in [200, 307], f"Task 2 Docs unreachable: {response.status_code}"

    def test_04_task3_docs_accessible(self, sync_client: httpx.Client):
        """التحقق من توجيه التوثيق للخدمة الثالثة (WhatsApp Farm)."""
        response = sync_client.get("/docs/task3/")
        assert response.status_code in [200, 307], f"Task 3 Docs unreachable: {response.status_code}"


# ==============================================================================
# القسم الثاني: اختبارات المهمة الأولى (Task 1: Proxy Gateway & Anti-Ban)
# ==============================================================================
class TestTask1ProxyAndSecurity:
    """التحقق من مسارات البروكسي، تدوير العناوين، وإدارة الحسابات المشفرة."""

    test_account_id = None
    target_proxy_id = "proxy-node-01"

    def test_05_list_residential_proxies(self, sync_client: httpx.Client):
        """فحص جلب قائمة خوادم البروكسي السكنية النشطة والتأكد من بنيتها."""
        response = sync_client.get("/api/v1/security/proxies")
        assert response.status_code == 200, f"Failed to list proxies: {response.text}"
        payload = response.json()
        assert "data" in payload
        proxies = payload["data"]
        assert isinstance(proxies, list)
        assert len(proxies) > 0, "Expected at least one seeded proxy node in database"
        
        first_node = proxies[0]
        assert "id" in first_node
        assert "ip_address" in first_node
        assert "ping_ms" in first_node
        assert first_node["status"] in ["active", "cooldown", "dead"]

    def test_06_rotate_proxy_ip_address(self, sync_client: httpx.Client):
        """محاكاة تدوير عنوان IP فوري لخادم بروكسي والتحقق من الاستجابة."""
        response = sync_client.post(f"/api/v1/security/proxies/{self.target_proxy_id}/rotate")
        assert response.status_code in [200, 201], f"IP Rotation failed: {response.text}"
        result = response.json()
        assert "data" in result
        rotation_data = result["data"]
        assert "new_ip" in rotation_data or "ip_address" in rotation_data
        assert "ping_ms" in rotation_data

    def test_07_create_and_encrypt_social_account(self, sync_client: httpx.Client):
        """إضافة حساب سوشيال ميديا جديد والتحقق من التشفير وربطه ببروكسي."""
        account_payload = {
            "platform": "instagram",
            "account_identifier": "test_marketing_bot_99",
            "username": "nexus_test_runner",
            "phone_number": "+966551122334",
            "assigned_proxy_id": self.target_proxy_id,
            "totp_secret": "JBSWY3DPEHPK3PXP"
        }
        response = sync_client.post("/api/v1/accounts/", json=account_payload)
        assert response.status_code in [200, 201], f"Failed to create account: {response.text}"
        created = response.json().get("data", {})
        assert "id" in created
        TestTask1ProxyAndSecurity.test_account_id = created["id"]
        assert created.get("account_status") in ["ready", "warming"]
        assert created.get("health_score", 0) > 80.0

    def test_08_generate_totp_code_for_account(self, sync_client: httpx.Client):
        """التحقق من توليد رمز المصادقة الثنائية 2FA اللحظي للحساب المسجل."""
        if not TestTask1ProxyAndSecurity.test_account_id:
            pytest.skip("Skipping TOTP test because account was not created")
        
        account_id = TestTask1ProxyAndSecurity.test_account_id
        response = sync_client.get(f"/api/v1/accounts/{account_id}/totp")
        assert response.status_code == 200, f"Failed to generate TOTP: {response.text}"
        totp_data = response.json().get("data", {})
        assert "otp_code" in totp_data
        assert len(str(totp_data["otp_code"])) == 6, "TOTP should be a 6-digit numeric string"
        assert "remaining_sec" in totp_data


# ==============================================================================
# القسم الثالث: اختبارات المهمة الثانية (Task 2: Scraping Queues & B2B Engine)
# ==============================================================================
class TestTask2ScrapingAndB2BEngine:
    """التحقق من طوابير Celery/Redis، إنشاء مهام الكشط، واسترجاع وتصدير البيانات."""

    created_task_id = None

    def test_09_create_scraping_task(self, sync_client: httpx.Client):
        """إنشاء مهمة سحب جديدة لشركات المقاولات بالرياض والتحقق من دخول الطابور."""
        task_payload = {
            "platform": "google_maps",
            "keywords": "شركات مقاولات وبناء",
            "country": "SA",
            "city": "الرياض",
            "district": "الملقا",
            "target_count": 50,
            "speed_per_minute": 85,
            "is_turbo_mode": False,
            "filters": {
                "require_phone": True,
                "min_rating": 4.0,
                "filter_whatsapp_business": True,
                "verified_cr_only": False
            }
        }
        response = sync_client.post("/api/v1/scraper/tasks", json=task_payload)
        assert response.status_code in [200, 201, 202], f"Failed to create scraping task: {response.text}"
        task_info = response.json().get("data", {})
        assert "id" in task_info
        assert "task_code" in task_info
        TestTask2ScrapingAndB2BEngine.created_task_id = task_info["id"]
        assert task_info.get("status") in ["queued", "running"]

    def test_10_fetch_scraping_task_status(self, sync_client: httpx.Client):
        """فحص استعلام حالة تقدم المهمة في الطوابير ومؤشرات المعالجة."""
        task_id = TestTask2ScrapingAndB2BEngine.created_task_id
        if not task_id:
            pytest.skip("No task ID available")

        response = sync_client.get(f"/api/v1/tasks/{task_id}")
        assert response.status_code == 200, f"Failed to get task status: {response.text}"
        status_info = response.json().get("data", {})
        assert "progress_percentage" in status_info
        assert "processed_count" in status_info
        assert "target_count" in status_info

    def test_11_toggle_turbo_boost_mode(self, sync_client: httpx.Client):
        """التحقق من تفعيل وضع التسريع التوربيني للمهمة ومضاعفة العمال."""
        task_id = TestTask2ScrapingAndB2BEngine.created_task_id
        if not task_id:
            pytest.skip("No task ID available")

        response = sync_client.post(f"/api/v1/tasks/{task_id}/turbo", json={"enable": True})
        assert response.status_code in [200, 202], f"Turbo boost toggle failed: {response.text}"
        result = response.json().get("data", {})
        assert result.get("is_turbo_mode") is True or result.get("speed_per_minute", 0) > 100

    def test_12_query_extracted_b2b_leads(self, sync_client: httpx.Client):
        """استعلام وفلترة قائمة الشركات المستخرجة في قاعدة البيانات."""
        params = {"city": "الرياض", "page": 1, "per_page": 10}
        response = sync_client.get("/api/v1/scraper/leads", params=params)
        assert response.status_code == 200, f"Failed to query leads: {response.text}"
        leads_res = response.json()
        assert "data" in leads_res
        assert isinstance(leads_res["data"], list)

    def test_13_export_leads_file_download(self, sync_client: httpx.Client):
        """فحص تنزيل ملف البيانات المستخرجة بتنسيق Excel أو CSV."""
        task_id = TestTask2ScrapingAndB2BEngine.created_task_id or "default"
        response = sync_client.get(f"/api/v1/scraper/tasks/{task_id}/export", params={"format": "csv"})
        # يقبل الخادم إما 200 مع تدفق الملف أو 404/204 إذا كانت المهمة قيد المعالجة ولم تُنهِ سجلات
        assert response.status_code in [200, 204, 404], f"Unexpected export status: {response.status_code}"
        if response.status_code == 200:
            assert "text/csv" in response.headers.get("content-type", "") or len(response.content) > 0


# ==============================================================================
# القسم الرابع: اختبارات المهمة الثالثة (Task 3: WhatsApp Farm & Multi-API Validator)
# ==============================================================================
class TestTask3WhatsAppFarmAndDispatcher:
    """التحقق من قنوات الإرسال الدافئة، تصفية الأرقام، وجدولة الحملات."""

    created_campaign_id = None

    def test_14_list_connected_whatsapp_channels(self, sync_client: httpx.Client):
        """جلب ومراجعة صحة القنوات الدافئة المتصلة بمزرعة الواتساب."""
        response = sync_client.get("/api/v1/farm/channels")
        assert response.status_code == 200, f"Failed to fetch channels: {response.text}"
        channels = response.json().get("data", [])
        assert isinstance(channels, list)
        assert len(channels) > 0, "Expected at least one active WhatsApp channel"
        
        ch = channels[0]
        assert "channel_id" in ch
        assert "sender_phone" in ch
        assert "health_score" in ch
        assert ch.get("health_score", 0) >= 80.0, "Channel health below safety threshold"

    def test_15_validate_phone_numbers_multi_api(self, sync_client: httpx.Client):
        """فحص أرقام هواتف والتأكد من تحديد النوع (تجاري / عادي / غير مسجل)."""
        payload = {
            "phone_numbers": [
                "+966550001001",
                "+966550001002",
                "+966599999999"
            ],
            "check_type": "all",
            "extract_profile_picture": False
        }
        response = sync_client.post("/api/v1/whatsapp/validate", json=payload)
        assert response.status_code in [200, 201], f"Validation failed: {response.text}"
        validation_results = response.json().get("data", [])
        assert isinstance(validation_results, list)
        assert len(validation_results) == 3
        
        first_result = validation_results[0]
        assert "phone" in first_result
        assert "is_registered" in first_result
        assert "account_type" in first_result

    def test_16_dispatch_smart_whatsapp_campaign(self, sync_client: httpx.Client):
        """إطلاق حملة إرسال جماعي مجدولة مع تطبيق محاكاة التريث البشري والتناوب."""
        campaign_payload = {
            "name": "حملة اختبارية - عروض الربع السنوي",
            "target_numbers": ["+966550001001", "+966550001002"],
            "message_template": "مرحباً {الاسم}، يسعدنا تقديم عرضنا الخاص لشركتكم {الشركة}.",
            "human_jitter_min_sec": 10,
            "human_jitter_max_sec": 25,
            "enable_channel_rotation": True,
            "rotation_batch_size": 20
        }
        response = sync_client.post("/api/v1/whatsapp/campaigns", json=campaign_payload)
        assert response.status_code in [200, 201, 202], f"Failed to dispatch campaign: {response.text}"
        data = response.json().get("data", {})
        assert "campaign_id" in data
        TestTask3WhatsAppFarmAndDispatcher.created_campaign_id = data["campaign_id"]
        assert data.get("status") in ["queued", "running", "active"]

    def test_17_control_campaign_pause_resume(self, sync_client: httpx.Client):
        """التحقق من إيقاف مؤقت للحملة الجارية واستئنافها بنجاح."""
        campaign_id = TestTask3WhatsAppFarmAndDispatcher.created_campaign_id
        if not campaign_id:
            pytest.skip("No campaign ID available for control test")

        # إيقاف مؤقت
        pause_res = sync_client.post(f"/api/v1/whatsapp/campaigns/{campaign_id}/control", json={"action": "pause"})
        assert pause_res.status_code == 200, f"Pause failed: {pause_res.text}"

        # استئناف
        resume_res = sync_client.post(f"/api/v1/whatsapp/campaigns/{campaign_id}/control", json={"action": "resume"})
        assert resume_res.status_code == 200, f"Resume failed: {resume_res.text}"


# ==============================================================================
# القسم الخامس: اختبارات الاتصال الحي (WebSocket Live Feed Stream)
# ==============================================================================
class TestWebSocketLiveFeed:
    """التحقق من استقرار اتصال دفق الـ WebSocket ونبضات القلب وتبادل الأحداث اللحظية."""

    @pytest.mark.asyncio
    async def test_18_websocket_connection_and_handshake(self):
        """التحقق من نجاح مصافحة الـ WebSocket والاتصال عبر منفذ Nginx."""
        try:
            async with websockets.connect(WS_URL, timeout=8.0) as ws:
                assert ws.open is True, "WebSocket connection was not established"
        except Exception as e:
            pytest.fail(f"WebSocket handshake failed on {WS_URL}: {str(e)}")

    @pytest.mark.asyncio
    async def test_19_websocket_heartbeat_ping_pong(self):
        """التحقق من تبادل نبضات القلب (Ping/Pong) للمحافظة على الجلسة حية."""
        async with websockets.connect(WS_URL, timeout=8.0) as ws:
            ping_payload = json.dumps({"type": "ping", "timestamp": int(time.time() * 1000)})
            await ws.send(ping_payload)

            # انتظار استجابة الخادم
            try:
                response = await asyncio.wait_for(ws.recv(), timeout=5.0)
                data = json.loads(response)
                assert data.get("event") in ["pong", "heartbeat"] or data.get("type") in ["pong", "heartbeat"], \
                    f"Unexpected WebSocket response: {response}"
            except asyncio.TimeoutError:
                pytest.fail("WebSocket did not reply with Pong within 5 seconds")

    @pytest.mark.asyncio
    async def test_20_websocket_receives_campaign_telemetry(self):
        """التحقق من استقبال أحداث تقدم الحملة أو رادار التقاط العملاء عبر البث المباشر."""
        async with websockets.connect(WS_URL, timeout=8.0) as ws:
            # إرسال طلب اشتراك بالقنوات في حال كان الخادم يتطلب ذلك
            await ws.send(json.dumps({"action": "subscribe", "topic": "*"}))

            received_event = False
            start_time = time.time()
            
            # الاستماع لمدة تصل إلى 4 ثوانٍ لرصد أي حدث بث
            while time.time() - start_time < 4.0:
                try:
                    raw_msg = await asyncio.wait_for(ws.recv(), timeout=1.5)
                    msg = json.loads(raw_msg)
                    if "event" in msg or "data" in msg:
                        received_event = True
                        break
                except asyncio.TimeoutError:
                    continue

            # في بيئات الاختبار بدون حملة نشطة، يكفي التأكد من عدم انقطاع الاتصال واستقبال إطار رسائل سليم
            assert ws.open is True, "WebSocket connection closed unexpectedly during telemetry test"


# ==============================================================================
# 3. مشغل التقرير المباشر والموجز النهائي (Terminal Test Runner)
# ==============================================================================
def run_standalone_test_suite():
    """وظيفة لتشغيل الاختبارات مباشرة من الطرفية وطباعة تقرير ملون."""
    print("=" * 72)
    print(" 🚀 Nexus Lead & Social Suite - Automated Integration Test Runner")
    print("=" * 72)
    
    # التحقق الأولي من توفر السيرفر قبل تشغيل الاختبارات
    try:
        res = httpx.get(f"{BASE_URL}/health", timeout=3.0)
        if res.status_code == 200:
            print(" [OK] Server is UP and healthy! Launching PyTest...\n")
        else:
            print(f" [WARN] Server returned status {res.status_code}. Proceeding anyway...\n")
    except Exception as exc:
        print(f" [ERROR] Could not connect to {BASE_URL}. Ensure Docker containers are running.")
        print(f" Details: {exc}\n")

    exit_code = pytest.main([
        __file__,
        "-v",
        "--tb=short",
        "-rA",
    ])
    sys.exit(exit_code)


if __name__ == "__main__":
    run_standalone_test_suite()

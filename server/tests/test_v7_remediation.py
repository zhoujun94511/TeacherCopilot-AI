"""Regression tests for Track A (v7 remediation: BE-P0-1, BE-P1-1..3, BE-POLICY, BE-P2-1..5)."""

from __future__ import annotations

import gc
import io
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from PIL import Image

from app.ai.providers.base import ProviderConfig
from app.ai.providers.openai_compat import OpenAICompatibleProvider
from app.cli import create_admin
from app.core.aes_policy import (
    MANDATORY_ENCRYPTED_PATHS,
    AesPolicySnapshot,
    is_whitelisted_path,
    should_encrypt_path,
)
from app.core.aes_transport import get_aes_policy_store, get_aes_session_key_store
from app.storage.object_store import LocalPrivateObjectStore, MinioObjectStore


async def _register(client: AsyncClient, username: str, email: str, password: str = "Password123") -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "display_name": f"User {username}",
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


def _auth_headers(sess: dict) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {sess['access_token']}",
        "X-Workspace-Id": sess["workspaces"][0]["id"],
    }


def _jpeg_bytes(w: int = 40, h: int = 40) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (120, 180, 220)).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_be_p0_1_superadmin_reserved_and_case_insensitive_username_uniqueness(client: AsyncClient):
    # Direct registration of "Admin" or "admin" MUST be blocked (403 USERNAME_RESERVED)
    for reserved_name in ("Admin", "ADMIN", "admin", "AdMiN"):
        resp = await client.post(
            "/api/v1/auth/register",
            json={
                "username": reserved_name,
                "email": f"{reserved_name.lower()}_{uuid.uuid4().hex[:6]}@example.com",
                "password": "Password123",
                "display_name": "Impostor",
            },
        )
        assert resp.status_code == 403, resp.text
        assert resp.json()["code"] == "USERNAME_RESERVED"

    # Case-insensitive uniqueness for regular usernames
    first = await _register(client, "TeacherAlice", "alice1@example.com")
    dup_case = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "teacheralice",
            "email": "alice2@example.com",
            "password": "Password123",
            "display_name": "Duplicate Case",
        },
    )
    assert dup_case.status_code == 409
    assert dup_case.json()["code"] == "AUTH_USER_EXISTS"

    # Existing exact & case-insensitive login still works
    login_exact = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "TeacherAlice", "password": "Password123"},
    )
    assert login_exact.status_code == 200
    assert login_exact.json()["data"]["user"]["id"] == first["user"]["id"]

    login_lower = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "teacheralice", "password": "Password123"},
    )
    assert login_lower.status_code == 200
    assert login_lower.json()["data"]["user"]["id"] == first["user"]["id"]


@pytest.mark.asyncio
async def test_be_p1_1_sync_cursor_lock_acquired_in_online_writers_and_sync_push(client: AsyncClient):
    sess = await _register(client, "lock_teacher", "lock_teacher@example.com")
    h = _auth_headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "一年级1班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "张小三", "student_no": "101"})
    ).json()["data"]["id"]
    task_id = (
        await client.post(
            f"/api/v1/classes/{cls_id}/recitations",
            headers=h,
            json={"title": "静夜思", "subject": "语文"},
        )
    ).json()["data"]["id"]

    lock_calls: list[uuid.UUID] = []

    async def _spy_lock(_db, ws_id: uuid.UUID) -> None:
        lock_calls.append(ws_id)

    with (
        patch("app.modules.attendance.router.acquire_workspace_sync_cursor_lock", side_effect=_spy_lock),
        patch("app.modules.points.router.acquire_workspace_sync_cursor_lock", side_effect=_spy_lock),
        patch("app.modules.teaching.router.acquire_workspace_sync_cursor_lock", side_effect=_spy_lock),
        patch("app.modules.sync.router.acquire_workspace_sync_cursor_lock", side_effect=_spy_lock),
    ):
        # 1. create_session
        r_sess = await client.post(
            f"/api/v1/classes/{cls_id}/attendance/sessions",
            headers=h,
            json={"session_date": "2026-12-22", "period_label": "早读"},
        )
        assert r_sess.status_code == 200
        sess_id = r_sess.json()["data"]["id"]

        # 2. batch_upsert_records
        r_rec = await client.put(
            f"/api/v1/attendance/sessions/{sess_id}/records",
            headers=h,
            json={"records": [{"student_id": stu_id, "status": "late", "remark": "迟到"}]},
        )
        assert r_rec.status_code == 200

        # 3. submit_session
        r_sub = await client.post(f"/api/v1/attendance/sessions/{sess_id}/submit", headers=h)
        assert r_sub.status_code == 200

        # 4. add_point_record
        r_pt = await client.post(
            f"/api/v1/classes/{cls_id}/points",
            headers=h,
            json={"student_id": stu_id, "delta": 3, "reason": "认真听讲"},
        )
        assert r_pt.status_code == 200
        pt_id = r_pt.json()["data"]["id"]

        # 5. void_point_record
        r_void = await client.post(
            f"/api/v1/points/{pt_id}/void",
            headers=h,
            json={"void_reason": "误录"},
        )
        assert r_void.status_code == 200

        # 6. update_recitation_record
        r_recit = await client.put(
            f"/api/v1/recitations/{task_id}/record",
            headers=h,
            json={"student_id": stu_id, "status": "passed", "remark": "流利"},
        )
        assert r_recit.status_code == 200

        # 7. sync_push (verify lock acquired BEFORE prefetch_sync_batch)
        call_order: list[str] = []

        async def _ordered_lock(_db, ws_id: uuid.UUID) -> None:
            call_order.append("lock")
            lock_calls.append(ws_id)

        from app.modules.sync import router as sync_router_mod

        orig_prefetch = sync_router_mod.prefetch_sync_batch

        async def _ordered_prefetch(db, ws_id, ops):
            call_order.append("prefetch")
            return await orig_prefetch(db, ws_id, ops)

        with (
            patch("app.modules.sync.router.acquire_workspace_sync_cursor_lock", side_effect=_ordered_lock),
            patch("app.modules.sync.router.prefetch_sync_batch", side_effect=_ordered_prefetch),
        ):
            r_push = await client.post(
                "/api/v1/sync/push",
                headers=h,
                json={
                    "operations": [
                        {
                            "operation_id": str(uuid.uuid4()),
                            "class_id": cls_id,
                            "entity_type": "point_record",
                            "entity_id": str(uuid.uuid4()),
                            "operation_type": "create",
                            "base_version": 0,
                            "payload": {"student_id": stu_id, "delta": 2, "reason": "离线加分"},
                        }
                    ]
                },
            )
            assert r_push.status_code == 200
            assert call_order == ["lock", "prefetch"]

    assert len(lock_calls) == 7


@pytest.mark.asyncio
async def test_be_p1_2_non_image_chat_attachment_returns_400(client: AsyncClient):
    sess = await _register(client, "chat_img_teacher", "chat_img@example.com")
    h = _auth_headers(sess)

    # Configure an active AI provider
    prov_resp = await client.post(
        "/api/v1/ai/providers",
        headers=h,
        json={
            "name": "Qwen Test",
            "provider_type": "qwen",
            "api_key": "sk-test-1234",
            "model_name": "qwen-vl-max",
            "capabilities": {"text": True, "vision": True},
            "is_default": True,
        },
    )
    assert prov_resp.status_code == 200

    # Create conversation
    conv_id = (
        await client.post(
            "/api/v1/ai/conversations",
            headers=h,
            json={"title": "附件校验测试", "skill_name": "lesson-planning"},
        )
    ).json()["data"]["id"]

    # Upload a PDF (non-image) file
    pdf_up = await client.post(
        "/api/v1/files/upload",
        headers=h,
        files={"file": ("handout.pdf", b"%PDF-1.4\n%test\n%%EOF", "application/pdf")},
    )
    assert pdf_up.status_code == 200
    pdf_file_id = pdf_up.json()["data"]["id"]

    # Sending PDF as image_file_id in chat MUST return 400 INVALID_IMAGE_FILE (not 500)
    chat_resp = await client.post(
        f"/api/v1/ai/conversations/{conv_id}/chat",
        headers=h,
        json={"prompt": "分析这张图", "image_file_id": pdf_file_id},
    )
    assert chat_resp.status_code == 400, chat_resp.text
    assert chat_resp.json()["code"] == "INVALID_IMAGE_FILE"

    # Also verify stream endpoint returns 400 INVALID_IMAGE_FILE
    stream_resp = await client.post(
        f"/api/v1/ai/conversations/{conv_id}/chat/stream",
        headers=h,
        json={"prompt": "分析这张图", "image_file_id": pdf_file_id},
    )
    assert stream_resp.status_code == 400, stream_resp.text
    assert stream_resp.json()["code"] == "INVALID_IMAGE_FILE"

    # Corrupt image stored in object store -> returns 400 FILE_COMPRESS_FAILED (not 500)
    img_up = await client.post(
        "/api/v1/files/upload",
        headers=h,
        files={"file": ("ok.jpg", _jpeg_bytes(), "image/jpeg")},
    )
    assert img_up.status_code == 200
    img_file_id = img_up.json()["data"]["id"]

    with patch("app.modules.ai.chat_router.build_isolated_chat_turn", side_effect=ValueError("corrupt jpeg")):
        bad_img_resp = await client.post(
            f"/api/v1/ai/conversations/{conv_id}/chat",
            headers=h,
            json={"prompt": "分析图片", "image_file_id": img_file_id},
        )
        assert bad_img_resp.status_code == 400
        assert bad_img_resp.json()["code"] == "FILE_COMPRESS_FAILED"


def test_be_p1_3_minio_and_local_open_stream_close_on_unstarted_and_early_abort(tmp_path):
    class _FakeMinioResponse:
        def __init__(self, chunks: list[bytes]) -> None:
            self._chunks = chunks
            self.closed_count = 0
            self.released_count = 0

        def stream(self, _chunk_size: int):
            yield from self._chunks

        def close(self) -> None:
            self.closed_count += 1

        def release_conn(self) -> None:
            self.released_count += 1

    class _FakeMinioClient:
        def __init__(self, responses: list[_FakeMinioResponse]) -> None:
            self._responses = responses

        def get_object(self, _bucket: str, _key: str):
            return self._responses.pop(0)

    r_unstarted = _FakeMinioResponse([b"aaa", b"bbb"])
    r_partial = _FakeMinioResponse([b"111", b"222", b"333"])
    r_gc = _FakeMinioResponse([b"xxx", b"yyy"])

    store = MinioObjectStore.__new__(MinioObjectStore)
    store._client = _FakeMinioClient([r_unstarted, r_partial, r_gc])  # type: ignore[assignment]
    store._verified_buckets = set()

    # Case 1: unstarted stream explicitly closed
    s1 = store.open_stream("b", "k1")
    assert s1 is not None
    s1.close()
    s1.close()  # idempotent
    assert r_unstarted.closed_count == 1
    assert r_unstarted.released_count == 1

    # Case 2: partially read stream aborted early
    s2 = store.open_stream("b", "k2")
    assert s2 is not None
    assert next(s2) == b"111"
    s2.close()
    assert r_partial.closed_count == 1
    assert r_partial.released_count == 1

    # Case 3: unstarted stream dropped without calling close() -> GC finalizer releases connection
    s3 = store.open_stream("b", "k3")
    assert s3 is not None
    del s3
    gc.collect()
    assert r_gc.closed_count == 1
    assert r_gc.released_count == 1

    # LocalPrivateObjectStore early abort closes file handle cleanly
    local_store = LocalPrivateObjectStore(root=tmp_path)
    local_store.put_bytes("b", "doc.bin", b"0123456789" * 10, "application/octet-stream")
    ls = local_store.open_stream("b", "doc.bin", chunk_size=10)
    assert ls is not None
    assert next(ls) == b"0123456789"
    ls.close()
    ls.close()
    assert list(ls) == []


@pytest.mark.asyncio
async def test_be_policy_mandatory_auth_paths_cannot_be_whitelisted(client: AsyncClient):
    # Pure policy checks: mandatory auth paths ALWAYS take precedence over whitelist_paths when enabled=True
    assert "/api/v1/auth/login" in MANDATORY_ENCRYPTED_PATHS
    assert "/api/v1/auth/register" in MANDATORY_ENCRYPTED_PATHS
    assert "/api/v1/auth/refresh" in MANDATORY_ENCRYPTED_PATHS
    assert "/api/v1/auth/password" in MANDATORY_ENCRYPTED_PATHS
    assert "/api/v1/auth/qr/confirm" in MANDATORY_ENCRYPTED_PATHS

    tampered_policy = AesPolicySnapshot(
        enabled=True,
        enforce_required=True,
        whitelist_paths=("/api/v1/auth/login", "/api/v1/auth/*", "/*"),
        encrypted_paths=(),
    )
    for path in (
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/refresh",
        "/api/v1/auth/password",
        "/api/v1/auth/qr/confirm",
        "/api/v1/auth/qr-login/ticket123/confirm",
    ):
        assert should_encrypt_path(path, tampered_policy) is True
        assert is_whitelisted_path(path, tampered_policy) is False

    disabled_policy = AesPolicySnapshot(
        enabled=False,
        enforce_required=True,
        whitelist_paths=(),
        encrypted_paths=MANDATORY_ENCRYPTED_PATHS,
    )
    assert should_encrypt_path("/api/v1/auth/login", disabled_policy) is False

    # API test: superadmin PUT /api/v1/security/aes-whitelist rejects mandatory auth paths with 422
    await create_admin("admin", "admin_policy@example.com", "安全管理员", "Password123")
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "admin", "password": "Password123"},
    )
    assert login_resp.status_code == 200
    h_admin = _auth_headers(login_resp.json()["data"])

    for forbidden_pat in (
        "/api/v1/auth/login",
        "/api/v1/auth/register",
        "/api/v1/auth/refresh",
        "/api/v1/auth/password",
        "/api/v1/auth/qr/confirm",
        "/api/v1/auth/qr-login/*/confirm",
        "/api/v1/auth/*",
        "/*",
    ):
        resp = await client.put(
            "/api/v1/security/aes-whitelist",
            headers=h_admin,
            json={"whitelist_paths": [forbidden_pat]},
        )
        assert resp.status_code == 422, f"Expected 422 for {forbidden_pat}, got {resp.status_code}: {resp.text}"
        assert resp.json()["code"] == "VALIDATION_ERROR"

    get_aes_policy_store().reset_from_settings()
    get_aes_session_key_store().clear()


@pytest.mark.asyncio
async def test_be_p2_1_patch_explicit_null_on_non_nullable_columns_returns_422(client: AsyncClient):
    sess = await _register(client, "patch_null_teacher", "patch_null@example.com")
    h = _auth_headers(sess)
    cls_id = (await client.post("/api/v1/classes", headers=h, json={"name": "四年级1班"})).json()["data"]["id"]
    stu_id = (
        await client.post(f"/api/v1/classes/{cls_id}/students", headers=h, json={"name": "周小五", "student_no": "401"})
    ).json()["data"]["id"]
    g_id = (
        await client.post(
            f"/api/v1/students/{stu_id}/guardians",
            headers=h,
            json={"name": "周爸爸", "relation": "父亲", "is_primary": True},
        )
    ).json()["data"]["id"]

    # Student non-nullable fields
    for payload in (
        {"name": None},
        {"class_id": None},
        {"is_special_attention": None},
        {"special_tags": None},
        {"status": None},
    ):
        r = await client.patch(f"/api/v1/students/{stu_id}", headers=h, json=payload)
        assert r.status_code == 422, f"student payload {payload}: {r.status_code} {r.text}"

    # Nullable student field clearing still succeeds
    r_ok_stu = await client.patch(f"/api/v1/students/{stu_id}", headers=h, json={"teacher_note": None})
    assert r_ok_stu.status_code == 200

    # Guardian non-nullable fields
    for payload in ({"name": None}, {"relation": None}, {"is_primary": None}):
        r = await client.patch(f"/api/v1/guardians/{g_id}", headers=h, json=payload)
        assert r.status_code == 422, f"guardian payload {payload}: {r.status_code} {r.text}"

    # Class non-nullable fields
    for payload in ({"name": None}, {"status": None}):
        r = await client.patch(f"/api/v1/classes/{cls_id}", headers=h, json=payload)
        assert r.status_code == 422, f"class payload {payload}: {r.status_code} {r.text}"

    # Nullable class field clearing still succeeds
    r_ok_cls = await client.patch(f"/api/v1/classes/{cls_id}", headers=h, json={"grade_level": None})
    assert r_ok_cls.status_code == 200


@pytest.mark.asyncio
async def test_be_p2_2_openai_stream_error_chunk_raises_value_error():
    class _FakeStreamResp:
        def __init__(self) -> None:
            self.headers = {"content-type": "text/event-stream"}

        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        async def aiter_lines():
            yield 'data: {"choices":[{"delta":{"content":"你好"}}]}'
            yield 'data: {"error":{"message":"rate limit exceeded","type":"rate_limit_error"}}'

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

    class _FakeAsyncClient:
        def __init__(self, **_kwargs) -> None:
            pass

        @staticmethod
        def stream(*_args, **_kwargs):
            return _FakeStreamResp()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return False

    provider = OpenAICompatibleProvider()
    cfg = ProviderConfig(
        provider_type="openai",
        base_url="https://api.openai.com/v1",
        api_key="sk-test",
        model_name="gpt-4o-mini",
        stream=True,
    )

    chunks: list[str] = []
    with patch("app.ai.providers.openai_compat.httpx.AsyncClient", _FakeAsyncClient):
        with pytest.raises(ValueError, match="rate limit exceeded"):
            async for piece in provider.stream_chat_completion(cfg, [{"role": "user", "content": "hi"}]):
                chunks.append(piece)

    assert chunks == ["你好"]


@pytest.mark.asyncio
async def test_be_p2_4_ssrf_ipv4_mapped_ipv6_metadata_blocked(client: AsyncClient):
    sess = await _register(client, "ssrf_teacher", "ssrf@example.com")
    h = _auth_headers(sess)

    # IPv4-mapped IPv6 cloud metadata MUST be blocked for BOTH external providers AND ollama
    for ptype in ("openai", "ollama"):
        resp = await client.post(
            "/api/v1/ai/providers",
            headers=h,
            json={
                "name": f"SSRF {ptype}",
                "provider_type": ptype,
                "base_url": "http://[::ffff:169.254.169.254]/latest/meta-data/",
                "api_key": "sk-test",
                "model_name": "test-model",
            },
        )
        assert resp.status_code == 422, f"{ptype}: {resp.status_code} {resp.text}"
        assert resp.json()["code"] == "VALIDATION_ERROR"

    # IPv4-mapped IPv6 loopback/private blocked for non-ollama
    resp_priv = await client.post(
        "/api/v1/ai/providers",
        headers=h,
        json={
            "name": "SSRF Loopback Mapped",
            "provider_type": "openai",
            "base_url": "http://[::ffff:127.0.0.1]:8000/v1",
            "api_key": "sk-test",
            "model_name": "test-model",
        },
    )
    assert resp_priv.status_code == 422

    # DNS resolving to ::ffff:169.254.169.254 blocked even for ollama
    import asyncio

    fake_getaddrinfo = AsyncMock(return_value=[(10, 1, 6, "", ("::ffff:169.254.169.254", 80, 0, 0))])
    with patch.object(asyncio.get_running_loop(), "getaddrinfo", fake_getaddrinfo):
        resp_dns = await client.post(
            "/api/v1/ai/providers",
            headers=h,
            json={
                "name": "SSRF DNS Mapped",
                "provider_type": "ollama",
                "base_url": "http://evil-rebind.example.com/v1",
                "api_key": "",
                "model_name": "llama3",
            },
        )
        assert resp_dns.status_code == 422


@pytest.mark.asyncio
async def test_be_p2_5_uncompressed_passthrough_image_uses_detected_mime(client: AsyncClient):
    sess = await _register(client, "mime_teacher", "mime_teacher@example.com")
    h = _auth_headers(sess)

    # Upload real small RGB JPEG bytes with mismatched .png extension -> passes through uncompressed,
    # stored mime_type MUST be Pillow-detected "image/jpeg" instead of extension-guessed "image/png"
    up = await client.post(
        "/api/v1/files/upload",
        headers=h,
        files={"file": ("actually_jpeg.png", _jpeg_bytes(), "image/png")},
    )
    assert up.status_code == 200, up.text
    up_data = up.json()["data"]
    assert up_data["compressed"] is False
    file_id = up_data["id"]

    meta = await client.get(f"/api/v1/files/{file_id}/meta", headers=h)
    assert meta.status_code == 200
    assert meta.json()["data"]["mime_type"] == "image/jpeg"


@pytest.mark.asyncio
async def test_post_v7_cross_user_email_username_collision_returns_409(client: AsyncClient):
    await _register(client, "TeacherAlice", "alice_v7@example.com")
    await _register(client, "TeacherBob", "bob_v7@example.com")

    # Colliding username of User A AND email of User B must return 409 (not 500 MultipleResultsFound)
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "teacheralice",
            "email": "bob_v7@example.com",
            "password": "Password123!",
            "display_name": "Collision",
        },
    )
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "AUTH_USER_EXISTS"


@pytest.mark.asyncio
async def test_post_v7_update_policy_preserves_mandatory_encrypted_paths():
    from app.core.aes_policy import MANDATORY_ENCRYPTED_PATHS, AesPolicyStore

    store = AesPolicyStore()
    snap = await store.update_policy(
        whitelist_paths=["/api/v1/health"],
        encrypted_paths=[],
        enforce_required=True,
    )
    for mp in MANDATORY_ENCRYPTED_PATHS:
        assert mp in snap.encrypted_paths
        assert mp in snap.to_public_dict()["encrypted_paths"]

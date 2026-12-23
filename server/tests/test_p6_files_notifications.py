import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_p6_private_file_upload_isolation_and_push_device_registration(client: AsyncClient):
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "p6_user_a",
            "email": "p6a@school.edu.cn",
            "password": "Password123",
            "display_name": "甲老师",
        },
    )
    da = reg_a.json()["data"]
    ha = {"Authorization": f"Bearer {da['access_token']}", "X-Workspace-Id": da["workspaces"][0]["id"]}

    reg_b = await client.post(
        "/api/v1/auth/register",
        json={
            "username": "p6_user_b",
            "email": "p6b@school.edu.cn",
            "password": "Password123",
            "display_name": "乙老师",
        },
    )
    db_data = reg_b.json()["data"]
    hb = {"Authorization": f"Bearer {db_data['access_token']}", "X-Workspace-Id": db_data["workspaces"][0]["id"]}

    # Reject executable or HEIC upload
    bad = await client.post(
        "/api/v1/files/upload",
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
        headers=ha,
    )
    assert bad.status_code == 400
    assert bad.json()["code"] == "FILE_TYPE_NOT_ALLOWED"

    # Valid JPG upload succeeds
    import io

    from PIL import Image

    jpg_buf = io.BytesIO()
    Image.new("RGB", (48, 48), (235, 235, 235)).save(jpg_buf, format="JPEG")
    ok_up = await client.post(
        "/api/v1/files/upload",
        files={"file": ("exam_page.jpg", jpg_buf.getvalue(), "image/jpeg")},
        headers=ha,
    )
    assert ok_up.status_code == 200
    file_id = ok_up.json()["data"]["id"]

    # Owner A can inspect file metadata; User B in another Workspace gets 404 (fail-closed)
    assert (await client.get(f"/api/v1/files/{file_id}/meta", headers=ha)).status_code == 200
    assert (await client.get(f"/api/v1/files/{file_id}/meta", headers=hb)).status_code == 404

    # Push device registration (APNs / FCM)
    reg_push = await client.post(
        "/api/v1/notifications/devices",
        json={
            "platform": "ios",
            "push_provider": "apns",
            "push_token": "apns-device-token-1234567890abcdef",
        },
        headers=ha,
    )
    assert reg_push.status_code == 200
    assert reg_push.json()["data"]["platform"] == "ios"

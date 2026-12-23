import Foundation
import XCTest
@testable import TeacherCopilotCore

final class DesignAndAuthTests: XCTestCase {
    func testDesignTokensMatchCanonicalPalette() {
        XCTAssertEqual(TCDesignTokens.brandPrimaryLightHex, "#165DFF")
        XCTAssertEqual(TCDesignTokens.brandPrimaryDarkHex, "#4C8DFF")
        XCTAssertEqual(TCDesignTokens.brandAILightHex, "#D97706")
    }

    func testAllSixSyncStatesProduceExplicitChineseLabels() {
        XCTAssertEqual(TCSyncState.allCases.count, 6)
        XCTAssertEqual(TCSyncState.offline.displayLabel(), "离线模式 · 操作将本地保存")
        XCTAssertEqual(TCSyncState.pending.displayLabel(count: 4), "待同步 (4 条)")
        XCTAssertEqual(TCSyncState.conflict.displayLabel(count: 2), "存在 2 项冲突待处理")
    }

    func testDecodeBackendAuthEnvelope() throws {
        let json = """
        {
          "code": "OK",
          "message": "登录成功",
          "request_id": "req_1234",
          "data": {
            "access_token": "jwt-token",
            "refresh_token": "tcr_refresh",
            "token_type": "Bearer",
            "expires_in": 900,
            "device_id": "11111111-1111-1111-1111-111111111111",
            "user": {
              "id": "22222222-2222-2222-2222-222222222222",
              "username": "teacher_li",
              "email": "li@school.edu.cn",
              "display_name": "李老师",
              "is_active": true
            },
            "workspaces": [
              {
                "id": "33333333-3333-3333-3333-333333333333",
                "name": "李老师的工作空间",
                "slug": "ws-li",
                "role": "owner"
              }
            ]
          }
        }
        """.data(using: .utf8)!

        let envelope = try JSONDecoder().decode(TCApiEnvelope<TCAuthTokenPair>.self, from: json)
        XCTAssertEqual(envelope.code, "OK")
        XCTAssertEqual(envelope.data?.user.displayName, "李老师")
        XCTAssertEqual(envelope.data?.workspaces.first?.role, "owner")
    }
}

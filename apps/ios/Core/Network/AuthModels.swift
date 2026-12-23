import Foundation

public struct TCApiEnvelope<T: Decodable & Sendable>: Decodable, Sendable {
    public let code: String
    public let message: String
    public let data: T?
    public let requestId: String

    enum CodingKeys: String, CodingKey {
        case code
        case message
        case data
        case requestId = "request_id"
    }
}

public struct TCWorkspaceSummary: Codable, Identifiable, Sendable, Equatable {
    public let id: UUID
    public let name: String
    public let slug: String
    public let role: String
}

public struct TCUserProfile: Codable, Identifiable, Sendable, Equatable {
    public let id: UUID
    public let username: String
    public let email: String
    public let displayName: String
    public let isActive: Bool

    enum CodingKeys: String, CodingKey {
        case id
        case username
        case email
        case displayName = "display_name"
        case isActive = "is_active"
    }
}

public struct TCAuthTokenPair: Codable, Sendable, Equatable {
    public let accessToken: String
    public let refreshToken: String
    public let tokenType: String
    public let expiresIn: Int
    public let deviceId: UUID
    public let user: TCUserProfile
    public let workspaces: [TCWorkspaceSummary]

    enum CodingKeys: String, CodingKey {
        case accessToken = "access_token"
        case refreshToken = "refresh_token"
        case tokenType = "token_type"
        case expiresIn = "expires_in"
        case deviceId = "device_id"
        case user
        case workspaces
    }
}

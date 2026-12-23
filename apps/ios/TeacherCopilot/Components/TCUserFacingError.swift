#if canImport(SwiftUI)
import Foundation
import TeacherCopilotCore

/// Translates raw networking, crypto handshake, and HTTP status errors into warm, plain teacher-friendly messages.
/// Never leaks raw English `URLError`, `AES handshake failed (HTTP 502)`, or stack/protocol jargon to teachers.
enum TCUserFacingError {
    private static let technicalMarkers: [String] = [
        "aes handshake",
        "http 4",
        "http 5",
        "urlerror",
        "nsurlerror",
        "nsposixerror",
        "sockettimeout",
        "timed out",
        "could not connect to the server",
        "the internet connection appears to be offline",
        "a server with the specified hostname could not be found",
        "network connection was lost",
        "secure connection failed",
        "bad gateway",
        "service unavailable",
        "gateway timeout",
        "internal server error",
        "traceback",
        "exception",
        "json",
        "ecdh",
        "hkdf",
        "cipher",
        "paddle_ocr",
        "base64",
        "sqlalchemy",
        "psycopg",
        "uvicorn",
        "errno",
        "err_",
        "operation couldn't be completed",
        "the data couldn't be read",
    ]

    static func message(for error: Error) -> String {
        if error is CancellationError {
            return L10n("error.cancelled")
        }

        if error is AesTransportError {
            return L10n("error.secure_channel")
        }

        if let urlError = error as? URLError {
            return message(for: urlError)
        }

        if error is DecodingError {
            return L10n("error.server.busy")
        }

        let nsErr = error as NSError
        if nsErr.domain == NSURLErrorDomain {
            return message(for: URLError(URLError.Code(rawValue: nsErr.code)))
        }

        if nsErr.domain == "TeacherCopilotAPI" || nsErr.domain == "TeacherCopilotAI" || nsErr.domain == "TeacherCopilotASR" {
            let raw = nsErr.localizedDescription.trimmingCharacters(in: .whitespacesAndNewlines)
            if !raw.isEmpty && !looksTechnical(raw) {
                return raw
            }
            return message(forStatusCode: nsErr.code)
        }

        let raw = nsErr.localizedDescription.trimmingCharacters(in: .whitespacesAndNewlines)
        if !raw.isEmpty && !looksTechnical(raw) {
            return raw
        }
        return L10n("error.generic")
    }

    /// Sanitizes already-persisted or server-returned error strings (e.g., AI grading task or outbox `lastErrorMessage`).
    static func sanitize(_ raw: String?) -> String {
        let trimmed = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return L10n("error.generic") }
        let lower = trimmed.lowercased()
        if lower.contains("aes handshake") {
            return L10n("error.secure_channel")
        }
        if lower.contains("timed out") || lower.contains("timeout") {
            return L10n("error.network.timeout")
        }
        if lower.contains("offline") || lower.contains("not connected") || lower.contains("connection was lost") {
            return L10n("error.network.offline")
        }
        if lower.contains("502") || lower.contains("503") || lower.contains("504") || lower.contains("500") {
            return L10n("error.server.busy")
        }
        if lower.contains("401") || lower.contains("unauthorized") {
            return L10n("error.auth.expired")
        }
        if lower.contains("403") || lower.contains("forbidden") {
            return L10n("error.permission.denied")
        }
        if lower.contains("422") || lower.contains("validation") {
            return L10n("error.invalid_input")
        }
        if looksTechnical(trimmed) {
            return L10n("error.generic")
        }
        return trimmed
    }

    private static func message(for urlError: URLError) -> String {
        switch urlError.code {
        case .notConnectedToInternet, .networkConnectionLost, .dataNotAllowed, .internationalRoamingOff:
            return L10n("error.network.offline")
        case .timedOut:
            return L10n("error.network.timeout")
        case .cannotFindHost, .cannotConnectToHost, .dnsLookupFailed,
             .secureConnectionFailed, .serverCertificateUntrusted,
             .serverCertificateHasBadDate, .serverCertificateNotYetValid,
             .serverCertificateHasUnknownRoot:
            return L10n("error.server.unreachable")
        case .userAuthenticationRequired:
            return L10n("error.auth.expired")
        case .badURL, .unsupportedURL:
            return L10n("error.server.config")
        case .cancelled:
            return L10n("error.cancelled")
        default:
            return L10n("error.network.generic")
        }
    }

    private static func message(forStatusCode code: Int) -> String {
        switch code {
        case 401:
            return L10n("error.auth.expired")
        case 403:
            return L10n("error.permission.denied")
        case 404:
            return L10n("error.not_found")
        case 409:
            return L10n("error.conflict")
        case 413:
            return L10n("error.payload.too_large")
        case 400, 422:
            return L10n("error.invalid_input")
        case 429:
            return L10n("error.rate_limited")
        case 500...599:
            return L10n("error.server.busy")
        default:
            return L10n("error.generic")
        }
    }

    private static func looksTechnical(_ text: String) -> Bool {
        let lower = text.lowercased()
        if technicalMarkers.contains(where: { lower.contains($0) }) {
            return true
        }
        // Catch pure status codes like "HTTP 502" or "Status 500"
        if lower.hasPrefix("http ") || lower.hasPrefix("status ") {
            return true
        }
        // If current UI is Chinese and string has zero CJK characters while looking like a system/framework error
        if AppLocalization.currentLocaleCode != "en" {
            let hasCJK = text.unicodeScalars.contains { scalar in
                (0x4E00...0x9FFF).contains(scalar.value)
            }
            if !hasCJK && text.count > 24 && (lower.contains("error") || lower.contains("failed") || lower.contains("unable") || lower.contains("invalid") || lower.contains("cannot")) {
                return true
            }
        }
        return false
    }
}
#endif

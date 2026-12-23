import Foundation
import os
#if canImport(Security)
import Security
#endif

public protocol TCSessionStore: Sendable {
    func getAccessToken() -> String?
    func getRefreshToken() -> String?
    func getWorkspaceId() -> String?
    func getDeviceId() -> String?
    func saveSession(accessToken: String, refreshToken: String, workspaceId: String, deviceId: String)
    func clear()
}

public final class TCInMemorySessionStore: TCSessionStore, Sendable {
    private struct State: Sendable {
        var access: String?
        var refresh: String?
        var workspace: String?
        var device: String?
    }

    private let stateLock = OSAllocatedUnfairLock<State>(initialState: State())

    public init() {}

    public func getAccessToken() -> String? { stateLock.withLock { $0.access } }
    public func getRefreshToken() -> String? { stateLock.withLock { $0.refresh } }
    public func getWorkspaceId() -> String? { stateLock.withLock { $0.workspace } }
    public func getDeviceId() -> String? { stateLock.withLock { $0.device } }

    public func saveSession(accessToken: String, refreshToken: String, workspaceId: String, deviceId: String) {
        stateLock.withLock { state in
            state.access = accessToken
            state.refresh = refreshToken
            state.workspace = workspaceId
            state.device = deviceId
        }
    }

    public func clear() {
        stateLock.withLock { state in
            state.access = nil
            state.refresh = nil
            state.workspace = nil
            state.device = nil
        }
    }
}

#if canImport(Security)
internal protocol TCKeychainStorageBackend: Sendable {
    func copyMatching(service: String, account: String) -> (status: OSStatus, data: Data?)
    func update(service: String, account: String, data: Data) -> OSStatus
    func add(service: String, account: String, data: Data) -> OSStatus
    func delete(service: String, account: String) -> OSStatus
}

private struct TCSystemKeychainBackend: TCKeychainStorageBackend {
    func copyMatching(service: String, account: String) -> (status: OSStatus, data: Data?) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        guard status == errSecSuccess, let data = result as? Data else {
            return (status, nil)
        }
        return (errSecSuccess, data)
    }

    func update(service: String, account: String, data: Data) -> OSStatus {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        let attributes: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        return SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
    }

    func add(service: String, account: String, data: Data) -> OSStatus {
        let attrs: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        return SecItemAdd(attrs as CFDictionary, nil)
    }

    func delete(service: String, account: String) -> OSStatus {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        return SecItemDelete(query as CFDictionary)
    }
}

/// Production Keychain-backed credential store using kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
/// backed by a lock-protected in-memory read cache to eliminate per-request Keychain IPC overhead.
public final class TCKeychainSessionStore: TCSessionStore, Sendable {
    private struct CacheEntry: Sendable {
        var generation: UInt64 = 0
        var loadedKeys: Set<String> = []
        var values: [String: String] = [:]
    }

    private static let allKeys = ["access_token", "refresh_token", "workspace_id", "device_id"]
    private static let cacheLock = OSAllocatedUnfairLock<[String: CacheEntry]>(initialState: [:])
    private static let ioLock = NSLock()

    private let service: String
    private let backend: TCKeychainStorageBackend

    public init(service: String = "com.teachercopilot.ios.auth") {
        self.service = service
        self.backend = TCSystemKeychainBackend()
    }

    internal init(service: String, backend: TCKeychainStorageBackend) {
        self.service = service
        self.backend = backend
    }

    public func getAccessToken() -> String? { read(account: "access_token") }
    public func getRefreshToken() -> String? { read(account: "refresh_token") }
    public func getWorkspaceId() -> String? { read(account: "workspace_id") }
    public func getDeviceId() -> String? { read(account: "device_id") }

    public func saveSession(accessToken: String, refreshToken: String, workspaceId: String, deviceId: String) {
        let pairs: [(String, String)] = [
            ("access_token", accessToken),
            ("refresh_token", refreshToken),
            ("workspace_id", workspaceId),
            ("device_id", deviceId),
        ]
        Self.ioLock.withLock {
            Self.cacheLock.withLock { store in
                var entry = store[service] ?? CacheEntry()
                entry.generation &+= 1
                store[service] = entry
            }
            var succeededValues: [String: String] = [:]
            var failedKeys: Set<String> = []
            for (key, value) in pairs {
                if write(account: key, value: value) {
                    succeededValues[key] = value
                } else {
                    failedKeys.insert(key)
                }
            }
            let savedValues = succeededValues
            let failed = failedKeys
            Self.cacheLock.withLock { store in
                var entry = store[service] ?? CacheEntry()
                entry.generation &+= 1
                for (key, value) in savedValues {
                    entry.loadedKeys.insert(key)
                    entry.values[key] = value
                }
                for key in failed {
                    entry.loadedKeys.remove(key)
                    entry.values.removeValue(forKey: key)
                }
                store[service] = entry
            }
        }
    }

    public func clear() {
        Self.ioLock.withLock {
            Self.cacheLock.withLock { store in
                var entry = store[service] ?? CacheEntry()
                entry.generation &+= 1
                entry.loadedKeys.removeAll()
                entry.values.removeAll()
                store[service] = entry
            }
            var clearedKeys: Set<String> = []
            for key in Self.allKeys {
                let status = backend.delete(service: service, account: key)
                if status == errSecSuccess || status == errSecItemNotFound {
                    clearedKeys.insert(key)
                }
            }
            let cleared = clearedKeys
            Self.cacheLock.withLock { store in
                var entry = store[service] ?? CacheEntry()
                entry.generation &+= 1
                entry.loadedKeys = cleared
                entry.values.removeAll()
                store[service] = entry
            }
        }
    }

    private func write(account: String, value: String) -> Bool {
        guard let data = value.data(using: .utf8) else { return false }
        let updateStatus = backend.update(service: service, account: account, data: data)
        if updateStatus == errSecSuccess {
            return true
        }
        guard updateStatus == errSecItemNotFound else {
            return false
        }
        return backend.add(service: service, account: account, data: data) == errSecSuccess
    }

    private func read(account: String) -> String? {
        let fastHit = Self.cacheLock.withLock { store -> (hit: Bool, value: String?) in
            guard let entry = store[service], entry.loadedKeys.contains(account) else {
                return (false, nil)
            }
            return (true, entry.values[account])
        }
        if fastHit.hit {
            return fastHit.value
        }
        return Self.ioLock.withLock {
            let secondCheck = Self.cacheLock.withLock { store -> (hit: Bool, value: String?, gen: UInt64) in
                let entry = store[service] ?? CacheEntry()
                if entry.loadedKeys.contains(account) {
                    return (true, entry.values[account], entry.generation)
                }
                return (false, nil, entry.generation)
            }
            if secondCheck.hit {
                return secondCheck.value
            }
            let (status, diskValue) = readFromKeychain(account: account)
            if status == errSecSuccess || status == errSecItemNotFound {
                Self.cacheLock.withLock { store in
                    var entry = store[service] ?? CacheEntry()
                    if entry.generation == secondCheck.gen {
                        entry.loadedKeys.insert(account)
                        entry.values[account] = diskValue
                        store[service] = entry
                    }
                }
            }
            return diskValue
        }
    }

    private func readFromKeychain(account: String) -> (OSStatus, String?) {
        let (status, data) = backend.copyMatching(service: service, account: account)
        guard status == errSecSuccess, let data else {
            return (status, nil)
        }
        return (errSecSuccess, String(data: data, encoding: .utf8))
    }
}
#endif

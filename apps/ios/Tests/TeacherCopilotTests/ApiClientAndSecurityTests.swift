import Foundation
import XCTest
@testable import TeacherCopilotCore

final class ApiClientAndSecurityTests: XCTestCase {
    func testFailsClosedWhenWorkspaceIdIsMissing() {
        let store = TCInMemorySessionStore()
        store.saveSession(accessToken: "jwt-ios", refreshToken: "ref-ios", workspaceId: "", deviceId: "dev-ios-1")
        let client = TCApiClient(baseURL: "https://api.example.com/api/v1", sessionStore: store)

        XCTAssertThrowsError(try client.buildAuthorizedRequest(path: "/classes", requireWorkspace: true)) { err in
            XCTAssertEqual(err as? TCApiClientError, .missingWorkspaceId)
        }
    }

    func testSyncRequestIncludesBearerWorkspaceDeviceAndProtocolVersion() throws {
        let store = TCInMemorySessionStore()
        store.saveSession(accessToken: "jwt-ios", refreshToken: "ref-ios", workspaceId: "ws-01", deviceId: "dev-ios-1")
        let client = TCApiClient(baseURL: "https://api.example.com/api/v1", sessionStore: store)

        let req = try client.buildAuthorizedRequest(path: "/sync/push", method: "POST", isSyncRequest: true)
        XCTAssertEqual(req.url?.absoluteString, "https://api.example.com/api/v1/sync/push")
        XCTAssertEqual(req.value(forHTTPHeaderField: "Authorization"), "Bearer jwt-ios")
        XCTAssertEqual(req.value(forHTTPHeaderField: "X-Workspace-Id"), "ws-01")
        XCTAssertEqual(req.value(forHTTPHeaderField: "X-Device-Id"), "dev-ios-1")
        XCTAssertEqual(req.value(forHTTPHeaderField: "X-Sync-Protocol-Version"), "1.0")

        store.clear()
        XCTAssertNil(store.getAccessToken())
    }

    func testSseLineParserHandlesEventErrorInlineErrorAndBlankLineReset() {
        var parser = TCSseLineParser()

        XCTAssertEqual(parser.processLine("event: delta"), .ignore)
        XCTAssertEqual(parser.currentEvent, "delta")
        XCTAssertEqual(parser.processLine("data: {\"text\":\"你好\"}"), .delta("你好"))
        XCTAssertEqual(parser.processLine(""), .ignore)
        XCTAssertEqual(parser.currentEvent, "")

        // Server upstream failure uses `event: error` with `message` (no `error` field)
        XCTAssertEqual(parser.processLine("event: error"), .ignore)
        XCTAssertEqual(
            parser.processLine("data: {\"code\":\"AI_UPSTREAM_TIMEOUT\",\"message\":\"模型调用失败：timeout\"}"),
            .error("模型调用失败：timeout")
        )
        XCTAssertEqual(parser.currentEvent, "")

        // Inline `error` payload without `event: error` header still surfaces error
        XCTAssertEqual(
            parser.processLine("data: {\"error\":\"rate limit exceeded\"}"),
            .error("rate limit exceeded")
        )

        // Non-JSON payload under `event: error` still surfaces raw message
        XCTAssertEqual(parser.processLine("event: error"), .ignore)
        XCTAssertEqual(parser.processLine("data: upstream 502"), .error("upstream 502"))

        // `event: done` terminates stream cleanly and surfaces repetition_halted flag
        XCTAssertEqual(parser.processLine("event: done"), .ignore)
        XCTAssertEqual(parser.processLine("data: {\"conversation_id\":\"c1\"}"), .done(repetitionHalted: false))

        XCTAssertEqual(parser.processLine("event: done"), .ignore)
        XCTAssertEqual(
            parser.processLine("data: {\"conversation_id\":\"c1\",\"repetition_halted\":true}"),
            .done(repetitionHalted: true)
        )

        XCTAssertEqual(parser.processLine("data: [DONE]"), .done(repetitionHalted: false))
    }

    func testAuthRefreshCoordinatorGuardsEpochOnLeaderFollowerAndKeychainFastPath() async throws {
        actor AsyncGate {
            private var opened = false
            private var waiters: [CheckedContinuation<Void, Never>] = []

            func wait() async {
                if opened { return }
                await withCheckedContinuation { cont in
                    if opened {
                        cont.resume()
                    } else {
                        waiters.append(cont)
                    }
                }
            }

            func open() {
                opened = true
                let list = waiters
                waiters.removeAll()
                for cont in list {
                    cont.resume()
                }
            }
        }

        final class AtomicState: @unchecked Sendable {
            private let lock = NSLock()
            var epoch: UInt64 = 1
            var epochChecks = 0
            var refreshCalls = 0
            var savedSnapshots: [TCRefreshSessionSnapshot] = []
            var stored: TCRefreshSessionSnapshot

            init(stored: TCRefreshSessionSnapshot) {
                self.stored = stored
            }

            func getEpoch() -> UInt64 { lock.withLock { epochChecks += 1; return epoch } }
            func getEpochChecks() -> Int { lock.withLock { epochChecks } }
            func setEpoch(_ next: UInt64) { lock.withLock { epoch = next } }
            func getStored() -> TCRefreshSessionSnapshot { lock.withLock { stored } }
            func setStored(_ next: TCRefreshSessionSnapshot) { lock.withLock { stored = next } }
            func recordRefreshCall() -> Int { lock.withLock { refreshCalls += 1; return refreshCalls } }
            func save(_ snap: TCRefreshSessionSnapshot) { lock.withLock { savedSnapshots.append(snap); stored = snap } }
            func getSavedCount() -> Int { lock.withLock { savedSnapshots.count } }
        }

        func waitUntilEpochChecks(_ state: AtomicState, atLeast target: Int) async {
            for _ in 0..<200 {
                if state.getEpochChecks() >= target {
                    await Task.yield()
                    return
                }
                try? await Task.sleep(nanoseconds: 2_000_000)
            }
        }

        let userASession = TCRefreshSessionSnapshot(
            accessToken: "tok-a-old",
            refreshToken: "ref-a",
            workspaceId: "ws-a",
            deviceId: "dev-a"
        )
        let userBSession = TCRefreshSessionSnapshot(
            accessToken: "tok-b-new",
            refreshToken: "ref-b",
            workspaceId: "ws-b",
            deviceId: "dev-b"
        )

        // 1. Stale epoch must NOT read/return new user's Keychain token or workspaceId
        let state1 = AtomicState(stored: userBSession)
        state1.setEpoch(2)
        let coord1 = TCAuthRefreshCoordinator()
        do {
            _ = try await coord1.refresh(
                reqEpoch: 1,
                currentEpoch: { state1.getEpoch() },
                failedAccessToken: "tok-a-old",
                readCurrentSession: { state1.getStored() },
                saveRefreshedSession: { state1.save($0) },
                performRefresh: { _ in
                    _ = state1.recordRefreshCall()
                    return userASession
                },
                fallbackSession: userASession
            )
            XCTFail("Expected stale epoch refresh to throw CancellationError")
        } catch is CancellationError {
            XCTAssertEqual(state1.refreshCalls, 0)
            XCTAssertEqual(state1.getSavedCount(), 0)
        }

        // 2. Both leader and follower reject stale refresh when logout bumps epoch mid-flight
        let state2 = AtomicState(stored: userASession)
        let coord2 = TCAuthRefreshCoordinator()
        let started2 = AsyncGate()
        let release2 = AsyncGate()
        let leaderTask = Task {
            try await coord2.refresh(
                reqEpoch: 1,
                currentEpoch: { state2.getEpoch() },
                failedAccessToken: "tok-a-old",
                readCurrentSession: { state2.getStored() },
                saveRefreshedSession: { state2.save($0) },
                performRefresh: { _ in
                    _ = state2.recordRefreshCall()
                    await started2.open()
                    await release2.wait()
                    return TCRefreshSessionSnapshot(
                        accessToken: "tok-a-refreshed",
                        refreshToken: "ref-a-2",
                        workspaceId: "ws-a",
                        deviceId: "dev-a"
                    )
                },
                fallbackSession: userASession
            )
        }
        await started2.wait()
        let checksBeforeFollower2 = state2.getEpochChecks()
        let followerTask = Task {
            try await coord2.refresh(
                reqEpoch: 1,
                currentEpoch: { state2.getEpoch() },
                failedAccessToken: "tok-a-old",
                readCurrentSession: { state2.getStored() },
                saveRefreshedSession: { state2.save($0) },
                performRefresh: { _ in
                    _ = state2.recordRefreshCall()
                    return userASession
                },
                fallbackSession: userASession
            )
        }
        await waitUntilEpochChecks(state2, atLeast: checksBeforeFollower2 + 1)
        // Simulate logout + User B login while leader & follower are deterministically paused mid-flight
        state2.setEpoch(2)
        state2.setStored(userBSession)
        await release2.open()

        do {
            _ = try await leaderTask.value
            XCTFail("Leader should throw CancellationError after epoch bump")
        } catch is CancellationError {}

        do {
            _ = try await followerTask.value
            XCTFail("Follower should throw CancellationError after epoch bump")
        } catch is CancellationError {}

        XCTAssertEqual(state2.refreshCalls, 1)
        XCTAssertEqual(state2.getSavedCount(), 0)
        XCTAssertEqual(state2.getStored().workspaceId, "ws-b")

        // 3. Follower also suppresses stale URLError(.userAuthenticationRequired) after epoch bump
        let state3 = AtomicState(stored: userASession)
        let coord3 = TCAuthRefreshCoordinator()
        let started3 = AsyncGate()
        let release3 = AsyncGate()
        let failingLeader = Task {
            try await coord3.refresh(
                reqEpoch: 1,
                currentEpoch: { state3.getEpoch() },
                failedAccessToken: "tok-a-old",
                readCurrentSession: { state3.getStored() },
                saveRefreshedSession: { state3.save($0) },
                performRefresh: { _ in
                    await started3.open()
                    await release3.wait()
                    throw URLError(.userAuthenticationRequired)
                },
                fallbackSession: userASession
            )
        }
        await started3.wait()
        let checksBeforeFollower3 = state3.getEpochChecks()
        let failingFollower = Task {
            try await coord3.refresh(
                reqEpoch: 1,
                currentEpoch: { state3.getEpoch() },
                failedAccessToken: "tok-a-old",
                readCurrentSession: { state3.getStored() },
                saveRefreshedSession: { state3.save($0) },
                performRefresh: { _ in userASession },
                fallbackSession: userASession
            )
        }
        await waitUntilEpochChecks(state3, atLeast: checksBeforeFollower3 + 1)
        state3.setEpoch(2)
        await release3.open()

        do {
            _ = try await failingLeader.value
            XCTFail("Expected CancellationError")
        } catch is CancellationError {}

        do {
            _ = try await failingFollower.value
            XCTFail("Expected CancellationError instead of stale userAuthenticationRequired")
        } catch is CancellationError {}

        // 4. Same-epoch leader + follower coalesce single-flight and persist refreshed session
        let state4 = AtomicState(stored: userASession)
        let coord4 = TCAuthRefreshCoordinator()
        let started4 = AsyncGate()
        let release4 = AsyncGate()
        let okLeader = Task {
            try await coord4.refresh(
                reqEpoch: 1,
                currentEpoch: { state4.getEpoch() },
                failedAccessToken: "tok-a-old",
                readCurrentSession: { state4.getStored() },
                saveRefreshedSession: { state4.save($0) },
                performRefresh: { _ in
                    _ = state4.recordRefreshCall()
                    await started4.open()
                    await release4.wait()
                    return TCRefreshSessionSnapshot(
                        accessToken: "tok-a-fresh",
                        refreshToken: "ref-a-fresh",
                        workspaceId: "ws-a",
                        deviceId: "dev-a"
                    )
                },
                fallbackSession: userASession
            )
        }
        await started4.wait()
        let checksBeforeFollower4 = state4.getEpochChecks()
        let okFollower = Task {
            try await coord4.refresh(
                reqEpoch: 1,
                currentEpoch: { state4.getEpoch() },
                failedAccessToken: "tok-a-old",
                readCurrentSession: { state4.getStored() },
                saveRefreshedSession: { state4.save($0) },
                performRefresh: { _ in
                    _ = state4.recordRefreshCall()
                    return userASession
                },
                fallbackSession: userASession
            )
        }
        await waitUntilEpochChecks(state4, atLeast: checksBeforeFollower4 + 1)
        await release4.open()
        let resLeader = try await okLeader.value
        let resFollower = try await okFollower.value
        XCTAssertEqual(resLeader.accessToken, "tok-a-fresh")
        XCTAssertEqual(resFollower.accessToken, "tok-a-fresh")
        XCTAssertEqual(state4.refreshCalls, 1)
        XCTAssertEqual(state4.getSavedCount(), 1)
    }

    /// IOS-P0-01: When a leader caller cancels mid-flight while the auth epoch is still valid,
    /// the server-rotated refresh/access token MUST still be persisted via saveRefreshedSession,
    /// and a concurrent follower must receive the rotated session cleanly.
    func testCancelledLeaderStillPersistsRotatedRefreshSession() async throws {
        final class AtomicState: @unchecked Sendable {
            private let lock = NSLock()
            var epoch: UInt64 = 1
            var refreshCalls = 0
            var savedSnapshots: [TCRefreshSessionSnapshot] = []
            var stored: TCRefreshSessionSnapshot

            init(stored: TCRefreshSessionSnapshot) {
                self.stored = stored
            }

            func getEpoch() -> UInt64 { lock.withLock { epoch } }
            func getStored() -> TCRefreshSessionSnapshot { lock.withLock { stored } }
            func recordRefreshCall() -> Int { lock.withLock { refreshCalls += 1; return refreshCalls } }
            func save(_ snap: TCRefreshSessionSnapshot) { lock.withLock { savedSnapshots.append(snap); stored = snap } }
            func getSavedCount() -> Int { lock.withLock { savedSnapshots.count } }
        }

        let initialSession = TCRefreshSessionSnapshot(
            accessToken: "tok-old",
            refreshToken: "ref-old",
            workspaceId: "ws-1",
            deviceId: "dev-1"
        )
        let rotatedSession = TCRefreshSessionSnapshot(
            accessToken: "tok-rotated",
            refreshToken: "ref-rotated",
            workspaceId: "ws-1",
            deviceId: "dev-1"
        )
        let state = AtomicState(stored: initialSession)
        let coordinator = TCAuthRefreshCoordinator()

        let leaderTask = Task {
            try await coordinator.refresh(
                reqEpoch: 1,
                currentEpoch: { state.getEpoch() },
                failedAccessToken: "tok-old",
                readCurrentSession: { state.getStored() },
                saveRefreshedSession: { state.save($0) },
                performRefresh: { _ in
                    _ = state.recordRefreshCall()
                    try await Task.sleep(nanoseconds: 80_000_000)
                    return rotatedSession
                },
                fallbackSession: initialSession
            )
        }

        try await Task.sleep(nanoseconds: 15_000_000)

        let followerTask = Task {
            try await coordinator.refresh(
                reqEpoch: 1,
                currentEpoch: { state.getEpoch() },
                failedAccessToken: "tok-old",
                readCurrentSession: { state.getStored() },
                saveRefreshedSession: { state.save($0) },
                performRefresh: { _ in
                    _ = state.recordRefreshCall()
                    return initialSession
                },
                fallbackSession: initialSession
            )
        }

        try await Task.sleep(nanoseconds: 15_000_000)
        // Simulate the leader's SwiftUI view disappearing and cancelling its caller Task
        leaderTask.cancel()

        do {
            _ = try await leaderTask.value
            XCTFail("Cancelled leader caller should receive CancellationError")
        } catch is CancellationError {}

        let followerResult = try await followerTask.value
        XCTAssertEqual(followerResult, rotatedSession)
        XCTAssertEqual(state.refreshCalls, 1)
        XCTAssertEqual(state.getSavedCount(), 1)
        XCTAssertEqual(state.getStored(), rotatedSession)
    }

    /// IOS-P2-05: Concurrent reads/writes/clears on TCInMemorySessionStore must be thread-safe.
    func testInMemorySessionStoreConcurrentAccess() async {
        let store = TCInMemorySessionStore()
        await withTaskGroup(of: Void.self) { group in
            for i in 0..<40 {
                group.addTask {
                    store.saveSession(
                        accessToken: "acc-\(i)",
                        refreshToken: "ref-\(i)",
                        workspaceId: "ws-\(i % 3)",
                        deviceId: "dev-\(i)"
                    )
                    _ = store.getAccessToken()
                    _ = store.getRefreshToken()
                    _ = store.getWorkspaceId()
                    _ = store.getDeviceId()
                    if i % 7 == 0 {
                        store.clear()
                    }
                }
            }
        }
        store.saveSession(accessToken: "final-acc", refreshToken: "final-ref", workspaceId: "final-ws", deviceId: "final-dev")
        XCTAssertEqual(store.getAccessToken(), "final-acc")
        XCTAssertEqual(store.getWorkspaceId(), "final-ws")
    }

    /// P1-1: TCKeychainSessionStore prefers SecItemUpdate, falls back to SecItemAdd only on errSecItemNotFound,
    /// does not populate fake cache entries on write failure, and serializes cache-miss reads with ioLock.
    func testKeychainSessionStoreConcurrentReadWriteClearAndFailureIsolation() async {
        #if canImport(Security)
        final class MockKeychainBackend: TCKeychainStorageBackend, @unchecked Sendable {
            private let lock = NSLock()
            private var storage: [String: Data] = [:]
            var updateCalls = 0
            var addCalls = 0
            var copyCalls = 0
            var failAccount: String? = nil
            var artificialWriteDelayNs: UInt64 = 0

            func key(_ service: String, _ account: String) -> String { "\(service)::\(account)" }

            func copyMatching(service: String, account: String) -> (status: OSStatus, data: Data?) {
                lock.withLock {
                    copyCalls += 1
                    if let d = storage[key(service, account)] {
                        return (errSecSuccess, d)
                    }
                    return (errSecItemNotFound, nil)
                }
            }

            func update(service: String, account: String, data: Data) -> OSStatus {
                let delay = lock.withLock { () -> UInt64 in
                    updateCalls += 1
                    return artificialWriteDelayNs
                }
                if delay > 0 {
                    Thread.sleep(forTimeInterval: Double(delay) / 1_000_000_000.0)
                }
                return lock.withLock {
                    if failAccount == account {
                        return errSecInteractionNotAllowed
                    }
                    let k = key(service, account)
                    guard storage[k] != nil else { return errSecItemNotFound }
                    storage[k] = data
                    return errSecSuccess
                }
            }

            func add(service: String, account: String, data: Data) -> OSStatus {
                return lock.withLock {
                    addCalls += 1
                    if failAccount == account {
                        return errSecInteractionNotAllowed
                    }
                    let k = key(service, account)
                    if storage[k] != nil {
                        return errSecDuplicateItem
                    }
                    storage[k] = data
                    return errSecSuccess
                }
            }

            func delete(service: String, account: String) -> OSStatus {
                return lock.withLock {
                    let k = key(service, account)
                    if storage.removeValue(forKey: k) != nil {
                        return errSecSuccess
                    }
                    return errSecItemNotFound
                }
            }

            func setFailAccount(_ account: String?) {
                lock.withLock { failAccount = account }
            }

            func setDelay(_ ns: UInt64) {
                lock.withLock { artificialWriteDelayNs = ns }
            }

            func counts() -> (updates: Int, adds: Int, copies: Int) {
                lock.withLock { (updateCalls, addCalls, copyCalls) }
            }
        }

        let service = "test.kc.\(UUID().uuidString)"
        let backend = MockKeychainBackend()
        let store = TCKeychainSessionStore(service: service, backend: backend)

        // 1. Initial save attempts update (errSecItemNotFound) then add
        store.saveSession(accessToken: "acc-1", refreshToken: "ref-1", workspaceId: "ws-1", deviceId: "dev-1")
        XCTAssertEqual(store.getAccessToken(), "acc-1")
        XCTAssertEqual(store.getWorkspaceId(), "ws-1")
        let firstCounts = backend.counts()
        XCTAssertEqual(firstCounts.updates, 4)
        XCTAssertEqual(firstCounts.adds, 4)
        XCTAssertEqual(firstCounts.copies, 0) // served from warm cache

        // 2. Subsequent save succeeds via SecItemUpdate without SecItemAdd
        store.saveSession(accessToken: "acc-2", refreshToken: "ref-2", workspaceId: "ws-2", deviceId: "dev-2")
        let secondCounts = backend.counts()
        XCTAssertEqual(secondCounts.updates, 8)
        XCTAssertEqual(secondCounts.adds, 4)
        XCTAssertEqual(store.getAccessToken(), "acc-2")

        // 3. Write failure must NOT populate fake memory cache
        backend.setFailAccount("access_token")
        store.saveSession(accessToken: "acc-fake", refreshToken: "ref-3", workspaceId: "ws-3", deviceId: "dev-3")
        XCTAssertEqual(store.getAccessToken(), "acc-2") // reads true persisted value, NOT fake acc-fake
        XCTAssertEqual(store.getRefreshToken(), "ref-3")
        backend.setFailAccount(nil)

        // 4. Concurrent reads + writes + clears stay linearizable and never return nil during updates
        backend.setDelay(2_000_000) // 2ms per write to widen overlap window
        store.saveSession(accessToken: "seed-acc", refreshToken: "seed-ref", workspaceId: "seed-ws", deviceId: "seed-dev")
        await withTaskGroup(of: Void.self) { group in
            for i in 0..<24 {
                group.addTask {
                    store.saveSession(
                        accessToken: "conc-acc-\(i)",
                        refreshToken: "conc-ref-\(i)",
                        workspaceId: "conc-ws-\(i % 4)",
                        deviceId: "conc-dev-\(i)"
                    )
                }
                group.addTask {
                    let freshStore = TCKeychainSessionStore(service: service, backend: backend)
                    let token = freshStore.getAccessToken()
                    XCTAssertNotNil(token, "Concurrent read during SecItemUpdate must never observe nil")
                }
            }
        }
        backend.setDelay(0)

        // 5. Clear removes Keychain items and invalidates cache
        store.clear()
        XCTAssertNil(store.getAccessToken())
        XCTAssertNil(store.getRefreshToken())
        XCTAssertNil(store.getWorkspaceId())
        XCTAssertNil(store.getDeviceId())
        #endif
    }

    /// P1-2 & P2-1: reset(ifEpochMatches:) ignores stale logout resets after a new login,
    /// and every coalesced follower observes the persisted Keychain session immediately upon wakeup.
    func testRefreshCoordinatorEpochGuardedResetAndFollowerPersistedBeforeWakeup() async throws {
        final class AtomicState: @unchecked Sendable {
            private let lock = NSLock()
            var epoch: UInt64 = 10
            var savedCount = 0
            var stored: TCRefreshSessionSnapshot

            init(stored: TCRefreshSessionSnapshot) {
                self.stored = stored
            }

            func getEpoch() -> UInt64 { lock.withLock { epoch } }
            func setEpoch(_ next: UInt64) { lock.withLock { epoch = next } }
            func getStored() -> TCRefreshSessionSnapshot { lock.withLock { stored } }
            func getSavedCount() -> Int { lock.withLock { savedCount } }
            func save(_ snap: TCRefreshSessionSnapshot) {
                lock.withLock {
                    savedCount += 1
                    stored = snap
                }
            }
        }

        let oldSnap = TCRefreshSessionSnapshot(
            accessToken: "tok-old",
            refreshToken: "ref-old",
            workspaceId: "ws-1",
            deviceId: "dev-1"
        )
        let freshSnap = TCRefreshSessionSnapshot(
            accessToken: "tok-fresh",
            refreshToken: "ref-fresh",
            workspaceId: "ws-1",
            deviceId: "dev-1"
        )
        let state = AtomicState(stored: oldSnap)
        let coord = TCAuthRefreshCoordinator()

        let leader = Task {
            try await coord.refresh(
                reqEpoch: 10,
                currentEpoch: { state.getEpoch() },
                failedAccessToken: "tok-old",
                readCurrentSession: { state.getStored() },
                saveRefreshedSession: { snap in
                    // Slow persistence to expose any follower waking before save finishes
                    Thread.sleep(forTimeInterval: 0.02)
                    state.save(snap)
                },
                performRefresh: { _ in
                    try await Task.sleep(nanoseconds: 50_000_000)
                    return freshSnap
                },
                fallbackSession: oldSnap
            )
        }

        try await Task.sleep(nanoseconds: 15_000_000)

        // Delayed reset from an older logout epoch (9 != 10) must NOT cancel epoch 10's refresh
        await coord.reset(ifEpochMatches: 9, currentEpoch: { state.getEpoch() })

        // Launch multiple followers and assert persistence is ALREADY complete the instant each wakes up
        let followers = (0..<5).map { _ in
            Task {
                let res = try await coord.refresh(
                    reqEpoch: 10,
                    currentEpoch: { state.getEpoch() },
                    failedAccessToken: "tok-old",
                    readCurrentSession: { state.getStored() },
                    saveRefreshedSession: { state.save($0) },
                    performRefresh: { _ in oldSnap },
                    fallbackSession: oldSnap
                )
                XCTAssertEqual(state.getSavedCount(), 1, "Keychain persistence must finish before any follower returns")
                XCTAssertEqual(state.getStored(), freshSnap)
                return res
            }
        }

        let leaderRes = try await leader.value
        XCTAssertEqual(leaderRes, freshSnap)
        for f in followers {
            let fRes = try await f.value
            XCTAssertEqual(fRes, freshSnap)
        }
        XCTAssertEqual(state.getSavedCount(), 1)

        // Matching-epoch reset (11 == 11) DOES cancel an in-flight stale refresh
        let state2 = AtomicState(stored: oldSnap)
        let coord2 = TCAuthRefreshCoordinator()
        let inFlight = Task {
            try await coord2.refresh(
                reqEpoch: 10,
                currentEpoch: { state2.getEpoch() },
                failedAccessToken: "tok-old",
                readCurrentSession: { state2.getStored() },
                saveRefreshedSession: { state2.save($0) },
                performRefresh: { _ in
                    try await Task.sleep(nanoseconds: 200_000_000)
                    return freshSnap
                },
                fallbackSession: oldSnap
            )
        }
        try await Task.sleep(nanoseconds: 20_000_000)
        state2.setEpoch(11)
        await coord2.reset(ifEpochMatches: 11, currentEpoch: { state2.getEpoch() })
        do {
            _ = try await inFlight.value
            XCTFail("Expected matching-epoch reset to cancel in-flight refresh")
        } catch is CancellationError {}
        XCTAssertEqual(state2.getSavedCount(), 0)
    }
}

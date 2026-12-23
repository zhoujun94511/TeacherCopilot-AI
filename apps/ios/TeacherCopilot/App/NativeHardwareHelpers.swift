#if canImport(SwiftUI)
import AVFoundation
import BackgroundTasks
import os
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

#if canImport(UIKit)
/// Native camera capture sheet wrapping UIImagePickerController for direct exam paper photography.
/// Compresses captured images strictly `< 2MB` via `TCImageCompressor` while preserving aspect ratio.
struct CameraCaptureSheet: UIViewControllerRepresentable {
    private let onCompressedCaptured: (TCImageCompressor.CompressedImageResult, UIImage) -> Void
    @Environment(\.dismiss) private var dismiss

    init(onImageCaptured: @escaping (Data) -> Void) {
        self.onCompressedCaptured = { result, _ in
            onImageCaptured(result.data)
        }
    }

    init(onCompressedCaptured: @escaping (TCImageCompressor.CompressedImageResult, UIImage) -> Void) {
        self.onCompressedCaptured = onCompressedCaptured
    }

    final class Coordinator: NSObject, UINavigationControllerDelegate, UIImagePickerControllerDelegate {
        let parent: CameraCaptureSheet

        init(parent: CameraCaptureSheet) {
            self.parent = parent
        }

        func imagePickerController(
            _ picker: UIImagePickerController,
            didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]
        ) {
            let captured = info[.originalImage] as? UIImage
            let callback = parent.onCompressedCaptured
            parent.dismiss()
            guard let image = captured else { return }
            Task { @MainActor in
                if let compressed = await TCImageCompressor.compressImageUnder2MBAsync(image) {
                    callback(compressed.result, compressed.preview)
                }
            }
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            parent.dismiss()
        }
    }

    func makeCoordinator() -> Coordinator {
        Coordinator(parent: self)
    }

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        let cameraAuthorized = AVCaptureDevice.authorizationStatus(for: .video) == .authorized
        picker.sourceType = (UIImagePickerController.isSourceTypeAvailable(.camera) && cameraAuthorized)
            ? .camera
            : .photoLibrary
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ uiViewController: UIImagePickerController, context: Context) {}
}
#endif

/// On-device / Apple Speech Framework dictation controller for teacher voice input.
@MainActor
final class SpeechDictationController: ObservableObject {
    static let maxDurationSeconds: Int = 60

    @Published var isRecording: Bool = false
    @Published var recordingSeconds: Int = 0
    @Published var statusNote: String? = nil
    @Published var micPermissionDenied: Bool = false

    private var recorder: AVAudioRecorder?
    private var audioFileURL: URL?
    private var pendingAudioCallback: (@MainActor (Data, String) -> Void)?
    private var timerTask: Task<Void, Never>?
    private var finishReadTask: Task<Void, Never>?
    private var isStartingRecording: Bool = false
    private var startCancelled: Bool = false

    private func startCountdownTimer() {
        timerTask?.cancel()
        recordingSeconds = 0
        timerTask = Task { @MainActor [weak self] in
            while let self, self.isRecording, !Task.isCancelled {
                try? await Task.sleep(for: .seconds(1))
                guard !Task.isCancelled, self.isRecording else { break }
                self.recordingSeconds += 1
                if self.recordingSeconds >= Self.maxDurationSeconds {
                    self.statusNote = L10n("hw.voice.max_duration")
                    self.stopRecording()
                    break
                }
            }
        }
    }

    func toggleRecording(
        onAudioReady: (@MainActor (Data, String) -> Void)? = nil
    ) {
        if isRecording {
            stopRecording()
            return
        }
        guard !isStartingRecording else { return }
        isStartingRecording = true
        startCancelled = false
        statusNote = nil
        pendingAudioCallback = onAudioReady

        Task { @MainActor [weak self] in
            guard let self else { return }
            defer { self.isStartingRecording = false }
            #if os(iOS)
            let micGranted = await AVAudioApplication.requestRecordPermission()
            guard !self.startCancelled else { return }
            guard micGranted else {
                self.micPermissionDenied = true
                self.statusNote = L10n("hw.mic.permission_denied")
                return
            }
            self.micPermissionDenied = false
            #endif
            guard !self.startCancelled else { return }
            self.beginAudioRecorder()
        }
    }

    /// Uses AVAudioRecorder (16kHz 16-bit mono Linear PCM WAV) -> unified backend faster-whisper ASR.
    /// Avoids AVAudioEngine.installTap CoreAudio-thread Swift 6 executor traps and AAC 16kHz encoder failures on iPhone hardware.
    private func beginAudioRecorder() {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("ios_voice_\(Int(Date().timeIntervalSince1970))_\(UUID().uuidString.prefix(6)).wav")
        do {
            #if os(iOS)
            let audioSession = AVAudioSession.sharedInstance()
            try audioSession.setCategory(.playAndRecord, mode: .measurement, options: [.defaultToSpeaker, .allowBluetooth])
            try audioSession.setActive(true, options: .notifyOthersOnDeactivation)
            #endif
            let settings: [String: Any] = [
                AVFormatIDKey: Int(kAudioFormatLinearPCM),
                AVSampleRateKey: 16000.0,
                AVNumberOfChannelsKey: 1,
                AVLinearPCMBitDepthKey: 16,
                AVLinearPCMIsFloatKey: false,
                AVLinearPCMIsBigEndianKey: false,
            ]
            let rec = try AVAudioRecorder(url: url, settings: settings)
            rec.isMeteringEnabled = true
            guard rec.prepareToRecord(), rec.record() else {
                try? FileManager.default.removeItem(at: url)
                #if os(iOS)
                try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
                #endif
                statusNote = L10n("hw.mic.unavailable", L10n("hw.mic.prepare_failed"))
                isRecording = false
                return
            }
            recorder = rec
            audioFileURL = url
            isRecording = true
            startCountdownTimer()
        } catch {
            try? FileManager.default.removeItem(at: url)
            #if os(iOS)
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
            #endif
            statusNote = L10n("hw.mic.unavailable", TCUserFacingError.message(for: error))
            isRecording = false
        }
    }

    func cancelRecording() {
        startCancelled = true
        timerTask?.cancel()
        timerTask = nil
        finishReadTask?.cancel()
        finishReadTask = nil
        pendingAudioCallback = nil
        if let rec = recorder {
            rec.stop()
            recorder = nil
        }
        if let url = audioFileURL {
            audioFileURL = nil
            try? FileManager.default.removeItem(at: url)
        }
        isRecording = false
        recordingSeconds = 0
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        #endif
    }

    func stopRecording(emitFinish: Bool = true) {
        timerTask?.cancel()
        timerTask = nil
        finishReadTask?.cancel()
        finishReadTask = nil
        let callback = emitFinish ? pendingAudioCallback : nil
        pendingAudioCallback = nil

        if let rec = recorder {
            rec.stop()
            recorder = nil
        }
        let url = audioFileURL
        audioFileURL = nil
        isRecording = false
        recordingSeconds = 0

        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        #endif

        if let url, let callback {
            finishReadTask = Task.detached(priority: .userInitiated) { [weak self] in
                try? await Task.sleep(for: .milliseconds(100))
                if Task.isCancelled {
                    try? FileManager.default.removeItem(at: url)
                    return
                }
                let data = try? Data(contentsOf: url)
                try? FileManager.default.removeItem(at: url)
                guard !Task.isCancelled else { return }
                if let data, data.count > 44 {
                    await MainActor.run {
                        callback(data, url.lastPathComponent)
                    }
                } else {
                    await MainActor.run { [weak self] in
                        self?.statusNote = L10n("ai.voice.no_speech")
                    }
                }
            }
        } else if let url {
            try? FileManager.default.removeItem(at: url)
        }
    }
}

/// System-managed BGTaskScheduler background refresh handler for flushing pending SwiftData Outbox ops.
@MainActor
enum SharedOutboxSyncCoordinator {
    static var isSyncing = false {
        didSet {
            if !isSyncing {
                let waiters = idleWaiters
                idleWaiters.removeAll()
                for cont in waiters {
                    cont.resume()
                }
            }
        }
    }

    private static var idleWaiters: [CheckedContinuation<Void, Never>] = []

    static func waitUntilIdle() async {
        guard isSyncing else { return }
        await withCheckedContinuation { cont in
            if !isSyncing {
                cont.resume()
            } else {
                idleWaiters.append(cont)
            }
        }
    }
}

enum BackgroundOutboxSyncScheduler {
    static let taskIdentifier = "com.teachercopilot.sync.refresh"
    static let backgroundSyncCompletedNotification = Notification.Name("tc.ios.backgroundSyncCompleted")

    static func register(modelContainer: ModelContainer) {
        #if os(iOS)
        BGTaskScheduler.shared.register(forTaskWithIdentifier: taskIdentifier, using: nil) { task in
            guard let refreshTask = task as? BGAppRefreshTask else {
                task.setTaskCompleted(success: false)
                return
            }
            scheduleNextRefresh()
            nonisolated(unsafe) let bgTask = refreshTask
            let completedLock = OSAllocatedUnfairLock<Bool>(initialState: false)
            let completeOnce: @Sendable (Bool) -> Void = { success in
                let shouldComplete = completedLock.withLock { done -> Bool in
                    if done { return false }
                    done = true
                    return true
                }
                if shouldComplete {
                    bgTask.setTaskCompleted(success: success)
                }
            }
            let syncWork = Task { @MainActor in
                let success = await flushPendingOutbox(modelContainer: modelContainer)
                completeOnce(success)
            }
            refreshTask.expirationHandler = {
                syncWork.cancel()
                completeOnce(false)
            }
        }
        #endif
    }

    static func scheduleNextRefresh() {
        #if os(iOS)
        let request = BGAppRefreshTaskRequest(identifier: taskIdentifier)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
        try? BGTaskScheduler.shared.submit(request)
        #endif
    }

    static func scheduleIfNeeded() {
        scheduleNextRefresh()
    }

    @MainActor
    private static func flushPendingOutbox(modelContainer: ModelContainer) async -> Bool {
        guard !Task.isCancelled else { return false }
        guard !SharedOutboxSyncCoordinator.isSyncing else { return true }
        SharedOutboxSyncCoordinator.isSyncing = true
        var mutatedLocalStore = false
        defer {
            SharedOutboxSyncCoordinator.isSyncing = false
            if mutatedLocalStore {
                NotificationCenter.default.post(name: backgroundSyncCompletedNotification, object: nil)
            }
        }
        let keychain = TCKeychainSessionStore()
        guard let access = keychain.getAccessToken(), !access.isEmpty,
              let wsId = keychain.getWorkspaceId(), !wsId.isEmpty else {
            return true
        }
        let serverURL = AppEnvironmentConfig.resolvedServerURL()
        guard !serverURL.isEmpty else {
            return true
        }
        let displayName = UserDefaults.standard.string(forKey: "tc_display_name") ?? L10n("app.teacher")
        let session = LiveSessionInfo(
            serverURL: serverURL,
            accessToken: access,
            refreshToken: keychain.getRefreshToken() ?? "",
            workspaceId: wsId,
            displayName: displayName,
            deviceId: keychain.getDeviceId() ?? "ios-device"
        )

        let context = modelContainer.mainContext
        let descriptor = FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" },
            sortBy: [SortDescriptor(\LocalOutboxEntity.createdAt, order: .forward)]
        )
        let now = Date()
        let fetched = ((try? context.fetch(descriptor)) ?? []).filter {
            $0.workspaceId == wsId && $0.isEligibleForRetry(at: now)
        }
        guard !fetched.isEmpty else {
            return true
        }
        let pending = fetched.sorted { a, b in
            let pa = a.entityType == "attendance_session" ? 0 : 1
            let pb = b.entityType == "attendance_session" ? 0 : 1
            if pa != pb { return pa < pb }
            return a.createdAt < b.createdAt
        }
        var validEntries: [(opId: String, dict: [String: Any])] = []
        var hasMalformed = false
        for op in pending {
            guard !Task.isCancelled else { return false }
            guard let payloadObj = (try? JSONSerialization.jsonObject(with: Data(op.payloadJSON.utf8)) as? [String: Any]),
                  let cid = payloadObj["class_id"] as? String,
                  UUID(uuidString: cid) != nil,
                  UUID(uuidString: op.operationId) != nil,
                  UUID(uuidString: op.entityId) != nil else {
                op.status = "rejected"
                op.lastErrorMessage = L10n("feature.rejected.op.hint")
                hasMalformed = true
                continue
            }
            let opId = op.operationId
            let dict: [String: Any] = [
                "operation_id": opId,
                "class_id": cid,
                "entity_type": op.entityType,
                "entity_id": op.entityId,
                "operation_type": op.operationType,
                "payload": payloadObj,
                "base_version": op.baseVersion,
            ]
            validEntries.append((opId, dict))
        }
        if hasMalformed {
            try? context.save()
            mutatedLocalStore = true
        }
        guard !validEntries.isEmpty else {
            return !hasMalformed
        }
        let isSessionStillActive: () -> Bool = {
            guard let token = keychain.getAccessToken(), !token.isEmpty else { return false }
            return keychain.getWorkspaceId() == wsId
        }
        let fetchLiveOutboxByOpId: () -> [String: LocalOutboxEntity] = {
            let allLive = (try? context.fetch(FetchDescriptor<LocalOutboxEntity>())) ?? []
            var map: [String: LocalOutboxEntity] = [:]
            for row in allLive where !row.isDeleted && row.modelContext != nil && row.workspaceId == wsId {
                map[row.operationId] = row
            }
            return map
        }
        var completedOpIds = Set<String>()
        do {
            var rejectedIds = Set<String>()
            // Chunk into <=50 ops per /sync/push batch (backend max_length=50) and persist per chunk
            for start in stride(from: 0, to: validEntries.count, by: 50) {
                try Task.checkCancellation()
                guard isSessionStillActive() else { return true }
                let end = min(start + 50, validEntries.count)
                let chunkEntries = Array(validEntries[start..<end])
                let slice = chunkEntries.map(\.dict)
                let bodyData = try JSONSerialization.data(withJSONObject: ["protocol_version": "1.0", "operations": slice])
                try Task.checkCancellation()
                let batch = try await LiveIOSClient.pushOutbox(session: session, bodyData: bodyData)
                try Task.checkCancellation()
                guard isSessionStillActive() else { return true }
                let syncedSet = Set(batch.synced)
                let conflictSet = Set(batch.conflicts)
                let rejectedSet = Set(batch.rejected)
                rejectedIds.formUnion(rejectedSet)
                let liveByOpId = fetchLiveOutboxByOpId()
                for entry in chunkEntries {
                    let opId = entry.opId
                    guard let liveOp = liveByOpId[opId], !liveOp.isDeleted, liveOp.modelContext != nil else {
                        if syncedSet.contains(opId) || conflictSet.contains(opId) || rejectedSet.contains(opId) {
                            completedOpIds.insert(opId)
                        }
                        continue
                    }
                    if syncedSet.contains(opId) {
                        liveOp.status = "synced"
                        completedOpIds.insert(opId)
                        context.delete(liveOp)
                    } else if conflictSet.contains(opId) {
                        liveOp.status = "conflict"
                        completedOpIds.insert(opId)
                    } else if rejectedSet.contains(opId) {
                        liveOp.status = "rejected"
                        liveOp.lastErrorMessage = batch.rejectedReasons[opId]
                            ?? L10n("feature.rejected.op.hint")
                        completedOpIds.insert(opId)
                    }
                }
                try? context.save()
                mutatedLocalStore = true
                try Task.checkCancellation()
            }
            guard isSessionStillActive() else { return true }
            let staleSyncedDesc = FetchDescriptor<LocalOutboxEntity>(
                predicate: #Predicate<LocalOutboxEntity> { $0.status == "synced" }
            )
            if let staleSynced = try? context.fetch(staleSyncedDesc) {
                let scopedSynced = staleSynced.filter { !$0.isDeleted && $0.modelContext != nil && $0.workspaceId == wsId }
                if !scopedSynced.isEmpty {
                    for op in scopedSynced { context.delete(op) }
                    try? context.save()
                    mutatedLocalStore = true
                }
            }
            return rejectedIds.isEmpty && !hasMalformed
        } catch is CancellationError {
            return false
        } catch {
            guard !Task.isCancelled, isSessionStillActive() else { return false }
            let failTime = Date()
            let errMsg = TCUserFacingError.message(for: error)
            let liveByOpId = fetchLiveOutboxByOpId()
            for entry in validEntries where !completedOpIds.contains(entry.opId) {
                guard let liveOp = liveByOpId[entry.opId], !liveOp.isDeleted, liveOp.modelContext != nil else { continue }
                if liveOp.status == "pending" || liveOp.status == "failed" {
                    liveOp.recordFailure(errMsg, now: failTime)
                }
            }
            try? context.save()
            mutatedLocalStore = true
            return false
        }
    }
}
#endif

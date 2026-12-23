#if canImport(SwiftUI)
import Network
import os
import PhotosUI
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

@main
struct TeacherCopilotApp: App {
    private let keychain = TCKeychainSessionStore()
    private let sharedModelContainer: ModelContainer
    @Environment(\.scenePhase) private var scenePhase
    @AppStorage("tc_ios_theme") private var themeRaw: String = AppThemeOption.system.rawValue
    @AppStorage("tc_ios_locale") private var localeRaw: String = "zh-Hans"
    @State private var showSplash = true
    @State private var session: LiveSessionInfo?

    init() {
        let schema = Schema([
            LocalClassEntity.self,
            LocalStudentEntity.self,
            LocalOutboxEntity.self,
            LocalSyncMirrorEntity.self,
        ])
        let logger = Logger(subsystem: Bundle.main.bundleIdentifier ?? "com.teachercopilot", category: "SwiftData")
        let persistentConfig = ModelConfiguration(schema: schema, isStoredInMemoryOnly: false)
        let container: ModelContainer
        do {
            container = try ModelContainer(for: schema, configurations: [persistentConfig])
        } catch {
            logger.error("Persistent ModelContainer open failed: \(error.localizedDescription, privacy: .public)")
            Self.quarantineCorruptStoreFiles(at: persistentConfig.url, logger: logger)
            do {
                container = try ModelContainer(for: schema, configurations: [persistentConfig])
                logger.notice("Recovered persistent ModelContainer after resetting corrupt store")
            } catch let retryError {
                logger.error("Persistent ModelContainer recovery failed: \(retryError.localizedDescription, privacy: .public). Falling back to in-memory store.")
                do {
                    container = try ModelContainer(
                        for: schema,
                        configurations: [ModelConfiguration(isStoredInMemoryOnly: true)]
                    )
                } catch {
                    fatalError("Unable to initialize SwiftData ModelContainer: \(error)")
                }
            }
        }
        self.sharedModelContainer = container
        BackgroundOutboxSyncScheduler.register(modelContainer: container)

        let kc = TCKeychainSessionStore()
        let resolvedURL = AppEnvironmentConfig.resolvedServerURL()
        if let access = kc.getAccessToken(), !access.isEmpty,
           let wsId = kc.getWorkspaceId(),
           !resolvedURL.isEmpty {
            let defaults = UserDefaults.standard
            _session = State(initialValue: LiveSessionInfo(
                serverURL: resolvedURL,
                accessToken: access,
                refreshToken: kc.getRefreshToken() ?? "",
                workspaceId: wsId,
                displayName: defaults.string(forKey: "tc_display_name") ?? L10n("app.teacher"),
                deviceId: kc.getDeviceId() ?? "ios-device"
            ))
        } else {
            _session = State(initialValue: nil)
        }
    }

    private var activeTheme: AppThemeOption {
        AppThemeOption(rawValue: themeRaw) ?? .system
    }

    var body: some Scene {
        WindowGroup {
            Group {
                if showSplash {
                    BrandLottieSplashView(onSkip: {
                        withAnimation(.easeOut(duration: 0.22)) {
                            showSplash = false
                        }
                    })
                    .task {
                        try? await Task.sleep(for: .milliseconds(1800))
                        withAnimation(.easeOut(duration: 0.25)) {
                            showSplash = false
                        }
                    }
                } else if let active = session {
                    MainAdaptiveView(
                        session: active,
                        themeRaw: $themeRaw,
                        onSessionUpdated: { updated in
                            keychain.saveSession(
                                accessToken: updated.accessToken,
                                refreshToken: updated.refreshToken,
                                workspaceId: updated.workspaceId,
                                deviceId: updated.deviceId
                            )
                            session = updated
                        },
                        onLogout: {
                            let logoutEpoch = LiveIOSClient.beginLogoutSync()
                            let current = session
                            if let current {
                                let capturedAccess = keychain.getAccessToken().flatMap { $0.isEmpty ? nil : $0 } ?? current.accessToken
                                let capturedRefresh = keychain.getRefreshToken().flatMap { $0.isEmpty ? nil : $0 } ?? current.refreshToken
                                let logoutSession = LiveSessionInfo(
                                    serverURL: current.serverURL,
                                    accessToken: capturedAccess,
                                    refreshToken: capturedRefresh,
                                    workspaceId: current.workspaceId,
                                    displayName: current.displayName,
                                    deviceId: current.deviceId
                                )
                                Task { try? await LiveIOSClient.logout(session: logoutSession, logoutEpoch: logoutEpoch) }
                            } else {
                                Task {
                                    await AesTransportCrypto.shared.invalidateAllIf {
                                        LiveIOSClient.currentAuthEpoch() == logoutEpoch
                                    }
                                }
                            }
                            keychain.clear()
                            UserDefaults.standard.removeObject(forKey: "tc_display_name")
                            UserDefaults.standard.removeObject(forKey: "tc_ios_active_class_id")
                            UserDefaults.standard.removeObject(forKey: "tc_ios_ai_conv_id")
                            UserDefaults.standard.removeObject(forKey: "tc_ios_ai_messages")
                            UserDefaults.standard.removeObject(forKey: "tc_ios_sync_cursor")
                            for key in UserDefaults.standard.dictionaryRepresentation().keys where key.hasPrefix("tc_ios_sync_cursor_") {
                                UserDefaults.standard.removeObject(forKey: key)
                            }
                            Task { await ClassReminderScheduler.cancelAll() }
                            TCExamPhotoCache.clearAll()
                            let ctx = sharedModelContainer.mainContext
                            try? ctx.delete(model: LocalClassEntity.self)
                            try? ctx.delete(model: LocalStudentEntity.self)
                            try? ctx.delete(model: LocalOutboxEntity.self)
                            try? ctx.delete(model: LocalSyncMirrorEntity.self)
                            try? ctx.save()
                            session = nil
                        }
                    )
                } else {
                    LoginView(onSignedIn: { info in
                        LiveIOSClient.beginSessionEpoch()
                        keychain.saveSession(
                            accessToken: info.accessToken,
                            refreshToken: info.refreshToken,
                            workspaceId: info.workspaceId,
                            deviceId: info.deviceId
                        )
                        UserDefaults.standard.set(info.serverURL, forKey: "tc_server_url")
                        UserDefaults.standard.set(info.displayName, forKey: "tc_display_name")
                        session = info
                    })
                }
            }
            .preferredColorScheme(activeTheme.colorScheme)
            .environment(\.locale, Locale(identifier: localeRaw))
            .tint(TCAdaptiveColors.brandText)
        }
        .modelContainer(sharedModelContainer)
        .onChange(of: scenePhase) { _, phase in
            if phase == .background {
                BackgroundOutboxSyncScheduler.scheduleNextRefresh()
            }
        }
    }

    private static func quarantineCorruptStoreFiles(at storeURL: URL, logger: Logger) {
        let fm = FileManager.default
        let backupURL = storeURL.appendingPathExtension("corrupt.bak")
        if fm.fileExists(atPath: storeURL.path) {
            try? fm.removeItem(at: backupURL)
            do {
                try fm.moveItem(at: storeURL, to: backupURL)
            } catch {
                logger.error("Failed to back up corrupt SwiftData store, removing directly: \(error.localizedDescription, privacy: .public)")
                try? fm.removeItem(at: storeURL)
            }
        }
        for suffix in ["-wal", "-shm"] {
            let sidecar = URL(fileURLWithPath: storeURL.path + suffix)
            if fm.fileExists(atPath: sidecar.path) {
                try? fm.removeItem(at: sidecar)
            }
        }
    }
}


struct MainAdaptiveView: View {
    let session: LiveSessionInfo
    @Binding var themeRaw: String
    let onSessionUpdated: (LiveSessionInfo) -> Void
    let onLogout: () -> Void

    @Environment(\.modelContext) var modelContext
    @Environment(\.horizontalSizeClass) var horizontalSizeClass
    @Environment(\.colorScheme) var colorScheme
    @Environment(\.scenePhase) var scenePhase
    @AppStorage("tc_ios_locale") var localeRaw: String = "zh-Hans"

    var isEN: Bool { localeRaw.hasPrefix("en") }
    @Query(sort: \LocalClassEntity.name) var classes: [LocalClassEntity]
    @Query(sort: \LocalStudentEntity.studentNo) var students: [LocalStudentEntity]
    @Query(
        filter: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" },
        sort: \LocalOutboxEntity.createdAt
    ) var allPendingOps: [LocalOutboxEntity]
    @Query(
        filter: #Predicate<LocalOutboxEntity> { $0.status == "rejected" },
        sort: \LocalOutboxEntity.createdAt
    ) var allRejectedOps: [LocalOutboxEntity]

    var pendingOps: [LocalOutboxEntity] {
        let wsId = session.workspaceId
        return allPendingOps.filter { $0.workspaceId == wsId }
    }

    var rejectedOps: [LocalOutboxEntity] {
        let wsId = session.workspaceId
        return allRejectedOps.filter { $0.workspaceId == wsId }
    }

    @State var selectedSection: AppSection = .dashboard
    @State var activeClassId: String? = nil
    @State var syncState: TCSyncState = .synced
    @State var isSyncing: Bool = false
    @State var needsAnotherSyncPass: Bool = false
    @State var pushNeedsRefreshAfter: Bool = false
    @State var pushPendingTask: Task<Void, Never>? = nil
    @State var pushPendingWorkspaceId: String? = nil
    @State var classSwitchSeq: UInt64 = 0
    @State var classSwitchTask: Task<Void, Never>? = nil
    @State var workspaceSwitchSeq: UInt64 = 0
    @State var workspaceSwitchTask: Task<Void, Never>? = nil
    @State var refreshSeq: UInt64 = 0
    @State var refreshTask: Task<Void, Never>? = nil
    @State var lastGradingTasksRefreshAt: Date? = nil
    @State var resolvingConflictIds: Set<String> = []
    @State var isSubmittingRollCall: Bool = false
    @State var wasNetworkOffline: Bool = false
    @State var statuses: [String: AttendanceOption] = [:]
    @State var remarks: [String: String] = [:]
    @State var rollCallSessionVersion: Int = 0
    @State var rollCallRecordVersions: [String: Int] = [:]
    @State var rollCallRecordIds: [String: String] = [:]
    @State var dirtyRollCallStudentIds: Set<String> = []
    @State var rollCallHydrateSeq: UInt64 = 0
    @State var rollCallHydrateTask: Task<Void, Never>? = nil
    @State var searchText: String = ""
    @State var selectedPhotoItem: PhotosPickerItem? = nil
    @State var aiPhotoPickSeq: Int = 0
    @State var aiPhotoPickTask: Task<Void, Never>? = nil
    @State var selectedImageData: Data? = nil
    @State var selectedImageMeta: TCImageCompressor.CompressedImageResult? = nil
    #if canImport(UIKit)
    @State var selectedImagePreview: UIImage? = nil
    #endif
    @State var showCameraSheet: Bool = false
    @State var showCameraPermissionDeniedAlert: Bool = false
    @StateObject var speechController = SpeechDictationController()
    @State var aiInput: String = ""
    @State var aiConversationId: String? = nil
    @State var selectedAiSkill: String = "lesson-planning"
    @State var aiSending: Bool = false
    @State var aiSendSeq: Int = 0
    @State var aiConvLoadSeq: Int = 0
    @State var aiSendTask: Task<Void, Never>? = nil
    @State var aiHistoryLoadTask: Task<Void, Never>? = nil
    @State var aiTranscribeTask: Task<Void, Never>? = nil
    @State var savingHomeworkMsgIds: Set<UUID> = []
    @State var savingNoteMsgIds: Set<UUID> = []
    @State var showAiToolsTray: Bool = false
    @State var showAiHistorySheet: Bool = false
    @State var aiVoiceInputMode: Bool = false
    @State var isIosTranscribing: Bool = false
    @State var aiSkills: [LiveIOSClient.AiSkillDTO] = []
    @State var selectedAiStudentId: String? = nil
    @State var showAiStudentPickerSheet: Bool = false
    @State var pendingNoteMessage: ChatItem? = nil
    @State var showDashboardStudentPicker: Bool = false
    @State var showSignOutConfirmAlert: Bool = false
    @State var showMicPermissionDeniedAlert: Bool = false
    @State var pendingRollCallPeriodSwitch: String? = nil
    @State var showBatchAdoptConfirm: Bool = false
    @State var taskPendingCancel: AiGradingTaskRow? = nil
    @State var rejectedOpPendingDiscard: LocalOutboxEntity? = nil
    @State var openConflictCount: Int = 0
    @State var cancellingTaskIds: Set<String> = []
    @State var selectedRollCallPeriod: String = ""
    @State var showAttendanceHistorySheet: Bool = false
    @State var activeRollCallSessionId: String? = nil
    @State var activeRollCallDate: String = ""
    @State var activeRollCallPeriodKey: String = ""
    @State var dashboardOverview: IOSDashboardOverview? = nil
    @State var availableWorkspaces: [IOSWorkspaceOption] = []
    @State var unreadNotificationCount: Int = 0
    @State var syncConflicts: [IOSSyncConflictItem] = []
    @State var homeworkList: [IOSHomeworkItem] = []
    @State var leavesList: [LeaveRowItem] = []
    @State var actingLeaveIds: Set<String> = []
    @State var remindingHomeworkIds: Set<String> = []
    @State var isBatchAdopting: Bool = false
    @State var retryingTaskIds: Set<String> = []
    @State var examsList: [ExamSummaryItem] = []
    @State var gradingTasks: [AiGradingTaskRow] = []
    @State var selectedPointStudentId: String = ""
    @State var selectedPointDelta: Int = 2
    @State var selectedPointReasonIdx: Int = 0
    @State var toastBanner: String? = nil
    @State var selectedTaskFilter: String = "review"
    @State var navPath = NavigationPath()
    @State var tabPaths: [AppSection: NavigationPath] = [:]
    @FocusState var isAiInputFocused: Bool
    @State var chatItems: [ChatItem] = [
        ChatItem(isUser: false, text: "", isWelcome: true)
    ]

    func cancelActiveAiTasks() {
        aiSendSeq += 1
        aiSendTask?.cancel()
        aiSendTask = nil
        aiHistoryLoadTask?.cancel()
        aiHistoryLoadTask = nil
        aiTranscribeTask?.cancel()
        aiTranscribeTask = nil
        aiPhotoPickSeq += 1
        aiPhotoPickTask?.cancel()
        aiPhotoPickTask = nil
        aiSending = false
        isIosTranscribing = false
    }

    func cancelActiveSyncAndSwitchTasks() {
        classSwitchSeq &+= 1
        classSwitchTask?.cancel()
        classSwitchTask = nil
        refreshSeq &+= 1
        refreshTask?.cancel()
        refreshTask = nil
        workspaceSwitchSeq &+= 1
        workspaceSwitchTask?.cancel()
        workspaceSwitchTask = nil
        rollCallHydrateSeq &+= 1
        rollCallHydrateTask?.cancel()
        rollCallHydrateTask = nil
        pushPendingTask?.cancel()
    }

    func dismissKeyboard() {
        #if canImport(UIKit)
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        #endif
    }

    var cobaltInk: Color { TCAdaptiveColors.brandText }
    var cobaltFill: Color { TCAdaptiveColors.brandFill }

    func pathBinding(for section: AppSection) -> Binding<NavigationPath> {
        Binding(
            get: { tabPaths[section] ?? NavigationPath() },
            set: { tabPaths[section] = $0 }
        )
    }

    func pushDetail(_ route: IOSDetailRoute) {
        if horizontalSizeClass == .regular {
            navPath.append(route)
        } else {
            var p = tabPaths[selectedSection] ?? NavigationPath()
            p.append(route)
            tabPaths[selectedSection] = p
        }
    }

    var heroBg: Color {
        TCAdaptiveColors.brandFill
    }

    var activeClass: LocalClassEntity? {
        if let id = activeClassId, let found = classes.first(where: { $0.id == id }) {
            return found
        }
        return classes.first
    }

    var activeStudents: [LocalStudentEntity] {
        guard let cid = activeClass?.id else { return [] }
        return students.filter { $0.classId == cid }
    }

    var rollCallStudents: [LocalStudentEntity] {
        activeStudents.filter { $0.status == "active" }
    }

    var filteredStudents: [LocalStudentEntity] {
        let q = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return activeStudents }
        return activeStudents.filter {
            $0.name.localizedCaseInsensitiveContains(q) || $0.studentNo.localizedCaseInsensitiveContains(q)
        }
    }

    var filteredRollCallStudents: [LocalStudentEntity] {
        let q = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return rollCallStudents }
        return rollCallStudents.filter {
            $0.name.localizedCaseInsensitiveContains(q) || $0.studentNo.localizedCaseInsensitiveContains(q)
        }
    }

    var syncPillInfo: (color: Color, label: String) {
        switch syncState {
        case .synced: return (TCAdaptiveColors.emeraldText, L10n("app.synced"))
        case .offline: return (TCAdaptiveColors.amberText, L10n("app.offline"))
        case .pending: return (TCAdaptiveColors.amberText, L10n("app.pending", pendingOps.count))
        case .syncing: return (TCAdaptiveColors.skyText, L10n("app.syncing"))
        case .failed: return (TCAdaptiveColors.crimsonText, L10n("app.sync_failed"))
        case .conflict: return (TCAdaptiveColors.crimsonText, L10n("app.sync_conflict"))
        }
    }

    @ViewBuilder
    var topSyncStatusBanner: some View {
        TCSyncStatusBannerView(
            syncState: syncState,
            pendingCount: pendingOps.count,
            rejectedCount: rejectedOps.count,
            conflictCount: max(openConflictCount, syncConflicts.count),
            isSyncing: isSyncing,
            onSyncNow: {
                guard !isSyncing else { return }
                toastBanner = L10n("tasks.offline.sync.triggered")
                triggerHaptic()
                Task { await manualRetryOutboxSync(refreshAfter: true) }
            },
            onOpenConflicts: {
                triggerHaptic()
                pushDetail(.syncConflicts)
            }
        )
    }

    var body: some View {
        Group {
            if horizontalSizeClass == .regular {
                // iPad Native NavigationSplitView
                NavigationSplitView {
                    List(AppSection.allCases, selection: Binding(
                        get: { Optional(selectedSection) },
                        set: {
                            if let v = $0 {
                                withAnimation(.spring(response: 0.3, dampingFraction: 0.82)) {
                                    if v != selectedSection {
                                        navPath = NavigationPath()
                                    }
                                    selectedSection = v
                                }
                            }
                        }
                    )) { section in
                        Label(section.title(isEN: isEN), systemImage: section.systemImage)
                            .tag(section)
                    }
                    .navigationTitle("TeacherCopilot")
                } detail: {
                    NavigationStack(path: $navPath) {
                        sectionContent(selectedSection)
                            .navigationDestination(for: IOSDetailRoute.self) { route in
                                detailDestination(for: route)
                            }
                    }
                }
            } else {
                // iPhone 5-Tab Native TabView with independent NavigationStack per tab
                TabView(selection: $selectedSection) {
                    ForEach(AppSection.allCases) { section in
                        NavigationStack(path: pathBinding(for: section)) {
                            sectionContent(section)
                                .navigationDestination(for: IOSDetailRoute.self) { route in
                                    detailDestination(for: route)
                                }
                        }
                        .tabItem {
                            Label(section.title(isEN: isEN), systemImage: section.systemImage)
                        }
                        .tag(section)
                    }
                }
            }
        }
        .task {
            backfillLegacyOutboxWorkspace(session.workspaceId)
            if availableWorkspaces.isEmpty && !session.workspaces.isEmpty {
                availableWorkspaces = session.workspaces
            }
            await refreshData()
            let activeWsId = session.workspaceId
            let fetchedPending = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
                predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" }
            ))) ?? []
            let pendingCount = fetchedPending.filter { $0.workspaceId == activeWsId }.count
            if pendingCount > 0 && !wasNetworkOffline {
                await pushPending(refreshAfter: false)
            }
        }
        #if canImport(UIKit)
        .fullScreenCover(isPresented: $showCameraSheet) {
            CameraCaptureSheet { compressed, preview in
                aiPhotoPickSeq += 1
                selectedImageData = compressed.data
                selectedImageMeta = compressed
                selectedImagePreview = preview
            }
            .ignoresSafeArea()
            .background(Color.black)
        }
        .alert(L10n("camera.permission.denied.title"), isPresented: $showCameraPermissionDeniedAlert) {
            Button(L10n("qr.login.open.settings")) {
                if let url = URL(string: UIApplication.openSettingsURLString) {
                    UIApplication.shared.open(url)
                }
            }
            Button(L10n("action.cancel"), role: .cancel) {}
        } message: {
            Text(L10n("camera.permission.denied"))
        }
        #endif
        .overlay(alignment: .top) {
            if let banner = toastBanner {
                HStack(spacing: 8) {
                    Image(systemName: "info.circle.fill")
                        .font(.subheadline)
                        .foregroundStyle(cobaltInk)
                    Text(banner)
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(.primary)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
                .background(.regularMaterial, in: Capsule())
                .overlay(
                    Capsule()
                        .stroke(Color(.separator).opacity(0.45), lineWidth: 1)
                )
                .shadow(color: .black.opacity(0.10), radius: 10, y: 4)
                .padding(.top, 12)
                .transition(.move(edge: .top).combined(with: .opacity))
                .onTapGesture {
                    withAnimation { toastBanner = nil }
                }
            }
        }
        .animation(.easeInOut(duration: 0.22), value: toastBanner)
        .task(id: toastBanner) {
            guard toastBanner != nil else { return }
            try? await Task.sleep(nanoseconds: 2_600_000_000)
            if !Task.isCancelled {
                withAnimation { toastBanner = nil }
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: LiveIOSClient.authExpiredNotification)) { _ in
            cancelActiveAiTasks()
            cancelActiveSyncAndSwitchTasks()
            speechController.cancelRecording()
            onLogout()
        }
        .onReceive(NotificationCenter.default.publisher(for: BackgroundOutboxSyncScheduler.backgroundSyncCompletedNotification)) { _ in
            recomputeLocalSyncState()
        }
        .onDisappear {
            cancelActiveAiTasks()
            cancelActiveSyncAndSwitchTasks()
            speechController.cancelRecording()
        }
        .task {
            // System NWPathMonitor: run on .main queue so @MainActor closure never hits Swift 6 executor trap
            let monitor = NWPathMonitor()
            monitor.pathUpdateHandler = { path in
                let satisfied = (path.status == .satisfied)
                Task { @MainActor in
                    if satisfied {
                        if wasNetworkOffline {
                            wasNetworkOffline = false
                            await pushPending()
                        }
                    } else {
                        wasNetworkOffline = true
                        syncState = .offline
                    }
                }
            }
            monitor.start(queue: .main)
            defer { monitor.cancel() }
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 60_000_000_000)
            }
        }
        .onChange(of: selectedPhotoItem) { _, newItem in
            showAiToolsTray = false
            aiPhotoPickSeq += 1
            aiPhotoPickTask?.cancel()
            aiPhotoPickTask = nil
            let reqSeq = aiPhotoPickSeq
            guard let newItem else { return }
            aiPhotoPickTask = Task {
                defer {
                    if reqSeq == aiPhotoPickSeq {
                        aiPhotoPickTask = nil
                    }
                }
                guard let raw = try? await newItem.loadTransferable(type: Data.self), !raw.isEmpty else { return }
                guard !Task.isCancelled, reqSeq == aiPhotoPickSeq else { return }
                #if canImport(UIKit)
                if let compressed = await TCImageCompressor.compressUnder2MBAsync(raw) {
                    guard !Task.isCancelled, reqSeq == aiPhotoPickSeq else { return }
                    selectedImageData = compressed.result.data
                    selectedImageMeta = compressed.result
                    selectedImagePreview = compressed.preview
                } else {
                    guard !Task.isCancelled, reqSeq == aiPhotoPickSeq else { return }
                    toastBanner = L10n("img.compress.too_large")
                }
                #else
                selectedImageData = raw
                #endif
            }
        }
        .onChange(of: pendingOps.count) { _, newCount in
            if newCount > 0 && syncState == .synced {
                syncState = .pending
            }
        }
        .onChange(of: rejectedOps.count) { _, newCount in
            if newCount > 0 && syncState == .synced {
                syncState = .failed
            }
        }
        .onChange(of: scenePhase) { _, phase in
            guard phase == .active, !wasNetworkOffline else { return }
            let now = Date()
            if pendingOps.contains(where: { $0.isEligibleForRetry(at: now) }) {
                Task {
                    await pushPending(refreshAfter: false)
                }
            }
        }
    }

    @ViewBuilder
    func sectionContent(_ section: AppSection) -> some View {
        switch section {
        case .dashboard:
            dashboardView
        case .classroom:
            classroomRollCallView
        case .aiAssistant:
            aiAssistantView
        case .tasks:
            tasksView
        case .profile:
            profileView
        }
    }

    @ViewBuilder
    var syncToolbarButton: some View {
        if syncState != .synced {
            Button {
                triggerHaptic()
                pushDetail(.syncConflicts)
            } label: {
                HStack(spacing: 5) {
                    Circle()
                        .fill(syncPillInfo.color)
                        .frame(width: 6, height: 6)
                    Text(syncPillInfo.label)
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.secondary)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 6, style: .continuous))
            }
            .buttonStyle(TactileScaleButtonStyle())
            .accessibilityLabel(L10n("app.sync.status", syncPillInfo.label))
        }
    }


    // MARK: - Core Helpers
    func triggerHaptic() {
        #if canImport(UIKit)
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
        #endif
    }
}

#endif

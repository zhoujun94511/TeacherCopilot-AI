#if canImport(SwiftUI)
import SwiftData
import SwiftUI
import TeacherCopilotCore

extension MainAdaptiveView {
    func upsertClasses(_ remoteClasses: [(id: String, name: String, grade: String)]) {
        let existingById = Dictionary(classes.map { ($0.id, $0) }, uniquingKeysWith: { _, latest in latest })
        let remoteIds = Set(remoteClasses.map(\.id))
        for c in classes where !remoteIds.contains(c.id) {
            modelContext.delete(c)
        }
        for rc in remoteClasses {
            if let existing = existingById[rc.id] {
                if existing.name != rc.name { existing.name = rc.name }
                if existing.gradeLevel != rc.grade { existing.gradeLevel = rc.grade }
            } else {
                modelContext.insert(LocalClassEntity(id: rc.id, name: rc.name, gradeLevel: rc.grade))
            }
        }
    }

    func upsertStudents(_ remoteStudents: [(id: String, no: String, name: String, status: String)], classId: String) {
        let classStudents = students.filter { $0.classId == classId }
        let existingById = Dictionary(classStudents.map { ($0.id, $0) }, uniquingKeysWith: { _, latest in latest })
        let remoteIds = Set(remoteStudents.map(\.id))
        for s in classStudents where !remoteIds.contains(s.id) {
            modelContext.delete(s)
        }
        for rs in remoteStudents {
            if let existing = existingById[rs.id] {
                if existing.name != rs.name { existing.name = rs.name }
                if existing.studentNo != rs.no { existing.studentNo = rs.no }
                if existing.status != rs.status { existing.status = rs.status }
            } else {
                modelContext.insert(LocalStudentEntity(id: rs.id, classId: classId, studentNo: rs.no, name: rs.name, status: rs.status))
            }
        }
    }

    func approvedLeaveStudentIdsToday(from leaves: [LeaveRowItem]) -> Set<String> {
        let cal = Calendar.current
        let todayStart = cal.startOfDay(for: Date())
        guard let todayEnd = cal.date(byAdding: DateComponents(day: 1, second: -1), to: todayStart) else {
            return []
        }

        var result = Set<String>()
        for lv in leaves where lv.status == "approved" && !lv.studentId.isEmpty {
            guard let start = TCCachedDateFormatters.parseFlexibleDate(lv.startAt, isEnd: false, calendar: cal),
                  let end = TCCachedDateFormatters.parseFlexibleDate(lv.endAt, isEnd: true, calendar: cal) else { continue }
            if start <= todayEnd && end >= todayStart {
                result.insert(lv.studentId)
            }
        }
        return result
    }

    func applyApprovedLeavesToStatuses(leaves: [LeaveRowItem]? = nil) {
        let coveredIds = approvedLeaveStudentIdsToday(from: leaves ?? leavesList)
        guard !coveredIds.isEmpty else { return }
        for stu in rollCallStudents where coveredIds.contains(stu.id) && !dirtyRollCallStudentIds.contains(stu.id) {
            if statuses[stu.id] == nil || statuses[stu.id] == .present {
                statuses[stu.id] = .leave
            }
        }
    }

    private func syncCursorKey(for workspaceId: String) -> String {
        "tc_ios_sync_cursor_\(workspaceId)"
    }

    func isWorkspaceStillActive(_ workspaceId: String) -> Bool {
        let kc = TCKeychainSessionStore()
        guard let token = kc.getAccessToken(), !token.isEmpty else { return false }
        return kc.getWorkspaceId() == workspaceId
    }

    private func outboxMatchesWorkspace(_ op: LocalOutboxEntity, workspaceId: String) -> Bool {
        op.workspaceId == workspaceId
    }

    func backfillLegacyOutboxWorkspace(_ workspaceId: String) {
        guard !workspaceId.isEmpty else { return }
        let legacyDesc = FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.workspaceId == "" }
        )
        guard let legacy = try? modelContext.fetch(legacyDesc), !legacy.isEmpty else { return }
        for op in legacy { op.workspaceId = workspaceId }
        try? modelContext.save()
    }

    func recomputeLocalSyncState() {
        let activeWorkspaceId = session.workspaceId
        guard !activeWorkspaceId.isEmpty else { return }
        let pendingRows = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" }
        ))) ?? []
        let rejectedRows = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "rejected" }
        ))) ?? []
        let conflictRows = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "conflict" }
        ))) ?? []
        let remainingPending = pendingRows.filter { outboxMatchesWorkspace($0, workspaceId: activeWorkspaceId) }.count
        let remainingRejected = rejectedRows.filter { outboxMatchesWorkspace($0, workspaceId: activeWorkspaceId) }.count
        let remainingConflict = conflictRows.filter { outboxMatchesWorkspace($0, workspaceId: activeWorkspaceId) }.count
        if remainingConflict > 0 || !syncConflicts.isEmpty {
            syncState = .conflict
        } else if remainingRejected > 0 {
            syncState = .failed
        } else if remainingPending > 0 {
            syncState = .pending
        } else if !wasNetworkOffline {
            syncState = .synced
        }
    }

    func switchClass(_ classId: String) async {
        classSwitchSeq &+= 1
        let mySeq = classSwitchSeq
        let myWsSeq = workspaceSwitchSeq
        classSwitchTask?.cancel()

        let activeWorkspaceId = session.workspaceId
        activeClassId = classId
        UserDefaults.standard.set(classId, forKey: "tc_ios_active_class_id")
        leavesList = []
        dashboardOverview = nil
        examsList = []
        homeworkList = []
        statuses = [:]
        remarks = [:]
        rollCallSessionVersion = 0
        rollCallRecordVersions = [:]
        rollCallRecordIds = [:]
        dirtyRollCallStudentIds = []
        rollCallHydrateSeq &+= 1
        rollCallHydrateTask?.cancel()
        rollCallHydrateTask = nil
        selectedAiStudentId = nil
        activeRollCallSessionId = nil
        activeRollCallDate = ""
        activeRollCallPeriodKey = ""

        let currentSession = session
        let task = Task { @MainActor in
            defer {
                if mySeq == classSwitchSeq {
                    classSwitchTask = nil
                }
            }
            async let studentsReq: [(id: String, no: String, name: String, status: String)]? = try? await LiveIOSClient.fetchStudents(session: currentSession, classId: classId)
            async let leavesReq: [LeaveRowItem]? = try? await LiveIOSClient.fetchLeaves(session: currentSession, classId: classId)
            async let overviewReq: IOSDashboardOverview? = try? await LiveIOSClient.fetchDashboardOverview(session: currentSession, classId: classId)
            let (remoteStudents, freshLeaves, freshOverview) = await (studentsReq, leavesReq, overviewReq)
            guard !Task.isCancelled,
                  mySeq == classSwitchSeq,
                  myWsSeq == workspaceSwitchSeq,
                  isWorkspaceStillActive(activeWorkspaceId) else { return }
            if let remoteStudents {
                upsertStudents(remoteStudents, classId: classId)
                try? modelContext.save()
            }
            guard !Task.isCancelled, mySeq == classSwitchSeq, activeClassId == classId else { return }
            if let freshLeaves {
                leavesList = freshLeaves
                applyApprovedLeavesToStatuses(leaves: freshLeaves)
            }
            if let freshOverview { dashboardOverview = freshOverview }
        }
        classSwitchTask = task
        await task.value
    }

    func switchWorkspace(_ workspaceId: String) async {
        guard !workspaceId.isEmpty, workspaceId != session.workspaceId else { return }
        workspaceSwitchSeq &+= 1
        let myWsSeq = workspaceSwitchSeq
        workspaceSwitchTask?.cancel()
        classSwitchSeq &+= 1
        classSwitchTask?.cancel()
        classSwitchTask = nil
        refreshSeq &+= 1
        refreshTask?.cancel()
        refreshTask = nil

        backfillLegacyOutboxWorkspace(session.workspaceId)
        cancelActiveAiTasks()
        speechController.cancelRecording()

        let kc = TCKeychainSessionStore()
        let latestAccess = kc.getAccessToken().flatMap { $0.isEmpty ? nil : $0 } ?? session.accessToken
        let latestRefresh = kc.getRefreshToken().flatMap { $0.isEmpty ? nil : $0 } ?? session.refreshToken
        let latestDeviceId = kc.getDeviceId().flatMap { $0.isEmpty ? nil : $0 } ?? session.deviceId

        let updated = LiveSessionInfo(
            serverURL: session.serverURL,
            accessToken: latestAccess,
            refreshToken: latestRefresh,
            workspaceId: workspaceId,
            displayName: session.displayName,
            deviceId: latestDeviceId,
            workspaces: availableWorkspaces.isEmpty ? session.workspaces : availableWorkspaces
        )
        onSessionUpdated(updated)

        // Clear cached entities from the previous workspace (keep LocalOutboxEntity scoped per workspace)
        TCExamPhotoCache.clearAll()
        try? modelContext.delete(model: LocalClassEntity.self)
        try? modelContext.delete(model: LocalStudentEntity.self)
        try? modelContext.delete(model: LocalSyncMirrorEntity.self)
        try? modelContext.save()

        UserDefaults.standard.removeObject(forKey: "tc_ios_active_class_id")
        UserDefaults.standard.removeObject(forKey: "tc_ios_ai_conv_id")
        UserDefaults.standard.removeObject(forKey: "tc_ios_ai_messages")

        tabPaths = [:]
        navPath = NavigationPath()
        activeClassId = nil
        leavesList = []
        dashboardOverview = nil
        examsList = []
        homeworkList = []
        gradingTasks = []
        syncConflicts = []
        statuses = [:]
        remarks = [:]
        rollCallSessionVersion = 0
        rollCallRecordVersions = [:]
        rollCallRecordIds = [:]
        dirtyRollCallStudentIds = []
        rollCallHydrateSeq &+= 1
        rollCallHydrateTask?.cancel()
        rollCallHydrateTask = nil
        unreadNotificationCount = 0
        aiConversationId = nil
        selectedAiStudentId = nil
        aiSkills = []
        activeRollCallSessionId = nil
        activeRollCallDate = ""
        activeRollCallPeriodKey = ""
        lastGradingTasksRefreshAt = nil
        chatItems = [ChatItem(isUser: false, text: "", isWelcome: true)]

        let task = Task { @MainActor in
            defer {
                if myWsSeq == workspaceSwitchSeq {
                    workspaceSwitchTask = nil
                }
            }
            await refreshData(using: updated)
            guard !Task.isCancelled, myWsSeq == workspaceSwitchSeq, isWorkspaceStillActive(workspaceId) else { return }
            let wsPending = ((try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
                predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" }
            ))) ?? []).filter { outboxMatchesWorkspace($0, workspaceId: workspaceId) }
            if !wsPending.isEmpty && !wasNetworkOffline {
                await pushPending(using: updated, refreshAfter: false)
                guard !Task.isCancelled, myWsSeq == workspaceSwitchSeq, isWorkspaceStillActive(workspaceId) else { return }
            }
            if let wsName = availableWorkspaces.first(where: { $0.id == workspaceId })?.name {
                toastBanner = L10n("workspace.switched.toast", wsName)
            }
            triggerHaptic()
        }
        workspaceSwitchTask = task
        await task.value
    }

    func refreshData(using overrideSession: LiveSessionInfo? = nil) async {
        refreshSeq &+= 1
        let myRefreshSeq = refreshSeq
        let myWsSeq = workspaceSwitchSeq
        let startClassSeq = classSwitchSeq
        refreshTask?.cancel()

        let reqEpoch = LiveIOSClient.currentAuthEpoch()
        let activeSession = overrideSession ?? session
        let activeWorkspaceId = activeSession.workspaceId

        let task = Task { @MainActor in
            defer {
                if myRefreshSeq == refreshSeq {
                    refreshTask = nil
                }
            }
            do {
                async let workspacesReq: [IOSWorkspaceOption]? = try? await LiveIOSClient.fetchWorkspaces(session: activeSession)
                async let notifReq: [LiveIOSClient.NotificationDTO]? = try? await LiveIOSClient.listNotifications(session: activeSession)
                async let conflictsReq: Int? = try? await LiveIOSClient.fetchSyncOpenConflicts(session: activeSession)

                let remoteClasses: [(id: String, name: String, grade: String)]
                do {
                    remoteClasses = try await LiveIOSClient.fetchClasses(session: activeSession)
                } catch let err as URLError where err.code == .userAuthenticationRequired {
                    guard !Task.isCancelled,
                          myRefreshSeq == refreshSeq,
                          myWsSeq == workspaceSwitchSeq,
                          reqEpoch == LiveIOSClient.currentAuthEpoch(),
                          isWorkspaceStillActive(activeWorkspaceId) else { return }
                    cancelActiveAiTasks()
                    cancelActiveSyncAndSwitchTasks()
                    speechController.cancelRecording()
                    onLogout()
                    return
                }
                guard !Task.isCancelled,
                      myRefreshSeq == refreshSeq,
                      myWsSeq == workspaceSwitchSeq,
                      isWorkspaceStillActive(activeWorkspaceId) else { return }
                upsertClasses(remoteClasses)
                let savedId = UserDefaults.standard.string(forKey: "tc_ios_active_class_id")
                let preferredId = activeClassId ?? savedId
                let targetId = (preferredId.flatMap { id in remoteClasses.contains(where: { $0.id == id }) ? id : nil }) ?? remoteClasses.first?.id
                if let cid = targetId {
                    if startClassSeq == classSwitchSeq {
                        activeClassId = cid
                        UserDefaults.standard.set(cid, forKey: "tc_ios_active_class_id")
                    }
                    let fetchCid = activeClassId ?? cid
                    async let studentsReq = LiveIOSClient.fetchStudents(session: activeSession, classId: fetchCid)
                    async let leavesReq: [LeaveRowItem]? = try? await LiveIOSClient.fetchLeaves(session: activeSession, classId: fetchCid)
                    async let overviewReq: IOSDashboardOverview? = try? await LiveIOSClient.fetchDashboardOverview(session: activeSession, classId: fetchCid)
                    async let tasksReq: [AiGradingTaskRow]? = try? await LiveIOSClient.fetchAiTasks(session: activeSession)
                    let remoteStudents = try await studentsReq
                    guard !Task.isCancelled,
                          myRefreshSeq == refreshSeq,
                          myWsSeq == workspaceSwitchSeq,
                          isWorkspaceStillActive(activeWorkspaceId) else { return }
                    upsertStudents(remoteStudents, classId: fetchCid)
                    try? modelContext.save()
                    let (freshLeaves, freshOverview, freshTasks) = await (leavesReq, overviewReq, tasksReq)
                    guard !Task.isCancelled,
                          myRefreshSeq == refreshSeq,
                          myWsSeq == workspaceSwitchSeq,
                          isWorkspaceStillActive(activeWorkspaceId) else { return }
                    if activeClassId == fetchCid {
                        if let freshLeaves {
                            leavesList = freshLeaves
                            applyApprovedLeavesToStatuses(leaves: freshLeaves)
                        }
                        if let freshOverview { dashboardOverview = freshOverview }
                    }
                    if let freshTasks {
                        gradingTasks = freshTasks
                        lastGradingTasksRefreshAt = Date()
                    }
                } else {
                    try? modelContext.save()
                    async let overviewReq: IOSDashboardOverview? = try? await LiveIOSClient.fetchDashboardOverview(session: activeSession, classId: nil)
                    async let tasksReq: [AiGradingTaskRow]? = try? await LiveIOSClient.fetchAiTasks(session: activeSession)
                    let (freshOverview, freshTasks) = await (overviewReq, tasksReq)
                    guard !Task.isCancelled,
                          myRefreshSeq == refreshSeq,
                          myWsSeq == workspaceSwitchSeq,
                          isWorkspaceStillActive(activeWorkspaceId) else { return }
                    if activeClassId == nil, let freshOverview { dashboardOverview = freshOverview }
                    if let freshTasks {
                        gradingTasks = freshTasks
                        lastGradingTasksRefreshAt = Date()
                    }
                }

                let (fetchedWorkspaces, fetchedNotifs, remoteOpenConflicts) = await (workspacesReq, notifReq, conflictsReq)
                guard !Task.isCancelled,
                      myRefreshSeq == refreshSeq,
                      myWsSeq == workspaceSwitchSeq,
                      isWorkspaceStillActive(activeWorkspaceId) else { return }
                if let fetchedWorkspaces, !fetchedWorkspaces.isEmpty {
                    availableWorkspaces = fetchedWorkspaces
                }
                if let fetchedNotifs {
                    unreadNotificationCount = fetchedNotifs.filter { !$0.isRead }.count
                }

                let pendingRows = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
                    predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" }
                ))) ?? []
                let rejectedRows = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
                    predicate: #Predicate<LocalOutboxEntity> { $0.status == "rejected" }
                ))) ?? []
                let remainingPending = pendingRows.filter { outboxMatchesWorkspace($0, workspaceId: activeWorkspaceId) }.count
                let remainingRejected = rejectedRows.filter { outboxMatchesWorkspace($0, workspaceId: activeWorkspaceId) }.count
                let openConflicts = remoteOpenConflicts ?? (syncState == .conflict ? max(1, openConflictCount) : 0)
                openConflictCount = openConflicts
                if openConflicts > 0 {
                    syncState = .conflict
                } else if remainingRejected > 0 {
                    syncState = .failed
                } else {
                    syncState = remainingPending == 0 ? .synced : .pending
                }
            } catch is CancellationError {
                return
            } catch {
                guard !Task.isCancelled,
                      myRefreshSeq == refreshSeq,
                      myWsSeq == workspaceSwitchSeq,
                      isWorkspaceStillActive(activeWorkspaceId) else { return }
                syncState = .offline
            }
        }
        refreshTask = task
        await task.value
    }

    func persistPulledSyncChanges(_ changes: [LiveIOSClient.SyncPullChangeDTO]) {
        guard !changes.isEmpty else { return }
        let existingRows = (try? modelContext.fetch(FetchDescriptor<LocalSyncMirrorEntity>())) ?? []
        var existingByKey = Dictionary(existingRows.map { ($0.key, $0) }, uniquingKeysWith: { _, latest in latest })
        for change in changes {
            if change.changeType == "delete" {
                if let existing = existingByKey.removeValue(forKey: change.key) {
                    modelContext.delete(existing)
                }
                continue
            }
            if let existing = existingByKey[change.key] {
                if change.entityVersion >= existing.entityVersion {
                    existing.payloadJSON = change.payloadJSON
                    existing.entityVersion = change.entityVersion
                    existing.updatedAt = Date()
                }
            } else {
                let mirror = LocalSyncMirrorEntity(
                    key: change.key,
                    entityType: change.entityType,
                    entityId: change.entityId,
                    payloadJSON: change.payloadJSON,
                    entityVersion: change.entityVersion,
                    updatedAt: Date()
                )
                modelContext.insert(mirror)
                existingByKey[change.key] = mirror
            }
        }
        try? modelContext.save()
    }

    private func purgeSyncedOutboxRows(workspaceId: String) {
        let syncedDesc = FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "synced" }
        )
        if let rows = try? modelContext.fetch(syncedDesc) {
            let scoped = rows.filter { outboxMatchesWorkspace($0, workspaceId: workspaceId) }
            if !scoped.isEmpty {
                for op in scoped { modelContext.delete(op) }
                try? modelContext.save()
            }
        }
    }

    private func outboxConflictCompositeKey(entityType: String, payloadJSON: String) -> String? {
        guard let data = payloadJSON.data(using: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let stuId = obj["student_id"] as? String, !stuId.isEmpty else { return nil }
        if entityType == "attendance_record", let sessId = obj["session_id"] as? String, !sessId.isEmpty {
            return "attendance_record|\(sessId)|\(stuId)"
        }
        if entityType == "recitation_record", let taskId = obj["task_id"] as? String, !taskId.isEmpty {
            return "recitation_record|\(taskId)|\(stuId)"
        }
        return nil
    }

    func purgeResolvedConflictOutboxRows(keepingConflicts: [IOSSyncConflictItem] = [], workspaceId: String? = nil) {
        let targetWsId = workspaceId ?? session.workspaceId
        let conflictDesc = FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "conflict" }
        )
        guard let rows = try? modelContext.fetch(conflictDesc), !rows.isEmpty else { return }
        let keepEntityIds = Set(keepingConflicts.map(\.entityId).filter { !$0.isEmpty })
        let keepOpIds = Set(keepingConflicts.map(\.operationId).filter { !$0.isEmpty })
        var keepCompositeKeys = Set<String>()
        for c in keepingConflicts where !c.localStudentId.isEmpty {
            if !c.localSessionId.isEmpty { keepCompositeKeys.insert("attendance_record|\(c.localSessionId)|\(c.localStudentId)") }
            if !c.localTaskId.isEmpty { keepCompositeKeys.insert("recitation_record|\(c.localTaskId)|\(c.localStudentId)") }
        }
        var deletedAny = false
        for op in rows where outboxMatchesWorkspace(op, workspaceId: targetWsId) {
            if !keepingConflicts.isEmpty {
                if keepOpIds.contains(op.operationId) || keepEntityIds.contains(op.entityId) { continue }
                if let cKey = outboxConflictCompositeKey(entityType: op.entityType, payloadJSON: op.payloadJSON),
                   keepCompositeKeys.contains(cKey) { continue }
            }
            modelContext.delete(op)
            deletedAny = true
        }
        if deletedAny { try? modelContext.save() }
    }

    func manualRetryOutboxSync(refreshAfter: Bool = true) async {
        let activeWorkspaceId = session.workspaceId
        guard !activeWorkspaceId.isEmpty else { return }
        let desc = FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" }
        )
        if let rows = try? modelContext.fetch(desc) {
            var touched = false
            for op in rows where outboxMatchesWorkspace(op, workspaceId: activeWorkspaceId) {
                op.resetBackoffForManualRetry()
                touched = true
            }
            if touched {
                try? modelContext.save()
            }
        }
        await pushPending(refreshAfter: refreshAfter, ignoreBackoff: true)
    }

    func pushPending(using overrideSession: LiveSessionInfo? = nil, refreshAfter: Bool = true, ignoreBackoff: Bool = false) async {
        let activeSession = overrideSession ?? session
        let activeWorkspaceId = activeSession.workspaceId
        guard isWorkspaceStillActive(activeWorkspaceId) else { return }

        while true {
            guard isWorkspaceStillActive(activeWorkspaceId) else { return }

            if let existingTask = pushPendingTask {
                if pushPendingWorkspaceId == activeWorkspaceId {
                    needsAnotherSyncPass = true
                    if refreshAfter {
                        pushNeedsRefreshAfter = true
                    }
                    await existingTask.value
                    return
                } else {
                    existingTask.cancel()
                    await existingTask.value
                    continue
                }
            }

            if SharedOutboxSyncCoordinator.isSyncing {
                while SharedOutboxSyncCoordinator.isSyncing {
                    await SharedOutboxSyncCoordinator.waitUntilIdle()
                }
                continue
            }

            // Synchronously claim the shared outbox sync flag before creating pushPendingTask
            // so BGAppRefreshTask or concurrent callers cannot race into a duplicate push.
            SharedOutboxSyncCoordinator.isSyncing = true
            isSyncing = true
            pushPendingWorkspaceId = activeWorkspaceId
            pushNeedsRefreshAfter = refreshAfter

            let task = Task { @MainActor in
                await executePushPendingLoop(activeSession: activeSession, ignoreBackoff: ignoreBackoff)
            }
            pushPendingTask = task
            await task.value
            return
        }
    }

    private func executePushPendingLoop(activeSession: LiveSessionInfo, ignoreBackoff: Bool = false) async {
        defer {
            isSyncing = false
            SharedOutboxSyncCoordinator.isSyncing = false
            pushPendingTask = nil
            pushPendingWorkspaceId = nil
            pushNeedsRefreshAfter = false
        }

        let activeWorkspaceId = activeSession.workspaceId
        let cursorKey = syncCursorKey(for: activeWorkspaceId)
        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }

        var hadConflict = false
        var hadRejectedOrMalformed = false
        var hadNetworkFailure = false
        var didEmptyPull = false
        var openConflicts = 0

        repeat {
            guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
            var pushedAnyInPass = false
            repeat {
                guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                needsAnotherSyncPass = false
                let pendingDesc = FetchDescriptor<LocalOutboxEntity>(
                    predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" },
                    sortBy: [SortDescriptor(\LocalOutboxEntity.createdAt, order: .forward)]
                )
                let now = Date()
                let fetchedPending = ((try? modelContext.fetch(pendingDesc)) ?? []).filter {
                    outboxMatchesWorkspace($0, workspaceId: activeWorkspaceId)
                        && (ignoreBackoff || $0.isEligibleForRetry(at: now))
                }
                if fetchedPending.isEmpty {
                    if !pushedAnyInPass && !didEmptyPull {
                        didEmptyPull = true
                        let cur = UserDefaults.standard.integer(forKey: cursorKey)
                        if let pulled = try? await LiveIOSClient.pullSyncChanges(session: activeSession, cursor: cur) {
                            guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                            UserDefaults.standard.set(pulled.nextCursor, forKey: cursorKey)
                            if !pulled.changes.isEmpty {
                                persistPulledSyncChanges(pulled.changes)
                            }
                        }
                        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                    }
                    if pushNeedsRefreshAfter {
                        pushNeedsRefreshAfter = false
                        await refreshData(using: activeSession)
                        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                    }
                    if needsAnotherSyncPass { continue }
                    break
                }

                syncState = .syncing
                let orderedOps = fetchedPending.sorted { a, b in
                    let pa = a.entityType == "attendance_session" ? 0 : 1
                    let pb = b.entityType == "attendance_session" ? 0 : 1
                    if pa != pb { return pa < pb }
                    return a.createdAt < b.createdAt
                }
                var validEntries: [(opId: String, dict: [String: Any])] = []
                var malformedCount = 0
                for op in orderedOps {
                    guard let data = op.payloadJSON.data(using: .utf8),
                          let payloadObj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                          let cid = payloadObj["class_id"] as? String,
                          UUID(uuidString: cid) != nil,
                          UUID(uuidString: op.operationId) != nil,
                          UUID(uuidString: op.entityId) != nil else {
                        op.status = "rejected"
                        op.lastErrorMessage = L10n("feature.rejected.op.hint")
                        malformedCount += 1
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
                if malformedCount > 0 {
                    hadRejectedOrMalformed = true
                    try? modelContext.save()
                }
                guard !validEntries.isEmpty else { continue }

                let fetchLiveOutboxByOpId: () -> [String: LocalOutboxEntity] = {
                    let allLive = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>())) ?? []
                    var map: [String: LocalOutboxEntity] = [:]
                    for row in allLive where !row.isDeleted && row.modelContext != nil && outboxMatchesWorkspace(row, workspaceId: activeWorkspaceId) {
                        map[row.operationId] = row
                    }
                    return map
                }

                var completedOpIds = Set<String>()
                do {
                    pushedAnyInPass = true
                    for start in stride(from: 0, to: validEntries.count, by: 50) {
                        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                        let end = min(start + 50, validEntries.count)
                        let chunkEntries = Array(validEntries[start..<end])
                        let bodyData = try JSONSerialization.data(withJSONObject: ["protocol_version": "1.0", "operations": chunkEntries.map(\.dict)])
                        let batch = try await LiveIOSClient.pushOutbox(session: activeSession, bodyData: bodyData)
                        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                        let batchSynced = Set(batch.synced)
                        let batchConflicts = Set(batch.conflicts)
                        let batchRejected = Set(batch.rejected)
                        if !batchConflicts.isEmpty { hadConflict = true }
                        if !batchRejected.isEmpty { hadRejectedOrMalformed = true }
                        let liveByOpId = fetchLiveOutboxByOpId()
                        for entry in chunkEntries {
                            let opId = entry.opId
                            guard let liveOp = liveByOpId[opId], !liveOp.isDeleted, liveOp.modelContext != nil else {
                                if batchSynced.contains(opId) || batchConflicts.contains(opId) || batchRejected.contains(opId) {
                                    completedOpIds.insert(opId)
                                }
                                continue
                            }
                            if batchSynced.contains(opId) {
                                liveOp.status = "synced"
                                completedOpIds.insert(opId)
                                modelContext.delete(liveOp)
                            } else if batchConflicts.contains(opId) {
                                liveOp.status = "conflict"
                                completedOpIds.insert(opId)
                            } else if batchRejected.contains(opId) {
                                liveOp.status = "rejected"
                                liveOp.lastErrorMessage = batch.rejectedReasons[opId]
                                    ?? L10n("feature.rejected.op.hint")
                                completedOpIds.insert(opId)
                            }
                        }
                        try? modelContext.save()
                        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                    }
                    purgeSyncedOutboxRows(workspaceId: activeWorkspaceId)
                } catch is CancellationError {
                    return
                } catch {
                    guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                    let failTime = Date()
                    let errMsg = TCUserFacingError.message(for: error)
                    let liveByOpId = fetchLiveOutboxByOpId()
                    for entry in validEntries where !completedOpIds.contains(entry.opId) {
                        guard let liveOp = liveByOpId[entry.opId], !liveOp.isDeleted, liveOp.modelContext != nil else { continue }
                        if liveOp.status == "pending" || liveOp.status == "failed" {
                            liveOp.recordFailure(errMsg, now: failTime)
                        }
                    }
                    try? modelContext.save()
                    hadNetworkFailure = true
                    needsAnotherSyncPass = false
                    break
                }
            } while needsAnotherSyncPass

            guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
            purgeSyncedOutboxRows(workspaceId: activeWorkspaceId)
            if hadNetworkFailure {
                syncState = .failed
                return
            }
            if pushedAnyInPass {
                let cur = UserDefaults.standard.integer(forKey: cursorKey)
                var pulledChangeCount = 0
                if let pulled = try? await LiveIOSClient.pullSyncChanges(session: activeSession, cursor: cur) {
                    guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                    UserDefaults.standard.set(pulled.nextCursor, forKey: cursorKey)
                    if !pulled.changes.isEmpty {
                        persistPulledSyncChanges(pulled.changes)
                        pulledChangeCount = pulled.changes.count
                    }
                }
                guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                if pulledChangeCount > 0 || pushNeedsRefreshAfter {
                    pushNeedsRefreshAfter = false
                    await refreshData(using: activeSession)
                    guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                }
            }
            if needsAnotherSyncPass { continue }
            if let remoteOpen = try? await LiveIOSClient.fetchSyncOpenConflicts(session: activeSession) {
                guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                openConflicts = remoteOpen
                if remoteOpen == 0 && !hadConflict { purgeResolvedConflictOutboxRows(workspaceId: activeWorkspaceId) }
            } else {
                guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                openConflicts = hadConflict ? 1 : 0
            }
        } while needsAnotherSyncPass
        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
        let pendingRows = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" }
        ))) ?? []
        let rejectedRows = (try? modelContext.fetch(FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "rejected" }
        ))) ?? []
        let remainingPending = pendingRows.filter { outboxMatchesWorkspace($0, workspaceId: activeWorkspaceId) }.count
        let remainingRejected = rejectedRows.filter { outboxMatchesWorkspace($0, workspaceId: activeWorkspaceId) }.count

        openConflictCount = max(openConflicts, hadConflict ? 1 : 0)
        if openConflicts > 0 || hadConflict {
            syncState = .conflict
        } else if remainingRejected > 0 || hadRejectedOrMalformed {
            syncState = .failed
        } else if remainingPending > 0 {
            syncState = .pending
        } else {
            syncState = .synced
        }
    }
}
#endif

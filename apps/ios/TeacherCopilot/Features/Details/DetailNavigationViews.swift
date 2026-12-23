#if canImport(SwiftUI)
import PhotosUI
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

/// Type-safe NavigationStack routes replacing modal `.sheet` stacking on iOS.
enum IOSDetailRoute: Hashable {
    case leaves
    case points(studentId: String?)
    case homework
    case studentProfile(studentId: String)
    case syncConflicts
    case gradingStudio
    case gradingReview(taskId: String)
    case qrLogin
    case notifications
    case schedules
    case grades
    case seatMap
    case wrongQuestions
    case recitations
    case accountSecurity
    case evaluations
}

extension MainAdaptiveView {
    @ViewBuilder
    func detailDestination(for route: IOSDetailRoute) -> some View {
        detailContent(for: route)
    }

    @ViewBuilder
    private func detailContent(for route: IOSDetailRoute) -> some View {
        switch route {
        case .leaves:
            leavesDetailPage
        case .points(let studentId):
            pointsDetailPage(initialStudentId: studentId)
        case .homework:
            homeworkDetailPage
        case .studentProfile(let studentId):
            studentProfileDetailPage(studentId: studentId)
        case .syncConflicts:
            syncConflictsDetailPage
        case .gradingStudio:
            gradingStudioDetailPage
        case .gradingReview(let taskId):
            gradingReviewDetailPage(taskId: taskId)
        case .qrLogin:
            QrLoginScannerView(session: session) { msg in
                if let msg, !msg.isEmpty {
                    toastBanner = msg
                }
            }
        case .notifications:
            NotificationsDetailView(
                session: session,
                onToast: { msg in toastBanner = msg },
                onNavigateCategory: { category in
                    routeFromNotification(category: category)
                },
                onUnreadCountChanged: { count in
                    unreadNotificationCount = count
                }
            )
        case .schedules:
            SchedulesDetailView(
                session: session,
                classId: activeClass?.id,
                className: activeClass?.name ?? L10n("dash.my.classes"),
                onToast: { msg in toastBanner = msg }
            )
        case .grades:
            GradesDetailView(
                session: session,
                classId: activeClass?.id,
                className: activeClass?.name ?? L10n("dash.my.classes"),
                initialExams: examsList,
                onSelectStudent: { sid in
                    pushDetail(.studentProfile(studentId: sid))
                },
                onOpenWrongQuestions: {
                    pushDetail(.wrongQuestions)
                },
                onOpenEvaluations: {
                    pushDetail(.evaluations)
                }
            )
        case .seatMap:
            SeatMapPatrolView(
                session: session,
                classId: activeClass?.id,
                className: activeClass?.name ?? L10n("dash.my.classes"),
                fallbackStudents: activeStudents.map { ($0.id, $0.name) },
                onOpenProfile: { sid in pushDetail(.studentProfile(studentId: sid)) },
                onToast: { msg in toastBanner = msg },
                onOfflineQueued: {
                    syncState = .pending
                    BackgroundOutboxSyncScheduler.scheduleIfNeeded()
                }
            )
        case .wrongQuestions:
            WrongQuestionsDetailView(
                session: session,
                classId: activeClass?.id,
                className: activeClass?.name ?? L10n("dash.my.classes"),
                onToast: { msg in toastBanner = msg },
                onOpenHomework: { pushDetail(.homework) }
            )
        case .recitations:
            RecitationCheckinView(
                session: session,
                classId: activeClass?.id,
                className: activeClass?.name ?? L10n("dash.my.classes"),
                students: activeStudents.map { ($0.id, $0.name, $0.studentNo) },
                onToast: { msg in toastBanner = msg },
                onOfflineQueued: {
                    syncState = .pending
                    BackgroundOutboxSyncScheduler.scheduleIfNeeded()
                }
            )
        case .accountSecurity:
            AccountSecurityView(
                session: session,
                onSessionUpdated: onSessionUpdated,
                onToast: { msg in toastBanner = msg }
            )
        case .evaluations:
            EvaluationDetailView(
                session: session,
                classId: activeClass?.id,
                className: activeClass?.name ?? L10n("dash.my.classes"),
                students: activeStudents.map { ($0.id, $0.name, $0.studentNo) },
                onToast: { msg in toastBanner = msg },
                onHaptic: { triggerHaptic() }
            )
        }
    }

    private func routeFromNotification(category: String) {
        switch category.lowercased() {
        case "ai", "ai_task", "grading":
            navPath = NavigationPath()
            selectedSection = .tasks
        case "homework":
            pushDetail(.homework)
        case "leave":
            pushDetail(.leaves)
        case "sync":
            pushDetail(.syncConflicts)
        default:
            break
        }
    }

    var leavesDetailPage: some View {
        LeavesDetailView(
            session: session,
            classId: activeClass?.id,
            students: activeStudents.map { ($0.id, $0.name, $0.studentNo) },
            leavesList: $leavesList,
            actingLeaveIds: $actingLeaveIds,
            dashboardOverview: $dashboardOverview,
            onToast: { msg in toastBanner = msg },
            onHaptic: { triggerHaptic() }
        )
    }

    func pointsDetailPage(initialStudentId: String?) -> some View {
        PointsAwardView(
            session: session,
            classId: activeClass?.id,
            students: activeStudents.map { ($0.id, $0.name, $0.studentNo) },
            initialStudentId: initialStudentId,
            selectedStudentId: $selectedPointStudentId,
            selectedDelta: $selectedPointDelta,
            selectedReasonIdx: $selectedPointReasonIdx,
            onSuccess: { msg in
                toastBanner = msg
                triggerHaptic()
            },
            onError: { err in
                toastBanner = err
            },
            onOfflineQueued: {
                syncState = .pending
                BackgroundOutboxSyncScheduler.scheduleIfNeeded()
            }
        )
        .navigationTitle(L10n("dash.points"))
        .navigationBarTitleDisplayMode(.inline)
    }

    var homeworkDetailPage: some View {
        IOSHomeworkDetailPageWrapper(
            session: session,
            classId: activeClass?.id,
            homeworks: $homeworkList,
            remindingIds: $remindingHomeworkIds,
            onToast: { msg in toastBanner = msg },
            onHaptic: { triggerHaptic() }
        )
    }

    func studentProfileDetailPage(studentId: String) -> some View {
        IOSStudentProfilePageWrapper(
            studentId: studentId,
            classId: activeClass?.id,
            session: session,
            onQuickPoints: { sid in
                pushDetail(.points(studentId: sid))
            },
            onGuardianSaved: {
                toastBanner = L10n("guardian.saved")
                triggerHaptic()
            },
            onToast: { msg in
                toastBanner = msg
            },
            onOfflineQueued: {
                syncState = .pending
                BackgroundOutboxSyncScheduler.scheduleIfNeeded()
            }
        )
    }

    var syncConflictsDetailPage: some View {
        IOSSyncConflictsSheet(
            pendingCount: pendingOps.count,
            pendingOps: pendingOps,
            conflicts: syncConflicts,
            rejectedOps: rejectedOps,
            isSyncing: isSyncing,
            resolvingConflictIds: resolvingConflictIds,
            onRetrySync: {
                guard !isSyncing else { return }
                let targetWsId = session.workspaceId
                Task {
                    await manualRetryOutboxSync(refreshAfter: true)
                    guard !Task.isCancelled, session.workspaceId == targetWsId else { return }
                    if let fetched = try? await LiveIOSClient.fetchSyncConflicts(session: session) {
                        guard !Task.isCancelled, session.workspaceId == targetWsId else { return }
                        syncConflicts = fetched
                        purgeResolvedConflictOutboxRows(keepingConflicts: fetched)
                    }
                }
            },
            onResolve: { cid, strategy in
                guard !resolvingConflictIds.contains(cid) else { return }
                resolvingConflictIds.insert(cid)
                let targetWsId = session.workspaceId
                Task {
                    defer { resolvingConflictIds.remove(cid) }
                    do {
                        try await LiveIOSClient.resolveSyncConflict(session: session, conflictId: cid, strategy: strategy)
                        guard !Task.isCancelled, session.workspaceId == targetWsId else { return }
                        if let fetched = try? await LiveIOSClient.fetchSyncConflicts(session: session) {
                            guard !Task.isCancelled, session.workspaceId == targetWsId else { return }
                            syncConflicts = fetched
                            purgeResolvedConflictOutboxRows(keepingConflicts: fetched)
                        } else {
                            syncConflicts.removeAll { $0.id == cid }
                            purgeResolvedConflictOutboxRows(keepingConflicts: syncConflicts)
                        }
                        if syncConflicts.isEmpty && pendingOps.isEmpty && rejectedOps.isEmpty {
                            syncState = .synced
                        }
                        openConflictCount = syncConflicts.count
                        triggerHaptic()
                    } catch is CancellationError {
                        return
                    } catch {
                        toastBanner = TCUserFacingError.message(for: error)
                    }
                }
            },
            onDiscardRejected: { op in
                modelContext.delete(op)
                try? modelContext.save()
                if rejectedOps.count <= 1 && pendingOps.isEmpty && syncConflicts.isEmpty {
                    syncState = .synced
                }
            },
            embeddedInNavigation: true
        )
        .navigationTitle(L10n("profile.offline_cache_title"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: session.workspaceId) {
            let targetWsId = session.workspaceId
            if let fetched = try? await LiveIOSClient.fetchSyncConflicts(session: session) {
                guard !Task.isCancelled, session.workspaceId == targetWsId else { return }
                syncConflicts = fetched
                purgeResolvedConflictOutboxRows(keepingConflicts: fetched)
            }
        }
    }
}

private struct IOSHomeworkDetailPageWrapper: View {
    let session: LiveSessionInfo
    let classId: String?
    @Binding var homeworks: [IOSHomeworkItem]
    @Binding var remindingIds: Set<String>
    let onToast: (String) -> Void
    let onHaptic: () -> Void

    @State private var remindResult: IOSHomeworkRemindResult? = nil
    @State private var statsByHomeworkId: [String: LiveIOSClient.HomeworkStatsDTO] = [:]
    @State private var selectedHomework: IOSHomeworkItem? = nil
    @State private var pendingRemindHomeworkId: String? = nil
    @State private var showCreateSheet: Bool = false
    @State private var loading: Bool = true
    @State private var loadError: String? = nil

    private func triggerRemind(_ hwId: String) {
        guard !remindingIds.contains(hwId) else { return }
        remindingIds.insert(hwId)
        Task {
            defer { remindingIds.remove(hwId) }
            do {
                let result = try await LiveIOSClient.remindHomework(session: session, homeworkId: hwId)
                onHaptic()
                if !result.draftNotice.isEmpty {
                    remindResult = result
                } else {
                    onToast(
                        result.unsubmittedCount > 0
                            ? L10n("tasks.generated.reminder.for.student", result.unsubmittedCount)
                            : L10n("tasks.all.students.submitted")
                    )
                }
            } catch {
                onToast(TCUserFacingError.message(for: error))
            }
        }
    }

    private func reloadHomeworksAndStats() async {
        loadError = nil
        guard let cid = classId, !cid.isEmpty else {
            homeworks = []
            statsByHomeworkId = [:]
            loading = false
            return
        }
        loading = true
        do {
            let fetched = try await LiveIOSClient.fetchHomeworks(session: session, classId: cid)
            guard !Task.isCancelled, classId == cid else { return }
            homeworks = fetched
            let activeSession = session
            var newStats: [String: LiveIOSClient.HomeworkStatsDTO] = [:]
            await withTaskGroup(of: (String, LiveIOSClient.HomeworkStatsDTO?).self) { group in
                for hw in fetched.prefix(20) {
                    group.addTask {
                        let st = try? await LiveIOSClient.getHomeworkStats(session: activeSession, homeworkId: hw.id)
                        return (hw.id, st)
                    }
                }
                for await (hwId, st) in group {
                    if let st { newStats[hwId] = st }
                }
            }
            guard !Task.isCancelled, classId == cid else { return }
            statsByHomeworkId = newStats
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, classId == cid else { return }
            loadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled, classId == cid else { return }
        loading = false
    }

    var body: some View {
        Group {
            if loading && homeworks.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let err = loadError, homeworks.isEmpty {
                TCErrorRetryCardView(message: err) {
                    Task { await reloadHomeworksAndStats() }
                }
            } else {
                IOSHomeworkReminderSheet(
                    homeworks: homeworks,
                    statsByHomeworkId: statsByHomeworkId,
                    remindingIds: remindingIds,
                    onSelectHomework: { hw in
                        selectedHomework = hw
                    },
                    onRemind: { hwId in
                        triggerRemind(hwId)
                    },
                    embeddedInNavigation: true
                )
            }
        }
        .navigationTitle(L10n("dash.homework"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    showCreateSheet = true
                } label: {
                    Image(systemName: "plus")
                }
                .disabled(classId == nil || classId?.isEmpty == true)
                .accessibilityLabel(L10n("homework.create.title"))
            }
        }
        .refreshable {
            await reloadHomeworksAndStats()
        }
        .sheet(isPresented: $showCreateSheet) {
            if let cid = classId, !cid.isEmpty {
                IOSHomeworkCreateSheet(
                    session: session,
                    classId: cid,
                    onCreated: {
                        onHaptic()
                        Task { await reloadHomeworksAndStats() }
                    },
                    onToast: onToast
                )
            }
        }
        .sheet(item: $selectedHomework, onDismiss: {
            if let hwId = pendingRemindHomeworkId {
                pendingRemindHomeworkId = nil
                triggerRemind(hwId)
            }
        }) { hw in
            IOSHomeworkCheckinSheet(
                session: session,
                homework: hw,
                onSaved: { updatedStats in
                    if let updatedStats {
                        statsByHomeworkId[hw.id] = updatedStats
                    }
                    onHaptic()
                },
                onRemind: { hwId in
                    pendingRemindHomeworkId = hwId
                    selectedHomework = nil
                },
                onToast: onToast
            )
        }
        .sheet(item: $remindResult) { res in
            NavigationStack {
                List {
                    Section {
                        Text(
                            res.unsubmittedCount > 0
                                ? L10n("tasks.generated.reminder.for.student", res.unsubmittedCount)
                                : L10n("tasks.all.students.submitted")
                        )
                        .font(.subheadline.weight(.semibold))
                        if !res.unsubmittedStudents.isEmpty {
                            Text(res.unsubmittedStudents.joined(separator: ", "))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                    Section(L10n("homework.remind.draft.title")) {
                        Text(res.draftNotice)
                            .font(.body)
                            .textSelection(.enabled)
                    }
                    Section {
                        Button {
                            #if canImport(UIKit)
                            UIPasteboard.general.string = res.draftNotice
                            #endif
                            onToast(L10n("homework.remind.copied"))
                        } label: {
                            Label(L10n("homework.remind.copy"), systemImage: "doc.on.doc")
                                .frame(maxWidth: .infinity, alignment: .center)
                        }
                        .buttonStyle(.borderedProminent)

                        ShareLink(item: res.draftNotice) {
                            Label(L10n("ai.export.share"), systemImage: "square.and.arrow.up")
                                .frame(maxWidth: .infinity, alignment: .center)
                        }
                        .buttonStyle(.bordered)
                    }
                }
                .listStyle(.insetGrouped)
                .navigationTitle(L10n("homework.remind.sheet.title"))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(L10n("feature.close")) { remindResult = nil }
                    }
                }
            }
        }
        .task(id: classId) {
            await reloadHomeworksAndStats()
        }
    }
}
#endif

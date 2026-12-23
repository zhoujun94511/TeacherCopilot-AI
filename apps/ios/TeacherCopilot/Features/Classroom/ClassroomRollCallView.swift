#if canImport(SwiftUI)
import CryptoKit
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

extension MainAdaptiveView {
    var rollCallPeriodOptions: [String] {
        [
            L10n("rollcall.period.morning"),
            L10n("rollcall.period.num", 1),
            L10n("rollcall.period.num", 2),
            L10n("rollcall.period.num", 3),
            L10n("rollcall.period.num", 4),
            L10n("rollcall.period.num", 5),
            L10n("rollcall.period.num", 6),
            L10n("rollcall.period.num", 7),
            L10n("rollcall.period.num", 8),
            L10n("rollcall.period.evening"),
            L10n("rollcall.period.quick"),
        ]
    }

    var effectiveRollCallPeriod: String {
        let trimmed = selectedRollCallPeriod.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? L10n("rollcall.period.num", 1) : trimmed
    }

    var classroomRollCallView: some View {
        let counts = attendanceCounts()
        let pCnt = counts.present
        let lCnt = counts.late
        let lvCnt = counts.leave
        let eCnt = counts.earlyLeave
        let aCnt = counts.absent
        let totalCnt = max(1, rollCallStudents.count)
        return VStack(spacing: 0) {
            topSyncStatusBanner
            // Period selector + Stitch I05 Segmented Visual Attendance Bar + Counters
            VStack(spacing: 8) {
                HStack(spacing: 8) {
                    Menu {
                        ForEach(rollCallPeriodOptions, id: \.self) { label in
                            Button {
                                guard effectiveRollCallPeriod != label else { return }
                                if !dirtyRollCallStudentIds.isEmpty {
                                    pendingRollCallPeriodSwitch = label
                                } else {
                                    applyRollCallPeriodSwitch(to: label)
                                }
                            } label: {
                                if effectiveRollCallPeriod == label {
                                    Label(label, systemImage: "checkmark")
                                } else {
                                    Text(label)
                                }
                            }
                        }
                    } label: {
                        HStack(spacing: 4) {
                            Image(systemName: "clock")
                                .font(.caption)
                            Text("\(L10n("rollcall.period.label")): \(effectiveRollCallPeriod)")
                                .font(.caption.weight(.semibold))
                                .lineLimit(1)
                            Image(systemName: "chevron.down")
                                .font(.caption2.weight(.semibold))
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 5)
                        .background(cobaltInk.opacity(0.12), in: Capsule())
                        .foregroundStyle(cobaltInk)
                    }
                    Spacer()
                    Text(Self.isoDateFormatter.string(from: Date()))
                        .font(.caption.monospacedDigit())
                        .foregroundStyle(.secondary)
                }

                if !rollCallStudents.isEmpty {
                    GeometryReader { geo in
                        let w = geo.size.width
                        HStack(spacing: 2) {
                            if pCnt > 0 {
                                AttendanceOption.present.tint
                                    .frame(width: max(4, w * CGFloat(pCnt) / CGFloat(totalCnt)))
                            }
                            if lCnt > 0 {
                                AttendanceOption.late.tint
                                    .frame(width: max(4, w * CGFloat(lCnt) / CGFloat(totalCnt)))
                            }
                            if lvCnt > 0 {
                                AttendanceOption.leave.tint
                                    .frame(width: max(4, w * CGFloat(lvCnt) / CGFloat(totalCnt)))
                            }
                            if eCnt > 0 {
                                AttendanceOption.earlyLeave.tint
                                    .frame(width: max(4, w * CGFloat(eCnt) / CGFloat(totalCnt)))
                            }
                            if aCnt > 0 {
                                AttendanceOption.absent.tint
                                    .frame(width: max(4, w * CGFloat(aCnt) / CGFloat(totalCnt)))
                            }
                        }
                        .clipShape(Capsule())
                    }
                    .frame(height: 7)
                }

                HStack(spacing: 8) {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 10) {
                            animatedCounter(L10n("rollcall.present"), count: pCnt, color: AttendanceOption.present.tint)
                            animatedCounter(L10n("rollcall.late"), count: lCnt, color: AttendanceOption.late.tint)
                            animatedCounter(L10n("rollcall.leave"), count: lvCnt, color: AttendanceOption.leave.tint)
                            animatedCounter(L10n("rollcall.early_leave"), count: eCnt, color: AttendanceOption.earlyLeave.tint)
                            animatedCounter(L10n("rollcall.absent"), count: aCnt, color: AttendanceOption.absent.tint)
                        }
                    }
                    Button {
                        triggerHaptic()
                        withAnimation(.spring(response: 0.3, dampingFraction: 0.78)) {
                            for stu in rollCallStudents {
                                if statuses[stu.id] != .leave {
                                    statuses[stu.id] = .present
                                    dirtyRollCallStudentIds.insert(stu.id)
                                }
                            }
                        }
                    } label: {
                        Text(L10n("rollcall.all"))
                            .font(.caption.weight(.semibold))
                            .lineLimit(1)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .fixedSize(horizontal: true, vertical: false)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .background(Color(.secondarySystemGroupedBackground))

            List {
                if filteredRollCallStudents.isEmpty {
                    Text(L10n("rollcall.no.students.in.this"))
                        .foregroundStyle(.secondary)
                } else {
                    ForEach(filteredRollCallStudents, id: \.id) { stu in
                        IOSRollCallStudentRow(
                            studentName: stu.name,
                            studentNo: stu.studentNo,
                            selectedStatus: statuses[stu.id] ?? .present,
                            isEN: isEN,
                            onTapStudent: {
                                pushDetail(.studentProfile(studentId: stu.id))
                            },
                            onSelectStatus: { opt in
                                triggerHaptic()
                                withAnimation(.spring(response: 0.25, dampingFraction: 0.75)) {
                                    statuses[stu.id] = opt
                                    dirtyRollCallStudentIds.insert(stu.id)
                                }
                            }
                        )
                    }
                }
            }
            .listStyle(.plain)
            .scrollDismissesKeyboard(.immediately)
            .searchable(text: $searchText, prompt: L10n("rollcall.search.name.or.id"))

            // Docked bottom submit bar
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(L10n("rollcall.checked", rollCallStudents.count))
                        .font(.subheadline.weight(.semibold))
                        .monospacedDigit()
                    Text(L10n("rollcall.present.other", pCnt, rollCallStudents.count - pCnt))
                        .font(.caption)
                        .monospacedDigit()
                        .foregroundStyle(.secondary)
                }
                Spacer()
                Button {
                    triggerHaptic()
                    submitOfflineRollCall()
                } label: {
                    Label(isSubmittingRollCall ? L10n("rollcall.submitting") : L10n("rollcall.submit"), systemImage: "checkmark")
                        .font(.subheadline.weight(.semibold))
                        .padding(.horizontal, 16)
                        .padding(.vertical, 10)
                }
                .buttonStyle(.borderedProminent)
                .disabled(isSubmittingRollCall || activeClass == nil || rollCallStudents.isEmpty)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .background(.bar)
        }
        .onAppear {
            applyApprovedLeavesToStatuses()
        }
        .task(id: "\(session.workspaceId)|\(activeClass?.id ?? "")|\(effectiveRollCallPeriod)") {
            await hydrateRollCallForCurrentPeriod()
        }
        .onChange(of: leavesList.count) { _, _ in
            applyApprovedLeavesToStatuses()
        }
        .onChange(of: rollCallStudents.count) { _, _ in
            applyApprovedLeavesToStatuses()
        }
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarLeading) {
                if !classes.isEmpty {
                    Menu {
                        ForEach(classes, id: \.id) { cls in
                            Button {
                                Task { await switchClass(cls.id) }
                            } label: {
                                Label(cls.name, systemImage: activeClass?.id == cls.id ? "checkmark" : "")
                            }
                        }
                    } label: {
                        HStack(spacing: 4) {
                            Text(activeClass?.name ?? L10n("rollcall.roll.call"))
                                .font(.headline.bold())
                                .foregroundStyle(.primary)
                            Image(systemName: "chevron.down")
                                .font(.caption.weight(.bold))
                                .foregroundStyle(.secondary)
                        }
                    }
                } else {
                    Text(L10n("rollcall.roll.call"))
                        .font(.headline.bold())
                }
            }
            ToolbarItem(placement: .topBarTrailing) {
                HStack(spacing: 12) {
                    Button {
                        showAttendanceHistorySheet = true
                    } label: {
                        Image(systemName: "clock.arrow.circlepath")
                    }
                    .disabled(activeClass == nil)
                    .accessibilityLabel(L10n("rollcall.history.title"))
                    Button {
                        pushDetail(.recitations)
                    } label: {
                        Image(systemName: "book.closed")
                    }
                    .accessibilityLabel(L10n("recitation.title"))
                    Button {
                        pushDetail(.seatMap)
                    } label: {
                        Image(systemName: "square.grid.3x3.topleft.filled")
                    }
                    .accessibilityLabel(L10n("seat.map.title"))
                    syncToolbarButton
                }
            }
        }
        .sheet(isPresented: $showAttendanceHistorySheet) {
            if let cls = activeClass {
                IOSAttendanceHistorySheet(
                    session: session,
                    classId: cls.id,
                    className: cls.name
                )
            }
        }
        .alert(
            L10n("rollcall.switch.period.confirm.title"),
            isPresented: Binding(
                get: { pendingRollCallPeriodSwitch != nil },
                set: { if !$0 { pendingRollCallPeriodSwitch = nil } }
            ),
            presenting: pendingRollCallPeriodSwitch
        ) { nextPeriod in
            Button(L10n("action.cancel"), role: .cancel) {
                pendingRollCallPeriodSwitch = nil
            }
            Button(L10n("rollcall.switch.period.discard"), role: .destructive) {
                pendingRollCallPeriodSwitch = nil
                applyRollCallPeriodSwitch(to: nextPeriod)
            }
        } message: { _ in
            Text(L10n("rollcall.switch.period.confirm.msg", dirtyRollCallStudentIds.count))
        }
    }

    private func applyRollCallPeriodSwitch(to label: String) {
        selectedRollCallPeriod = label
        statuses = [:]
        remarks = [:]
        rollCallSessionVersion = 0
        rollCallRecordVersions = [:]
        rollCallRecordIds = [:]
        dirtyRollCallStudentIds = []
        activeRollCallSessionId = nil
        activeRollCallPeriodKey = ""
    }


    func animatedCounter(_ label: String, count: Int, color: Color) -> some View {
        HStack(spacing: 3) {
            Text(label)
                .font(.caption)
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
            Text("\(count)")
                .font(.caption.bold())
                .monospacedDigit()
                .foregroundStyle(color)
                .contentTransition(.numericText())
        }
        .fixedSize(horizontal: true, vertical: false)
    }

    func attendanceCounts() -> (present: Int, late: Int, leave: Int, earlyLeave: Int, absent: Int) {
        var present = 0
        var late = 0
        var leave = 0
        var earlyLeave = 0
        var absent = 0
        for stu in rollCallStudents {
            switch statuses[stu.id] ?? .present {
            case .present: present += 1
            case .late: late += 1
            case .leave: leave += 1
            case .earlyLeave: earlyLeave += 1
            case .absent: absent += 1
            }
        }
        return (present, late, leave, earlyLeave, absent)
    }

    private static let isoDateFormatter: DateFormatter = {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    static func deterministicRollCallSessionUUID(
        workspaceId: String,
        classId: String,
        date: String,
        periodLabel: String
    ) -> String {
        let seed = "tc-rollcall-v1|\(workspaceId)|\(classId)|\(date)|\(periodLabel)"
        var bytes = Array(SHA256.hash(data: Data(seed.utf8)).prefix(16))
        bytes[6] = (bytes[6] & 0x0F) | 0x50
        bytes[8] = (bytes[8] & 0x3F) | 0x80
        let uuid = uuid_t(
            bytes[0], bytes[1], bytes[2], bytes[3],
            bytes[4], bytes[5], bytes[6], bytes[7],
            bytes[8], bytes[9], bytes[10], bytes[11],
            bytes[12], bytes[13], bytes[14], bytes[15]
        )
        return UUID(uuid: uuid).uuidString.lowercased()
    }

    private func hydrateRollCallFromLocalOutbox(sessionId: String, workspaceId: String) {
        let desc = FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" },
            sortBy: [SortDescriptor(\LocalOutboxEntity.createdAt, order: .forward)]
        )
        guard let rows = try? modelContext.fetch(desc) else { return }
        for op in rows where op.workspaceId == workspaceId && op.entityType == "attendance_record" {
            guard let data = op.payloadJSON.data(using: .utf8),
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  (obj["session_id"] as? String) == sessionId,
                  let sid = obj["student_id"] as? String, !sid.isEmpty else { continue }
            if !dirtyRollCallStudentIds.contains(sid),
               let rawStatus = obj["status"] as? String,
               let parsed = AttendanceOption(rawValue: rawStatus) {
                statuses[sid] = parsed
            }
            if let rem = obj["remark"] as? String, !rem.isEmpty {
                remarks[sid] = rem
            }
        }
    }

    func hydrateRollCallForCurrentPeriod() async {
        guard let cls = activeClass else { return }
        rollCallHydrateSeq &+= 1
        let mySeq = rollCallHydrateSeq
        let wsId = session.workspaceId
        let today = Self.isoDateFormatter.string(from: Date())
        let periodLabel = effectiveRollCallPeriod
        let periodKey = "\(cls.id)_\(today)_\(periodLabel)"
        let currentSession = session

        if activeRollCallPeriodKey != periodKey {
            statuses = [:]
            remarks = [:]
            rollCallSessionVersion = 0
            rollCallRecordVersions = [:]
            rollCallRecordIds = [:]
            dirtyRollCallStudentIds = []
            activeRollCallSessionId = nil
            activeRollCallDate = today
            activeRollCallPeriodKey = periodKey
        }

        let deterministicId = Self.deterministicRollCallSessionUUID(
            workspaceId: wsId,
            classId: cls.id,
            date: today,
            periodLabel: periodLabel
        )

        if !wasNetworkOffline,
           let remoteSessions = try? await LiveIOSClient.listAttendanceSessions(session: currentSession, classId: cls.id) {
            guard !Task.isCancelled,
                  mySeq == rollCallHydrateSeq,
                  activeClass?.id == cls.id,
                  effectiveRollCallPeriod == periodLabel,
                  isWorkspaceStillActive(wsId) else { return }
            let samePeriod = remoteSessions.filter {
                $0.sessionDate == today && $0.periodLabel == periodLabel
            }
            if let matched = samePeriod.first(where: { $0.status != "locked" }) ?? samePeriod.first {
                activeRollCallSessionId = matched.id
                activeRollCallDate = today
                activeRollCallPeriodKey = periodKey
                rollCallSessionVersion = matched.version
                if let remoteRecords = try? await LiveIOSClient.listAttendanceRecords(session: currentSession, sessionId: matched.id) {
                    guard !Task.isCancelled,
                          mySeq == rollCallHydrateSeq,
                          activeClass?.id == cls.id,
                          effectiveRollCallPeriod == periodLabel,
                          isWorkspaceStillActive(wsId) else { return }
                    for rec in remoteRecords {
                        if !dirtyRollCallStudentIds.contains(rec.studentId) {
                            statuses[rec.studentId] = AttendanceOption(rawValue: rec.status) ?? .present
                        }
                        if !rec.remark.isEmpty {
                            remarks[rec.studentId] = rec.remark
                        }
                        rollCallRecordVersions[rec.studentId] = rec.version
                        if !rec.recordId.isEmpty {
                            rollCallRecordIds[rec.studentId] = rec.recordId
                        }
                    }
                }
                hydrateRollCallFromLocalOutbox(sessionId: matched.id, workspaceId: wsId)
                applyApprovedLeavesToStatuses()
                return
            }
        }

        guard !Task.isCancelled,
              mySeq == rollCallHydrateSeq,
              activeClass?.id == cls.id,
              effectiveRollCallPeriod == periodLabel,
              isWorkspaceStillActive(wsId) else { return }
        hydrateRollCallFromLocalOutbox(sessionId: deterministicId, workspaceId: wsId)
        applyApprovedLeavesToStatuses()
    }

    private func replacePendingRollCallOutbox(sessionId: String, workspaceId: String) {
        let desc = FetchDescriptor<LocalOutboxEntity>(
            predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" }
        )
        guard let existing = try? modelContext.fetch(desc) else { return }
        for op in existing where op.workspaceId == workspaceId {
            if op.entityType == "attendance_session" && op.entityId == sessionId {
                modelContext.delete(op)
            } else if op.entityType == "attendance_record",
                      let data = op.payloadJSON.data(using: .utf8),
                      let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      (obj["session_id"] as? String) == sessionId {
                modelContext.delete(op)
            }
        }
    }

    func submitOfflineRollCall() {
        guard !isSubmittingRollCall, let cls = activeClass else { return }
        isSubmittingRollCall = true
        let today = Self.isoDateFormatter.string(from: Date())
        let periodLabel = effectiveRollCallPeriod
        let periodKey = "\(cls.id)_\(today)_\(periodLabel)"
        let activeWorkspaceId = session.workspaceId
        let currentSession = session
        let currentStudents = rollCallStudents
        let currentStatuses = statuses
        let currentRemarks = remarks
        let cachedSessionId: String? = (activeRollCallDate == today && activeRollCallPeriodKey == periodKey)
            ? activeRollCallSessionId
            : nil
        let currentSessionVersion = cachedSessionId != nil ? rollCallSessionVersion : 0
        let capturedRecordVersions = cachedSessionId != nil ? rollCallRecordVersions : [:]
        let capturedRecordIds = cachedSessionId != nil ? rollCallRecordIds : [:]
        let currentLeaves = leavesList
        let isOffline = wasNetworkOffline

        Task {
            defer { isSubmittingRollCall = false }
            let approvedLeaveIds = approvedLeaveStudentIdsToday(from: currentLeaves)
            var fallbackExistingSessionId: String? = cachedSessionId
            var fallbackSessionBaseVersion: Int = cachedSessionId != nil ? currentSessionVersion : 0
            var currentRecordVersions = capturedRecordVersions
            var currentRecordIds = capturedRecordIds
            var failedOnlineTransiently = false
            var putSucceeded = false

            // When online, check for an existing server session for today + selected period.
            // Update existing sessions directly via REST PUT+POST to avoid baseVersion:0 VERSION_CONFLICT storms.
            if !isOffline {
                var existingServerSessionId: String? = nil
                var existingServerVersion: Int = currentSessionVersion
                var isLockedOnServer = false

                if let remoteSessions = try? await LiveIOSClient.listAttendanceSessions(session: currentSession, classId: cls.id) {
                    let samePeriod = remoteSessions.filter {
                        $0.sessionDate == today && $0.periodLabel == periodLabel
                    }
                    if let editable = samePeriod.first(where: { $0.status != "locked" }) {
                        existingServerSessionId = editable.id
                        existingServerVersion = editable.version
                        if editable.id != cachedSessionId {
                            currentRecordVersions = [:]
                            currentRecordIds = [:]
                        }
                    } else if samePeriod.contains(where: { $0.status == "locked" }) {
                        isLockedOnServer = true
                    } else {
                        fallbackExistingSessionId = nil
                        fallbackSessionBaseVersion = 0
                        currentRecordVersions = [:]
                        currentRecordIds = [:]
                    }
                } else if let cached = cachedSessionId {
                    existingServerSessionId = cached
                    existingServerVersion = currentSessionVersion
                }

                guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                if isLockedOnServer {
                    toastBanner = L10n("rollcall.session.locked")
                    return
                }

                if let targetSessionId = existingServerSessionId {
                    let records: [(studentId: String, status: String, remark: String?)] = currentStudents.map { stu in
                        let isOnApprovedLeave = approvedLeaveIds.contains(stu.id)
                        let chosenStatus = currentStatuses[stu.id] ?? (isOnApprovedLeave ? .leave : .present)
                        let preservedRemark = currentRemarks[stu.id]?.trimmingCharacters(in: .whitespacesAndNewlines)
                        let nonEmptyRemark = (preservedRemark?.isEmpty == false) ? preservedRemark : nil
                        return (stu.id, chosenStatus.rawValue, nonEmptyRemark)
                    }
                    do {
                        try await LiveIOSClient.upsertAttendanceRecords(
                            session: currentSession,
                            sessionId: targetSessionId,
                            records: records
                        )
                        putSucceeded = true
                        if isWorkspaceStillActive(activeWorkspaceId)
                            && activeClass?.id == cls.id
                            && effectiveRollCallPeriod == periodLabel {
                            activeRollCallSessionId = targetSessionId
                            activeRollCallDate = today
                            activeRollCallPeriodKey = periodKey
                            rollCallSessionVersion = existingServerVersion
                            for stu in currentStudents {
                                let nextVer = (currentRecordVersions[stu.id] ?? 0) + 1
                                currentRecordVersions[stu.id] = nextVer
                                rollCallRecordVersions[stu.id] = max(rollCallRecordVersions[stu.id] ?? 0, nextVer)
                            }
                        }
                        let submitted = try await LiveIOSClient.submitAttendanceSession(
                            session: currentSession,
                            sessionId: targetSessionId
                        )
                        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                        activeRollCallSessionId = targetSessionId
                        activeRollCallDate = today
                        activeRollCallPeriodKey = periodKey
                        rollCallSessionVersion = submitted.version
                        dirtyRollCallStudentIds = []
                        if let freshRecs = try? await LiveIOSClient.listAttendanceRecords(session: currentSession, sessionId: targetSessionId),
                           !Task.isCancelled,
                           activeClass?.id == cls.id,
                           activeRollCallSessionId == targetSessionId {
                            for rec in freshRecs {
                                rollCallRecordVersions[rec.studentId] = rec.version
                                if !rec.recordId.isEmpty { rollCallRecordIds[rec.studentId] = rec.recordId }
                            }
                        }
                        toastBanner = L10n("rollcall.saved.synced")
                        return
                    } catch is CancellationError {
                        return
                    } catch {
                        guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                        let nsErr = error as NSError
                        if nsErr.domain == "TeacherCopilotAPI" && nsErr.code == 409 {
                            toastBanner = L10n("rollcall.session.locked")
                            return
                        }
                        let isNonRetryableClientError = (nsErr.domain == "TeacherCopilotAPI" && (400...499).contains(nsErr.code))
                            || ((error as? URLError)?.code == .userAuthenticationRequired)
                        if isNonRetryableClientError {
                            toastBanner = TCUserFacingError.message(for: error)
                            return
                        }
                        // Transient network/server failure: fall back cleanly to outbox with real baseVersion
                        fallbackExistingSessionId = targetSessionId
                        fallbackSessionBaseVersion = existingServerVersion
                        failedOnlineTransiently = true
                    }
                }
            }

            guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }

            // Deterministic UUID per (workspace, class, date, period) prevents duplicate server sessions on repeated offline taps
            let targetSessionId = fallbackExistingSessionId
                ?? Self.deterministicRollCallSessionUUID(
                    workspaceId: activeWorkspaceId,
                    classId: cls.id,
                    date: today,
                    periodLabel: periodLabel
                )
            replacePendingRollCallOutbox(sessionId: targetSessionId, workspaceId: activeWorkspaceId)

            var sessionOpId: String? = nil
            let sessionPayload: [String: Any] = [
                "class_id": cls.id,
                "session_date": today,
                "period_label": periodLabel,
            ]
            if let jsonData = try? JSONSerialization.data(withJSONObject: sessionPayload),
               let jsonStr = String(data: jsonData, encoding: .utf8) {
                let opId = UUID().uuidString.lowercased()
                sessionOpId = opId
                modelContext.insert(LocalOutboxEntity(
                    operationId: opId,
                    entityType: "attendance_session",
                    entityId: targetSessionId,
                    operationType: "submit",
                    payloadJSON: jsonStr,
                    baseVersion: fallbackSessionBaseVersion,
                    workspaceId: activeWorkspaceId
                ))
            }
            var submittedRecordIds: [String: String] = [:]
            var submittedRecordOpIds: [String: String] = [:]
            if !putSucceeded {
                for stu in currentStudents {
                    let isOnApprovedLeave = approvedLeaveIds.contains(stu.id)
                    let chosenStatus = currentStatuses[stu.id] ?? (isOnApprovedLeave ? .leave : .present)
                    var recPayload: [String: Any] = [
                        "session_id": targetSessionId,
                        "class_id": cls.id,
                        "student_id": stu.id,
                        "status": chosenStatus.rawValue,
                    ]
                    if let rem = currentRemarks[stu.id]?.trimmingCharacters(in: .whitespacesAndNewlines), !rem.isEmpty {
                        recPayload["remark"] = rem
                    }
                    if isOnApprovedLeave && currentStatuses[stu.id] == .present {
                        recPayload["override_leave"] = true
                    }
                    let recEntityId: String = {
                        if let existingId = currentRecordIds[stu.id], UUID(uuidString: existingId) != nil {
                            return existingId
                        }
                        return UUID().uuidString.lowercased()
                    }()
                    let recBaseVersion = fallbackExistingSessionId != nil ? (currentRecordVersions[stu.id] ?? 0) : 0
                    if let jsonData = try? JSONSerialization.data(withJSONObject: recPayload),
                       let jsonStr = String(data: jsonData, encoding: .utf8) {
                        let recOpId = UUID().uuidString.lowercased()
                        submittedRecordIds[stu.id] = recEntityId
                        submittedRecordOpIds[stu.id] = recOpId
                        modelContext.insert(LocalOutboxEntity(
                            operationId: recOpId,
                            entityType: "attendance_record",
                            entityId: recEntityId,
                            operationType: "update",
                            payloadJSON: jsonStr,
                            baseVersion: recBaseVersion,
                            workspaceId: activeWorkspaceId
                        ))
                    }
                }
            }
            try? modelContext.save()
            syncState = .pending
            BackgroundOutboxSyncScheduler.scheduleIfNeeded()

            if !isOffline && !failedOnlineTransiently {
                await pushPending(refreshAfter: false)
                guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
                let remainingOutboxOpIds: Set<String>? = {
                    let desc = FetchDescriptor<LocalOutboxEntity>()
                    guard let rows = try? modelContext.fetch(desc) else { return nil }
                    return Set(
                        rows
                            .filter { !$0.isDeleted && $0.status != "synced" && $0.workspaceId == activeWorkspaceId }
                            .map(\.operationId)
                    )
                }()
                let sessionSynced: Bool = {
                    if syncState == .synced { return true }
                    guard let opId = sessionOpId, let remaining = remainingOutboxOpIds else { return false }
                    return !remaining.contains(opId)
                }()
                if sessionSynced && activeClass?.id == cls.id && effectiveRollCallPeriod == periodLabel {
                    activeRollCallSessionId = targetSessionId
                    activeRollCallDate = today
                    activeRollCallPeriodKey = periodKey
                    rollCallSessionVersion = max(rollCallSessionVersion, max(fallbackSessionBaseVersion + 1, 1))
                    for stu in currentStudents {
                        let recSynced: Bool = {
                            if syncState == .synced { return true }
                            guard let opId = submittedRecordOpIds[stu.id], let remaining = remainingOutboxOpIds else { return false }
                            return !remaining.contains(opId)
                        }()
                        if recSynced {
                            let baseVer = fallbackExistingSessionId != nil ? (currentRecordVersions[stu.id] ?? 0) : 0
                            rollCallRecordVersions[stu.id] = max(rollCallRecordVersions[stu.id] ?? 0, max(baseVer + 1, 1))
                            if let recId = submittedRecordIds[stu.id] {
                                rollCallRecordIds[stu.id] = recId
                            }
                        }
                    }
                    dirtyRollCallStudentIds = []
                }
            }
            guard !Task.isCancelled, isWorkspaceStillActive(activeWorkspaceId) else { return }
            toastBanner = (syncState == .synced)
                ? L10n("rollcall.saved.synced")
                : L10n("rollcall.saved.offline")
        }
    }

}
#endif

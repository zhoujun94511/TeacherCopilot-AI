#if canImport(SwiftUI)
import SwiftData
import SwiftUI
import TeacherCopilotCore

struct RecitationCheckinView: View {
    @Environment(\.modelContext) private var modelContext
    let session: LiveSessionInfo
    let classId: String?
    let className: String
    let students: [(id: String, name: String, studentNo: String)]
    let onToast: (String) -> Void
    var onOfflineQueued: (() -> Void)? = nil

    @State private var tasks: [LiveIOSClient.RecitationTaskDTO] = []
    @State private var selectedTaskId: String = ""
    @State private var recordMap: [String: String] = [:]
    @State private var remarkMap: [String: String] = [:]
    @State private var versionMap: [String: Int] = [:]
    @State private var recordIdMap: [String: String] = [:]
    @State private var loading = true
    @State private var loadError: String? = nil
    @State private var showCreateSheet = false
    @State private var newTitle = ""
    @State private var newSubject = TCSubjectPreference.lastUsed
    @State private var creatingTask = false
    @State private var createError: String? = nil
    @State private var studentReqSeq: [String: Int] = [:]
    @State private var studentTasks: [String: Task<Void, Never>] = [:]
    @State private var recordsLoadTask: Task<Void, Never>? = nil
    @State private var editingRemarkStudent: (id: String, name: String)? = nil
    @State private var remarkDraft: String = ""
    @State private var savingRemark: Bool = false

    private var passedCount: Int {
        students.filter { recordMap[$0.id] == "passed" }.count
    }

    var body: some View {
        Group {
            if loading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let err = loadError {
                TCErrorRetryCardView(message: err) {
                    Task { await reloadRecitations() }
                }
            } else if tasks.isEmpty {
                ContentUnavailableView(
                    L10n("recitation.empty"),
                    systemImage: "book.closed",
                    description: Text(className)
                )
            } else {
                List {
                    Section {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(tasks) { t in
                                    let sel = t.id == selectedTaskId
                                    Button {
                                        if selectedTaskId != t.id {
                                            selectedTaskId = t.id
                                            recordMap = [:]
                                            remarkMap = [:]
                                            versionMap = [:]
                                            recordIdMap = [:]
                                            recordsLoadTask?.cancel()
                                            let targetId = t.id
                                            recordsLoadTask = Task {
                                                await loadRecords(taskId: targetId)
                                            }
                                        }
                                    } label: {
                                        Text("\(t.title) (\(t.subject))")
                                            .font(.subheadline.weight(sel ? .semibold : .regular))
                                            .padding(.horizontal, 12)
                                            .padding(.vertical, 7)
                                            .background(
                                                sel ? TCAdaptiveColors.brandFill : Color(.tertiarySystemFill),
                                                in: RoundedRectangle(cornerRadius: 8, style: .continuous)
                                            )
                                            .foregroundStyle(sel ? .white : .primary)
                                    }
                                    .buttonStyle(.plain)
                                    .accessibilityAddTraits(sel ? .isSelected : [])
                                }
                            }
                            .padding(.vertical, 4)
                        }
                    }

                    Section(L10n("recitation.progress", passedCount, students.count)) {
                        ForEach(students, id: \.id) { stu in
                            let status = recordMap[stu.id] ?? "pending"
                            let nextStatus: String = {
                                switch status {
                                case "pending": return "passed"
                                case "passed": return "needs_retry"
                                default: return "pending"
                                }
                            }()
                            HStack(spacing: 10) {
                                Button {
                                    let tid = selectedTaskId
                                    guard !tid.isEmpty else { return }
                                    let previousStatus = status
                                    let targetStatus = nextStatus
                                    recordMap[stu.id] = targetStatus
                                    enqueueRecitationMutation(
                                        taskId: tid,
                                        studentId: stu.id,
                                        rollbackStatus: previousStatus,
                                        rollbackRemark: nil,
                                        isRemarkEdit: false
                                    )
                                } label: {
                                    HStack {
                                        VStack(alignment: .leading, spacing: 2) {
                                            Text(stu.name)
                                                .font(.body.weight(.medium))
                                                .foregroundStyle(.primary)
                                            if !stu.studentNo.isEmpty {
                                                Text(stu.studentNo)
                                                    .font(.caption)
                                                    .monospacedDigit()
                                                    .foregroundStyle(.secondary)
                                            }
                                            if let remark = remarkMap[stu.id], !remark.isEmpty {
                                                Text(remark)
                                                    .font(.caption)
                                                    .foregroundStyle(.orange)
                                                    .lineLimit(2)
                                            }
                                        }
                                        Spacer()
                                        statusBadge(status)
                                    }
                                    .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)

                                Button {
                                    remarkDraft = remarkMap[stu.id] ?? ""
                                    editingRemarkStudent = (stu.id, stu.name)
                                } label: {
                                    Image(systemName: (remarkMap[stu.id]?.isEmpty == false) ? "text.bubble.fill" : "text.bubble")
                                        .font(.subheadline)
                                        .foregroundStyle((remarkMap[stu.id]?.isEmpty == false) ? TCAdaptiveColors.amberText : Color.secondary)
                                        .frame(minWidth: 44, minHeight: 44)
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .accessibilityLabel("\(stu.name) \(L10n("recitation.remark.edit"))")
                            }
                        }
                    }
                }
            }
        }
        .navigationTitle(L10n("recitation.title"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    newSubject = TCSubjectPreference.lastUsed
                    showCreateSheet = true
                } label: {
                    Image(systemName: "plus")
                }
                .disabled(classId == nil || classId?.isEmpty == true)
                .accessibilityLabel(L10n("recitation.new"))
            }
        }
        .sheet(isPresented: $showCreateSheet) {
            NavigationStack {
                Form {
                    TextField(L10n("recitation.task.title.hint"), text: $newTitle)
                    TextField(L10n("recitation.subject.label"), text: $newSubject)
                    if let err = createError, !err.isEmpty {
                        Text(err)
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }
                }
                .navigationTitle(L10n("recitation.new"))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(L10n("action.cancel")) {
                            createError = nil
                            showCreateSheet = false
                        }
                        .disabled(creatingTask)
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button(L10n("action.confirm")) {
                            guard !creatingTask, let cid = classId else { return }
                            let title = newTitle.trimmingCharacters(in: .whitespacesAndNewlines)
                            let subj = newSubject.trimmingCharacters(in: .whitespacesAndNewlines)
                            guard !title.isEmpty else { return }
                            creatingTask = true
                            createError = nil
                            Task {
                                defer { creatingTask = false }
                                do {
                                    let resolvedSubject = subj.isEmpty ? L10n("recitation.default.subject") : subj
                                    let newId = try await LiveIOSClient.createRecitation(
                                        session: session,
                                        classId: cid,
                                        title: title,
                                        subject: resolvedSubject
                                    )
                                    TCSubjectPreference.save(resolvedSubject)
                                    tasks = (try? await LiveIOSClient.listRecitations(session: session, classId: cid)) ?? tasks
                                    selectedTaskId = newId.isEmpty ? (tasks.first?.id ?? "") : newId
                                    recordMap = [:]
                                    remarkMap = [:]
                                    versionMap = [:]
                                    recordIdMap = [:]
                                    newTitle = ""
                                    showCreateSheet = false
                                } catch {
                                    let friendly = TCUserFacingError.message(for: error)
                                    createError = friendly
                                    onToast(friendly)
                                }
                            }
                        }
                        .disabled(creatingTask || newTitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    }
                }
            }
        }
        .sheet(isPresented: Binding(
            get: { editingRemarkStudent != nil },
            set: { if !$0 { editingRemarkStudent = nil } }
        )) {
            if let target = editingRemarkStudent {
                NavigationStack {
                    Form {
                        Section(target.name) {
                            TextField(L10n("recitation.remark.placeholder"), text: $remarkDraft, axis: .vertical)
                                .lineLimit(2...5)
                        }
                    }
                    .navigationTitle(L10n("recitation.remark.edit"))
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button(L10n("action.cancel")) {
                                editingRemarkStudent = nil
                            }
                            .disabled(savingRemark)
                        }
                        ToolbarItem(placement: .confirmationAction) {
                            Button(L10n("action.confirm")) {
                                saveStudentRemark(studentId: target.id, remark: remarkDraft)
                            }
                            .disabled(savingRemark)
                        }
                    }
                }
                .presentationDetents([.medium])
            }
        }
        .onDisappear {
            recordsLoadTask?.cancel()
            recordsLoadTask = nil
        }
        .task(id: classId) {
            await reloadRecitations()
        }
    }

    private func reloadRecitations() async {
        recordsLoadTask?.cancel()
        recordsLoadTask = nil
        loadError = nil
        guard let cid = classId else {
            tasks = []
            selectedTaskId = ""
            recordMap = [:]
            remarkMap = [:]
            versionMap = [:]
            recordIdMap = [:]
            loading = false
            return
        }
        loading = true
        do {
            let fetchedTasks = try await LiveIOSClient.listRecitations(session: session, classId: cid)
            guard !Task.isCancelled, classId == cid else { return }
            tasks = fetchedTasks
            if let first = tasks.first {
                selectedTaskId = first.id
                await loadRecords(taskId: first.id)
            } else {
                selectedTaskId = ""
                recordMap = [:]
                remarkMap = [:]
                versionMap = [:]
                recordIdMap = [:]
            }
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, classId == cid else { return }
            tasks = []
            selectedTaskId = ""
            recordMap = [:]
            remarkMap = [:]
            versionMap = [:]
            recordIdMap = [:]
            loadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled, classId == cid else { return }
        loading = false
    }

    @ViewBuilder
    private func statusBadge(_ status: String) -> some View {
        switch status {
        case "passed":
            Label(L10n("recitation.passed"), systemImage: "checkmark.circle.fill")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(.green)
        case "needs_retry":
            Text(L10n("recitation.retry"))
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(.orange)
        default:
            Text(L10n("recitation.pending"))
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
    }

    private func saveStudentRemark(studentId: String, remark: String) {
        let tid = selectedTaskId
        guard !tid.isEmpty, !savingRemark else { return }
        let trimmed = remark.trimmingCharacters(in: .whitespacesAndNewlines)
        let prevRemark = remarkMap[studentId] ?? ""
        savingRemark = true
        remarkMap[studentId] = trimmed
        enqueueRecitationMutation(
            taskId: tid,
            studentId: studentId,
            rollbackStatus: nil,
            rollbackRemark: prevRemark,
            isRemarkEdit: true
        )
    }

    private func enqueueRecitationMutation(
        taskId tid: String,
        studentId: String,
        rollbackStatus: String?,
        rollbackRemark: String?,
        isRemarkEdit: Bool
    ) {
        let reqKey = "\(tid)_\(studentId)"
        let seq = (studentReqSeq[reqKey] ?? 0) + 1
        studentReqSeq[reqKey] = seq
        let priorTask = studentTasks[reqKey]
        let capturedClassId = classId
        studentTasks[reqKey] = Task {
            await priorTask?.value
            defer {
                if isRemarkEdit {
                    savingRemark = false
                }
                if studentReqSeq[reqKey] == seq {
                    studentTasks.removeValue(forKey: reqKey)
                    studentReqSeq.removeValue(forKey: reqKey)
                }
            }
            guard !Task.isCancelled else { return }
            if studentReqSeq[reqKey] != seq {
                if isRemarkEdit && editingRemarkStudent?.id == studentId {
                    editingRemarkStudent = nil
                }
                return
            }
            // Read latest status, remark, and server version at execution time so status + remark never race
            let latestStatus = recordMap[studentId] ?? "pending"
            let latestRemark = remarkMap[studentId] ?? ""
            let latestVersion = versionMap[studentId] ?? 0
            let existingRecId = recordIdMap[studentId]
            let remarkToSend: String? = isRemarkEdit ? latestRemark : (latestRemark.isEmpty ? nil : latestRemark)
            do {
                let res = try await LiveIOSClient.upsertRecitationRecord(
                    session: session,
                    taskId: tid,
                    studentId: studentId,
                    status: latestStatus,
                    remark: remarkToSend
                )
                guard !Task.isCancelled else { return }
                if selectedTaskId == tid {
                    if !res.id.isEmpty { recordIdMap[studentId] = res.id }
                    if let newVer = res.version { versionMap[studentId] = newVer }
                }
                if isRemarkEdit {
                    editingRemarkStudent = nil
                    onToast(L10n("recitation.remark.saved"))
                }
            } catch is CancellationError {
                return
            } catch {
                guard studentReqSeq[reqKey] == seq else { return }
                let nsErr = error as NSError
                let isClientError = (nsErr.domain == "TeacherCopilotAPI" && (400...499).contains(nsErr.code))
                    || ((error as? URLError)?.code == .userAuthenticationRequired)
                if isClientError {
                    if selectedTaskId == tid {
                        if let rollbackStatus { recordMap[studentId] = rollbackStatus }
                        if let rollbackRemark { remarkMap[studentId] = rollbackRemark }
                    }
                    onToast(TCUserFacingError.message(for: error))
                    return
                }
                if let cid = capturedClassId {
                    let wsId = session.workspaceId
                    let pendingDesc = FetchDescriptor<LocalOutboxEntity>(
                        predicate: #Predicate<LocalOutboxEntity> { $0.status == "pending" || $0.status == "failed" },
                        sortBy: [SortDescriptor(\LocalOutboxEntity.createdAt, order: .forward)]
                    )
                    let existingRows = (try? modelContext.fetch(pendingDesc)) ?? []
                    var matchingRows: [(row: LocalOutboxEntity, payload: [String: Any])] = []
                    for row in existingRows where row.workspaceId == wsId && row.entityType == "recitation_record" {
                        guard let rawData = row.payloadJSON.data(using: .utf8),
                              let obj = try? JSONSerialization.jsonObject(with: rawData) as? [String: Any],
                              (obj["task_id"] as? String) == tid,
                              (obj["student_id"] as? String) == studentId else { continue }
                        matchingRows.append((row, obj))
                    }
                    let coalescedBaseVersion = matchingRows.first?.row.baseVersion ?? latestVersion
                    let priorEntityId = matchingRows.first.flatMap {
                        UUID(uuidString: $0.row.entityId) != nil ? $0.row.entityId : nil
                    }
                    let priorHadExplicitRemark = matchingRows.contains { $0.payload["remark"] != nil }
                    var payload: [String: Any] = [
                        "class_id": cid,
                        "task_id": tid,
                        "student_id": studentId,
                        "status": latestStatus,
                    ]
                    if isRemarkEdit || !latestRemark.isEmpty || priorHadExplicitRemark {
                        payload["remark"] = latestRemark
                    }
                    let entityId = (existingRecId.flatMap { UUID(uuidString: $0) != nil ? $0 : nil })
                        ?? priorEntityId
                        ?? UUID().uuidString.lowercased()
                    if let data = try? JSONSerialization.data(withJSONObject: payload),
                       let jsonStr = String(data: data, encoding: .utf8) {
                        for match in matchingRows {
                            modelContext.delete(match.row)
                        }
                        modelContext.insert(LocalOutboxEntity(
                            operationId: UUID().uuidString.lowercased(),
                            entityType: "recitation_record",
                            entityId: entityId,
                            operationType: "update",
                            payloadJSON: jsonStr,
                            baseVersion: coalescedBaseVersion,
                            workspaceId: wsId
                        ))
                        try? modelContext.save()
                        onOfflineQueued?()
                        BackgroundOutboxSyncScheduler.scheduleIfNeeded()
                        if isRemarkEdit { editingRemarkStudent = nil }
                        onToast(L10n("offline.saved.outbox"))
                    } else if selectedTaskId == tid {
                        if let rollbackStatus { recordMap[studentId] = rollbackStatus }
                        if let rollbackRemark { remarkMap[studentId] = rollbackRemark }
                        onToast(TCUserFacingError.message(for: error))
                    }
                } else if selectedTaskId == tid {
                    if let rollbackStatus { recordMap[studentId] = rollbackStatus }
                    if let rollbackRemark { remarkMap[studentId] = rollbackRemark }
                    onToast(TCUserFacingError.message(for: error))
                }
            }
        }
    }

    private func loadRecords(taskId: String) async {
        do {
            let recs = try await LiveIOSClient.listRecitationRecords(session: session, taskId: taskId)
            guard !Task.isCancelled, selectedTaskId == taskId else { return }
            recordMap = Dictionary(recs.map { ($0.studentId, $0.status) }, uniquingKeysWith: { _, latest in latest })
            remarkMap = Dictionary(recs.map { ($0.studentId, $0.remark) }, uniquingKeysWith: { _, latest in latest })
            versionMap = Dictionary(recs.map { ($0.studentId, $0.version) }, uniquingKeysWith: { _, latest in latest })
            recordIdMap = Dictionary(recs.compactMap { $0.id.isEmpty ? nil : ($0.studentId, $0.id) }, uniquingKeysWith: { _, latest in latest })
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, selectedTaskId == taskId else { return }
            recordMap = [:]
            remarkMap = [:]
            versionMap = [:]
            recordIdMap = [:]
        }
    }
}

struct AccountSecurityView: View {
    let session: LiveSessionInfo
    let onSessionUpdated: (LiveSessionInfo) -> Void
    let onToast: (String) -> Void

    @State private var oldPwd = ""
    @State private var newPwd = ""
    @State private var confirmPwd = ""
    @State private var savingPwd = false
    @State private var devices: [LiveIOSClient.DeviceItemDTO] = []
    @State private var loadingDevices = true
    @State private var devicePendingRevoke: LiveIOSClient.DeviceItemDTO? = nil
    @State private var revokingDeviceIds: Set<String> = []

    private func localizedPlatform(_ raw: String) -> String {
        switch raw.lowercased() {
        case "ios": return L10n("security.platform.ios")
        case "android": return L10n("security.platform.android")
        case "web": return L10n("security.platform.web")
        default: return raw.uppercased()
        }
    }

    var body: some View {
        Form {
            Section(L10n("security.change.password")) {
                SecureField(L10n("security.old.pwd"), text: $oldPwd)
                SecureField(L10n("security.new.pwd"), text: $newPwd)
                SecureField(L10n("security.confirm.pwd"), text: $confirmPwd)
                Button {
                    guard !savingPwd else { return }
                    guard newPwd == confirmPwd else {
                        onToast(L10n("security.pwd.mismatch"))
                        return
                    }
                    savingPwd = true
                    Task {
                        defer { savingPwd = false }
                        do {
                            let updated = try await LiveIOSClient.changePassword(session: session, oldPassword: oldPwd, newPassword: newPwd)
                            onSessionUpdated(updated)
                            oldPwd = ""
                            newPwd = ""
                            confirmPwd = ""
                            onToast(L10n("security.pwd.updated"))
                            await reloadDevices(using: updated)
                        } catch {
                            onToast(TCUserFacingError.message(for: error))
                        }
                    }
                } label: {
                    HStack {
                        Spacer()
                        Text(L10n("security.change.password"))
                            .fontWeight(.semibold)
                        Spacer()
                    }
                }
                .disabled(savingPwd || oldPwd.isEmpty || newPwd.count < 8 || confirmPwd.isEmpty)
            }

            Section(L10n("security.devices.section")) {
                if loadingDevices {
                    ProgressView()
                } else {
                    ForEach(devices) { dev in
                        let isCurrent = dev.id == session.deviceId
                        let isRevoking = revokingDeviceIds.contains(dev.id)
                        HStack {
                            VStack(alignment: .leading, spacing: 3) {
                                HStack(spacing: 6) {
                                    Text("\(localizedPlatform(dev.platform)) · \(dev.deviceName)")
                                        .font(.subheadline.weight(.medium))
                                    if isCurrent {
                                        Text(L10n("security.current.device"))
                                            .font(.caption2.weight(.semibold))
                                            .padding(.horizontal, 6)
                                            .padding(.vertical, 2)
                                            .background(Color.accentColor.opacity(0.14), in: Capsule())
                                            .foregroundStyle(Color.accentColor)
                                    }
                                }
                                Text(String(dev.lastSeenAt.prefix(16)).replacingOccurrences(of: "T", with: " "))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            if dev.isRevoked {
                                Text(L10n("security.device.revoked"))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            } else if !isCurrent {
                                Button(L10n("security.revoke.btn"), role: .destructive) {
                                    devicePendingRevoke = dev
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                                .disabled(isRevoking)
                            }
                        }
                    }
                }
            }
        }
        .navigationTitle(L10n("security.title"))
        .navigationBarTitleDisplayMode(.inline)
        .alert(
            L10n("security.revoke.confirm.title"),
            isPresented: Binding(
                get: { devicePendingRevoke != nil },
                set: { if !$0 { devicePendingRevoke = nil } }
            ),
            presenting: devicePendingRevoke
        ) { target in
            Button(L10n("action.cancel"), role: .cancel) {
                devicePendingRevoke = nil
            }
            Button(L10n("security.revoke.btn"), role: .destructive) {
                guard !revokingDeviceIds.contains(target.id) else { return }
                revokingDeviceIds.insert(target.id)
                Task {
                    defer { revokingDeviceIds.remove(target.id) }
                    do {
                        try await LiveIOSClient.revokeDevice(session: session, deviceId: target.id)
                        onToast(L10n("security.revoke.success"))
                        await reloadDevices()
                    } catch {
                        onToast(TCUserFacingError.message(for: error))
                    }
                }
            }
        } message: { target in
            Text(L10n("security.revoke.confirm.msg", target.deviceName))
        }
        .task {
            await reloadDevices()
        }
    }

    private func reloadDevices(using overrideSession: LiveSessionInfo? = nil) async {
        loadingDevices = true
        let active = overrideSession ?? session
        do {
            let fetched = try await LiveIOSClient.listDevices(session: active)
            guard !Task.isCancelled else { return }
            devices = fetched
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled else { return }
        }
        guard !Task.isCancelled else { return }
        loadingDevices = false
    }
}
#endif

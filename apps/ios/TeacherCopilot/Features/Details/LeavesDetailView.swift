#if canImport(SwiftUI)
import SwiftUI

struct LeavesDetailView: View {
    let session: LiveSessionInfo
    let classId: String?
    let students: [(id: String, name: String, studentNo: String)]
    @Binding var leavesList: [LeaveRowItem]
    @Binding var actingLeaveIds: Set<String>
    @Binding var dashboardOverview: IOSDashboardOverview?
    let onToast: (String) -> Void
    let onHaptic: () -> Void

    @State private var statusFilter: String = "all"
    @State private var rejectingLeave: LeaveRowItem? = nil
    @State private var rejectReason: String = ""
    @State private var showCreateSheet = false
    @State private var showStudentPickerSheet = false
    @State private var newStudentId: String = ""
    @State private var newLeaveType: String = "sick"
    @State private var newStartAt: Date = Date()
    @State private var newEndAt: Date = Date().addingTimeInterval(3600 * 8)
    @State private var newReason: String = ""
    @State private var creating = false
    @State private var createError: String? = nil

    private var filteredLeaves: [LeaveRowItem] {
        guard statusFilter != "all" else { return leavesList }
        return leavesList.filter { $0.status == statusFilter }
    }

    private var filterChips: [(key: String, label: String)] {
        [
            ("all", L10n("leave.filter.all")),
            ("pending", L10n("dash.pending")),
            ("approved", L10n("dash.approved")),
            ("returned", L10n("dash.returned")),
            ("rejected", L10n("dash.rejected")),
        ]
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(filterChips, id: \.key) { chip in
                        let selected = statusFilter == chip.key
                        Button {
                            statusFilter = chip.key
                        } label: {
                            Text(chip.label)
                                .font(.subheadline.weight(selected ? .semibold : .regular))
                                .padding(.horizontal, 12)
                                .padding(.vertical, 6)
                                .background(
                                    selected ? TCAdaptiveColors.brandFill : Color(.tertiarySystemFill),
                                    in: Capsule()
                                )
                                .foregroundStyle(selected ? .white : .primary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(selected ? .isSelected : [])
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
            }
            .background(Color(.secondarySystemGroupedBackground))
            Divider()

            List {
                if filteredLeaves.isEmpty {
                    ContentUnavailableView(
                        L10n("dash.no.leave.requests"),
                        systemImage: "calendar.badge.clock"
                    )
                } else {
                    ForEach(filteredLeaves) { lv in
                        leaveRow(lv)
                    }
                }
            }
            .listStyle(.insetGrouped)
        }
        .navigationTitle(L10n("dash.leave.approval"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    newStudentId = students.first?.id ?? ""
                    newLeaveType = "sick"
                    newStartAt = Date()
                    newEndAt = Date().addingTimeInterval(3600 * 8)
                    newReason = ""
                    createError = nil
                    showCreateSheet = true
                } label: {
                    Image(systemName: "plus")
                }
                .disabled(classId == nil || students.isEmpty)
                .accessibilityLabel(L10n("leave.new.title"))
            }
        }
        .alert(
            L10n("leave.reject.title"),
            isPresented: Binding(
                get: { rejectingLeave != nil },
                set: { if !$0 { rejectingLeave = nil } }
            ),
            presenting: rejectingLeave
        ) { target in
            TextField(L10n("leave.reject.reason.placeholder"), text: $rejectReason)
            Button(L10n("action.cancel"), role: .cancel) {
                rejectingLeave = nil
                rejectReason = ""
            }
            Button(L10n("dash.reject"), role: .destructive) {
                let reasonToSend = rejectReason.trimmingCharacters(in: .whitespacesAndNewlines)
                rejectingLeave = nil
                rejectReason = ""
                performReject(lv: target, reason: reasonToSend)
            }
        } message: { target in
            Text(L10n("leave.reject.confirm.msg", target.studentName))
        }
        .sheet(isPresented: $showCreateSheet) {
            NavigationStack {
                Form {
                    let pickedStudent = students.first(where: { $0.id == newStudentId })
                    Button {
                        showStudentPickerSheet = true
                    } label: {
                        HStack {
                            Text(L10n("feature.student"))
                                .foregroundStyle(.primary)
                            Spacer()
                            Text(
                                pickedStudent.map { $0.studentNo.isEmpty ? $0.name : "\($0.name) (\($0.studentNo))" }
                                    ?? L10n("feature.select.student.placeholder")
                            )
                            .foregroundStyle(pickedStudent == nil ? .secondary : .primary)
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    Picker(L10n("leave.type.label"), selection: $newLeaveType) {
                        Text(L10n("leave.type.sick")).tag("sick")
                        Text(L10n("leave.type.personal")).tag("personal")
                        Text(L10n("leave.type.official")).tag("official")
                        Text(L10n("leave.type.other")).tag("other")
                    }
                    DatePicker(L10n("leave.start.at"), selection: $newStartAt)
                    DatePicker(L10n("leave.end.at"), selection: $newEndAt, in: newStartAt...)
                    TextField(L10n("leave.reason.placeholder"), text: $newReason, axis: .vertical)
                        .lineLimit(2...5)
                    if let err = createError, !err.isEmpty {
                        Text(err)
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }
                }
                .navigationTitle(L10n("leave.new.title"))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(L10n("action.cancel")) { showCreateSheet = false }
                            .disabled(creating)
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button(L10n("action.confirm")) {
                            submitNewLeave()
                        }
                        .disabled(creating || newStudentId.isEmpty || newReason.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    }
                }
                .sheet(isPresented: $showStudentPickerSheet) {
                    IOSSearchableStudentPickerSheet(
                        title: L10n("dash.select.student"),
                        students: students.map { StudentPickerOption(id: $0.id, name: $0.name, studentNo: $0.studentNo) },
                        selectedStudentId: newStudentId
                    ) { picked in
                        if let picked {
                            newStudentId = picked.id
                        }
                    }
                }
            }
        }
        .refreshable {
            await reloadLeaves()
        }
        .task(id: classId) {
            await reloadLeaves()
        }
    }

    @ViewBuilder
    private func leaveRow(_ lv: LeaveRowItem) -> some View {
        let isActing = actingLeaveIds.contains(lv.id)
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Text(lv.studentName)
                    .font(.body.weight(.semibold))
                Text(localizedLeaveType(lv.leaveType))
                    .font(.caption2.weight(.semibold))
                    .padding(.horizontal, 7)
                    .padding(.vertical, 2)
                    .background(Color.accentColor.opacity(0.12), in: Capsule())
                    .foregroundStyle(Color.accentColor)
                Spacer()
                Text(
                    lv.status == "pending"
                        ? L10n("dash.pending")
                        : (lv.status == "approved"
                            ? L10n("dash.approved")
                            : (lv.status == "rejected" ? L10n("dash.rejected") : L10n("dash.returned")))
                )
                .font(.caption.weight(.semibold))
                .foregroundStyle(lv.status == "pending" ? .orange : (lv.status == "approved" ? .green : (lv.status == "rejected" ? .red : .secondary)))
            }
            let range = formatCompactDateRange(startAt: lv.startAt, endAt: lv.endAt)
            if !range.isEmpty {
                Label(range, systemImage: "clock")
                    .font(.caption.monospacedDigit())
                    .foregroundStyle(.secondary)
            }
            if !lv.reason.isEmpty {
                Text(lv.reason)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
            if lv.status == "pending" {
                HStack(spacing: 10) {
                    Button {
                        rejectReason = ""
                        rejectingLeave = lv
                    } label: {
                        Text(L10n("dash.reject"))
                            .frame(maxWidth: .infinity, alignment: .center)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(isActing)

                    Button {
                        performAction(lv: lv, action: "approve")
                    } label: {
                        Text(L10n("dash.approve"))
                            .frame(maxWidth: .infinity, alignment: .center)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                    .disabled(isActing)
                }
            } else if lv.status == "approved" {
                Button(L10n("dash.confirm.return")) {
                    performAction(lv: lv, action: "return")
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .disabled(isActing)
            }
        }
        .padding(.vertical, 4)
    }

    private func reloadLeaves() async {
        guard let cid = classId else { return }
        if let fetched = try? await LiveIOSClient.fetchLeaves(session: session, classId: cid) {
            guard !Task.isCancelled, classId == cid else { return }
            leavesList = fetched
        }
    }

    private func performReject(lv: LeaveRowItem, reason: String) {
        guard !actingLeaveIds.contains(lv.id), let cid = classId else { return }
        actingLeaveIds.insert(lv.id)
        Task {
            defer { actingLeaveIds.remove(lv.id) }
            do {
                try await LiveIOSClient.rejectLeave(session: session, leaveId: lv.id, reason: reason)
                guard !Task.isCancelled, classId == cid else { return }
                if let fetchedLeaves = try? await LiveIOSClient.fetchLeaves(session: session, classId: cid),
                   !Task.isCancelled, classId == cid {
                    leavesList = fetchedLeaves
                }
                if let overview = try? await LiveIOSClient.fetchDashboardOverview(session: session, classId: cid),
                   !Task.isCancelled, classId == cid {
                    dashboardOverview = overview
                }
                onHaptic()
            } catch is CancellationError {
                return
            } catch {
                onToast(TCUserFacingError.message(for: error))
            }
        }
    }

    private func performAction(lv: LeaveRowItem, action: String) {
        guard !actingLeaveIds.contains(lv.id), let cid = classId else { return }
        actingLeaveIds.insert(lv.id)
        Task {
            defer { actingLeaveIds.remove(lv.id) }
            do {
                try await LiveIOSClient.postLeaveAction(session: session, leaveId: lv.id, action: action)
                guard !Task.isCancelled, classId == cid else { return }
                if let fetchedLeaves = try? await LiveIOSClient.fetchLeaves(session: session, classId: cid),
                   !Task.isCancelled, classId == cid {
                    leavesList = fetchedLeaves
                }
                if let overview = try? await LiveIOSClient.fetchDashboardOverview(session: session, classId: cid),
                   !Task.isCancelled, classId == cid {
                    dashboardOverview = overview
                }
                onHaptic()
            } catch is CancellationError {
                return
            } catch {
                onToast(TCUserFacingError.message(for: error))
            }
        }
    }

    private func submitNewLeave() {
        guard !creating, let cid = classId, !newStudentId.isEmpty else { return }
        creating = true
        createError = nil
        let targetStudentId = newStudentId
        let targetType = newLeaveType
        let start = newStartAt
        let end = max(newStartAt, newEndAt)
        let reason = newReason
        Task {
            defer { creating = false }
            do {
                try await LiveIOSClient.createLeave(
                    session: session,
                    classId: cid,
                    studentId: targetStudentId,
                    leaveType: targetType,
                    startAt: start,
                    endAt: end,
                    reason: reason
                )
                guard !Task.isCancelled else { return }
                if classId == cid {
                    if let fetchedLeaves = try? await LiveIOSClient.fetchLeaves(session: session, classId: cid),
                       !Task.isCancelled, classId == cid {
                        leavesList = fetchedLeaves
                    }
                    if let overview = try? await LiveIOSClient.fetchDashboardOverview(session: session, classId: cid),
                       !Task.isCancelled, classId == cid {
                        dashboardOverview = overview
                    }
                }
                showCreateSheet = false
                onToast(L10n("leave.created.toast"))
                onHaptic()
            } catch is CancellationError {
                return
            } catch {
                createError = TCUserFacingError.message(for: error)
            }
        }
    }
}
#endif

#if canImport(SwiftUI)
import SwiftData
import SwiftUI
import TeacherCopilotCore

/// Unified Points Award, Ledger & Leaderboard view (1:1 aligned with backend points endpoints).
struct PointsAwardView: View {
    @Environment(\.modelContext) private var modelContext
    @Environment(\.dismiss) private var dismiss
    let session: LiveSessionInfo
    let classId: String?
    let students: [(id: String, name: String, studentNo: String)]
    let initialStudentId: String?
    @Binding var selectedStudentId: String
    @Binding var selectedDelta: Int
    @Binding var selectedReasonIdx: Int
    let onSuccess: (String) -> Void
    let onError: (String) -> Void
    var onOfflineQueued: (() -> Void)? = nil

    @State private var activeTab: String = "award"
    @State private var submitting = false
    @State private var rules: [IOSPointRule] = []
    @State private var selectedRuleId: String? = nil
    @State private var hasUserEditedPoints = false
    @State private var customReason: String = ""
    @State private var ledger: [IOSPointRecordItem] = []
    @State private var leaderboard: [IOSPointsLeaderboardItem] = []
    @State private var loadingExtra = false
    @State private var rulesLoadedWorkspaceId: String? = nil
    @State private var historyLoadedClassId: String? = nil
    @State private var voidingRecord: IOSPointRecordItem? = nil
    @State private var voidReason: String = ""
    @State private var voidSubmitting = false
    @State private var studentSearchText: String = ""
    @State private var showStudentPickerSheet = false

    private var filteredStudents: [(id: String, name: String, studentNo: String)] {
        let q = studentSearchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return students }
        return students.filter {
            $0.name.localizedCaseInsensitiveContains(q) || $0.studentNo.localizedCaseInsensitiveContains(q)
        }
    }

    private var cobaltInk: Color { TCAdaptiveColors.brandText }
    private var cobaltFill: Color { TCAdaptiveColors.brandFill }
    private let deltas = [1, 2, 5, -1, -2]

    private var presetRules: [IOSPointRule] {
        [
            IOSPointRule(id: "", classId: nil, name: L10n("dash.active.in.class"), category: "general", defaultDelta: 2),
            IOSPointRule(id: "", classId: nil, name: L10n("dash.great.homework"), category: "general", defaultDelta: 2),
            IOSPointRule(id: "", classId: nil, name: L10n("dash.helpful"), category: "general", defaultDelta: 1),
            IOSPointRule(id: "", classId: nil, name: L10n("dash.reminder"), category: "general", defaultDelta: -1),
        ]
    }

    private var displayRules: [IOSPointRule] {
        let filtered = rules.filter { $0.classId == nil || $0.classId == classId }
        return filtered.isEmpty ? presetRules : filtered
    }

    var body: some View {
        VStack(spacing: 0) {
            Picker("", selection: $activeTab) {
                Text(L10n("points.tab.award")).tag("award")
                Text(L10n("points.tab.ledger")).tag("ledger")
                Text(L10n("points.tab.leaderboard")).tag("leaderboard")
            }
            .pickerStyle(.segmented)
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .background(Color(.secondarySystemGroupedBackground))
            Divider()

            if activeTab == "award" {
                awardContent
            } else if activeTab == "ledger" {
                ledgerContent
            } else {
                leaderboardContent
            }
        }
        .background(Color(.systemGroupedBackground))
        .alert(
            L10n("points.void.confirm.title"),
            isPresented: Binding(
                get: { voidingRecord != nil },
                set: { if !$0 { voidingRecord = nil } }
            ),
            presenting: voidingRecord
        ) { target in
            TextField(L10n("points.void.reason.placeholder"), text: $voidReason)
            Button(L10n("action.cancel"), role: .cancel) {
                voidingRecord = nil
                voidReason = ""
            }
            Button(L10n("points.void.btn"), role: .destructive) {
                let reasonText = voidReason.trimmingCharacters(in: .whitespacesAndNewlines)
                voidingRecord = nil
                voidReason = ""
                performVoid(record: target, reason: reasonText)
            }
        } message: { target in
            Text(L10n("points.void.confirm.msg", target.studentName, target.delta > 0 ? "+\(target.delta)" : "\(target.delta)"))
        }
        .onAppear {
            if let initId = initialStudentId, !initId.isEmpty, students.contains(where: { $0.id == initId }) {
                selectedStudentId = initId
            } else if !students.contains(where: { $0.id == selectedStudentId }) {
                selectedStudentId = students.first?.id ?? ""
            }
            if customReason.isEmpty {
                let rulesList = displayRules
                let safeIdx = rulesList.indices.contains(selectedReasonIdx) ? selectedReasonIdx : 0
                if rulesList.indices.contains(safeIdx) {
                    customReason = rulesList[safeIdx].name
                }
            }
        }
        .task(id: session.workspaceId) {
            await loadRules()
        }
        .task(id: classId) {
            selectedRuleId = nil
            hasUserEditedPoints = false
            historyLoadedClassId = nil
            ledger = []
            leaderboard = []
            if rulesLoadedWorkspaceId == session.workspaceId,
               let firstRule = displayRules.first, !firstRule.id.isEmpty {
                selectedRuleId = firstRule.id
                selectedDelta = firstRule.defaultDelta
                customReason = firstRule.name
            }
            if activeTab != "award" {
                await loadHistory()
            }
        }
        .task(id: activeTab) {
            if activeTab != "award", historyLoadedClassId != classId {
                await loadHistory()
            }
        }
        .sheet(isPresented: $showStudentPickerSheet) {
            IOSSearchableStudentPickerSheet(
                title: L10n("dash.select.student"),
                students: students.map { StudentPickerOption(id: $0.id, name: $0.name, studentNo: $0.studentNo) },
                selectedStudentId: selectedStudentId
            ) { picked in
                if let picked {
                    selectedStudentId = picked.id
                }
            }
        }
    }

    private var awardContent: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                // 1. Student Horizontal Pill Selector (searchable for 50-student classes)
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text(L10n("feature.student"))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(cobaltInk)
                        Spacer()
                        if !students.isEmpty {
                            Button {
                                showStudentPickerSheet = true
                            } label: {
                                Label(L10n("student.picker.change"), systemImage: "magnifyingglass")
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(cobaltInk)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    if students.isEmpty {
                        Text(L10n("dash.no.students"))
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    } else {
                        if students.count > 8 {
                            TextField(L10n("student.picker.search"), text: $studentSearchText)
                                .font(.subheadline)
                                .padding(.horizontal, 10)
                                .padding(.vertical, 7)
                                .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                        }
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(filteredStudents, id: \.id) { stu in
                                    let sel = selectedStudentId == stu.id
                                    Button {
                                        selectedStudentId = stu.id
                                    } label: {
                                        Text(stu.name)
                                            .font(.subheadline.weight(sel ? .semibold : .regular))
                                            .padding(.horizontal, 13)
                                            .padding(.vertical, 8)
                                            .background(
                                                sel ? cobaltFill : Color(.tertiarySystemFill),
                                                in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                                            )
                                            .foregroundStyle(sel ? .white : .primary)
                                    }
                                    .buttonStyle(.plain)
                                    .accessibilityAddTraits(sel ? .isSelected : [])
                                }
                            }
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(14)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                .disabled(submitting)

                // 2. Delta 5-Column Pill Selector
                VStack(alignment: .leading, spacing: 10) {
                    Text(L10n("dash.delta"))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(cobaltInk)
                    HStack(spacing: 8) {
                        ForEach(deltas, id: \.self) { delta in
                            let sel = selectedDelta == delta
                            Button {
                                selectedDelta = delta
                                hasUserEditedPoints = true
                            } label: {
                                Text(delta > 0 ? "+\(delta)" : "\(delta)")
                                    .font(.subheadline.weight(.semibold))
                                    .monospacedDigit()
                                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .center)
                                    .background(
                                        sel ? cobaltFill : Color(.tertiarySystemFill),
                                        in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                                    )
                                    .foregroundStyle(sel ? .white : .primary)
                            }
                            .buttonStyle(.plain)
                            .accessibilityAddTraits(sel ? .isSelected : [])
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(14)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                .disabled(submitting)

                // 3. Server Point Rules (or 4 Fallback Presets) + Custom Reason Input
                VStack(alignment: .leading, spacing: 10) {
                    Text(L10n("dash.reason"))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(cobaltInk)
                    VStack(spacing: 8) {
                        ForEach(Array(displayRules.enumerated()), id: \.offset) { idx, rule in
                            let sel = (!rule.id.isEmpty && selectedRuleId == rule.id)
                                || (rule.id.isEmpty && selectedRuleId == nil && selectedReasonIdx == idx)
                            Button {
                                selectedReasonIdx = idx
                                selectedRuleId = rule.id.isEmpty ? nil : rule.id
                                selectedDelta = rule.defaultDelta
                                customReason = rule.name
                                hasUserEditedPoints = true
                            } label: {
                                HStack {
                                    Text(rule.name)
                                        .font(.subheadline.weight(sel ? .semibold : .regular))
                                        .foregroundStyle(sel ? cobaltInk : .primary)
                                    Spacer()
                                    Text(rule.defaultDelta > 0 ? "+\(rule.defaultDelta)" : "\(rule.defaultDelta)")
                                        .font(.caption.weight(.semibold))
                                        .monospacedDigit()
                                        .foregroundStyle(sel ? cobaltInk : .secondary)
                                }
                                .padding(.horizontal, 14)
                                .padding(.vertical, 12)
                                .background(
                                    sel ? cobaltInk.opacity(0.12) : Color(.tertiarySystemFill),
                                    in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                                )
                                .overlay(
                                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                                        .stroke(sel ? cobaltInk.opacity(0.5) : Color.clear, lineWidth: 1)
                                )
                            }
                            .buttonStyle(.plain)
                            .accessibilityAddTraits(sel ? .isSelected : [])
                        }
                    }
                    TextField(L10n("points.custom.reason.placeholder"), text: Binding(
                        get: { customReason },
                        set: { newValue in
                            customReason = newValue
                            hasUserEditedPoints = true
                        }
                    ))
                        .padding(.horizontal, 12)
                        .padding(.vertical, 10)
                        .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(14)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                .disabled(submitting)

                // 4. Full-Width Centered Primary CTA
                let trimmedReason = customReason.trimmingCharacters(in: .whitespacesAndNewlines)
                let fallbackRule = displayRules.indices.contains(selectedReasonIdx) ? displayRules[selectedReasonIdx] : displayRules.first
                let resolvedReason = trimmedReason.isEmpty ? (fallbackRule?.name ?? L10n("dash.active.in.class")) : trimmedReason
                let canSubmit = !submitting && !selectedStudentId.isEmpty && classId != nil && selectedDelta != 0
                let sign = selectedDelta > 0 ? "+\(selectedDelta)" : "\(selectedDelta)"
                Button {
                    submitAward(reason: resolvedReason, ruleId: selectedRuleId)
                } label: {
                    Text(L10n("dash.confirm.points", sign))
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity, alignment: .center)
                        .frame(height: 48)
                        .background(canSubmit ? cobaltFill : Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                        .foregroundStyle(canSubmit ? .white : .secondary)
                }
                .buttonStyle(.plain)
                .disabled(!canSubmit)
            }
            .padding(14)
        }
    }

    private var ledgerContent: some View {
        Group {
            if loadingExtra && ledger.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if ledger.isEmpty {
                ContentUnavailableView(
                    L10n("points.tab.ledger"),
                    systemImage: "list.bullet.rectangle",
                    description: Text(L10n("profile.no.point.records"))
                )
            } else {
                List(ledger) { rec in
                    HStack(spacing: 10) {
                        VStack(alignment: .leading, spacing: 3) {
                            HStack(spacing: 6) {
                                Text(rec.studentName)
                                    .font(.subheadline.weight(.semibold))
                                    .strikethrough(rec.isVoided)
                                Text(rec.delta > 0 ? "+\(rec.delta)" : "\(rec.delta)")
                                    .font(.subheadline.weight(.bold).monospacedDigit())
                                    .foregroundStyle(rec.isVoided ? .secondary : (rec.delta >= 0 ? TCAdaptiveColors.emeraldText : TCAdaptiveColors.crimsonText))
                            }
                            Text(rec.reason)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            if rec.isVoided && !rec.voidReason.isEmpty {
                                Text("\(L10n("points.voided")): \(rec.voidReason)")
                                    .font(.caption2)
                                    .foregroundStyle(.orange)
                            }
                            Text(String(rec.recordedAt.prefix(16)).replacingOccurrences(of: "T", with: " "))
                                .font(.caption2.monospacedDigit())
                                .foregroundStyle(.tertiary)
                        }
                        Spacer()
                        if rec.isVoided {
                            Text(L10n("points.voided"))
                                .font(.caption2.weight(.semibold))
                                .padding(.horizontal, 8)
                                .padding(.vertical, 3)
                                .background(Color(.tertiarySystemFill), in: Capsule())
                                .foregroundStyle(.secondary)
                        } else {
                            Button(L10n("points.void.btn"), role: .destructive) {
                                voidReason = ""
                                voidingRecord = rec
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .disabled(voidSubmitting)
                        }
                    }
                    .padding(.vertical, 2)
                }
                .listStyle(.insetGrouped)
                .refreshable {
                    await loadHistory()
                }
            }
        }
    }

    private var leaderboardContent: some View {
        Group {
            if loadingExtra && leaderboard.isEmpty {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if leaderboard.isEmpty {
                ContentUnavailableView(
                    L10n("points.tab.leaderboard"),
                    systemImage: "trophy",
                    description: Text(L10n("dash.no.students"))
                )
            } else {
                List(Array(leaderboard.enumerated()), id: \.element.id) { idx, row in
                    HStack(spacing: 12) {
                        Text("#\(idx + 1)")
                            .font(.subheadline.weight(.bold).monospacedDigit())
                            .foregroundStyle(idx < 3 ? Color.orange : .secondary)
                            .frame(width: 30, alignment: .leading)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(row.studentName)
                                .font(.subheadline.weight(.semibold))
                            if !row.studentNo.isEmpty {
                                Text(row.studentNo)
                                    .font(.caption2.monospacedDigit())
                                    .foregroundStyle(.secondary)
                            }
                        }
                        Spacer()
                        Text(row.totalPoints >= 0 ? "+\(row.totalPoints)" : "\(row.totalPoints)")
                            .font(.headline.weight(.bold).monospacedDigit())
                            .foregroundStyle(row.totalPoints >= 0 ? TCAdaptiveColors.emeraldText : TCAdaptiveColors.crimsonText)
                    }
                    .padding(.vertical, 2)
                }
                .listStyle(.insetGrouped)
                .refreshable {
                    await loadHistory()
                }
            }
        }
    }

    private func loadRules() async {
        let wsId = session.workspaceId
        guard rulesLoadedWorkspaceId != wsId else { return }
        if let fetchedRules = try? await LiveIOSClient.fetchPointRules(session: session) {
            guard !Task.isCancelled, session.workspaceId == wsId else { return }
            rules = fetchedRules
            rulesLoadedWorkspaceId = wsId
            let validRules = displayRules
            if let currentId = selectedRuleId, !validRules.contains(where: { $0.id == currentId }) {
                selectedRuleId = nil
            }
            if !hasUserEditedPoints, let firstRule = validRules.first, !firstRule.id.isEmpty, selectedRuleId == nil {
                selectedRuleId = firstRule.id
                selectedDelta = firstRule.defaultDelta
                customReason = firstRule.name
            }
        }
    }

    private func loadHistory() async {
        guard let cid = classId, !cid.isEmpty else {
            ledger = []
            leaderboard = []
            return
        }
        loadingExtra = true
        defer { loadingExtra = false }
        async let ledgerReq = try? LiveIOSClient.fetchPointRecords(session: session, classId: cid)
        async let boardReq = try? LiveIOSClient.fetchPointsLeaderboard(session: session, classId: cid)
        let (fetchedLedger, fetchedBoard) = await (ledgerReq, boardReq)
        guard !Task.isCancelled, classId == cid else { return }
        if let fetchedLedger { ledger = fetchedLedger }
        if let fetchedBoard { leaderboard = fetchedBoard }
        historyLoadedClassId = cid
    }

    private func submitAward(reason: String, ruleId: String?) {
        guard !submitting, let cid = classId, !selectedStudentId.isEmpty else { return }
        let validatedRuleId = ruleId.flatMap { rid in
            displayRules.contains(where: { !$0.id.isEmpty && $0.id == rid }) ? rid : nil
        }
        let targetStudentId = selectedStudentId
        let targetDelta = selectedDelta
        let targetSign = targetDelta > 0 ? "+\(targetDelta)" : "\(targetDelta)"
        submitting = true
        Task {
            defer { submitting = false }
            do {
                try await LiveIOSClient.awardPoints(
                    session: session,
                    classId: cid,
                    studentId: targetStudentId,
                    delta: targetDelta,
                    reason: reason,
                    ruleId: validatedRuleId
                )
                guard !Task.isCancelled else { return }
                onSuccess(L10n("dash.points.recorded", targetSign))
                if historyLoadedClassId == cid {
                    await loadHistory()
                } else {
                    historyLoadedClassId = nil
                }
            } catch is CancellationError {
                return
            } catch {
                let nsErr = error as NSError
                let isClientError = (nsErr.domain == "TeacherCopilotAPI" && (400...499).contains(nsErr.code))
                    || ((error as? URLError)?.code == .userAuthenticationRequired)
                if isClientError {
                    onError(TCUserFacingError.message(for: error))
                } else {
                    var payload: [String: Any] = [
                        "class_id": cid,
                        "student_id": targetStudentId,
                        "delta": targetDelta,
                        "reason": reason,
                    ]
                    if let validatedRuleId, !validatedRuleId.isEmpty {
                        payload["rule_id"] = validatedRuleId
                    }
                    if let data = try? JSONSerialization.data(withJSONObject: payload),
                       let jsonStr = String(data: data, encoding: .utf8) {
                        modelContext.insert(LocalOutboxEntity(
                            operationId: UUID().uuidString.lowercased(),
                            entityType: "point_record",
                            entityId: UUID().uuidString.lowercased(),
                            operationType: "create",
                            payloadJSON: jsonStr,
                            workspaceId: session.workspaceId
                        ))
                        try? modelContext.save()
                        onOfflineQueued?()
                        BackgroundOutboxSyncScheduler.scheduleIfNeeded()
                        onSuccess(L10n("offline.saved.outbox"))
                        dismiss()
                    } else {
                        onError(TCUserFacingError.message(for: error))
                    }
                }
            }
        }
    }

    private func performVoid(record: IOSPointRecordItem, reason: String) {
        guard !voidSubmitting else { return }
        voidSubmitting = true
        Task {
            defer { voidSubmitting = false }
            do {
                try await LiveIOSClient.voidPointRecord(session: session, recordId: record.id, voidReason: reason)
                guard !Task.isCancelled else { return }
                onSuccess(L10n("points.void.success"))
                await loadHistory()
            } catch is CancellationError {
                return
            } catch {
                onError(TCUserFacingError.message(for: error))
            }
        }
    }
}
#endif

#if canImport(SwiftUI)
import SwiftUI
import TeacherCopilotCore

private func localizedConflictType(_ raw: String) -> String {
    switch raw.uppercased() {
    case "SESSION_LOCKED": return L10n("feature.session.locked")
    case "ENTITY_DELETED": return L10n("feature.entity.deleted")
    case "VERSION_CONFLICT": return L10n("feature.version.conflict")
    default: return raw
    }
}

func localizedLeaveType(_ raw: String) -> String {
    switch raw.lowercased() {
    case "sick": return L10n("leave.type.sick")
    case "personal": return L10n("leave.type.personal")
    case "official": return L10n("leave.type.official")
    case "other": return L10n("leave.type.other")
    default: return raw
    }
}

func formatCompactDateRange(startAt: String, endAt: String) -> String {
    let s = String(startAt.prefix(16)).replacingOccurrences(of: "T", with: " ")
    let e = String(endAt.prefix(16)).replacingOccurrences(of: "T", with: " ")
    if s.isEmpty && e.isEmpty { return "" }
    if s.isEmpty { return e }
    if e.isEmpty { return s }
    return "\(s) ~ \(e)"
}

/// I04: Student 360 Growth Profile Sheet (Stitch Academic Handbook aligned)
struct IOSStudentProfileSheet: View {
    let profile: IOSStudentProfile?
    let loading: Bool
    var errorMessage: String? = nil
    var onRetry: (() -> Void)? = nil
    let onQuickPoints: (String) -> Void
    var onQuickAwardDelta: ((Int, String) -> Void)? = nil
    var isQuickAwarding: Bool = false
    var onDeleteGuardian: ((IOSGuardianContact) -> Void)? = nil
    var embeddedInNavigation: Bool = false
    @Environment(\.dismiss) private var dismiss

    private var cobalt: Color { TCAdaptiveColors.brandText }
    private var cobaltFill: Color { TCAdaptiveColors.brandFill }
    private var emerald: Color { TCAdaptiveColors.emeraldText }
    private var crimson: Color { TCAdaptiveColors.crimsonText }

    var body: some View {
        if embeddedInNavigation {
            profileListContent
        } else {
            NavigationStack {
                profileListContent
                    .navigationTitle(L10n("feature.student.profile"))
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button(L10n("feature.close")) { dismiss() }
                        }
                    }
            }
        }
    }

    private var profileListContent: some View {
        List {
            if loading {
                HStack(spacing: 10) {
                    ProgressView()
                    Text(L10n("feature.loading.student.profile"))
                        .foregroundStyle(.secondary)
                }
            } else if let p = profile {
                Section {
                    HStack(spacing: 12) {
                        Circle()
                            .fill(cobalt.opacity(0.14))
                            .frame(width: 48, height: 48)
                            .overlay(
                                Text(String(p.name.prefix(1)))
                                    .font(.title3.bold())
                                    .foregroundStyle(cobalt)
                            )
                        VStack(alignment: .leading, spacing: 3) {
                            Text(p.name).font(.title3.weight(.bold))
                            Text("\(L10n("feature.id")) \(p.studentNo)")
                                .font(.caption)
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Button {
                            if !embeddedInNavigation { dismiss() }
                            onQuickPoints(p.studentId)
                        } label: {
                            HStack(spacing: 4) {
                                Image(systemName: "star.fill").font(.caption)
                                Text(L10n("feature.points")).font(.caption.weight(.semibold))
                            }.padding(.horizontal, 2)
                        }.buttonStyle(.borderedProminent).tint(cobaltFill)
                        .controlSize(.small)
                    }
                    .padding(.vertical, 4)

                    // Quick +1/+2/-1 classroom point pills + primary guardian Call CTA
                    let primaryGuardian = p.guardians.first(where: { $0.isPrimary && !$0.phone.isEmpty }) ?? p.guardians.first(where: { !$0.phone.isEmpty })
                    let primaryDialable = primaryGuardian?.phone.filter { $0.isNumber || $0 == "+" } ?? ""
                    if onQuickAwardDelta != nil || (!primaryDialable.isEmpty && URL(string: "tel://\(primaryDialable)") != nil) {
                        HStack(spacing: 8) {
                            if let onQuickAwardDelta {
                                quickDeltaPill("+1", tint: emerald) {
                                    onQuickAwardDelta(1, L10n("seat.map.praise.1"))
                                }
                                quickDeltaPill("+2", tint: emerald) {
                                    onQuickAwardDelta(2, L10n("seat.map.praise.2"))
                                }
                                quickDeltaPill("-1", tint: crimson) {
                                    onQuickAwardDelta(-1, L10n("seat.map.remind.1"))
                                }
                            }
                            Spacer(minLength: 4)
                            if !primaryDialable.isEmpty, let tel = URL(string: "tel://\(primaryDialable)") {
                                Link(destination: tel) {
                                    Label(L10n("profile.contact.guardian"), systemImage: "phone.fill")
                                        .font(.caption.weight(.semibold))
                                        .padding(.horizontal, 10)
                                        .frame(minHeight: 36)
                                }
                                .buttonStyle(.borderedProminent)
                                .tint(cobaltFill)
                            }
                        }
                        .padding(.vertical, 2)
                    }

                    let latest = p.scoreTrends.last
                    HStack(spacing: 10) {
                        kpiTile(
                            title: L10n("feature.latest"),
                            value: latest?.score.map { "\(formatGradingScore($0))/\(formatGradingScore(latest?.fullScore ?? 100))" } ?? "—",
                            tint: cobalt
                        )
                        kpiTile(
                            title: L10n("feature.points_2"),
                            value: p.pointsTotal >= 0 ? "+\(p.pointsTotal)" : "\(p.pointsTotal)",
                            tint: p.pointsTotal >= 0 ? emerald : crimson
                        )
                        kpiTile(
                            title: L10n("feature.guardians"),
                            value: "\(p.guardians.count)",
                            tint: .primary
                        )
                    }
                    .padding(.vertical, 4)
                }

                // Attendance Summary Section
                Section(L10n("profile.attendance.summary")) {
                    HStack(spacing: 6) {
                        attendanceStatCell(L10n("rollcall.present"), p.attendanceSummary.present, AttendanceOption.present.tint)
                        attendanceStatCell(L10n("rollcall.late"), p.attendanceSummary.late, AttendanceOption.late.tint)
                        attendanceStatCell(L10n("rollcall.leave"), p.attendanceSummary.leave, AttendanceOption.leave.tint)
                        attendanceStatCell(L10n("rollcall.early_leave"), p.attendanceSummary.earlyLeave, AttendanceOption.earlyLeave.tint)
                        attendanceStatCell(L10n("rollcall.absent"), p.attendanceSummary.absent, AttendanceOption.absent.tint)
                    }
                    .padding(.vertical, 4)
                }

                Section(L10n("feature.score.trend")) {
                    if p.scoreTrends.isEmpty {
                        Text(L10n("feature.no.exam.scores.yet")).foregroundStyle(.secondary)
                    } else {
                        ForEach(Array(p.scoreTrends.suffix(5).reversed())) { pt in
                            VStack(alignment: .leading, spacing: 6) {
                                HStack {
                                    Text(pt.examTitle).font(.subheadline)
                                    Spacer()
                                    Text(pt.score.map { "\(formatGradingScore($0))/\(formatGradingScore(pt.fullScore))" } ?? L10n("feature.absent"))
                                        .font(.subheadline.weight(.bold))
                                        .monospacedDigit()
                                        .foregroundStyle(pt.score != nil ? emerald : crimson)
                                }
                                if let sc = pt.score, pt.fullScore > 0 {
                                    ProgressView(value: min(max(sc / pt.fullScore, 0), 1))
                                        .tint(cobalt)
                                }
                            }
                            .padding(.vertical, 2)
                        }
                    }
                }

                Section(L10n("feature.guardians_2")) {
                    if p.guardians.isEmpty {
                        Text(L10n("feature.no.guardian.phone.recorded")).foregroundStyle(.secondary)
                    } else {
                        ForEach(p.guardians) { g in
                            let dialable = g.phone.filter { $0.isNumber || $0 == "+" }
                            HStack(spacing: 8) {
                                VStack(alignment: .leading, spacing: 3) {
                                    HStack(spacing: 6) {
                                        Text("\(g.name) · \(g.relation)").fontWeight(.medium)
                                        if g.isPrimary {
                                            Text(L10n("guardian.primary"))
                                                .font(.caption2.weight(.semibold))
                                                .padding(.horizontal, 6)
                                                .padding(.vertical, 2)
                                                .background(cobalt.opacity(0.14), in: Capsule())
                                                .foregroundStyle(cobalt)
                                        }
                                    }
                                    if !g.phone.isEmpty {
                                        Text(g.phone)
                                            .font(.caption)
                                            .monospacedDigit()
                                            .foregroundStyle(.secondary)
                                    }
                                    if !g.wechat.isEmpty {
                                        Text("\(L10n("guardian.wechat")): \(g.wechat)")
                                            .font(.caption)
                                            .foregroundStyle(.secondary)
                                    }
                                }
                                Spacer()
                                if !dialable.isEmpty, let tel = URL(string: "tel://\(dialable)") {
                                    Link(destination: tel) {
                                        Label(L10n("feature.call"), systemImage: "phone.fill")
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                }
                                if let onDeleteGuardian {
                                    Button(role: .destructive) {
                                        onDeleteGuardian(g)
                                    } label: {
                                        Image(systemName: "trash")
                                            .font(.caption)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                    .accessibilityLabel(L10n("guardian.delete"))
                                }
                            }
                        }
                    }
                }

                Section(L10n("profile.recent.points")) {
                    if p.pointRecords.isEmpty {
                        Text(L10n("profile.no.point.records")).foregroundStyle(.secondary)
                    } else {
                        ForEach(p.pointRecords.prefix(10)) { rec in
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(rec.reason)
                                        .font(.subheadline)
                                        .strikethrough(rec.isVoided)
                                        .foregroundStyle(rec.isVoided ? .secondary : .primary)
                                    Text(String(rec.createdAt.prefix(16)).replacingOccurrences(of: "T", with: " "))
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                                Spacer()
                                if rec.isVoided {
                                    Text(L10n("points.voided"))
                                        .font(.caption2.weight(.semibold))
                                        .foregroundStyle(.secondary)
                                } else {
                                    Text(rec.delta > 0 ? "+\(rec.delta)" : "\(rec.delta)")
                                        .font(.subheadline.weight(.bold).monospacedDigit())
                                        .foregroundStyle(rec.delta >= 0 ? emerald : crimson)
                                }
                            }
                        }
                    }
                }

                Section(L10n("profile.leave.history")) {
                    if p.leaves.isEmpty {
                        Text(L10n("dash.no.leave.requests")).foregroundStyle(.secondary)
                    } else {
                        ForEach(p.leaves.prefix(10)) { lv in
                            VStack(alignment: .leading, spacing: 3) {
                                HStack {
                                    Text(localizedLeaveType(lv.leaveType))
                                        .font(.caption2.weight(.semibold))
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(cobalt.opacity(0.12), in: Capsule())
                                        .foregroundStyle(cobalt)
                                    Spacer()
                                    Text(leaveStatusLabel(lv.status))
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(leaveStatusColor(lv.status))
                                }
                                let range = formatCompactDateRange(startAt: lv.startAt, endAt: lv.endAt)
                                if !range.isEmpty {
                                    Text(range)
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                                if !lv.reason.isEmpty {
                                    Text(lv.reason)
                                        .font(.caption)
                                        .foregroundStyle(.primary)
                                }
                            }
                            .padding(.vertical, 2)
                        }
                    }
                }

                Section(L10n("profile.communications")) {
                    if p.communications.isEmpty {
                        Text(L10n("profile.no.communications")).foregroundStyle(.secondary)
                    } else {
                        ForEach(p.communications.prefix(10)) { comm in
                            VStack(alignment: .leading, spacing: 3) {
                                HStack {
                                    Text(TCTeacherFormatting.localizedCommChannel(comm.channel))
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(cobalt)
                                    Spacer()
                                    Text(String(comm.communicatedAt.prefix(16)).replacingOccurrences(of: "T", with: " "))
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                                if !comm.content.isEmpty {
                                    Text(comm.content).font(.subheadline)
                                }
                                if !comm.outcome.isEmpty {
                                    Text(comm.outcome)
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                            }
                            .padding(.vertical, 2)
                        }
                    }
                }
            } else {
                VStack(spacing: 12) {
                    Image(systemName: "exclamationmark.triangle")
                        .font(.title2)
                        .foregroundStyle(.orange)
                    Text(errorMessage ?? L10n("feature.profile.load.failed"))
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                    if let onRetry {
                        Button(L10n("app.retry"), action: onRetry)
                            .buttonStyle(.borderedProminent)
                            .controlSize(.small)
                    }
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 24)
            }
        }
        .listStyle(.insetGrouped)
    }

    private func leaveStatusLabel(_ status: String) -> String {
        switch status {
        case "pending": return L10n("dash.pending")
        case "approved": return L10n("dash.approved")
        case "rejected": return L10n("dash.rejected")
        default: return L10n("dash.returned")
        }
    }

    private func leaveStatusColor(_ status: String) -> Color {
        switch status {
        case "pending": return .orange
        case "approved": return .green
        case "rejected": return .red
        default: return .secondary
        }
    }

    private func attendanceStatCell(_ title: String, _ count: Int, _ color: Color) -> some View {
        VStack(spacing: 3) {
            Text("\(count)")
                .font(.subheadline.bold().monospacedDigit())
                .foregroundStyle(count > 0 ? color : .secondary)
            Text(title)
                .font(.caption2)
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
        .frame(maxWidth: .infinity)
    }

    private func quickDeltaPill(_ label: String, tint: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(label)
                .font(.caption.weight(.bold).monospacedDigit())
                .foregroundStyle(tint)
                .padding(.horizontal, 12)
                .frame(minWidth: 44, minHeight: 36)
                .background(tint.opacity(0.14), in: Capsule())
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .disabled(isQuickAwarding)
        .accessibilityLabel("\(L10n("profile.quick.award.hint")) \(label)")
    }

    private func kpiTile(title: String, value: String, tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.caption2)
                .foregroundStyle(.secondary)
            Text(value)
                .font(.headline.weight(.bold))
                .monospacedDigit()
                .foregroundStyle(tint)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
    }
}

/// I06: Offline Queue & Conflict Resolution Sheet (Localized + Side-by-Side Diff)
struct IOSSyncConflictsSheet: View {
    let pendingCount: Int
    var pendingOps: [LocalOutboxEntity] = []
    let conflicts: [IOSSyncConflictItem]
    var rejectedOps: [LocalOutboxEntity] = []
    var isSyncing: Bool = false
    var resolvingConflictIds: Set<String> = []
    let onRetrySync: () -> Void
    let onResolve: (String, String) -> Void
    var onDiscardRejected: ((LocalOutboxEntity) -> Void)? = nil
    var embeddedInNavigation: Bool = false
    @Environment(\.dismiss) private var dismiss
    @State private var opPendingDiscard: LocalOutboxEntity? = nil

    var body: some View {
        if embeddedInNavigation {
            conflictsListContent
        } else {
            NavigationStack {
                conflictsListContent
                    .navigationTitle(L10n("feature.sync.queue"))
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button(L10n("feature.close")) { dismiss() }
                        }
                    }
            }
        }
    }

    private var conflictsListContent: some View {
        let hasIssues = pendingCount > 0 || !conflicts.isEmpty || !rejectedOps.isEmpty
        return List {
            Section {
                HStack(spacing: 12) {
                    Image(systemName: hasIssues ? "icloud.slash.fill" : "checkmark.icloud.fill")
                        .font(.title2)
                        .foregroundStyle(!rejectedOps.isEmpty ? .red : (hasIssues ? .orange : .green))
                    VStack(alignment: .leading, spacing: 3) {
                        Text(
                            pendingCount > 0
                                ? L10n("feature.saved.locally.pending", pendingCount)
                                : (!conflicts.isEmpty
                                    ? L10n("feature.conflict.s.need.review", conflicts.count)
                                    : (!rejectedOps.isEmpty
                                        ? L10n("feature.rejected.ops", rejectedOps.count)
                                        : L10n("feature.all.records.synced")))
                        )
                        .font(.subheadline.weight(.semibold))
                        Text(L10n("feature.syncs.automatically.when.online"))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                    Button(L10n("feature.sync")) { onRetrySync() }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                        .disabled(isSyncing)
                }
                .padding(.vertical, 4)
            }
            if !pendingOps.isEmpty {
                Section(L10n("sync.pending.ops.section", pendingOps.count)) {
                    ForEach(pendingOps, id: \.operationId) { op in
                        HStack(alignment: .top, spacing: 10) {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(localizedEntityType(op.entityType))
                                    .font(.subheadline.weight(.semibold))
                                Text(TCTeacherFormatting.formatOutboxSummary(entityType: op.entityType, payloadJSON: op.payloadJSON, createdAt: op.createdAt))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(2)
                                if let errMsg = op.lastErrorMessage, !errMsg.isEmpty {
                                    Text(TCUserFacingError.sanitize(errMsg))
                                        .font(.caption)
                                        .foregroundStyle(TCAdaptiveColors.crimsonText)
                                        .lineLimit(3)
                                }
                                if op.effectiveRetryCount > 0 {
                                    let rem = op.nextRetryAt.map { max(0, Int($0.timeIntervalSinceNow.rounded(.up))) } ?? 0
                                    let retryMeta = rem > 0
                                        ? "\(L10n("tasks.offline.retry.count", op.effectiveRetryCount)) · \(L10n("tasks.offline.next.retry", rem))"
                                        : L10n("tasks.offline.retry.count", op.effectiveRetryCount)
                                    Text(retryMeta)
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                            }
                            Spacer()
                            Text(op.status == "failed" ? L10n("tasks.offline.failed.badge") : L10n("tasks.pending"))
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(op.status == "failed" ? .red : .orange)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background((op.status == "failed" ? Color.red : Color.orange).opacity(0.12), in: Capsule())
                        }
                        .padding(.vertical, 2)
                    }
                }
            }
            if !rejectedOps.isEmpty {
                Section(L10n("feature.rejected.ops", rejectedOps.count)) {
                    ForEach(rejectedOps, id: \.operationId) { op in
                        HStack(spacing: 10) {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(localizedEntityType(op.entityType))
                                    .font(.subheadline.weight(.semibold))
                                Text(TCTeacherFormatting.formatOutboxSummary(entityType: op.entityType, payloadJSON: op.payloadJSON, createdAt: op.createdAt))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(2)
                                Text(TCUserFacingError.sanitize(op.lastErrorMessage ?? L10n("feature.rejected.op.hint")))
                                    .font(.caption)
                                    .foregroundStyle(TCAdaptiveColors.crimsonText)
                            }
                            Spacer()
                            if onDiscardRejected != nil {
                                Button(L10n("feature.discard"), role: .destructive) {
                                    opPendingDiscard = op
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                            }
                        }
                        .padding(.vertical, 2)
                    }
                }
            }
            Section(L10n("feature.conflicts")) {
                if conflicts.isEmpty {
                    Text(L10n("feature.no.sync.conflicts")).foregroundStyle(.secondary)
                } else {
                    ForEach(conflicts) { c in
                        VStack(alignment: .leading, spacing: 10) {
                            HStack {
                                Text("\(localizedEntityType(c.entityType)) · \(localizedConflictType(c.conflictType))")
                                    .font(.subheadline.weight(.semibold))
                                Spacer()
                                Text("v\(c.serverVersion)")
                                    .font(.caption)
                                    .monospacedDigit()
                                    .foregroundStyle(.secondary)
                            }
                            HStack(alignment: .top, spacing: 8) {
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(L10n("feature.local.version")).font(.caption2.weight(.semibold)).foregroundStyle(.blue)
                                    Text(c.localSummary).font(.caption).lineLimit(3)
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(8)
                                .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 8))

                                VStack(alignment: .leading, spacing: 3) {
                                    Text(L10n("feature.server.version")).font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
                                    Text(c.serverSummary).font(.caption).lineLimit(3)
                                }
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .padding(8)
                                .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 8))
                            }
                            let isResolving = resolvingConflictIds.contains(c.id)
                            HStack(spacing: 10) {
                                Button(L10n("feature.keep.server")) { onResolve(c.id, "keep_server") }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                    .frame(maxWidth: .infinity)
                                    .disabled(isResolving)
                                Button(L10n("feature.keep.local")) { onResolve(c.id, "apply_client_as_new_revision") }
                                    .buttonStyle(.borderedProminent)
                                    .controlSize(.small)
                                    .frame(maxWidth: .infinity)
                                    .disabled(isResolving)
                            }
                        }
                        .padding(.vertical, 4)
                    }
                }
            }
        }
        .listStyle(.insetGrouped)
        .alert(
            L10n("sync.discard.confirm.title"),
            isPresented: Binding(
                get: { opPendingDiscard != nil },
                set: { if !$0 { opPendingDiscard = nil } }
            ),
            presenting: opPendingDiscard
        ) { targetOp in
            Button(L10n("action.cancel"), role: .cancel) {
                opPendingDiscard = nil
            }
            Button(L10n("feature.discard"), role: .destructive) {
                opPendingDiscard = nil
                onDiscardRejected?(targetOp)
            }
        } message: { _ in
            Text(L10n("sync.discard.confirm.msg"))
        }
    }
}

/// I09: Homework & Reminder Sheet
struct IOSHomeworkReminderSheet: View {
    let homeworks: [IOSHomeworkItem]
    var statsByHomeworkId: [String: LiveIOSClient.HomeworkStatsDTO] = [:]
    var remindingIds: Set<String> = []
    var onSelectHomework: ((IOSHomeworkItem) -> Void)? = nil
    let onRemind: (String) -> Void
    var embeddedInNavigation: Bool = false
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        if embeddedInNavigation {
            homeworkListContent
        } else {
            NavigationStack {
                homeworkListContent
                    .navigationTitle(L10n("feature.homework_2"))
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button(L10n("feature.close")) { dismiss() }
                        }
                    }
            }
        }
    }

    private var homeworkListContent: some View {
        List {
            if homeworks.isEmpty {
                Text(L10n("feature.no.homeworks.in.this")).foregroundStyle(.secondary)
            } else {
                ForEach(homeworks) { hw in
                    let isReminding = remindingIds.contains(hw.id)
                    let stats = statsByHomeworkId[hw.id]
                    HStack(spacing: 12) {
                        Button {
                            onSelectHomework?(hw)
                        } label: {
                            VStack(alignment: .leading, spacing: 4) {
                                HStack(spacing: 6) {
                                    Text(hw.subject)
                                        .font(.caption2.weight(.semibold))
                                        .padding(.horizontal, 8)
                                        .padding(.vertical, 2)
                                        .background(Color.blue.opacity(0.12), in: Capsule())
                                        .foregroundStyle(.blue)
                                    if let st = stats, st.total > 0 {
                                        let pct = Int(st.completionRate.rounded())
                                        Text(L10n("homework.stats.badge", st.completed, st.total, pct))
                                            .font(.caption2.weight(.semibold).monospacedDigit())
                                            .padding(.horizontal, 7)
                                            .padding(.vertical, 2)
                                            .background(
                                                (pct >= 100 ? Color.green : Color.orange).opacity(0.14),
                                                in: Capsule()
                                            )
                                            .foregroundStyle(pct >= 100 ? .green : .orange)
                                    }
                                }
                                Text(hw.title)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(.primary)
                                if let due = hw.dueAt, !due.isEmpty {
                                    Text("\(L10n("homework.field.due.at")): \(String(due.prefix(16)).replacingOccurrences(of: "T", with: " "))")
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)

                        Button { onRemind(hw.id) } label: {
                            HStack(spacing: 4) {
                                if isReminding {
                                    ProgressView().controlSize(.mini)
                                } else {
                                    Image(systemName: "bell.badge.fill").font(.caption)
                                }
                                Text(L10n("feature.remind")).font(.caption.weight(.semibold))
                            }.padding(.horizontal, 2)
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                        .disabled(isReminding)
                    }
                    .padding(.vertical, 2)
                }
            }
        }
        .listStyle(.insetGrouped)
    }
}
#endif

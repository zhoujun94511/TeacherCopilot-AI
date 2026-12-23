#if canImport(SwiftUI)
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

extension MainAdaptiveView {
    // MARK: - 4. Feishu/DingTalk Workplace Tasks & Approval Queue
    var tasksView: some View {
        let feishuBlue = TCAdaptiveColors.brandText
        let feishuBlueFill = TCAdaptiveColors.brandFill
        let emerald = TCAdaptiveColors.emeraldText
        let amber = TCAdaptiveColors.amberText
        let crimson = TCAdaptiveColors.crimsonText
        let reviewTasks = gradingTasks.filter { $0.status == "review_required" || $0.status == "pending_review" }
        let failedTasks = gradingTasks.filter { $0.status == "failed" || $0.status == "cancelled" }
        let batchAdoptTasks = reviewTasks.filter { $0.isGreenReady }
        let exceptionTasks = reviewTasks.filter { !$0.isGreenReady }
        let runningTasks = gradingTasks.filter { $0.status == "queued" || $0.status == "running" || $0.status == "processing" }
        let doneTasks = gradingTasks.filter { $0.status == "completed" || $0.status == "adopted" }
        let offlineTotalCount = pendingOps.count + rejectedOps.count

        let tabs: [(key: String, label: String)] = [
            ("review", L10n("tasks.review", reviewTasks.count)),
            ("running", L10n("tasks.running", runningTasks.count)),
            ("failed", L10n("tasks.failed.tab", failedTasks.count)),
            ("done", L10n("tasks.done", doneTasks.count)),
            ("offline", L10n("tasks.offline", offlineTotalCount)),
        ]

        return ZStack(alignment: .bottomTrailing) {
            VStack(spacing: 0) {
                topSyncStatusBanner
                // Horizontally scrollable underline tab bar (never truncates on 375pt / large Dynamic Type)
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 4) {
                        ForEach(tabs, id: \.key) { tab in
                            let selected = selectedTaskFilter == tab.key
                            Button {
                                withAnimation(.easeInOut(duration: 0.18)) {
                                    selectedTaskFilter = tab.key
                                }
                            } label: {
                                VStack(spacing: 0) {
                                    Text(tab.label)
                                        .font(.subheadline.weight(selected ? .semibold : .regular))
                                        .foregroundStyle(selected ? feishuBlue : (tab.key == "failed" && !failedTasks.isEmpty ? crimson : .secondary))
                                        .lineLimit(1)
                                        .padding(.horizontal, 12)
                                        .padding(.vertical, 11)
                                    Rectangle()
                                        .fill(selected ? feishuBlue : Color.clear)
                                        .frame(width: 24, height: 2.5)
                                        .clipShape(Capsule())
                                }
                                .frame(minHeight: 44)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityAddTraits(selected ? .isSelected : [])
                        }
                    }
                    .padding(.horizontal, 8)
                }
                .background(Color(.secondarySystemGroupedBackground))
                Divider()

                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 12) {
                        if selectedTaskFilter == "review" {
                            if reviewTasks.isEmpty {
                                feishuEmptyCard(
                                    title: L10n("tasks.no.papers.awaiting.review"),
                                    icon: "doc.text.viewfinder"
                                )
                            } else {
                                if !batchAdoptTasks.isEmpty {
                                    HStack(spacing: 10) {
                                        Image(systemName: "checkmark.seal.fill")
                                            .foregroundStyle(emerald)
                                        Text(L10n("tasks.ready.to.batch.adopt", batchAdoptTasks.count))
                                            .font(.subheadline.weight(.medium))
                                            .foregroundStyle(.primary)
                                        Spacer()
                                        Button {
                                            guard !isBatchAdopting else { return }
                                            showBatchAdoptConfirm = true
                                        } label: {
                                            HStack(spacing: 4) {
                                                if isBatchAdopting {
                                                    ProgressView().controlSize(.mini)
                                                }
                                                Text(L10n("tasks.adopt.all", batchAdoptTasks.count))
                                            }
                                            .font(.caption.weight(.semibold))
                                            .foregroundStyle(feishuBlue)
                                            .padding(.horizontal, 10)
                                            .padding(.vertical, 6)
                                            .background(feishuBlue.opacity(0.10), in: RoundedRectangle(cornerRadius: 6, style: .continuous))
                                        }
                                        .disabled(isBatchAdopting)
                                    }
                                    .padding(.horizontal, 14)
                                    .padding(.vertical, 10)
                                    .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                                }

                                if !exceptionTasks.isEmpty {
                                    Text(L10n("tasks.needs.attention", exceptionTasks.count))
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(.secondary)
                                        .padding(.horizontal, 2)

                                    VStack(spacing: 0) {
                                        ForEach(Array(exceptionTasks.enumerated()), id: \.element.id) { idx, t in
                                            Button {
                                                pushDetail(.gradingReview(taskId: t.id))
                                            } label: {
                                                HStack(spacing: 12) {
                                                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                                                        .fill(amber.opacity(0.12))
                                                        .frame(width: 36, height: 36)
                                                        .overlay(
                                                            Image(systemName: t.isUnassigned ? "person.crop.circle.badge.questionmark" : "exclamationmark.triangle.fill")
                                                                .font(.system(size: 15, weight: .semibold))
                                                                .foregroundStyle(amber)
                                                        )
                                                    VStack(alignment: .leading, spacing: 3) {
                                                        HStack(spacing: 6) {
                                                            Text(t.studentName)
                                                                .font(.subheadline.weight(.semibold))
                                                                .foregroundStyle(.primary)
                                                                .lineLimit(1)
                                                            if t.isUnassigned {
                                                                Text(L10n("tasks.unassigned"))
                                                                    .font(.caption2.weight(.semibold))
                                                                    .foregroundStyle(.red)
                                                                    .padding(.horizontal, 6)
                                                                    .padding(.vertical, 2)
                                                                    .background(Color.red.opacity(0.12), in: RoundedRectangle(cornerRadius: 4, style: .continuous))
                                                            }
                                                            if t.lowConfidenceCount > 0 {
                                                                Text(L10n("tasks.flagged", t.lowConfidenceCount))
                                                                    .font(.caption2.weight(.semibold))
                                                                    .foregroundStyle(amber)
                                                                    .padding(.horizontal, 6)
                                                                    .padding(.vertical, 2)
                                                                    .background(amber.opacity(0.12), in: RoundedRectangle(cornerRadius: 4, style: .continuous))
                                                            }
                                                        }
                                                        Text(
                                                            L10n(
                                                                "tasks.ai.suggestion",
                                                                t.examTitle,
                                                                formatGradingScore(t.totalScore ?? 0),
                                                                formatGradingScore(t.fullScore ?? 100)
                                                            )
                                                        )
                                                        .font(.caption.monospacedDigit())
                                                        .foregroundStyle(.secondary)
                                                        .lineLimit(1)
                                                    }
                                                    Spacer()
                                                    Image(systemName: "chevron.right")
                                                        .font(.caption.weight(.semibold))
                                                        .foregroundStyle(.tertiary)
                                                }
                                                .padding(.horizontal, 14)
                                                .padding(.vertical, 12)
                                                .contentShape(Rectangle())
                                            }
                                            .buttonStyle(.plain)
                                            if idx < exceptionTasks.count - 1 {
                                                Divider().padding(.leading, 62)
                                            }
                                        }
                                    }
                                    .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                                }

                                if !batchAdoptTasks.isEmpty {
                                    VStack(spacing: 0) {
                                        ForEach(Array(batchAdoptTasks.enumerated()), id: \.element.id) { idx, t in
                                            Button {
                                                pushDetail(.gradingReview(taskId: t.id))
                                            } label: {
                                                HStack(spacing: 12) {
                                                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                                                        .fill(emerald.opacity(0.12))
                                                        .frame(width: 36, height: 36)
                                                        .overlay(
                                                            Image(systemName: "doc.text.fill")
                                                                .font(.system(size: 15, weight: .semibold))
                                                                .foregroundStyle(emerald)
                                                        )
                                                    VStack(alignment: .leading, spacing: 2) {
                                                        Text(t.studentName)
                                                            .font(.subheadline.weight(.semibold))
                                                            .foregroundStyle(.primary)
                                                        Text(t.examTitle)
                                                            .font(.caption)
                                                            .foregroundStyle(.secondary)
                                                            .lineLimit(1)
                                                    }
                                                    Spacer()
                                                    Text("\(formatGradingScore(t.totalScore ?? 0))/\(formatGradingScore(t.fullScore ?? 100))")
                                                        .font(.subheadline.weight(.semibold).monospacedDigit())
                                                        .foregroundStyle(emerald)
                                                    Image(systemName: "chevron.right")
                                                        .font(.caption.weight(.semibold))
                                                        .foregroundStyle(.tertiary)
                                                }
                                                .padding(.horizontal, 14)
                                                .padding(.vertical, 12)
                                                .contentShape(Rectangle())
                                            }
                                            .buttonStyle(.plain)
                                            if idx < batchAdoptTasks.count - 1 {
                                                Divider().padding(.leading, 62)
                                            }
                                        }
                                    }
                                    .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                                }
                            }
                        } else if selectedTaskFilter == "failed" {
                            if failedTasks.isEmpty {
                                feishuEmptyCard(
                                    title: L10n("tasks.no.grading.tasks.here"),
                                    icon: "checkmark.seal"
                                )
                            } else {
                                VStack(spacing: 0) {
                                    ForEach(Array(failedTasks.enumerated()), id: \.element.id) { idx, t in
                                        let isRetrying = retryingTaskIds.contains(t.id)
                                        HStack(spacing: 12) {
                                            Button {
                                                pushDetail(.gradingReview(taskId: t.id))
                                            } label: {
                                                HStack(spacing: 12) {
                                                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                                                        .fill(Color.red.opacity(0.12))
                                                        .frame(width: 36, height: 36)
                                                        .overlay(
                                                            Image(systemName: "xmark.octagon.fill")
                                                                .font(.system(size: 15, weight: .semibold))
                                                                .foregroundStyle(.red)
                                                        )
                                                    VStack(alignment: .leading, spacing: 3) {
                                                        HStack(spacing: 6) {
                                                            Text("\(t.studentName) · \(t.examTitle)")
                                                                .font(.subheadline.weight(.semibold))
                                                                .foregroundStyle(.primary)
                                                                .lineLimit(1)
                                                            Text(t.status == "cancelled" ? L10n("tasks.cancelled") : L10n("dash.failed"))
                                                                .font(.caption2.weight(.semibold))
                                                                .foregroundStyle(.red)
                                                                .padding(.horizontal, 6)
                                                                .padding(.vertical, 2)
                                                                .background(Color.red.opacity(0.12), in: RoundedRectangle(cornerRadius: 4, style: .continuous))
                                                        }
                                                        if let err = t.errorMessage, !err.isEmpty {
                                                            Text(TCUserFacingError.sanitize(err))
                                                                .font(.caption)
                                                                .foregroundStyle(.secondary)
                                                                .lineLimit(2)
                                                        }
                                                    }
                                                }
                                                .frame(maxWidth: .infinity, alignment: .leading)
                                                .contentShape(Rectangle())
                                            }
                                            .buttonStyle(.plain)

                                            if t.status == "failed" {
                                                Button {
                                                    guard !retryingTaskIds.contains(t.id) else { return }
                                                    retryingTaskIds.insert(t.id)
                                                    Task {
                                                        defer { retryingTaskIds.remove(t.id) }
                                                        do {
                                                            try await LiveIOSClient.retryAiTask(session: session, taskId: t.id)
                                                            if let refreshed = try? await LiveIOSClient.fetchAiTasks(session: session) {
                                                                gradingTasks = refreshed
                                                                lastGradingTasksRefreshAt = Date()
                                                            }
                                                            toastBanner = L10n("tasks.retry.queued")
                                                            triggerHaptic()
                                                        } catch {
                                                            toastBanner = TCUserFacingError.message(for: error)
                                                        }
                                                    }
                                                } label: {
                                                    if isRetrying {
                                                        ProgressView().controlSize(.mini)
                                                    } else {
                                                        Text(L10n("tasks.retry.btn"))
                                                    }
                                                }
                                                .buttonStyle(.bordered)
                                                .controlSize(.small)
                                                .disabled(isRetrying)
                                            } else {
                                                Image(systemName: "chevron.right")
                                                    .font(.caption.weight(.semibold))
                                                    .foregroundStyle(.tertiary)
                                            }
                                        }
                                        .padding(.horizontal, 14)
                                        .padding(.vertical, 12)
                                        if idx < failedTasks.count - 1 {
                                            Divider().padding(.leading, 62)
                                        }
                                    }
                                }
                                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                            }
                        } else if selectedTaskFilter == "offline" {
                            if pendingOps.isEmpty && rejectedOps.isEmpty {
                                feishuEmptyCard(
                                    title: L10n("tasks.all.records.synced"),
                                    icon: "checkmark.icloud.fill"
                                )
                            } else {
                                HStack(spacing: 10) {
                                    Image(systemName: "arrow.triangle.2.circlepath.circle.fill")
                                        .foregroundStyle(feishuBlue)
                                    Text(L10n("feature.saved.locally.pending", pendingOps.count))
                                        .font(.subheadline.weight(.medium))
                                        .foregroundStyle(.primary)
                                    Spacer()
                                    Button {
                                        guard !isSyncing else { return }
                                        toastBanner = L10n("tasks.offline.sync.triggered")
                                        triggerHaptic()
                                        Task {
                                            await manualRetryOutboxSync(refreshAfter: true)
                                        }
                                    } label: {
                                        HStack(spacing: 4) {
                                            if isSyncing {
                                                ProgressView().controlSize(.mini)
                                            }
                                            Text(L10n("tasks.offline.sync.now"))
                                        }
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(.white)
                                        .padding(.horizontal, 12)
                                        .padding(.vertical, 6)
                                        .background(isSyncing ? Color.secondary : feishuBlueFill, in: RoundedRectangle(cornerRadius: 6, style: .continuous))
                                    }
                                    .disabled(isSyncing)
                                }
                                .padding(.horizontal, 14)
                                .padding(.vertical, 10)
                                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                                if !rejectedOps.isEmpty {
                                    VStack(spacing: 0) {
                                        ForEach(Array(rejectedOps.enumerated()), id: \.element.operationId) { idx, op in
                                            HStack {
                                                VStack(alignment: .leading, spacing: 3) {
                                                    Text(localizedEntityType(op.entityType))
                                                        .font(.subheadline.weight(.medium))
                                                    Text(TCTeacherFormatting.formatOutboxSummary(entityType: op.entityType, payloadJSON: op.payloadJSON, createdAt: op.createdAt))
                                                        .font(.caption)
                                                        .foregroundStyle(.secondary)
                                                        .lineLimit(2)
                                                    Text(TCUserFacingError.sanitize(op.lastErrorMessage ?? L10n("feature.rejected.op.hint")))
                                                        .font(.caption)
                                                        .foregroundStyle(crimson)
                                                        .lineLimit(3)
                                                }
                                                Spacer()
                                                Button(L10n("feature.discard"), role: .destructive) {
                                                    rejectedOpPendingDiscard = op
                                                }
                                                .buttonStyle(.bordered)
                                                .controlSize(.small)
                                            }
                                            .padding(.horizontal, 14)
                                            .padding(.vertical, 12)
                                            if idx < rejectedOps.count - 1 {
                                                Divider().padding(.leading, 14)
                                            }
                                        }
                                    }
                                    .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                                }
                                if !pendingOps.isEmpty {
                                    VStack(spacing: 0) {
                                        ForEach(Array(pendingOps.enumerated()), id: \.element.operationId) { idx, op in
                                            HStack(alignment: .top, spacing: 8) {
                                                VStack(alignment: .leading, spacing: 3) {
                                                    Text(localizedEntityType(op.entityType))
                                                        .font(.subheadline.weight(.medium))
                                                    Text(TCTeacherFormatting.formatOutboxSummary(entityType: op.entityType, payloadJSON: op.payloadJSON, createdAt: op.createdAt))
                                                        .font(.caption)
                                                        .foregroundStyle(.secondary)
                                                        .lineLimit(2)
                                                    if let errMsg = op.lastErrorMessage, !errMsg.isEmpty {
                                                        Text(TCUserFacingError.sanitize(errMsg))
                                                            .font(.caption)
                                                            .foregroundStyle(crimson)
                                                            .lineLimit(2)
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
                                                    .foregroundStyle(op.status == "failed" ? .red : amber)
                                                    .padding(.horizontal, 8)
                                                    .padding(.vertical, 3)
                                                    .background((op.status == "failed" ? Color.red : amber).opacity(0.12), in: RoundedRectangle(cornerRadius: 4, style: .continuous))
                                            }
                                            .padding(.horizontal, 14)
                                            .padding(.vertical, 12)
                                            if idx < pendingOps.count - 1 {
                                                Divider().padding(.leading, 14)
                                            }
                                        }
                                    }
                                    .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                                }
                            }
                        } else {
                            let listItems = selectedTaskFilter == "running" ? runningTasks : doneTasks
                            if listItems.isEmpty {
                                feishuEmptyCard(
                                    title: L10n("tasks.no.grading.tasks.here"),
                                    icon: "doc.text.viewfinder"
                                )
                            } else {
                                VStack(spacing: 0) {
                                    ForEach(Array(listItems.enumerated()), id: \.element.id) { idx, t in
                                        let isDone = t.status == "completed" || t.status == "adopted"
                                        let isCancelling = cancellingTaskIds.contains(t.id)
                                        HStack(spacing: 12) {
                                            Button {
                                                pushDetail(.gradingReview(taskId: t.id))
                                            } label: {
                                                HStack(spacing: 12) {
                                                    VStack(alignment: .leading, spacing: 3) {
                                                        Text("\(t.studentName) · \(t.examTitle)")
                                                            .font(.subheadline.weight(.medium))
                                                            .foregroundStyle(.primary)
                                                            .lineLimit(1)
                                                        if let sc = t.totalScore {
                                                            Text("\(formatGradingScore(sc))/\(formatGradingScore(t.fullScore ?? 100))")
                                                                .font(.caption.weight(.semibold).monospacedDigit())
                                                                .foregroundStyle(emerald)
                                                        }
                                                    }
                                                    Spacer()
                                                    Text(isDone ? L10n("tasks.adopted") : L10n("tasks.running_2"))
                                                        .font(.caption2.weight(.semibold))
                                                        .foregroundStyle(isDone ? emerald : .secondary)
                                                        .padding(.horizontal, 8)
                                                        .padding(.vertical, 3)
                                                        .background((isDone ? emerald.opacity(0.12) : Color(.tertiarySystemFill)), in: RoundedRectangle(cornerRadius: 4, style: .continuous))
                                                    if isDone {
                                                        Image(systemName: "chevron.right")
                                                            .font(.caption.weight(.semibold))
                                                            .foregroundStyle(.tertiary)
                                                    }
                                                }
                                                .contentShape(Rectangle())
                                            }
                                            .buttonStyle(.plain)

                                            if !isDone {
                                                Button(role: .destructive) {
                                                    guard !cancellingTaskIds.contains(t.id) else { return }
                                                    taskPendingCancel = t
                                                } label: {
                                                    if isCancelling {
                                                        ProgressView().controlSize(.mini)
                                                    } else {
                                                        Text(L10n("tasks.cancel.btn"))
                                                    }
                                                }
                                                .buttonStyle(.bordered)
                                                .controlSize(.small)
                                                .disabled(isCancelling)
                                            }
                                        }
                                        .padding(.horizontal, 14)
                                        .padding(.vertical, 12)
                                        if idx < listItems.count - 1 {
                                            Divider().padding(.leading, 14)
                                        }
                                    }
                                }
                                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                            }
                        }
                    }
                    .padding(.horizontal, 14)
                    .padding(.top, 12)
                    .padding(.bottom, 84)
                }
                .background(Color(.systemGroupedBackground))
                .refreshable {
                    if let refreshed = try? await LiveIOSClient.fetchAiTasks(session: session) {
                        gradingTasks = refreshed
                        lastGradingTasksRefreshAt = Date()
                    }
                }
            }

            // Bottom-right compact Feishu 10pt action button
            Button {
                pushDetail(.gradingStudio)
            } label: {
                Label(L10n("tasks.scan"), systemImage: "camera.fill")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 12)
                    .background(feishuBlueFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    .shadow(color: feishuBlueFill.opacity(0.25), radius: 6, y: 3)
            }
            .padding(.trailing, 16)
            .padding(.bottom, 16)
        }
        .alert(L10n("tasks.batch.adopt.confirm.title"), isPresented: $showBatchAdoptConfirm) {
            Button(L10n("action.cancel"), role: .cancel) {}
            Button(L10n("action.confirm")) {
                guard !isBatchAdopting else { return }
                isBatchAdopting = true
                Task {
                    defer { isBatchAdopting = false }
                    do {
                        let cnt = try await LiveIOSClient.batchAdoptGreenTasks(session: session)
                        if let refreshed = try? await LiveIOSClient.fetchAiTasks(session: session) {
                            gradingTasks = refreshed
                            lastGradingTasksRefreshAt = Date()
                        }
                        dashboardOverview = try? await LiveIOSClient.fetchDashboardOverview(session: session, classId: activeClass?.id)
                        toastBanner = L10n("tasks.batch.adopted.papers", cnt)
                        triggerHaptic()
                    } catch {
                        toastBanner = TCUserFacingError.message(for: error)
                    }
                }
            }
        } message: {
            Text(L10n("tasks.batch.adopt.confirm.msg", batchAdoptTasks.count))
        }
        .alert(
            L10n("tasks.cancel.confirm.title"),
            isPresented: Binding(
                get: { taskPendingCancel != nil },
                set: { if !$0 { taskPendingCancel = nil } }
            ),
            presenting: taskPendingCancel
        ) { target in
            Button(L10n("action.cancel"), role: .cancel) {
                taskPendingCancel = nil
            }
            Button(L10n("tasks.cancel.btn"), role: .destructive) {
                taskPendingCancel = nil
                guard !cancellingTaskIds.contains(target.id) else { return }
                cancellingTaskIds.insert(target.id)
                Task {
                    defer { cancellingTaskIds.remove(target.id) }
                    do {
                        try await LiveIOSClient.cancelGradingTask(session: session, taskId: target.id)
                        if let refreshed = try? await LiveIOSClient.fetchAiTasks(session: session) {
                            gradingTasks = refreshed
                            lastGradingTasksRefreshAt = Date()
                        }
                        toastBanner = L10n("tasks.cancelled.toast")
                        triggerHaptic()
                    } catch {
                        toastBanner = TCUserFacingError.message(for: error)
                    }
                }
            }
        } message: { target in
            Text(L10n("tasks.cancel.confirm.msg", "\(target.studentName) · \(target.examTitle)"))
        }
        .alert(
            L10n("sync.discard.confirm.title"),
            isPresented: Binding(
                get: { rejectedOpPendingDiscard != nil },
                set: { if !$0 { rejectedOpPendingDiscard = nil } }
            ),
            presenting: rejectedOpPendingDiscard
        ) { targetOp in
            Button(L10n("action.cancel"), role: .cancel) {
                rejectedOpPendingDiscard = nil
            }
            Button(L10n("feature.discard"), role: .destructive) {
                rejectedOpPendingDiscard = nil
                modelContext.delete(targetOp)
                try? modelContext.save()
                recomputeLocalSyncState()
            }
        } message: { _ in
            Text(L10n("sync.discard.confirm.msg"))
        }
        .navigationTitle(L10n("tab.tasks"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    pushDetail(.homework)
                } label: {
                    Image(systemName: "doc.text")
                }
                .accessibilityLabel(L10n("dash.homework"))
            }
        }
        .task(id: selectedSection == .tasks && scenePhase == .active) {
            guard selectedSection == .tasks && scenePhase == .active else { return }
            if let last = lastGradingTasksRefreshAt, Date().timeIntervalSince(last) < 3.0 {
                return
            }
            if let refreshed = try? await LiveIOSClient.fetchAiTasks(session: session) {
                guard !Task.isCancelled else { return }
                gradingTasks = refreshed
                lastGradingTasksRefreshAt = Date()
            }
        }
        .task(id: selectedSection == .tasks && scenePhase == .active && !runningTasks.isEmpty) {
            guard selectedSection == .tasks && scenePhase == .active && !runningTasks.isEmpty else { return }
            let normalIntervals: [Int] = [4, 6, 10]
            let failureIntervals: [Int] = [8, 16, 30]
            var pollStep = 0
            var failureStep = 0
            while !Task.isCancelled {
                let delaySeconds = failureStep > 0
                    ? failureIntervals[min(failureStep - 1, failureIntervals.count - 1)]
                    : normalIntervals[min(pollStep, normalIntervals.count - 1)]
                try? await Task.sleep(for: .seconds(delaySeconds))
                guard !Task.isCancelled else { break }
                do {
                    let refreshed = try await LiveIOSClient.fetchAiTasks(session: session)
                    guard !Task.isCancelled else { break }
                    gradingTasks = refreshed
                    lastGradingTasksRefreshAt = Date()
                    failureStep = 0
                    pollStep += 1
                    let stillRunning = refreshed.contains {
                        $0.status == "queued" || $0.status == "processing" || $0.status == "running"
                    }
                    if !stillRunning { break }
                } catch is CancellationError {
                    break
                } catch {
                    failureStep += 1
                }
            }
        }
    }

    private func feishuEmptyCard(title: String, icon: String) -> some View {
        VStack(spacing: 8) {
            Image(systemName: icon)
                .font(.system(size: 28))
                .foregroundStyle(.tertiary)
            Text(title)
                .font(.subheadline)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 44)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
    }

}
#endif

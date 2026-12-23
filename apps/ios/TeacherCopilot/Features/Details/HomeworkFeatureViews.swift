#if canImport(SwiftUI)
import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

/// Sheet for creating a new class homework (POST /classes/{id}/homeworks).
struct IOSHomeworkCreateSheet: View {
    let session: LiveSessionInfo
    let classId: String
    let onCreated: () -> Void
    let onToast: (String) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var title: String = ""
    @State private var subject: String = TCSubjectPreference.lastUsed
    @State private var content: String = ""
    @State private var hasDueDate: Bool = true
    @State private var dueAt: Date = Calendar.current.date(byAdding: .day, value: 1, to: Date()) ?? Date()
    @State private var submitting: Bool = false
    @State private var errorMsg: String? = nil

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(L10n("homework.field.title"), text: $title)
                    TextField(L10n("homework.field.subject"), text: $subject)
                    TextField(L10n("homework.field.content"), text: $content, axis: .vertical)
                        .lineLimit(3...6)
                }
                Section {
                    Toggle(L10n("homework.field.due.toggle"), isOn: $hasDueDate)
                    if hasDueDate {
                        DatePicker(L10n("homework.field.due.at"), selection: $dueAt)
                    }
                }
                if let err = errorMsg, !err.isEmpty {
                    Section {
                        Text(err)
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }
                }
            }
            .navigationTitle(L10n("homework.create.title"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(L10n("action.cancel")) { dismiss() }
                        .disabled(submitting)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(L10n("action.confirm")) {
                        submit()
                    }
                    .disabled(
                        submitting
                            || title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                            || subject.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                    )
                }
            }
        }
    }

    private func submit() {
        guard !submitting else { return }
        let trimmedTitle = title.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimmedSubject = subject.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmedTitle.isEmpty, !trimmedSubject.isEmpty else { return }
        submitting = true
        errorMsg = nil
        let targetDue = hasDueDate ? dueAt : nil
        let targetContent = content
        Task {
            defer { submitting = false }
            do {
                _ = try await LiveIOSClient.createHomework(
                    session: session,
                    classId: classId,
                    title: trimmedTitle,
                    subject: trimmedSubject,
                    content: targetContent,
                    dueAt: targetDue
                )
                TCSubjectPreference.save(trimmedSubject)
                onToast(L10n("homework.created.toast"))
                onCreated()
                dismiss()
            } catch is CancellationError {
                return
            } catch {
                errorMsg = TCUserFacingError.message(for: error)
            }
        }
    }
}

/// Per-student homework submission check-in sheet (toggle submitted/missing, Mark All Submitted, Save, Remind).
struct IOSHomeworkCheckinSheet: View {
    let session: LiveSessionInfo
    let homework: IOSHomeworkItem
    let onSaved: (LiveIOSClient.HomeworkStatsDTO?) -> Void
    let onRemind: (String) -> Void
    let onToast: (String) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var submissions: [LiveIOSClient.HomeworkSubmissionDTO] = []
    @State private var statusMap: [String: String] = [:]
    @State private var searchText: String = ""
    @State private var loading: Bool = true
    @State private var saving: Bool = false
    @State private var loadError: String? = nil
    @State private var showUnsavedRemindAlert: Bool = false

    private var hasUnsavedChanges: Bool {
        submissions.contains { sub in
            (statusMap[sub.studentId] ?? sub.status) != sub.status
        }
    }

    private var filteredSubmissions: [LiveIOSClient.HomeworkSubmissionDTO] {
        let q = searchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return submissions }
        return submissions.filter {
            $0.studentName.localizedCaseInsensitiveContains(q)
                || $0.studentNo.localizedCaseInsensitiveContains(q)
        }
    }

    private var completedCount: Int {
        submissions.filter {
            let st = statusMap[$0.studentId] ?? $0.status
            return st == "submitted" || st == "graded"
        }.count
    }

    private var completionPct: Int {
        guard !submissions.isEmpty else { return 0 }
        return Int((Double(completedCount) / Double(submissions.count) * 100.0).rounded())
    }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                if !submissions.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            Text(L10n("homework.stats.badge", completedCount, submissions.count, completionPct))
                                .font(.subheadline.weight(.semibold).monospacedDigit())
                                .foregroundStyle(completionPct >= 100 ? .green : .primary)
                            Spacer()
                            Button(L10n("homework.checkin.mark.all")) {
                                for sub in submissions where (statusMap[sub.studentId] ?? sub.status) != "graded" {
                                    statusMap[sub.studentId] = "submitted"
                                }
                            }
                            .font(.caption.weight(.semibold))
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .disabled(saving)
                        }
                        ProgressView(value: submissions.isEmpty ? 0 : Double(completedCount) / Double(submissions.count))
                            .tint(completionPct >= 100 ? .green : .accentColor)
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 10)
                    .background(Color(.secondarySystemGroupedBackground))
                    Divider()
                }

                Group {
                    if loading {
                        ProgressView()
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                    } else if let err = loadError {
                        VStack(spacing: 12) {
                            Text(err)
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                                .multilineTextAlignment(.center)
                            Button(L10n("app.retry")) {
                                Task { await loadData() }
                            }
                            .buttonStyle(.borderedProminent)
                            .controlSize(.small)
                        }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                    } else if submissions.isEmpty {
                        ContentUnavailableView(
                            L10n("rollcall.no.students.in.this"),
                            systemImage: "person.2"
                        )
                    } else {
                        List {
                            if filteredSubmissions.isEmpty {
                                ContentUnavailableView.search(text: searchText)
                            } else {
                                ForEach(filteredSubmissions) { sub in
                                    let currentStatus = statusMap[sub.studentId] ?? sub.status
                                    let isDone = currentStatus == "submitted" || currentStatus == "graded"
                                    Button {
                                        guard currentStatus != "graded" else { return }
                                        statusMap[sub.studentId] = isDone ? "missing" : "submitted"
                                    } label: {
                                        HStack(spacing: 12) {
                                            Image(systemName: isDone ? "checkmark.circle.fill" : "circle")
                                                .font(.title3)
                                                .foregroundStyle(isDone ? .green : (currentStatus == "missing" ? .red : .secondary))
                                            VStack(alignment: .leading, spacing: 2) {
                                                Text(sub.studentName)
                                                    .font(.body.weight(.medium))
                                                    .foregroundStyle(.primary)
                                                if !sub.studentNo.isEmpty {
                                                    Text(sub.studentNo)
                                                        .font(.caption.monospacedDigit())
                                                        .foregroundStyle(.secondary)
                                                }
                                            }
                                            Spacer()
                                            Text(statusLabel(currentStatus))
                                                .font(.caption.weight(.semibold))
                                                .padding(.horizontal, 8)
                                                .padding(.vertical, 3)
                                                .background(statusColor(currentStatus).opacity(0.14), in: Capsule())
                                                .foregroundStyle(statusColor(currentStatus))
                                        }
                                        .contentShape(Rectangle())
                                    }
                                    .buttonStyle(.plain)
                                }
                            }
                        }
                        .listStyle(.insetGrouped)
                        .searchable(text: $searchText, prompt: L10n("student.picker.search"))
                    }
                }

                if !submissions.isEmpty {
                    Divider()
                    HStack(spacing: 10) {
                        Button {
                            if hasUnsavedChanges {
                                showUnsavedRemindAlert = true
                            } else {
                                onRemind(homework.id)
                            }
                        } label: {
                            Label(L10n("feature.remind"), systemImage: "bell.badge")
                                .font(.subheadline.weight(.medium))
                                .frame(maxWidth: .infinity)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.large)
                        .disabled(saving)

                        Button {
                            saveSubmissions(thenRemind: false)
                        } label: {
                            HStack(spacing: 6) {
                                if saving { ProgressView().tint(.white) }
                                Text(L10n("homework.checkin.save"))
                                    .font(.subheadline.weight(.semibold))
                            }
                            .frame(maxWidth: .infinity)
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.large)
                        .disabled(saving)
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 10)
                    .background(.bar)
                }
            }
            .navigationTitle(homework.title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(L10n("feature.close")) { dismiss() }
                        .disabled(saving)
                }
            }
            .task(id: homework.id) {
                await loadData()
            }
            .alert(L10n("homework.checkin.remind.unsaved.title"), isPresented: $showUnsavedRemindAlert) {
                Button(L10n("action.cancel"), role: .cancel) {}
                Button(L10n("homework.checkin.save_and_remind")) {
                    saveSubmissions(thenRemind: true)
                }
            } message: {
                Text(L10n("homework.checkin.remind.unsaved.msg"))
            }
        }
    }

    private func statusLabel(_ status: String) -> String {
        switch status {
        case "submitted": return L10n("homework.status.submitted")
        case "graded": return L10n("homework.status.graded")
        case "missing": return L10n("homework.status.missing")
        default: return L10n("homework.status.pending")
        }
    }

    private func statusColor(_ status: String) -> Color {
        switch status {
        case "submitted", "graded": return .green
        case "missing": return .red
        default: return .orange
        }
    }

    private func loadData() async {
        loading = true
        loadError = nil
        do {
            let fetched = try await LiveIOSClient.listHomeworkSubmissions(session: session, homeworkId: homework.id)
            guard !Task.isCancelled else { return }
            submissions = fetched
            statusMap = Dictionary(fetched.map { ($0.studentId, $0.status) }, uniquingKeysWith: { _, latest in latest })
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled else { return }
            loadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled else { return }
        loading = false
    }

    private func saveSubmissions(thenRemind: Bool) {
        guard !saving, !submissions.isEmpty else { return }
        saving = true
        let items: [(studentId: String, status: String)] = submissions.map { sub in
            let nextStatus = statusMap[sub.studentId] ?? sub.status
            return (sub.studentId, nextStatus)
        }
        Task {
            defer { saving = false }
            do {
                try await LiveIOSClient.upsertHomeworkSubmissions(
                    session: session,
                    homeworkId: homework.id,
                    submissions: items
                )
                let stats = try? await LiveIOSClient.getHomeworkStats(session: session, homeworkId: homework.id)
                onSaved(stats)
                onToast(L10n("homework.checkin.saved"))
                if thenRemind {
                    onRemind(homework.id)
                } else {
                    dismiss()
                }
            } catch is CancellationError {
                return
            } catch {
                onToast(TCUserFacingError.message(for: error))
            }
        }
    }
}
#endif

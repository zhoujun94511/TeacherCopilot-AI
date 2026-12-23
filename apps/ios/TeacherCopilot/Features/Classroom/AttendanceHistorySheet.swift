#if canImport(SwiftUI)
import SwiftUI

/// Historical attendance sessions & per-student records viewer (GET /classes/{id}/attendance/sessions & /records).
struct IOSAttendanceHistorySheet: View {
    let session: LiveSessionInfo
    let classId: String
    let className: String

    @Environment(\.dismiss) private var dismiss
    @State private var sessions: [LiveIOSClient.AttendanceSessionDTO] = []
    @State private var loading: Bool = true
    @State private var loadError: String? = nil

    var body: some View {
        NavigationStack {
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
                            Task { await loadSessions() }
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.small)
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if sessions.isEmpty {
                    ContentUnavailableView(
                        L10n("rollcall.history.empty"),
                        systemImage: "clock.arrow.circlepath",
                        description: Text(className)
                    )
                } else {
                    List {
                        ForEach(sessions) { item in
                            NavigationLink {
                                IOSAttendanceSessionRecordsView(session: session, attendanceSession: item)
                            } label: {
                                HStack(spacing: 10) {
                                    VStack(alignment: .leading, spacing: 3) {
                                        Text("\(item.sessionDate) · \(item.periodLabel)")
                                            .font(.subheadline.weight(.semibold))
                                            .monospacedDigit()
                                        if !item.note.isEmpty {
                                            Text(item.note)
                                                .font(.caption)
                                                .foregroundStyle(.secondary)
                                                .lineLimit(1)
                                        }
                                    }
                                    Spacer()
                                    Text(localizedSyncFieldValue(item.status))
                                        .font(.caption2.weight(.semibold))
                                        .padding(.horizontal, 7)
                                        .padding(.vertical, 3)
                                        .background(
                                            (item.status == "locked" ? Color.secondary : Color.green).opacity(0.14),
                                            in: Capsule()
                                        )
                                        .foregroundStyle(item.status == "locked" ? Color.secondary : Color.green)
                                }
                                .padding(.vertical, 2)
                            }
                        }
                    }
                    .listStyle(.insetGrouped)
                    .refreshable {
                        await loadSessions()
                    }
                }
            }
            .navigationTitle(L10n("rollcall.history.title"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(L10n("feature.close")) { dismiss() }
                }
            }
            .task(id: classId) {
                await loadSessions()
            }
        }
    }

    private func loadSessions() async {
        loading = true
        loadError = nil
        do {
            let fetched = try await LiveIOSClient.listAttendanceSessions(session: session, classId: classId)
            guard !Task.isCancelled else { return }
            sessions = fetched
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled else { return }
            loadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled else { return }
        loading = false
    }
}

private struct IOSAttendanceSessionRecordsView: View {
    let session: LiveSessionInfo
    let attendanceSession: LiveIOSClient.AttendanceSessionDTO

    @State private var records: [LiveIOSClient.AttendanceRecordDTO] = []
    @State private var loading: Bool = true

    private func count(_ status: String) -> Int {
        records.filter { $0.status == status }.count
    }

    var body: some View {
        Group {
            if loading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if records.isEmpty {
                ContentUnavailableView(
                    L10n("rollcall.history.records.empty"),
                    systemImage: "person.3"
                )
            } else {
                List {
                    Section {
                        HStack(spacing: 8) {
                            summaryPill(L10n("rollcall.present"), count("present"), AttendanceOption.present.tint)
                            summaryPill(L10n("rollcall.late"), count("late"), AttendanceOption.late.tint)
                            summaryPill(L10n("rollcall.leave"), count("leave"), AttendanceOption.leave.tint)
                            summaryPill(L10n("rollcall.early_leave"), count("early_leave"), AttendanceOption.earlyLeave.tint)
                            summaryPill(L10n("rollcall.absent"), count("absent"), AttendanceOption.absent.tint)
                        }
                        .padding(.vertical, 4)
                    }
                    Section {
                        ForEach(records) { rec in
                            let opt = AttendanceOption(rawValue: rec.status) ?? .present
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(rec.studentName)
                                        .font(.subheadline.weight(.medium))
                                    if !rec.studentNo.isEmpty {
                                        Text(rec.studentNo)
                                            .font(.caption2.monospacedDigit())
                                            .foregroundStyle(.secondary)
                                    }
                                    if !rec.remark.isEmpty {
                                        Text(rec.remark)
                                            .font(.caption)
                                            .foregroundStyle(.secondary)
                                    }
                                }
                                Spacer()
                                Text(opt.fullLabel(isEN: false))
                                    .font(.caption.weight(.semibold))
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 3)
                                    .background(opt.tint.opacity(0.14), in: Capsule())
                                    .foregroundStyle(opt.tint)
                            }
                        }
                    }
                }
                .listStyle(.insetGrouped)
            }
        }
        .navigationTitle("\(attendanceSession.sessionDate) · \(attendanceSession.periodLabel)")
        .navigationBarTitleDisplayMode(.inline)
        .task(id: attendanceSession.id) {
            loading = true
            if let fetched = try? await LiveIOSClient.listAttendanceRecords(session: session, sessionId: attendanceSession.id) {
                guard !Task.isCancelled else { return }
                records = fetched
            }
            guard !Task.isCancelled else { return }
            loading = false
        }
    }

    private func summaryPill(_ title: String, _ num: Int, _ tint: Color) -> some View {
        VStack(spacing: 2) {
            Text("\(num)")
                .font(.subheadline.bold().monospacedDigit())
                .foregroundStyle(num > 0 ? tint : .secondary)
            Text(title)
                .font(.caption2)
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
        .frame(maxWidth: .infinity)
    }
}
#endif

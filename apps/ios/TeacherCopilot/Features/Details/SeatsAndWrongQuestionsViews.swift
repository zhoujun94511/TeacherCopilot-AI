#if canImport(SwiftUI)
import SwiftData
import SwiftUI

struct SeatMapPatrolView: View {
    @Environment(\.modelContext) private var modelContext
    let session: LiveSessionInfo
    let classId: String?
    let className: String
    let fallbackStudents: [(id: String, name: String)]
    let onOpenProfile: (String) -> Void
    let onToast: (String) -> Void
    var onOfflineQueued: (() -> Void)? = nil

    @State private var cols: Int = 6
    @State private var seats: [LiveIOSClient.SeatSlotDTO] = []
    @State private var loading = true
    @State private var picked: (id: String, name: String)? = nil
    @State private var awardingStudentIds: Set<String> = []

    private var matrixSlots: [LiveIOSClient.SeatSlotDTO] {
        guard !seats.isEmpty else { return [] }
        let safeCols = max(3, min(10, cols))
        var byCoord: [String: LiveIOSClient.SeatSlotDTO] = [:]
        var maxRow = 0
        for s in seats {
            let r = max(0, s.row)
            let c = max(0, min(safeCols - 1, s.col))
            maxRow = max(maxRow, r)
            byCoord["\(r)_\(c)"] = s
        }
        var out: [LiveIOSClient.SeatSlotDTO] = []
        out.reserveCapacity((maxRow + 1) * safeCols)
        for r in 0...maxRow {
            for c in 0..<safeCols {
                if let existing = byCoord["\(r)_\(c)"] {
                    out.append(existing)
                } else {
                    out.append(LiveIOSClient.SeatSlotDTO(row: r, col: c, seatIndex: r * safeCols + c, studentId: nil, studentName: nil))
                }
            }
        }
        return out
    }

    @ViewBuilder
    private var seatGridContent: some View {
        let safeCols = max(3, min(10, cols))
        let gridCols = safeCols > 5
            ? Array(repeating: GridItem(.fixed(72), spacing: 8), count: safeCols)
            : Array(repeating: GridItem(.flexible(), spacing: 8), count: safeCols)
        let grid = LazyVGrid(columns: gridCols, spacing: 8) {
            ForEach(matrixSlots) { slot in
                let hasStu = (slot.studentId?.isEmpty == false) && (slot.studentName?.isEmpty == false)
                Button {
                    if let sid = slot.studentId, let sname = slot.studentName {
                        picked = (sid, sname)
                    }
                } label: {
                    VStack(spacing: 3) {
                        Text(slot.studentName ?? "-")
                            .font(.subheadline.weight(hasStu ? .semibold : .regular))
                            .foregroundStyle(hasStu ? .primary : .secondary)
                            .lineLimit(2)
                            .minimumScaleFactor(0.8)
                            .multilineTextAlignment(.center)
                        Text("\(slot.row + 1)-\(slot.col + 1)")
                            .font(.caption2)
                            .monospacedDigit()
                            .foregroundStyle(.secondary)
                    }
                    .frame(maxWidth: .infinity, minHeight: 58)
                    .padding(.horizontal, 4)
                    .padding(.vertical, 4)
                    .background(
                        hasStu ? Color(.secondarySystemGroupedBackground) : Color(.tertiarySystemGroupedBackground),
                        in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                    )
                }
                .buttonStyle(.plain)
                .disabled(!hasStu)
            }
        }
        if safeCols > 5 {
            ScrollView(.horizontal, showsIndicators: true) {
                grid
                    .padding(.bottom, 6)
            }
        } else {
            grid
        }
    }

    var body: some View {
        Group {
            if loading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if seats.isEmpty {
                ContentUnavailableView(L10n("dash.no.students"), systemImage: "square.grid.3x3.topleft.filled")
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        Text(L10n("seat.map.podium"))
                            .font(.subheadline.weight(.semibold))
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 8)
                            .background(Color.accentColor.opacity(0.14), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                            .foregroundStyle(Color.accentColor)

                        Text(L10n("seat.map.tap.hint"))
                            .font(.caption)
                            .foregroundStyle(.secondary)

                        seatGridContent
                    }
                    .padding(14)
                }
                .background(Color(.systemGroupedBackground))
            }
        }
        .navigationTitle(L10n("seat.map.title"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: classId) {
            guard let cid = classId, !cid.isEmpty else {
                seats = []
                loading = false
                return
            }
            loading = true
            do {
                let fetched = try await LiveIOSClient.fetchClassSeats(session: session, classId: cid)
                guard !Task.isCancelled, classId == cid else { return }
                if fetched.seats.contains(where: { $0.studentId != nil }) {
                    cols = max(3, min(10, fetched.columns))
                    seats = fetched.seats
                } else {
                    applyFallbackSeats()
                }
            } catch is CancellationError {
                return
            } catch {
                guard !Task.isCancelled, classId == cid else { return }
                applyFallbackSeats()
            }
            guard !Task.isCancelled, classId == cid else { return }
            loading = false
        }
        .confirmationDialog(picked?.name ?? "", isPresented: Binding(get: { picked != nil }, set: { if !$0 { picked = nil } }), titleVisibility: .visible) {
            if let target = picked, let cid = classId {
                Button(L10n("seat.map.praise.1")) { quickAward(cid: cid, sid: target.id, name: target.name, delta: 1, reason: L10n("seat.map.praise.1")) }
                Button(L10n("seat.map.praise.2")) { quickAward(cid: cid, sid: target.id, name: target.name, delta: 2, reason: L10n("seat.map.praise.2")) }
                Button(L10n("seat.map.remind.1"), role: .destructive) { quickAward(cid: cid, sid: target.id, name: target.name, delta: -1, reason: L10n("seat.map.remind.1")) }
                Button(L10n("seat.map.view.profile")) { onOpenProfile(target.id) }
            }
        }
    }

    private func applyFallbackSeats() {
        let fallbackCols = 4
        cols = fallbackCols
        seats = fallbackStudents.enumerated().map { idx, stu in
            LiveIOSClient.SeatSlotDTO(
                row: idx / fallbackCols,
                col: idx % fallbackCols,
                seatIndex: idx,
                studentId: stu.id,
                studentName: stu.name
            )
        }
    }

    private func quickAward(cid: String, sid: String, name: String, delta: Int, reason: String) {
        guard !awardingStudentIds.contains(sid) else { return }
        awardingStudentIds.insert(sid)
        Task {
            defer { awardingStudentIds.remove(sid) }
            do {
                try await LiveIOSClient.awardPoints(session: session, classId: cid, studentId: sid, delta: delta, reason: reason)
                guard !Task.isCancelled else { return }
                onToast(L10n("seat.map.awarded", name, reason))
            } catch is CancellationError {
                return
            } catch {
                let nsErr = error as NSError
                let isClientError = (nsErr.domain == "TeacherCopilotAPI" && (400...499).contains(nsErr.code))
                    || ((error as? URLError)?.code == .userAuthenticationRequired)
                if isClientError {
                    onToast(TCUserFacingError.message(for: error))
                    return
                }
                let payload: [String: Any] = [
                    "class_id": cid,
                    "student_id": sid,
                    "delta": delta,
                    "reason": reason
                ]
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
                    onToast(L10n("offline.saved.outbox"))
                } else {
                    onToast(TCUserFacingError.message(for: error))
                }
            }
        }
    }
}

struct WrongQuestionsDetailView: View {
    let session: LiveSessionInfo
    let classId: String?
    let className: String
    let onToast: (String) -> Void
    var onOpenHomework: (() -> Void)? = nil

    @State private var exams: [ExamSummaryItem] = []
    @State private var selectedExamId: String? = nil
    @State private var items: [LiveIOSClient.WrongQuestionSummaryDTO] = []
    @State private var loading = true
    @State private var loadError: String? = nil
    @State private var generating = false
    @State private var generatedPracticeCount: Int? = nil

    private var filterTaskKey: String {
        "\(classId ?? "")|\(selectedExamId ?? "all")"
    }

    var body: some View {
        VStack(spacing: 0) {
            if !exams.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        examFilterChip(id: nil, title: L10n("wq.filter.all.exams"))
                        ForEach(exams) { ex in
                            examFilterChip(id: ex.id, title: ex.title)
                        }
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                }
                .background(Color(.secondarySystemGroupedBackground))
                Divider()
            }

            Group {
                if loading {
                    ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if let err = loadError {
                    TCErrorRetryCardView(message: err) {
                        Task { await reloadWrongQuestions() }
                    }
                } else if items.isEmpty {
                    ContentUnavailableView(
                        L10n("wq.title"),
                        systemImage: "book.closed",
                        description: Text(L10n("wq.empty"))
                    )
                } else {
                    List(items) { wq in
                        VStack(alignment: .leading, spacing: 6) {
                            HStack(alignment: .center, spacing: 8) {
                                Text("\(L10n("feature.q", wq.questionNo)) · \(wq.examTitle)")
                                    .font(.subheadline.weight(.semibold))
                                    .lineLimit(1)
                                    .truncationMode(.tail)
                                Spacer(minLength: 4)
                                Text(L10n("wq.missed.rate", wq.wrongCount, wq.scoreRate))
                                    .font(.caption2.weight(.semibold))
                                    .monospacedDigit()
                                    .lineLimit(1)
                                    .fixedSize(horizontal: true, vertical: false)
                                    .foregroundStyle(wq.scoreRate < 60 ? .red : .orange)
                            }
                            if !wq.standardAnswer.isEmpty {
                                Text(wq.standardAnswer)
                                    .font(.caption)
                                    .foregroundStyle(Color.accentColor)
                            }
                            if !wq.reason.isEmpty {
                                Text(wq.reason)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                        }
                        .padding(.vertical, 4)
                    }
                    .listStyle(.insetGrouped)
                }
            }
        }
        .background(Color(.systemGroupedBackground))
        .navigationTitle(L10n("wq.title"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if !items.isEmpty, let cid = classId {
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        guard !generating else { return }
                        generating = true
                        let targetExamId = selectedExamId
                        Task {
                            defer { generating = false }
                            do {
                                let cnt = try await LiveIOSClient.generateWrongQuestionPractice(
                                    session: session,
                                    classId: cid,
                                    examId: targetExamId
                                )
                                onToast(L10n("wq.practice.created", cnt))
                                if onOpenHomework != nil {
                                    generatedPracticeCount = cnt
                                }
                            } catch {
                                onToast(TCUserFacingError.message(for: error))
                            }
                        }
                    } label: {
                        Text(L10n("wq.generate.short"))
                            .font(.subheadline.weight(.medium))
                            .lineLimit(1)
                    }
                    .accessibilityLabel(L10n("wq.generate.practice"))
                    .disabled(generating)
                }
            }
        }
        .alert(
            L10n("wq.practice.alert.title"),
            isPresented: Binding(
                get: { generatedPracticeCount != nil },
                set: { if !$0 { generatedPracticeCount = nil } }
            )
        ) {
            Button(L10n("feature.close"), role: .cancel) {
                generatedPracticeCount = nil
            }
            if let openHomework = onOpenHomework {
                Button(L10n("wq.practice.go.homework")) {
                    generatedPracticeCount = nil
                    openHomework()
                }
            }
        } message: {
            Text(L10n("wq.practice.created", generatedPracticeCount ?? 0))
        }
        .task(id: classId) {
            selectedExamId = nil
            guard let cid = classId, !cid.isEmpty else {
                exams = []
                return
            }
            if let fetchedExams = try? await LiveIOSClient.fetchExams(session: session, classId: cid) {
                guard !Task.isCancelled, classId == cid else { return }
                exams = fetchedExams
            }
        }
        .task(id: filterTaskKey) {
            await reloadWrongQuestions()
        }
    }

    private func reloadWrongQuestions() async {
        loadError = nil
        guard let cid = classId, !cid.isEmpty else {
            items = []
            loading = false
            return
        }
        let targetExamId = selectedExamId
        loading = true
        do {
            let fetched = try await LiveIOSClient.listWrongQuestions(
                session: session,
                classId: cid,
                examId: targetExamId
            )
            guard !Task.isCancelled, classId == cid, selectedExamId == targetExamId else { return }
            items = fetched
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, classId == cid, selectedExamId == targetExamId else { return }
            items = []
            loadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled, classId == cid, selectedExamId == targetExamId else { return }
        loading = false
    }

    private func examFilterChip(id: String?, title: String) -> some View {
        let selected = selectedExamId == id
        return Button {
            selectedExamId = id
        } label: {
            Text(title)
                .font(.subheadline.weight(selected ? .semibold : .regular))
                .lineLimit(1)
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
#endif

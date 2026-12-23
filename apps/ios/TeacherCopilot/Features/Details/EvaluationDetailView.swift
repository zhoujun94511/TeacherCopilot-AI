#if canImport(SwiftUI)
import SwiftUI

struct EvaluationDetailView: View {
    let session: LiveSessionInfo
    let classId: String?
    let className: String
    let students: [(id: String, name: String, studentNo: String)]
    let onToast: (String) -> Void
    let onHaptic: () -> Void

    @State private var dimensions: [IOSEvaluationDimension] = []
    @State private var evaluations: [IOSEvaluationRecord] = []
    @State private var loading = true
    @State private var loadError: String? = nil
    @State private var dimensionsError: String? = nil
    @State private var selectedTerm: String = EvaluationDetailView.defaultCanonicalTerm()
    @State private var showEditor = false
    @State private var showStudentPickerSheet = false
    @State private var editorStudentId: String = ""
    @State private var editorScores: [String: Double] = [:]
    @State private var editorComment: String = ""
    @State private var editorStatus: String = "published"
    @State private var saving = false
    @State private var saveError: String? = nil

    private static func defaultCanonicalTerm() -> String {
        let cal = Calendar.current
        let now = Date()
        let year = cal.component(.year, from: now)
        let month = cal.component(.month, from: now)
        return month >= 8 ? "\(year)-fall" : "\(year)-spring"
    }

    private var termOptions: [String] {
        let year = Calendar.current.component(.year, from: Date())
        let canonical = [
            "\(year)-fall",
            "\(year)-spring",
            "\(year - 1)-fall",
            "\(year - 1)-spring",
        ]
        var seen = Set(canonical)
        var extras: [String] = []
        for rec in evaluations {
            let label = rec.termLabel
            if !label.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !seen.contains(label) {
                seen.insert(label)
                extras.append(label)
            }
        }
        return extras + canonical
    }

    private var activeDimensions: [IOSEvaluationDimension] {
        dimensions
    }

    private var canPublishEvaluations: Bool {
        !dimensions.isEmpty && dimensionsError == nil
    }

    private var filteredEvaluations: [IOSEvaluationRecord] {
        evaluations.filter { $0.termLabel == selectedTerm }
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(termOptions, id: \.self) { term in
                        let sel = selectedTerm == term
                        Button {
                            selectedTerm = term
                        } label: {
                            Text(TCTeacherFormatting.formatTermLabel(term))
                                .font(.subheadline.weight(sel ? .semibold : .regular).monospacedDigit())
                                .padding(.horizontal, 12)
                                .padding(.vertical, 6)
                                .background(
                                    sel ? TCAdaptiveColors.brandFill : Color(.tertiarySystemFill),
                                    in: Capsule()
                                )
                                .foregroundStyle(sel ? .white : .primary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(sel ? .isSelected : [])
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
            }
            .background(Color(.secondarySystemGroupedBackground))
            Divider()

            if let dimErr = dimensionsError, !loading {
                HStack(spacing: 8) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundStyle(.orange)
                    Text(dimErr)
                        .font(.caption)
                        .foregroundStyle(.primary)
                        .lineLimit(2)
                    Spacer()
                    Button(L10n("app.retry")) {
                        Task { await reloadData() }
                    }
                    .font(.caption.weight(.semibold))
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
                .background(Color.orange.opacity(0.12))
                Divider()
            }

            if loading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let err = loadError {
                ContentUnavailableView {
                    Label(L10n("eval.load.failed"), systemImage: "exclamationmark.triangle")
                } description: {
                    Text(err)
                } actions: {
                    Button(L10n("app.retry")) {
                        Task { await reloadData() }
                    }
                    .buttonStyle(.borderedProminent)
                }
            } else if filteredEvaluations.isEmpty {
                ContentUnavailableView(
                    L10n("eval.title"),
                    systemImage: "star.bubble",
                    description: Text(L10n("eval.empty"))
                )
            } else {
                List(filteredEvaluations) { rec in
                    Button {
                        openEditor(forStudentId: rec.studentId, existing: rec)
                    } label: {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(rec.studentName)
                                        .font(.subheadline.weight(.semibold))
                                        .foregroundStyle(.primary)
                                    if !rec.studentNo.isEmpty {
                                        Text(rec.studentNo)
                                            .font(.caption2.monospacedDigit())
                                            .foregroundStyle(.secondary)
                                    }
                                }
                                Spacer()
                                Text(rec.finalGrade)
                                    .font(.caption.weight(.bold))
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 3)
                                    .background(gradeTint(rec.finalGrade).opacity(0.14), in: Capsule())
                                    .foregroundStyle(gradeTint(rec.finalGrade))
                                Text(formatGradingScore(rec.totalScore))
                                    .font(.headline.monospacedDigit())
                                    .foregroundStyle(.primary)
                            }
                            HStack(spacing: 6) {
                                Text(rec.status == "published" ? L10n("eval.status.published") : L10n("eval.status.draft"))
                                    .font(.caption2.weight(.medium))
                                    .foregroundStyle(rec.status == "published" ? .green : .orange)
                                if !rec.teacherComment.isEmpty {
                                    Text("· \(rec.teacherComment)")
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                        .lineLimit(1)
                                }
                            }
                        }
                        .padding(.vertical, 2)
                    }
                    .buttonStyle(.plain)
                }
                .listStyle(.insetGrouped)
            }
        }
        .background(Color(.systemGroupedBackground))
        .navigationTitle(L10n("eval.title"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    let firstId = students.first?.id ?? ""
                    let existing = filteredEvaluations.first(where: { $0.studentId == firstId })
                    openEditor(forStudentId: firstId, existing: existing)
                } label: {
                    Image(systemName: "plus")
                }
                .disabled(loading || classId == nil || students.isEmpty || !canPublishEvaluations)
                .accessibilityLabel(L10n("eval.add"))
            }
        }
        .sheet(isPresented: $showEditor) {
            NavigationStack {
                Form {
                    Section(L10n("eval.basic.section")) {
                        let pickedStudent = students.first(where: { $0.id == editorStudentId })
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
                        HStack {
                            Text(L10n("eval.term.label"))
                            Spacer()
                            Text(TCTeacherFormatting.formatTermLabel(selectedTerm))
                                .foregroundStyle(.secondary)
                                .monospacedDigit()
                        }
                        Picker(L10n("sync.field.status"), selection: $editorStatus) {
                            Text(L10n("eval.status.draft")).tag("draft")
                            Text(L10n("eval.status.published")).tag("published")
                        }
                    }

                    Section(L10n("eval.dimensions.section")) {
                        if activeDimensions.isEmpty {
                            VStack(alignment: .leading, spacing: 8) {
                                Text(dimensionsError ?? L10n("eval.dimensions.load.failed"))
                                    .font(.footnote)
                                    .foregroundStyle(.red)
                                Button(L10n("app.retry")) {
                                    Task {
                                        await reloadData()
                                        if let existing = filteredEvaluations.first(where: { $0.studentId == editorStudentId }) {
                                            populateEditor(from: existing)
                                        } else {
                                            resetEditorDefaults()
                                        }
                                    }
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                            }
                        } else {
                            ForEach(activeDimensions) { dim in
                                let valBinding = Binding<Double>(
                                    get: { editorScores[dim.name] ?? 85.0 },
                                    set: { editorScores[dim.name] = $0 }
                                )
                                VStack(alignment: .leading, spacing: 4) {
                                    HStack {
                                        Text(dim.name).font(.subheadline)
                                        Spacer()
                                        Text(formatGradingScore(valBinding.wrappedValue))
                                            .font(.subheadline.weight(.semibold).monospacedDigit())
                                            .foregroundStyle(Color.accentColor)
                                    }
                                    Slider(value: valBinding, in: 0...100, step: 1)
                                }
                                .padding(.vertical, 2)
                            }
                        }
                    }

                    Section(L10n("eval.comment.label")) {
                        TextField(L10n("eval.comment.placeholder"), text: $editorComment, axis: .vertical)
                            .lineLimit(2...5)
                    }

                    if let err = saveError, !err.isEmpty {
                        Section {
                            Text(err)
                                .font(.footnote)
                                .foregroundStyle(.red)
                        }
                    }
                }
                .navigationTitle(L10n("eval.add"))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(L10n("action.cancel")) { showEditor = false }
                            .disabled(saving)
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button(L10n("action.confirm")) { saveEvaluation() }
                            .disabled(saving || editorStudentId.isEmpty || !canPublishEvaluations)
                    }
                }
                .sheet(isPresented: $showStudentPickerSheet) {
                    IOSSearchableStudentPickerSheet(
                        title: L10n("dash.select.student"),
                        students: students.map { StudentPickerOption(id: $0.id, name: $0.name, studentNo: $0.studentNo) },
                        selectedStudentId: editorStudentId
                    ) { picked in
                        if let picked {
                            editorStudentId = picked.id
                            if let existing = filteredEvaluations.first(where: { $0.studentId == picked.id }) {
                                populateEditor(from: existing)
                            } else {
                                resetEditorDefaults()
                            }
                        }
                    }
                }
            }
        }
        .task(id: classId) {
            await reloadData()
        }
        .refreshable {
            await reloadData()
        }
    }

    private func gradeTint(_ grade: String) -> Color {
        switch grade.uppercased() {
        case "A": return .green
        case "B": return .blue
        case "C": return .orange
        default: return .red
        }
    }

    private func openEditor(forStudentId sid: String, existing: IOSEvaluationRecord?) {
        editorStudentId = sid
        if let existing {
            populateEditor(from: existing)
        } else {
            resetEditorDefaults()
        }
        showEditor = true
    }

    private func resetEditorDefaults() {
        var scores: [String: Double] = [:]
        for dim in activeDimensions {
            scores[dim.name] = 85.0
        }
        editorScores = scores
        editorComment = ""
        editorStatus = "published"
        saveError = nil
    }

    private func populateEditor(from existing: IOSEvaluationRecord) {
        var scores: [String: Double] = [:]
        for dim in activeDimensions {
            scores[dim.name] = existing.dimensionScores[dim.name] ?? 85.0
        }
        editorScores = scores
        editorComment = existing.teacherComment
        editorStatus = existing.status
        saveError = nil
    }

    private func reloadData() async {
        evaluations = []
        loadError = nil
        dimensionsError = nil
        guard let cid = classId, !cid.isEmpty else {
            loading = false
            return
        }
        loading = true
        async let dimsResult: Result<[IOSEvaluationDimension], Error> = {
            do {
                return .success(try await LiveIOSClient.fetchEvaluationDimensions(session: session))
            } catch {
                return .failure(error)
            }
        }()
        async let evalsResult: Result<[IOSEvaluationRecord], Error> = {
            do {
                return .success(try await LiveIOSClient.fetchEvaluations(session: session, classId: cid))
            } catch {
                return .failure(error)
            }
        }()
        let (dimsOutcome, evalsOutcome) = await (dimsResult, evalsResult)
        guard !Task.isCancelled, classId == cid else { return }

        switch dimsOutcome {
        case .success(let fetchedDims):
            dimensions = fetchedDims
            if fetchedDims.isEmpty {
                dimensionsError = L10n("eval.dimensions.empty")
            }
        case .failure(let err):
            if err is CancellationError { return }
            dimensions = []
            let msg = TCUserFacingError.message(for: err)
            dimensionsError = msg.isEmpty ? L10n("eval.dimensions.load.failed") : msg
        }

        switch evalsOutcome {
        case .success(let fetchedEvals):
            evaluations = fetchedEvals
            if !fetchedEvals.isEmpty && !fetchedEvals.contains(where: { $0.termLabel == selectedTerm }) {
                if let firstTerm = fetchedEvals.first(where: { !$0.termLabel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty })?.termLabel {
                    selectedTerm = firstTerm
                }
            }
        case .failure(let err):
            if err is CancellationError { return }
            evaluations = []
            loadError = TCUserFacingError.message(for: err)
        }
        loading = false
    }

    private func saveEvaluation() {
        guard !saving, let cid = classId, !editorStudentId.isEmpty, canPublishEvaluations else { return }
        saving = true
        saveError = nil
        let targetStudentId = editorStudentId
        let term = selectedTerm
        let scores = editorScores
        let comment = editorComment
        let status = editorStatus
        Task {
            defer { saving = false }
            do {
                try await LiveIOSClient.upsertEvaluation(
                    session: session,
                    classId: cid,
                    studentId: targetStudentId,
                    termLabel: term,
                    dimensionScores: scores,
                    teacherComment: comment,
                    status: status
                )
                guard !Task.isCancelled else { return }
                if classId == cid,
                   let refreshed = try? await LiveIOSClient.fetchEvaluations(session: session, classId: cid),
                   !Task.isCancelled,
                   classId == cid {
                    evaluations = refreshed
                }
                showEditor = false
                onToast(L10n("eval.saved.toast"))
                onHaptic()
            } catch is CancellationError {
                return
            } catch {
                saveError = TCUserFacingError.message(for: error)
            }
        }
    }
}
#endif

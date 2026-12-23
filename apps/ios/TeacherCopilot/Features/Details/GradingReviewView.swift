#if canImport(SwiftUI)
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
typealias TCExamPhotoImage = UIImage
#else
struct TCExamPhotoImage: Sendable {}
#endif

struct IOSGradingReviewPageWrapper: View {
    let taskId: String
    let session: LiveSessionInfo
    let activeClassId: String?
    let allCachedStudents: [(id: String, classId: String, name: String, studentNo: String)]
    @Binding var gradingTasks: [AiGradingTaskRow]
    @Binding var dashboardOverview: IOSDashboardOverview?
    let onToast: (String) -> Void
    let onHaptic: () -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var questions: [IOSGradingQuestion] = []
    @State private var overallComment: String = ""
    @State private var ocrWarnings: [String] = []
    @State private var taskLogs: [IOSGradingTaskLog] = []
    @State private var examPhotoImage: TCExamPhotoImage? = nil
    @State private var photoLoadTask: Task<Void, Never>? = nil
    @State private var loadingPhoto: Bool = false
    @State private var loading: Bool = true
    @State private var loadError: String? = nil
    @State private var submitting: Bool = false
    @State private var savingDraft: Bool = false
    @State private var retryingTask: Bool = false
    @State private var detailClassId: String? = nil
    @State private var remoteRoster: [(id: String, name: String, studentNo: String)] = []

    private var currentTask: AiGradingTaskRow? {
        gradingTasks.first(where: { $0.id == taskId })
    }

    private var targetClassId: String? {
        currentTask?.classId ?? detailClassId ?? activeClassId
    }

    private var targetStudents: [(id: String, name: String, studentNo: String)] {
        if !remoteRoster.isEmpty {
            return remoteRoster
        }
        guard let cid = targetClassId, !cid.isEmpty else { return [] }
        return allCachedStudents
            .filter { $0.classId == cid }
            .map { ($0.id, $0.name, $0.studentNo) }
    }

    private func reloadReview() async {
        photoLoadTask?.cancel()
        photoLoadTask = nil
        questions = []
        overallComment = ""
        ocrWarnings = []
        taskLogs = []
        examPhotoImage = nil
        loadingPhoto = false
        loadError = nil
        loading = true
        let targetTaskId = taskId
        do {
            if !gradingTasks.contains(where: { $0.id == targetTaskId }),
               let refreshedTasks = try? await LiveIOSClient.fetchAiTasks(session: session) {
                guard !Task.isCancelled, targetTaskId == taskId else { return }
                gradingTasks = refreshedTasks
            }
            let detail = try await LiveIOSClient.fetchGradingReviewDetail(session: session, taskId: targetTaskId)
            guard !Task.isCancelled, targetTaskId == taskId else { return }
            questions = detail.questions
            overallComment = detail.overallComment
            detailClassId = detail.classId
            ocrWarnings = detail.ocrWarnings
            taskLogs = detail.logs

            #if canImport(UIKit)
            if let fid = detail.fileId, !fid.isEmpty {
                loadingPhoto = true
                let activeSession = session
                let wsId = activeSession.workspaceId
                photoLoadTask = Task {
                    defer {
                        if targetTaskId == taskId {
                            loadingPhoto = false
                            photoLoadTask = nil
                        }
                    }
                    let imageBytes: Data?
                    if let cached = await TCExamPhotoCache.loadData(workspaceId: wsId, fileId: fid) {
                        imageBytes = cached
                    } else if let downloaded = try? await LiveIOSClient.fetchPrivateFileData(session: activeSession, fileId: fid),
                              !downloaded.isEmpty {
                        await TCExamPhotoCache.saveData(downloaded, workspaceId: wsId, fileId: fid)
                        imageBytes = downloaded
                    } else {
                        imageBytes = nil
                    }
                    guard let bytes = imageBytes,
                          !bytes.isEmpty,
                          !Task.isCancelled,
                          targetTaskId == taskId else { return }
                    let decoded = await TCImageCompressor.makePreviewThumbnail(from: bytes, maxSide: 1400)
                    guard !Task.isCancelled, targetTaskId == taskId else { return }
                    examPhotoImage = decoded
                }
            }
            #endif

            let resolvedClassId = currentTask?.classId ?? detail.classId ?? activeClassId
            if let cid = resolvedClassId, !cid.isEmpty {
                let cachedForClass = allCachedStudents.filter { $0.classId == cid }
                if cachedForClass.isEmpty,
                   let fetched = try? await LiveIOSClient.fetchStudents(session: session, classId: cid) {
                    guard !Task.isCancelled, targetTaskId == taskId else { return }
                    remoteRoster = fetched.map { ($0.id, $0.name, $0.no) }
                }
            }
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, targetTaskId == taskId else { return }
            loadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled, targetTaskId == taskId else { return }
        loading = false
    }

    private func optimisticallyAssignStudent(task: AiGradingTaskRow, studentId: String, studentName: String) {
        guard let idx = gradingTasks.firstIndex(where: { $0.id == task.id }) else { return }
        let nextTier: String = {
            if task.status == "review_required" || task.status == "pending_review" {
                if task.lowConfidenceCount == 0 && !task.hasQualityWarning { return "green" }
                return task.lowConfidenceCount <= 2 ? "yellow" : "red"
            }
            return task.triageTier
        }()
        gradingTasks[idx] = AiGradingTaskRow(
            id: task.id,
            classId: task.classId ?? detailClassId,
            examTitle: task.examTitle,
            studentId: studentId,
            studentName: studentName,
            status: task.status,
            triageTier: nextTier,
            hasQualityWarning: task.hasQualityWarning,
            totalScore: task.totalScore,
            fullScore: task.fullScore,
            lowConfidenceCount: task.lowConfidenceCount,
            errorMessage: task.errorMessage
        )
    }

    var body: some View {
        Group {
            if let task = currentTask {
                IOSQuestionReviewSheet(
                    task: task,
                    questions: questions,
                    overallComment: overallComment,
                    ocrWarnings: ocrWarnings,
                    logs: taskLogs,
                    examPhotoImage: examPhotoImage,
                    loadingPhoto: loadingPhoto,
                    students: targetStudents,
                    loading: loading,
                    loadError: loadError,
                    isSubmitting: submitting,
                    isSavingDraft: savingDraft,
                    isRetryingTask: retryingTask,
                    embeddedInNavigation: true,
                    onAssignStudent: { studentId in
                        let assigned = try await LiveIOSClient.assignTaskStudent(
                            session: session,
                            taskId: task.id,
                            studentId: studentId
                        )
                        let displayName = assigned.studentName.isEmpty
                            ? (targetStudents.first(where: { $0.id == studentId })?.name ?? L10n("feature.student"))
                            : assigned.studentName
                        optimisticallyAssignStudent(task: task, studentId: assigned.studentId, studentName: displayName)
                        onToast(L10n("feature.student.assigned", displayName))
                        onHaptic()
                        if let refreshed = try? await LiveIOSClient.fetchAiTasks(session: session) {
                            gradingTasks = refreshed
                        }
                    },
                    onRetryLoad: {
                        Task { await reloadReview() }
                    },
                    onRetryFailedTask: {
                        guard !retryingTask else { return }
                        retryingTask = true
                        Task {
                            defer { retryingTask = false }
                            do {
                                try await LiveIOSClient.retryAiTask(session: session, taskId: task.id)
                                gradingTasks = (try? await LiveIOSClient.fetchAiTasks(session: session)) ?? gradingTasks
                                onToast(L10n("tasks.retry.queued"))
                                onHaptic()
                                dismiss()
                            } catch {
                                onToast(TCUserFacingError.message(for: error))
                            }
                        }
                    },
                    onSaveDraft: { edited, comment in
                        guard !savingDraft && !submitting else { return }
                        savingDraft = true
                        Task {
                            defer { savingDraft = false }
                            do {
                                try await LiveIOSClient.saveGradingReview(
                                    session: session,
                                    taskId: task.id,
                                    questions: edited,
                                    overallComment: comment,
                                    fallbackTotalScore: task.totalScore
                                )
                                gradingTasks = (try? await LiveIOSClient.fetchAiTasks(session: session)) ?? gradingTasks
                                onToast(L10n("grading.draft.saved"))
                                onHaptic()
                            } catch {
                                onToast(TCUserFacingError.message(for: error))
                            }
                        }
                    },
                    onSaveAndAdopt: { edited, comment in
                        guard !submitting && !savingDraft else { return }
                        submitting = true
                        Task {
                            defer { submitting = false }
                            do {
                                try await LiveIOSClient.saveGradingReview(
                                    session: session,
                                    taskId: task.id,
                                    questions: edited,
                                    overallComment: comment,
                                    fallbackTotalScore: task.totalScore
                                )
                                try await LiveIOSClient.adoptGradingTask(session: session, taskId: task.id)
                                gradingTasks = (try? await LiveIOSClient.fetchAiTasks(session: session)) ?? gradingTasks
                                dashboardOverview = try? await LiveIOSClient.fetchDashboardOverview(session: session, classId: activeClassId)
                                onToast(L10n("tasks.adopted.as.official.score"))
                                onHaptic()
                                dismiss()
                            } catch {
                                onToast(TCUserFacingError.message(for: error))
                            }
                        }
                    }
                )
            } else if loading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                VStack(spacing: 12) {
                    Image(systemName: "exclamationmark.triangle")
                        .font(.title2)
                        .foregroundStyle(.orange)
                    Text(loadError ?? L10n("feature.questions.load.failed"))
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                    Button(L10n("app.retry")) {
                        Task { await reloadReview() }
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .navigationTitle(currentTask?.examTitle ?? L10n("dash.ai.review"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: taskId) {
            await reloadReview()
        }
        .onDisappear {
            photoLoadTask?.cancel()
            photoLoadTask = nil
        }
    }
}

/// I13: Question-by-Question AI Grading Review Sheet (supports Editable, Read-Only Adopted/Running, and Failed Retry modes)
struct IOSQuestionReviewSheet: View {
    let task: AiGradingTaskRow
    let initialQuestions: [IOSGradingQuestion]
    let initialOverallComment: String
    let ocrWarnings: [String]
    let logs: [IOSGradingTaskLog]
    let examPhotoImage: TCExamPhotoImage?
    let loadingPhoto: Bool
    let students: [(id: String, name: String, studentNo: String)]
    let loading: Bool
    let loadError: String?
    let isSubmitting: Bool
    let isSavingDraft: Bool
    let isRetryingTask: Bool
    let onAssignStudent: ((String) async throws -> Void)?
    let onRetryLoad: (() -> Void)?
    let onRetryFailedTask: (() -> Void)?
    let onSaveDraft: (([IOSGradingQuestion], String) -> Void)?
    let onSaveAndAdopt: ([IOSGradingQuestion], String) -> Void
    let embeddedInNavigation: Bool
    @State private var questions: [IOSGradingQuestion]
    @State private var overallComment: String
    @State private var selectedStudentId: String
    @State private var assigningStudent = false
    @State private var assignError: String? = nil
    @State private var zoomedPhoto: TCExamPhotoImage? = nil
    @State private var showFullPhoto = false
    @State private var showLogsExpanded = false
    @State private var showStudentPickerSheet = false
    @Environment(\.dismiss) private var dismiss

    init(
        task: AiGradingTaskRow,
        questions: [IOSGradingQuestion],
        overallComment: String = "",
        ocrWarnings: [String] = [],
        logs: [IOSGradingTaskLog] = [],
        examPhotoImage: TCExamPhotoImage? = nil,
        loadingPhoto: Bool = false,
        students: [(id: String, name: String, studentNo: String)] = [],
        loading: Bool = false,
        loadError: String? = nil,
        isSubmitting: Bool = false,
        isSavingDraft: Bool = false,
        isRetryingTask: Bool = false,
        embeddedInNavigation: Bool = false,
        onAssignStudent: ((String) async throws -> Void)? = nil,
        onRetryLoad: (() -> Void)? = nil,
        onRetryFailedTask: (() -> Void)? = nil,
        onSaveDraft: (([IOSGradingQuestion], String) -> Void)? = nil,
        onSaveAndAdopt: @escaping ([IOSGradingQuestion], String) -> Void
    ) {
        self.task = task
        self.initialQuestions = questions
        self.initialOverallComment = overallComment
        self.ocrWarnings = ocrWarnings
        self.logs = logs
        self.examPhotoImage = examPhotoImage
        self.loadingPhoto = loadingPhoto
        self.students = students
        self.loading = loading
        self.loadError = loadError
        self.isSubmitting = isSubmitting
        self.isSavingDraft = isSavingDraft
        self.isRetryingTask = isRetryingTask
        self.embeddedInNavigation = embeddedInNavigation
        self.onAssignStudent = onAssignStudent
        self.onRetryLoad = onRetryLoad
        self.onRetryFailedTask = onRetryFailedTask
        self.onSaveDraft = onSaveDraft
        self.onSaveAndAdopt = onSaveAndAdopt
        self._questions = State(initialValue: questions)
        self._overallComment = State(initialValue: overallComment)
        self._selectedStudentId = State(initialValue: task.studentId ?? students.first?.id ?? "")
    }

    private var isEditable: Bool {
        task.status == "review_required" || task.status == "pending_review"
    }

    private var isFailed: Bool {
        task.status == "failed"
    }

    private var statusBadge: (label: String, color: Color) {
        switch task.status {
        case "completed", "adopted":
            return (L10n("grading.readonly.adopted"), .green)
        case "failed":
            return (L10n("grading.failed.banner"), .red)
        case "cancelled":
            return (L10n("grading.readonly.cancelled"), .secondary)
        case "queued", "running", "processing":
            return (L10n("grading.readonly.running"), .blue)
        default:
            return task.isUnassigned ? (L10n("tasks.unassigned"), .red) : (L10n("feature.ai.draft"), .orange)
        }
    }

    private var totalScore: Double {
        questions.isEmpty ? (task.totalScore ?? 0) : questions.reduce(0.0) { $0 + $1.score }
    }
    private var fullScore: Double {
        let sum = questions.reduce(0.0) { $0 + $1.maxScore }
        return sum > 0 ? sum : (task.fullScore ?? 100)
    }

    var body: some View {
        Group {
            if embeddedInNavigation {
                reviewListContent
            } else {
                NavigationStack {
                    reviewListContent
                        .navigationTitle(L10n("feature.question.review"))
                        .toolbar {
                            ToolbarItem(placement: .cancellationAction) {
                                Button(L10n("feature.close")) { dismiss() }
                            }
                        }
                }
            }
        }
        .onChange(of: initialQuestions.map(\.id)) { _, _ in
            questions = initialQuestions
        }
        .onChange(of: initialOverallComment) { _, newVal in
            overallComment = newVal
        }
        .onChange(of: task.studentId) { _, newSid in
            if let newSid, !newSid.isEmpty {
                selectedStudentId = newSid
            }
        }
        #if canImport(UIKit)
        .sheet(isPresented: $showFullPhoto) {
            if let img = zoomedPhoto ?? examPhotoImage {
                TCZoomableExamPhotoSheet(image: img, title: L10n("grading.exam.photo.preview"))
            }
        }
        #endif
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

    private var reviewListContent: some View {
        let busy = loading || isSubmitting || isSavingDraft
        let adoptDisabled = busy || loadError != nil || task.isUnassigned
        let badge = statusBadge
        return List {
            Section {
                HStack {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(spacing: 6) {
                            Text(task.studentName).font(.headline)
                            Text(badge.label)
                                .font(.caption2.weight(.semibold))
                                .padding(.horizontal, 7)
                                .padding(.vertical, 2)
                                .background(badge.color.opacity(0.16), in: Capsule())
                                .foregroundStyle(badge.color)
                        }
                        Text(task.examTitle).font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    VStack(alignment: .trailing, spacing: 2) {
                        Text(L10n("feature.preview")).font(.caption2).foregroundStyle(.secondary)
                        Text("\(formatGradingScore(totalScore))/\(formatGradingScore(fullScore))")
                            .font(.title3.weight(.bold))
                            .monospacedDigit()
                            .foregroundStyle(.blue)
                    }
                }
                if isFailed, let errMsg = task.errorMessage, !errMsg.isEmpty {
                    HStack(alignment: .top, spacing: 8) {
                        Image(systemName: "xmark.octagon.fill")
                            .foregroundStyle(.red)
                        Text(TCUserFacingError.sanitize(errMsg))
                            .font(.caption)
                            .foregroundStyle(.red)
                    }
                    .padding(.top, 4)
                }
            }

            // Exam Photo Preview
            #if canImport(UIKit)
            if loadingPhoto || examPhotoImage != nil {
                Section(L10n("grading.exam.photo.preview")) {
                    if let img = examPhotoImage {
                        Button {
                            zoomedPhoto = img
                            showFullPhoto = true
                        } label: {
                            Image(uiImage: img)
                                .resizable()
                                .scaledToFit()
                                .frame(maxWidth: .infinity, maxHeight: 220)
                                .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(L10n("grading.exam.photo.preview"))
                    } else if loadingPhoto {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small)
                            Text(L10n("grading.photo.loading"))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
            }
            #endif

            // OCR Quality Warnings
            if !ocrWarnings.isEmpty {
                Section(L10n("grading.ocr.warnings")) {
                    ForEach(Array(ocrWarnings.enumerated()), id: \.offset) { _, warn in
                        HStack(alignment: .top, spacing: 8) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .font(.caption)
                                .foregroundStyle(.orange)
                                .padding(.top, 2)
                            Text(warn)
                                .font(.caption)
                                .foregroundStyle(.primary)
                        }
                    }
                }
            }

            if isEditable && (task.isUnassigned || !students.isEmpty), let onAssignStudent {
                Section(L10n("feature.assign.student")) {
                    if students.isEmpty {
                        Text(L10n("rollcall.no.students.in.this"))
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    } else {
                        let pickedStudent = students.first(where: { $0.id == selectedStudentId })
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
                        if let assignError, !assignError.isEmpty {
                            Text(assignError)
                                .font(.caption)
                                .foregroundStyle(.red)
                        }
                        Button {
                            guard !assigningStudent, !selectedStudentId.isEmpty else { return }
                            assigningStudent = true
                            assignError = nil
                            let targetId = selectedStudentId
                            Task {
                                defer { assigningStudent = false }
                                do {
                                    try await onAssignStudent(targetId)
                                } catch {
                                    assignError = TCUserFacingError.message(for: error)
                                }
                            }
                        } label: {
                            HStack(spacing: 6) {
                                if assigningStudent { ProgressView().controlSize(.small) }
                                Text(L10n("feature.assign.student"))
                            }
                        }
                        .disabled(assigningStudent || selectedStudentId.isEmpty || selectedStudentId == task.studentId)
                    }
                }
            }

            if loading && questions.isEmpty {
                HStack(spacing: 10) {
                    ProgressView()
                    Text(L10n("feature.loading.questions")).foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .center)
                .padding(.vertical, 12)
            } else if let loadError {
                VStack(spacing: 10) {
                    Image(systemName: "exclamationmark.triangle")
                        .font(.title3)
                        .foregroundStyle(.orange)
                    Text(loadError.isEmpty ? L10n("feature.questions.load.failed") : loadError)
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                    if let onRetryLoad {
                        Button(L10n("app.retry"), action: onRetryLoad)
                            .buttonStyle(.borderedProminent)
                            .controlSize(.small)
                    }
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 16)
            } else if questions.isEmpty {
                Text(L10n("feature.no.question.breakdown.ready"))
                    .foregroundStyle(.secondary)
            } else {
                ForEach($questions) { $q in
                    IOSGradingQuestionCardView(
                        question: $q,
                        isEditable: isEditable,
                        onTapCropImage: { img in
                            zoomedPhoto = img
                            showFullPhoto = true
                        }
                    )
                }
            }

            if !logs.isEmpty {
                Section {
                    DisclosureGroup(L10n("grading.stage.logs", logs.count), isExpanded: $showLogsExpanded) {
                        ForEach(logs) { lg in
                            VStack(alignment: .leading, spacing: 2) {
                                HStack {
                                    Text(lg.stage.uppercased())
                                        .font(.caption2.weight(.semibold))
                                        .foregroundStyle(lg.level == "warning" ? .orange : (lg.level == "error" ? .red : .secondary))
                                    Spacer()
                                    Text(String(lg.createdAt.prefix(19)).replacingOccurrences(of: "T", with: " "))
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                                Text(lg.message)
                                    .font(.caption)
                                    .foregroundStyle(.primary)
                            }
                            .padding(.vertical, 2)
                        }
                    }
                }
            }

            if loadError == nil && !loading {
                Section(L10n("feature.overall.comment")) {
                    if isEditable {
                        TextField(
                            L10n("feature.overall.comment.placeholder"),
                            text: $overallComment,
                            axis: .vertical
                        )
                        .lineLimit(2...6)
                        .font(.subheadline)
                    } else {
                        Text(overallComment.isEmpty ? "—" : overallComment)
                            .font(.subheadline)
                            .foregroundStyle(overallComment.isEmpty ? .secondary : .primary)
                            .textSelection(.enabled)
                    }
                }
            }

            if isEditable {
                Section {
                    if task.isUnassigned {
                        Text(L10n("feature.assign.student.required"))
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }
                    if let onSaveDraft {
                        Button {
                            onSaveDraft(questions, overallComment)
                        } label: {
                            HStack(spacing: 6) {
                                if isSavingDraft {
                                    ProgressView().controlSize(.small)
                                } else {
                                    Image(systemName: "square.and.arrow.down")
                                }
                                Text(L10n("grading.save.draft"))
                            }
                            .font(.subheadline.weight(.semibold))
                            .frame(maxWidth: .infinity, alignment: .center)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.large)
                        .disabled(busy || loadError != nil)
                    }
                    Button {
                        if !embeddedInNavigation { dismiss() }
                        onSaveAndAdopt(questions, overallComment)
                    } label: {
                        HStack(spacing: 6) {
                            if isSubmitting {
                                ProgressView().tint(.white)
                            } else {
                                Image(systemName: "checkmark.circle.fill")
                            }
                            Text(L10n("feature.adopt.official.score", formatGradingScore(totalScore), formatGradingScore(fullScore)))
                        }
                        .font(.headline)
                        .frame(maxWidth: .infinity, alignment: .center)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .disabled(adoptDisabled)
                }
            } else if isFailed, let onRetryFailedTask {
                Section {
                    Button {
                        onRetryFailedTask()
                    } label: {
                        HStack(spacing: 6) {
                            if isRetryingTask {
                                ProgressView().tint(.white)
                            } else {
                                Image(systemName: "arrow.clockwise")
                            }
                            Text(L10n("tasks.retry.btn"))
                        }
                        .font(.headline)
                        .frame(maxWidth: .infinity, alignment: .center)
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .disabled(isRetryingTask)
                }
            }
        }
        .listStyle(.insetGrouped)
        .scrollDismissesKeyboard(.interactively)
        .toolbar {
            ToolbarItemGroup(placement: .keyboard) {
                Spacer()
                Button(L10n("auth.done")) {
                    TCKeyboardDismiss.dismiss()
                }
            }
        }
    }
}
#endif

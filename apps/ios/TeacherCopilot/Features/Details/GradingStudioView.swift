#if canImport(SwiftUI)
import PhotosUI
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

extension MainAdaptiveView {
    var gradingStudioDetailPage: some View {
        IOSGradingStudioPageWrapper(
            session: session,
            activeClassId: activeClass?.id,
            activeStudents: activeStudents.map { ($0.id, $0.name, $0.studentNo) },
            examsList: $examsList,
            gradingTasks: $gradingTasks,
            cobaltInk: cobaltInk,
            onToast: { toastBanner = $0 },
            onHaptic: { triggerHaptic() }
        )
    }

    func gradingReviewDetailPage(taskId: String) -> some View {
        IOSGradingReviewPageWrapper(
            taskId: taskId,
            session: session,
            activeClassId: activeClass?.id,
            allCachedStudents: students.map { ($0.id, $0.classId, $0.name, $0.studentNo) },
            gradingTasks: $gradingTasks,
            dashboardOverview: $dashboardOverview,
            onToast: { toastBanner = $0 },
            onHaptic: { triggerHaptic() }
        )
    }
}

struct IOSGradingStudioPageWrapper: View {
    let session: LiveSessionInfo
    let activeClassId: String?
    let activeStudents: [(id: String, name: String, studentNo: String)]
    @Binding var examsList: [ExamSummaryItem]
    @Binding var gradingTasks: [AiGradingTaskRow]
    let cobaltInk: Color
    let onToast: (String) -> Void
    let onHaptic: () -> Void

    @Environment(\.dismiss) var dismiss
    @State var selectedExamId: String = ""
    @State var selectedStudentId: String = ""
    @State var studentSearchText: String = ""
    @State var showStudentPickerSheet: Bool = false
    @State var answerKey: String = ""
    @State var imageData: Data? = nil
    @State var imageMeta: TCImageCompressor.CompressedImageResult? = nil
    @State var preUploadedFileId: String? = nil
    @State var preUploadedFilename: String? = nil
    @State var qcChecking: Bool = false
    @State var qcResult: LiveIOSClient.GradingQualityCheckDTO? = nil
    @State var qcError: String? = nil
    @State var showQcConfirmAlert: Bool = false
    #if canImport(UIKit)
    @State var imagePreview: UIImage? = nil
    #endif
    @State var batchProgressText: String? = nil
    @State var photoItem: PhotosPickerItem? = nil
    @State var batchPhotoItems: [PhotosPickerItem] = []
    @State var showCameraSheet: Bool = false
    @State var submitting: Bool = false
    @State var photoPickSeq: Int = 0
    @State var photoPickTask: Task<Void, Never>? = nil
    @State var qcPrecheckTask: Task<Void, Never>? = nil
    @State var batchUploadTask: Task<Void, Never>? = nil
    @State var isDisappeared: Bool = false
    @State var examsLoadError: String? = nil
    @State var showQuickCreateExamSheet: Bool = false

    private var filteredStudioStudents: [(id: String, name: String, studentNo: String)] {
        let q = studentSearchText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return activeStudents }
        return activeStudents.filter {
            $0.name.localizedCaseInsensitiveContains(q) || $0.studentNo.localizedCaseInsensitiveContains(q)
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                // 1. Exam selector card
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text(L10n("dash.exam"))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(cobaltInk)
                        Spacer()
                        if activeClassId != nil {
                            Button {
                                showQuickCreateExamSheet = true
                            } label: {
                                Text(L10n("grading.studio.create_exam_cta"))
                                    .font(.caption.weight(.semibold))
                                    .foregroundStyle(cobaltInk)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                    if let err = examsLoadError {
                        HStack(spacing: 8) {
                            Image(systemName: "wifi.exclamationmark")
                                .foregroundStyle(TCAdaptiveColors.amberText)
                            Text(err)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                                .lineLimit(2)
                            Spacer()
                            Button(L10n("app.retry")) {
                                Task { await reloadExams() }
                            }
                            .font(.caption.weight(.semibold))
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                        }
                    } else if examsList.isEmpty {
                        HStack {
                            Text(L10n("dash.no.exams.in.this"))
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                            Spacer()
                            if activeClassId != nil {
                                Button(L10n("grading.studio.create_exam_cta")) {
                                    showQuickCreateExamSheet = true
                                }
                                .font(.caption.weight(.semibold))
                                .buttonStyle(.borderedProminent)
                                .controlSize(.small)
                            }
                        }
                    } else {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(examsList) { ex in
                                    let sel = selectedExamId == ex.id
                                    Button {
                                        selectedExamId = ex.id
                                    } label: {
                                        Text("\(ex.title) (\(ex.subject))")
                                            .font(.subheadline.weight(sel ? .semibold : .regular))
                                            .padding(.horizontal, 12)
                                            .padding(.vertical, 8)
                                            .background(
                                                sel ? TCAdaptiveColors.brandFill : Color(.tertiarySystemFill),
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

                // 2. Student selector card (searchable for 50-student classes)
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text(L10n("feature.student"))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(cobaltInk)
                        Spacer()
                        if !activeStudents.isEmpty {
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
                    if activeStudents.isEmpty {
                        Text(L10n("rollcall.no.students.in.this"))
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    } else {
                        if activeStudents.count > 8 {
                            TextField(L10n("student.picker.search"), text: $studentSearchText)
                                .font(.subheadline)
                                .padding(.horizontal, 10)
                                .padding(.vertical, 7)
                                .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                        }
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(filteredStudioStudents, id: \.id) { stu in
                                    let sel = selectedStudentId == stu.id
                                    Button {
                                        selectedStudentId = stu.id
                                    } label: {
                                        Text(stu.name)
                                            .font(.subheadline.weight(sel ? .semibold : .regular))
                                            .padding(.horizontal, 12)
                                            .padding(.vertical, 8)
                                            .background(
                                                sel ? TCAdaptiveColors.brandFill : Color(.tertiarySystemFill),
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

                // 2.5 Answer Key / Rubric (Optional)
                VStack(alignment: .leading, spacing: 8) {
                    Text(L10n("grading.answer.key.label"))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(cobaltInk)
                    TextField(
                        L10n("grading.answer.key.placeholder"),
                        text: $answerKey,
                        axis: .vertical
                    )
                    .lineLimit(2...4)
                    .font(.subheadline)
                    .padding(10)
                    .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(14)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                .disabled(submitting)

                // 3. Exam Photo & Batch Upload Card
                VStack(alignment: .leading, spacing: 12) {
                    Text(L10n("dash.exam.photo"))
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(cobaltInk)

                    HStack(spacing: 10) {
                        #if canImport(UIKit)
                        Button {
                            showCameraSheet = true
                        } label: {
                            HStack(spacing: 6) {
                                Image(systemName: "camera.fill")
                                Text(L10n("dash.camera"))
                            }
                            .font(.subheadline.weight(.semibold))
                            .frame(maxWidth: .infinity, alignment: .center)
                            .padding(.vertical, 11)
                            .background(TCAdaptiveColors.brandFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                            .foregroundStyle(.white)
                        }
                        .buttonStyle(.plain)
                        .disabled(submitting)
                        #endif
                        let photoLabel = imageData != nil ? L10n("dash.change") : L10n("dash.photos")
                        PhotosPicker(selection: $photoItem, matching: .images) {
                            HStack(spacing: 6) {
                                Image(systemName: "photo.on.rectangle.angled")
                                Text(photoLabel)
                            }
                            .font(.subheadline.weight(.medium))
                            .frame(maxWidth: .infinity, alignment: .center)
                            .padding(.vertical, 11)
                            .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                            .foregroundStyle(.primary)
                        }
                        .buttonStyle(.plain)
                        .disabled(submitting)
                    }

                    PhotosPicker(
                        selection: $batchPhotoItems,
                        maxSelectionCount: 20,
                        matching: .images
                    ) {
                        HStack(spacing: 6) {
                            Image(systemName: "photo.stack")
                            Text(L10n("batch.grading.pick"))
                        }
                        .font(.subheadline.weight(.medium))
                        .frame(maxWidth: .infinity, alignment: .center)
                        .padding(.vertical, 11)
                        .background(cobaltInk.opacity(0.10), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .foregroundStyle(cobaltInk)
                    }
                    .buttonStyle(.plain)
                    .disabled(submitting || selectedExamId.isEmpty)

                    if let progress = batchProgressText, !progress.isEmpty {
                        HStack(spacing: 10) {
                            ProgressView()
                                .controlSize(.small)
                                .tint(cobaltInk)
                            Text(progress)
                                .font(.caption.weight(.medium))
                                .foregroundStyle(.primary)
                                .monospacedDigit()
                            Spacer()
                        }
                        .padding(.horizontal, 12)
                        .padding(.vertical, 10)
                        .background(cobaltInk.opacity(0.08), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        .accessibilityLabel(progress)
                    }

                    #if canImport(UIKit)
                    if let uiImg = imagePreview, let meta = imageMeta {
                        TCCompressedImagePreviewBar(
                            preview: uiImg,
                            result: meta,
                            title: nil,
                            showRemoveButton: !submitting
                        ) {
                            photoPickSeq += 1
                            photoPickTask?.cancel()
                            photoPickTask = nil
                            qcPrecheckTask?.cancel()
                            qcPrecheckTask = nil
                            imageData = nil
                            imageMeta = nil
                            imagePreview = nil
                            preUploadedFileId = nil
                            preUploadedFilename = nil
                            qcResult = nil
                            qcError = nil
                            qcChecking = false
                            photoItem = nil
                        }
                        if batchProgressText == nil {
                            Image(uiImage: uiImg)
                                .resizable()
                                .scaledToFit()
                                .frame(maxWidth: .infinity, maxHeight: 200)
                                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                        }
                    } else if let uiImg = imagePreview {
                        Image(uiImage: uiImg)
                            .resizable()
                            .scaledToFit()
                            .frame(maxWidth: .infinity, maxHeight: 200)
                            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                    }
                    #endif

                    if qcChecking {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small)
                            Text(L10n("grading.qc.checking"))
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        .padding(.horizontal, 12)
                        .padding(.vertical, 10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    } else if let qcErr = qcError, !qcErr.isEmpty {
                        HStack(alignment: .top, spacing: 8) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .foregroundStyle(.orange)
                            Text(L10n("grading.qc.failed", qcErr))
                                .font(.caption)
                                .foregroundStyle(.orange)
                        }
                        .padding(.horizontal, 12)
                        .padding(.vertical, 10)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    } else if let qc = qcResult {
                        if qc.status == "ok" && qc.warnings.isEmpty {
                            HStack(spacing: 8) {
                                Image(systemName: "checkmark.circle.fill")
                                    .foregroundStyle(.green)
                                Text(L10n("grading.qc.passed"))
                                    .font(.caption.weight(.medium))
                                    .foregroundStyle(.green)
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 10)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(Color.green.opacity(0.12), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        } else if !qc.warnings.isEmpty {
                            VStack(alignment: .leading, spacing: 6) {
                                HStack(spacing: 6) {
                                    Image(systemName: "exclamationmark.triangle.fill")
                                        .foregroundStyle(.orange)
                                    Text(L10n("grading.qc.warning.title"))
                                        .font(.caption.weight(.semibold))
                                        .foregroundStyle(.orange)
                                }
                                ForEach(Array(qc.warnings.enumerated()), id: \.offset) { _, w in
                                    Text("• \(w)")
                                        .font(.caption)
                                        .foregroundStyle(.primary)
                                }
                                #if canImport(UIKit)
                                Button(L10n("grading.qc.retake")) {
                                    showCameraSheet = true
                                }
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(cobaltInk)
                                .padding(.top, 2)
                                #endif
                            }
                            .padding(12)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        } else {
                            let isError = qc.status == "error"
                            let bannerTint: Color = isError ? .orange : cobaltInk
                            let fallbackMsg = isError ? L10n("grading.qc.unavailable") : L10n("grading.qc.skipped")
                            let displayMsg = qc.recommendation.isEmpty ? fallbackMsg : qc.recommendation
                            HStack(alignment: .top, spacing: 8) {
                                Image(systemName: isError ? "exclamationmark.triangle.fill" : "info.circle.fill")
                                    .foregroundStyle(bannerTint)
                                Text(displayMsg)
                                    .font(.caption)
                                    .foregroundStyle(isError ? .orange : .secondary)
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 10)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(bannerTint.opacity(0.10), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        }
                    }
                }
                .padding(14)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12, style: .continuous))

                // 4. Primary Full-Width Submit CTA
                let canSubmit = !submitting && !qcChecking && imageData != nil && !selectedExamId.isEmpty && !selectedStudentId.isEmpty
                Button {
                    if let qc = qcResult, !qc.warnings.isEmpty {
                        showQcConfirmAlert = true
                    } else {
                        submitSinglePaper()
                    }
                } label: {
                    Text(submitting ? L10n("dash.uploading") : L10n("dash.upload.grade"))
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity, alignment: .center)
                        .frame(height: 48)
                        .background(canSubmit ? TCAdaptiveColors.brandFill : Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                        .foregroundStyle(canSubmit ? .white : .secondary)
                }
                .buttonStyle(.plain)
                .disabled(!canSubmit)
            }
            .padding(14)
        }
        .background(Color(.systemGroupedBackground))
        .navigationTitle(L10n("dash.ai.grading"))
        .navigationBarTitleDisplayMode(.inline)
        #if canImport(UIKit)
        .fullScreenCover(isPresented: $showCameraSheet) {
            let examTitle = examsList.first(where: { $0.id == selectedExamId })?.title ?? L10n("dash.ai.grading")
            ExamBurstCameraView(
                contextLabel: examTitle,
                allowBurst: !selectedExamId.isEmpty,
                onSingleCaptured: { compressed, preview in
                    photoPickSeq += 1
                    photoPickTask?.cancel()
                    photoPickTask = nil
                    qcPrecheckTask?.cancel()
                    qcPrecheckTask = nil
                    let seq = photoPickSeq
                    imageData = compressed.data
                    imageMeta = compressed
                    imagePreview = preview
                    runQualityPrecheck(for: compressed.data, seq: seq)
                },
                onBurstDone: { burstFileURLs in
                    handleBurstPayloads(burstFileURLs)
                }
            )
            .ignoresSafeArea()
        }
        #endif
        .sheet(isPresented: $showStudentPickerSheet) {
            IOSSearchableStudentPickerSheet(
                title: L10n("dash.select.student"),
                students: activeStudents.map { StudentPickerOption(id: $0.id, name: $0.name, studentNo: $0.studentNo) },
                selectedStudentId: selectedStudentId
            ) { picked in
                if let picked {
                    selectedStudentId = picked.id
                }
            }
        }
        .sheet(isPresented: $showQuickCreateExamSheet) {
            if let cid = activeClassId {
                IOSQuickCreateExamSheet(session: session, classId: cid) { created in
                    examsLoadError = nil
                    if !examsList.contains(where: { $0.id == created.id }) {
                        examsList = [created] + examsList
                    }
                    selectedExamId = created.id
                    onToast(L10n("grades.exam.created.toast"))
                    onHaptic()
                }
            }
        }
        .alert(L10n("grading.qc.confirm.title"), isPresented: $showQcConfirmAlert) {
            Button(L10n("grading.qc.submit.anyway")) {
                submitSinglePaper()
            }
            Button(L10n("grading.qc.retake"), role: .cancel) {
                #if canImport(UIKit)
                showCameraSheet = true
                #endif
            }
        } message: {
            Text((qcResult?.warnings ?? []).joined(separator: "\n"))
        }
        .onChange(of: photoItem) { _, newItem in
            photoPickSeq += 1
            photoPickTask?.cancel()
            photoPickTask = nil
            qcPrecheckTask?.cancel()
            qcPrecheckTask = nil
            let reqSeq = photoPickSeq
            guard let newItem else { return }
            photoPickTask = Task {
                defer {
                    if reqSeq == photoPickSeq {
                        photoPickTask = nil
                    }
                }
                guard let raw = try? await newItem.loadTransferable(type: Data.self), !raw.isEmpty else { return }
                guard !Task.isCancelled, reqSeq == photoPickSeq else { return }
                #if canImport(UIKit)
                if let compressed = await TCImageCompressor.compressUnder2MBAsync(raw) {
                    guard !Task.isCancelled, reqSeq == photoPickSeq else { return }
                    imageData = compressed.result.data
                    imageMeta = compressed.result
                    imagePreview = compressed.preview
                    runQualityPrecheck(for: compressed.result.data, seq: reqSeq)
                } else {
                    guard !Task.isCancelled, reqSeq == photoPickSeq else { return }
                    onToast(L10n("img.compress.too_large"))
                }
                #else
                imageData = raw
                runQualityPrecheck(for: raw, seq: reqSeq)
                #endif
            }
        }
        .onChange(of: batchPhotoItems) { _, items in
            handleBatchItems(items)
        }
        .onAppear {
            isDisappeared = false
        }
        .onDisappear {
            guard !showCameraSheet else { return }
            isDisappeared = true
            photoPickSeq += 1
            photoPickTask?.cancel()
            photoPickTask = nil
            qcPrecheckTask?.cancel()
            qcPrecheckTask = nil
            batchUploadTask?.cancel()
            batchUploadTask = nil
        }
        .task(id: activeClassId) {
            await reloadExams()
        }
    }

    private func reloadExams() async {
        examsLoadError = nil
        guard let cid = activeClassId else { return }
        do {
            let fetched = try await LiveIOSClient.fetchExams(session: session, classId: cid)
            guard !Task.isCancelled else { return }
            examsList = fetched
            examsLoadError = nil
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled else { return }
            examsLoadError = TCUserFacingError.message(for: error)
        }
        if !examsList.contains(where: { $0.id == selectedExamId }) {
            selectedExamId = examsList.first?.id ?? ""
        }
        if !activeStudents.contains(where: { $0.id == selectedStudentId }) {
            selectedStudentId = activeStudents.first?.id ?? ""
        }
    }

    private func runQualityPrecheck(for data: Data, seq: Int) {
        qcPrecheckTask?.cancel()
        qcPrecheckTask = nil
        preUploadedFileId = nil
        preUploadedFilename = nil
        qcResult = nil
        qcError = nil
        qcChecking = true
        qcPrecheckTask = Task {
            defer {
                if seq == photoPickSeq {
                    qcChecking = false
                    qcPrecheckTask = nil
                }
            }
            guard !Task.isCancelled else { return }
            let fname = "ios_exam_\(Int(Date().timeIntervalSince1970)).jpg"
            do {
                let fid = try await LiveIOSClient.uploadExamPhoto(session: session, imageData: data, filename: fname)
                guard !fid.isEmpty, !Task.isCancelled, seq == photoPickSeq else { return }
                preUploadedFileId = fid
                preUploadedFilename = fname
                let qc = try await LiveIOSClient.checkGradingPhotoQuality(session: session, fileId: fid)
                guard !Task.isCancelled, seq == photoPickSeq else { return }
                qcResult = qc
            } catch is CancellationError {
                return
            } catch {
                guard !Task.isCancelled, seq == photoPickSeq else { return }
                qcError = TCUserFacingError.message(for: error)
            }
        }
    }

    private func submitSinglePaper() {
        guard !submitting,
              let cid = activeClassId,
              !selectedExamId.isEmpty,
              !selectedStudentId.isEmpty,
              let imgData = imageData else { return }
        let targetExamId = selectedExamId
        let targetStudentId = selectedStudentId
        let cachedFileId = preUploadedFileId
        let cachedFilename = preUploadedFilename
        let keySnapshot = answerKey
        submitting = true
        Task {
            defer { submitting = false }
            let fname = cachedFilename ?? "ios_exam_\(Int(Date().timeIntervalSince1970)).jpg"
            do {
                let fileId: String
                if let cached = cachedFileId, !cached.isEmpty {
                    fileId = cached
                } else {
                    fileId = try await LiveIOSClient.uploadExamPhoto(session: session, imageData: imgData, filename: fname)
                }
                guard !fileId.isEmpty else { throw URLError(.badServerResponse) }
                try await LiveIOSClient.createGradingTask(
                    session: session,
                    classId: cid,
                    examId: targetExamId,
                    studentId: targetStudentId,
                    fileId: fileId,
                    filename: fname,
                    answerKey: keySnapshot
                )
                photoPickSeq += 1
                imageData = nil
                imageMeta = nil
                preUploadedFileId = nil
                preUploadedFilename = nil
                qcResult = nil
                qcError = nil
                #if canImport(UIKit)
                imagePreview = nil
                #endif
                photoItem = nil
                gradingTasks = (try? await LiveIOSClient.fetchAiTasks(session: session)) ?? gradingTasks
                onToast(L10n("dash.grading.task.submitted"))
                onHaptic()
                if !isDisappeared {
                    dismiss()
                }
            } catch is CancellationError {
                return
            } catch {
                onToast(L10n("dash.upload.failed.please.retry"))
            }
        }
    }
}
#endif

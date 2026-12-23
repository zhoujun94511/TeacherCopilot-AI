#if canImport(SwiftUI)
import PhotosUI
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

extension IOSGradingStudioPageWrapper {
    func removeTempFiles(_ urls: [URL]) {
        guard !urls.isEmpty else { return }
        Task.detached(priority: .utility) {
            for url in urls {
                try? FileManager.default.removeItem(at: url)
            }
        }
    }

    func handleBurstPayloads(_ fileURLs: [URL]) {
        guard !fileURLs.isEmpty else { return }
        guard !submitting, let cid = activeClassId, !selectedExamId.isEmpty else {
            removeTempFiles(fileURLs)
            return
        }
        let targetExamId = selectedExamId
        let keySnapshot = answerKey
        let totalCount = fileURLs.count
        let activeSession = session
        let timestamp = Int(Date().timeIntervalSince1970)
        submitting = true
        batchUploadTask?.cancel()
        batchUploadTask = Task {
            defer {
                submitting = false
                batchProgressText = nil
                batchUploadTask = nil
                removeTempFiles(fileURLs)
            }
            let maxConcurrent = 3
            var uploadedByIndex: [Int: String] = [:]
            var completedCount = 0
            var failedCount = 0
            batchProgressText = L10n("img.compress.batch.progress", "1", String(totalCount))

            await withTaskGroup(of: (Int, String?).self) { group in
                var nextIdx = 0
                func enqueue(_ idx: Int) {
                    let url = fileURLs[idx]
                    let fname = "ios_burst_\(timestamp)_\(idx).jpg"
                    group.addTask {
                        defer { try? FileManager.default.removeItem(at: url) }
                        guard !Task.isCancelled,
                              let data = try? Data(contentsOf: url),
                              !data.isEmpty,
                              !Task.isCancelled else {
                            return (idx, nil)
                        }
                        let fid = try? await LiveIOSClient.uploadExamPhoto(session: activeSession, imageData: data, filename: fname)
                        return (idx, (fid?.isEmpty == false) ? fid : nil)
                    }
                }
                while nextIdx < min(maxConcurrent, totalCount) {
                    enqueue(nextIdx)
                    nextIdx += 1
                }
                for await (idx, fid) in group {
                    if Task.isCancelled {
                        group.cancelAll()
                        break
                    }
                    completedCount += 1
                    if let fid {
                        uploadedByIndex[idx] = fid
                    } else {
                        failedCount += 1
                    }
                    let shown = min(completedCount + 1, totalCount)
                    batchProgressText = L10n("img.compress.batch.progress", String(shown), String(totalCount))
                    if nextIdx < totalCount && !Task.isCancelled {
                        enqueue(nextIdx)
                        nextIdx += 1
                    }
                }
            }

            guard !Task.isCancelled else { return }
            let fileIds = uploadedByIndex.keys.sorted().compactMap { uploadedByIndex[$0] }
            guard !fileIds.isEmpty else {
                onToast(L10n("dash.upload.failed.please.retry"))
                return
            }
            do {
                let res = try await LiveIOSClient.batchCreateGradingTasks(
                    session: activeSession,
                    classId: cid,
                    examId: targetExamId,
                    fileIds: fileIds,
                    answerKey: keySnapshot
                )
                guard !Task.isCancelled else { return }
                gradingTasks = (try? await LiveIOSClient.fetchAiTasks(session: activeSession)) ?? gradingTasks
                if failedCount > 0 {
                    onToast(L10n("batch.grading.queued.with_failed", res.createdCount, res.matchedCount, res.unmatchedCount, failedCount))
                } else {
                    onToast(L10n("batch.grading.queued", res.createdCount, res.matchedCount, res.unmatchedCount))
                }
                onHaptic()
                if !isDisappeared && !Task.isCancelled {
                    dismiss()
                }
            } catch is CancellationError {
                return
            } catch {
                onToast(L10n("dash.upload.failed.please.retry"))
            }
        }
    }

    func handleBatchItems(_ items: [PhotosPickerItem]) {
        guard !items.isEmpty, !submitting, let cid = activeClassId, !selectedExamId.isEmpty else { return }
        let targetExamId = selectedExamId
        let keySnapshot = answerKey
        let totalCount = items.count
        let activeSession = session
        let timestamp = Int(Date().timeIntervalSince1970)
        submitting = true
        batchUploadTask?.cancel()
        batchUploadTask = Task {
            defer {
                submitting = false
                batchPhotoItems = []
                batchProgressText = nil
                batchUploadTask = nil
                if imageData == nil {
                    imageMeta = nil
                    #if canImport(UIKit)
                    imagePreview = nil
                    #endif
                }
            }
            let maxConcurrent = 3
            var uploadedByIndex: [Int: String] = [:]
            var completedCount = 0
            var failedCount = 0
            batchProgressText = L10n("img.compress.batch.progress", "1", String(totalCount))

            await withTaskGroup(of: (Int, String?).self) { group in
                var nextIdx = 0
                func enqueue(_ idx: Int) {
                    let item = items[idx]
                    let fname = "ios_batch_\(timestamp)_\(idx).jpg"
                    group.addTask {
                        guard !Task.isCancelled,
                              let rawData = try? await item.loadTransferable(type: Data.self),
                              !rawData.isEmpty,
                              !Task.isCancelled else {
                            return (idx, nil)
                        }
                        let uploadPayload: Data? = await Task.detached(priority: .userInitiated) {
                            autoreleasepool {
                                #if canImport(UIKit)
                                return TCImageCompressor.compressUnder2MB(rawData)?.result.data
                                #else
                                return rawData
                                #endif
                            }
                        }.value
                        guard !Task.isCancelled, let uploadData = uploadPayload, !uploadData.isEmpty else {
                            return (idx, nil)
                        }
                        let fid = try? await LiveIOSClient.uploadExamPhoto(session: activeSession, imageData: uploadData, filename: fname)
                        return (idx, (fid?.isEmpty == false) ? fid : nil)
                    }
                }
                while nextIdx < min(maxConcurrent, totalCount) {
                    enqueue(nextIdx)
                    nextIdx += 1
                }
                for await (idx, fid) in group {
                    if Task.isCancelled {
                        group.cancelAll()
                        break
                    }
                    completedCount += 1
                    if let fid {
                        uploadedByIndex[idx] = fid
                    } else {
                        failedCount += 1
                    }
                    let shown = min(completedCount + 1, totalCount)
                    batchProgressText = L10n("img.compress.batch.progress", String(shown), String(totalCount))
                    if nextIdx < totalCount && !Task.isCancelled {
                        enqueue(nextIdx)
                        nextIdx += 1
                    }
                }
            }

            guard !Task.isCancelled else { return }
            let fileIds = uploadedByIndex.keys.sorted().compactMap { uploadedByIndex[$0] }
            guard !fileIds.isEmpty else {
                onToast(L10n("dash.upload.failed.please.retry"))
                return
            }
            do {
                let res = try await LiveIOSClient.batchCreateGradingTasks(
                    session: activeSession,
                    classId: cid,
                    examId: targetExamId,
                    fileIds: fileIds,
                    answerKey: keySnapshot
                )
                guard !Task.isCancelled else { return }
                gradingTasks = (try? await LiveIOSClient.fetchAiTasks(session: activeSession)) ?? gradingTasks
                if failedCount > 0 {
                    onToast(L10n("batch.grading.queued.with_failed", res.createdCount, res.matchedCount, res.unmatchedCount, failedCount))
                } else {
                    onToast(L10n("batch.grading.queued", res.createdCount, res.matchedCount, res.unmatchedCount))
                }
                onHaptic()
                if !isDisappeared && !Task.isCancelled {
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

/// Inline Quick-Create Exam sheet used by Grading Studio (with decimalPad keyboard Done toolbar & last-subject memory).
struct IOSQuickCreateExamSheet: View {
    let session: LiveSessionInfo
    let classId: String
    let onCreated: (ExamSummaryItem) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var title: String = ""
    @State private var subject: String = TCSubjectPreference.lastUsed
    @State private var fullScoreText: String = "100"
    @State private var examDate: Date = Date()
    @State private var creating: Bool = false
    @State private var errorMsg: String? = nil

    private static let dateFormatter: DateFormatter = {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(L10n("grades.exam.field.title"), text: $title)
                    TextField(L10n("grades.exam.field.subject"), text: $subject)
                    HStack {
                        Text(L10n("grades.exam.field.full_score"))
                        Spacer()
                        TextField("100", text: $fullScoreText)
                            .keyboardType(.decimalPad)
                            .multilineTextAlignment(.trailing)
                            .frame(width: 80)
                    }
                    DatePicker(L10n("grades.exam.field.date"), selection: $examDate, displayedComponents: .date)
                }
                if let err = errorMsg, !err.isEmpty {
                    Section {
                        Text(err)
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }
                }
            }
            .scrollDismissesKeyboard(.interactively)
            .navigationTitle(L10n("grades.create.exam.title"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(L10n("action.cancel")) { dismiss() }
                        .disabled(creating)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(L10n("action.confirm")) { submit() }
                        .disabled(
                            creating
                                || title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                                || subject.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                        )
                }
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button(L10n("auth.done")) { TCKeyboardDismiss.dismiss() }
                }
            }
        }
    }

    private func submit() {
        guard !creating else { return }
        let trimmedTitle = title.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimmedSubject = subject.trimmingCharacters(in: .whitespacesAndNewlines)
        let full = Double(fullScoreText.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 100
        guard !trimmedTitle.isEmpty, !trimmedSubject.isEmpty else { return }
        creating = true
        errorMsg = nil
        Task {
            defer { creating = false }
            do {
                let created = try await LiveIOSClient.createExam(
                    session: session,
                    classId: classId,
                    title: trimmedTitle,
                    subject: trimmedSubject,
                    fullScore: max(1, full),
                    examDate: Self.dateFormatter.string(from: examDate)
                )
                TCSubjectPreference.save(trimmedSubject)
                guard !Task.isCancelled else { return }
                onCreated(created)
                dismiss()
            } catch is CancellationError {
                return
            } catch {
                errorMsg = TCUserFacingError.message(for: error)
            }
        }
    }
}
#endif

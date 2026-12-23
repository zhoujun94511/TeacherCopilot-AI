#if canImport(SwiftUI)
import SwiftUI
#if canImport(UIKit)
import UIKit
#endif

/// Disk cache for downloaded exam photos in Caches directory so reopening grading reviews avoids redundant downloads.
/// All disk I/O runs off `@MainActor` via detached tasks / dedicated actor, scoped by workspaceId with LRU eviction.
enum TCExamPhotoCache {
    private static let maxCachedFiles = 40

    private actor DiskStore {
        private var cacheDir: URL? {
            let fm = FileManager.default
            let base = fm.urls(for: .cachesDirectory, in: .userDomainMask).first ?? fm.temporaryDirectory
            let dir = base.appendingPathComponent("TCExamPhotos", isDirectory: true)
            if !fm.fileExists(atPath: dir.path) {
                try? fm.createDirectory(at: dir, withIntermediateDirectories: true)
            }
            return dir
        }

        private func fileURL(for key: String) -> URL? {
            let safe = key.filter { $0.isLetter || $0.isNumber || $0 == "-" || $0 == "_" }
            guard !safe.isEmpty, let dir = cacheDir else { return nil }
            return dir.appendingPathComponent("\(safe).img")
        }

        func loadData(for key: String) -> Data? {
            guard let url = fileURL(for: key),
                  let data = try? Data(contentsOf: url),
                  !data.isEmpty else { return nil }
            try? FileManager.default.setAttributes([.modificationDate: Date()], ofItemAtPath: url.path)
            return data
        }

        func saveData(_ data: Data, for key: String) {
            guard !data.isEmpty, let url = fileURL(for: key) else { return }
            try? data.write(to: url, options: .atomic)
            evictIfNeeded()
        }

        func clearAll() {
            let fm = FileManager.default
            let base = fm.urls(for: .cachesDirectory, in: .userDomainMask).first ?? fm.temporaryDirectory
            let dir = base.appendingPathComponent("TCExamPhotos", isDirectory: true)
            if fm.fileExists(atPath: dir.path) {
                try? fm.removeItem(at: dir)
            }
        }

        private func evictIfNeeded() {
            guard let dir = cacheDir else { return }
            let fm = FileManager.default
            guard let urls = try? fm.contentsOfDirectory(
                at: dir,
                includingPropertiesForKeys: [.contentModificationDateKey],
                options: [.skipsHiddenFiles]
            ), urls.count > TCExamPhotoCache.maxCachedFiles else { return }

            let sorted = urls.sorted { lhs, rhs in
                let d1 = (try? lhs.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
                let d2 = (try? rhs.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
                return d1 < d2
            }
            let excess = sorted.count - TCExamPhotoCache.maxCachedFiles
            for url in sorted.prefix(excess) {
                try? fm.removeItem(at: url)
            }
        }
    }

    private static let store = DiskStore()

    static func scopedKey(workspaceId: String, fileId: String) -> String {
        "\(workspaceId)_\(fileId)"
    }

    static func loadData(workspaceId: String, fileId: String) async -> Data? {
        let key = scopedKey(workspaceId: workspaceId, fileId: fileId)
        return await Task.detached(priority: .userInitiated) {
            await store.loadData(for: key)
        }.value
    }

    static func saveData(_ data: Data, workspaceId: String, fileId: String) async {
        let key = scopedKey(workspaceId: workspaceId, fileId: fileId)
        await Task.detached(priority: .userInitiated) {
            await store.saveData(data, for: key)
        }.value
    }

    static func clearAll() {
        Task.detached(priority: .userInitiated) {
            await store.clearAll()
        }
    }
}

#if canImport(UIKit)
enum TCBase64ImageDecoder {
    static func decode(_ dataUrl: String?) -> UIImage? {
        guard let raw = dataUrl?.trimmingCharacters(in: .whitespacesAndNewlines), !raw.isEmpty else {
            return nil
        }
        let b64: String
        if let comma = raw.firstIndex(of: ",") {
            b64 = String(raw[raw.index(after: comma)...])
        } else {
            b64 = raw
        }
        guard let data = Data(base64Encoded: b64, options: .ignoreUnknownCharacters) else {
            return nil
        }
        return UIImage(data: data)
    }
}

/// Full-screen exam photo preview with pinch-to-zoom (MagnificationGesture), drag panning, and double-tap reset.
struct TCZoomableExamPhotoSheet: View {
    let image: UIImage
    let title: String
    @Environment(\.dismiss) private var dismiss

    @State private var scale: CGFloat = 1.0
    @State private var lastScale: CGFloat = 1.0
    @State private var offset: CGSize = .zero
    @State private var lastOffset: CGSize = .zero

    private func clampedOffset(_ proposed: CGSize, in size: CGSize, for currentScale: CGFloat) -> CGSize {
        guard currentScale > 1.0 else { return .zero }
        let maxX = max(0, (size.width * (currentScale - 1.0)) / 2.0)
        let maxY = max(0, (size.height * (currentScale - 1.0)) / 2.0)
        return CGSize(
            width: min(max(proposed.width, -maxX), maxX),
            height: min(max(proposed.height, -maxY), maxY)
        )
    }

    var body: some View {
        NavigationStack {
            GeometryReader { geo in
                ZStack(alignment: .bottom) {
                    Color.black.ignoresSafeArea()
                    Image(uiImage: image)
                        .resizable()
                        .scaledToFit()
                        .frame(width: geo.size.width, height: geo.size.height)
                        .scaleEffect(scale)
                        .offset(offset)
                        .gesture(
                            MagnificationGesture()
                                .onChanged { value in
                                    let next = min(max(lastScale * value, 1.0), 4.5)
                                    scale = next
                                    offset = clampedOffset(offset, in: geo.size, for: next)
                                }
                                .onEnded { _ in
                                    if scale <= 1.05 {
                                        withAnimation(.spring(response: 0.25, dampingFraction: 0.85)) {
                                            scale = 1.0
                                            lastScale = 1.0
                                            offset = .zero
                                            lastOffset = .zero
                                        }
                                    } else {
                                        lastScale = scale
                                        let clamped = clampedOffset(offset, in: geo.size, for: scale)
                                        withAnimation(.spring(response: 0.22, dampingFraction: 0.88)) {
                                            offset = clamped
                                        }
                                        lastOffset = clamped
                                    }
                                }
                        )
                        .simultaneousGesture(
                            DragGesture()
                                .onChanged { value in
                                    guard scale > 1.05 else { return }
                                    let proposed = CGSize(
                                        width: lastOffset.width + value.translation.width,
                                        height: lastOffset.height + value.translation.height
                                    )
                                    offset = clampedOffset(proposed, in: geo.size, for: scale)
                                }
                                .onEnded { _ in
                                    guard scale > 1.05 else { return }
                                    let clamped = clampedOffset(offset, in: geo.size, for: scale)
                                    offset = clamped
                                    lastOffset = clamped
                                }
                        )
                        .onTapGesture(count: 2) {
                            withAnimation(.spring(response: 0.28, dampingFraction: 0.82)) {
                                if scale > 1.2 {
                                    scale = 1.0
                                    lastScale = 1.0
                                    offset = .zero
                                    lastOffset = .zero
                                } else {
                                    scale = 2.4
                                    lastScale = 2.4
                                    offset = .zero
                                    lastOffset = .zero
                                }
                            }
                        }

                    Text(L10n("grading.photo.zoom.hint"))
                        .font(.caption)
                        .foregroundStyle(.white.opacity(0.85))
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .background(Color.black.opacity(0.55), in: Capsule())
                        .padding(.bottom, 16)
                }
            }
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(L10n("feature.close")) { dismiss() }
                }
            }
        }
        .interactiveDismissDisabled(scale > 1.05)
    }
}
#endif

/// Individual question grading card supporting crop preview, quick-score pills (0 / half / full),
/// direct numeric input, 0.5 stepper, and clean read-only display.
struct IOSGradingQuestionCardView: View {
    @Binding var question: IOSGradingQuestion
    let isEditable: Bool
    var onTapCropImage: ((TCExamPhotoImage) -> Void)? = nil

    @State private var scoreDraft: String = ""
    #if canImport(UIKit)
    @State private var cropImage: UIImage? = nil
    #endif
    @FocusState private var isScoreFieldFocused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(L10n("feature.q", question.questionNo)).fontWeight(.bold)
                if question.confidence < 0.6 {
                    Text(L10n("feature.check"))
                        .font(.caption2.weight(.semibold))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.orange.opacity(0.16), in: Capsule())
                        .foregroundStyle(.orange)
                }
                if question.mathVerify == "conflict" {
                    Text(L10n("grading.math.conflict"))
                        .font(.caption2.weight(.semibold))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.red.opacity(0.14), in: Capsule())
                        .foregroundStyle(.red)
                }
                Spacer()
                Text("\(formatGradingScore(question.score))/\(formatGradingScore(question.maxScore))")
                    .fontWeight(.bold)
                    .monospacedDigit()
                    .foregroundStyle(.blue)
            }

            #if canImport(UIKit)
            if let cropImg = cropImage {
                Button {
                    onTapCropImage?(cropImg)
                } label: {
                    Image(uiImage: cropImg)
                        .resizable()
                        .scaledToFit()
                        .frame(maxWidth: .infinity, maxHeight: 130)
                        .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: 8, style: .continuous)
                                .stroke(Color(.separator).opacity(0.4), lineWidth: 0.8)
                        )
                }
                .buttonStyle(.plain)
                .accessibilityLabel(L10n("grading.crop.preview"))
            }
            #endif

            if !question.question.isEmpty {
                Text(question.question)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(3)
            }
            if !question.studentAnswer.isEmpty {
                Text(L10n("feature.student_2", question.studentAnswer)).font(.caption)
            }
            if !question.referenceAnswer.isEmpty {
                Text(L10n("feature.ref", question.referenceAnswer))
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            if !question.reason.isEmpty {
                Text(L10n("feature.ai.note", question.reason))
                    .font(.caption)
                    .foregroundStyle(.orange)
            }

            if isEditable && question.maxScore > 0 {
                let halfScore = ((question.maxScore / 2.0) * 2.0).rounded() / 2.0
                HStack(spacing: 6) {
                    quickScorePill(title: L10n("grading.score.zero"), target: 0)
                    quickScorePill(title: L10n("grading.score.half"), target: halfScore)
                    quickScorePill(title: L10n("grading.score.full"), target: question.maxScore)
                    Spacer(minLength: 4)
                    TextField(L10n("grading.score.input.placeholder"), text: $scoreDraft)
                        .keyboardType(.decimalPad)
                        .multilineTextAlignment(.trailing)
                        .font(.subheadline.monospacedDigit())
                        .focused($isScoreFieldFocused)
                        .frame(width: 64)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 5)
                        .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 7, style: .continuous))
                        .onChange(of: scoreDraft) { _, newVal in
                            guard isScoreFieldFocused else { return }
                            let cleaned = newVal.trimmingCharacters(in: .whitespacesAndNewlines)
                            if let parsed = Double(cleaned) {
                                let clamped = min(max(0, parsed), question.maxScore)
                                if abs(clamped - question.score) > 0.001 {
                                    question.score = clamped
                                }
                            }
                        }
                        .onSubmit {
                            isScoreFieldFocused = false
                            scoreDraft = formatGradingScore(question.score)
                        }
                }
                Stepper(
                    value: Binding(
                        get: { question.score },
                        set: { newVal in
                            let clamped = min(max(0, newVal), max(0, question.maxScore))
                            question.score = clamped
                            isScoreFieldFocused = false
                            scoreDraft = formatGradingScore(clamped)
                        }
                    ),
                    in: 0...max(0, question.maxScore),
                    step: 0.5
                ) {
                    Text(L10n("feature.adjust.score")).font(.caption)
                }
            }
        }
        .padding(.vertical, 4)
        .onAppear {
            scoreDraft = formatGradingScore(question.score)
        }
        .onChange(of: isScoreFieldFocused) { _, focused in
            if !focused {
                scoreDraft = formatGradingScore(question.score)
            }
        }
        .onChange(of: question.score) { _, newScore in
            if !isScoreFieldFocused {
                scoreDraft = formatGradingScore(newScore)
            }
        }
        #if canImport(UIKit)
        .task(id: question.cropDataUrl) {
            let raw = question.cropDataUrl
            guard let raw, !raw.isEmpty else {
                cropImage = nil
                return
            }
            let decoded = await Task.detached(priority: .userInitiated) {
                TCBase64ImageDecoder.decode(raw)
            }.value
            guard !Task.isCancelled else { return }
            cropImage = decoded
        }
        #endif
    }

    private func quickScorePill(title: String, target: Double) -> some View {
        let isSelected = abs(question.score - target) < 0.01
        return Button {
            question.score = target
            scoreDraft = formatGradingScore(target)
            isScoreFieldFocused = false
        } label: {
            Text(title)
                .font(.caption.weight(isSelected ? .semibold : .regular))
                .padding(.horizontal, 11)
                .frame(minHeight: 40)
                .background(
                    isSelected ? TCAdaptiveColors.brandFill : Color(.tertiarySystemFill),
                    in: Capsule()
                )
                .foregroundStyle(isSelected ? .white : .primary)
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(L10n("feature.q", question.questionNo)) \(title)")
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}
#endif

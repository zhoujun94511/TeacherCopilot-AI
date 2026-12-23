#if canImport(SwiftUI) && canImport(UIKit)
@preconcurrency import AVFoundation
import SwiftUI
import UIKit

/// Native AVFoundation Exam Camera supporting both Single Shot and Multi-Paper Burst Capture (up to 60 papers).
struct ExamBurstCameraView: View {
    let contextLabel: String
    let allowBurst: Bool
    let onSingleCaptured: (TCImageCompressor.CompressedImageResult, UIImage) -> Void
    let onBurstDone: ([URL]) -> Void

    @Environment(\.dismiss) private var dismiss
    @StateObject private var controller = BurstCameraController()
    @State private var burstMode = false
    @State private var flashMode: AVCaptureDevice.FlashMode = .auto
    @State private var burstFileURLs: [URL] = []
    @State private var lastThumbnail: UIImage? = nil
    @State private var capturing = false
    @State private var isDismissed = false
    @State private var statusBanner: String? = nil
    @State private var showDiscardBurstAlert = false

    private let maxBurstCount = 60

    var body: some View {
        ZStack {
            Color(red: 0.047, green: 0.055, blue: 0.078).ignoresSafeArea()

            if controller.isSessionReady {
                BurstCameraPreviewRepresentable(session: controller.session)
                    .ignoresSafeArea()
            } else {
                VStack(spacing: 12) {
                    Image(systemName: "camera.viewfinder")
                        .font(.system(size: 40))
                        .foregroundStyle(.white.opacity(0.6))
                    Text(controller.errorMessage ?? L10n("camera.unavailable"))
                        .font(.subheadline)
                        .foregroundStyle(.white.opacity(0.85))
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 28)
                    if controller.isPermissionDenied {
                        Button(L10n("qr.login.open.settings")) {
                            if let url = URL(string: UIApplication.openSettingsURLString) {
                                UIApplication.shared.open(url)
                            }
                        }
                        .buttonStyle(.borderedProminent)
                        .padding(.top, 4)
                    }
                }
            }

            VStack(spacing: 0) {
                topBar
                Spacer()
                if let msg = statusBanner ?? controller.errorMessage, !msg.isEmpty {
                    Text(msg)
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .background(Color.black.opacity(0.68), in: Capsule())
                        .padding(.bottom, 10)
                }
                bottomBar
            }
        }
        .onAppear {
            controller.start()
        }
        .onDisappear {
            isDismissed = true
            controller.stop()
            cleanupUndeliveredBurstFiles()
        }
        .alert(L10n("camera.burst.discard.title"), isPresented: $showDiscardBurstAlert) {
            Button(L10n("camera.burst.continue"), role: .cancel) {}
            Button(L10n("camera.burst.discard.confirm"), role: .destructive) {
                isDismissed = true
                dismiss()
            }
        } message: {
            Text(L10n("camera.burst.discard.msg", burstFileURLs.count))
        }
    }

    private func undoLastBurstPhoto() {
        guard !capturing, let removed = burstFileURLs.popLast() else { return }
        Task.detached(priority: .utility) {
            try? FileManager.default.removeItem(at: removed)
        }
        if let prevURL = burstFileURLs.last {
            Task {
                let thumb: UIImage? = await Task.detached(priority: .userInitiated) {
                    guard let data = try? Data(contentsOf: prevURL) else { return nil }
                    return UIImage(data: data)
                }.value
                if !Task.isCancelled && burstFileURLs.last == prevURL {
                    lastThumbnail = thumb
                }
            }
        } else {
            lastThumbnail = nil
        }
    }

    private func cleanupUndeliveredBurstFiles() {
        let urls = burstFileURLs
        burstFileURLs = []
        guard !urls.isEmpty else { return }
        Task.detached(priority: .utility) {
            for url in urls {
                try? FileManager.default.removeItem(at: url)
            }
        }
    }

    private var flashAccessibilityValue: String {
        switch flashMode {
        case .on: return L10n("camera.flash.on")
        case .off: return L10n("camera.flash.off")
        default: return L10n("camera.flash.auto")
        }
    }

    private var topBar: some View {
        HStack {
            Button {
                if !burstFileURLs.isEmpty {
                    showDiscardBurstAlert = true
                } else {
                    isDismissed = true
                    dismiss()
                }
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(.white)
                    .frame(width: 44, height: 44)
                    .background(Color.white.opacity(0.16), in: Circle())
                    .contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(L10n("camera.a11y.close"))

            Spacer()

            Text(contextLabel)
                .font(.caption.weight(.semibold))
                .foregroundStyle(.white)
                .lineLimit(1)
                .padding(.horizontal, 12)
                .padding(.vertical, 6)
                .background(Color.black.opacity(0.55), in: Capsule())

            Spacer()

            Button {
                flashMode = switch flashMode {
                case .auto: .on
                case .on: .off
                default: .auto
                }
            } label: {
                let icon = switch flashMode {
                case .on: "bolt.fill"
                case .off: "bolt.slash"
                default: "bolt.badge.a.fill"
                }
                Image(systemName: icon)
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundStyle(flashMode == .on ? .yellow : .white)
                    .frame(width: 44, height: 44)
                    .background(Color.white.opacity(0.16), in: Circle())
                    .contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(L10n("camera.a11y.flash"))
            .accessibilityValue(flashAccessibilityValue)
        }
        .padding(.horizontal, 16)
        .padding(.top, 12)
    }

    private var bottomBar: some View {
        VStack(spacing: 12) {
            if allowBurst {
                HStack(spacing: 4) {
                    modeChip(title: L10n("camera.single.mode"), selected: !burstMode) {
                        burstMode = false
                    }
                    modeChip(title: L10n("camera.burst.mode"), selected: burstMode) {
                        burstMode = true
                    }
                }
                .padding(3)
                .background(Color.white.opacity(0.14), in: Capsule())
            }

            HStack(alignment: .center, spacing: 12) {
                // Left thumbnail + quick Undo button
                if burstMode && !burstFileURLs.isEmpty {
                    HStack(spacing: 8) {
                        if let thumb = lastThumbnail {
                            ZStack(alignment: .topTrailing) {
                                Image(uiImage: thumb)
                                    .resizable()
                                    .scaledToFill()
                                    .frame(width: 44, height: 44)
                                    .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                                Text("\(burstFileURLs.count)")
                                    .font(.caption2.weight(.bold).monospacedDigit())
                                    .foregroundStyle(.white)
                                    .padding(.horizontal, 5)
                                    .padding(.vertical, 1)
                                    .background(TCAdaptiveColors.brandFill, in: Capsule())
                                    .offset(x: 6, y: -6)
                            }
                        }
                        Button {
                            undoLastBurstPhoto()
                        } label: {
                            Image(systemName: "arrow.uturn.backward")
                                .font(.system(size: 15, weight: .semibold))
                                .foregroundStyle(.white)
                                .frame(width: 44, height: 44)
                                .background(Color.white.opacity(0.18), in: Circle())
                                .contentShape(Circle())
                        }
                        .buttonStyle(.plain)
                        .disabled(capturing)
                        .accessibilityLabel(L10n("camera.burst.undo"))
                    }
                    .frame(minWidth: 84, alignment: .leading)
                } else {
                    Color.clear.frame(minWidth: 84, maxWidth: 100, minHeight: 44, maxHeight: 48)
                }

                Spacer(minLength: 4)

                // Shutter button
                Button {
                    capturePhoto()
                } label: {
                    ZStack {
                        Circle()
                            .stroke(Color.white, lineWidth: 4)
                            .frame(width: 72, height: 72)
                        Circle()
                            .fill(capturing ? Color.white.opacity(0.5) : Color.white)
                            .frame(width: 58, height: 58)
                    }
                }
                .buttonStyle(.plain)
                .disabled(capturing || !controller.isSessionReady)
                .accessibilityLabel(L10n("camera.a11y.shutter"))
                .accessibilityValue(burstMode ? "\(burstFileURLs.count)" : "")

                Spacer(minLength: 4)

                // Right burst done button (never fixed-width clipped)
                if burstMode && !burstFileURLs.isEmpty {
                    Button {
                        guard !capturing, !isDismissed else { return }
                        isDismissed = true
                        let batch = burstFileURLs
                        burstFileURLs = []
                        dismiss()
                        onBurstDone(batch)
                    } label: {
                        Text(L10n("camera.burst.done", burstFileURLs.count))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.white)
                            .lineLimit(1)
                            .padding(.horizontal, 14)
                            .frame(minWidth: 84, minHeight: 44)
                            .background(TCAdaptiveColors.brandFill.opacity(capturing ? 0.5 : 1.0), in: Capsule())
                            .contentShape(Capsule())
                    }
                    .buttonStyle(.plain)
                    .disabled(capturing)
                    .fixedSize()
                    .accessibilityLabel(L10n("camera.burst.done", burstFileURLs.count))
                } else {
                    Color.clear.frame(minWidth: 84, maxWidth: 100, minHeight: 44, maxHeight: 48)
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 26)
        }
        .padding(.top, 14)
        .background(Color.black.opacity(0.65))
    }

    private func modeChip(title: String, selected: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(.caption.weight(.semibold))
                .foregroundStyle(selected ? .black : .white)
                .padding(.horizontal, 16)
                .frame(minHeight: 44)
                .background(selected ? Color.white : Color.clear, in: Capsule())
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private func capturePhoto() {
        guard !capturing, !isDismissed else { return }
        if burstMode && burstFileURLs.count >= maxBurstCount {
            statusBanner = L10n("camera.burst.limit", maxBurstCount)
            return
        }
        capturing = true
        statusBanner = nil
        let isBurst = burstMode
        controller.capturePhoto(flashMode: flashMode) { rawData in
            Task { @MainActor in
                defer { capturing = false }
                guard !isDismissed else { return }
                guard let rawData, !rawData.isEmpty else {
                    statusBanner = L10n("camera.unavailable")
                    return
                }
                guard let compressed = await TCImageCompressor.compressUnder2MBAsync(rawData) else {
                    if !isDismissed {
                        statusBanner = L10n("img.compress.too_large")
                    }
                    return
                }
                guard !isDismissed else { return }
                if isBurst {
                    let bytes = compressed.result.data
                    let savedURL: URL? = await Task.detached(priority: .userInitiated) {
                        let tmpURL = FileManager.default.temporaryDirectory
                            .appendingPathComponent("tc_burst_\(UUID().uuidString).jpg")
                        do {
                            try bytes.write(to: tmpURL, options: .atomic)
                            return tmpURL
                        } catch {
                            return nil
                        }
                    }.value
                    if isDismissed {
                        if let savedURL {
                            Task.detached(priority: .utility) {
                                try? FileManager.default.removeItem(at: savedURL)
                            }
                        }
                        return
                    }
                    if let savedURL {
                        burstFileURLs.append(savedURL)
                        lastThumbnail = compressed.preview
                    } else {
                        statusBanner = L10n("dash.upload.failed.please.retry")
                    }
                } else {
                    isDismissed = true
                    dismiss()
                    onSingleCaptured(compressed.result, compressed.preview)
                }
            }
        }
    }
}

@MainActor
private final class BurstCameraController: NSObject, ObservableObject {
    let session = AVCaptureSession()
    @Published var isSessionReady = false
    @Published var isPermissionDenied = false
    @Published var errorMessage: String? = nil

    private let sessionQueue = DispatchQueue(label: "com.teachercopilot.burstcamera.session")
    private let photoOutput = AVCapturePhotoOutput()
    private var configured = false
    private var activeDelegate: PhotoCaptureBox?
    nonisolated(unsafe) private var notificationTokens: [NSObjectProtocol] = []

    override init() {
        super.init()
        let center = NotificationCenter.default
        let interruptedToken = center.addObserver(
            forName: AVCaptureSession.wasInterruptedNotification,
            object: session,
            queue: nil
        ) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.isSessionReady = false
            }
        }
        let endedToken = center.addObserver(
            forName: AVCaptureSession.interruptionEndedNotification,
            object: session,
            queue: nil
        ) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.refreshSessionReadyState()
            }
        }
        notificationTokens = [interruptedToken, endedToken]
    }

    deinit {
        for token in notificationTokens {
            NotificationCenter.default.removeObserver(token)
        }
        notificationTokens.removeAll()
    }

    private func refreshSessionReadyState() {
        let captureSession = session
        let output = photoOutput
        sessionQueue.async { [weak self] in
            let active = captureSession.isRunning
                && (output.connection(with: .video).map { $0.isEnabled && $0.isActive } ?? false)
            Task { @MainActor [weak self] in
                self?.isSessionReady = active
            }
        }
    }

    func start() {
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            isPermissionDenied = false
            errorMessage = nil
            configureAndRun()
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { granted in
                Task { @MainActor [weak self] in
                    if granted {
                        self?.isPermissionDenied = false
                        self?.errorMessage = nil
                        self?.configureAndRun()
                    } else {
                        self?.isPermissionDenied = true
                        self?.errorMessage = L10n("camera.permission.denied")
                    }
                }
            }
        default:
            isPermissionDenied = true
            errorMessage = L10n("camera.permission.denied")
        }
    }

    func stop() {
        isSessionReady = false
        let captureSession = session
        sessionQueue.async {
            if captureSession.isRunning {
                captureSession.stopRunning()
            }
        }
    }

    private func configureAndRun() {
        let captureSession = session
        let output = photoOutput
        let alreadyConfigured = configured
        sessionQueue.async { [weak self] in
            if !alreadyConfigured {
                captureSession.beginConfiguration()
                captureSession.sessionPreset = .photo
                guard let device = AVCaptureDevice.default(.builtInWideAngleCamera, for: .video, position: .back),
                      let input = try? AVCaptureDeviceInput(device: device),
                      captureSession.canAddInput(input),
                      captureSession.canAddOutput(output) else {
                    captureSession.commitConfiguration()
                    Task { @MainActor [weak self] in
                        self?.isSessionReady = false
                        self?.errorMessage = L10n("camera.unavailable")
                    }
                    return
                }
                captureSession.addInput(input)
                captureSession.addOutput(output)
                captureSession.commitConfiguration()
            }
            if !captureSession.isRunning {
                captureSession.startRunning()
            }
            let ready = captureSession.isRunning
                && (output.connection(with: .video).map { $0.isEnabled && $0.isActive } ?? false)
            Task { @MainActor [weak self] in
                self?.configured = true
                self?.isSessionReady = ready
            }
        }
    }

    func capturePhoto(flashMode: AVCaptureDevice.FlashMode, completion: @escaping @Sendable (Data?) -> Void) {
        guard isSessionReady else {
            completion(nil)
            return
        }
        let captureSession = session
        let output = photoOutput
        let box = PhotoCaptureBox { [weak self] data in
            Task { @MainActor [weak self] in
                self?.activeDelegate = nil
            }
            completion(data)
        }
        activeDelegate = box
        sessionQueue.async { [weak self] in
            guard captureSession.isRunning,
                  let conn = output.connection(with: .video),
                  conn.isEnabled && conn.isActive else {
                Task { @MainActor [weak self] in
                    self?.isSessionReady = false
                    self?.activeDelegate = nil
                }
                completion(nil)
                return
            }
            let settings = AVCapturePhotoSettings()
            if output.supportedFlashModes.contains(flashMode) {
                settings.flashMode = flashMode
            }
            output.capturePhoto(with: settings, delegate: box)
        }
    }
}

private final class PhotoCaptureBox: NSObject, AVCapturePhotoCaptureDelegate, @unchecked Sendable {
    private let onComplete: @Sendable (Data?) -> Void

    init(onComplete: @escaping @Sendable (Data?) -> Void) {
        self.onComplete = onComplete
    }

    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        if error != nil {
            onComplete(nil)
            return
        }
        onComplete(photo.fileDataRepresentation())
    }
}

private struct BurstCameraPreviewRepresentable: UIViewRepresentable {
    let session: AVCaptureSession

    func makeUIView(context: Context) -> PreviewUIView {
        let view = PreviewUIView()
        view.previewLayer.session = session
        view.previewLayer.videoGravity = .resizeAspectFill
        return view
    }

    func updateUIView(_ uiView: PreviewUIView, context: Context) {
        uiView.previewLayer.session = session
    }

    final class PreviewUIView: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var previewLayer: AVCaptureVideoPreviewLayer {
            // Safe because layerClass is explicitly AVCaptureVideoPreviewLayer
            (layer as? AVCaptureVideoPreviewLayer) ?? AVCaptureVideoPreviewLayer()
        }
    }
}
#endif

#if canImport(SwiftUI)
import PhotosUI
import SwiftUI
#if canImport(AVFoundation)
@preconcurrency import AVFoundation
#endif
#if canImport(CoreImage)
import CoreImage
#endif
#if canImport(UIKit)
import UIKit
#endif

func parseIOSQrLoginTicket(_ raw: String) -> String? {
    let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !trimmed.isEmpty,
          trimmed.lowercased().hasPrefix("teachercopilot://qr-login"),
          let comps = URLComponents(string: trimmed),
          let ticket = comps.queryItems?.first(where: { $0.name == "ticket" })?.value?.trimmingCharacters(in: .whitespacesAndNewlines),
          LiveIOSClient.isValidQrTicket(ticket)
    else { return nil }
    return ticket
}

#if canImport(UIKit) && canImport(CoreImage)
private func decodeIOSQrFromImageData(_ data: Data) -> String? {
    guard let uiImage = UIImage(data: data),
          let ciImage = CIImage(image: uiImage) ?? uiImage.cgImage.map({ CIImage(cgImage: $0) }),
          let detector = CIDetector(
              ofType: CIDetectorTypeQRCode,
              context: nil,
              options: [CIDetectorAccuracy: CIDetectorAccuracyHigh]
          )
    else { return nil }
    let features = detector.features(in: ciImage)
    for feature in features {
        if let qr = feature as? CIQRCodeFeature, let msg = qr.messageString, !msg.isEmpty {
            return msg
        }
    }
    return nil
}
#endif

#if canImport(UIKit) && canImport(AVFoundation)
private final class QrScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    var onQrDetected: ((String) -> Void)?
    nonisolated(unsafe) private let session = AVCaptureSession()
    private var previewLayer: AVCaptureVideoPreviewLayer?
    private let sessionQueue = DispatchQueue(label: "com.teachercopilot.qrscanner")
    private var isPaused = false
    private var isExternallyPaused = false

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        let layer = AVCaptureVideoPreviewLayer(session: session)
        layer.videoGravity = .resizeAspectFill
        layer.frame = view.bounds
        view.layer.addSublayer(layer)
        previewLayer = layer
        configureSessionAsync()
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        previewLayer?.frame = view.bounds
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        isPaused = false
        sessionQueue.async { [weak self] in
            guard let self, !self.session.isRunning else { return }
            self.session.startRunning()
        }
    }

    override func viewWillDisappear(_ animated: Bool) {
        super.viewWillDisappear(animated)
        setTorch(false)
        sessionQueue.async { [weak self] in
            guard let self, self.session.isRunning else { return }
            self.session.stopRunning()
        }
    }

    func setTorch(_ on: Bool) {
        sessionQueue.async {
            guard let device = AVCaptureDevice.default(for: .video), device.hasTorch else { return }
            let target: AVCaptureDevice.TorchMode = on ? .on : .off
            do {
                try device.lockForConfiguration()
                defer { device.unlockForConfiguration() }
                if device.torchMode != target {
                    device.torchMode = target
                }
            } catch {}
        }
    }

    func resumeScanning() {
        isPaused = false
    }

    func setExternallyPaused(_ paused: Bool) {
        isExternallyPaused = paused
    }

    private func configureSessionAsync() {
        sessionQueue.async { [weak self] in
            guard let self else { return }
            self.session.beginConfiguration()
            guard let device = AVCaptureDevice.default(for: .video),
                  let input = try? AVCaptureDeviceInput(device: device),
                  self.session.canAddInput(input)
            else {
                self.session.commitConfiguration()
                return
            }
            self.session.addInput(input)

            let output = AVCaptureMetadataOutput()
            guard self.session.canAddOutput(output) else {
                self.session.commitConfiguration()
                return
            }
            self.session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: DispatchQueue.main)
            if output.availableMetadataObjectTypes.contains(.qr) {
                output.metadataObjectTypes = [.qr]
            }
            self.session.commitConfiguration()
        }
    }

    nonisolated func metadataOutput(
        _ output: AVCaptureMetadataOutput,
        didOutput metadataObjects: [AVMetadataObject],
        from connection: AVCaptureConnection
    ) {
        let code = (metadataObjects.first as? AVMetadataMachineReadableCodeObject)?.stringValue
        guard let code, !code.isEmpty else { return }
        Task { @MainActor [weak self] in
            guard let self, !self.isPaused, !self.isExternallyPaused else { return }
            self.isPaused = true
            self.onQrDetected?(code)
        }
    }
}

private struct QrCameraRepresentable: UIViewControllerRepresentable {
    let torchOn: Bool
    let resumeToken: Int
    let isExternallyPaused: Bool
    let onQrDetected: (String) -> Void

    final class Coordinator {
        var lastResumeToken = 0
        var lastTorchOn = false
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIViewController(context: Context) -> QrScannerController {
        let vc = QrScannerController()
        vc.onQrDetected = onQrDetected
        vc.setExternallyPaused(isExternallyPaused)
        return vc
    }

    func updateUIViewController(_ uiViewController: QrScannerController, context: Context) {
        uiViewController.onQrDetected = onQrDetected
        uiViewController.setExternallyPaused(isExternallyPaused)
        if context.coordinator.lastTorchOn != torchOn {
            context.coordinator.lastTorchOn = torchOn
            uiViewController.setTorch(torchOn)
        }
        if context.coordinator.lastResumeToken != resumeToken {
            context.coordinator.lastResumeToken = resumeToken
            uiViewController.resumeScanning()
        }
    }
}
#endif

struct QrLoginScannerView: View {
    let session: LiveSessionInfo
    let onFinished: (String?) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var cameraAuthorized = false
    @State private var cameraDenied = false
    @State private var torchOn = false
    @State private var resumeToken = 0
    @State private var scanningBusy = false
    @State private var isDecodingAlbum = false
    @State private var scannedInfo: LiveIOSClient.QrScanInfoDTO?
    @State private var confirming = false
    @State private var errorMessage: String?
    @State private var pickedPhotoItem: PhotosPickerItem?
    @State private var scanTask: Task<Void, Never>? = nil
    @State private var albumDecodeTask: Task<Void, Never>? = nil

    var body: some View {
        ZStack {
            if let info = scannedInfo {
                confirmView(info)
            } else if cameraAuthorized {
                scannerCameraView
            } else {
                permissionView
            }
        }
        .navigationBarBackButtonHidden(true)
        .toolbar(.hidden, for: .navigationBar)
        .task {
            await requestCameraAccess()
        }
        .onChange(of: pickedPhotoItem) { _, newItem in
            guard let newItem else { return }
            pickedPhotoItem = nil
            handlePickedPhoto(newItem)
        }
        .onDisappear {
            scanTask?.cancel()
            scanTask = nil
            albumDecodeTask?.cancel()
            albumDecodeTask = nil
        }
    }

    @ViewBuilder
    private var scannerCameraView: some View {
        ZStack {
            #if canImport(UIKit) && canImport(AVFoundation)
            QrCameraRepresentable(
                torchOn: torchOn,
                resumeToken: resumeToken,
                isExternallyPaused: scanningBusy || isDecodingAlbum
            ) { raw in
                handleQrDetected(raw)
            }
            .ignoresSafeArea()
            #else
            Color.black.ignoresSafeArea()
            #endif

            RoundedRectangle(cornerRadius: 20, style: .continuous)
                .stroke(Color.white, lineWidth: 2.5)
                .frame(width: 248, height: 248)

            VStack {
                HStack {
                    Button {
                        dismiss()
                    } label: {
                        Image(systemName: "chevron.left")
                            .font(.body.weight(.semibold))
                            .foregroundStyle(.white)
                            .frame(width: 44, height: 44)
                            .background(Color.black.opacity(0.45), in: Circle())
                            .contentShape(Circle())
                    }
                    .accessibilityLabel(L10n("action.back"))
                    Spacer()
                    Text(L10n("qr.login.title"))
                        .font(.headline)
                        .foregroundStyle(.white)
                    Spacer()
                    Color.clear.frame(width: 44, height: 44)
                }
                .padding(.horizontal, 16)
                .padding(.top, 12)

                Spacer()

                VStack(spacing: 16) {
                    if scanningBusy {
                        ProgressView()
                            .tint(.white)
                    }
                    if let err = errorMessage {
                        Text(err)
                            .font(.footnote)
                            .foregroundStyle(.white)
                            .padding(.horizontal, 14)
                            .padding(.vertical, 8)
                            .background(Color.red.opacity(0.85), in: RoundedRectangle(cornerRadius: 10))
                    }
                    Text(L10n("qr.login.scan.hint"))
                        .font(.subheadline)
                        .foregroundStyle(.white)
                        .padding(.horizontal, 16)
                        .padding(.vertical, 8)
                        .background(Color.black.opacity(0.6), in: Capsule())

                    HStack {
                        Button {
                            torchOn.toggle()
                        } label: {
                            VStack(spacing: 6) {
                                Image(systemName: torchOn ? "flashlight.on.fill" : "flashlight.off.fill")
                                    .font(.title3)
                                    .foregroundStyle(torchOn ? .black : .white)
                                    .frame(width: 52, height: 52)
                                    .background(torchOn ? Color.white : Color.black.opacity(0.55), in: Circle())
                                Text(L10n("qr.login.torch"))
                                    .font(.caption.weight(.medium))
                                    .foregroundStyle(.white)
                            }
                        }
                        .accessibilityLabel(L10n("qr.login.torch"))
                        .accessibilityAddTraits(torchOn ? .isSelected : [])

                        Spacer()

                        PhotosPicker(selection: $pickedPhotoItem, matching: .images) {
                            VStack(spacing: 6) {
                                Image(systemName: "photo.on.rectangle.angled")
                                    .font(.title3)
                                    .foregroundStyle(.white)
                                    .frame(width: 52, height: 52)
                                    .background(Color.black.opacity(0.55), in: Circle())
                                Text(L10n("qr.login.album"))
                                    .font(.caption.weight(.medium))
                                    .foregroundStyle(.white)
                            }
                        }
                        .accessibilityLabel(L10n("qr.login.album"))
                    }
                    .padding(.horizontal, 44)
                }
                .padding(.bottom, 32)
            }
        }
    }

    private func confirmView(_ info: LiveIOSClient.QrScanInfoDTO) -> some View {
        VStack(spacing: 0) {
            HStack {
                Button {
                    let ticket = info.ticket
                    let activeSession = session
                    dismiss()
                    Task.detached(priority: .utility) {
                        try? await LiveIOSClient.cancelQrLogin(session: activeSession, ticket: ticket, timeoutInterval: 5)
                    }
                } label: {
                    Image(systemName: "chevron.left")
                        .font(.body.weight(.semibold))
                        .foregroundStyle(.primary)
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .disabled(confirming)
                .accessibilityLabel(L10n("action.back"))
                Text(L10n("qr.login.confirm.title"))
                    .font(.headline)
                Spacer()
            }
            .padding(.horizontal, 12)
            .padding(.top, 8)

            Spacer()

            VStack(spacing: 12) {
                ZStack {
                    Circle()
                        .fill(Color.accentColor.opacity(0.14))
                        .frame(width: 84, height: 84)
                    Image(systemName: "desktopcomputer")
                        .font(.system(size: 36, weight: .medium))
                        .foregroundStyle(Color.accentColor)
                }
                .padding(.bottom, 8)

                Text(L10n("qr.login.confirm.heading"))
                    .font(.title3.bold())
                    .multilineTextAlignment(.center)
                Text(L10n("qr.login.confirm.account", info.accountName))
                    .font(.body)
                    .foregroundStyle(.secondary)
                Text(L10n("qr.login.confirm.device", info.webDeviceName))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                if let err = errorMessage, !err.isEmpty {
                    Text(err)
                        .font(.footnote)
                        .foregroundStyle(.red)
                        .multilineTextAlignment(.center)
                        .padding(.top, 6)
                }
            }
            .padding(.horizontal, 24)

            Spacer()

            VStack(spacing: 10) {
                Button {
                    guard !confirming else { return }
                    confirming = true
                    Task {
                        do {
                            try await LiveIOSClient.confirmQrLogin(session: session, ticket: info.ticket)
                            guard !Task.isCancelled else { return }
                            onFinished(L10n("qr.login.confirmed.toast"))
                            dismiss()
                        } catch is CancellationError {
                            confirming = false
                        } catch {
                            errorMessage = TCUserFacingError.message(for: error)
                            confirming = false
                        }
                    }
                } label: {
                    if confirming {
                        ProgressView()
                            .tint(.white)
                            .frame(maxWidth: .infinity, minHeight: 44)
                    } else {
                        Text(L10n("qr.login.confirm.btn"))
                            .font(.body.weight(.semibold))
                            .frame(maxWidth: .infinity, minHeight: 44)
                    }
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(confirming)

                Button {
                    let ticket = info.ticket
                    let activeSession = session
                    dismiss()
                    Task.detached(priority: .utility) {
                        try? await LiveIOSClient.cancelQrLogin(session: activeSession, ticket: ticket, timeoutInterval: 5)
                    }
                } label: {
                    Text(L10n("action.cancel"))
                        .frame(maxWidth: .infinity, minHeight: 44)
                }
                .buttonStyle(.bordered)
                .controlSize(.large)
                .disabled(confirming)
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 28)
        }
        .background(Color(.systemGroupedBackground).ignoresSafeArea())
    }

    private var permissionView: some View {
        VStack(spacing: 16) {
            Image(systemName: "qrcode.viewfinder")
                .font(.system(size: 48))
                .foregroundStyle(Color.accentColor)
            Text(L10n("qr.login.camera.permission"))
                .font(.body)
                .multilineTextAlignment(.center)
                .foregroundStyle(.secondary)
                .padding(.horizontal, 32)
            if let err = errorMessage {
                Text(err)
                    .font(.footnote)
                    .foregroundStyle(.red)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 24)
            }
            if cameraDenied {
                #if canImport(UIKit)
                Button(L10n("qr.login.open.settings")) {
                    if let url = URL(string: UIApplication.openSettingsURLString) {
                        UIApplication.shared.open(url)
                    }
                }
                .buttonStyle(.borderedProminent)
                #endif
            } else {
                Button(L10n("qr.login.grant.camera")) {
                    Task { await requestCameraAccess() }
                }
                .buttonStyle(.borderedProminent)
            }
            PhotosPicker(selection: $pickedPhotoItem, matching: .images) {
                Label(L10n("qr.login.album"), systemImage: "photo.on.rectangle.angled")
            }
            .buttonStyle(.bordered)
            Button(L10n("action.cancel")) {
                dismiss()
            }
            .buttonStyle(.bordered)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color(.systemGroupedBackground).ignoresSafeArea())
    }

    private func requestCameraAccess() async {
        #if canImport(AVFoundation)
        let status = AVCaptureDevice.authorizationStatus(for: .video)
        switch status {
        case .authorized:
            cameraAuthorized = true
            cameraDenied = false
        case .notDetermined:
            let granted = await AVCaptureDevice.requestAccess(for: .video)
            guard !Task.isCancelled else { return }
            cameraAuthorized = granted
            cameraDenied = !granted
        default:
            cameraAuthorized = false
            cameraDenied = true
        }
        #else
        cameraAuthorized = false
        cameraDenied = true
        #endif
    }

    private func handlePickedPhoto(_ item: PhotosPickerItem) {
        guard !scanningBusy, !isDecodingAlbum else { return }
        isDecodingAlbum = true
        scanningBusy = true
        errorMessage = nil
        albumDecodeTask?.cancel()
        albumDecodeTask = Task {
            defer { albumDecodeTask = nil }
            #if canImport(UIKit) && canImport(CoreImage)
            guard let data = try? await item.loadTransferable(type: Data.self) else {
                guard !Task.isCancelled else { return }
                isDecodingAlbum = false
                scanningBusy = false
                errorMessage = L10n("qr.login.no.qr.in.photo")
                resumeToken += 1
                return
            }
            guard !Task.isCancelled else { return }
            let raw = await Task.detached(priority: .userInitiated) {
                decodeIOSQrFromImageData(data)
            }.value
            guard !Task.isCancelled else { return }
            isDecodingAlbum = false
            scanningBusy = false
            guard let raw else {
                errorMessage = L10n("qr.login.no.qr.in.photo")
                resumeToken += 1
                return
            }
            handleQrDetected(raw, fromAlbum: true)
            #else
            isDecodingAlbum = false
            scanningBusy = false
            errorMessage = L10n("qr.login.no.qr.in.photo")
            resumeToken += 1
            #endif
        }
    }

    private func handleQrDetected(_ raw: String, fromAlbum: Bool = false) {
        if !fromAlbum && (scanningBusy || isDecodingAlbum) {
            resumeToken += 1
            return
        }
        guard !scanningBusy else { return }
        guard let ticket = parseIOSQrLoginTicket(raw) else {
            if fromAlbum {
                errorMessage = L10n("qr.login.no.qr.in.photo")
                resumeToken += 1
            } else {
                errorMessage = L10n("qr.login.invalid.qr")
                scanningBusy = true
                scanTask?.cancel()
                scanTask = Task {
                    defer { scanTask = nil }
                    try? await Task.sleep(nanoseconds: 1_200_000_000)
                    guard !Task.isCancelled else { return }
                    scanningBusy = false
                    resumeToken += 1
                }
            }
            return
        }
        scanningBusy = true
        errorMessage = nil
        scanTask?.cancel()
        scanTask = Task {
            defer { scanTask = nil }
            do {
                let info = try await LiveIOSClient.scanQrLogin(session: session, ticket: ticket)
                guard !Task.isCancelled else { return }
                scannedInfo = info
                scanningBusy = false
            } catch is CancellationError {
                scanningBusy = false
                return
            } catch {
                guard !Task.isCancelled else { return }
                errorMessage = TCUserFacingError.message(for: error)
                scanningBusy = false
                try? await Task.sleep(nanoseconds: 1_500_000_000)
                guard !Task.isCancelled else { return }
                resumeToken += 1
            }
        }
    }
}
#endif

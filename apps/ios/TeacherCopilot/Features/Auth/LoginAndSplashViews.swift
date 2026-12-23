#if canImport(SwiftUI)
import SwiftUI
#if canImport(Lottie)
import Lottie
#endif
#if canImport(UIKit)
import UIKit
#endif

struct LoginView: View {
    let onSignedIn: (LiveSessionInfo) -> Void

    @AppStorage("tc_ios_locale") private var localeRaw: String = "zh-Hans"
    @State private var serverURL: String = AppEnvironmentConfig.displayServerInput(AppEnvironmentConfig.resolvedServerURL())
    #if DEBUG
    @State private var username = "admin"
    @State private var password = "AdminPass2026"
    #else
    @State private var username = ""
    @State private var password = ""
    #endif
    @State private var showServerConfig: Bool = AppEnvironmentConfig.allowServerOverride && AppEnvironmentConfig.resolvedServerURL().isEmpty
    @State private var errorMsg: String? = nil
    @State private var loading = false

    private var isEN: Bool { localeRaw == "en" }

    private func dismissLoginKeyboard() {
        #if canImport(UIKit)
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
        #endif
    }

    var body: some View {
        NavigationStack {
            GeometryReader { proxy in
                ScrollView {
                    VStack(spacing: 20) {
                    Spacer(minLength: 16)
                    // Stitch I00b HD Brand Logo Card
                    RoundedRectangle(cornerRadius: 22, style: .continuous)
                        .fill(Color(.secondarySystemGroupedBackground))
                        .frame(width: 92, height: 92)
                        .overlay(
                            Image("BrandLogo")
                                .resizable()
                                .scaledToFit()
                                .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                                .padding(8)
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 22, style: .continuous)
                                .stroke(Color(.separator).opacity(0.45), lineWidth: 1)
                        )
                        .shadow(color: .black.opacity(0.08), radius: 8, y: 4)

                    VStack(spacing: 4) {
                        Text("TeacherCopilot").font(.title2.bold())
                        Text(L10n("brand.subtitle"))
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }

                    VStack(spacing: 14) {
                        TextField(L10n("auth.username.or.email"), text: $username)
                            .textContentType(.username)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .padding(14)
                            .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 12, style: .continuous))

                        SecureField(L10n("auth.password"), text: $password)
                            .textContentType(.password)
                            .padding(14)
                            .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 12, style: .continuous))

                        if AppEnvironmentConfig.allowServerOverride {
                            DisclosureGroup(L10n("auth.server.settings"), isExpanded: $showServerConfig) {
                                VStack(alignment: .leading, spacing: 6) {
                                    TextField(L10n("auth.server.ip.url"), text: $serverURL)
                                        .keyboardType(.numbersAndPunctuation)
                                        .textInputAutocapitalization(.never)
                                        .autocorrectionDisabled()
                                        .padding(12)
                                        .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                                    Text(L10n("auth.server.ip.hint"))
                                        .font(.caption)
                                        .foregroundStyle(.secondary)
                                }
                                .padding(.top, 8)
                            }
                            .font(.subheadline)
                        }

                        if let err = errorMsg {
                            Text(err)
                                .foregroundStyle(.red)
                                .font(.footnote)
                                .frame(maxWidth: .infinity, alignment: .leading)
                        }

                        Button {
                            guard !loading else { return }
                            dismissLoginKeyboard()
                            let normalized = AppEnvironmentConfig.normalizeServerURL(serverURL)
                            guard !normalized.isEmpty else {
                                errorMsg = L10n("auth.enter.server.ip.e")
                                showServerConfig = true
                                return
                            }
                            serverURL = AppEnvironmentConfig.displayServerInput(normalized)
                            loading = true
                            errorMsg = nil
                            Task {
                                do {
                                    let info = try await LiveIOSClient.login(serverURL: normalized, username: username, password: password)
                                    onSignedIn(info)
                                } catch {
                                    errorMsg = TCUserFacingError.message(for: error)
                                }
                                loading = false
                            }
                        } label: {
                            Text(loading ? L10n("auth.signing.in") : L10n("auth.sign.in"))
                                .font(.headline)
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 6)
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(TCAdaptiveColors.brandFill)
                        .controlSize(.large)
                        .disabled(loading)
                    }
                    .padding(20)
                    .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 20, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 20, style: .continuous)
                            .stroke(Color(.separator).opacity(0.35), lineWidth: 1)
                    )

                    Text(L10n("auth.offline.roll.call.local"))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                    .frame(maxWidth: 460)
                    .padding(.horizontal, 24)
                    .padding(.vertical, 20)
                    .frame(maxWidth: .infinity, minHeight: proxy.size.height, alignment: .top)
                    .background(Color(.systemGroupedBackground))
                    .contentShape(Rectangle())
                    .onTapGesture {
                        dismissLoginKeyboard()
                    }
                }
                .scrollDismissesKeyboard(.interactively)
                .background(Color(.systemGroupedBackground))
            }
            .toolbar {
                ToolbarItemGroup(placement: .keyboard) {
                    Spacer()
                    Button(L10n("auth.done")) {
                        dismissLoginKeyboard()
                    }
                }
            }
        }
    }
}

struct BrandLottieSplashView: View {
    var onSkip: () -> Void = {}
    @AppStorage("tc_ios_locale") private var localeRaw: String = "zh-Hans"
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var orbitRotate = false
    @State private var pulseExpand = false
    @State private var dotPhase = 0
    @State private var textVisible = false

    private var isEN: Bool { localeRaw.hasPrefix("en") }
    private var cobalt: Color { TCAdaptiveColors.brandText }

    var body: some View {
        VStack(spacing: 12) {
            // Stitch I00a/I00b + WatermarkCamera stage: 240pt pulsing cobalt orbital rings + centered 112pt HD BrandLogo card
            ZStack {
                if !reduceMotion {
                    Circle()
                        .stroke(cobalt.opacity(0.18), lineWidth: 2)
                        .frame(width: 196, height: 196)
                        .scaleEffect(pulseExpand ? 1.12 : 0.92)
                        .opacity(pulseExpand ? 0.15 : 0.65)
                        .animation(.easeInOut(duration: 1.8).repeatForever(autoreverses: true), value: pulseExpand)

                    Circle()
                        .trim(from: 0.05, to: 0.42)
                        .stroke(cobalt, style: StrokeStyle(lineWidth: 3.5, lineCap: .round))
                        .frame(width: 172, height: 172)
                        .rotationEffect(.degrees(orbitRotate ? 360 : 0))
                        .animation(.linear(duration: 2.4).repeatForever(autoreverses: false), value: orbitRotate)

                    Circle()
                        .trim(from: 0.55, to: 0.86)
                        .stroke(Color.indigo.opacity(0.75), style: StrokeStyle(lineWidth: 2.5, lineCap: .round))
                        .frame(width: 150, height: 150)
                        .rotationEffect(.degrees(orbitRotate ? -360 : 0))
                        .animation(.linear(duration: 3.2).repeatForever(autoreverses: false), value: orbitRotate)
                }

                RoundedRectangle(cornerRadius: 24, style: .continuous)
                    .fill(Color(.secondarySystemGroupedBackground))
                    .frame(width: 112, height: 112)
                    .overlay(
                        Image("BrandLogo")
                            .resizable()
                            .scaledToFit()
                            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                            .padding(10)
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: 24, style: .continuous)
                            .stroke(Color(.separator).opacity(0.45), lineWidth: 1)
                    )
                    .shadow(color: .black.opacity(0.10), radius: 10, y: 4)
            }
            .frame(width: 240, height: 240)

            VStack(spacing: 6) {
                Text("TeacherCopilot")
                    .font(.title2.bold())
                Text(L10n("brand.subtitle"))
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                if !reduceMotion {
                    HStack(spacing: 8) {
                        ForEach(0..<3, id: \.self) { idx in
                            Circle()
                                .fill(cobalt.opacity(dotPhase == idx ? 1.0 : 0.28))
                                .frame(width: 7, height: 7)
                                .scaleEffect(dotPhase == idx ? 1.2 : 0.85)
                                .animation(.easeInOut(duration: 0.35), value: dotPhase)
                        }
                    }
                    .padding(.top, 14)
                }
            }
            .opacity(textVisible || reduceMotion ? 1 : 0)
            .offset(y: textVisible || reduceMotion ? 0 : 8)
            .animation(.easeOut(duration: 0.42), value: textVisible)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color(.systemBackground))
        .contentShape(Rectangle())
        .onTapGesture { onSkip() }
        .onAppear {
            textVisible = true
            if !reduceMotion {
                orbitRotate = true
                pulseExpand = true
            }
        }
        .task {
            while !reduceMotion && !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(380))
                dotPhase = (dotPhase + 1) % 3
            }
        }
    }
}
#endif

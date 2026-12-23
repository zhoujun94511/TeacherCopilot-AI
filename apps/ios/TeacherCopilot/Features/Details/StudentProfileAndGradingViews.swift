#if canImport(SwiftUI)
import PhotosUI
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif


struct IOSStudentProfilePageWrapper: View {
    @Environment(\.modelContext) private var modelContext
    let studentId: String
    var classId: String? = nil
    let session: LiveSessionInfo
    let onQuickPoints: (String) -> Void
    let onGuardianSaved: () -> Void
    let onToast: (String) -> Void
    var onOfflineQueued: (() -> Void)? = nil

    @State private var profile: IOSStudentProfile? = nil
    @State private var loading: Bool = true
    @State private var awardingQuickPoint: Bool = false
    @State private var showAddGuardian = false
    @State private var gName = ""
    @State private var gRelation = ""
    @State private var gPhone = ""
    @State private var gWechat = ""
    @State private var gIsPrimary = false
    @State private var saving = false
    @State private var addGuardianError: String? = nil
    @State private var guardianPendingDelete: IOSGuardianContact? = nil
    @State private var deletingGuardian = false
    @State private var profileError: String? = nil
    @State private var hasLoadedOnce = false
    @State private var profileLoadSeq: Int = 0
    @State private var profileLoadTask: Task<Void, Never>? = nil
    @State private var shareUrl: URL? = nil
    @State private var sharingReport = false

    private func triggerManagedLoad(silent: Bool = false) {
        profileLoadSeq += 1
        let mySeq = profileLoadSeq
        profileLoadTask?.cancel()
        profileLoadTask = Task {
            defer {
                if mySeq == profileLoadSeq {
                    profileLoadTask = nil
                }
            }
            await loadProfile(silent: silent)
        }
    }

    private func loadProfile(silent: Bool = false) async {
        let targetStudentId = studentId
        if !silent {
            loading = true
            profileError = nil
        }
        do {
            let fetched = try await LiveIOSClient.fetchStudentProfile(session: session, studentId: targetStudentId)
            guard !Task.isCancelled, studentId == targetStudentId else { return }
            profile = fetched
            profileError = nil
            hasLoadedOnce = true
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, studentId == targetStudentId else { return }
            if !silent {
                profile = nil
                profileError = TCUserFacingError.message(for: error)
            }
        }
        guard !Task.isCancelled, studentId == targetStudentId else { return }
        if !silent {
            loading = false
        }
    }

    private func handleQuickAwardDelta(_ delta: Int, reason: String) {
        guard !awardingQuickPoint, let cid = classId, !cid.isEmpty else {
            onQuickPoints(studentId)
            return
        }
        awardingQuickPoint = true
        let sign = delta > 0 ? "+\(delta)" : "\(delta)"
        Task {
            defer { awardingQuickPoint = false }
            do {
                try await LiveIOSClient.awardPoints(
                    session: session,
                    classId: cid,
                    studentId: studentId,
                    delta: delta,
                    reason: reason
                )
                guard !Task.isCancelled else { return }
                onToast(L10n("dash.points.recorded", sign))
                triggerManagedLoad(silent: true)
            } catch is CancellationError {
                return
            } catch {
                let nsErr = error as NSError
                let isClientError = (nsErr.domain == "TeacherCopilotAPI" && (400...499).contains(nsErr.code))
                    || ((error as? URLError)?.code == .userAuthenticationRequired)
                if isClientError {
                    onToast(TCUserFacingError.message(for: error))
                } else {
                    let payload: [String: Any] = [
                        "class_id": cid,
                        "student_id": studentId,
                        "delta": delta,
                        "reason": reason,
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

    var body: some View {
        IOSStudentProfileSheet(
            profile: profile,
            loading: loading,
            errorMessage: profileError,
            onRetry: {
                triggerManagedLoad(silent: false)
            },
            onQuickPoints: onQuickPoints,
            onQuickAwardDelta: classId != nil ? { delta, reason in
                handleQuickAwardDelta(delta, reason: reason)
            } : nil,
            isQuickAwarding: awardingQuickPoint,
            onDeleteGuardian: { guardian in
                guardianPendingDelete = guardian
            },
            embeddedInNavigation: true
        )
        .navigationTitle(profile?.name ?? L10n("dash.profiles"))
        .navigationBarTitleDisplayMode(.inline)
        .alert(
            L10n("guardian.delete.confirm.title"),
            isPresented: Binding(
                get: { guardianPendingDelete != nil },
                set: { if !$0 { guardianPendingDelete = nil } }
            ),
            presenting: guardianPendingDelete
        ) { target in
            Button(L10n("action.cancel"), role: .cancel) {
                guardianPendingDelete = nil
            }
            Button(L10n("guardian.delete"), role: .destructive) {
                guard !deletingGuardian else { return }
                deletingGuardian = true
                Task {
                    defer { deletingGuardian = false }
                    do {
                        try await LiveIOSClient.deleteGuardian(session: session, guardianId: target.id)
                        guard !Task.isCancelled else { return }
                        triggerManagedLoad(silent: true)
                        onToast(L10n("guardian.deleted"))
                    } catch {
                        onToast(TCUserFacingError.message(for: error))
                    }
                }
            }
        } message: { target in
            Text(L10n("guardian.delete.confirm.msg", target.name))
        }
        .toolbar {
            ToolbarItemGroup(placement: .topBarTrailing) {
                Button {
                    guard !sharingReport else { return }
                    sharingReport = true
                    Task {
                        defer { sharingReport = false }
                        do {
                            let urlStr = try await LiveIOSClient.createStudentReportCardShare(session: session, studentId: studentId)
                            guard let u = URL(string: urlStr) else {
                                throw NSError(
                                    domain: "TeacherCopilotAPI",
                                    code: 500,
                                    userInfo: [NSLocalizedDescriptionKey: L10n("net.share.link.unavailable")]
                                )
                            }
                            shareUrl = u
                            #if canImport(UIKit)
                            UIPasteboard.general.string = urlStr
                            #endif
                            onToast(L10n("report.card.copied"))
                        } catch {
                            onToast(TCUserFacingError.message(for: error))
                        }
                    }
                } label: {
                    Image(systemName: "square.and.arrow.up")
                }
                .disabled(sharingReport)
                .accessibilityLabel(L10n("report.card.share"))
                Button {
                    addGuardianError = nil
                    showAddGuardian = true
                } label: {
                    Image(systemName: "person.badge.plus")
                }
                .accessibilityLabel(L10n("guardian.add"))
            }
        }
        #if canImport(UIKit)
        .sheet(isPresented: Binding(get: { shareUrl != nil }, set: { if !$0 { shareUrl = nil } })) {
            if let u = shareUrl {
                IOSActivityShareSheet(items: [u])
            }
        }
        #endif
        .sheet(isPresented: $showAddGuardian) {
            NavigationStack {
                Form {
                    TextField(L10n("guardian.name"), text: $gName)
                    TextField(L10n("guardian.relation"), text: $gRelation)
                    TextField(L10n("guardian.phone"), text: $gPhone)
                        .keyboardType(.phonePad)
                    TextField(L10n("guardian.wechat"), text: $gWechat)
                    Toggle(L10n("guardian.primary"), isOn: $gIsPrimary)
                    if let err = addGuardianError, !err.isEmpty {
                        Text(err)
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }
                }
                .scrollDismissesKeyboard(.interactively)
                .navigationTitle(L10n("guardian.add"))
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button(L10n("ai.voice.cancel")) {
                            addGuardianError = nil
                            showAddGuardian = false
                        }
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button(L10n("guardian.add")) {
                            guard !saving else { return }
                            saving = true
                            addGuardianError = nil
                            Task {
                                defer { saving = false }
                                do {
                                    try await LiveIOSClient.addGuardian(
                                        session: session,
                                        studentId: studentId,
                                        name: gName,
                                        relation: gRelation,
                                        phone: gPhone,
                                        wechat: gWechat,
                                        isPrimary: gIsPrimary
                                    )
                                    let refreshed = try? await LiveIOSClient.fetchStudentProfile(session: session, studentId: studentId)
                                    guard !Task.isCancelled else { return }
                                    if let refreshed { profile = refreshed }
                                    gName = ""
                                    gRelation = ""
                                    gPhone = ""
                                    gWechat = ""
                                    gIsPrimary = false
                                    showAddGuardian = false
                                    onGuardianSaved()
                                } catch {
                                    addGuardianError = TCUserFacingError.message(for: error)
                                }
                            }
                        }
                        .disabled(saving || gName.trimmingCharacters(in: .whitespaces).isEmpty || gRelation.trimmingCharacters(in: .whitespaces).isEmpty)
                    }
                    ToolbarItemGroup(placement: .keyboard) {
                        Spacer()
                        Button(L10n("auth.done")) {
                            TCKeyboardDismiss.dismiss()
                        }
                    }
                }
            }
        }
        .task(id: studentId) {
            profileLoadTask?.cancel()
            profileLoadTask = nil
            shareUrl = nil
            profile = nil
            hasLoadedOnce = false
            await loadProfile(silent: false)
        }
        .onAppear {
            if hasLoadedOnce && profileLoadTask == nil {
                triggerManagedLoad(silent: true)
            }
        }
        .onDisappear {
            profileLoadTask?.cancel()
            profileLoadTask = nil
        }
    }
}

#if canImport(UIKit)
private struct IOSActivityShareSheet: UIViewControllerRepresentable {
    let items: [Any]
    func makeUIViewController(context: Context) -> UIActivityViewController { UIActivityViewController(activityItems: items, applicationActivities: nil) }
    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}
#endif
#endif

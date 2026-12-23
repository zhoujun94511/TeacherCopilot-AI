#if canImport(SwiftUI)
import AVFoundation
import PhotosUI
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

extension MainAdaptiveView {
    func persistAiChatHistory() {
        guard let token = TCKeychainSessionStore().getAccessToken(), !token.isEmpty else { return }
        let nonWelcome = chatItems.filter { !$0.isWelcome }.suffix(40)
        let payload = nonWelcome.map { ["isUser": $0.isUser, "text": $0.text] as [String: Any] }
        if let data = try? JSONSerialization.data(withJSONObject: payload) {
            UserDefaults.standard.set(data, forKey: "tc_ios_ai_messages")
        }
        if let cid = aiConversationId {
            UserDefaults.standard.set(cid, forKey: "tc_ios_ai_conv_id")
        }
    }

    func restoreAiChatHistoryIfNeeded() {
        guard chatItems.filter({ !$0.isWelcome }).isEmpty else { return }
        if let savedConv = UserDefaults.standard.string(forKey: "tc_ios_ai_conv_id"), !savedConv.isEmpty {
            aiConversationId = savedConv
        }
        if let data = UserDefaults.standard.data(forKey: "tc_ios_ai_messages"),
           let arr = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] {
            for item in arr {
                let isUser = item["isUser"] as? Bool ?? false
                let text = item["text"] as? String ?? ""
                if !text.isEmpty {
                    chatItems.append(ChatItem(isUser: isUser, text: text))
                }
            }
        }
    }

    // MARK: - 3. WeChat-Style Native Mobile AI Chat Assistant
    func sendCurrentAiPrompt() {
        let q = aiInput.trimmingCharacters(in: .whitespacesAndNewlines)
        let pendingImage = selectedImageData
        guard (!q.isEmpty || pendingImage != nil), !aiSending else { return }
        triggerHaptic()
        aiSending = true
        let displayBubble: String = {
            if pendingImage != nil && !q.isEmpty {
                return "\(q)\n[\(L10n("ai.image.attached"))]"
            } else if pendingImage != nil {
                return "[\(L10n("ai.image.sent.for.analysis"))]"
            } else {
                return q
            }
        }()
        withAnimation(.spring(response: 0.3, dampingFraction: 0.8)) {
            isAiInputFocused = false
            dismissKeyboard()
            showAiToolsTray = false
            chatItems.append(ChatItem(isUser: true, text: displayBubble))
            persistAiChatHistory()
            aiPhotoPickSeq += 1
            aiInput = ""
            selectedImageData = nil
            selectedImageMeta = nil
            #if canImport(UIKit)
            selectedImagePreview = nil
            #endif
            selectedPhotoItem = nil
        }
        aiSendSeq += 1
        let mySeq = aiSendSeq
        aiSendTask?.cancel()
        aiSendTask = Task {
            defer {
                if mySeq == aiSendSeq {
                    aiSending = false
                    aiSendTask = nil
                }
            }
            do {
                var uploadedFileId: String? = nil
                if let imgData = pendingImage {
                    uploadedFileId = try await LiveIOSClient.uploadExamPhoto(
                        session: session,
                        imageData: imgData,
                        filename: "chat_\(Int(Date().timeIntervalSince1970)).jpg"
                    )
                    guard !Task.isCancelled, mySeq == aiSendSeq else { return }
                }
                let draft = ChatItem(isUser: false, text: "…")
                let draftId = draft.id
                withAnimation(.spring(response: 0.25, dampingFraction: 0.85)) {
                    chatItems.append(draft)
                }
                do {
                    let (cid, reply, repetitionHalted) = try await LiveIOSClient.streamAiChat(
                        session: session,
                        conversationId: aiConversationId,
                        prompt: q,
                        imageFileId: uploadedFileId,
                        classId: activeClass?.id,
                        studentId: selectedAiStudentId,
                        skillName: selectedAiSkill,
                        onConversationCreated: { createdCid in
                            Task { @MainActor in
                                guard mySeq == aiSendSeq else { return }
                                aiConversationId = createdCid
                                persistAiChatHistory()
                            }
                        }
                    ) { partial in
                        guard !Task.isCancelled, mySeq == aiSendSeq else { return }
                        if let idx = chatItems.firstIndex(where: { $0.id == draftId }) {
                            chatItems[idx].text = partial
                        }
                    }
                    guard !Task.isCancelled, mySeq == aiSendSeq else { return }
                    aiConversationId = cid
                    if let idx = chatItems.firstIndex(where: { $0.id == draftId }) {
                        chatItems[idx].text = reply
                        chatItems[idx].repetitionHalted = repetitionHalted
                    }
                    if repetitionHalted {
                        toastBanner = L10n("ai.repetition.halted.warning")
                    }
                    persistAiChatHistory()
                } catch is CancellationError {
                    guard mySeq == aiSendSeq else { return }
                    chatItems.removeAll { $0.id == draftId && $0.text == "…" }
                    persistAiChatHistory()
                    return
                } catch {
                    chatItems.removeAll { $0.id == draftId && $0.text == "…" }
                    throw error
                }
            } catch is CancellationError {
                return
            } catch {
                guard !Task.isCancelled, mySeq == aiSendSeq else { return }
                let errorBubble = TCUserFacingError.message(for: error)
                withAnimation(.spring(response: 0.3, dampingFraction: 0.8)) {
                    chatItems.append(ChatItem(isUser: false, text: errorBubble))
                }
            }
        }
    }

    func toggleIosVoiceInput() {
        guard !isIosTranscribing else { return }
        speechController.toggleRecording(
            onAudioReady: { audioData, filename in
                isIosTranscribing = true
                aiTranscribeTask?.cancel()
                aiTranscribeTask = Task {
                    defer {
                        isIosTranscribing = false
                        aiTranscribeTask = nil
                    }
                    do {
                        let raw = try await LiveIOSClient.transcribeAudio(
                            session: session,
                            audioData: audioData,
                            filename: filename
                        )
                        guard !Task.isCancelled else { return }
                        let cleaned = raw.trimmingCharacters(in: .whitespacesAndNewlines)
                        if !cleaned.isEmpty {
                            aiInput = aiInput.isEmpty ? cleaned : "\(aiInput) \(cleaned)"
                            withAnimation(.easeInOut(duration: 0.18)) {
                                aiVoiceInputMode = false
                            }
                        } else {
                            speechController.statusNote = L10n("ai.voice.no_speech")
                        }
                    } catch is CancellationError {
                        return
                    } catch {
                        guard !Task.isCancelled else { return }
                        speechController.statusNote = TCUserFacingError.message(for: error)
                    }
                }
            }
        )
    }

    func resetAiChatSession() {
        aiHistoryLoadTask?.cancel()
        aiHistoryLoadTask = nil
        aiConvLoadSeq += 1
        aiPhotoPickSeq += 1
        aiConversationId = nil
        selectedImageData = nil
        selectedImageMeta = nil
        #if canImport(UIKit)
        selectedImagePreview = nil
        #endif
        selectedPhotoItem = nil
        UserDefaults.standard.removeObject(forKey: "tc_ios_ai_conv_id")
        UserDefaults.standard.removeObject(forKey: "tc_ios_ai_messages")
        chatItems = [ChatItem(isUser: false, text: "", isWelcome: true)]
    }

    private func loadCloudConversation(_ conv: LiveIOSClient.AiConversationSummaryDTO) {
        aiHistoryLoadTask?.cancel()
        aiConvLoadSeq += 1
        let reqSeq = aiConvLoadSeq
        aiHistoryLoadTask = Task {
            defer { aiHistoryLoadTask = nil }
            if let msgs = try? await LiveIOSClient.listAiConversationMessages(session: session, conversationId: conv.id) {
                guard !Task.isCancelled, reqSeq == aiConvLoadSeq else { return }
                aiConversationId = conv.id
                if !conv.skillName.isEmpty {
                    selectedAiSkill = conv.skillName
                }
                var rebuilt = [ChatItem(isUser: false, text: "", isWelcome: true)]
                for m in msgs {
                    rebuilt.append(ChatItem(isUser: m.isUser, text: m.text))
                }
                chatItems = rebuilt
                persistAiChatHistory()
            }
        }
    }

    var aiAssistantView: some View {
        let clsName = activeClass?.name ?? L10n("ai.current.class")
        let preferredKey: String = {
            switch selectedAiSkill {
            case "grade-analysis": return "exam"
            case "semester-comments": return "comment"
            case "parent-message": return "notice"
            default: return "lesson"
            }
        }()
        let baseKeys = ["lesson", "exam", "comment", "notice", "homeroom"]
        let starterKeys = [preferredKey] + baseKeys.filter { $0 != preferredKey }
        let richStarters: [(shortTitle: String, preview: String, fullPrompt: String)] = starterKeys.map { k in
            (
                L10n("ai.starter.\(k).title"),
                L10n("ai.starter.\(k).preview"),
                L10n("ai.starter.\(k).prompt", clsName)
            )
        }

        return VStack(spacing: 0) {
            aiHistoryTopBar
            GeometryReader { proxy in
                ScrollViewReader { scrollProxy in
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 14) {
                    if chatItems.count <= 1 {
                        VStack(alignment: .leading, spacing: 12) {
                            HStack(spacing: 10) {
                                Circle()
                                    .fill(cobaltInk.opacity(0.12))
                                    .frame(width: 34, height: 34)
                                    .overlay(
                                        Image(systemName: "sparkles")
                                            .font(.subheadline.weight(.semibold))
                                            .foregroundStyle(cobaltInk)
                                    )
                                Text(L10n("ai.hello.i.am.your"))
                                    .font(.headline)
                                    .foregroundStyle(.primary)
                            }
                            Text(L10n("ai.i.can.help.with"))
                                .font(.footnote)
                                .foregroundStyle(.secondary)

                            VStack(spacing: 8) {
                                ForEach(Array(richStarters.enumerated()), id: \.offset) { idx, item in
                                    let isFeatured = idx == 0
                                    Button {
                                        aiVoiceInputMode = false
                                        showAiToolsTray = false
                                        aiInput = item.fullPrompt
                                    } label: {
                                        HStack(spacing: 10) {
                                            Text(item.preview)
                                                .font(.subheadline.weight(isFeatured ? .medium : .regular))
                                                .foregroundStyle(.primary)
                                                .multilineTextAlignment(.leading)
                                                .frame(maxWidth: .infinity, alignment: .leading)
                                            Image(systemName: "chevron.right")
                                                .font(.caption.weight(.semibold))
                                                .foregroundStyle(cobaltInk)
                                        }
                                        .padding(.horizontal, 12)
                                        .padding(.vertical, 10)
                                        .background(
                                            isFeatured ? cobaltInk.opacity(0.08) : Color(.tertiarySystemGroupedBackground),
                                            in: RoundedRectangle(cornerRadius: 12, style: .continuous)
                                        )
                                        .overlay(
                                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                                .stroke(isFeatured ? cobaltInk.opacity(0.45) : Color.clear, lineWidth: 1)
                                        )
                                    }
                                    .buttonStyle(TactileScaleButtonStyle())
                                }
                            }
                        }
                        .padding(16)
                        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 18, style: .continuous))
                    } else {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(Array(richStarters.enumerated()), id: \.offset) { _, item in
                                    Button {
                                        aiVoiceInputMode = false
                                        showAiToolsTray = false
                                        aiInput = item.fullPrompt
                                    } label: {
                                        Text(item.shortTitle)
                                            .font(.caption.weight(.medium))
                                            .padding(.horizontal, 12)
                                            .padding(.vertical, 7)
                                            .background(cobaltInk.opacity(0.12), in: Capsule())
                                            .foregroundStyle(cobaltInk)
                                    }
                                    .buttonStyle(TactileScaleButtonStyle())
                                }
                            }
                        }
                    }

                        ForEach(chatItems.filter { !($0.isWelcome && chatItems.count <= 1) }) { msg in
                            aiMessageRow(msg)
                        }
                        Color.clear
                            .frame(height: 1)
                            .id("ai_chat_bottom")
                        }
                        .padding()
                        .frame(maxWidth: 820)
                        .frame(maxWidth: .infinity, minHeight: proxy.size.height, alignment: .top)
                        .background(Color(.systemGroupedBackground))
                        .contentShape(Rectangle())
                        .onTapGesture {
                            isAiInputFocused = false
                            dismissKeyboard()
                            if showAiToolsTray {
                                withAnimation(.easeInOut(duration: 0.2)) { showAiToolsTray = false }
                            }
                        }
                    }
                    .scrollDismissesKeyboard(.interactively)
                    .background(Color(.systemGroupedBackground))
                    .onChange(of: chatItems.count) { _, _ in
                        withAnimation(.easeOut(duration: 0.2)) {
                            scrollProxy.scrollTo("ai_chat_bottom", anchor: .bottom)
                        }
                    }
                    .onChange(of: chatItems.last?.text ?? "") { _, _ in
                        scrollProxy.scrollTo("ai_chat_bottom", anchor: .bottom)
                    }
                }
            }

            // Attachment preview strip above composer (cached thumbnail + < 2MB compression stats)
            #if canImport(UIKit)
            if let uiImg = selectedImagePreview, let meta = selectedImageMeta {
                TCCompressedImagePreviewBar(
                    preview: uiImg,
                    result: meta,
                    title: L10n("ai.exam.photo.attached")
                ) {
                    aiPhotoPickSeq += 1
                    selectedImageData = nil
                    selectedImageMeta = nil
                    selectedImagePreview = nil
                    selectedPhotoItem = nil
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(Color(.systemGroupedBackground))
                .overlay(Divider(), alignment: .top)
            }
            #endif

            // Live Voice Recording / Transcribing Status Bar (with 60s limit + live transcript preview, aligned with Android)
            if speechController.isRecording || isIosTranscribing {
                let mm = String(format: "%02d", speechController.recordingSeconds / 60)
                let ss = String(format: "%02d", speechController.recordingSeconds % 60)
                VStack(alignment: .leading, spacing: 6) {
                    HStack(spacing: 10) {
                        Circle()
                            .fill(speechController.isRecording ? Color.red : cobaltInk)
                            .frame(width: 9, height: 9)
                        Text(
                            speechController.isRecording
                                ? L10n("ai.voice.recording_limit", mm, ss)
                                : L10n("ai.voice.transcribing")
                        )
                        .font(.caption.weight(.semibold).monospacedDigit())
                        .foregroundStyle(speechController.isRecording ? Color.red : cobaltInk)
                        Spacer()
                        if speechController.isRecording {
                            Button(L10n("ai.voice.cancel")) {
                                speechController.cancelRecording()
                            }
                            .font(.caption.weight(.medium))
                            .foregroundStyle(.secondary)
                            Button(L10n("ai.voice.finish")) {
                                speechController.stopRecording()
                            }
                            .font(.caption.weight(.semibold))
                            .padding(.horizontal, 10)
                            .padding(.vertical, 5)
                            .background(cobaltInk, in: Capsule())
                            .foregroundStyle(.white)
                        } else {
                            ProgressView()
                                .controlSize(.small)
                        }
                    }
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 9)
                .background(
                    (speechController.isRecording ? Color.red.opacity(0.09) : cobaltInk.opacity(0.09)),
                    in: RoundedRectangle(cornerRadius: 12, style: .continuous)
                )
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
            } else if let note = speechController.statusNote, !note.isEmpty {
                HStack(spacing: 6) {
                    Image(systemName: "info.circle.fill")
                        .font(.caption)
                        .foregroundStyle(TCAdaptiveColors.amberText)
                    Text(note)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                    Spacer()
                    if speechController.micPermissionDenied {
                        Button(L10n("common.open.settings")) {
                            TCKeyboardDismiss.openSystemSettings()
                        }
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(cobaltInk)
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 6)
                .background(Color(.secondarySystemGroupedBackground))
            }

            // WeChat-Style Clean Bottom Composer: [Voice/Keyboard] [Full-Width Multi-Line Input] [+ or Send]
            VStack(spacing: 0) {
                Divider()
                HStack(alignment: .bottom, spacing: 8) {
                    // Left: Voice / Keyboard mode toggle
                    Button {
                        if speechController.isRecording {
                            speechController.cancelRecording()
                        }
                        withAnimation(.easeInOut(duration: 0.18)) {
                            showAiToolsTray = false
                            aiVoiceInputMode.toggle()
                            if aiVoiceInputMode {
                                isAiInputFocused = false
                                dismissKeyboard()
                            }
                        }
                    } label: {
                        Image(systemName: aiVoiceInputMode ? "keyboard" : "mic.fill")
                            .font(.system(size: 20))
                            .foregroundStyle(speechController.isRecording ? Color.red : Color.secondary)
                            .frame(minWidth: 44, minHeight: 44)
                            .contentShape(Rectangle())
                    }
                    .accessibilityLabel(aiVoiceInputMode ? L10n("ai.switch.to.keyboard") : L10n("ai.switch.to.voice"))

                    // Center: Spacious multi-line input OR full-width voice button
                    if aiVoiceInputMode {
                        Button {
                            toggleIosVoiceInput()
                        } label: {
                            Text(speechController.isRecording ? L10n("ai.recording.tap.to.finish") : L10n("ai.tap.to.speak"))
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(speechController.isRecording ? Color.red : Color.primary)
                                .frame(maxWidth: .infinity, minHeight: 44)
                                .padding(.horizontal, 10)
                                .background(
                                    speechController.isRecording ? Color.red.opacity(0.12) : Color(.tertiarySystemFill),
                                    in: RoundedRectangle(cornerRadius: 12, style: .continuous)
                                )
                        }
                    } else {
                        TextField(L10n("ai.message.ai.copilot"), text: $aiInput, axis: .vertical)
                            .focused($isAiInputFocused)
                            .lineLimit(1...5)
                            .padding(.horizontal, 12)
                            .padding(.vertical, 9)
                            .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                            .toolbar {
                                ToolbarItemGroup(placement: .keyboard) {
                                    Spacer()
                                    Button {
                                        isAiInputFocused = false
                                        dismissKeyboard()
                                    } label: {
                                        Label(L10n("ai.done"), systemImage: "keyboard.chevron.compact.down")
                                            .font(.subheadline.weight(.semibold))
                                    }
                                }
                            }
                            .onChange(of: aiInput) { _, newVal in
                                if !newVal.isEmpty && showAiToolsTray {
                                    showAiToolsTray = false
                                }
                            }
                    }

                    // Right: Stop button while streaming, Send pill when text or image present, else "+" expandable tool tray toggle
                    if aiSending {
                        Button {
                            triggerHaptic()
                            chatItems.removeAll { !$0.isUser && $0.text == "…" }
                            persistAiChatHistory()
                            aiSendSeq += 1
                            aiSendTask?.cancel()
                            aiSendTask = nil
                            aiSending = false
                        } label: {
                            HStack(spacing: 4) {
                                Image(systemName: "stop.circle.fill")
                                    .font(.subheadline)
                                Text(L10n("ai.stop"))
                                    .font(.subheadline.weight(.semibold))
                            }
                            .foregroundStyle(.white)
                            .padding(.horizontal, 12)
                            .frame(minHeight: 44)
                            .background(Color.red, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        }
                        .accessibilityLabel(L10n("ai.stop"))
                    } else if !aiInput.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || selectedImageData != nil {
                        Button {
                            sendCurrentAiPrompt()
                        } label: {
                            Text(L10n("ai.send"))
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(.white)
                                .padding(.horizontal, 14)
                                .frame(minHeight: 44)
                                .background(cobaltFill, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                        }
                    } else {
                        Button {
                            withAnimation(.easeInOut(duration: 0.2)) {
                                aiVoiceInputMode = false
                                isAiInputFocused = false
                                dismissKeyboard()
                                showAiToolsTray.toggle()
                            }
                        } label: {
                            Image(systemName: showAiToolsTray ? "xmark.circle.fill" : "plus.circle")
                                .font(.system(size: 24))
                                .foregroundStyle(showAiToolsTray ? cobaltInk : Color.secondary)
                                .frame(minWidth: 44, minHeight: 44)
                                .contentShape(Rectangle())
                        }
                        .accessibilityLabel(L10n("ai.more.tools"))
                    }
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 8)
                .background(.bar)

                // WeChat-Style Expandable 4-Tile Tool Drawer
                if showAiToolsTray {
                    let photosToolLabel = L10n("dash.photos")
                    Divider()
                    HStack(spacing: 0) {
                        #if canImport(UIKit)
                        Button {
                            showAiToolsTray = false
                            requestCameraAccessAndPresent()
                        } label: {
                            AiToolTileView(icon: "camera.fill", label: L10n("ai.camera"))
                        }
                        .frame(maxWidth: .infinity)
                        #endif

                        PhotosPicker(selection: $selectedPhotoItem, matching: .images) {
                            AiToolTileView(icon: "photo.on.rectangle.angled", label: photosToolLabel)
                        }
                        .frame(maxWidth: .infinity)

                        Button {
                            guard !aiSending else { return }
                            showAiToolsTray = false
                            resetAiChatSession()
                        } label: {
                            AiToolTileView(icon: "arrow.counterclockwise", label: L10n("ai.new.chat"))
                        }
                        .frame(maxWidth: .infinity)
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 16)
                    .background(Color(.systemBackground))
                    .transition(.move(edge: .bottom).combined(with: .opacity))
                }
            }
        }
        .navigationTitle(L10n("tab.ai"))
        .onAppear { restoreAiChatHistoryIfNeeded() }
        .task(id: session.workspaceId) {
            if let fetched = try? await LiveIOSClient.listAiSkills(session: session), !fetched.isEmpty {
                guard !Task.isCancelled else { return }
                aiSkills = fetched
            }
        }
        .toolbar {
            if isAiInputFocused {
                ToolbarItem(placement: .topBarTrailing) {
                    Button {
                        isAiInputFocused = false
                        dismissKeyboard()
                    } label: {
                        Label(L10n("ai.done"), systemImage: "keyboard.chevron.compact.down")
                            .labelStyle(.titleAndIcon)
                            .font(.subheadline.weight(.semibold))
                    }
                }
            }
        }
        .onChange(of: speechController.micPermissionDenied) { _, denied in
            if denied {
                showMicPermissionDeniedAlert = true
            }
        }
        .alert(L10n("hw.mic.permission_denied.title"), isPresented: $showMicPermissionDeniedAlert) {
            Button(L10n("common.open.settings")) {
                TCKeyboardDismiss.openSystemSettings()
            }
            Button(L10n("action.cancel"), role: .cancel) {}
        } message: {
            Text(L10n("hw.mic.permission_denied"))
        }
        .sheet(isPresented: $showAiHistorySheet) {
            AiConversationHistorySheet(session: session, activeConversationId: aiConversationId) { conv in
                loadCloudConversation(conv)
            }
        }
        .sheet(isPresented: $showAiStudentPickerSheet) {
            IOSSearchableStudentPickerSheet(
                title: L10n("ai.student.context.pick"),
                students: activeStudents.map { StudentPickerOption(id: $0.id, name: $0.name, studentNo: $0.studentNo) },
                selectedStudentId: selectedAiStudentId,
                allowClear: true
            ) { picked in
                selectedAiStudentId = picked?.id
            }
        }
        .sheet(item: $pendingNoteMessage) { msg in
            IOSSearchableStudentPickerSheet(
                title: L10n("ai.apply.student.note"),
                students: activeStudents.map { StudentPickerOption(id: $0.id, name: $0.name, studentNo: $0.studentNo) },
                selectedStudentId: selectedAiStudentId
            ) { picked in
                if let picked {
                    selectedAiStudentId = picked.id
                    applyAssistantNote(message: msg, studentId: picked.id, studentName: picked.name)
                }
            }
        }
    }
    #if canImport(UIKit)
    func requestCameraAccessAndPresent() {
        guard UIImagePickerController.isSourceTypeAvailable(.camera) else {
            showCameraSheet = true
            return
        }
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            showCameraSheet = true
        case .notDetermined:
            Task { @MainActor in
                let granted = await AVCaptureDevice.requestAccess(for: .video)
                if granted {
                    showCameraSheet = true
                } else {
                    showCameraPermissionDeniedAlert = true
                }
            }
        default:
            showCameraPermissionDeniedAlert = true
        }
    }
    #endif
}
#endif

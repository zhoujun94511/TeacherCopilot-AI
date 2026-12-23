#if canImport(SwiftUI)
import SwiftUI

/// Renders assistant Markdown replies cleanly while preserving newlines, headings, and inline styling.
struct AIMarkdownTextView: View {
    let text: String

    var body: some View {
        let lines = text.components(separatedBy: .newlines)
        VStack(alignment: .leading, spacing: 4) {
            ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                lineView(line)
            }
        }
        .textSelection(.enabled)
    }

    @ViewBuilder
    private func lineView(_ rawLine: String) -> some View {
        let trimmed = rawLine.trimmingCharacters(in: .whitespaces)
        if trimmed.isEmpty {
            Spacer().frame(height: 4)
        } else if trimmed.hasPrefix("### ") {
            inlineMarkdownText(String(trimmed.dropFirst(4)))
                .font(.subheadline.weight(.bold))
                .padding(.top, 3)
        } else if trimmed.hasPrefix("## ") {
            inlineMarkdownText(String(trimmed.dropFirst(3)))
                .font(.headline.weight(.bold))
                .padding(.top, 4)
        } else if trimmed.hasPrefix("# ") {
            inlineMarkdownText(String(trimmed.dropFirst(2)))
                .font(.title3.weight(.bold))
                .padding(.top, 5)
        } else if trimmed.hasPrefix("- ") || trimmed.hasPrefix("* ") {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text("•")
                    .font(.body.weight(.semibold))
                inlineMarkdownText(String(trimmed.dropFirst(2)))
                    .font(.body)
            }
        } else {
            inlineMarkdownText(rawLine)
                .font(.body)
        }
    }

    private func inlineMarkdownText(_ source: String) -> Text {
        if let attr = try? AttributedString(
            markdown: source,
            options: AttributedString.MarkdownParsingOptions(
                interpretedSyntax: .inlineOnlyPreservingWhitespace
            )
        ) {
            return Text(attr)
        }
        return Text(source)
    }
}

struct AiToolTileView: View {
    let icon: String
    let label: String

    var body: some View {
        VStack(spacing: 8) {
            Image(systemName: icon)
                .font(.system(size: 22))
                .foregroundStyle(.primary)
                .frame(width: 56, height: 56)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .stroke(Color(.separator).opacity(0.35), lineWidth: 1)
                )
            Text(label)
                .font(.caption)
                .foregroundStyle(.secondary)
                .lineLimit(1)
        }
    }
}

extension MainAdaptiveView {
    var fallbackAiSkills: [LiveIOSClient.AiSkillDTO] {
        [
            LiveIOSClient.AiSkillDTO(id: "lesson-planning", name: L10n("ai.skill.lesson"), description: "", category: "teaching"),
            LiveIOSClient.AiSkillDTO(id: "grade-analysis", name: L10n("ai.skill.grade"), description: "", category: "academic"),
            LiveIOSClient.AiSkillDTO(id: "semester-comments", name: L10n("ai.skill.comment"), description: "", category: "student"),
            LiveIOSClient.AiSkillDTO(id: "parent-message", name: L10n("ai.skill.parent"), description: "", category: "communication"),
        ]
    }

    var effectiveAiSkills: [LiveIOSClient.AiSkillDTO] {
        aiSkills.isEmpty ? fallbackAiSkills : aiSkills
    }

    var selectedAiStudent: LocalStudentEntity? {
        guard let sid = selectedAiStudentId, !sid.isEmpty else { return nil }
        return activeStudents.first(where: { $0.id == sid })
    }

    func applyAssistantNote(message: ChatItem, studentId: String, studentName: String) {
        guard let cid = aiConversationId, !cid.isEmpty, let clsId = activeClass?.id else { return }
        guard !savingNoteMsgIds.contains(message.id) else { return }
        savingNoteMsgIds.insert(message.id)
        Task {
            defer { savingNoteMsgIds.remove(message.id) }
            do {
                try await LiveIOSClient.applyAiStudentNote(
                    session: session,
                    conversationId: cid,
                    classId: clsId,
                    studentId: studentId,
                    content: message.text
                )
                toastBanner = L10n("ai.student.note.saved", studentName)
                triggerHaptic()
            } catch {
                toastBanner = TCUserFacingError.message(for: error)
            }
        }
    }

    var aiHistoryTopBar: some View {
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                Button {
                    showAiHistorySheet = true
                } label: {
                    Label(L10n("ai.history.btn"), systemImage: "clock.arrow.circlepath")
                        .font(.subheadline.weight(.medium))
                }
                .buttonStyle(.plain)
                .foregroundStyle(cobaltInk)
                .disabled(aiSending)

                Spacer()

                Button {
                    resetAiChatSession()
                } label: {
                    Label(L10n("ai.new.chat.btn"), systemImage: "square.and.pencil")
                        .font(.subheadline.weight(.medium))
                }
                .buttonStyle(.plain)
                .foregroundStyle(cobaltInk)
                .disabled(aiSending)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 9)
            .background(Color(.secondarySystemGroupedBackground))

            // Active class badge + optional Student Context Picker
            HStack(spacing: 8) {
                if let cls = activeClass {
                    Label(L10n("ai.class.badge", cls.name), systemImage: "building.2")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 4)
                        .background(Color(.tertiarySystemFill), in: Capsule())
                }
                if !activeStudents.isEmpty {
                    Button {
                        showAiStudentPickerSheet = true
                    } label: {
                        HStack(spacing: 4) {
                            Image(systemName: selectedAiStudent != nil ? "person.crop.circle.fill" : "person.crop.circle.badge.plus")
                                .font(.caption)
                            Text(
                                selectedAiStudent.map { L10n("ai.student.context.label", $0.name) }
                                    ?? L10n("ai.student.context.pick")
                            )
                            .font(.caption.weight(.medium))
                            .lineLimit(1)
                        }
                        .padding(.horizontal, 9)
                        .padding(.vertical, 4)
                        .background(
                            selectedAiStudent != nil ? cobaltInk.opacity(0.14) : Color(.tertiarySystemFill),
                            in: Capsule()
                        )
                        .foregroundStyle(selectedAiStudent != nil ? cobaltInk : .primary)
                    }
                    .buttonStyle(.plain)
                    .disabled(aiSending)

                    if selectedAiStudent != nil {
                        Button {
                            selectedAiStudentId = nil
                        } label: {
                            Image(systemName: "xmark.circle.fill")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel(L10n("ai.clear.selection"))
                    }
                }
                Spacer()
            }
            .padding(.horizontal, 14)
            .padding(.bottom, 6)
            .background(Color(.secondarySystemGroupedBackground))

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(effectiveAiSkills) { skill in
                        Button {
                            withAnimation(.easeInOut(duration: 0.18)) {
                                selectedAiSkill = skill.id
                            }
                            triggerHaptic()
                            if chatItems.count > 1 {
                                toastBanner = skill.name
                            }
                        } label: {
                            Text(skill.name)
                                .font(.caption.weight(selectedAiSkill == skill.id ? .semibold : .regular))
                                .padding(.horizontal, 11)
                                .padding(.vertical, 5)
                                .background(
                                    selectedAiSkill == skill.id ? cobaltFill : Color(.tertiarySystemFill),
                                    in: Capsule()
                                )
                                .foregroundStyle(selectedAiSkill == skill.id ? .white : .primary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(selectedAiSkill == skill.id ? .isSelected : [])
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 7)
            }
            .background(Color(.secondarySystemGroupedBackground))
            Divider()
        }
    }

    @ViewBuilder
    func aiMessageRow(_ msg: ChatItem) -> some View {
        HStack(alignment: .top, spacing: 8) {
            if msg.isUser {
                Spacer(minLength: 48)
            } else {
                Image(systemName: "sparkles")
                    .font(.system(size: 15, weight: .semibold))
                    .foregroundStyle(cobaltInk)
                    .frame(width: 32, height: 32)
                    .background(cobaltInk.opacity(0.12), in: Circle())
            }
            VStack(alignment: .leading, spacing: 8) {
                if msg.isUser || msg.isWelcome {
                    Text(msg.isWelcome ? L10n("ai.hi.need.help.with") : msg.text)
                        .font(.body)
                        .foregroundStyle(msg.isUser ? .white : .primary)
                        .textSelection(.enabled)
                } else {
                    AIMarkdownTextView(text: msg.text)
                        .foregroundStyle(.primary)
                }
                if !msg.isUser && msg.repetitionHalted {
                    HStack(spacing: 6) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .font(.caption)
                        Text(L10n("ai.repetition.halted.warning"))
                            .font(.caption)
                    }
                    .foregroundStyle(.orange)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 5)
                    .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                }
                if !msg.isUser && !msg.isWelcome && msg.text != "…" && !msg.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    Divider()
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 12) {
                            Button {
                                #if canImport(UIKit)
                                UIPasteboard.general.string = msg.text
                                #endif
                                toastBanner = L10n("ai.copied.toast")
                                triggerHaptic()
                            } label: {
                                Label(L10n("ai.copy.btn"), systemImage: "doc.on.doc")
                                    .font(.caption.weight(.medium))
                                    .foregroundStyle(.secondary)
                            }
                            .buttonStyle(.plain)

                            if let cid = aiConversationId, !cid.isEmpty, let clsId = activeClass?.id {
                                let isSavingHw = savingHomeworkMsgIds.contains(msg.id)
                                Button {
                                    guard !savingHomeworkMsgIds.contains(msg.id) else { return }
                                    savingHomeworkMsgIds.insert(msg.id)
                                    Task {
                                        defer { savingHomeworkMsgIds.remove(msg.id) }
                                        do {
                                            try await LiveIOSClient.applyAiHomework(session: session, conversationId: cid, classId: clsId, content: msg.text)
                                            toastBanner = L10n("ai.saved.homework")
                                            triggerHaptic()
                                        } catch {
                                            toastBanner = TCUserFacingError.message(for: error)
                                        }
                                    }
                                } label: {
                                    Label(L10n("ai.save.homework"), systemImage: "checklist")
                                        .font(.caption.weight(.medium))
                                        .foregroundStyle(isSavingHw ? Color.secondary : Color.green)
                                }
                                .buttonStyle(.plain)
                                .disabled(isSavingHw)

                                if !activeStudents.isEmpty {
                                    let isSavingNote = savingNoteMsgIds.contains(msg.id)
                                    Button {
                                        if let stu = selectedAiStudent {
                                            applyAssistantNote(message: msg, studentId: stu.id, studentName: stu.name)
                                        } else {
                                            pendingNoteMessage = msg
                                        }
                                    } label: {
                                        Label(L10n("ai.apply.student.note"), systemImage: "person.text.rectangle")
                                            .font(.caption.weight(.medium))
                                            .foregroundStyle(isSavingNote ? Color.secondary : Color.purple)
                                    }
                                    .buttonStyle(.plain)
                                    .disabled(isSavingNote)
                                }
                            }
                            ShareLink(item: msg.text) {
                                Label(L10n("ai.export.share"), systemImage: "square.and.arrow.up")
                                    .font(.caption.weight(.medium))
                                    .foregroundStyle(cobaltInk)
                            }
                        }
                    }
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 11)
            .background(
                msg.isUser ? cobaltFill : Color(.secondarySystemGroupedBackground),
                in: RoundedRectangle(cornerRadius: 16, style: .continuous)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .stroke(msg.isUser ? Color.clear : Color(.separator).opacity(0.35), lineWidth: 1)
            )
            if !msg.isUser { Spacer(minLength: 48) }
        }
    }
}
#endif

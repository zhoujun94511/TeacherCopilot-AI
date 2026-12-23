#if canImport(SwiftUI)
import SwiftUI

struct NotificationsDetailView: View {
    let session: LiveSessionInfo
    let onToast: (String) -> Void
    var onNavigateCategory: ((String) -> Void)? = nil
    var onUnreadCountChanged: ((Int) -> Void)? = nil

    @State private var items: [LiveIOSClient.NotificationDTO] = []
    @State private var loading = true
    @State private var loadError: String? = nil
    @State private var markingAllRead = false
    @State private var markingReadIds: Set<String> = []

    var body: some View {
        Group {
            if loading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let err = loadError {
                TCErrorRetryCardView(message: err) {
                    Task { await reload() }
                }
            } else if items.isEmpty {
                ContentUnavailableView(
                    L10n("notice.empty"),
                    systemImage: "bell.slash"
                )
            } else {
                List(items) { n in
                    Button {
                        markOneRead(n)
                        onNavigateCategory?(n.category)
                    } label: {
                        HStack(alignment: .top, spacing: 10) {
                            Circle()
                                .fill(n.isRead ? Color.clear : Color.accentColor)
                                .frame(width: 8, height: 8)
                                .padding(.top, 6)
                            VStack(alignment: .leading, spacing: 4) {
                                HStack {
                                    Text(n.title)
                                        .font(.subheadline.weight(n.isRead ? .regular : .semibold))
                                        .foregroundStyle(.primary)
                                        .lineLimit(1)
                                    Spacer()
                                    Text(String(n.createdAt.prefix(16)).replacingOccurrences(of: "T", with: " "))
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                                if !n.body.isEmpty {
                                    Text(n.body)
                                        .font(.footnote)
                                        .foregroundStyle(.secondary)
                                }
                            }
                        }
                        .padding(.vertical, 2)
                    }
                    .buttonStyle(.plain)
                }
                .listStyle(.insetGrouped)
            }
        }
        .navigationTitle(L10n("notice.center.title"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if items.contains(where: { !$0.isRead }) {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(L10n("notice.mark.all.read")) {
                        guard !markingAllRead else { return }
                        markingAllRead = true
                        let snapshot = items
                        items = items.map {
                            LiveIOSClient.NotificationDTO(
                                id: $0.id, category: $0.category, title: $0.title,
                                body: $0.body, isRead: true, createdAt: $0.createdAt
                            )
                        }
                        onUnreadCountChanged?(0)
                        Task {
                            defer { markingAllRead = false }
                            do {
                                try await LiveIOSClient.markAllNotificationsRead(session: session)
                                onToast(L10n("notice.all.read.done"))
                            } catch is CancellationError {
                                return
                            } catch {
                                items = snapshot
                                onUnreadCountChanged?(items.filter { !$0.isRead }.count)
                                onToast(TCUserFacingError.message(for: error))
                            }
                        }
                    }
                    .font(.subheadline)
                    .disabled(markingAllRead)
                }
            }
        }
        .task {
            await reload()
        }
        .refreshable {
            await reload()
        }
    }

    private func reload() async {
        loading = true
        loadError = nil
        do {
            let fetched = try await LiveIOSClient.listNotifications(session: session)
            guard !Task.isCancelled else { return }
            items = fetched
            onUnreadCountChanged?(fetched.filter { !$0.isRead }.count)
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled else { return }
            loadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled else { return }
        loading = false
    }

    private func markOneRead(_ n: LiveIOSClient.NotificationDTO) {
        guard !n.isRead, !markingReadIds.contains(n.id) else { return }
        markingReadIds.insert(n.id)
        items = items.map {
            $0.id == n.id
                ? LiveIOSClient.NotificationDTO(id: $0.id, category: $0.category, title: $0.title, body: $0.body, isRead: true, createdAt: $0.createdAt)
                : $0
        }
        onUnreadCountChanged?(items.filter { !$0.isRead }.count)
        Task {
            defer { markingReadIds.remove(n.id) }
            do {
                try await LiveIOSClient.markNotificationRead(session: session, id: n.id)
            } catch is CancellationError {
                return
            } catch {
                items = items.map {
                    $0.id == n.id
                        ? LiveIOSClient.NotificationDTO(id: $0.id, category: $0.category, title: $0.title, body: $0.body, isRead: false, createdAt: $0.createdAt)
                        : $0
                }
                onUnreadCountChanged?(items.filter { !$0.isRead }.count)
                onToast(TCUserFacingError.message(for: error))
            }
        }
    }
}

struct SchedulesDetailView: View {
    let session: LiveSessionInfo
    let classId: String?
    let className: String
    var onToast: ((String) -> Void)? = nil

    @State private var remindersOn: Bool = false
    @State private var updatingReminders: Bool = false
    @State private var showNotificationDeniedAlert: Bool = false
    @State private var selectedDay: Int = {
        let wd = Calendar.current.component(.weekday, from: Date())
        return wd == 1 ? 7 : wd - 1
    }()
    @State private var allItems: [LiveIOSClient.ClassScheduleItemDTO] = []
    @State private var loading = true
    @State private var loadError: String? = nil

    private var dayLabels: [(Int, String)] {
        [
            (1, L10n("schedule.day.mon")),
            (2, L10n("schedule.day.tue")),
            (3, L10n("schedule.day.wed")),
            (4, L10n("schedule.day.thu")),
            (5, L10n("schedule.day.fri")),
            (6, L10n("schedule.day.sat")),
            (7, L10n("schedule.day.sun")),
        ]
    }

    private var filtered: [LiveIOSClient.ClassScheduleItemDTO] {
        allItems.filter { $0.weekDay == selectedDay }.sorted { $0.period < $1.period }
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(dayLabels, id: \.0) { dow, label in
                        Button {
                            selectedDay = dow
                        } label: {
                            Text(label)
                                .font(.subheadline.weight(selectedDay == dow ? .semibold : .regular))
                                .padding(.horizontal, 12)
                                .padding(.vertical, 6)
                                .background(
                                    selectedDay == dow ? Color.accentColor : Color(.tertiarySystemFill),
                                    in: Capsule()
                                )
                                .foregroundStyle(selectedDay == dow ? .white : .primary)
                        }
                        .buttonStyle(.plain)
                        .accessibilityAddTraits(selectedDay == dow ? .isSelected : [])
                    }
                }
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
            }
            .background(Color(.secondarySystemGroupedBackground))
            Divider()

            if loading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let err = loadError {
                TCErrorRetryCardView(message: err) {
                    Task { await reloadSchedules() }
                }
            } else if filtered.isEmpty {
                ContentUnavailableView(
                    L10n("schedule.title"),
                    systemImage: "calendar",
                    description: Text(L10n("schedule.empty.day"))
                )
            } else {
                List(filtered) { item in
                    HStack(spacing: 12) {
                        RoundedRectangle(cornerRadius: 2)
                            .fill(Color.accentColor)
                            .frame(width: 3, height: 32)
                        Text(L10n("schedule.period.fmt", item.period))
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(Color.accentColor)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(Color.accentColor.opacity(0.12), in: RoundedRectangle(cornerRadius: 6))
                        VStack(alignment: .leading, spacing: 2) {
                            Text(item.subject)
                                .font(.subheadline.weight(.semibold))
                            let meta = [item.teacherName, item.room].filter { !$0.isEmpty }.joined(separator: " · ")
                            if !meta.isEmpty {
                                Text(meta)
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                        }
                    }
                    .padding(.vertical, 2)
                }
                .listStyle(.insetGrouped)
            }
        }
        .background(Color(.systemGroupedBackground))
        .navigationTitle(L10n("schedule.title"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    guard !updatingReminders, let cid = classId, !cid.isEmpty else { return }
                    updatingReminders = true
                    let wasOn = remindersOn
                    let snapshotItems = allItems
                    Task {
                        defer { updatingReminders = false }
                        if wasOn {
                            await ClassReminderScheduler.cancelForClass(cid)
                            guard classId == cid else { return }
                            remindersOn = false
                            onToast?(L10n("reminder.disabled.toast"))
                        } else {
                            let result = await ClassReminderScheduler.scheduleForWeek(snapshotItems, classId: cid)
                            guard classId == cid else { return }
                            switch result {
                            case .denied:
                                remindersOn = false
                                showNotificationDeniedAlert = true
                            case .empty:
                                remindersOn = false
                                onToast?(L10n("reminder.empty.toast"))
                            case .scheduled(let cnt):
                                remindersOn = true
                                onToast?(L10n("reminder.enabled.toast", cnt))
                            }
                        }
                    }
                } label: {
                    Image(systemName: remindersOn ? "bell.fill" : "bell.slash")
                }
                .disabled(loading || updatingReminders || classId == nil || classId?.isEmpty == true)
                .accessibilityLabel(L10n("reminder.channel.name"))
            }
        }
        .alert(L10n("reminder.denied.title"), isPresented: $showNotificationDeniedAlert) {
            Button(L10n("common.open.settings")) {
                TCKeyboardDismiss.openSystemSettings()
            }
            Button(L10n("action.cancel"), role: .cancel) {}
        } message: {
            Text(L10n("reminder.denied.toast"))
        }
        .task(id: classId) {
            remindersOn = ClassReminderScheduler.isEnabled(classId: classId)
            await reloadSchedules()
        }
    }

    private func reloadSchedules() async {
        loadError = nil
        guard let cid = classId, !cid.isEmpty else {
            allItems = []
            loading = false
            return
        }
        loading = true
        do {
            let fetched = try await LiveIOSClient.listClassSchedules(session: session, classId: cid)
            guard !Task.isCancelled, classId == cid else { return }
            allItems = fetched
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, classId == cid else { return }
            loadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled, classId == cid else { return }
        loading = false
    }
}

struct GradesDetailView: View {
    let session: LiveSessionInfo
    let classId: String?
    let className: String
    let initialExams: [ExamSummaryItem]
    let onSelectStudent: (String) -> Void
    var onOpenWrongQuestions: (() -> Void)? = nil
    var onOpenEvaluations: (() -> Void)? = nil

    @State private var exams: [ExamSummaryItem] = []
    @State private var selectedExamId: String?
    @State private var summary: LiveIOSClient.ExamSummaryDTO?
    @State private var examsLoading = true
    @State private var examsLoadError: String? = nil
    @State private var loading = false
    @State private var summaryLoadError: String? = nil
    @State private var showCreateExamSheet = false
    @State private var newExamTitle = ""
    @State private var newExamSubject = TCSubjectPreference.lastUsed
    @State private var newExamFullScore = "100"
    @State private var newExamDate = Date()
    @State private var creatingExam = false
    @State private var createExamError: String? = nil

    private static let examDateFormatter: DateFormatter = {
        let f = DateFormatter()
        f.calendar = Calendar(identifier: .gregorian)
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    var body: some View {
        VStack(spacing: 0) {
            if examsLoading {
                ProgressView()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let err = examsLoadError, exams.isEmpty {
                TCErrorRetryCardView(message: err) {
                    Task { await reloadExams() }
                }
            } else if exams.isEmpty {
                ContentUnavailableView(
                    L10n("grades.title"),
                    systemImage: "chart.bar",
                    description: Text(L10n("grades.empty"))
                )
            } else {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(exams) { ex in
                            Button {
                                selectedExamId = ex.id
                            } label: {
                                Text(ex.title)
                                    .font(.subheadline.weight(selectedExamId == ex.id ? .semibold : .regular))
                                    .lineLimit(1)
                                    .padding(.horizontal, 12)
                                    .padding(.vertical, 6)
                                    .background(
                                        selectedExamId == ex.id ? Color.accentColor : Color(.tertiarySystemFill),
                                        in: Capsule()
                                    )
                                    .foregroundStyle(selectedExamId == ex.id ? .white : .primary)
                            }
                            .buttonStyle(.plain)
                            .accessibilityAddTraits(selectedExamId == ex.id ? .isSelected : [])
                        }
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                }
                .background(Color(.secondarySystemGroupedBackground))
                Divider()

                if loading {
                    ProgressView()
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if let err = summaryLoadError {
                    TCErrorRetryCardView(message: err) {
                        Task { await reloadSummary() }
                    }
                } else if let s = summary, !s.items.isEmpty {
                    List {
                        Section {
                            HStack {
                                statCell(L10n("grades.avg"), String(format: "%.1f", s.average))
                                statCell(L10n("grades.high"), String(format: "%.1f", s.highest))
                                statCell(L10n("grades.pass.rate"), "\(Int(s.passRate))%")
                                statCell(L10n("grades.exc.rate"), "\(Int(s.excellentRate))%")
                            }
                            .padding(.vertical, 4)
                        }
                        Section {
                            let passThreshold = s.passScore
                                ?? exams.first(where: { $0.id == s.examId })?.passScore
                                ?? (s.fullScore * 0.6)
                            ForEach(s.items) { row in
                                Button {
                                    onSelectStudent(row.studentId)
                                } label: {
                                    HStack {
                                        VStack(alignment: .leading, spacing: 2) {
                                            Text(row.studentName)
                                                .font(.subheadline.weight(.medium))
                                                .foregroundStyle(.primary)
                                            Text(row.studentNo)
                                                .font(.caption)
                                                .foregroundStyle(.secondary)
                                        }
                                        Spacer()
                                        Text(formatGradingScore(row.score))
                                            .font(.headline.monospacedDigit())
                                            .foregroundStyle(row.score >= passThreshold ? Color.accentColor : .red)
                                    }
                                }
                                .buttonStyle(.plain)
                            }
                        }
                    }
                    .listStyle(.insetGrouped)
                } else {
                    ContentUnavailableView(
                        L10n("grades.title"),
                        systemImage: "doc.text.magnifyingglass",
                        description: Text(L10n("grades.no.scores"))
                    )
                }
            }
        }
        .background(Color(.systemGroupedBackground))
        .navigationTitle(L10n("grades.title"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItemGroup(placement: .topBarTrailing) {
                Button {
                    newExamTitle = ""
                    newExamSubject = TCSubjectPreference.lastUsed
                    newExamFullScore = "100"
                    newExamDate = Date()
                    createExamError = nil
                    showCreateExamSheet = true
                } label: {
                    Image(systemName: "plus")
                }
                .disabled(classId == nil || classId?.isEmpty == true)
                .accessibilityLabel(L10n("grades.create.exam.title"))
                if let openEval = onOpenEvaluations {
                    Button { openEval() } label: {
                        Text(L10n("eval.short"))
                            .font(.subheadline.weight(.medium))
                            .lineLimit(1)
                    }
                    .accessibilityLabel(L10n("eval.title"))
                }
                if let openWq = onOpenWrongQuestions {
                    Button { openWq() } label: {
                        Text(L10n("grades.wrong.short"))
                            .font(.subheadline.weight(.medium))
                            .lineLimit(1)
                    }
                    .accessibilityLabel(L10n("wq.title"))
                }
            }
        }
        .sheet(isPresented: $showCreateExamSheet) {
            NavigationStack {
                Form {
                    Section {
                        TextField(L10n("grades.exam.field.title"), text: $newExamTitle)
                        TextField(L10n("grades.exam.field.subject"), text: $newExamSubject)
                        HStack {
                            Text(L10n("grades.exam.field.full_score"))
                            Spacer()
                            TextField("100", text: $newExamFullScore)
                                .keyboardType(.decimalPad)
                                .multilineTextAlignment(.trailing)
                                .frame(width: 80)
                        }
                        DatePicker(L10n("grades.exam.field.date"), selection: $newExamDate, displayedComponents: .date)
                    }
                    if let err = createExamError, !err.isEmpty {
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
                        Button(L10n("action.cancel")) { showCreateExamSheet = false }
                            .disabled(creatingExam)
                    }
                    ToolbarItem(placement: .confirmationAction) {
                        Button(L10n("action.confirm")) {
                            submitNewExam()
                        }
                        .disabled(
                            creatingExam
                                || newExamTitle.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                                || newExamSubject.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                        )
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
        .task(id: classId) {
            await reloadExams()
        }
        .task(id: selectedExamId) {
            await reloadSummary()
        }
    }

    private func reloadExams() async {
        summary = nil
        summaryLoadError = nil
        examsLoadError = nil
        selectedExamId = nil
        guard let cid = classId, !cid.isEmpty else {
            exams = []
            examsLoading = false
            return
        }
        examsLoading = true
        do {
            let fetched = try await LiveIOSClient.fetchExams(session: session, classId: cid)
            guard !Task.isCancelled, classId == cid else { return }
            exams = fetched
            selectedExamId = fetched.first?.id
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, classId == cid else { return }
            if initialExams.isEmpty {
                examsLoadError = TCUserFacingError.message(for: error)
            } else {
                exams = initialExams
                selectedExamId = initialExams.first?.id
            }
        }
        guard !Task.isCancelled, classId == cid else { return }
        examsLoading = false
    }

    private func reloadSummary() async {
        summaryLoadError = nil
        guard let eid = selectedExamId else {
            summary = nil
            loading = false
            return
        }
        loading = true
        do {
            let fetched = try await LiveIOSClient.fetchExamSummary(session: session, examId: eid)
            guard !Task.isCancelled, selectedExamId == eid else { return }
            summary = fetched
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled, selectedExamId == eid else { return }
            summary = nil
            summaryLoadError = TCUserFacingError.message(for: error)
        }
        guard !Task.isCancelled, selectedExamId == eid else { return }
        loading = false
    }

    private func submitNewExam() {
        guard !creatingExam, let cid = classId, !cid.isEmpty else { return }
        let title = newExamTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        let subject = newExamSubject.trimmingCharacters(in: .whitespacesAndNewlines)
        let full = Double(newExamFullScore.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 100
        let dateStr = Self.examDateFormatter.string(from: newExamDate)
        guard !title.isEmpty, !subject.isEmpty else { return }
        creatingExam = true
        createExamError = nil
        Task {
            defer { creatingExam = false }
            do {
                let created = try await LiveIOSClient.createExam(
                    session: session,
                    classId: cid,
                    title: title,
                    subject: subject,
                    fullScore: max(1, full),
                    examDate: dateStr
                )
                TCSubjectPreference.save(subject)
                guard !Task.isCancelled else { return }
                let refreshed = (try? await LiveIOSClient.fetchExams(session: session, classId: cid)) ?? ([created] + exams)
                exams = refreshed
                selectedExamId = created.id
                showCreateExamSheet = false
            } catch is CancellationError {
                return
            } catch {
                createExamError = TCUserFacingError.message(for: error)
            }
        }
    }

    private func statCell(_ label: String, _ value: String) -> some View {
        VStack(spacing: 3) {
            Text(value)
                .font(.headline.monospacedDigit())
            Text(label)
                .font(.caption2)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity)
    }
}

struct AiConversationHistorySheet: View {
    let session: LiveSessionInfo
    let activeConversationId: String?
    let onSelect: (LiveIOSClient.AiConversationSummaryDTO) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var conversations: [LiveIOSClient.AiConversationSummaryDTO] = []
    @State private var loading = true

    var body: some View {
        NavigationStack {
            Group {
                if loading {
                    ProgressView()
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if conversations.isEmpty {
                    ContentUnavailableView(L10n("ai.history.empty"), systemImage: "bubble.left.and.bubble.right")
                } else {
                    List(conversations) { conv in
                        Button {
                            onSelect(conv)
                            dismiss()
                        } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(conv.title.isEmpty ? L10n("ai.untitled.chat") : conv.title)
                                        .font(.subheadline.weight(.medium))
                                        .foregroundStyle(.primary)
                                        .lineLimit(1)
                                    Text(String(conv.updatedAt.prefix(16)).replacingOccurrences(of: "T", with: " "))
                                        .font(.caption2.monospacedDigit())
                                        .foregroundStyle(.secondary)
                                }
                                Spacer()
                                if conv.id == activeConversationId {
                                    Image(systemName: "checkmark")
                                        .foregroundStyle(Color.accentColor)
                                }
                            }
                        }
                        .buttonStyle(.plain)
                    }
                    .listStyle(.insetGrouped)
                }
            }
            .navigationTitle(L10n("ai.history.btn"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(L10n("feature.close")) { dismiss() }
                }
            }
            .task {
                loading = true
                if let fetched = try? await LiveIOSClient.listAiConversations(session: session) {
                    guard !Task.isCancelled else { return }
                    conversations = fetched
                }
                guard !Task.isCancelled else { return }
                loading = false
            }
        }
    }
}
#endif

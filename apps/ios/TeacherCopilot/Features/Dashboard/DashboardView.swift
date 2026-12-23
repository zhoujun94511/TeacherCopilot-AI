#if canImport(SwiftUI)
import PhotosUI
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

extension MainAdaptiveView {
    // MARK: - 1. Stitch I02 Native iOS Borderless Inset Grouped Home (100% aligned with i02_1/code.html)
    var dashboardView: some View {
        dashboardScrollContent
            .background(Color(.systemGroupedBackground))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    if !classes.isEmpty {
                        Menu {
                            ForEach(classes, id: \.id) { cls in
                                Button {
                                    Task { await switchClass(cls.id) }
                                } label: {
                                    Label(cls.name, systemImage: activeClass?.id == cls.id ? "checkmark" : "")
                                }
                            }
                        } label: {
                            HStack(spacing: 4) {
                                Text(activeClass?.name ?? L10n("dash.my.classes"))
                                    .font(.headline.bold())
                                    .foregroundStyle(.primary)
                                Image(systemName: "chevron.down")
                                    .font(.caption.weight(.bold))
                                    .foregroundStyle(.secondary)
                            }
                        }
                    } else {
                        Text(L10n("tab.home"))
                            .font(.headline.bold())
                    }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    syncToolbarButton
                }
            }
    }

    // MARK: - 2. Enterprise Workplace Home Dashboard (Feishu / DingTalk style, 1:1 aligned with Android)
    var dashboardScrollContent: some View {
        let pendingLeaves = leavesList.filter { $0.status == "pending" }
        let activeClassIdFilter = activeClass?.id
        let pendingAiCount = dashboardOverview?.pendingAiReviews ?? gradingTasks.filter {
            ($0.status == "review_required" || $0.status == "pending_review")
                && (activeClassIdFilter == nil || $0.classId == activeClassIdFilter)
        }.count
        let pendingLeaveCount = dashboardOverview?.pendingLeaves ?? pendingLeaves.count
        let schedules = dashboardOverview?.todaySchedules ?? []

        return VStack(spacing: 0) {
            topSyncStatusBanner
            ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                // 1. Compact Date + 3-Column Workplace KPI Strip (Feishu / DingTalk style)
                VStack(spacing: 0) {
                    HStack {
                        Text(todayShortString)
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(.primary)
                        Spacer()
                        Text(
                            pendingOps.isEmpty
                                ? L10n("dash.classes_count_only", classes.count)
                                : L10n("dash.classes_pending_summary", classes.count, pendingOps.count)
                        )
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)

                    Divider()

                    HStack(spacing: 0) {
                        Button {
                            triggerHaptic()
                            selectedSection = .classroom
                        } label: {
                            VStack(spacing: 3) {
                                Text("\(activeStudents.count)")
                                    .font(.title3.bold().monospacedDigit())
                                    .foregroundStyle(.primary)
                                Text(L10n("dash.kpi.students"))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 12)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)

                        Divider().frame(height: 28)

                        Button {
                            triggerHaptic()
                            pushDetail(.leaves)
                        } label: {
                            VStack(spacing: 3) {
                                Text("\(pendingLeaveCount)")
                                    .font(.title3.bold().monospacedDigit())
                                    .foregroundStyle(pendingLeaveCount > 0 ? TCAdaptiveColors.amberText : .primary)
                                Text(L10n("dash.pending.leaves"))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 12)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)

                        Divider().frame(height: 28)

                        Button {
                            triggerHaptic()
                            selectedSection = .tasks
                        } label: {
                            VStack(spacing: 3) {
                                Text("\(pendingAiCount)")
                                    .font(.title3.bold().monospacedDigit())
                                    .foregroundStyle(pendingAiCount > 0 ? cobaltInk : .primary)
                                Text(L10n("dash.ai.review"))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 12)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                // 2. 3x4 Enterprise Workbench App Grid surfacing all core teacher tools
                VStack(spacing: 12) {
                    HStack(alignment: .top, spacing: 4) {
                        workbenchAppTile(title: L10n("action.roll_call"), icon: "person.badge.clock", tint: TCAdaptiveColors.brandText) {
                            selectedSection = .classroom
                        }
                        workbenchAppTile(title: L10n("dash.points"), icon: "rosette", tint: TCAdaptiveColors.amberText) {
                            pushDetail(.points(studentId: activeStudents.first?.id))
                        }
                        workbenchAppTile(title: L10n("dash.homework"), icon: "checklist", tint: TCAdaptiveColors.emeraldText) {
                            pushDetail(.homework)
                        }
                        workbenchAppTile(title: L10n("dash.profiles"), icon: "person.text.rectangle", tint: TCAdaptiveColors.purpleText) {
                            if activeStudents.isEmpty {
                                toastBanner = L10n("rollcall.no.students.in.this")
                            } else {
                                showDashboardStudentPicker = true
                            }
                        }
                    }
                    HStack(alignment: .top, spacing: 4) {
                        workbenchAppTile(title: L10n("dash.seats.short"), icon: "square.grid.3x3.topleft.filled", tint: TCAdaptiveColors.tealText) {
                            pushDetail(.seatMap)
                        }
                        workbenchAppTile(title: L10n("dash.recitation.short"), icon: "book.closed", tint: TCAdaptiveColors.skyText) {
                            pushDetail(.recitations)
                        }
                        workbenchAppTile(title: L10n("dash.wrong_questions.short"), icon: "doc.text.magnifyingglass", tint: TCAdaptiveColors.coralText) {
                            pushDetail(.wrongQuestions)
                        }
                        workbenchAppTile(title: L10n("dash.evaluations.short"), icon: "star.bubble", tint: TCAdaptiveColors.purpleText) {
                            pushDetail(.evaluations)
                        }
                    }
                    HStack(alignment: .top, spacing: 4) {
                        workbenchAppTile(title: L10n("dash.schedule"), icon: "calendar", tint: TCAdaptiveColors.skyText) {
                            pushDetail(.schedules)
                        }
                        workbenchAppTile(title: L10n("dash.grades"), icon: "chart.bar.xaxis", tint: TCAdaptiveColors.emeraldText) {
                            pushDetail(.grades)
                        }
                        workbenchAppTile(
                            title: L10n("dash.notices"),
                            icon: "bell.badge",
                            tint: TCAdaptiveColors.coralText,
                            badgeCount: unreadNotificationCount
                        ) {
                            pushDetail(.notifications)
                        }
                        workbenchAppTile(title: L10n("dash.leaves.short"), icon: "calendar.badge.clock", tint: TCAdaptiveColors.crimsonText) {
                            pushDetail(.leaves)
                        }
                    }
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 12)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                // 3. Feishu Calendar-Style Compact Today's Schedule
                VStack(spacing: 0) {
                    HStack {
                        Text(L10n("dash.today.s.schedule"))
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(.primary)
                        Spacer()
                        Text(L10n("dash.lessons_count", schedules.count))
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 11)

                    Divider()

                    if schedules.isEmpty {
                        VStack(spacing: 8) {
                            Image(systemName: "calendar")
                                .font(.title2)
                                .foregroundStyle(.secondary)
                            Text(L10n("dash.no.classes.scheduled.today"))
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 32)
                    } else {
                        ForEach(Array(schedules.enumerated()), id: \.offset) { idx, slot in
                            if idx > 0 {
                                Divider().padding(.leading, 14)
                            }
                            Button {
                                triggerHaptic()
                                selectedRollCallPeriod = L10n("rollcall.period.num", slot.period)
                                if !slot.classId.isEmpty && slot.classId != activeClass?.id {
                                    Task { await switchClass(slot.classId) }
                                }
                                selectedSection = .classroom
                            } label: {
                                HStack(spacing: 10) {
                                    RoundedRectangle(cornerRadius: 2)
                                        .fill(cobaltInk)
                                        .frame(width: 3, height: 28)
                                    Text(String(format: "%02d", slot.period))
                                        .font(.footnote.weight(.semibold).monospacedDigit())
                                        .foregroundStyle(.secondary)
                                        .frame(width: 24, alignment: .leading)
                                    VStack(alignment: .leading, spacing: 1) {
                                        Text(slot.subject)
                                            .font(.subheadline.weight(.medium))
                                            .foregroundStyle(.primary)
                                            .lineLimit(1)
                                        Text(slot.className.isEmpty ? (activeClass?.name ?? "") : slot.className)
                                            .font(.caption)
                                            .foregroundStyle(.secondary)
                                            .lineLimit(1)
                                    }
                                    Spacer()
                                    Text(L10n("dash.roll"))
                                        .font(.caption.weight(.medium))
                                        .foregroundStyle(cobaltInk)
                                    Image(systemName: "chevron.right")
                                        .font(.caption2.weight(.semibold))
                                        .foregroundStyle(.tertiary)
                                }
                                .padding(.horizontal, 14)
                                .padding(.vertical, 10)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .frame(maxWidth: 820)
            .frame(maxWidth: .infinity)
        }
        .refreshable {
            await refreshData()
        }
        }
        .sheet(isPresented: $showDashboardStudentPicker) {
            IOSSearchableStudentPickerSheet(
                title: L10n("dash.select.student"),
                students: activeStudents.map { StudentPickerOption(id: $0.id, name: $0.name, studentNo: $0.studentNo) }
            ) { picked in
                if let picked {
                    pushDetail(.studentProfile(studentId: picked.id))
                }
            }
        }
    }

    func workbenchAppTile(title: String, icon: String, tint: Color, badgeCount: Int = 0, action: @escaping () -> Void) -> some View {
        Button {
            triggerHaptic()
            action()
        } label: {
            VStack(spacing: 7) {
                ZStack(alignment: .topTrailing) {
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(tint.opacity(0.11))
                        .frame(width: 40, height: 40)
                        .overlay(
                            Image(systemName: icon)
                                .font(.system(size: 18, weight: .medium))
                                .foregroundStyle(tint)
                        )
                    if badgeCount > 0 {
                        Text(badgeCount > 99 ? "99+" : "\(badgeCount)")
                            .font(.system(size: 10, weight: .bold).monospacedDigit())
                            .foregroundStyle(.white)
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1.5)
                            .background(Color.red, in: Capsule())
                            .offset(x: 8, y: -5)
                    }
                }
                Text(title)
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.primary)
                    .lineLimit(2)
                    .minimumScaleFactor(0.8)
                    .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity, minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(TactileScaleButtonStyle())
    }

    private static let enTodayFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US")
        f.dateFormat = "EEE, MMM d"
        return f
    }()

    private static let zhTodayFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "zh_CN")
        f.setLocalizedDateFormatFromTemplate("MdEEEE")
        return f
    }()

    var todayShortString: String {
        (isEN ? Self.enTodayFormatter : Self.zhTodayFormatter).string(from: Date())
    }

}
#endif

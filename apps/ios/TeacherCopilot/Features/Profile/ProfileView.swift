#if canImport(SwiftUI)
import SwiftData
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

extension MainAdaptiveView {
    // MARK: - 5. Enterprise Workplace Profile & Settings (Feishu / WeCom style, 1:1 aligned with Android)
    var profileView: some View {
        let offlineSummary = L10n("profile.offline_summary", classes.count, activeStudents.count, pendingOps.count)
        let localizedName = AppLocalization.localizeDisplayName(session.displayName)

        return ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                // 1. Compact Account Card (10pt corners, 44pt rounded-square avatar)
                HStack(spacing: 12) {
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(cobaltFill)
                        .frame(width: 44, height: 44)
                        .overlay(
                            Text(String(localizedName.prefix(1)))
                                .font(.headline.bold())
                                .foregroundStyle(.white)
                        )
                    VStack(alignment: .leading, spacing: 2) {
                        Text(localizedName)
                            .font(.body.weight(.semibold))
                            .foregroundStyle(.primary)
                        Text(L10n("profile.workbench_classes", classes.count))
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.secondary)
                    }
                    Spacer()
                }
                .padding(14)
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                // 2. Workspace & Notifications
                Text(L10n("profile.workspace.notifications"))
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 4)
                    .padding(.top, 4)

                VStack(spacing: 0) {
                    let workspaceList = availableWorkspaces.isEmpty ? session.workspaces : availableWorkspaces
                    let currentWsName = workspaceList.first(where: { $0.id == session.workspaceId })?.name ?? L10n("workspace.current")
                    Menu {
                        ForEach(workspaceList) { ws in
                            let roleLabel = TCTeacherFormatting.localizedWorkspaceRole(ws.role)
                            Button {
                                Task { await switchWorkspace(ws.id) }
                            } label: {
                                if ws.id == session.workspaceId {
                                    Label("\(ws.name) (\(roleLabel))", systemImage: "checkmark")
                                } else {
                                    Text("\(ws.name) (\(roleLabel))")
                                }
                            }
                        }
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "building.2")
                                .foregroundStyle(.secondary)
                                .frame(width: 22)
                            Text(L10n("workspace.switch"))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(.primary)
                            Spacer()
                            Text(currentWsName)
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                                .lineLimit(1)
                            if workspaceList.count > 1 {
                                Image(systemName: "chevron.right")
                                    .font(.caption2.weight(.semibold))
                                    .foregroundStyle(.tertiary)
                            }
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 13)
                        .contentShape(Rectangle())
                    }
                    .disabled(workspaceList.count <= 1)

                    Divider().padding(.leading, 48)

                    Menu {
                        ForEach(classes, id: \.id) { cls in
                            Button {
                                Task { await switchClass(cls.id) }
                            } label: {
                                if cls.id == activeClass?.id {
                                    Label(cls.name, systemImage: "checkmark")
                                } else {
                                    Text(cls.name)
                                }
                            }
                        }
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "square.grid.2x2")
                                .foregroundStyle(.secondary)
                                .frame(width: 22)
                            Text(L10n("profile.switch.active.class"))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(.primary)
                            Spacer()
                            Text(activeClass?.name ?? L10n("profile.none"))
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 13)
                        .contentShape(Rectangle())
                    }

                    Divider().padding(.leading, 48)

                    Button {
                        pushDetail(.evaluations)
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "star.bubble")
                                .foregroundStyle(.secondary)
                                .frame(width: 22)
                            Text(L10n("eval.title"))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(.primary)
                            Spacer()
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 13)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    Divider().padding(.leading, 48)

                    Button {
                        pushDetail(.leaves)
                    } label: {
                        let pendingLeaveCount = dashboardOverview?.pendingLeaves ?? leavesList.filter { $0.status == "pending" }.count
                        HStack(spacing: 12) {
                            Image(systemName: "calendar.badge.clock")
                                .foregroundStyle(.secondary)
                                .frame(width: 22)
                            Text(L10n("dash.leave.approval"))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(.primary)
                            Spacer()
                            Text(
                                pendingLeaveCount > 0
                                    ? L10n("profile.leave.pending.count", pendingLeaveCount)
                                    : L10n("profile.leave.none.pending")
                            )
                                .font(.footnote.monospacedDigit())
                                .foregroundStyle(pendingLeaveCount > 0 ? TCAdaptiveColors.amberText : .secondary)
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 13)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    Divider().padding(.leading, 48)

                    Button {
                        pushDetail(.qrLogin)
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "qrcode.viewfinder")
                                .foregroundStyle(.secondary)
                                .frame(width: 22)
                            Text(L10n("profile.qr.web.login"))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(.primary)
                            Spacer()
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 13)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                // 3. Display & Language (8pt compact segmented switchers)
                Text(L10n("profile.display.language"))
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 4)
                    .padding(.top, 4)

                VStack(spacing: 0) {
                    HStack(spacing: 12) {
                        Image(systemName: "moon.circle")
                            .foregroundStyle(.secondary)
                            .frame(width: 22)
                        Text(L10n("profile.appearance"))
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(.primary)
                        Spacer()
                        HStack(spacing: 2) {
                            ForEach(AppThemeOption.allCases) { opt in
                                let selected = opt.rawValue == themeRaw
                                Button {
                                    themeRaw = opt.rawValue
                                } label: {
                                    Text(opt.label(isEN: isEN))
                                        .font(.caption.weight(selected ? .semibold : .regular))
                                        .padding(.horizontal, 10)
                                        .padding(.vertical, 5)
                                        .background(
                                            selected ? Color(.systemBackground) : Color.clear,
                                            in: RoundedRectangle(cornerRadius: 6, style: .continuous)
                                        )
                                        .foregroundStyle(selected ? cobaltInk : .secondary)
                                }
                                .buttonStyle(.plain)
                            }
                        }
                        .padding(2)
                        .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 11)

                    Divider().padding(.leading, 48)

                    HStack(spacing: 12) {
                        Image(systemName: "globe")
                            .foregroundStyle(.secondary)
                            .frame(width: 22)
                        Text(L10n("profile.language_2"))
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(.primary)
                        Spacer()
                        HStack(spacing: 2) {
                            Button {
                                localeRaw = "zh-Hans"
                            } label: {
                                Text("简中")
                                    .font(.caption.weight(!isEN ? .semibold : .regular))
                                    .padding(.horizontal, 12)
                                    .padding(.vertical, 5)
                                    .background(
                                        !isEN ? Color(.systemBackground) : Color.clear,
                                        in: RoundedRectangle(cornerRadius: 6, style: .continuous)
                                    )
                                    .foregroundStyle(!isEN ? cobaltInk : .secondary)
                            }
                            .buttonStyle(.plain)

                            Button {
                                localeRaw = "en"
                            } label: {
                                Text("EN")
                                    .font(.caption.weight(isEN ? .semibold : .regular))
                                    .padding(.horizontal, 12)
                                    .padding(.vertical, 5)
                                    .background(
                                        isEN ? Color(.systemBackground) : Color.clear,
                                        in: RoundedRectangle(cornerRadius: 6, style: .continuous)
                                    )
                                    .foregroundStyle(isEN ? cobaltInk : .secondary)
                            }
                            .buttonStyle(.plain)
                        }
                        .padding(2)
                        .background(Color(.tertiarySystemFill), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 11)
                }
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                // 4. Data, Offline Cache & Devices
                Text(L10n("profile.data.offline.cache.devices"))
                    .font(.caption.weight(.medium))
                    .foregroundStyle(.secondary)
                    .padding(.horizontal, 4)
                    .padding(.top, 4)

                VStack(spacing: 0) {
                    Button {
                        guard !isSyncing else { return }
                        Task {
                            await manualRetryOutboxSync(refreshAfter: true)
                        }
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "arrow.triangle.2.circlepath")
                                .foregroundStyle(.secondary)
                                .frame(width: 22)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(L10n("profile.sync.refresh.roster"))
                                    .font(.subheadline.weight(.medium))
                                    .foregroundStyle(.primary)
                                Text(offlineSummary)
                                    .font(.caption.monospacedDigit())
                                    .foregroundStyle(.secondary)
                            }
                            Spacer()
                            Text(syncPillInfo.label)
                                .font(.caption)
                                .foregroundStyle(.secondary)
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 12)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .disabled(isSyncing)

                    Divider().padding(.leading, 48)

                    Button {
                        pushDetail(.syncConflicts)
                    } label: {
                        let syncIssuesCount = pendingOps.count + rejectedOps.count + max(openConflictCount, syncConflicts.count)
                        HStack(spacing: 12) {
                            Image(systemName: "internaldrive")
                                .foregroundStyle(.secondary)
                                .frame(width: 22)
                            Text(L10n("profile.offline.cache"))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(.primary)
                            Spacer()
                            Text(
                                syncIssuesCount > 0
                                    ? L10n("profile.sync.issues_count", syncIssuesCount)
                                    : L10n("app.synced")
                            )
                                .font(.caption.monospacedDigit())
                                .foregroundStyle(syncIssuesCount > 0 ? TCAdaptiveColors.amberText : .secondary)
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 13)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    Divider().padding(.leading, 48)

                    Button {
                        pushDetail(.accountSecurity)
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: "lock.shield")
                                .foregroundStyle(.secondary)
                                .frame(width: 22)
                            Text(L10n("security.title"))
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(.primary)
                            Spacer()
                            Image(systemName: "chevron.right")
                                .font(.caption2.weight(.semibold))
                                .foregroundStyle(.tertiary)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 13)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    Divider().padding(.leading, 48)

                    HStack(spacing: 12) {
                        Image(systemName: "info.circle")
                            .foregroundStyle(.secondary)
                            .frame(width: 22)
                        Text(L10n("profile.signed.in.device"))
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(.primary)
                        Spacer()
                        Text(Self.dynamicDeviceVersionLabel)
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                    .padding(.horizontal, 14)
                    .padding(.vertical, 13)
                }
                .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))

                // 5. Sign Out
                Button {
                    showSignOutConfirmAlert = true
                } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "rectangle.portrait.and.arrow.right")
                            .font(.subheadline)
                        Text(L10n("profile.logout"))
                            .font(.subheadline.weight(.medium))
                    }
                    .foregroundStyle(.red)
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 13)
                    .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .padding(.top, 2)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .frame(maxWidth: 820)
            .frame(maxWidth: .infinity)
        }
        .background(Color(.systemGroupedBackground))
        .navigationTitle(L10n("tab.profile"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                HStack(spacing: 10) {
                    Button {
                        pushDetail(.qrLogin)
                    } label: {
                        Image(systemName: "qrcode.viewfinder")
                            .font(.body.weight(.medium))
                            .foregroundStyle(.primary)
                    }
                    .accessibilityLabel(L10n("qr.login.title"))
                    syncToolbarButton
                }
            }
        }
        .alert(L10n("profile.logout.confirm.title"), isPresented: $showSignOutConfirmAlert) {
            Button(L10n("action.cancel"), role: .cancel) {}
            Button(L10n("profile.logout.confirm.btn"), role: .destructive) {
                cancelActiveAiTasks()
                cancelActiveSyncAndSwitchTasks()
                speechController.cancelRecording()
                onLogout()
            }
        } message: {
            let unsyncedCount = allPendingOps.count + allRejectedOps.count
            if unsyncedCount > 0 {
                Text(L10n("profile.logout.pending.msg", unsyncedCount))
            } else {
                Text(L10n("profile.logout.confirm.msg"))
            }
        }
    }

    private static var dynamicDeviceVersionLabel: String {
        #if canImport(UIKit)
        let model = UIDevice.current.model
        #else
        let model = "iOS"
        #endif
        let version = (Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String) ?? "1.0"
        return "\(model) · v\(version)"
    }
}
#endif

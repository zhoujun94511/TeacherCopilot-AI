#if canImport(SwiftUI)
import SwiftUI

/// I-UX-1: Classroom-ergonomic 2-row roll-call student card.
/// Row 1: Avatar + full Student Name + Student No + current status badge.
/// Row 2: 5 equal-width >= 44pt buttons with semantic icon, label, and VoiceOver `.isSelected` trait.
struct IOSRollCallStudentRow: View {
    let studentName: String
    let studentNo: String
    let selectedStatus: AttendanceOption
    let isEN: Bool
    let onTapStudent: () -> Void
    let onSelectStatus: (AttendanceOption) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            // Row 1: Avatar + Full Name + Student No + Current Status Badge
            Button(action: onTapStudent) {
                HStack(spacing: 10) {
                    Circle()
                        .fill(selectedStatus.tint.opacity(0.14))
                        .frame(width: 36, height: 36)
                        .overlay(
                            Text(String(studentName.prefix(1)))
                                .font(.subheadline.weight(.semibold))
                                .foregroundStyle(selectedStatus.tint)
                        )
                    VStack(alignment: .leading, spacing: 2) {
                        Text(studentName)
                            .font(.body.weight(.semibold))
                            .foregroundStyle(.primary)
                            .lineLimit(1)
                        if !studentNo.isEmpty {
                            Text(studentNo)
                                .font(.caption)
                                .monospacedDigit()
                                .foregroundStyle(.secondary)
                        }
                    }
                    Spacer(minLength: 6)
                    HStack(spacing: 4) {
                        Image(systemName: selectedStatus.systemImage)
                            .font(.caption2.weight(.semibold))
                        Text(selectedStatus.fullLabel(isEN: isEN))
                            .font(.caption.weight(.semibold))
                    }
                    .padding(.horizontal, 9)
                    .padding(.vertical, 4)
                    .background(selectedStatus.tint.opacity(0.14), in: Capsule())
                    .foregroundStyle(selectedStatus.tint)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            // Row 2: 5 equal-width >= 44pt touch target buttons
            HStack(spacing: 6) {
                ForEach(AttendanceOption.allCases) { opt in
                    let isSelected = selectedStatus == opt
                    Button {
                        onSelectStatus(opt)
                    } label: {
                        VStack(spacing: 2) {
                            Image(systemName: opt.systemImage)
                                .font(.caption.weight(isSelected ? .bold : .medium))
                            Text(opt.shortLabel(isEN: isEN))
                                .font(.caption.weight(isSelected ? .bold : .medium))
                                .lineLimit(1)
                                .minimumScaleFactor(0.8)
                        }
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .background(
                            isSelected ? opt.tint.opacity(0.18) : Color(.tertiarySystemFill),
                            in: RoundedRectangle(cornerRadius: 10, style: .continuous)
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 10, style: .continuous)
                                .stroke(isSelected ? opt.tint : Color.clear, lineWidth: 1.5)
                        )
                        .foregroundStyle(isSelected ? opt.tint : .secondary)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(TactileScaleButtonStyle())
                    .accessibilityLabel("\(studentName) \(opt.fullLabel(isEN: isEN))")
                    .accessibilityAddTraits(isSelected ? .isSelected : [])
                }
            }
        }
        .padding(.vertical, 6)
    }
}
#endif

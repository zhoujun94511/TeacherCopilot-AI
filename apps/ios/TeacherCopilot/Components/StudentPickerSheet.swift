#if canImport(SwiftUI)
import SwiftUI

struct StudentPickerOption: Identifiable, Sendable, Equatable {
    let id: String
    let name: String
    let studentNo: String
}

/// Reusable searchable student picker sheet for 50+ student classes (Dashboard Profiles, Points, Grading, AI Context).
struct IOSSearchableStudentPickerSheet: View {
    let title: String
    let students: [StudentPickerOption]
    var selectedStudentId: String? = nil
    var allowClear: Bool = false
    let onSelect: (StudentPickerOption?) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var query: String = ""

    private var filtered: [StudentPickerOption] {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return students }
        return students.filter {
            $0.name.localizedCaseInsensitiveContains(q)
                || $0.studentNo.localizedCaseInsensitiveContains(q)
        }
    }

    var body: some View {
        NavigationStack {
            List {
                if allowClear {
                    Section {
                        Button {
                            onSelect(nil)
                            dismiss()
                        } label: {
                            HStack {
                                Label(L10n("ai.student.context.none"), systemImage: "person.slash")
                                    .foregroundStyle(.primary)
                                Spacer()
                                if selectedStudentId == nil || selectedStudentId?.isEmpty == true {
                                    Image(systemName: "checkmark")
                                        .foregroundStyle(Color.accentColor)
                                }
                            }
                        }
                        .buttonStyle(.plain)
                    }
                }

                Section {
                    if filtered.isEmpty {
                        ContentUnavailableView.search(text: query)
                    } else {
                        ForEach(filtered) { stu in
                            Button {
                                onSelect(stu)
                                dismiss()
                            } label: {
                                HStack(spacing: 12) {
                                    Circle()
                                        .fill(Color.accentColor.opacity(0.14))
                                        .frame(width: 34, height: 34)
                                        .overlay(
                                            Text(String(stu.name.prefix(1)))
                                                .font(.subheadline.weight(.semibold))
                                                .foregroundStyle(Color.accentColor)
                                        )
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(stu.name)
                                            .font(.body.weight(.medium))
                                            .foregroundStyle(.primary)
                                        if !stu.studentNo.isEmpty {
                                            Text(stu.studentNo)
                                                .font(.caption.monospacedDigit())
                                                .foregroundStyle(.secondary)
                                        }
                                    }
                                    Spacer()
                                    if selectedStudentId == stu.id {
                                        Image(systemName: "checkmark")
                                            .font(.subheadline.weight(.semibold))
                                            .foregroundStyle(Color.accentColor)
                                    }
                                }
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }
            .listStyle(.insetGrouped)
            .searchable(text: $query, prompt: L10n("student.picker.search"))
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(L10n("feature.close")) { dismiss() }
                }
            }
        }
    }
}
#endif

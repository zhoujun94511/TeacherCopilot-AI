#if canImport(SwiftUI)
import Foundation
import UserNotifications

enum ClassReminderScheduler {
    enum ScheduleResult: Sendable, Equatable {
        case denied
        case empty
        case scheduled(Int)
    }

    private static let legacyPrefKey = "tc_ios_class_reminders_enabled"
    private static let classesPrefKey = "tc_ios_class_reminders_classes"
    private static let idPrefix = "tc_class_reminder_"
    private static let maxPendingNotifications = 64

    private static let periodTimes: [Int: (hour: Int, minute: Int)] = [
        1: (7, 50),
        2: (8, 45),
        3: (9, 50),
        4: (10, 45),
        5: (13, 50),
        6: (14, 45),
        7: (15, 50),
        8: (16, 45),
        9: (18, 20),
        10: (19, 15),
        11: (20, 10),
        12: (21, 5),
    ]

    private static func enabledClassSet() -> Set<String> {
        Set(UserDefaults.standard.stringArray(forKey: classesPrefKey) ?? [])
    }

    private static func saveEnabledClassSet(_ set: Set<String>) {
        UserDefaults.standard.set(Array(set), forKey: classesPrefKey)
        UserDefaults.standard.set(!set.isEmpty, forKey: legacyPrefKey)
    }

    static func isEnabled(classId: String?) -> Bool {
        guard let cid = classId, !cid.isEmpty else { return false }
        return enabledClassSet().contains(cid)
    }

    static func scheduleForWeek(_ items: [LiveIOSClient.ClassScheduleItemDTO], classId: String) async -> ScheduleResult {
        let schedulable = items.filter { (1...7).contains($0.weekDay) && periodTimes[$0.period] != nil }
        guard !schedulable.isEmpty else { return .empty }

        let center = UNUserNotificationCenter.current()
        let granted = (try? await center.requestAuthorization(options: [.alert, .sound, .badge])) ?? false
        guard granted else { return .denied }

        let classPrefix = "\(idPrefix)\(classId)_"
        let removedIds = await removeExisting(center: center, prefix: classPrefix)

        // Deduplicate slots by (weekDay, period) and enforce iOS's 64 pending local notification hard budget.
        var seenSlots = Set<String>()
        let deduped = schedulable
            .sorted { a, b in
                if a.weekDay != b.weekDay { return a.weekDay < b.weekDay }
                return a.period < b.period
            }
            .filter { seenSlots.insert("\($0.weekDay)_\($0.period)").inserted }

        // removePendingNotificationRequests(withIdentifiers:) is async in UserNotifications;
        // exclude the just-removed prefix/identifiers so quota calculation never double-counts them.
        let existingPending = await center.pendingNotificationRequests()
        let otherPendingCount = existingPending.filter { req in
            !req.identifier.hasPrefix(classPrefix) && !removedIds.contains(req.identifier)
        }.count
        let remainingBudget = max(0, maxPendingNotifications - otherPendingCount)
        let cappedItems = Array(deduped.prefix(remainingBudget))

        var scheduled = 0
        for item in cappedItems {
            guard (1...7).contains(item.weekDay), let t = periodTimes[item.period] else { continue }
            let content = UNMutableNotificationContent()
            content.title = L10n("reminder.notif.title", item.subject)
            content.body = L10n("reminder.notif.body", item.period, item.room.isEmpty ? "-" : item.room)
            content.sound = .default

            var comps = DateComponents()
            // Convert ISO weekday (Mon=1..Sun=7) to Calendar weekday (Sun=1, Mon=2..Sat=7)
            comps.weekday = item.weekDay == 7 ? 1 : (item.weekDay + 1)
            comps.hour = t.hour
            comps.minute = t.minute

            let trigger = UNCalendarNotificationTrigger(dateMatching: comps, repeats: true)
            let req = UNNotificationRequest(
                identifier: "\(idPrefix)\(classId)_\(item.weekDay)_\(item.period)",
                content: content,
                trigger: trigger
            )
            if (try? await center.add(req)) != nil {
                scheduled += 1
            }
        }
        var set = enabledClassSet()
        if scheduled > 0 {
            set.insert(classId)
        } else {
            set.remove(classId)
        }
        saveEnabledClassSet(set)
        return scheduled > 0 ? .scheduled(scheduled) : .empty
    }

    static func cancelForClass(_ classId: String) async {
        var set = enabledClassSet()
        set.remove(classId)
        saveEnabledClassSet(set)
        await removeExisting(center: UNUserNotificationCenter.current(), prefix: "\(idPrefix)\(classId)_")
    }

    static func cancelAll() async {
        UserDefaults.standard.removeObject(forKey: classesPrefKey)
        UserDefaults.standard.set(false, forKey: legacyPrefKey)
        await removeExisting(center: UNUserNotificationCenter.current(), prefix: idPrefix)
    }

    @discardableResult
    private static func removeExisting(center: UNUserNotificationCenter, prefix: String) async -> Set<String> {
        let pending = await center.pendingNotificationRequests()
        let ids = pending.map(\.identifier).filter { $0.hasPrefix(prefix) }
        if !ids.isEmpty {
            center.removePendingNotificationRequests(withIdentifiers: ids)
        }
        return Set(ids)
    }
}
#endif

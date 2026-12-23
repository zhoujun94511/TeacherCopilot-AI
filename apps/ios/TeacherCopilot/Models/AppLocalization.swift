import Foundation

/// Official Apple `.lproj/Localizable.strings` resource bridge supporting instant in-app locale switching.
enum AppLocalization {
    private static let zhBundle: Bundle? = Bundle.main.path(forResource: "zh-Hans", ofType: "lproj").flatMap(Bundle.init(path:))
    private static let enBundle: Bundle? = Bundle.main.path(forResource: "en", ofType: "lproj").flatMap(Bundle.init(path:))
    private static let placeholderRegex = try? NSRegularExpression(pattern: #"%%|%(?:(\d+)\$)?(\.\d+)?([dDfF@])"#)

    static var currentLocaleCode: String {
        let saved = UserDefaults.standard.string(forKey: "tc_ios_locale") ?? "zh-Hans"
        return saved.hasPrefix("en") ? "en" : "zh-Hans"
    }

    static func string(_ key: String) -> String {
        let bundle = currentLocaleCode == "en" ? enBundle : zhBundle
        if let bundle {
            return bundle.localizedString(forKey: key, value: key, table: "Localizable")
        }
        return NSLocalizedString(key, comment: "")
    }

    static func localizeDisplayName(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed == "\u{7CFB}\u{7EDF}\u{7BA1}\u{7406}\u{5458}" || trimmed.caseInsensitiveCompare("System Admin") == .orderedSame {
            return string("profile.system.admin")
        }
        return raw
    }

    static func format(_ template: String, args: [Any]) -> String {
        guard let regex = placeholderRegex else { return template }
        let ns = template as NSString
        let matches = regex.matches(in: template, range: NSRange(location: 0, length: ns.length))
        guard !matches.isEmpty else { return template }
        var out = ""
        var cursor = 0
        var seqIdx = 0
        for m in matches {
            if m.range.location > cursor {
                out += ns.substring(with: NSRange(location: cursor, length: m.range.location - cursor))
            }
            let raw = ns.substring(with: m.range)
            if raw == "%%" {
                out += "%"
            } else {
                let argIdx: Int
                if m.range(at: 1).location != NSNotFound, let p = Int(ns.substring(with: m.range(at: 1))), p >= 1 {
                    argIdx = p - 1
                } else {
                    argIdx = seqIdx
                    seqIdx += 1
                }
                if argIdx < args.count {
                    let arg = args[argIdx]
                    let spec = ns.substring(with: m.range(at: 3))
                    if spec == "f" || spec == "F" {
                        let prec = m.range(at: 2).location != NSNotFound ? ns.substring(with: m.range(at: 2)) : ""
                        let num: Double = (arg as? Double) ?? (arg as? Float).map(Double.init) ?? (arg as? Int).map(Double.init) ?? 0
                        out += String(format: "%\(prec)\(spec)", num)
                    } else {
                        out += String(describing: arg)
                    }
                } else {
                    out += raw
                }
            }
            cursor = m.range.location + m.range.length
        }
        if cursor < ns.length {
            out += ns.substring(from: cursor)
        }
        return out
    }
}

func L10n(_ key: String) -> String {
    AppLocalization.string(key)
}

func L10n(_ key: String, _ args: Any...) -> String {
    AppLocalization.format(AppLocalization.string(key), args: args)
}

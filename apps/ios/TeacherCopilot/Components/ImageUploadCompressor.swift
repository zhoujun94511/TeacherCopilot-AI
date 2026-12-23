#if canImport(SwiftUI)
import Foundation
#if canImport(ImageIO)
import ImageIO
#endif
import SwiftUI
import TeacherCopilotCore
#if canImport(UIKit)
import UIKit
#endif

/// Reusable aspect-ratio-preserving high-quality image compressor strictly enforcing `< 2MB` for AI/OCR uploads.
enum TCImageCompressor {
    static let maxModelImageBytes: Int = 2 * 1024 * 1024
    static let targetModelImageBytes: Int = 1_950_000
    static let maxSidePx: CGFloat = 2048

    private static let qualitySteps: [CGFloat] = [0.92, 0.86, 0.80, 0.74, 0.68, 0.62, 0.55]
    private static let fallbackQualitySteps: [CGFloat] = [0.46, 0.36, 0.28, 0.20]

    struct CompressedImageResult: Sendable, Equatable {
        let data: Data
        let originalBytes: Int
        let compressedBytes: Int
        let width: Int
        let height: Int
        let quality: Int

        var resolutionLabel: String {
            "\(width)×\(height)"
        }

        var sizeDeltaLabel: String {
            if originalBytes > compressedBytes && originalBytes > 0 {
                return "\(TCImageCompressor.formatBytes(originalBytes)) → \(TCImageCompressor.formatBytes(compressedBytes))"
            }
            return TCImageCompressor.formatBytes(compressedBytes)
        }

        #if canImport(UIKit)
        func makePreviewImage(maxSide: CGFloat = 480) -> UIImage? {
            autoreleasepool {
                if let thumb = TCImageCompressor.decodeDownsampledImage(from: data, maxPixelSize: maxSide) {
                    return thumb
                }
                guard let img = UIImage(data: data) else { return nil }
                return TCImageCompressor.renderNormalized(img, maxSide: maxSide)
            }
        }
        #endif
    }

    static func formatBytes(_ bytes: Int) -> String {
        TCByteFormatter.formatBytes(bytes)
    }

    #if canImport(UIKit)
    /// Decodes directly to `<= maxPixelSize` via ImageIO so 48MP photos are never materialized full-size in RAM.
    fileprivate nonisolated static func decodeDownsampledImage(from rawData: Data, maxPixelSize: CGFloat) -> UIImage? {
        #if canImport(ImageIO)
        let sourceOpts: [CFString: Any] = [kCGImageSourceShouldCache: false]
        guard let source = CGImageSourceCreateWithData(rawData as CFData, sourceOpts as CFDictionary) else {
            return nil
        }
        let maxPx = max(64, Int(maxPixelSize.rounded(.up)))
        let thumbOpts: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceThumbnailMaxPixelSize: maxPx,
        ]
        guard let cgImg = CGImageSourceCreateThumbnailAtIndex(source, 0, thumbOpts as CFDictionary) else {
            return nil
        }
        return UIImage(cgImage: cgImg, scale: 1.0, orientation: .up)
        #else
        return UIImage(data: rawData)
        #endif
    }

    static func compressUnder2MB(
        _ rawData: Data,
        maxBytes: Int = targetModelImageBytes,
        maxSide: CGFloat = maxSidePx
    ) -> (result: CompressedImageResult, preview: UIImage)? {
        guard !rawData.isEmpty else { return nil }
        return autoreleasepool {
            guard let image = decodeDownsampledImage(from: rawData, maxPixelSize: maxSide)
                ?? UIImage(data: rawData) else {
                return nil
            }
            return compressImageUnder2MB(
                image,
                originalBytesHint: rawData.count,
                maxBytes: maxBytes,
                maxSide: maxSide
            )
        }
    }

    static func compressImageUnder2MB(
        _ image: UIImage,
        originalBytesHint: Int = 0,
        maxBytes: Int = targetModelImageBytes,
        maxSide: CGFloat = maxSidePx
    ) -> (result: CompressedImageResult, preview: UIImage)? {
        let limitBytes = min(maxBytes, maxModelImageBytes - 1)
        let origW = image.size.width * image.scale
        let origH = image.size.height * image.scale
        guard origW > 0, origH > 0 else { return nil }

        let longestOrig = max(origW, origH)
        var currentMaxSide = min(longestOrig, maxSide)
        var firstEncodedBytes: Int = 0
        var bestData: Data? = nil
        var bestWidth = Int(origW.rounded())
        var bestHeight = Int(origH.rounded())
        var bestQuality = 55

        for round in 0..<12 {
            let matched: (CompressedImageResult, UIImage)? = autoreleasepool {
                let rendered = renderNormalized(image, maxSide: currentMaxSide)
                let rw = max(1, Int((rendered.size.width * rendered.scale).rounded()))
                let rh = max(1, Int((rendered.size.height * rendered.scale).rounded()))

                func recordCandidate(_ jpeg: Data, quality q: CGFloat) {
                    if firstEncodedBytes == 0 {
                        firstEncodedBytes = jpeg.count
                    }
                    if bestData == nil || jpeg.count < bestData!.count {
                        bestData = jpeg
                        bestWidth = rw
                        bestHeight = rh
                        bestQuality = Int((q * 100).rounded())
                    }
                }

                func buildMatched(_ jpeg: Data, quality q: CGFloat) -> (CompressedImageResult, UIImage) {
                    let origBytes = originalBytesHint > 0 ? originalBytesHint : max(firstEncodedBytes, jpeg.count)
                    let result = CompressedImageResult(
                        data: jpeg,
                        originalBytes: origBytes,
                        compressedBytes: jpeg.count,
                        width: rw,
                        height: rh,
                        quality: Int((q * 100).rounded())
                    )
                    let preview = renderNormalized(rendered, maxSide: 480)
                    return (result, preview)
                }

                func searchDescendingQualities(_ steps: [CGFloat]) -> (CompressedImageResult, UIImage)? {
                    guard let lowestQ = steps.last else { return nil }
                    let lowestJpeg: Data? = autoreleasepool { rendered.jpegData(compressionQuality: lowestQ) }
                    guard let lowestJpeg else { return nil }
                    recordCandidate(lowestJpeg, quality: lowestQ)
                    guard lowestJpeg.count <= limitBytes else { return nil }

                    // Lowest quality fits: binary search [0 ..< count-1] for the highest quality that still fits.
                    var chosenData = lowestJpeg
                    var chosenQ = lowestQ
                    var low = 0
                    var high = steps.count - 2
                    while low <= high {
                        let mid = (low + high) / 2
                        let q = steps[mid]
                        let jpeg: Data? = autoreleasepool { rendered.jpegData(compressionQuality: q) }
                        if let jpeg {
                            recordCandidate(jpeg, quality: q)
                            if jpeg.count <= limitBytes {
                                chosenData = jpeg
                                chosenQ = q
                                high = mid - 1 // try even higher quality (smaller index)
                            } else {
                                low = mid + 1
                            }
                        } else {
                            low = mid + 1
                        }
                    }
                    return buildMatched(chosenData, quality: chosenQ)
                }

                if let hit = searchDescendingQualities(qualitySteps) {
                    return hit
                }

                if currentMaxSide <= 320 || round == 11 {
                    if let hit = searchDescendingQualities(fallbackQualitySteps) {
                        return hit
                    }
                }
                return nil
            }
            if let matched {
                return matched
            }

            currentMaxSide = max(240, (currentMaxSide * 0.85).rounded())
        }

        guard let finalData = bestData else { return nil }
        let origBytes = originalBytesHint > 0 ? originalBytesHint : max(firstEncodedBytes, finalData.count)
        let result = CompressedImageResult(
            data: finalData,
            originalBytes: origBytes,
            compressedBytes: finalData.count,
            width: bestWidth,
            height: bestHeight,
            quality: bestQuality
        )
        let preview = autoreleasepool { renderNormalized(image, maxSide: 480) }
        return (result, preview)
    }

    static func compressUnder2MBAsync(
        _ rawData: Data,
        maxBytes: Int = targetModelImageBytes,
        maxSide: CGFloat = maxSidePx
    ) async -> (result: CompressedImageResult, preview: UIImage)? {
        await Task.detached(priority: .userInitiated) {
            compressUnder2MB(rawData, maxBytes: maxBytes, maxSide: maxSide)
        }.value
    }

    static func compressImageUnder2MBAsync(
        _ image: UIImage,
        originalBytesHint: Int = 0,
        maxBytes: Int = targetModelImageBytes,
        maxSide: CGFloat = maxSidePx
    ) async -> (result: CompressedImageResult, preview: UIImage)? {
        await Task.detached(priority: .userInitiated) {
            compressImageUnder2MB(image, originalBytesHint: originalBytesHint, maxBytes: maxBytes, maxSide: maxSide)
        }.value
    }

    static func makePreviewThumbnail(from data: Data, maxSide: CGFloat = 480) async -> UIImage? {
        await Task.detached(priority: .userInitiated) {
            autoreleasepool {
                if let thumb = decodeDownsampledImage(from: data, maxPixelSize: maxSide) {
                    return thumb
                }
                guard let img = UIImage(data: data) else { return nil }
                return renderNormalized(img, maxSide: maxSide)
            }
        }.value
    }

    /// Orientation-safe, aspect-ratio-preserving render onto an opaque white canvas (prevents black PNG alpha).
    fileprivate nonisolated static func renderNormalized(_ image: UIImage, maxSide: CGFloat) -> UIImage {
        let w = image.size.width * image.scale
        let h = image.size.height * image.scale
        guard w > 0, h > 0 else { return image }
        let longest = max(w, h)
        let scale = min(1.0, maxSide / longest)
        let targetSize = CGSize(
            width: max(1, (w * scale).rounded()),
            height: max(1, (h * scale).rounded())
        )
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1.0
        format.opaque = true
        let renderer = UIGraphicsImageRenderer(size: targetSize, format: format)
        return renderer.image { ctx in
            UIColor.white.setFill()
            ctx.fill(CGRect(origin: .zero, size: targetSize))
            image.draw(in: CGRect(origin: .zero, size: targetSize))
        }
    }
    #endif
}

#if canImport(UIKit)
/// Reusable SwiftUI preview bar displaying compressed thumbnail, resolution, byte delta, crisp `≤ 2MB` badge, and remove CTA.
struct TCCompressedImagePreviewBar: View {
    let preview: UIImage
    let result: TCImageCompressor.CompressedImageResult
    var title: String? = nil
    var showRemoveButton: Bool = true
    let onRemove: () -> Void

    private let badgeGreen = Color(red: 0.086, green: 0.639, blue: 0.290) // #16A34A

    var body: some View {
        HStack(spacing: 10) {
            Image(uiImage: preview)
                .resizable()
                .scaledToFill()
                .frame(width: 48, height: 48)
                .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .stroke(Color(.separator).opacity(0.45), lineWidth: 0.75)
                )

            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 6) {
                    if let title, !title.isEmpty {
                        Text(title)
                            .font(.subheadline.weight(.medium))
                            .foregroundStyle(.primary)
                            .lineLimit(1)
                    } else {
                        Text(result.resolutionLabel)
                            .font(.subheadline.weight(.semibold).monospacedDigit())
                            .foregroundStyle(.primary)
                            .lineLimit(1)
                    }

                    HStack(spacing: 3) {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.system(size: 10, weight: .semibold))
                        Text(L10n("img.compress.badge"))
                            .font(.caption2.weight(.semibold))
                    }
                    .foregroundStyle(badgeGreen)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(badgeGreen.opacity(0.14), in: Capsule())
                }

                HStack(spacing: 6) {
                    if let title, !title.isEmpty {
                        Text(result.resolutionLabel)
                            .font(.caption.monospacedDigit())
                            .foregroundStyle(.secondary)
                        Text("·")
                            .font(.caption)
                            .foregroundStyle(.tertiary)
                    }
                    Text(result.sizeDeltaLabel)
                        .font(.caption.weight(.medium).monospacedDigit())
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }

            Spacer(minLength: 4)

            if showRemoveButton {
                Button(action: onRemove) {
                    Image(systemName: "xmark.circle.fill")
                        .font(.system(size: 20))
                        .foregroundStyle(.secondary)
                        .frame(width: 36, height: 36)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(L10n("img.compress.remove"))
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(Color(.secondarySystemGroupedBackground), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .stroke(Color(.separator).opacity(0.35), lineWidth: 0.75)
        )
        .accessibilityElement(children: .contain)
        .accessibilityLabel(
            L10n("img.compress.preview.a11y", String(result.width), String(result.height), result.sizeDeltaLabel)
        )
    }
}
#endif
#endif

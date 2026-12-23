// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "TeacherCopilot",
    platforms: [
        .iOS(.v17),
        .macOS(.v14)
    ],
    products: [
        .library(name: "TeacherCopilotCore", targets: ["TeacherCopilotCore"])
    ],
    targets: [
        .target(
            name: "TeacherCopilotCore",
            path: "Core"
        ),
        .testTarget(
            name: "TeacherCopilotTests",
            dependencies: ["TeacherCopilotCore"],
            path: "Tests/TeacherCopilotTests"
        )
    ]
)

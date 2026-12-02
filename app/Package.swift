// swift-tools-version: 5.10
import PackageDescription

let package = Package(
    name: "Stemz",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "Stemz", targets: ["Stemz"]),
        .library(name: "StemzCore", targets: ["StemzCore"]),
    ],
    targets: [
        // UI-free logic: manifest model, engine client, mixer rules, waveform peaks. Unit tested.
        .target(name: "StemzCore"),
        // SwiftUI application shell.
        .executableTarget(name: "Stemz", dependencies: ["StemzCore"]),
        .testTarget(name: "StemzCoreTests", dependencies: ["StemzCore"]),
    ]
)

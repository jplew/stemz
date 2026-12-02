// swift-tools-version: 5.10
import PackageDescription

let package = Package(
    name: "Channelz",
    platforms: [.macOS(.v14)],
    products: [
        .executable(name: "Channelz", targets: ["Channelz"]),
        .library(name: "ChannelzCore", targets: ["ChannelzCore"]),
    ],
    targets: [
        // UI-free logic: manifest model, engine client, mixer rules, waveform peaks. Unit tested.
        .target(name: "ChannelzCore"),
        // SwiftUI application shell.
        .executableTarget(name: "Channelz", dependencies: ["ChannelzCore"]),
        .testTarget(name: "ChannelzCoreTests", dependencies: ["ChannelzCore"]),
    ]
)

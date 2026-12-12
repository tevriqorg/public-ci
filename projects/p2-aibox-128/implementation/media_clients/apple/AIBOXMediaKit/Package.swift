// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "AIBOXMediaKit",
    platforms: [
        .macOS(.v14),
        .iOS(.v17)
    ],
    products: [
        .library(
            name: "AIBOXMediaKit",
            targets: ["AIBOXMediaKit"]
        )
    ],
    targets: [
        .target(
            name: "AIBOXMediaKit",
            path: "Sources/AIBOXMediaKit"
        )
    ]
)

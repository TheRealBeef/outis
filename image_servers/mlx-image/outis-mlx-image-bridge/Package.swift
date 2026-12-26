import PackageDescription

let package = Package(
    name: "outis-mlx-image-bridge",
    platforms: [.macOS(.v26)],
    products: [
        .executable(name: "outis-mlx-inpaint", targets: ["OutisMLXInpaint"]),
        .executable(name: "outis-mlx-colorize", targets: ["OutisMLXColorize"]),
    ],
    dependencies: [
        .package(url: "https://github.com/xocialize/mlx-lama-swift", branch: "main"),
        .package(url: "https://github.com/xocialize/mlx-ddcolor-swift", branch: "main"),
    ],
    targets: [
        .executableTarget(
            name: "OutisMLXInpaint",
            dependencies: [
                .product(name: "LaMa", package: "mlx-lama-swift"),
                .product(name: "MIGAN", package: "mlx-lama-swift"),
            ]
        ),
        .executableTarget(
            name: "OutisMLXColorize",
            dependencies: [
                .product(name: "DDColor", package: "mlx-ddcolor-swift"),
            ]
        ),
    ]
)

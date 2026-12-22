load("@build_bazel_rules_swift//swift:swift.bzl", "swift_library")

# What a person listens to, where the app shows it outside the section: under
# the name in a chat, beside the name in the list of chats, in the profile.
swift_library(
    name = "PlumaMusicListening",
    module_name = "PlumaMusicListening",
    srcs = glob([
        "Sources/**/*.swift",
    ]),
    copts = [
        "-warnings-as-errors",
    ],
    deps = [
        "//submodules/Display",
        "//submodules/SSignalKit/SwiftSignalKit",
        "//submodules/ComponentFlow",
        "//submodules/TelegramCore",
        "//submodules/TelegramPresentationData",
    ],
    visibility = [
        "//visibility:public",
    ],
)

load("@build_bazel_rules_swift//swift:swift.bzl", "swift_library")

# The messages of a chat with a track, an album or a playlist of the Music
# section, inside the bubbles of the app (ChatMessageBubbleItemNode depends on
# it).
swift_library(
    name = "PlumaMusicMessage",
    module_name = "PlumaMusicMessage",
    srcs = glob([
        "Sources/**/*.swift",
    ]),
    copts = [
        "-warnings-as-errors",
    ],
    deps = [
        "//submodules/AsyncDisplayKit",
        "//submodules/Display",
        "//submodules/SSignalKit/SwiftSignalKit",
        "//submodules/TelegramCore",
        "//submodules/TelegramPresentationData",
        "//submodules/AccountContext",
        "//submodules/PhotoResources",
        "//submodules/SemanticStatusNode",
        "//submodules/MediaPlayer:UniversalMediaPlayer",
        "//submodules/TelegramUI/Components/ChatControllerInteraction",
        "//submodules/TelegramUI/Components/Chat/ChatMessageDateAndStatusNode",
        "//submodules/TelegramUI/Components/Chat/ChatMessageBubbleContentNode",
        "//submodules/TelegramUI/Components/Chat/ChatMessageItemCommon",
        "//submodules/TelegramUI/Components/Chat/ChatMessageAttachedContentNode",
        "//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicPlayback",
        "//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicSupport",
    ],
    visibility = [
        "//visibility:public",
    ],
)

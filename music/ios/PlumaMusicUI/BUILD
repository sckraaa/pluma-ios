load("@build_bazel_rules_swift//swift:swift.bzl", "swift_library")

# The Music section of Pluma (ADR 0077 of the server repository): its screens,
# its player and its library. ci/patch.py copies this directory, from
# music/ios of pluma-ios, to submodules/TelegramUI/Components/PlumaMusic and
# makes it a dependency of TelegramUI, so that the app's build compiles it.
swift_library(
    name = "PlumaMusicUI",
    module_name = "PlumaMusicUI",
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
        "//submodules/ComponentFlow",
        "//submodules/AccountContext",
        "//submodules/AttachmentUI",
        "//submodules/TelegramCore",
        "//submodules/TelegramPresentationData",
        "//submodules/TelegramUIPreferences",
        "//submodules/TelegramStringFormatting",
        "//submodules/PresentationDataUtils",
        "//submodules/AlertUI",
        "//submodules/UndoUI",
        "//submodules/AvatarNode",
        "//submodules/PhotoResources",
        "//submodules/LocalizedPeerData",
        "//submodules/MediaPlayer:UniversalMediaPlayer",
        "//submodules/TelegramUI/Components/GlassBackgroundComponent",
        "//submodules/TelegramUI/Components/MediaManager/PeerMessagesMediaPlaylist",
        "//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicPlayback",
        "//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicSupport",
    ],
    visibility = [
        "//visibility:public",
    ],
)

load("@build_bazel_rules_swift//swift:swift.bzl", "swift_library")

# How a track of the Music section plays in the app's own player: what stands
# in its place while the server gets the recording ready, and the tracks of a
# chat's messages. The player's playlist of a chat (PeerMessagesMediaPlaylist,
# of upstream) depends on it, and the section's own queue.
swift_library(
    name = "PlumaMusicPlayback",
    module_name = "PlumaMusicPlayback",
    srcs = glob([
        "Sources/**/*.swift",
    ]),
    copts = [
        "-warnings-as-errors",
    ],
    deps = [
        "//submodules/SSignalKit/SwiftSignalKit",
        "//submodules/TelegramCore",
        "//submodules/AccountContext",
        "//submodules/MediaPlayer:UniversalMediaPlayer",
        "//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicSupport",
    ],
    visibility = [
        "//visibility:public",
    ],
)

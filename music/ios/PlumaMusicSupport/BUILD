load("@build_bazel_rules_swift//swift:swift.bzl", "swift_library")
load("@build_bazel_rules_apple//apple:ios.bzl", "ios_unit_test")
load("@build_bazel_rules_apple//apple/testing/default_runner:ios_test_runner.bzl", "ios_test_runner")

# What the Music section decides without a screen, a player or a server: the
# order of the queue, how long to wait for a recording, what to report of the
# playback, the shelves of the home screen. Its tests need no host app
# (Make.py test --target //submodules/TelegramUI/Components/PlumaMusic/PlumaMusicSupport:PlumaMusicSupportTests).
swift_library(
    name = "PlumaMusicSupport",
    module_name = "PlumaMusicSupport",
    srcs = glob([
        "Sources/**/*.swift",
    ]),
    copts = [
        "-warnings-as-errors",
    ],
    deps = [
        "//submodules/TelegramCore",
        "//submodules/TelegramUIPreferences",
    ],
    visibility = [
        "//visibility:public",
    ],
)

swift_library(
    name = "PlumaMusicSupportTestsLib",
    testonly = True,
    srcs = glob([
        "Tests/**/*.swift",
    ]),
    deps = [
        ":PlumaMusicSupport",
        "//submodules/TelegramCore",
        "//submodules/TelegramUIPreferences",
    ],
)

ios_test_runner(
    name = "PlumaMusicSupportTestRunner",
    device_type = "iPhone 17",
    os_version = "26.5",
)

ios_unit_test(
    name = "PlumaMusicSupportTests",
    minimum_os_version = "15.0",
    runner = ":PlumaMusicSupportTestRunner",
    deps = [
        ":PlumaMusicSupportTestsLib",
    ],
    visibility = [
        "//visibility:public",
    ],
)

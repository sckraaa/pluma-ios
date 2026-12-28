#!/usr/bin/env python3
"""Turns a checkout of TelegramMessenger/Telegram-iOS into the Pluma client.

Every change is an exact edit: the text it replaces must occur the expected
number of times, or the whole run fails. An upstream update that moves any
of these places stops the build here instead of producing a client that
talks to Telegram or does not sign in. After the edits the result is checked
again (no Telegram datacenter address or server key is left in the network
code).

The app's identity (bundle ID, api_id, api_hash, Team ID) is not an edit: it
goes to the build configuration that Telegram-iOS's Make.py reads
(--configurationPath), written here as build-system/pluma-configuration.json.

The brand: Pluma's images (rendered into brand/ios by brand/render.sh)
replace Telegram's, each upstream file checked by its SHA-256 first, and the
texts the user sees say Pluma where they said Telegram (the counts of the
pinned commit are part of the patch). The app's links use its own scheme,
plm://, not Telegram's tg://, and Settings > Devices links to Pluma's site
and web client, not to Telegram's clients. The default themes take the
palette "graphite and sage" instead of Telegram's blue; of the seven colours
Telegram gives users and chats by their id, blue is sage and cyan a teal.
The first page of the intro shows the mark writing itself, and the intro's
pages are laid out around it.
Settings no longer lead to Telegram's support, FAQ and feature channel.
The login code screens say where the code went: the person's other
sessions, the person's Telegram (with a button that opens it), or nowhere,
when the administrator issues it; none speaks of SMS or Telegram's support.

What App Store Connect warns about on upload is settled too: the app names
the purpose of background location, carries no Apple font, and gives Siri an
example phrase for every intent in every language.

The chat list's notice about contacts' birthdays opens the chat with the
contact instead of offering a Premium gift, which Pluma does not sell.

The context menu of an outgoing message shows when it was read without
Premium, which Pluma does not sell, and offers no Premium where it is hidden.

The tags of Saved Messages work without Premium, and a message takes as many
reactions, or tags in Saved Messages, as the server's limits allow.

Videos are encoded before sending at about twice Telegram's bitrate at every
quality the user can choose, and with better sound; so are round videos and
GIF files.

Every group call is end-to-end encrypted, as Telegram's conferences are, and
is joined as oneself; the client reports the state of its encryption to the
SFU. No RTMP stream, no live story and no recording of a call is offered.
The call screens are in the sage palette.
So are Premium's screens, badges, buttons and stars.

Large files come over HTTPS from the server's CDN when the server redirects
there; the key, the IV and the hashes come from the server over MTProto.

The schema has Pluma's own constructors of the Music section, and every process
of the app that connects declares the capability that brings them, once
PLUMA_MUSIC says that the app can show them.

Where the server's address is blocked, the app reaches it through an edge,
a WebSocket in TLS through a CDN (PLUMA_EDGE_WS_URLS and the server's
pluma_edge).

Standard library only, so the CI and a developer machine run it as is.
"""

import argparse
import base64
import hashlib
import ipaddress
import json
import pathlib
import re
import sys
import textwrap

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import music as music_catalog  # noqa: E402
import music_schema  # noqa: E402

# The targets of the app, as Make.py names their provisioning profiles
# (build-system/Make/BuildConfiguration.py): bundle ID suffix, profile name,
# and the suffix of the secret that holds the profile (README, Signing).
TARGETS = (
    ("", "Telegram", "MAIN"),
    (".Share", "Share", "SHARE"),
    (".NotificationService", "NotificationService", "NOTIFICATION_SERVICE"),
    (".NotificationContent", "NotificationContent", "NOTIFICATION_CONTENT"),
    (".Widget", "Widget", "WIDGET"),
    (".SiriIntents", "Intents", "SIRI_INTENTS"),
    (".BroadcastUpload", "BroadcastUpload", "BROADCAST_UPLOAD"),
)

# Telegram's own server keys (production, test) with the fingerprints the
# server announces for them, and the key Telegram signs its backup address
# records with. None of them may survive the patch.
TELEGRAM_FINGERPRINTS = (0xD09D1D85DE64FD85, 0xB25898DF208D2603)
TELEGRAM_KEY_LINES = (
    "MIIBCgKCAQEA6LszBcC1LGzyr992NzE0ieY+BSaOW622Aa9Bd4ZHLl+TuFQ4lo4g",
    "MIIBCgKCAQEAyMEdY1aR+sCR3ZSJrtztKTKqigvO/vBfqACJLZtS7QMgCGXJ6XIR",
    "MIIBCgKCAQEAyr+18Rex2ohtVy8sroGPBwXD3DOoKCSpjDqYoXgCqB7ioln4eDCF",
)

# Telegram's address ranges (core.telegram.org/resources/cidr.txt) and the
# one seed address outside them.
TELEGRAM_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "91.108.56.0/22", "91.108.4.0/22", "91.108.8.0/22", "91.108.16.0/22", "91.108.12.0/22",
    "149.154.160.0/20", "91.105.192.0/23", "91.108.20.0/22", "185.76.151.0/24",
    "2001:b28:f23d::/48", "2001:b28:f23f::/48", "2001:67c:4e8::/48", "2001:b28:f23c::/48", "2a0a:f280::/32",
    "95.161.76.100/32",
))

# The MTProto engine of a build: MtProtoKit, which the edits below are for: the
# paths, the edges and the CDN are in its connections. Upstream runs the Rust
# engine of third-party/mtproto-engine by default from 13.5; it connects by
# itself, past all of them. A choice in Debug Settings and the server's
# mtproto_engine_rust_disabled work as upstream.
NETWORK_ENGINE = "submodules/TelegramCore/Sources/SyncCore/SyncCore_NetworkEngineSettings.swift"
NETWORK_ENGINE_DEFAULT_OLD = "        return NetworkEngineSettings(engine: .rust)\n"
NETWORK_ENGINE_DEFAULT = ("        // pluma: MtProtoKit, which reaches the server over Pluma's paths and edges.\n"
                          "        return NetworkEngineSettings(engine: .mtProtoKit)\n")

# Where the network code lives: what verify() scans (without the unit tests,
# which are not in the app and carry Telegram's addresses as fixtures).
NETWORK_DIRS = ("submodules/MtProtoKit", "submodules/TelegramCore/Sources", "submodules/TelegramVoip/Sources")
# The headers MtProtoKit's own include, for the check that compiles the paths (task 113).
MT_DEPENDENCY_HEADERS = "submodules/EncryptionProvider/PublicHeaders"

NETWORK = "submodules/TelegramCore/Sources/Network/Network.swift"
ACCOUNT = "submodules/TelegramCore/Sources/Account/Account.swift"
SERIALIZATION = "submodules/TelegramCore/Sources/State/Serialization.swift"
AUTH_KEYS = "submodules/MtProtoKit/Sources/MTDatacenterAuthMessageService.m"
ENCRYPTION = "submodules/MtProtoKit/Sources/MTEncryption.m"
BACKUP = "submodules/MtProtoKit/Sources/MTBackupAddressSignals.m"
DNS = "submodules/MtProtoKit/Sources/MTDNS.m"
CALLS = "submodules/TelegramVoip/Sources/OngoingCallContext.swift"
APP_BUILD = "Telegram/BUILD"
APP_DELEGATE = "submodules/TelegramUI/Sources/AppDelegate.swift"
INTRO_ANIMATIONS = "submodules/RMIntro/Sources/core/animations.c"
INTRO_CONTROLLER = "submodules/RMIntro/Sources/platform/ios/RMIntroViewController.m"
INTRO_HEADER = "submodules/RMIntro/PublicHeaders/RMIntro/RMIntroViewController.h"
# Where the intro makes the textures of its GL view from its images.
INTRO_TEXTURES = "submodules/RMIntro/Sources/platform/ios/texture_helper.m"
# The intro's screen in the sign-in flow, which hosts RMIntroViewController.
INTRO_SPLASH = "submodules/AuthorizationUI/Sources/AuthorizationSequenceSplashController.swift"
DAY_THEME = "submodules/TelegramPresentationData/Sources/DefaultDayPresentationTheme.swift"
DARK_THEME = "submodules/TelegramPresentationData/Sources/DefaultDarkPresentationTheme.swift"
PRESENTATION_DATA = "submodules/TelegramPresentationData/Sources/PresentationData.swift"
THEME_SETTINGS = "submodules/TelegramUIPreferences/Sources/PresentationThemeSettings.swift"
LEGACY_COLORS = "submodules/LegacyComponents/Sources/TGColor.m"
AVATAR_NODE = "submodules/AvatarNode/Sources/AvatarNode.swift"
# The gradients of the letter avatars, for the app and its extensions.
AVATAR_COLORS = "submodules/AvatarPlaceholderColors/Sources/AvatarPlaceholderColors.swift"
# People's identity colours: the name colours, those TelegramCore takes for
# the server's colours 0-6, and the copies of the letter avatars' gradients.
PEER_NAME_COLORS = "submodules/AccountContext/Sources/PeerNameColors.swift"
PEER_COLOR_UPDATES = "submodules/TelegramCore/Sources/State/ManagedPeerColorUpdates.swift"
NOTIFICATION_AVATARS = "Telegram/NotificationService/Sources/NotificationService.swift"
WIDGET_AVATARS = "Telegram/WidgetKitWidget/PeerNode.swift"
INTENT_AVATARS = "Telegram/SiriIntents/IntentHandler.swift"
LIVE_STREAM_AVATARS = "submodules/TelegramUI/Components/Stories/StoryContainerScreen/Sources/LiveChatReactionStreamView.swift"
SETTINGS_ITEMS = "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoSettingsItems.swift"
SETTINGS_SEARCH = "submodules/SettingsUI/Sources/Search/SettingsSearchableItems.swift"
CRASH_REPORTS = "submodules/DebugSettingsUI/Sources/CrashReportsController.swift"
# The birthday notice of the chat list: what a tap does, its text, its close.
CHAT_LIST = "submodules/ChatListUI/Sources/ChatListControllerNode.swift"
# The screen of chats upstream opens by default from 13.5 on; the one above is
# left for its killswitch.
CHAT_LIST_V2 = "submodules/TelegramUI/Components/ChatList/ChatListV2Screen/Sources/ChatListV2ScreenFolders.swift"
CHAT_LIST_NOTICE = "submodules/TelegramUI/Components/ChatList/ChatListHeaderNoticeComponent/Sources/ChatListNoticeItem.swift"
CHAT_LIST_PANELS = "submodules/TelegramUI/Components/GlobalControlPanelsContext/Sources/GlobalControlPanelsContext.swift"
# The birthday row of a contact's profile.
PROFILE_ITEMS = "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoProfileItems.swift"
# The read date of an outgoing message in its context menu.
CONTEXT_MENUS = "submodules/TelegramUI/Sources/ChatInterfaceStateContextMenus.swift"
# The cleanup of account directories at launch (task 080).
ACCOUNT_MANAGER = "submodules/TelegramCore/Sources/Account/AccountManager.swift"
# The params of initConnection (task 107: pluma_cdn).
BUILD_CONFIG = "submodules/BuildConfig/Sources/BuildConfig.m"
# The tags of Saved Messages: the flag of the chat's state, the gates that
# check Premium (a tap on a tag, its context menu, the tag bar of a message's
# context menu, the panel of tags over the chat and when it shows), and the
# number of reactions a message takes.
CHAT_STATE = "submodules/ChatPresentationInterfaceState/Sources/ChatPresentationInterfaceState.swift"
CHAT_CONTROLLER = "submodules/TelegramUI/Sources/ChatController.swift"
TAG_CONTEXT_MENU = "submodules/TelegramUI/Sources/ChatControllerOpenMessageReactionContextMenu.swift"
MESSAGE_CONTEXT_MENU = "submodules/TelegramUI/Sources/Chat/ChatControllerOpenMessageContextMenu.swift"
TAG_PANEL = "submodules/TelegramUI/Sources/ChatSearchTitleAccessoryPanelNode.swift"
TITLE_PANELS = "submodules/TelegramUI/Sources/ChatInterfaceTitlePanelNodes.swift"
MESSAGE_REACTIONS = "submodules/TelegramCore/Sources/State/MessageReactions.swift"
MEDIA_FILE = "submodules/TelegramCore/Sources/SyncCore/SyncCore_TelegramMediaFile.swift"
SEARCH_STICKERS = "submodules/TelegramCore/Sources/TelegramEngine/Stickers/SearchStickers.swift"
ENTITY_KEYBOARD_INPUT = "submodules/TelegramUI/Components/ChatEntityKeyboardInputNode/Sources/ChatEntityKeyboardInputNode.swift"
ENTITY_KEYBOARD_SIGNALS = "submodules/TelegramUI/Components/EntityKeyboard/Sources/EmojiPagerContentSignals.swift"
STICKER_PACK_SCREEN = "submodules/StickerPackPreviewUI/Sources/StickerPackScreen.swift"
# The update screen (TelegramUpdateUI); AppUpdate.swift and
# MTApiEnvironment.m are in NETWORK_DIRS.
UPDATE_INFO = "submodules/TelegramUpdateUI/Sources/UpdateInfoController.swift"
# What a video is encoded at before sending: the two preset tables, the
# recorder of round videos, GIF files.
VIDEO_PRESETS_LEGACY = "submodules/LegacyComponents/Sources/TGMediaVideoConverter.m"
VIDEO_PRESETS = "submodules/TelegramUI/Components/MediaEditor/Sources/MediaEditorValues.swift"
ROUND_VIDEO_RECORDER = "submodules/Camera/CameraLegacy/Sources/CameraOutput.swift"
ROUND_VIDEO_RECORDER_NEO = "submodules/Camera/CameraNeo/Sources/VideoRecorder.swift"
GIF_CONVERTER = "submodules/LegacyComponents/Sources/TGGifConverter.m"
# The quality an edited video is sent at when none was chosen.
VIDEO_FETCH = "submodules/TelegramUI/Components/Resources/FetchVideoMediaResource/Sources/FetchVideoMediaResource.swift"
# The gallery of the chat media editor: a trim reaches what is sent.
CHAT_EDITOR_VIDEO = "submodules/TelegramUI/Components/ChatMediaEditorScreen/Sources/ChatMediaEditorScreenVideo.swift"
# Night without bubbles: its accent, and the colour of the send button.
MAKE_THEME = "submodules/TelegramPresentationData/Sources/MakePresentationTheme.swift"
SEND_BUTTON = "submodules/TelegramUI/Components/Chat/ChatTextInputActionButtonsNode/Sources/ChatTextInputActionButtonsNode.swift"
# The media editors' send and done buttons, Telegram's blue in any theme.
CHAT_EDITOR_CONTROLS = "submodules/TelegramUI/Components/ChatMediaEditorScreen/Sources/ChatMediaEditorBottomControlsComponent.swift"
CHAT_EDITOR_COVER = "submodules/TelegramUI/Components/ChatMediaEditorScreen/Sources/ChatMediaEditorCover.swift"
MEDIA_EDITOR = "submodules/TelegramUI/Components/MediaEditorScreen/Sources/MediaEditorScreen.swift"
MEDIA_TOOLS = "submodules/TelegramUI/Components/MediaEditorScreen/Sources/MediaToolsScreen.swift"
DRAWING_SCREEN = "submodules/DrawingUI/Sources/DrawingScreen.swift"
PICKER_TOOLBAR = "submodules/MediaPickerUI/Sources/MediaPickerPhotoToolbarView.swift"
# The captions of a story's speech.
STORY_CAPTIONS = "submodules/TelegramUI/Components/MediaEditorScreen/Sources/CaptionsEditScreen.swift"
# (file, how many times upstream writes the blue).
MEDIA_EDITOR_ACCENTS = ((CHAT_EDITOR_CONTROLS, 1), (CHAT_EDITOR_COVER, 1), (MEDIA_EDITOR, 4), (MEDIA_TOOLS, 1),
                        (DRAWING_SCREEN, 2), (PICKER_TOOLBAR, 1), (STORY_CAPTIONS, 1))
# Sections that Pluma's server does not serve and that a client without
# the server's app config key does not show (wallet_available, news_feed,
# agent_bot_ids):
# (file, the upstream text that decides).
WALLET_CONFIGURATION = "submodules/WalletContext/Sources/WalletContext.swift"
NEWS_CONFIGURATION = "submodules/TelegramUI/Components/News/NewsFeedSupport/Sources/NewsFeedConfiguration.swift"
AGENT_CONFIGURATION = "submodules/AccountContext/Sources/AgentChat.swift"
OFF_BY_SERVER = (
    (WALLET_CONFIGURATION, "    public static var defaultValue: WalletConfiguration {\n        return WalletConfiguration(\n            isAvailable: false,\n"),
    (WALLET_CONFIGURATION, 'let isAvailable = appConfiguration.data?["wallet_available"] as? Bool ?? self.defaultValue.isAvailable\n'),
    (SETTINGS_ITEMS, "        if WalletConfiguration.with(appConfiguration: context.currentAppConfiguration.with { $0 }).isAvailable {\n"),
    (NEWS_CONFIGURATION, "    case .disabled, nil:\n        return false\n"),
    (NEWS_CONFIGURATION, 'public let newsFeedAppConfigurationKey = "news_feed"\n'),
    (AGENT_CONFIGURATION, 'guard peerId.namespace == Namespaces.Peer.CloudUser, let data = appConfiguration.data, let botIds = data["agent_bot_ids"] as? [Any] else {\n'),
)
# tgcalls, a submodule of upstream's at the commit the checkout pins: the
# engine of 1:1 calls and the camera of every call.
TGCALLS = "submodules/TgVoipWebrtc/tgcalls"
TGCALLS_URL = "https://github.com/TelegramMessenger/tgcalls.git"
CALL_ENGINE = TGCALLS + "/tgcalls/v2/InstanceV2Impl.cpp"
CALL_CAPTURE = TGCALLS + "/tgcalls/VideoCaptureInterfaceImpl.cpp"
CALL_CAPTURE_HEADER = TGCALLS + "/tgcalls/VideoCaptureInterfaceImpl.h"
MAKE = "build-system/Make/Make.py"
BUILD_CONFIGURATION = "build-system/Make/BuildConfiguration.py"
VERSIONS = "versions.json"
BAZELRC = ".bazelrc"

# Written by the patch.
CONFIGURATION = "build-system/pluma-configuration.json"
PLUMA_BAZELRC = "pluma.bazelrc"

# Pluma's images, rendered by brand/render.sh under the upstream paths of the
# files they replace, and the SHA-256 of each of those files in the pinned
# commit.
BRAND = pathlib.Path(__file__).resolve().parent.parent / "brand" / "ios"
APP_ICON = "Telegram/Telegram-iOS/Telegram.icon"
INTRO_RESOURCES = "Telegram/Telegram-iOS/Resources/intro"
BRAND_REPLACED = {
    # The app icon (Icon Composer) and the alternate icon the app counts as
    # its default one.
    f"{APP_ICON}/icon.json": "cf7c84b1ceef48a16c9ea2c193428417f99b80258752d7fcc14914f6b0ca4c89",
    "Telegram/Telegram-iOS/BlueIcon.alticon/BlueIcon@2x.png": "a2f7b28961cbf6fa0a46b970a8f928f057784619d51a555a76af95d5fcf1e049",
    "Telegram/Telegram-iOS/BlueIcon.alticon/BlueIcon@3x.png": "93510b572e0aa62f2d919147abe61511121d6b22048d9123ca49951d72097eaa",
    "Telegram/Telegram-iOS/BlueIcon.alticon/BlueIconIpad.png": "0df79fe993096053534a6b8e29564d5ca45e5dfed3b08efc13b46f88498d4d30",
    "Telegram/Telegram-iOS/BlueIcon.alticon/BlueIconIpad@2x.png": "e0512a4bc616c30db3cd45f2d0f5f9cc2daa59e6629e1715b2c966e3d1cab852",
    "Telegram/Telegram-iOS/BlueIcon.alticon/BlueIconLargeIpad@2x.png": "c1ad8db762259527ff8b2d787196010bec2584ca6a5e906da2138b43f7940050",
    "Telegram/Telegram-iOS/BlueIcon.alticon/BlueNotificationIcon.png": "5efeec2428e5cb6e7c2094b23ac6b2a095610e10175436d72235862796ab64b3",
    "Telegram/Telegram-iOS/BlueIcon.alticon/BlueNotificationIcon@2x.png": "1ef3dc249a9fef7b0adfec5c9c9afbaf49d66f3f7d0520908cfb4da25aa73565",
    "Telegram/Telegram-iOS/BlueIcon.alticon/BlueNotificationIcon@3x.png": "a4997112e7808dd56e58f1e8eb05a4fdb203ce2021ca0070296a631e0534b3e1",
    # The home screen quick action and the context menu item of the app.
    "Telegram/Telegram-iOS/Icons.xcassets/Shortcuts/AppIcon.imageset/tlogo_24.pdf": "787186461237a57b6a8406d61f8e34a16e0fe852b412cb7d727823ea956fea3b",
    "submodules/TelegramUI/Images.xcassets/Chat/Context Menu/Telegram.imageset/tlogo_24.pdf": "787186461237a57b6a8406d61f8e34a16e0fe852b412cb7d727823ea956fea3b",
    # Calls: the call screen title and CallKit's button of the app.
    "submodules/TelegramUI/Images.xcassets/Call/CallTitleLogo.imageset/ic_calls_tlogo.pdf": "a2a9c3cb4b640df4dd49f76edae8ede35b2454a880756d37b7725cc06131ac2a",
    "submodules/TelegramUI/Images.xcassets/Call/CallKitLogo.imageset/CallKitLogo@2x.png": "ad30551081c7852c8d0776360fbb30fed0ca21ef96a08b84c7bc09bac342f4ff",
    "submodules/TelegramUI/Images.xcassets/Call/CallKitLogo.imageset/CallKitLogo@3x.png": "d3f5692599ba33a620ee3a576d3dce76b8587fa4ca048fb2a017ffd14766f8ee",
    # The logos of the QR codes, still and animated.
    "submodules/TelegramUI/Images.xcassets/Chat/Links/QrLogo.imageset/ic_qrlogo.pdf": "7c70dc0384fa389e83ec8258c17c72fa9440927835ae82684fece7883686e59f",
    "submodules/TelegramUI/Images.xcassets/Share/QrPlaneIcon.imageset/ic_qrlogo.pdf": "b1360bb26ad4df49470c1fd27c2238b68d390db8ad8bc4a67d0dd00b4f893b71",
    "Telegram/Telegram-iOS/Resources/PlaneLogo.tgs": "d13203f9221c5dfd0a4a34a835f7f7d5b53e90276077998b9784299c914995e4",
    "Telegram/Telegram-iOS/Resources/PlaneLogoPlain.tgs": "486cbe566d05f023f3c72ec00b55f921deb1f7aed2efb630fe717425e2d98d0a",
    # The laptop of Settings > Devices (the header of RecentSessionsController),
    # copied from brand/pluma-devices.tgs: the plane on its lid and in its QR
    # code is the mark.
    "Telegram/Telegram-iOS/Resources/Devices.tgs": "9abb2d5dbd4ac7d2a83722b4871b6be03f76605d1594bcb5b17204ec8e4285fe",
    # The badge of a message or block the app cannot show.
    "submodules/TelegramUI/Images.xcassets/Chat/Message/UnsupportedIcon.imageset/logo.pdf": "3fa116c1bf4e112e72450eef0430d7d105c35424cc867406348a006fc099faa5",
    # The textures of the intro's first page, the sphere and the plane around
    # it: transparent, as the page's mark is a view of its own (brand/render.sh).
    # The intro fills the sphere's with its background colour, so the sphere
    # stays a square of that colour, which the first page needs (INTRO_SPHERE_MASK).
    f"{INTRO_RESOURCES}/telegram_sphere@2x.png": "621831c454689762c79c80083f797352aa420c488c19ba924da006ab533dd0bb",
    f"{INTRO_RESOURCES}/telegram_plane1@2x.png": "c28d4e5438f3a10fa1df725764b4bc897af475983070aaf08df1b631334a10a1",
}
# Pluma's files that upstream does not have: the layers of the app icon, the
# title of the intro's first page, the wordmark, and the page's mark writing
# itself (a Lottie animation, brand/mark_write.py). Then the layers of
# Telegram's icon that go.
INTRO_MARK = f"{INTRO_RESOURCES}/pluma_mark_write.json"
BRAND_ADDED = (tuple(f"{APP_ICON}/Assets/{n}.png" for n in ("Feather1", "Feather2", "Feather3", "Ring"))
               + tuple(f"{INTRO_RESOURCES}/pluma_wordmark@{s}x.png" for s in (2, 3)) + (INTRO_MARK,))
BRAND_REMOVED = {
    f"{APP_ICON}/Assets/Oval.svg": "30b7245c9edef107ea7520cdd958246fcc771fa0872bb2f6cd13ab2dc11cfffd",
    f"{APP_ICON}/Assets/Plane.svg": "f4da98d58f274a9d95d491badd14afafa378f335a0bd2b496db83836e21f15e8",
}

# The built-in English strings: the interface (the generated
# PresentationStrings) and the texts of the push notifications.
STRINGS = "Telegram/Telegram-iOS/en.lproj/Localizable.strings"
# The permission prompts and, for two languages, the name under the icon:
# the name of Telegram in each language's InfoPlist.strings and how many times
# the pinned commit has it.
INFOPLIST_STRINGS = "Telegram/Telegram-iOS/{}.lproj/InfoPlist.strings"
INFOPLIST_NAMES = {
    "ar": {"\u062a\u064a\u0644\u064a\u062c\u0631\u0627\u0645": 7},  # تيليجرام, also under the icon
    "be": {"Telegram": 4},
    "ca": {"Telegram": 4},
    "de": {"Telegram": 4},
    "en": {"Telegram": 4},
    "es": {"Telegram": 4},
    "fa": {"\u062a\u0644\u06af\u0631\u0627\u0645": 4},  # تلگرام
    "fr": {"Telegram": 5},
    "id": {"Telegram": 4},
    "it": {"Telegram": 4},
    # 텔레그램, also under the icon; with the subject particle 이, which is 가
    # after a vowel.
    "ko": {"Telegram": 2, "\ud154\ub808\uadf8\ub7a8\uc774": 2, "\ud154\ub808\uadf8\ub7a8": 1},
    "ms": {"Telegram": 4},
    "nl": {"Telegram": 4},
    "pl": {"Telegram": 4},
    "pt": {"Telegram": 4},
    "ru": {"Telegram": 2},
    "tr": {"Telegram": 4},
    "uk": {"Telegram": 4},
    "uz": {"Telegram": 4},
}
KOREAN_SUBJECT = ("\ud154\ub808\uadf8\ub7a8\uc774", "\uac00")
# The name in source code: (file, text, how many times). {name} is the app's.
CODE_NAMES = (
    # The album the app saves photos and videos to.
    ("submodules/TelegramUI/Sources/StoreDownloadedMedia.swift",
     '        let albumName = "{name}"\n', 1),
    # The widget of a passcode-locked app.
    ("submodules/WidgetItems/Sources/WidgetItems.swift",
     'generalLockedText: "Open {name} and enter passcode to edit widget.",', 1),
    ("Telegram/SiriIntents/IntentHandler.swift",
     'NSLocalizedDescriptionKey: "Open {name} and enter passcode to edit widget."', 1),
    # The service account 777000 until the server's data arrives.
    ("submodules/TelegramCore/Sources/State/Sync/UpdateInterpreter+Messages.swift",
     'firstName: "{name} Notifications"', 1),
    # The e-mail about a login code that does not arrive.
    ("submodules/AuthorizationUI/Sources/AuthorizationSequenceController.swift",
     'emailBody.append("{name}: \\(appVersion)\\n")', 1),
    # Crash Logs, which the settings search finds: sharing a log needs an account.
    (CRASH_REPORTS, '"Sign in to a {name} account to share this log."', 1),
    # The label of the app's entry in a contact of the address book, written
    # and read back: Telegram installed on the same phone writes its own.
    ("submodules/AccountContext/Sources/DeviceContactData.swift",
     'self.init(label: "{name}", value: "\\(phonebookUsernamePrefix)', 1),
    ("submodules/TelegramUI/Sources/DeviceContactDataManager.swift",
     'if address.label == "{name}", let peerId = parseAppSpecificContactReference(', 3),
    ("Telegram/SiriIntents/IntentContacts.swift",
     'if address.label == "{name}", let peerId = parseAppSpecificContactReference(', 1),
)

# The links the app makes with Telegram's scheme tg://, which Pluma's replaces:
# (file, text with {scheme}, how many times).
SETTINGS_V2 = "submodules/TelegramUI/Components/PeerInfo/ProfileScreen/Sources/Settings/"
SCHEME_LINKS = (
    # The QR code of a sign-in on another device, and what the scanner of
    # another device accepts: only Pluma's codes sign in to Pluma.
    ("submodules/AuthorizationUI/Sources/AuthorizationSequencePhoneEntryControllerNode.swift",
     'let urlString = "{scheme}://login?token=\\(tokenString)"', 1),
    ("submodules/QrCodeUI/Sources/QrCodeScanScreen.swift",
     'filteredCodes = codes.filter { $0.message.hasPrefix("{scheme}://") }', 1),
    # The QR code of a proxy (the phone's camera opens it in the app).
    ("submodules/QrCodeUI/Sources/QrCodeScreen.swift", ': "{scheme}://proxy")?server=', 1),
    ("submodules/QrCodeUI/Sources/QrCodeScreen.swift", ': "{scheme}://socks")?server=', 1),
    # The link a settings search result copies.
    ("submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoScreen.swift",
     'let link = "{scheme}://settings/\\(item.id)"', 1),
    (SETTINGS_V2 + "SettingsSearch.swift", 'let link = "{scheme}://settings/\\(item.id)"', 1),
    # Links that open the app from outside: after a chat import, and from the
    # share extension (its scheme, and the story it hands over).
    ("submodules/ChatImportUI/Sources/ChatImportActivityScreen.swift",
     'let url = URL(string: "{scheme}://localpeer?id=\\(controller.peerId.toInt64())")!', 1),
    ("submodules/TelegramUI/Components/ShareExtensionContext/Sources/ShareExtensionContext.swift",
     'appSpecificScheme: "{scheme}", openUrl:', 1),
    ("submodules/TelegramUI/Components/ShareExtensionContext/Sources/ShareExtensionContext.swift",
     'self.openUrl("{scheme}://shareStory?session=\\(sessionId)")', 1),
)
SCHEME_TEXT = '"SocksProxySetup.QrCode.TgLink" = "{scheme}:// link";'
# Links the app reads: proxies, sticker sets, wallpapers and ads given as
# links take the app's own scheme as well as tg:// (OpenUrl.swift does so for
# every link already).
URL_HANDLING = "submodules/UrlHandling/Sources/UrlHandling.swift"
URL_HANDLING_TG = 'if let parsedUrl = URL(string: url), parsedUrl.scheme == "tg", let host = parsedUrl.host,'
URL_HANDLING_OWN = ('if let parsedUrl = URL(string: url), parsedUrl.scheme == "tg" || parsedUrl.scheme == '
                    'sharedContext.applicationBindings.appSpecificScheme, let host = parsedUrl.host,')

# Settings > Devices: the links of its header ("Link Pluma Desktop or Pluma
# Web by scanning a QR code", AuthSessions.HeaderInfo) open Pluma's site and
# its web client instead of Telegram's, as in the Android client (the owner's
# decision): (file, text with {url}, Telegram's URL, Pluma's, how many
# times). The screen's "Learn More" (openOtherAppsUrl, telegram.org/apps)
# stays.
SESSIONS = "submodules/SettingsUI/Sources/Privacy and Security/Recent Sessions/RecentSessionsController.swift"
# The QR scanner opened from that screen ("Link Desktop Device") names and
# opens the same two sites under its viewfinder.
QR_SCAN = "submodules/QrCodeUI/Sources/QrCodeScanScreen.swift"
CLIENT_LINKS = (
    (SESSIONS, '    }, openDesktopLink: {\n'
               '        context.sharedContext.openExternalUrl(context: context, urlContext: .generic, url: "{url}", ',
     "https://getdesktop.telegram.org", "https://pluma.chat/", 1),
    (SESSIONS, '    }, openWebLink: {\n'
               '        context.sharedContext.openExternalUrl(context: context, urlContext: .generic, url: "{url}", ',
     "https://web.telegram.org", "https://web.pluma.chat/", 1),
    (QR_SCAN, '                                    case "desktop":\n'
              '                                        self.context.sharedContext.openExternalUrl(context: self.context, urlContext: .generic, url: "{url}", ',
     "https://getdesktop.telegram.org", "https://pluma.chat/", 1),
    (QR_SCAN, '                                    case "web":\n'
              '                                        self.context.sharedContext.openExternalUrl(context: self.context, urlContext: .generic, url: "{url}", ',
     "https://web.telegram.org", "https://web.pluma.chat/", 1),
)
# The text of the scanner that names those sites, by key, in the only
# language the app bundles (en.lproj): (file, entry, Pluma's entry, how many).
CLIENT_TEXTS = (
    (STRINGS,
     '"AuthSessions.AddDevice.ScanInstallInfo" = "Go to [getdesktop.telegram.org](desktop) or '
     '[web.telegram.org](web) to get the QR code";',
     '"AuthSessions.AddDevice.ScanInstallInfo" = "Go to [pluma.chat](desktop) or '
     '[web.pluma.chat](web) to get the QR code";', 1),
)
# tg:// literals and Telegram's hosts that stay in the app's code: (file, how many
# times). The tg:// ones are not links the app makes for people (those are in
# SCHEME_LINKS) but what it reads: prefixes of messages, the fallback markers
# of custom emoji, mentions and dates, and Telegram's privacy settings, which
# the login code screen opens in the Telegram app (patch_login_codes); the hosts
# are the lists of link parsers, the terms, the privacy policy and the FAQ
# (README, Links). A new one means a new place to decide about, so verify stops
# on it.
KEPT_TG_LINKS = {
    "Telegram/WatchApp/tgwatch Watch App/Auth/QrLoginView.swift": 1,
    "submodules/AuthorizationUI/Sources/AuthorizationSequenceCodeEntryControllerNode.swift": 1,
    "submodules/BrowserUI/Sources/BrowserWebContent.swift": 3,
    "submodules/ChatListUI/Sources/ChatListController.swift": 1,
    "submodules/Pasteboard/Sources/Pasteboard.swift": 1,
    "submodules/PremiumUI/Sources/PremiumIntroScreen.swift": 1,
    "submodules/TelegramUI/Components/Chat/ChatMessageItemView/Sources/ChatMessageItemView.swift": 1,
    "submodules/TelegramUI/Components/Chat/ChatTextInputPanelNode/Sources/ChatTextInputPanelNode.swift": 1,
    "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoScreenSettingsActions.swift": 1,
    "submodules/TelegramUI/Components/PeerInfo/ProfileScreen/Sources/Settings/SettingsActions.swift": 1,
    "submodules/TelegramUI/Components/RichTextEditor/Sources/RichTextEditorCore/Serialization/RTFImport.swift": 1,
    "submodules/TelegramUI/Components/RichTextEditor/Sources/RichTextEditorUIKit/Canvas/RTFConversion.swift": 1,
    "submodules/TelegramUI/Sources/ChatPinnedMessageTitlePanelNode.swift": 2,
    "submodules/TextFormat/Sources/CustomEmojiMarkdownMarker.swift": 2,
    "submodules/TextFormat/Sources/MentionDateMarkers.swift": 4,
    "submodules/UrlWhitelist/Sources/UrlWhitelist.swift": 2,
}
KEPT_TELEGRAM_SITES = {
    "Telegram/NotificationService/Sources/NotificationMediaAttachment.swift": 1,
    "Telegram/NotificationService/Sources/NotificationRecipientAccount.swift": 1,
    "Telegram/NotificationService/Sources/NotificationService.swift": 1,
    "Telegram/SiriIntents/MessageSearchScope.swift": 1,
    "Telegram/Watch/Extension/TGMessageViewController.m": 1,
    "Telegram/Watch/Extension/TGNeoConversationController.m": 1,
    "Telegram/WatchApp/Packages/TDShim/Sources/TDShim/Generated/API/TDLibApi.swift": 4,
    "Telegram/WatchApp/Packages/TDShim/Sources/TDShim/Generated/Models/GetOption.swift": 1,
    "Telegram/WatchApp/Packages/TDShim/Sources/TDShim/Generated/Models/PhotoSize.swift": 1,
    "Telegram/WatchApp/Packages/TDShim/Sources/TDShim/Generated/Models/SetOption.swift": 1,
    "Telegram/WatchApp/Packages/TDShim/Sources/TDShim/Generated/Models/UserType.swift": 2,
    "Telegram/WatchApp/Packages/TDShim/Sources/TDShim/Transport/TDLibClientManager.swift": 2,
    "submodules/BotPaymentsUI/Sources/BotCheckoutWebInteractionControllerNode.swift": 1,
    "submodules/BrowserUI/Sources/BrowserAddressListComponent.swift": 2,
    "submodules/ChatListUI/Sources/ChatListSearchListPaneNode.swift": 2,
    "submodules/ContactListUI/Sources/ContactsController.swift": 1,
    "submodules/InstantPageCache/Sources/CachedInternalInstantPages.swift": 4,
    "submodules/LanguageLinkPreviewUI/Sources/LanguageLinkPreviewController.swift": 1,
    "submodules/LegacyMediaPickerUI/Sources/LegacyMediaPickers.swift": 1,
    "submodules/MtProtoKit/PublicHeaders/MtProtoKit/MTQuickAck.h": 1,
    "submodules/MtProtoKit/Sources/MTDNS.m": 1,
    "submodules/MtProtoKit/Sources/MTDiscoverConnectionSignals.m": 1,
    "submodules/PeerAvatarGalleryUI/Sources/AvatarGalleryController.swift": 1,
    "submodules/PeerInfoUI/Sources/SecretChatKeyControllerNode.swift": 2,
    "submodules/SettingsUI/Sources/Data and Storage/WebBrowserSettingsController.swift": 1,
    "submodules/SettingsUI/Sources/DeleteAccountOptionsController.swift": 2,
    "submodules/SettingsUI/Sources/LogoutOptionsController.swift": 1,
    "submodules/SettingsUI/Sources/Privacy and Security/PrivacyAndSecurityController.swift": 1,
    "submodules/SettingsUI/Sources/Privacy and Security/Recent Sessions/RecentSessionsController.swift": 1,
    "submodules/TelegramAudio/Sources/ManagedAudioSessionTypes.swift": 1,
    "submodules/TelegramCore/Sources/PendingMessages/OutgoingReplyPeer.swift": 1,
    "submodules/TelegramCore/Sources/State/Sync/SyncSequencing.swift": 1,
    "submodules/TelegramPermissionsUI/Sources/PermissionController.swift": 1,
    "submodules/TelegramUI/Components/Chat/ChatMessageRichDataBubbleContentNode/Sources/ChatMessageRichDataBubbleContentNode.swift": 1,
    "submodules/TelegramUI/Components/ChatMediaSend/Sources/ChatMediaSendMessages.swift": 1,
    "submodules/TelegramUI/Components/GroupStickerPackSetupController/Sources/GroupStickerPackSetupController.swift": 1,
    "submodules/TelegramUI/Components/HorizontalTabsComponent/Sources/HorizontalTabsComponent.swift": 1,
    "submodules/TelegramUI/Components/MessageWidget/WidgetRuntime/Sources/Host/Links.cpp": 2,
    "submodules/TelegramUI/Components/News/NewsScreen/Sources/NewsFeedAds.swift": 1,
    "submodules/TelegramUI/Components/PeerInfo/PeerInfoPaneNode/Sources/PeerInfoGiftsEmptyStateLayout.swift": 1,
    "submodules/TelegramUI/Components/Settings/PasskeysScreen/Sources/PasskeysScreen.swift": 1,
    "submodules/TelegramUI/Sources/Chat/ChatControllerOpenLinkContextMenu.swift": 2,
    "submodules/TelegramUI/Sources/Chat/ChatControllerOpenPeer.swift": 1,
    "submodules/TelegramUI/Sources/ChatInterfaceTitlePanelNodes.swift": 1,
    "submodules/TelegramUI/Sources/OpenUrl.swift": 2,
    "submodules/TextFormat/Sources/GenerateTextEntities.swift": 4,
    "submodules/TgVoipWebrtc/Sources/OngoingCallThreadLocalContext.mm": 1,
    "submodules/UrlHandling/Sources/UrlHandling.swift": 5,
    "submodules/UrlWhitelist/Sources/UrlWhitelist.swift": 4,
    "submodules/WalletContext/Sources/WalletOperations.swift": 1,
    "submodules/WalletContext/Sources/WalletTonConnect.swift": 1,
}
# String literals that still name Telegram in the app's code, after CODE_NAMES:
# identifiers, the partner names other apps ask for, debug text, and texts
# behind what the server does not offer. A new one is a new place to decide
# about, as with the links above.
KEPT_TELEGRAM_NAMES = {
    "Telegram/WatchApp/Packages/TDShim/Sources/TDShim/Generated/Models/InternalLinkType.swift": 1,
    "Telegram/WatchApp/Packages/TDShim/Sources/TDShim/Generated/Models/SettingsSection.swift": 4,
    "Telegram/WatchApp/tgwatch Watch App/Auth/QrLoginView.swift": 1,
    "Telegram/WatchApp/tgwatch Watch App/AuthStateMapping.swift": 1,
    "Telegram/WatchApp/tgwatch Watch App/Messages/ServiceLineFormatter.swift": 1,
    "submodules/BrowserUI/Sources/BrowserAddressListComponent.swift": 3,
    "submodules/BrowserUI/Sources/BrowserWebContent.swift": 1,
    "submodules/ChatListUI/Sources/ChatListSearchListPaneNode.swift": 3,
    "submodules/DebugSettingsUI/Sources/CrashReportsController.swift": 2,
    "submodules/DebugSettingsUI/Sources/DebugController.swift": 11,
    "submodules/LegacyComponents/Sources/TGLocalization.m": 2,
    "submodules/MTProtoRustEngine/Sources/MTProtoRustEngine/RustNetworkIdentity.swift": 2,
    "submodules/OpenInExternalAppUI/Sources/OpenInOptions.swift": 4,
    "submodules/PaymentMethodUI/Sources/AddPaymentMethodSheetScreen.swift": 1,
    "submodules/PaymentMethodUI/Sources/PaymentMethodListScreen.swift": 1,
    "submodules/QrCodeUI/Sources/QrCodeScanScreen.swift": 1,
    "submodules/SettingsUI/Sources/Privacy and Security/Recent Sessions/ItemListRecentSessionItem.swift": 1,
    "submodules/SettingsUI/Sources/Themes/EditThemeController.swift": 1,
    "submodules/Stripe/Sources/STPPaymentConfiguration.m": 1,
    "submodules/TelegramCallsUI/Sources/Screencast/ScreenCaptureKitScreencastSource.swift": 2,
    "submodules/TelegramCore/Sources/Utils/Log.swift": 2,
    "submodules/TelegramUI/Components/Chat/ChatQrCodeScreen/Sources/ChatQrCodeScreen.swift": 1,
    "submodules/TelegramUI/Components/Chat/ChatMessageWidgetBubbleContentNode/Sources/ChatMessageWidgetBubbleContentNode.swift": 1,
    "submodules/TelegramUI/Components/MessageWidget/MessageWidgetStress/Sources/MessageWidgetStressRunner.swift": 1,
    "submodules/TelegramUI/Components/PeerInfo/PeerCopyProtectionInfoScreen/Sources/PeerCopyProtectionInfoScreen.swift": 1,
    "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoSettingsItems.swift": 1,
    "submodules/TelegramUI/Components/PeerInfo/ProfileScreen/Sources/Settings/SettingsRowViews.swift": 1,
    "submodules/TelegramUI/Components/RichTextEditor/Sources/RichTextEditorUIKit/InputBackend/InputDec/Upstream/IDUpstreamInputBackend+Responder.swift": 1,
    "submodules/TelegramUI/Components/RichTextEditor/Sources/RichTextEditorUIKit/InputBackend/InputDec/Upstream/IDUpstreamInputBackend+Unwitnessed.swift": 7,
    "submodules/TelegramUI/Components/RichTextEditor/Sources/RichTextEditorUIKit/InputBackend/InputDec/Upstream/IDUpstreamInputBackend.swift": 2,
    "submodules/TelegramUI/Components/RichTextEditor/Sources/RichTextEditorUIKit/InputBackend/LegacyRichTextInputBackend.swift": 1,
    "submodules/TelegramUI/Components/ShareWithPeersScreen/Sources/CategoryListItemComponent.swift": 1,
    "submodules/TelegramUI/Components/Stars/StarsTransactionsScreen/Sources/StarsTransactionsScreen.swift": 1,
    "submodules/TelegramUI/Components/StorageUsageScreen/Sources/StorageUsageScreen.swift": 1,
    "submodules/TelegramUI/Components/Wallet/WalletTransactionScreen/Sources/WalletTransactionScreen.swift": 2,
    "submodules/TelegramUI/Sources/Chat/ChatControllerOpenPhoneContextMenu.swift": 1,
    "submodules/TelegramUI/Sources/Chat/ChatMessageActionOptions.swift": 1,
    "submodules/TelegramUI/Sources/ContextMenuMorphDebugController.swift": 1,
    # The SOFTWARE attribute of the STUN messages tgcalls sends to the TURN
    # servers of a call ("Telegram "), and its comment: never shown, and the
    # TURN server is Pluma's own.
    "submodules/TgVoipWebrtc/tgcalls/tgcalls/TurnCustomizerImpl.cpp": 2,
    # tgcalls' wrapper for macOS, which the iOS build does not compile.
    "submodules/TgVoipWebrtc/tgcalls/macos/Sources/OngoingCallThreadLocalContext.mm": 1,
    "submodules/WalletContext/Sources/WalletToncenter.swift": 2,
}
TG_LITERAL = re.compile(rb'"tg://')
TELEGRAM_NAME_LITERAL = re.compile(rb'"[^"\n]*(?<![0-9A-Za-z_])Telegram(?![0-9A-Za-z_])[^"\n]*"')
TELEGRAM_SITE = re.compile(rb'(?:"|://|\.)(?:telegram\.(?:org|me|dog)|telegra\.ph|telesco\.pe)(?=[/"\\?#])')
# Entries of the built-in strings that name one of Telegram's sites.
STRINGS_TELEGRAM_SITES = 33

# Telegram's client sites, which none of those files may open after the edits.
CLIENT_SITES = re.compile(r"(?:get)?desktop\.telegram\.org|web\.telegram\.org")

# pluma.chat is to Pluma what t.me is to Telegram: the domain of the links the
# app makes for people to copy, share, show and scan, and a domain whose links
# the app opens itself. The server makes its links there too (invites, the
# config's me_url_prefix). t.me, telegram.me and telegram.dog stay the app's
# own as well, as upstream. Only the host pluma.chat itself: web.pluma.chat and
# the other subdomains are sites, not usernames as those of t.me.
LINK_HOST = "pluma.chat"
OPEN_URL = "submodules/TelegramUI/Sources/OpenUrl.swift"
CHAT_FOLDERS = "submodules/TelegramCore/Sources/TelegramEngine/Peers/ChatFolders.swift"
WEB_PROXY_LINK = "submodules/TelegramCore/Sources/Settings/ProxySettings.swift"
_SETTINGS_UI = "submodules/SettingsUI/Sources/"
_UI_COMPONENTS = "submodules/TelegramUI/Components/"
_PEER_INFO = _UI_COMPONENTS + "PeerInfo/PeerInfoScreen/Sources/"
_PEER_INFO_PANES = _UI_COMPONENTS + "PeerInfo/PeerInfoVisualMediaPaneNode/Sources/"
_PROFILE_V2 = _UI_COMPONENTS + "PeerInfo/"
_SETTINGS_SCREENS = _UI_COMPONENTS + "Settings/"
# The lists and checks that tell the app's own links from others':
# (file, Telegram's text, Pluma's, how many times).
LINK_HOSTS = (
    # Every link the app opens, makes previews of or parses (proxies, QR
    # codes): the parsers of UrlHandling and the check of OpenUrl.
    (URL_HANDLING, '    "t.me", "telegram.dog"\n]\n', '    "t.me", "telegram.dog",\n    "pluma.chat"\n]\n', 1),
    (OPEN_URL, '["t.me", "telegram.me", "telegram.dog"]', '["t.me", "telegram.me", "telegram.dog", "pluma.chat"]', 1),
    # Concealed links (text links of messages and bots) open without asking.
    ("submodules/UrlWhitelist/Sources/UrlWhitelist.swift",
     '    "t.me",\n    "telegram.me",\n', '    "t.me",\n    "telegram.me",\n    "pluma.chat",\n', 1),
    # Links of these hosts are found in text where only the app's own are.
    ("submodules/TextFormat/Sources/GenerateTextEntities.swift",
     '    "t.me",\n    "telegram.me",\n', '    "t.me",\n    "telegram.me",\n    "pluma.chat",\n', 1),
    # A long press on a link offers no "open in the browser" for them, but
    # for the pages of the site pluma.chat itself (PLUMA_SITE).
    ("submodules/TelegramUI/Sources/Chat/ChatControllerOpenLinkContextMenu.swift",
     'if host == "t.me" || host == "telegram.me" || host == "telegram.dog" {',
     'if host == "t.me" || host == "telegram.me" || host == "telegram.dog" '
     '|| (host == "pluma.chat" && !isPlumaSiteLink(parsedUrl.absoluteString)) {', 1),
    # The QR scanner of a profile and the story camera take Pluma's codes.
    (QR_SCAN, 'filteredCodes = codes.filter { $0.message.hasPrefix("https://t.me/") || $0.message.hasPrefix("t.me/") }',
     'filteredCodes = codes.filter { $0.message.hasPrefix("https://t.me/") || $0.message.hasPrefix("t.me/") '
     '|| $0.message.hasPrefix("https://pluma.chat/") || $0.message.hasPrefix("pluma.chat/") }', 1),
    (_UI_COMPONENTS + "CameraScreen/Sources/CameraScreen.swift",
     'message.hasPrefix("t.me/contact/") || message.hasPrefix("t.me/") {',
     'message.hasPrefix("t.me/contact/") || message.hasPrefix("t.me/") || message.hasPrefix("pluma.chat/") {', 1),
    # The preview of a message link reads "View Message".
    (_UI_COMPONENTS + "Chat/ChatMessageWebpageBubbleContentNode/Sources/ChatMessageWebpageBubbleContentNode.swift",
     'if webpage.displayUrl.hasPrefix("t.me/") {',
     'if webpage.displayUrl.hasPrefix("t.me/") || webpage.displayUrl.hasPrefix("pluma.chat/") {', 1),
    # A link pasted where the app asks for a bot or a sticker set.
    (_SETTINGS_SCREENS + "ChatbotSetupScreen/Sources/ChatbotSetupScreen.swift",
     'url.host == "t.me" {', '(url.host == "t.me" || url.host == "pluma.chat") {', 2),
    (_UI_COMPONENTS + "GroupStickerPackSetupController/Sources/GroupStickerPackSetupController.swift",
     'url.host == "t.me" || url.host == "telegram.me" {',
     'url.host == "t.me" || url.host == "telegram.me" || url.host == "pluma.chat" {', 1),
    # The link of a web proxy, which the app also makes with pluma.chat.
    (WEB_PROXY_LINK, '&& components.host?.lowercased() == "t.me"\n',
     '&& (components.host?.lowercased() == "t.me" || components.host?.lowercased() == "pluma.chat")\n', 1),
    # The slug of a shared chat folder's link (the server makes it).
    (CHAT_FOLDERS,
     '            slug = String(slug[slug.index(slug.startIndex, offsetBy: "https://t.me/addlist/".count)...])\n'
     '        }\n',
     '            slug = String(slug[slug.index(slug.startIndex, offsetBy: "https://t.me/addlist/".count)...])\n'
     '        } else if slug.hasPrefix("https://pluma.chat/addlist/") {\n'
     '            slug = String(slug[slug.index(slug.startIndex, offsetBy: "https://pluma.chat/addlist/".count)...])\n'
     '        }\n', 1),
)
# UrlHandling reads a link of a subdomain of t.me (name.t.me) as one of a
# username (t.me/name); one of pluma.chat stays a link of that site.
URL_SUBDOMAIN_OLD = ('                    if (lowercasedUrl.hasPrefix(scheme) && (lowercasedUrl.hasSuffix(".\\(basePath)") '
                     '|| lowercasedUrl.contains(".\\(basePath)/") || lowercasedUrl.contains(".\\(basePath)?"))) {\n')
URL_SUBDOMAIN = ("                    // pluma: a subdomain of pluma.chat is a site of its own (web.pluma.chat), not a username.\n"
                 + URL_SUBDOMAIN_OLD.replace("if (lowercasedUrl", f'if basePath != "{LINK_HOST}" && (lowercasedUrl', 1))
# The pages of the site pluma.chat itself: its root and the first segments of
# its paths (lower case), the same list in every client. A link of one of
# them is a link of that site, not one of a username: the app opens it as any
# site's (its in-app browser or the one the person chose), and the in-app
# browser shows it instead of handing it back to the app. The site's
# apple-app-site-association leaves the same paths out of the app's universal
# links, so the system browser keeps them as well.
PLUMA_SITE_PATHS = ("iphone", "ipad", "android", "mac", "windows", "linux", "web", "pero", "app", "en", "dl", "ios",
                    "collect", "assets", "_l", ".well-known",
                    "favicon.svg", "og.png", "apple-touch-icon.png", "404.html", "progress.json")
PLUMA_SITE_CHECK = "isPlumaSiteLink"
PLUMA_SITE_FUNC = (
    "\n"
    "// pluma: the pages of the site pluma.chat itself, its root and the first segments of its\n"
    "// paths, are a site's, not the app's links (the same list in every client).\n"
    "private let plumaSitePaths: Set<String> = [\n"
    + ",\n".join("    " + ", ".join(f'"{p}"' for p in PLUMA_SITE_PATHS[i:i + 8])
                 for i in range(0, len(PLUMA_SITE_PATHS), 8)) + "\n"
    "]\n"
    "\n"
    f"public func {PLUMA_SITE_CHECK}(_ url: String) -> Bool {{\n"
    "    var urlWithScheme = url\n"
    '    if !urlWithScheme.contains("://") {\n'
    '        urlWithScheme = "https://\\(urlWithScheme)"\n'
    "    }\n"
    f'    guard let parsedUrl = URL(string: urlWithScheme), parsedUrl.host?.lowercased() == "{LINK_HOST}" else {{\n'
    "        return false\n"
    "    }\n"
    '    if let scheme = parsedUrl.scheme?.lowercased(), scheme != "http" && scheme != "https" {\n'
    "        return false\n"
    "    }\n"
    '    guard let first = parsedUrl.path.split(separator: "/").first else {\n'
    "        return true\n"
    "    }\n"
    "    return plumaSitePaths.contains(first.lowercased())\n"
    "}\n"
)
OPEN_LINK_MENU = "submodules/TelegramUI/Sources/Chat/ChatControllerOpenLinkContextMenu.swift"
# Where the app tells its own links from the site's pages: (file, upstream's
# text, Pluma's, how many times).
PLUMA_SITE = (
    # The check itself, beside that of Telegram's web short links.
    (URL_HANDLING, "    return telegramWebShortLinkHosts.contains(host)\n}\n",
     "    return telegramWebShortLinkHosts.contains(host)\n}\n" + PLUMA_SITE_FUNC, 1),
    # Not a link of the app's own: the in-app browser and the web apps show
    # it instead of handing it back to the app.
    (URL_HANDLING, "public func isTelegramMeLink(_ url: String) -> Bool {\n",
     "public func isTelegramMeLink(_ url: String) -> Bool {\n"
     f"    if {PLUMA_SITE_CHECK}(url) {{\n        return false\n    }}\n", 1),
    # A link resolved in the app (a tap in a chat) comes back as an external
    # one, as a web short link does.
    (URL_HANDLING, "            if isTelegramWebShortLink(url) {\n"
                   "                return .single(.result(.externalUrl(url)))\n"
                   "            }\n",
     "            if isTelegramWebShortLink(url) {\n"
     "                return .single(.result(.externalUrl(url)))\n"
     "            }\n"
     f"            if {PLUMA_SITE_CHECK}(url) {{\n"
     "                return .single(.result(.externalUrl(url)))\n"
     "            }\n", 1),
    # An external link of a page opens as any site's, by the person's browser
    # settings, instead of being resolved in the app again.
    (OPEN_URL, "        if let host = parsedUrl.host, telegramMeHosts.contains(host) {\n"
               "            handleInternalUrl(parsedUrl.absoluteString)\n",
     f"        if let host = parsedUrl.host, telegramMeHosts.contains(host), !{PLUMA_SITE_CHECK}(parsedUrl.absoluteString) {{\n"
     "            handleInternalUrl(parsedUrl.absoluteString)\n", 1),
    # The long-press menu of a link calls the check (LINK_HOSTS).
    (OPEN_LINK_MENU, "import UrlWhitelist\n", "import UrlWhitelist\nimport UrlHandling\n", 1),
)
# The links the app makes, and the prefixes it shows before a username or a
# set's name: (file, text with {host}, how many times). {host} is t.me
# upstream.
SHARE_LINKS = (
    # The private link of a message in a channel's direct messages; the QR
    # Studio's code of a profile, a phone number or a channel; a web proxy.
    (_UI_COMPONENTS + "Chat/ChatMessageItemCommon/Sources/ChatMessageCopyLink.swift",
     'return "https://{host}/c/\\(messageId.peerId.id._internalGetInt64Value())/\\(messageId.id)"', 1),
    (_UI_COMPONENTS + "QrStudioScreen/Sources/QrStudioScreen.swift", 'link = "https://{host}/\\(addressName)"', 1),
    (_UI_COMPONENTS + "QrStudioScreen/Sources/QrStudioScreen.swift", 'link = "https://{host}/+\\(user.phone ?? "")"', 1),
    (_UI_COMPONENTS + "QrStudioScreen/Sources/QrStudioScreen.swift",
     'link = "https://{host}/c/\\(peer.id.id._internalGetInt64Value())"', 1),
    (WEB_PROXY_LINK, 'components.host = "{host}"\n    components.path = "/webproxy"\n', 1),
    # Profiles, channels and groups: share, copy, QR codes, the admin log.
    (_SETTINGS_UI + "UsernameSetupController.swift", 'subject: .url("https://{host}/\\(currentAddressName)")', 1),
    (_PEER_INFO + "PeerInfoScreen.swift", 'strongSelf.openShareLink(url: "https://{host}/\\(username)")', 1),
    (_PEER_INFO + "PeerInfoProfileItems.swift", 'let linkText = "https://{host}/\\(mainUsername)/\\(threadId)"', 1),
    (_PEER_INFO + "PeerInfoProfileItems.swift", 'text: "https://{host}/\\(mainUsername)",', 1),
    (_PEER_INFO + "PeerInfoScreenOpenPeerInfoContextMenu.swift", 'text = "https://{host}/\\(addressName)"', 1),
    (_PEER_INFO + "PeerInfoScreenOpenPeerInfoContextMenu.swift",
     'text = "https://{host}/@id\\(peer.id.id._internalGetInt64Value())"', 1),
    (_PEER_INFO + "PeerInfoScreenOpenURL.swift", 'url = "https://{host}/\\(value)"', 1),
    (_PEER_INFO + "PeerInfoScreenDisplayGiftsContextMenu.swift",
     'self?.openShareLink(url: "https://{host}/\\(addressName)/c/\\(id)")', 1),
    (_PEER_INFO_PANES + "PeerInfoGiftsPaneNode.swift", 'self.openShareLink?("https://{host}/\\(addressName)/c/\\(id)")', 1),
    (_PEER_INFO_PANES + "PeerInfoStoryPaneNode.swift", 'subject: .url("https://{host}/\\(urlBase)/a/\\(id)"),', 1),
    ("submodules/TelegramUI/Sources/ChatInterfaceStateContextMenus.swift", 'let link = "https://{host}/\\(addressName)"', 1),
    (_SETTINGS_SCREENS + "CollectibleItemInfoScreen/Sources/CollectibleItemInfoScreen.swift",
     'UIPasteboard.general.string = "https://{host}/\\(username.username)"', 1),
    (_SETTINGS_SCREENS + "AutomaticBusinessMessageSetupScreen/Sources/BusinessLinksSetupScreen.swift",
     'linkValue = "{host}/+\\(phoneNumber)"', 1),
    (_SETTINGS_SCREENS + "AutomaticBusinessMessageSetupScreen/Sources/BusinessLinksSetupScreen.swift",
     'linkValue = "{host}/\\(addressName)"', 1),
    (_UI_COMPONENTS + "PeerInfo/PostSuggestionsSettingsScreen/Sources/PostSuggestionsSettingsScreen.swift",
     'let link = "{host}/\\(address)?direct"', 1),
    ("submodules/InviteLinksUI/Sources/InviteLinkListController.swift", 'mainInvite = .link(link: "{host}/\\(address)",', 1),
    ("submodules/QrCodeUI/Sources/QrCodeScreen.swift", 'return "https://{host}/\\(peer.addressName ?? "")"', 1),
    ("submodules/QrCodeUI/Sources/QrCodeScreen.swift", 'return "https://{host}/addlist/\\(slug)"', 1),
    (_UI_COMPONENTS + "Chat/ChatQrCodeScreen/Sources/ChatQrCodeScreen.swift",
     'codeLink = "https://{host}/\\(peer.addressName ?? "")"', 1),
    (_UI_COMPONENTS + "Chat/ChatQrCodeScreen/Sources/ChatQrCodeScreen.swift", 'codeLink = "https://{host}/+\\(peer.phone ?? "")"', 1),
    (_UI_COMPONENTS + "Chat/ChatQrCodeScreen/Sources/ChatQrCodeScreen.swift",
     'codeLink = "https://{host}/c/\\(peer.id.id._internalGetInt64Value())"', 1),
    (_UI_COMPONENTS + "Chat/ChatRecentActionsController/Sources/ChatRecentActionsHistoryTransition.swift",
     'let prevText = "https://{host}/\\(prev)"', 1),
    (_UI_COMPONENTS + "Chat/ChatRecentActionsController/Sources/ChatRecentActionsHistoryTransition.swift",
     'text = "https://{host}/\\(new)"', 1),
    (_UI_COMPONENTS + "Chat/ChatRecentActionsController/Sources/ChatRecentActionsHistoryTransition.swift",
     'let link = "https://{host}/\\(username)"', 2),
    (_SETTINGS_UI + "Privacy and Security/SelectivePrivacySettingsController.swift",
     'let phoneLink = "https://{host}/+\\(phoneNumber)"', 1),
    ("submodules/WebUI/Sources/WebAppController.swift", 'subject: .url("https://{host}/\\(addressName)?profile")', 1),
    ("submodules/GameUI/Sources/GameControllerNode.swift", 'let url = "https://{host}/\\(addressName)?game=\\(gameName)"', 1),
    ("submodules/TelegramCallsUI/Sources/VideoChatScreenInviteMembers.swift", 'return "https://{host}/\\(addressName)"', 1),
    ("submodules/TelegramCallsUI/Sources/Components/MediaStreamComponent.swift",
     'listenerLink: "https://{host}/\\(addressName)?voicechat"', 1),
    # Profiles again, in the screen of Profile v2: upstream opens it for a bot
    # whose profile is a widget, and for anyone it turns the screen on for.
    (_PROFILE_V2 + "ProfileModel/Sources/ProfileTopic.swift", 'return "https://{host}/\\(main)/\\(threadId)"', 1),
    (_PROFILE_V2 + "ProfileScreen/Sources/Actions/ProfilePaneMenus.swift",
     'shareCollectionLink = "https://{host}/\\(addressName)/c/\\(collectionId)"', 1),
    (_PROFILE_V2 + "ProfileScreen/Sources/Actions/ProfileSharingHandler.swift",
     'self.presentLinkShare(url: "https://{host}/\\(username)", ', 1),
    (_PROFILE_V2 + "ProfileScreen/Sources/Actions/ProfileSharingHandler.swift",
     'let url = value.hasPrefix("https://") ? value : "https://{host}/\\(value)"', 1),
    (_PROFILE_V2 + "ProfileScreen/Sources/Actions/ProfileSharingHandler.swift",
     'UIPasteboard.general.string = "https://{host}/\\(username)"', 1),
    (_PROFILE_V2 + "ProfileScreen/Sources/ProfileScreenComponent.swift", 'value = "https://{host}/\\(main)"', 1),
    # Messages of public channels and groups.
    ("submodules/ShareController/Sources/ExternalShare.swift", 'url = "https://{host}/\\(addressName)/\\(message.id.id)"', 1),
    ("submodules/TelegramUI/Sources/Chat/ChatControllerOpenTimecodeContextMenu.swift",
     'let inputCopyText = "https://{host}/\\(addressName)/\\(message.id.id)\\(timestampSuffix)"', 1),
    ("submodules/GalleryUI/Sources/Items/UniversalVideoGalleryItem.swift",
     'let visibleString = "{host}/\\(username)/\\(message.id.id)"', 1),
    (_UI_COMPONENTS + "Chat/ChatQrCodeScreen/Sources/ChatQrCodeScreen.swift", 'link = "{host}/\\(addressName)/\\(message.id.id)"', 1),
    # Sticker and emoji sets.
    (_SETTINGS_UI + "Stickers/InstalledStickerPacksController.swift", 'packNames.map { "https://{host}/addstickers/\\($0)" }', 1),
    (_SETTINGS_UI + "Stickers/ArchivedStickerPacksController.swift", 'packNames.map { "https://{host}/addstickers/\\($0)" }', 1),
    ("submodules/StickerPackPreviewUI/Sources/StickerPackScreen.swift", 'links += "https://{host}/addemoji/\\(info.shortName)"', 1),
    ("submodules/StickerPackPreviewUI/Sources/StickerPackScreen.swift", 'links += "https://{host}/addstickers/\\(info.shortName)"', 1),
    ("submodules/StickerPackPreviewUI/Sources/StickerPackScreen.swift", 'text = "https://{host}/addemoji/\\(info.shortName)"', 1),
    ("submodules/StickerPackPreviewUI/Sources/StickerPackScreen.swift", 'text = "https://{host}/addstickers/\\(info.shortName)"', 1),
    (_UI_COMPONENTS + "ChatEntityKeyboardInputNode/Sources/PaneSearchContainerNode.swift",
     'let link = "https://{host}/addstickers/\\(selectedStickerPack.info.shortName)"', 1),
    # Themes, wallpapers, languages, proxies.
    (_SETTINGS_UI + "ThemePickerController.swift", '.url("https://{host}/addtheme/\\(theme.theme.slug)")', 1),
    (_SETTINGS_UI + "ThemePickerController.swift", '.url("https://{host}/addtheme/\\(cloudTheme.theme.slug)")', 1),
    (_SETTINGS_UI + "Themes/ThemeSettingsController.swift", '.url("https://{host}/addtheme/\\(theme.theme.slug)")', 1),
    (_SETTINGS_UI + "Themes/ThemeSettingsController.swift", '.url("https://{host}/addtheme/\\(cloudTheme.theme.slug)")', 1),
    (_SETTINGS_UI + "Themes/ThemePreviewController.swift", 'subject = .url("https://{host}/addtheme/\\(theme.slug)")', 1),
    (_SETTINGS_UI + "Themes/ThemePreviewController.swift", 'subject = .url("https://{host}/addtheme/\\(slug)")', 1),
    (_SETTINGS_SCREENS + "WallpaperGalleryScreen/Sources/WallpaperGalleryController.swift",
     '.url("https://{host}/bg/\\(file.slug)\\(optionsString)")', 2),
    (_SETTINGS_SCREENS + "WallpaperGalleryScreen/Sources/WallpaperGalleryController.swift",
     '.url("https://{host}/bg/\\(UIColor(rgb: color).hexString)")', 1),
    (_SETTINGS_SCREENS + "WallpaperGalleryScreen/Sources/WallpaperGalleryController.swift",
     '.url("https://{host}/bg/\\(colorsString)")', 1),
    (_SETTINGS_SCREENS + "WallpaperGridScreen/Sources/ThemeGridController.swift", 'string.append("https://{host}/bg/\\(item)")', 1),
    (_SETTINGS_UI + "Language Selection/LocalizationListControllerNode.swift",
     '.url("https://{host}/setlanguage/\\(info.languageCode)")', 1),
    (_SETTINGS_UI + "Data and Storage/ProxyListSettingsController.swift", 'string = "https://{host}/proxy?server=', 1),
    (_SETTINGS_UI + "Data and Storage/ProxyListSettingsController.swift", 'string = "https://{host}/socks?server=', 1),
    ("submodules/QrCodeUI/Sources/QrCodeScreen.swift", '(externalLink ? "https://{host}/proxy" : ', 1),
    ("submodules/QrCodeUI/Sources/QrCodeScreen.swift", '(externalLink ? "https://{host}/socks" : ', 1),
    # The prefixes before a public link's name.
    ("submodules/PeerInfoUI/Sources/ChannelVisibilityController.swift", 'title: NSAttributedString(string: "{host}/",', 1),
    # The link a chat that becomes private loses, in bold with its host (the text
    # is Channel.Edit.PrivateConfirmation.Text's and the group's, STRINGS_LINKS).
    ("submodules/PeerInfoUI/Sources/ChannelVisibilityPrivateConfirmation.swift", 'let linkPrefix = "{host}/" as NSString', 1),
    ("submodules/PeerInfoUI/Sources/ChannelVisibilityController.swift", 'label = "{host}/" + addressName', 1),
    ("submodules/TelegramUI/Sources/CreateGroupController.swift", 'title: NSAttributedString(string: "{host}/",', 1),
    ("submodules/TelegramUI/Sources/CreateChannelController.swift", 'title: NSAttributedString(string: "{host}/",', 1),
    (_SETTINGS_UI + "Themes/EditThemeController.swift", 'title: NSAttributedString(string: "{host}/addtheme/",', 1),
    (_UI_COMPONENTS + "Stickers/StickerPackEditTitleController/Sources/StickerPackEditTitleController.swift",
     'self.inputFieldNode.prefix = "{host}/addstickers/"', 1),
    (_UI_COMPONENTS + "Stickers/StickerPackEditTitleController/Sources/StickerPackEditTitleController.swift",
     'Text(text: "{host}/addstickers/", ', 1),
    (_UI_COMPONENTS + "GroupStickerPackSetupController/Sources/GroupStickerPackSetupController.swift",
     'isEmoji ? "{host}/addemoji/" : "{host}/addstickers/"', 1),
)
# The t.me links the app keeps, which no edit may miss: (file, text, how many
# times). Every other t.me literal of the app's code (TME_LITERAL) is one of
# SHARE_LINKS, so a new one upstream stops the patch.
SHARE_KEEP = (
    # Telegram's own: the wallet, which the server does not offer, and the
    # link it reads for a transfer; the hosts of a message widget, which the
    # server does not make; a code generated to warm up the QR code generator,
    # shown to nobody; the code shown before the real one is ready.
    ("submodules/InstantPageUI/Sources/InstantPageTextItem.swift", '"https://t.me/sendgrams"', 1),
    (OPEN_URL, 'handleInternalUrl("https://t.me/sendgrams"', 1),
    (URL_HANDLING, 'URLComponents(string: "https://t.me/sendgrams")!', 1),
    ("submodules/WalletContext/Sources/WalletTonConnect.swift", 'host == "t.me"', 1),
    (_UI_COMPONENTS + "Wallet/WalletCollectibleScreen/Sources/WalletCollectibleScreen.swift", '"https://t.me/nft/\\(slug)"', 1),
    (_UI_COMPONENTS + "MessageWidget/WidgetRuntime/Sources/Host/Links.cpp", '{"t.me", "telegram.me", "telegram.dog"}', 1),
    (_UI_COMPONENTS + "MessageWidget/WidgetRuntime/Sources/Host/Links.cpp", 'expected https://t.me/', 1),
    ("submodules/QrCode/Sources/QrCode.swift", 'qrCode(string: "https://t.me/telegram", ', 1),
    (_UI_COMPONENTS + "QrStudioScreen/Sources/QrStudioScreen.swift", 'return "https://t.me/contact/" + String(', 1),
    # The host lists above, beside pluma.chat, and the parsers' own forms.
    (URL_HANDLING, '    "t.me", "telegram.dog",\n', 1),
    (URL_HANDLING, '    "t.me/iv?",\n', 1),
    (URL_HANDLING, 'return .internalInstantView(url: "https://t.me/\\(query)")', 1),
    (URL_HANDLING, 'return .oauth(url: "https://t.me/\\(query)")', 1),
    (OPEN_URL, '["t.me", "telegram.me", "telegram.dog", "pluma.chat"]', 1),
    ("submodules/UrlWhitelist/Sources/UrlWhitelist.swift", '    "t.me",\n', 1),
    ("submodules/TextFormat/Sources/GenerateTextEntities.swift", '    "t.me",\n', 1),
    ("submodules/TelegramUI/Sources/Chat/ChatControllerOpenLinkContextMenu.swift", 'if host == "t.me" || ', 1),
    (QR_SCAN, '$0.message.hasPrefix("https://t.me/") || $0.message.hasPrefix("t.me/")', 1),
    (_UI_COMPONENTS + "CameraScreen/Sources/CameraScreen.swift",
     'if message.hasPrefix("t.me/c/") || message.hasPrefix("t.me/+") || message.hasPrefix("t.me/contact/") '
     '|| message.hasPrefix("t.me/")', 1),
    (_UI_COMPONENTS + "Chat/ChatMessageWebpageBubbleContentNode/Sources/ChatMessageWebpageBubbleContentNode.swift",
     'webpage.displayUrl.hasPrefix("t.me/")', 1),
    (_SETTINGS_SCREENS + "ChatbotSetupScreen/Sources/ChatbotSetupScreen.swift", 'url.host == "t.me"', 2),
    (_UI_COMPONENTS + "GroupStickerPackSetupController/Sources/GroupStickerPackSetupController.swift",
     'url.host == "t.me"', 1),
    (CHAT_FOLDERS, '"https://t.me/addlist/"', 2),
    (WEB_PROXY_LINK, '&& (components.host?.lowercased() == "t.me" || ', 1),
    # Links made only to be opened in the app, which still takes t.me.
    (OPEN_URL, 'return appendQueryItems(to: "https://t.me\\(path)", items: queryItems)', 1),
    ("submodules/WebUI/Sources/WebAppUtils.swift", 'let urlString = "https://t.me\\(pathFull)"', 1),
    ("submodules/WebUI/Sources/WebAppUtils.swift", 'guard url.host?.lowercased() == "t.me" else {', 1),
    (_UI_COMPONENTS + "Stars/StarsTransactionsScreen/Sources/StarsTransactionsScreen.swift",
     'itemLink: .url(url: "https://t.me/+\\(inviteHash)", concealed: false)', 1),
    (_UI_COMPONENTS + "Stars/StarsTransactionsScreen/Sources/StarsTransactionsScreen.swift",
     'itemLink: .url(url: "https://t.me/$\\(invoiceSlug)", concealed: false)', 1),
    # Telegram's own: gift codes, collectible gifts, auctions, text styles,
    # Stars, Cocoon, the bot of link previews, the page that adds a mini
    # app to the home screen, a payment provider's return to Telegram.
    ("submodules/PremiumUI/Sources/PremiumIntroScreen.swift", '"https://t.me/giftcode/\\(giftCode.slug)"', 2),
    ("submodules/PremiumUI/Sources/PremiumGiftCodeScreen.swift", '"https://t.me/giftcode/\\(giftCode.slug)"', 1),
    ("submodules/PremiumUI/Sources/PremiumGiftCodeScreen.swift", '"https://t.me/giftcode/\\(slug)"', 1),
    (_UI_COMPONENTS + "Gifts/GiftViewScreen/Sources/GiftViewScreen.swift", 'let link = "https://t.me/nft/\\(gift.slug)"', 2),
    (_PEER_INFO_PANES + "PeerInfoGiftsPaneNode.swift", 'let link = "https://t.me/nft/\\(gift.slug)"', 1),
    (_PEER_INFO + "PeerInfoScreen.swift", 'self.openUrl(url: "https://t.me/nft/\\(slug)", ', 1),
    ("submodules/TelegramUI/Sources/ChatController.swift", 'self.openUrl("https://t.me/nft/\\(slug)", ', 1),
    (_UI_COMPONENTS + "Stories/StoryContainerScreen/Sources/StoryItemSetContainerViewSendMessage.swift",
     'url: "https://t.me/nft/\\(slug)", ', 1),
    (_UI_COMPONENTS + "Gifts/GiftViewScreen/Sources/GiftAuctionBidScreen.swift", 'link = "https://t.me/auction/\\(slug)"', 2),
    (_UI_COMPONENTS + "Gifts/GiftViewScreen/Sources/GiftAuctionViewScreen.swift", 'link = "https://t.me/auction/\\(slug)"', 2),
    (_UI_COMPONENTS + "TextProcessingScreen/Sources/TextProcessingScreen.swift", '.url("https://t.me/addstyle/\\(slug)")', 1),
    (_UI_COMPONENTS + "Stars/StarsTransactionScreen/Sources/StarsTransactionScreen.swift",
     '"t.me/\\(peerName)/\\(messageId.id)"', 1),
    (_UI_COMPONENTS + "CocoonInfoScreen/Sources/CocoonInfoScreen.swift", '.url(url: "https://t.me/cocoon", ', 1),
    (_UI_COMPONENTS + "CocoonInfoScreen/Sources/CocoonInfoScreen.swift", '.url(url: "https://t.me/cocoon?direct", ', 1),
    ("submodules/InstantPageUI/Sources/InstantPageFeedbackNode.swift",
     'url: "https://t.me/previews?start=webpage\\(webPageId)"', 1),
    ("submodules/WebUI/Sources/WebAppController.swift",
     '"\\(scheme)://t.me/\\(addressName)\\(appName)?startapp&addToHomeScreen"', 1),
    ("submodules/BotPaymentsUI/Sources/BotCheckoutWebInteractionControllerNode.swift", 'if host == "t.me" || ', 1),
    (_PROFILE_V2 + "ProfileScreen/Sources/Actions/ProfileHeaderTapHandler.swift", 'url: "https://t.me/nft/\\(slug)", ', 1),
    # Comments.
    (_PROFILE_V2 + "ProfileModel/Sources/ProfileAction.swift", "`https://t.me/<name>`", 1),
    (_PROFILE_V2 + "ProfileModel/Sources/ProfileChannelContent.swift", "`https://t.me/<main>`", 1),
    (_PROFILE_V2 + "ProfileModel/Sources/ProfileContent.swift", "`https://t.me/<main>`", 1),
    (_PROFILE_V2 + "ProfileModel/Sources/ProfileGroupContent.swift", "`https://t.me/<main>`", 1),
    (_PROFILE_V2 + "ProfileModel/Sources/ProfileTopic.swift", "`https://t.me/<username>/<thread>`", 1),
    (_PROFILE_V2 + "ProfileModel/Sources/ProfileTopic.swift", "`https://t.me/c/<channel id>/<thread>`", 1),
    (_PROFILE_V2 + "ProfileScreen/Sources/Actions/ProfileSharingHandler.swift", "`https://t.me/<name>`", 1),
    (_UI_COMPONENTS + "Stickers/StickerPackEditTitleController/Sources/StickerPackEditTitleController.swift",
     'the fixed "t.me/addstickers/" part', 1),
    # No link: the QR code's markers before the code is ready, a fake ad of
    # debug builds.
    (_UI_COMPONENTS + "Chat/ChatQrCodeScreen/Sources/ChatQrCodeScreen.swift",
     'qrCode(string: "https://t.me/contact/000000:abcdef", ', 1),
    ("submodules/TelegramUI/Sources/ChatHistoryListNode.swift", 'url: "t.me/telegram", ', 1),
    # The address of a username in device contacts, which the app writes and
    # reads back by this prefix (Siri's extension too): contacts already
    # written must stay readable.
    ("submodules/AccountContext/Sources/DeviceContactData.swift",
     'private let phonebookUsernamePrefix = "https://t.me/" + phonebookUsernamePathPrefix', 1),
    ("Telegram/SiriIntents/IntentContacts.swift",
     'private let phonebookUsernamePrefix = "https://t.me/" + phonebookUsernamePathPrefix', 1),
    # The old Objective-C watch extension, which no target builds.
    ("Telegram/Watch/Extension/TGUserInfoController.m", '@"t.me/%@"', 1),
)
# A t.me link written in the app's code: a string literal that starts with
# the host, or a URL with it right after the scheme.
TME_LITERAL = re.compile(rb'(?:"|://)t\.me(?=[/\\"])')
# The texts that show a link of a username, a phone number or a public link,
# by key (en.lproj, the only language the app bundles): (key, how many t.me).
STRINGS_LINKS = (
    ("Username.LinkHint", 1),
    ("Channel.Username.LinkHint", 1),
    ("EmptyGroupInfo.Line3", 1),
    ("Channel.Edit.PrivateConfirmation.Text", 1),
    ("Group.Edit.PrivateConfirmation.Text", 1),
    ("PrivacyPhoneNumberSettings.CustomPublicLink", 1),
    ("Business.Links.SimpleLinkInfoUsernamePhone", 2),
    ("Business.Links.SimpleLinkInfoUsername", 1),
    ("Business.Links.SimpleLinkInfoPhone", 1),
    # The switch of a proxy's QR code between the app's scheme and an https link.
    ("SocksProxySetup.QrCode.TMeLink", 1),
)
# Texts that keep t.me: Premium's limits, Telegram's Cocoon.
STRINGS_KEEP = ("Premium.Limits.PublicLinksInfo", "CocoonInfo.IntergrateInfo")
STRINGS_TME = re.compile(r"(?<![0-9A-Za-z_.])t\.me(?![0-9A-Za-z_])")

# What App Store Connect asks of every upload (its notes on Pluma's build 20,
# 2026-11-01). Not here: ITMS-90068, iOS 15 at least from April 2027. The
# pinned release targets 13.0 and compiles 673 of its modules with
# -warnings-as-errors; with a target of 15.0 every unguarded API deprecated in
# iOS 14 or 15 (UIApplication.windows, used in AppDelegate.swift and others)
# becomes a warning, so a build error. Telegram has to raise the target itself
# before then, and the update of the pinned release brings it.
# ITMS-90683: the main Info.plist must name the purpose of every location
# permission the code can ask for, NSLocationAlwaysAndWhenInUseUsageDescription
# too. Every language's InfoPlist.strings translates that key already; the
# English one (en.lproj) is the text of the Info.plist.
LOCATION_ANCHOR = "    <key>NSLocationWhenInUseUsageDescription</key>\n"
LOCATION_KEY = "NSLocationAlwaysAndWhenInUseUsageDescription"
# Why the app asks for the library of Apple Music: the Music section takes the
# songs a person added there (PlumaMusicDeviceLibrary.swift). The system ends
# an app that asks without a purpose.
LIBRARY_ANCHOR = "    <key>NSCameraUsageDescription</key>\n"
LIBRARY_KEY = "NSAppleMusicUsageDescription"
LIBRARY_STRINGS_ANCHOR = '"NSCameraUsageDescription" = "'
LIBRARY_PURPOSE = {
    "ar": "لنقل الأغاني وقوائم التشغيل من مكتبة Apple Music إلى قسم الموسيقى في هذا التطبيق.",
    "be": "Каб перанесці песні і плэйлісты з вашай медыятэкі Apple Music у раздзел «Музыка» гэтай праграмы.",
    "ca": "Per passar les cançons i les llistes de la teva biblioteca d’Apple Music a la secció Música d’aquesta aplicació.",
    "de": "Damit du die Titel und Playlists deiner Apple-Music-Mediathek in den Bereich „Musik“ dieser App übernehmen kannst.",
    "en": "We need this so that you can move the songs and playlists of your Apple Music library to the Music section of this app.",
    "es": "Para que puedas pasar las canciones y listas de tu biblioteca de Apple Music a la sección Música de esta aplicación.",
    "fa": "برای انتقال آهنگ‌ها و فهرست‌های پخش کتابخانهٔ Apple Music شما به بخش موسیقی این برنامه.",
    "fr": "Pour que vous puissiez transférer les morceaux et playlists de votre bibliothèque Apple Music dans la section Musique de cette app.",
    "id": "Agar Anda dapat memindahkan lagu dan playlist dari perpustakaan Apple Music ke bagian Musik di aplikasi ini.",
    "it": "Per poter spostare i brani e le playlist della tua libreria di Apple Music nella sezione Musica di questa app.",
    "ko": "Apple Music 보관함의 곡과 플레이리스트를 이 앱의 음악 섹션으로 옮기기 위해 필요합니다.",
    "ms": "Supaya anda boleh memindahkan lagu dan senarai main daripada pustaka Apple Music ke bahagian Muzik dalam aplikasi ini.",
    "nl": "Zodat je de nummers en afspeellijsten uit je Apple Music-bibliotheek kunt overnemen in het onderdeel Muziek van deze app.",
    "pl": "Aby można było przenieść utwory i playlisty z biblioteki Apple Music do sekcji Muzyka w tej aplikacji.",
    "pt": "Para que você possa levar as músicas e playlists da sua biblioteca do Apple Music para a seção Música deste app.",
    "ru": "Это необходимо, чтобы вы могли перенести песни и плейлисты из медиатеки Apple Music в раздел «Музыка» этого приложения.",
    "tr": "Apple Music arşivinizdeki şarkıları ve listeleri bu uygulamanın Müzik bölümüne taşıyabilmeniz için gerekli.",
    "uk": "Це потрібно, щоб ви могли перенести пісні та плейлисти з медіатеки Apple Music до розділу «Музика» цього застосунку.",
    "uz": "Apple Music kutubxonangizdagi qo‘shiqlar va pleylistlarni ushbu ilovaning Musiqa bo‘limiga ko‘chirishingiz uchun kerak.",
}
# ITMS-91198: no Apple font in the bundle (from 1 October 2027 such uploads are
# refused). SF Camera, in TelegramUI's resources and registered by the
# Info.plist, is the face of the camera's controls. Without it the camera
# falls back to the system font of the same weight, as Font.with already
# does when the font cannot be loaded.
FONT = "submodules/Display/Source/Font.swift"
CAMERA_FONTS = {
    "submodules/TelegramUI/Resources/Fonts/AremacFS-Regular.otf":
        "1a78b533ec78aacd654dc70fbad6984e72e6c265d334771d18b4773c7271f389",
    "submodules/TelegramUI/Resources/Fonts/AremacFS-Semibold.otf":
        "28eab504072291f09a095d75891dc5da01d18e5154552c9e2e60df4e9818108e",
}
CAMERA_FONTS_PLIST = ("    <key>UIAppFonts</key>\n"
                      "    <array>\n"
                      "        <string>AremacFS-Regular.otf</string>\n"
                      "        <string>AremacFS-Semibold.otf</string>\n"
                      "    </array>\n")
# The legacy camera (TGCameraController, the camera of the attachment menu)
# takes the same font through TGCameraInterfaceAssets, without a fallback:
# a nil font in its title attributes throws, and the app crashed on opening
# the camera (the owner's report of 2026-11-07, TGCameraModeControl
# _createButtonForMode:title:). It falls back as Font.swift does.
CAMERA_ASSETS = "submodules/LegacyComponents/Sources/TGCameraInterfaceAssets.m"
CAMERA_ASSETS_FALLBACKS = (
    ('    return [UIFont fontWithName:TGCameraEncodeText(@"TGDbnfsb.Sfhvmbs", -1) size:size];\n',
     '    UIFont *font = [UIFont fontWithName:TGCameraEncodeText(@"TGDbnfsb.Sfhvmbs", -1) size:size];\n'
     '    return font ?: [UIFont systemFontOfSize:size weight:UIFontWeightRegular];\n'),
    ('    return [UIFont fontWithName:TGCameraEncodeText(@"TGDbnfsb.Tfnjcpme", -1) size:size];\n',
     '    UIFont *font = [UIFont fontWithName:TGCameraEncodeText(@"TGDbnfsb.Tfnjcpme", -1) size:size];\n'
     '    return font ?: [UIFont systemFontOfSize:size weight:UIFontWeightSemibold];\n'),
)
CAMERA_FONT_FALLBACKS = (
    'font = UIFont(name: encodeText(string: "TGDbnfsb.Tfnjcpme", key: -1), size: size) '
    '?? UIFont.systemFont(ofSize: size, weight: weight.weight)',
    'font = UIFont(name: encodeText(string: "TGDbnfsb.Sfhvmbs", key: -1), size: size) '
    '?? UIFont.systemFont(ofSize: size, weight: weight.weight)',
)
# ITMS-90626: an example phrase for every system intent the Siri extension
# supports, in every language the app bundles. Upstream gives one for sending
# a message only, naming Telegram, and in English for most languages. Each
# AppIntentVocabulary.plist is replaced, checked by its SHA-256 first, with
# phrases in its own language for all five; {name} is the app's name.
SIRI_VOCABULARY = "Telegram/Telegram-iOS/{}.lproj/AppIntentVocabulary.plist"
SIRI_EXTENSION_INTENTS = ("            <key>IntentsSupported</key>\n"
                          "            <array>\n"
                          "                <string>INSendMessageIntent</string>\n"
                          "                <string>INStartCallIntent</string>\n"
                          "                <string>INSearchForMessagesIntent</string>\n"
                          "                <string>INSetMessageAttributeIntent</string>\n"
                          "                <string>INSearchCallHistoryIntent</string>\n"
                          "                <string>SelectFriendsIntent</string>\n"
                          "                <string>SelectAvatarFriendsIntent</string>\n"
                          "            </array>\n")
# The order of the phrases below; SelectFriendsIntent and
# SelectAvatarFriendsIntent are the app's own intents (the widget's
# configuration), which take no phrases.
SIRI_INTENTS = ("INSendMessageIntent", "INStartCallIntent", "INSearchCallHistoryIntent",
                "INSearchForMessagesIntent", "INSetMessageAttributeIntent")
SIRI_UPSTREAM = {
    "Base": "4d7a06a2f3f84e526381c3f91831553a023c9bbdacf54a692e7842a5a4b285b2",
    "ar": "a7272f091a50b84910018d03d44fb7d500954d5d19cbcd1186ec7bd44067e380",
    "be": "e6a7e8ae9fb7cf68400213d8f1a0a87e77440fcc31a97c28616ac37ec45dbca2",
    "ca": "a726f3786d6d77cc37a192db83de7d7030deb67828bc1a14cf7066027fec1fc0",
    "de": "e1a54338a19644cba7fa1b76dba22bddd6652b3fbacd7e0032ed379b7e77d72f",
    "en": "4d7a06a2f3f84e526381c3f91831553a023c9bbdacf54a692e7842a5a4b285b2",
    "es": "8bb9db0548671bcbe675678c8e5b82dbc1b23680dba62c078f24e45827e87cf4",
    "fa": "8cac6078ab80f0bf1e9f449df1e0d984ae1266aad3ffc53470f5bf06f3ed66af",
    "fr": "18900e96697dcb89d83f32b5bd9c233b535497c1291e37aa3bb9ec5213a47beb",
    "id": "2de59bb4cb19c46a0e81aa91d919dd1eaa5f4c6c3e3014cb4134c7a77687e8f7",
    "it": "8be4bbdf7e3a88965dbd11197b0f017b483017991d24823ce2c513e23f375132",
    "ko": "4249010d796e0beca48f2e0dbe464f7b6358bf9ba4a510adc50a08b7d89e2ff3",
    "ms": "124d85cfe091c5be17dd24093e5cf87421a92470d7524fb1f84018cab42ecb5c",
    "nl": "f53ae487fb3c578c880d6508f67b7dbe0818c940e7581ddf19b9933dae3d1b38",
    "pl": "c3043c7f0122a5f921950d9f1058dac8f6933c6568133084a892366f213502b8",
    "pt": "00917bdf7acbf2db437224014ce5ec4427a82861da3701e6bdaa6575e8ffbcd5",
    "ru": "ea577b2cae4668b294ace10e121cf030d7db4c05697cc863b95b8450fd4bc106",
    "tr": "7eab6635bf9b57d795efbf2afe643213937225e6580621d43a37a07c841bdc8d",
    "uk": "090a0ca86162123a624f5bccdbb384663a6550070728ae4cf619f9f2d98f172f",
    "uz": "ef303e13a7b0c3adec631cd4d00836ac8d3ac7d750fef96359eda39f50909c85",
}
# The phrases are Pluma's own, in each language: upstream's name Telegram.
SIRI_PHRASES = {
    "ar": ("أرسل رسالة لخالد عبر {name} وأخبره أن هديته وصلت إلى المنزل",
           "اتصل بخالد عبر {name}",
           "اعرض المكالمات الفائتة في {name}",
           "ابحث عن رسائل خالد في {name}",
           "علّم رسائل خالد في {name} كمقروءة"),
    "be": ("Адправіць Алесю паведамленне ў {name}: буду праз 10 хвілін",
           "Патэлефанаваць Алесю ў {name}",
           "Паказаць прапушчаныя званкі ў {name}",
           "Знайсці паведамленні ад Алеся ў {name}",
           "Пазначыць паведамленні ад Алеся ў {name} як прачытаныя"),
    "ca": ("Envia un missatge de {name} a l'Anna dient que hi seré en 10 minuts",
           "Truca a l'Anna amb {name}",
           "Mostra les meves trucades perdudes a {name}",
           "Cerca missatges de l'Anna a {name}",
           "Marca com a llegits els missatges de l'Anna a {name}"),
    "de": ("Sende Lisa eine {name}-Nachricht, dass ich in 15 Minuten da bin.",
           "Ruf Lisa über {name} an",
           "Zeig meine verpassten Anrufe in {name}",
           "Such in {name} nach Nachrichten von Lisa",
           "Markiere die {name}-Nachrichten von Lisa als gelesen"),
    "en": ("Send a {name} message to Alex saying I'll be there in 10 minutes",
           "Call Alex on {name}",
           "Show my missed calls in {name}",
           "Search {name} for messages from Alex",
           "Mark my {name} messages from Alex as read"),
    "es": ("Envía un mensaje de {name} a Alicia diciéndole que estarás allí en 15 minutos",
           "Llama a Alicia por {name}",
           "Muestra mis llamadas perdidas en {name}",
           "Busca mensajes de Alicia en {name}",
           "Marca como leídos los mensajes de Alicia en {name}"),
    "fa": ("با {name} به علی پیام بده که ۱۰ دقیقه دیگر می‌رسم",
           "با {name} به علی زنگ بزن",
           "تماس‌های بی‌پاسخ من در {name} را نشان بده",
           "پیام‌های علی را در {name} جستجو کن",
           "پیام‌های علی در {name} را خوانده‌شده علامت بزن"),
    "fr": ("Envoie un message {name} à Alex pour dire que j'arrive dans 10 minutes",
           "Appelle Alex sur {name}",
           "Affiche mes appels manqués sur {name}",
           "Cherche les messages d'Alex sur {name}",
           "Marque les messages d'Alex sur {name} comme lus"),
    "id": ("Kirim pesan {name} ke Andi bilang aku sampai dalam 10 menit",
           "Telepon Andi lewat {name}",
           "Tampilkan panggilan tak terjawab di {name}",
           "Cari pesan dari Andi di {name}",
           "Tandai pesan dari Andi di {name} sebagai sudah dibaca"),
    "it": ("Invia un messaggio su {name} ad Alex dicendo che sarò lì tra 10 minuti",
           "Chiama Alex su {name}",
           "Mostra le chiamate perse su {name}",
           "Cerca i messaggi di Alex su {name}",
           "Segna come letti i messaggi di Alex su {name}"),
    "ko": ("앨리스에게 나 15분 안에 도착한다고 {name} 메시지 보내줘",
           "{name}로 앨리스에게 전화 걸어줘",
           "{name} 부재중 통화 보여줘",
           "{name}에서 앨리스가 보낸 메시지 찾아줘",
           "{name}에서 앨리스가 보낸 메시지를 읽음으로 표시해줘"),
    "ms": ("Hantar mesej {name} kepada Ali mengatakan saya akan sampai dalam 10 minit",
           "Panggil Ali melalui {name}",
           "Tunjukkan panggilan tidak dijawab saya dalam {name}",
           "Cari mesej daripada Ali dalam {name}",
           "Tandakan mesej daripada Ali dalam {name} sebagai sudah dibaca"),
    "nl": ("Stuur een {name}-bericht naar Maartje met ik ben er over 15 minuten.",
           "Bel Maartje via {name}",
           "Toon mijn gemiste oproepen in {name}",
           "Zoek berichten van Maartje in {name}",
           "Markeer de berichten van Maartje in {name} als gelezen"),
    "pl": ("Wyślij wiadomość w {name} do Ani: będę za 10 minut",
           "Zadzwoń do Ani przez {name}",
           "Pokaż nieodebrane połączenia w {name}",
           "Wyszukaj wiadomości od Ani w {name}",
           "Oznacz wiadomości od Ani w {name} jako przeczytane"),
    "pt": ("Enviar uma mensagem no {name} para a Alice dizendo que eu chegarei lá em 15 minutos",
           "Ligar para a Alice pelo {name}",
           "Mostrar minhas chamadas perdidas no {name}",
           "Procurar mensagens da Alice no {name}",
           "Marcar como lidas as mensagens da Alice no {name}"),
    "ru": ("Отправить Алисе сообщение в {name}: я буду через 10 минут",
           "Позвонить Алисе в {name}",
           "Показать пропущенные звонки в {name}",
           "Найти сообщения от Алисы в {name}",
           "Отметить сообщения от Алисы в {name} как прочитанные"),
    "tr": ("{name}'dan Ali'ye 10 dakika içinde orada olacağım diye mesaj gönder",
           "{name}'dan Ali'yi ara",
           "{name}'daki cevapsız aramalarımı göster",
           "{name}'da Ali'den gelen mesajları ara",
           "{name}'da Ali'den gelen mesajları okundu olarak işaretle"),
    "uk": ("Надіслати Олені повідомлення в {name}: буду за 10 хвилин",
           "Зателефонувати Олені в {name}",
           "Показати пропущені дзвінки в {name}",
           "Знайти повідомлення від Олени в {name}",
           "Позначити повідомлення від Олени в {name} як прочитані"),
    "uz": ("{name} orqali Aliga xabar yubor: 10 daqiqada yetib boraman",
           "{name} orqali Aliga qo‘ng‘iroq qil",
           "{name}dagi javobsiz qo‘ng‘iroqlarimni ko‘rsat",
           "{name}da Alidan kelgan xabarlarni qidir",
           "{name}da Alidan kelgan xabarlarni o‘qilgan deb belgila"),
}
# Upstream's fallback for a language without its own vocabulary (13.2).
SIRI_PHRASES["Base"] = SIRI_PHRASES["en"]

# Everything the patch reads, edits or checks: the check job fetches only
# these (ci/fetch-upstream.sh sparse).
UPSTREAM_PATHS = ((VERSIONS, BAZELRC, APP_BUILD, "build-system/Make") + NETWORK_DIRS + (MT_DEPENDENCY_HEADERS,)
                  + (APP_ICON, INTRO_RESOURCES)
                  + tuple(sorted(r for r in BRAND_REPLACED if not r.startswith((APP_ICON + "/", INTRO_RESOURCES + "/"))))
                  + (APP_DELEGATE, INTRO_ANIMATIONS, INTRO_CONTROLLER, INTRO_HEADER, INTRO_TEXTURES, INTRO_SPLASH, STRINGS)
                  + tuple(INFOPLIST_STRINGS.format(lang) for lang in INFOPLIST_NAMES)
                  + tuple(sorted({rel for rel, _, _ in CODE_NAMES}))
                  + tuple(sorted({rel for rel, _, _ in SCHEME_LINKS})) + (URL_HANDLING,)
                  + tuple(sorted({rel for rel, _, _, _, _ in CLIENT_LINKS}))
                  + tuple(sorted({rel for rel, _, _, _ in LINK_HOSTS} | {rel for rel, _, _ in SHARE_LINKS + SHARE_KEEP}))
                  + (DAY_THEME, DARK_THEME, PRESENTATION_DATA, THEME_SETTINGS, LEGACY_COLORS, AVATAR_NODE, AVATAR_COLORS)
                  + (PEER_NAME_COLORS, NOTIFICATION_AVATARS, WIDGET_AVATARS, LIVE_STREAM_AVATARS)
                  + (SETTINGS_ITEMS, SETTINGS_SEARCH, CRASH_REPORTS, WALLET_CONFIGURATION, NEWS_CONFIGURATION, AGENT_CONFIGURATION)
                  + (CHAT_LIST, CHAT_LIST_V2, CHAT_LIST_NOTICE, CHAT_LIST_PANELS, PROFILE_ITEMS, CONTEXT_MENUS)
                  + (CHAT_STATE, CHAT_CONTROLLER, TAG_CONTEXT_MENU, MESSAGE_CONTEXT_MENU, TAG_PANEL, TITLE_PANELS)
                  + (MESSAGE_REACTIONS, UPDATE_INFO)
                  + (MEDIA_FILE, SEARCH_STICKERS, ENTITY_KEYBOARD_INPUT, ENTITY_KEYBOARD_SIGNALS, STICKER_PACK_SCREEN)
                  + (VIDEO_PRESETS_LEGACY, VIDEO_PRESETS, ROUND_VIDEO_RECORDER, ROUND_VIDEO_RECORDER_NEO, GIF_CONVERTER, VIDEO_FETCH)
                  + (CHAT_EDITOR_VIDEO,)
                  + tuple(rel for rel, _ in MEDIA_EDITOR_ACCENTS) + (MAKE_THEME, SEND_BUTTON)
                  + (ACCOUNT_MANAGER, BUILD_CONFIG)
                  + (FONT, CAMERA_ASSETS) + tuple(CAMERA_FONTS) + tuple(SIRI_VOCABULARY.format(lang) for lang in SIRI_PHRASES))
# The same inside upstream's submodules: (submodule, its repository, the
# files), each fetched at the commit the checkout pins for it.
SUBMODULES = ((TGCALLS, TGCALLS_URL, (CALL_ENGINE, CALL_CAPTURE, CALL_CAPTURE_HEADER)),)


class PatchError(Exception):
    pass


def src(indent, text):
    """A block of source: text dedented, then every line indented by indent
    (blank lines too, as Xcode leaves them), ending with a newline."""
    lines = textwrap.dedent(text).strip("\n").split("\n")
    return "".join(indent + line + "\n" for line in lines)


def lines_pattern(text):
    """A pattern for text whose blank lines may hold any indentation: Xcode
    indents them to the depth of the code around them."""
    body, end = (text[:-1], "\n") if text.endswith("\n") else (text, "")
    return "\n".join("[ \t]*" if not l.strip() else re.escape(l) for l in body.split("\n")) + end


# --- RSA key -----------------------------------------------------------------


def _der_read(data, pos, tag):
    if data[pos] != tag:
        raise PatchError(f"RSA key: DER tag {data[pos]:#x} at {pos}, expected {tag:#x}")
    pos += 1
    length = data[pos]
    pos += 1
    if length & 0x80:
        n = length & 0x7F
        length = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    return data[pos:pos + length], pos + length


def parse_pkcs1_der(der):
    """Returns (n, e) as big-endian bytes without leading zeros."""
    seq, end = _der_read(der, 0, 0x30)
    if end != len(der):
        raise PatchError("RSA key: trailing data after the key")
    n, pos = _der_read(seq, 0, 0x02)
    e, pos = _der_read(seq, pos, 0x02)
    if pos != len(seq):
        raise PatchError("RSA key: unexpected fields in the key")
    return n.lstrip(b"\0"), e.lstrip(b"\0")


def parse_pkcs1_public_key(pem):
    lines = [l.strip() for l in pem.strip().splitlines()]
    if not lines or lines[0] != "-----BEGIN RSA PUBLIC KEY-----" or lines[-1] != "-----END RSA PUBLIC KEY-----":
        raise PatchError("RSA key: expected a PKCS#1 PEM (BEGIN RSA PUBLIC KEY)")
    try:
        der = base64.b64decode("".join(lines[1:-1]), validate=True)
    except ValueError:
        raise PatchError("RSA key: the PEM body is not base64")
    return parse_pkcs1_der(der)


def _tl_bytes(b):
    if len(b) < 254:
        out = bytes([len(b)]) + b
    else:
        out = b"\xfe" + len(b).to_bytes(3, "little") + b
    return out + b"\0" * (-len(out) % 4)


def key_fingerprint(n, e):
    """MTProto fingerprint, as MTRsaFingerprint computes it: the low 64 bits
    of SHA1 over the TL-serialized modulus and exponent."""
    digest = hashlib.sha1(_tl_bytes(n) + _tl_bytes(e)).digest()
    return int.from_bytes(digest[-8:], "little")


def canonical_pem(n, e):
    def der_int(b):
        if b[0] & 0x80:
            b = b"\0" + b
        return b"\x02" + _der_len(len(b)) + b

    body = der_int(n) + der_int(e)
    der = b"\x30" + _der_len(len(body)) + body
    b64 = base64.b64encode(der).decode()
    lines = [b64[i:i + 64] for i in range(0, len(b64), 64)]
    return ["-----BEGIN RSA PUBLIC KEY-----", *lines, "-----END RSA PUBLIC KEY-----"]


def _der_len(n):
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def objc_key(pem, indent):
    """The key as an Objective-C string literal in MtProtoKit's layout: the
    first line after @", the others below it."""
    lines = [f'"{l}\\n"' for l in pem[:-1]] + [f'"{pem[-1]}"']
    return "@" + lines[0] + "".join(f"\n{indent}{l}" for l in lines[1:])


# --- edits -------------------------------------------------------------------


def is_unit_test(rel):
    """Whether a source file belongs to the unit tests, none of which are in
    the app: the directories Tests, RichTextEditorCoreTests, SiriIntentsTests,
    and the tests tgcalls keeps beside its sources."""
    return (any(part.endswith("Tests") for part in rel.split("/")[:-1])
            or rel.startswith(TGCALLS + "/") and rel.endswith("Test.cpp"))


class Tree:
    def __init__(self, root):
        self.root = pathlib.Path(root)
        if not (self.root / VERSIONS).is_file() or not (self.root / APP_BUILD).is_file():
            raise PatchError(f"{root}: not a TelegramMessenger/Telegram-iOS checkout")

    def path(self, rel):
        return self.root / rel

    def read(self, rel):
        return self.path(rel).read_text(encoding="utf-8")

    def write(self, rel, text):
        self.write_bytes(rel, text.encode("utf-8"))

    def write_bytes(self, rel, data):
        p = self.path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def unlink(self, rel):
        self.path(rel).unlink()

    def sha256(self, rel):
        p = self.path(rel)
        return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None

    def expect_file(self, rel, sha256):
        """The file must be the one of the pinned commit, byte for byte."""
        found = self.sha256(rel)
        if found != sha256:
            state = "missing" if found is None else f"SHA-256 {found}"
            raise PatchError(f"{rel}: {state}, expected {sha256}; upstream changed it")

    def replace_file(self, rel, sha256, data):
        self.expect_file(rel, sha256)
        self.write_bytes(rel, data)

    def add_file(self, rel, data):
        if self.path(rel).exists():
            raise PatchError(f"{rel}: already exists; upstream changed it")
        self.write_bytes(rel, data)

    def remove_file(self, rel, sha256):
        self.expect_file(rel, sha256)
        self.unlink(rel)

    def expect(self, rel, s, count=1):
        found = self.read(rel).count(s)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {s!r}, expected {count}; upstream changed it")

    def replace(self, rel, old, new, count=1):
        text = self.read(rel)
        found = text.count(old)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {old!r}, expected {count}")
        self.write(rel, text.replace(old, new))

    def replace_lines(self, rel, old, new, count=1):
        """replace(), but blank lines of old match whatever indentation."""
        text = self.read(rel)
        out, found = re.subn(lines_pattern(old), lambda _: new, text)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {old.strip()[:80]!r}..., expected {count}")
        self.write(rel, out)

    def replace_in_line(self, rel, anchor, edits):
        """Edits the one line that holds anchor: each (old, new, count) must
        occur exactly count times in it."""
        lines = self.read(rel).split("\n")
        hits = [i for i, line in enumerate(lines) if anchor in line]
        if len(hits) != 1:
            raise PatchError(f"{rel}: {len(hits)} lines with {anchor.strip()[:60]!r}..., expected 1; upstream changed it")
        line = lines[hits[0]]
        for old, new, count in edits:
            if line.count(old) != count:
                raise PatchError(f"{rel}: {line.count(old)} occurrences of {old!r} in the line of "
                                 f"{anchor.strip()[:40]!r}..., expected {count}")
            line = line.replace(old, new)
        lines[hits[0]] = line
        self.write(rel, "\n".join(lines))

    def replace_body(self, rel, head, tail, body, must_contain=()):
        """Replaces what lies between head and the first tail after it."""
        text = self.read(rel)
        if text.count(head) != 1:
            raise PatchError(f"{rel}: {text.count(head)} occurrences of {head!r}, expected 1")
        start = text.index(head) + len(head)
        end = text.find(tail, start)
        if end < 0:
            raise PatchError(f"{rel}: no {tail!r} after {head!r}")
        for s in must_contain:
            if s not in text[start:end]:
                raise PatchError(f"{rel}: the replaced block has no {s!r}; upstream changed it")
        self.write(rel, text[:start] + body + text[end:])

    def replace_block(self, rel, head, tail, block, must_contain=()):
        """Replaces head, the first tail after it and what lies between."""
        text = self.read(rel)
        if text.count(head) != 1:
            raise PatchError(f"{rel}: {text.count(head)} occurrences of {head!r}, expected 1")
        start = text.index(head)
        end = text.find(tail, start + len(head))
        if end < 0:
            raise PatchError(f"{rel}: no {tail!r} after {head!r}")
        for s in must_contain:
            if s not in text[start:end]:
                raise PatchError(f"{rel}: the replaced block has no {s!r}; upstream changed it")
        self.write(rel, text[:start] + block + text[end + len(tail):])

    def network_sources(self):
        for d in NETWORK_DIRS:
            base = self.root / d
            if not base.is_dir():
                raise PatchError(f"{d}: missing; not a full checkout of the network code")
            for p in sorted(base.rglob("*")):
                rel = p.relative_to(self.root).as_posix()
                if p.is_file() and p.suffix in (".swift", ".m", ".h", ".mm", ".c", ".cpp") and not is_unit_test(rel):
                    yield rel


# The modules Telegram's macOS app shares with the iOS one: its checkout has
# this repository as a submodule and tgcalls beside it.
CORE_DIRS = ("submodules/TelegramCore/", "submodules/TelegramApi/", "submodules/MtProtoKit/", "submodules/Postbox/",
             "submodules/TelegramVoip/", "submodules/TgVoipWebrtc/", "third-party/td/")


class CoreTree(Tree):
    """A checkout of which only the shared modules are patched: the edits and
    checks of any other file are left out. tgcalls may be a directory of its
    own."""

    def __init__(self, root, tgcalls=None):
        super().__init__(root)
        self.tgcalls = pathlib.Path(tgcalls) if tgcalls else None

    def path(self, rel):
        if self.tgcalls and rel.startswith(TGCALLS + "/"):
            return self.tgcalls / rel[len(TGCALLS) + 1:]
        return super().path(rel)

    def write_bytes(self, rel, data):
        if rel.startswith(CORE_DIRS):
            super().write_bytes(rel, data)


def _core_only(name):
    edit = getattr(Tree, name)

    def wrapped(self, rel, *args, **kwargs):
        if rel.startswith(CORE_DIRS):
            edit(self, rel, *args, **kwargs)
    return wrapped


for _name in ("unlink", "expect_file", "replace_file", "add_file", "remove_file", "expect", "replace", "replace_lines",
              "replace_in_line", "replace_body", "replace_block"):
    setattr(CoreTree, _name, _core_only(_name))


# --- configuration -----------------------------------------------------------


def load_env(path):
    out = {}
    for n, line in enumerate(pathlib.Path(path).read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep:
            raise PatchError(f"{path}:{n}: expected KEY=VALUE")
        out[key.strip()] = value.strip()
    return out


class Config:
    def __init__(self, upstream, app, server_ipv4, server_port, server_ipv6, rsa_pem, team_id, dev_cdn_http="",
                 edge_urls=""):
        def need(env, key):
            if not env.get(key):
                raise PatchError(f"{key} is not set")
            return env[key]

        self.layer = int(need(upstream, "UPSTREAM_LAYER"))
        self.version = need(upstream, "UPSTREAM_VERSION")
        self.xcode = need(upstream, "XCODE_VERSION")
        self.bazel = need(upstream, "BAZEL_VERSION")

        self.bundle_id = need(app, "PLUMA_BUNDLE_ID")
        if not re.fullmatch(r"[a-z][a-z0-9-]*(\.[a-z][a-z0-9-]*)+", self.bundle_id):
            raise PatchError(f"PLUMA_BUNDLE_ID {self.bundle_id!r} is not a reverse-DNS bundle ID")
        self.app_name = need(app, "PLUMA_APP_NAME")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .-]{0,14}", self.app_name):
            raise PatchError(f"PLUMA_APP_NAME {self.app_name!r}: up to 15 letters, digits, spaces, dots and dashes")
        self.url_scheme = need(app, "PLUMA_URL_SCHEME")
        if not re.fullmatch(r"[a-z][a-z0-9+.-]*", self.url_scheme) or self.url_scheme in ("tg", "telegram", "tonsite"):
            raise PatchError(f"PLUMA_URL_SCHEME {self.url_scheme!r}: a URL scheme of Pluma's own")
        self.api_id = int(need(app, "PLUMA_API_ID"))
        if self.api_id <= 0:
            raise PatchError("PLUMA_API_ID must be positive")
        self.api_hash = need(app, "PLUMA_API_HASH")
        if not re.fullmatch(r"[0-9a-f]{32}", self.api_hash):
            raise PatchError("PLUMA_API_HASH must be 32 lowercase hex digits")

        self.team_id = team_id
        if not re.fullmatch(r"[A-Z0-9]{10}", team_id or ""):
            raise PatchError(f"Team ID {team_id!r} is not an Apple Team ID (10 letters and digits)")

        try:
            self.ipv4 = str(ipaddress.IPv4Address(server_ipv4))
        except ValueError:
            raise PatchError(f"server IPv4 {server_ipv4!r} is not an IPv4 address (MtProtoKit needs an address, not a name)")
        self.ipv6 = None
        if server_ipv6:
            try:
                self.ipv6 = str(ipaddress.IPv6Address(server_ipv6))
            except ValueError:
                raise PatchError(f"server IPv6 {server_ipv6!r} is not an IPv6 address")
        for a in filter(None, (self.ipv4, self.ipv6)):
            if any(ipaddress.ip_address(a) in net for net in TELEGRAM_NETWORKS):
                raise PatchError(f"server address {a} is Telegram's")
        try:
            self.port = int(server_port)
        except ValueError:
            self.port = 0
        if not 0 < self.port < 65536:
            raise PatchError(f"server port {server_port!r} is not a port")

        # A development build (configure.sh dev): the address of the
        # development server, to which the HTTPS CDN takes plain HTTP as well
        # (the stand's fake CDN). None for a build for a real server.
        self.dev_cdn_http = None
        if dev_cdn_http:
            try:
                self.dev_cdn_http = str(ipaddress.ip_address(dev_cdn_http))
            except ValueError:
                raise PatchError(f"development HTTP host {dev_cdn_http!r} is not an IP address")

        # The Music capability (task 143): the version of pluma_music the app
        # declares, 0 for none. With "dev" a build for a real server does not
        # declare it.
        self.music = need(app, "PLUMA_MUSIC")
        if self.music not in ("dev", "release"):
            raise PatchError(f"PLUMA_MUSIC {self.music!r}: \"dev\" (only builds for the development server) or \"release\"")
        try:
            version = music_schema.own()[0]
        except music_schema.SchemaError as e:
            raise PatchError(str(e)) from None
        self.music_version = version if self.music == "release" or self.dev_cdn_http else 0

        # The edges of the server through a CDN (task 109): none, or 1 to 4
        # wss:// addresses in the order the app tries them.
        self.edge_urls = parse_edge_urls(edge_urls)

        self.n, self.e = parse_pkcs1_public_key(rsa_pem)
        # MtProtoKit turns the PKCS#1 key into a SubjectPublicKeyInfo by
        # gluing on the header of a 2048-bit key (MTRsa.m).
        if len(self.n) * 8 != 2048 or int.from_bytes(self.e, "big") != 65537:
            raise PatchError(f"RSA key: {len(self.n) * 8} bits, exponent {int.from_bytes(self.e, 'big')}; "
                             "the clients expect 2048 bits and 65537")
        self.rsa_pem = canonical_pem(self.n, self.e)
        self.fingerprint = key_fingerprint(self.n, self.e)
        if self.fingerprint in TELEGRAM_FINGERPRINTS:
            raise PatchError("RSA key: this is Telegram's key")

    def build_configuration(self):
        """The configuration of Make.py (build-system/appstore-configuration.json
        is upstream's)."""
        return {
            "bundle_id": self.bundle_id,
            "api_id": str(self.api_id),
            "api_hash": self.api_hash,
            "team_id": self.team_id,
            # No App Store or in-app purchases.
            # A public build, as the App Store's: no internal debug features,
            # and among them the reflector benchmark against Telegram's
            # servers (TelegramUI AppDelegate).
            "is_internal_build": "false",
            "is_appstore_build": "true",
            "appstore_id": "0",
            "app_specific_url_scheme": self.url_scheme,
            "premium_iap_product_id": "",
            # Siri and iCloud need capabilities of their own; iCloud was one
            # more source of Telegram's backup addresses.
            "enable_siri": False,
            "enable_icloud": False,
        }


# --- the patch ---------------------------------------------------------------


SEED_OLD = src(" " * 12, """
    let seedAddressList: [Int: [String]]

    if testingEnvironment {
        seedAddressList = [
            1: ["149.154.175.10"],
            2: ["149.154.167.40"],
            3: ["149.154.175.117"]
        ]
    } else {
        seedAddressList = [
            1: ["149.154.175.50", "2001:b28:f23d:f001::a"],
            2: ["149.154.167.50", "95.161.76.100", "2001:67c:4e8:f002::a"],
            3: ["149.154.175.100", "2001:b28:f23d:f003::a"],
            4: ["149.154.167.91", "2001:67c:4e8:f004::a"],
            5: ["149.154.171.5", "2001:b28:f23f:f005::a"]
        ]
    }

    for (id, ips) in seedAddressList {
        context.setSeedAddressSetForDatacenterWithId(id, seedAddressSet: MTDatacenterAddressSet(addressList: ips.map { MTDatacenterAddress(ip: $0, port: 443, preferForMedia: false, restrictToTcp: false, cdn: false, preferForProxy: false, secret: nil) }))
    }
""")

CLOUD_SOURCE_OLD = src(" " * 12, """
    var wrappedAdditionalSource: MTSignal?
    #if os(iOS)
    if #available(iOS 10.0, *), !supplementary, arguments.isICloudEnabled {
        var cloudDataContextValue: CloudDataContext?
        if let value = cloudDataContext.with({ $0 }) {
            cloudDataContextValue = value
        } else {
            cloudDataContextValue = makeCloudDataContext(encryptionProvider: arguments.encryptionProvider)
            let _ = cloudDataContext.swap(cloudDataContextValue)
        }

        if let cloudDataContext = cloudDataContextValue {
            wrappedAdditionalSource = MTSignal(generator: { subscriber in
                let disposable = cloudDataContext.get(phoneNumber: .single(phoneNumber)).start(next: { value in
                    subscriber?.putNext(value)
                }, completed: {
                    subscriber?.putCompletion()
                })
                return MTBlockDisposable(block: {
                    disposable.dispose()
                })
            })
        }
    }
    #endif
""")

DISCOVER_OLD = ("                context.setDiscoverBackupAddressListSignal(MTBackupAddressSignals.fetchBackupIps(testingEnvironment, "
                "currentContext: context, additionalSource: wrappedAdditionalSource, phoneNumber: phoneNumber, "
                "mainDatacenterId: datacenterId))\n")

INITIAL_DC_OLD = src(" " * 24, """
    #if DEBUG
    let initialDatacenterId: Int = 1
    #else
    let initialDatacenterId: Int = 2
    #endif
""")

WARMUP_OLD = src(" " * 12, """
    var datacenterIds: [Int] = [1, 2]
    if testingEnvironment {
        datacenterIds = [3]
    } else {
        datacenterIds.append(contentsOf: [4])
    }
""")

# Upstream's list of a call's connections, with no reflector of Telegram's
# added (12.9.2 added one for the 12.0.0 protocol; the release dropped it).
CALL_CONNECTIONS = ("                let unfilteredConnections: [CallSessionConnection]\n"
                    "                unfilteredConnections = [connections.primary] + connections.alternatives\n"
                    "\n"
                    "                var reflectorIdList: [Int64] = []\n")

# How a proxy's host name resolves: the system resolver, with the host name
# itself after 10 s; the release dropped the query to Google's DNS-over-HTTPS.
DNS_NATIVE = ("    return [[[self resolveHostnameNative:hostname port:port] timeout:10.0 onQueue:[MTQueue concurrentDefaultQueue] "
              "orSignal:[MTSignal single:hostname]] take:1];\n")

BACKUP_HEAD = ("+ (MTSignal * _Nonnull)fetchBackupIps:(bool)isTestingEnvironment currentContext:(MTContext * _Nonnull)currentContext "
               "additionalSource:(MTSignal * _Nullable)additionalSource phoneNumber:(NSString * _Nullable)phoneNumber "
               "mainDatacenterId:(NSInteger)mainDatacenterId {\n")
BACKUP_BODY = ("    // pluma: no backup addresses. The DNS and CloudKit records they come\n"
               "    // from are Telegram's and point at Telegram.\n"
               "    return [MTSignal complete];")

EXTENSIONS = src(" " * 4, """
    extensions = select({
        ":disableExtensionsSetting": [],
        "//conditions:default": [
            ":ShareExtension",
            ":NotificationContentExtension",
            ":NotificationServiceExtension" + notificationServiceExtensionVersion,
            ":IntentsExtension",
            ":WidgetExtension",
            ":BroadcastUploadExtension",
        ] + ([":WidgetRuntimeExtension"] if telegram_has_widget_runtime_extension else []),
    }),
""")


def required_configuration_keys(tree):
    text = tree.read(BUILD_CONFIGURATION)
    m = re.search(r"required_keys = \[(.*?)\]", text, re.S)
    if not m:
        raise PatchError(f"{BUILD_CONFIGURATION}: no required_keys; upstream changed it")
    return set(re.findall(r"'([a-z_]+)'", m.group(1)))


def patch_network(tree, c):
    """MtProtoKit and TelegramCore's network: the Pluma server alone."""
    # The schema layer the server speaks (ADR 0008 of the server repository).
    tree.expect(SERIALIZATION, f"    public func currentLayer() -> UInt {{\n        return {c.layer}\n    }}\n")

    # MtProtoKit: one datacenter, the Pluma server, for the production and
    # the test backend alike.
    addresses = ", ".join(f'"{a}"' for a in (c.ipv4, c.ipv6) if a)
    seed = src(" " * 12, f"""
        // pluma: a single datacenter, the Pluma server, on both backends.
        let seedAddressList: [Int: [String]] = [
            1: [{addresses}]
        ]

        for (id, ips) in seedAddressList {{
            context.setSeedAddressSetForDatacenterWithId(id, seedAddressSet: MTDatacenterAddressSet(addressList: ips.map {{ MTDatacenterAddress(ip: $0, port: {c.port}, preferForMedia: false, restrictToTcp: false, cdn: false, preferForProxy: false, secret: nil) }}))
        }}
    """)
    tree.replace_lines(NETWORK, SEED_OLD, seed)

    # A fresh install starts on it, and the only keys it makes ahead are for it.
    tree.replace_lines(ACCOUNT, INITIAL_DC_OLD,
                 src(" " * 24, """
                     // pluma: the server is datacenter 1.
                     let initialDatacenterId: Int = 1
                 """))
    tree.replace_lines(ACCOUNT, WARMUP_OLD,
                 src(" " * 12, """
                     // pluma: the server is the only datacenter, on both backends.
                     let datacenterIds: [Int] = [1]
                 """))

    # No backup addresses: Telegram publishes them in DNS records (fetched
    # over Google's DNS-over-HTTPS) and in CloudKit, and they point at
    # Telegram. The caller, and the library as well.
    tree.replace_lines(NETWORK, CLOUD_SOURCE_OLD,
                 "            // pluma: no backup addresses from CloudKit (see below).\n")
    tree.replace(NETWORK, DISCOVER_OLD,
                 "                // pluma: no backup addresses; Telegram's DNS and CloudKit records point at Telegram.\n")
    tree.replace_body(BACKUP, BACKUP_HEAD, "\n}\n\n@end\n", BACKUP_BODY,
                      must_contain=("fetchBackupIpsResolveGoogle:", "fetchConfigFromAddress:"))
    # Proxy host names resolve through the system, not Google's DNS-over-HTTPS:
    # upstream's code already, and it must stay so.
    tree.expect(DNS, DNS_NATIVE)

    # MtProtoKit: the server key replaces Telegram's production and test
    # keys (the key is chosen by the fingerprint the server announces).
    key = objc_key(c.rsa_pem, " " * 13)
    keys = ("    dispatch_once(&onceToken, ^{\n"
            "        // pluma: the key of the Pluma server, for both backends.\n"
            "        testingPublicKeys = @[\n"
            f"            [[MTDatacenterAuthPublicKey alloc] initWithPublicKey:{key}]\n"
            "        ];\n"
            "\n"
            "        productionPublicKeys = @[\n"
            f"            [[MTDatacenterAuthPublicKey alloc] initWithPublicKey:{key}]\n"
            "        ];\n"
            "    });\n")
    tree.replace_block(AUTH_KEYS, "    dispatch_once(&onceToken, ^{\n        testingPublicKeys = @[\n", "    });\n", keys,
                       must_contain=TELEGRAM_KEY_LINES[:2])
    # The key of Telegram's backup address records: the records are off, and
    # none of Telegram's keys stays in the client.
    tree.replace_block(ENCRYPTION, '    NSString *keyString = @"-----BEGIN RSA PUBLIC KEY-----\\n"\n',
                       '"-----END RSA PUBLIC KEY-----";\n',
                       "    // pluma: the server's key; Telegram's backup address records are off.\n"
                       f"    NSString *keyString = {objc_key(c.rsa_pem, '')};\n",
                       must_contain=(TELEGRAM_KEY_LINES[2],))

    tree.replace(NETWORK_ENGINE, NETWORK_ENGINE_DEFAULT_OLD, NETWORK_ENGINE_DEFAULT)

    # Calls: the reflectors are the server's, none of Telegram's is added.
    tree.expect(CALLS, CALL_CONNECTIONS)


def patch_core(tree, c):
    """The edits of the shared modules (CORE_DIRS) alone, for a CoreTree: what
    another app made of them takes from here. patch() makes them all."""
    patch_network(tree, c)
    patch_code_names(tree, c)
    patch_links(tree)
    patch_identity(tree)
    patch_saved_tags(tree)
    patch_premium_stickers(tree)
    patch_app_update(tree)
    patch_call_parameters(tree)
    patch_group_calls(tree)
    patch_cdn_downloads(tree, c)
    patch_edges(tree, c)
    patch_mention_all(tree)
    patch_upload_restart(tree)
    patch_music_core(tree)


def patch(tree, c):
    # The upstream is the one upstream.env describes: the version and the
    # toolchain the CI installs.
    versions = json.loads(tree.read(VERSIONS))
    for key, want in (("app", c.version), ("xcode", c.xcode)):
        if versions.get(key) != want:
            raise PatchError(f"{VERSIONS}: {key} is {versions.get(key)!r}, upstream.env says {want!r}")
    if versions.get("bazel", "").split(":")[0] != c.bazel:
        raise PatchError(f"{VERSIONS}: bazel is {versions.get('bazel')!r}, upstream.env says {c.bazel!r}")

    # What ci/build.sh relies on in Make.py: the build configurations, the
    # code signing modes, the caches; and the targets the profiles are for.
    for s in ("elif configuration == 'debug_sim_arm64':", "elif configuration == 'release_sim_arm64':",
              "elif configuration == 'release_arm64':",
              "    codesigning_group.add_argument(\n        '--xcodeManagedCodesigning',",
              "    codesigning_group.add_argument(\n        '--codesigningInformationPath',",
              "    cacheTypeGroup.add_argument(\n        '--cacheDir',",
              "    parser.add_argument(\n        '--bazelUserRoot',",
              "    buildParser.add_argument(\n        '--continueOnError',"):
        tree.expect(MAKE, s)
    for suffix, name, _ in TARGETS:
        tree.expect(BUILD_CONFIGURATION, f"'{suffix}': '{name}'")
    tree.expect(APP_BUILD, EXTENSIONS)
    tree.expect(APP_BUILD, '    name = "disableProvisioningProfiles",\n')
    tree.expect(APP_BUILD, '        ":disableProvisioningProfilesSetting": None,\n', count=10)
    tree.expect(APP_BUILD, "        <string>group.{telegram_bundle_id}</string>\n")

    patch_network(tree, c)

    # New sections that open on the server's app config alone, which does not
    # turn them on: they must stay behind it.
    for rel, s in OFF_BY_SERVER:
        tree.expect(rel, s)

    # The name under the icon and in the share sheet, and the URL scheme of
    # the app's own links (the widget opens the app with it). The bundle ID,
    # the extensions' IDs and the App Group follow from the build
    # configuration.
    tree.replace(APP_BUILD, "    <key>CFBundleDisplayName</key>\n    <string>Telegram</string>\n",
                 f"    <key>CFBundleDisplayName</key>\n    <string>{c.app_name}</string>\n", count=2)
    tree.replace(APP_BUILD, "    <key>CFBundleName</key>\n    <string>Telegram</string>\n",
                 f"    <key>CFBundleName</key>\n    <string>{c.app_name}</string>\n", count=7)
    tree.replace(APP_BUILD, "                <string>telegram</string>\n",
                 f"                <string>{c.url_scheme}</string>\n")

    patch_brand(tree)
    patch_intro_mark(tree)
    patch_names(tree, c)
    patch_scheme(tree, c)
    patch_login_codes(tree, c)
    patch_client_links(tree)
    patch_links(tree)
    patch_palette(tree)
    patch_identity(tree)
    patch_support(tree)
    patch_birthdays(tree)
    patch_app_badge(tree)
    patch_read_date(tree)
    patch_saved_tags(tree)
    patch_premium_stickers(tree)
    premium_for_everyone(tree)
    patch_business(tree)
    patch_speech_default(tree)
    patch_speech_language(tree)
    patch_no_ai_editor(tree)
    patch_translate_emojify(tree)
    patch_app_update(tree)
    patch_video_quality(tree)
    patch_store(tree, c)
    patch_call_parameters(tree)
    patch_service_account(tree)
    patch_group_calls(tree)
    patch_call_colors(tree)
    patch_app_colors(tree)
    patch_upstream_texts(tree)
    patch_premium_colors(tree)
    patch_cdn_downloads(tree, c)
    patch_edges(tree, c)
    patch_mention_all(tree)
    patch_round_video_length(tree)
    patch_upload_restart(tree)
    patch_music(tree)
    patch_music_core(tree)
    patch_music_app(tree, c)

    # The build configuration of Make.py, with exactly the keys it reads.
    conf = c.build_configuration()
    want = required_configuration_keys(tree)
    if set(conf) != want:
        raise PatchError(f"{BUILD_CONFIGURATION}: Make.py reads {sorted(want)}, the patch writes {sorted(conf)}")
    tree.write(CONFIGURATION, json.dumps(conf, indent=2) + "\n")

    # The Bazel flags of ci/build.sh (the caches; simulator builds without
    # provisioning profiles): Make.py passes no flags of its own choosing.
    rc = tree.read(BAZELRC)
    if "try-import" in rc or PLUMA_BAZELRC in rc:
        raise PatchError(f"{BAZELRC}: already imports a file; upstream changed it")
    tree.write(BAZELRC, rc + ("" if rc.endswith("\n") else "\n")
               + "\n# pluma: the flags of ci/build.sh.\n"
               + f"try-import %workspace%/{PLUMA_BAZELRC}\n")


ALTERNATE_ICONS_OLD = """alternate_icon_folders = [
    "BlackIcon",
    "BlackClassicIcon",
    "BlackFilledIcon",
    "BlueIcon",
    "BlueClassicIcon",
    "BlueFilledIcon",
    "WhiteFilledIcon",
    "New1",
    "New2",
    "Premium",
    "PremiumBlack",
    "PremiumTurbo",
]
"""

APP_ICONS_OLD = src(" " * 16, """
    var icons = [
        PresentationAppIcon(name: "BlueIcon", imageName: "BlueIcon", isDefault: buildConfig.isAppStoreBuild),
        PresentationAppIcon(name: "New2", imageName: "New2"),
        PresentationAppIcon(name: "New1", imageName: "New1"),
        PresentationAppIcon(name: "BlackIcon", imageName: "BlackIcon"),
        PresentationAppIcon(name: "BlueClassicIcon", imageName: "BlueClassicIcon"),
        PresentationAppIcon(name: "BlackClassicIcon", imageName: "BlackClassicIcon"),
        PresentationAppIcon(name: "BlueFilledIcon", imageName: "BlueFilledIcon"),
        PresentationAppIcon(name: "BlackFilledIcon", imageName: "BlackFilledIcon")
    ]
    if buildConfig.isInternalBuild {
        icons.append(PresentationAppIcon(name: "WhiteFilledIcon", imageName: "WhiteFilledIcon"))
    }

    icons.append(PresentationAppIcon(name: "Premium", imageName: "Premium", isPremium: true))
    icons.append(PresentationAppIcon(name: "PremiumTurbo", imageName: "PremiumTurbo", isPremium: true))
    icons.append(PresentationAppIcon(name: "PremiumBlack", imageName: "PremiumBlack", isPremium: true))

    return icons
""")

# The intro's pages, made in viewDidLoad of RMIntroViewController. The first
# one's title is Tour.Title1, the name ("Pluma" after the renaming); the
# Android app shows the wordmark there instead (IntroActivity: an ImageSpan of
# R.drawable.telegram_logo over Page1Title, tinted with the colour of action
# bar titles at 90%), and so does this one, in the colour of the intro's text
# at 90%. The label stays and only its text changes, so animateIn, which moves
# it, and the text snapshot work as before. The other pages keep their titles.
INTRO_PAGES = ("        [_pageScrollView addSubview:p];\n"
               "    }\n")
INTRO_PAGE_ZERO = "    [_pageScrollView setPage:0];\n"
# The intro's animations, the pictures of its pages, are an OpenGL ES view
# that loadGL makes; upstream returns from it at once in an arm64 simulator
# build, with no reason given, and the pages show nothing there. Pluma's
# simulator builds are arm64 only and are where the intro is checked, so they
# make the view as devices do. Device builds compile the same code either way.
INTRO_GL_OLD = ("    }\n#else\n#if TARGET_OS_SIMULATOR && defined(__aarch64__)\n"
                "    return;\n#endif\n")
INTRO_GL = "    }\n#else\n    // pluma: the GL view in the arm64 simulator too, as on devices.\n"
INTRO_WORDMARK = src(" " * 4, """
    // pluma: the title of the first page is the wordmark, as in the Android
    // app: in the colour of the text at 90%, its baseline on the title's (5 pt
    // above the bottom of the image, brand/render.sh). VoiceOver reads the name.
    UIImage *wordmarkMask = [UIImage imageNamed:@"pluma_wordmark.png"];
    if (wordmarkMask != nil) {
        UIColor *wordmarkColor = [_primaryColor colorWithAlphaComponent:0.9];
        UIGraphicsImageRendererFormat *wordmarkFormat = [UIGraphicsImageRendererFormat preferredFormat];
        wordmarkFormat.scale = wordmarkMask.scale;
        UIImage *wordmark = [[[UIGraphicsImageRenderer alloc] initWithSize:wordmarkMask.size format:wordmarkFormat] imageWithActions:^(__unused UIGraphicsImageRendererContext *context) {
            CGRect rect = CGRectMake(0.0, 0.0, wordmarkMask.size.width, wordmarkMask.size.height);
            [wordmarkMask drawInRect:rect];
            [wordmarkColor setFill];
            UIRectFillUsingBlendMode(rect, kCGBlendModeSourceIn);
        }];
        NSTextAttachment *attachment = [[NSTextAttachment alloc] init];
        attachment.image = [wordmark imageWithRenderingMode:UIImageRenderingModeAlwaysOriginal];
        attachment.bounds = CGRectMake(0.0, -5.0, wordmark.size.width, wordmark.size.height);
        RMIntroPageView *firstPage = _pageViews.firstObject;
        NSMutableParagraphStyle *titleStyle = [[NSMutableParagraphStyle alloc] init];
        titleStyle.alignment = NSTextAlignmentCenter;
        NSMutableAttributedString *title = [[NSMutableAttributedString alloc] initWithAttributedString:[NSAttributedString attributedStringWithAttachment:attachment]];
        [title addAttributes:@{NSFontAttributeName: firstPage.headerLabel.font, NSParagraphStyleAttributeName: titleStyle} range:NSMakeRange(0, title.length)];
        firstPage.headerLabel.attributedText = title;
        firstPage.headerLabel.accessibilityLabel = _headlines.firstObject;
    }
""")


def brand_files():
    """The files of brand/ios, as paths relative to it."""
    if not BRAND.is_dir():
        raise PatchError(f"{BRAND}: missing (brand/render.sh)")
    return sorted(p.relative_to(BRAND).as_posix() for p in BRAND.rglob("*")
                  if p.is_file() and not p.name.startswith("."))


def patch_brand(tree):
    """Pluma's images in place of Telegram's: the app icon and the alternate
    one, the logos of the quick action, the context menu, calls and QR codes,
    the laptop of Settings > Devices and the first page of the intro (blank
    textures where the sphere was, the mark writing itself, the wordmark as its
    title)."""
    want = sorted(set(BRAND_REPLACED) | set(BRAND_ADDED))
    if brand_files() != want:
        raise PatchError(f"brand/ios holds {brand_files()}, the patch expects {want}; "
                         "re-run brand/render.sh or update BRAND_* in ci/patch.py")
    for rel, sha256 in BRAND_REPLACED.items():
        tree.replace_file(rel, sha256, (BRAND / rel).read_bytes())
    for rel, sha256 in BRAND_REMOVED.items():
        tree.remove_file(rel, sha256)
    for rel in BRAND_ADDED:
        tree.add_file(rel, (BRAND / rel).read_bytes())

    # One alternate icon, Pluma's, in the folder of the one the app counts as
    # its default (BlueIcon: the icon picker, the theme file type); the
    # others are Telegram's, so the bundle carries them no more and the
    # picker does not offer them.
    tree.replace(APP_BUILD, ALTERNATE_ICONS_OLD,
                 "# pluma: Pluma's icon only, in the folder the app counts as its default.\n"
                 "alternate_icon_folders = [\n"
                 '    "BlueIcon",\n'
                 "]\n")
    tree.replace_lines(APP_DELEGATE, APP_ICONS_OLD, src(" " * 16, """
        // pluma: Pluma's icon only; the others are Telegram's.
        return [
            PresentationAppIcon(name: "BlueIcon", imageName: "BlueIcon", isDefault: buildConfig.isAppStoreBuild)
        ]
    """))

    # The intro: the wordmark as the title of its first page, the page of the
    # name (Tour.Title1); sage instead of Telegram's blues behind the pages
    # "Powerful" (#4F6E52) and "Cloud-Based" (#6F8F72).
    tree.expect(INTRO_CONTROLLER, '_headlines = @[ _englishStrings[@"Tour.Title1"], ')
    tree.replace(INTRO_CONTROLLER, INTRO_PAGES + INTRO_PAGE_ZERO, INTRO_PAGES + INTRO_WORDMARK + INTRO_PAGE_ZERO)
    tree.replace(INTRO_CONTROLLER, INTRO_GL_OLD, INTRO_GL)
    tree.replace(INTRO_ANIMATIONS, "    vec4 powerful_bg_color = {47/255., 90/255., 131/255., 1};\n",
                 "    vec4 powerful_bg_color = {79/255., 110/255., 82/255., 1}; // pluma: #4F6E52\n")
    tree.replace(INTRO_ANIMATIONS, "    vec4 cloud_color = {42/255., 180/255., 247/255., 1};\n",
                 "    vec4 cloud_color = {111/255., 143/255., 114/255., 1}; // pluma: #6F8F72\n")


# --- the intro's first page --------------------------------------------------
#
# The first page of the intro shows the mark writing itself, as Pluma's site
# does (writeMark of its components/mark.ts), above the wordmark: no disc and no
# paper plane. The mark is pluma_mark_write.json (brand/mark_write.py), which
# the screen that hosts the intro, AuthorizationSequenceSplashController,
# plays with the app's own Lottie player (ManagedAnimationNode, rlottie, as the
# sign-in screens play theirs) and hands to RMIntroViewController as a view.
# The kit's ink on light themes; on dark ones the ink of the app icon's dark
# appearance (brand/render.sh) by colour replacement, which rlottie applies to
# each colour of the file once, by its exact RGB (applyReplacements of the
# rlottie submodule). The intro lays the view out over its GL view, brings it in
# with the GL view (animateIn), shows it while it is on screen on its first
# page, fades it with the scroll, and asks the host to write it from its start
# whenever the page appears; with Reduce Motion the host shows the finished
# mark.
#
# The GL view still draws on the first page, but nothing that shows at rest.
# The textures of the sphere and the plane are transparent (BRAND_REPLACED),
# and the intro fills the sphere's texture with its background colour before
# it draws the image on it (setup_texture of texture_helper.m, with the colour
# setupGL passes), so the sphere is an opaque square of that colour. On the
# first page the GL view draws the next page's speedometer (fast_body) and that
# square over it, a little larger (on_draw_frame of animations.c, LAYER0 and
# LAYER4): the blank sphere is the mask that hides the speedometer. As the page
# changes, the square fades over the speedometer, in over 0.24 s and out over
# 0.3 s, and the mark fades in and out over the same times, so the mark and the
# speedometer cross-fade, as Telegram's sphere and the speedometer do. Nothing
# here edits those lines, but the page relies on them, so the patch pins them
# (INTRO_SPHERE_MASK): without them the speedometer would show under the mark.
#
# The pages are one group between the status bar and the start button, placed
# by the first page: the mark 128 pt high, the wordmark's glyphs 32 pt under it,
# the group at 0.44 of the free space (PlumaIntroMarkHeight, PlumaIntroMarkGap,
# PlumaIntroGroupBias). The free space starts where the app's own screens start
# under the status bar: the host passes the larger of its layout's status bar
# height and top safe inset, which Display takes from its DeviceMetrics, not
# from UIKit's safe area (the status bar is 54 pt on the screens of the iPhone
# 14 Pro to 16 Pro Max, more only when UIKit's status bar frame is taller).
# Upstream places the pages at fixed heights from the top for each screen size
# and leaves all the height of newer phones between the dots and the button.
# The start button keeps upstream's place; the pictures of the other pages end
# where the mark ends, so their titles sit under them about as the wordmark sits
# under the mark. The GL view, opaque, then reaches over the titles' frames, so
# loadGL puts it under everything, as on the first load, when it makes the view
# again after the intro was away.

# Upstream's lines that make the blank sphere the mask of the first page: the
# intro fills the sphere's texture with its background colour; the sphere is
# as large as the speedometer; on the first page the speedometer is drawn
# first, then the sphere over it, opaque 0.24 s after the page changes to it
# (and already when the GL view starts on it: animations.c times the fade from
# the last change of page only).
INTRO_SPHERE_MASK = (
    (INTRO_TEXTURES, src(" " * 4, """
        if ([fileName isEqualToString:@"telegram_sphere.png"]) {
            CGContextSetFillColorWithColor(spriteContext, color.CGColor);
            CGContextFillRect(spriteContext, CGRectMake(0, 0, width, height));
        }
    """)),
    (INTRO_CONTROLLER, "    UIColor *color = _backgroundColor;\n"),
    (INTRO_CONTROLLER, '    set_telegram_textures(setup_texture(@"telegram_sphere.png", color), '),
    (INTRO_ANIMATIONS, "    telegram_sphere = create_textured_rectangle(CSizeMake(148, 148), telegram_sphere_texture);\n"),
    (INTRO_ANIMATIONS, "    fast_body = create_textured_rectangle(CSizeMake(148, 148), fast_body_texture);\n"),
    (INTRO_ANIMATIONS, ("    // LAYER0 - PREPARATION ///// ///// ///// ///// ///// ///// ///// /////\n"
                        "    if (current_page == 0)\n    {\n        rglNormalDraw();\n\n"
                        "        telegram_sphere.params.alpha = 1;\n\n        scale = 1;\n\n"
                        "        float alpha = 1;\n        if (direct == 0) {\n"
                        "            alpha = t(0, 1, 0, duration_const, Linear);\n\n            scale = 1;\n\n"
                        "            fast_body.params.alpha = 1;\n"
                        "            fast_body.params.scale = xyzMake(scale, scale, 1);\n"
                        "            draw_textured_shape(&fast_body, main_matrix, NORMAL);\n        }\n")),
    (INTRO_ANIMATIONS, ("    // LAYER4 - DETAILS ///// ///// ///// ///// ///// ///// ///// /////\n"
                        "    if (current_page == 0)\n    {\n        rglNormalDraw();\n\n"
                        "        if (direct == 0) {\n\n"
                        "            telegram_sphere.params.alpha = t(0, 1, 0, duration_const*.8, Linear);\n\n"
                        "            scale = 1.005;\n\n"
                        "            telegram_sphere.params.scale = xyzMake(scale, scale, 1);\n"
                        "            draw_textured_shape(&telegram_sphere, main_matrix, NORMAL);\n")),
)

INTRO_LAYOUT_CONSTANTS = "\n" + src("", """
    // pluma: the layout of the first page, which places all of them: its mark
    // PlumaIntroMarkHeight pt high (the ink, strokes included), the glyphs of
    // the wordmark PlumaIntroMarkGap pt under it, and the group of the mark, the
    // wordmark, the text and the dots at PlumaIntroGroupBias of the free space
    // between the top inset and the start button.
    static const CGFloat PlumaIntroMarkHeight = 128.0;
    static const CGFloat PlumaIntroMarkGap = 32.0;
    static const CGFloat PlumaIntroGroupBias = 0.44;
    // The mark's animation, pluma_mark_write.json (brand/mark_write.py): a canvas
    // of 512 units, the ink of the mark at rest within x 79.6-433.1, y 99.95-405.15.
    static const CGFloat PlumaIntroMarkCanvas = 512.0;
    static const CGFloat PlumaIntroMarkInkLeft = 79.6;
    static const CGFloat PlumaIntroMarkInkTop = 99.95;
    static const CGFloat PlumaIntroMarkInkRight = 433.1;
    static const CGFloat PlumaIntroMarkInkBottom = 405.15;

    // The side of the mark's view in whole points, so that its canvas is drawn
    // pixel for pixel; the ink is then PlumaIntroMarkHeight high to 0.2 pt.
    static CGFloat PlumaIntroMarkSide(void)
    {
        return ceil(PlumaIntroMarkCanvas * PlumaIntroMarkHeight / (PlumaIntroMarkInkBottom - PlumaIntroMarkInkTop));
    }
""")
INTRO_DEVICE_SCREEN = "} DeviceScreen;\n"

INTRO_HEADER_ANCHOR = "@property (nonatomic, copy) UIView *(^createStartButton)(CGFloat);\n"
INTRO_HEADER_MARK = "\n" + src("", """
    // pluma: the mark of the first page, a view of the host's, set before the view
    // loads: the intro lays it out over its GL view, firstPageMarkSize large,
    // brings it in and shows it on the first page; firstPageMarkAppeared asks the
    // host to write the mark from its start when the page appears. topInset is
    // where the host's screens start under the status bar: the larger of its
    // layout's status bar height and top safe inset.
    @property (nonatomic, strong) UIView *firstPageMarkView;
    @property (nonatomic, copy) void (^firstPageMarkAppeared)(void);
    @property (nonatomic) CGFloat topInset;
    @property (class, nonatomic, readonly) CGSize firstPageMarkSize;
""")

INTRO_IVARS_ANCHOR = "    bool _loadedView;\n"
INTRO_IVARS = src(" " * 4, """
    bool _loadedView;

    // pluma: the container of firstPageMarkView, whether the intro is on screen,
    // whether the mark is shown, and whether it is to write itself as soon as
    // the scroll lets it show.
    UIView *_firstPageMarkContainer;
    bool _firstPageMarkOnScreen;
    bool _firstPageMarkShown;
    bool _firstPageMarkWritePending;
""")

# animateIn: the mark comes in as the GL view does, and writes itself from its
# start as it fades in: (upstream's line, what follows it).
INTRO_ANIMATE_IN = (
    ("    _glkView.transform = CGAffineTransformMakeScale(0.66, 0.66);\n", "    \n" + src(" " * 4, """
        // pluma: the first page's mark comes in as the GL view does.
        CGPoint markTargetPosition = _firstPageMarkContainer.center;
        _firstPageMarkContainer.center = CGPointMake(self.view.bounds.size.width / 2.0, self.view.bounds.size.height / 2.0);
        _firstPageMarkContainer.transform = CGAffineTransformMakeScale(0.66, 0.66);
    """)),
    ("        _glkView.transform = CGAffineTransformIdentity;\n", src(" " * 8, """
        _firstPageMarkContainer.center = markTargetPosition;
        _firstPageMarkContainer.transform = CGAffineTransformIdentity;
    """)),
    ("    _glkView.alpha = 0.0;\n", "    _firstPageMarkContainer.alpha = 0.0;\n"),
    ("        _glkView.alpha = 1.0;\n", "        _firstPageMarkContainer.alpha = _firstPageMarkShown ? 1.0 : 0.0;\n"),
    ("        _startButton.alpha = 1.0;\n    } completion:nil];\n", "    \n" + src(" " * 4, """
        // pluma: and the mark writes itself from its start as it fades in.
        if (_firstPageMarkShown && _firstPageMarkAppeared != nil) {
            void (^firstPageMarkAppeared)(void) = _firstPageMarkAppeared;
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.15 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
                firstPageMarkAppeared();
            });
        }
    """)),
)

INTRO_GL_ADD_OLD = "        [self.view addSubview:_glkView];\n"
INTRO_GL_ADD = src(" " * 8, """
    // pluma: under everything, as on the first load, also when the intro makes
    // the view again after it was away: opaque, it reaches over the titles'
    // frames and lies under the first page's mark.
    [self.view insertSubview:_glkView atIndex:0];
""")

INTRO_LOAD_ANCHOR = "    [_wrapperView addSubview:_pageControl];\n}\n"
INTRO_LOAD_MARK = "    \n" + src(" " * 4, """
    // pluma: the first page's mark, the host's view, in a container between the
    // GL view and the pages: the intro lays the container out, brings it in and
    // shows it on the first page, the scroll fades the view. VoiceOver reads the
    // name from the wordmark.
    if (_firstPageMarkView != nil) {
        _firstPageMarkContainer = [[UIView alloc] init];
        _firstPageMarkContainer.userInteractionEnabled = false;
        _firstPageMarkContainer.accessibilityElementsHidden = true;
        _firstPageMarkContainer.alpha = 0.0;
        [_firstPageMarkContainer addSubview:_firstPageMarkView];
        [self.view insertSubview:_firstPageMarkContainer belowSubview:_wrapperView];
    }
""")

INTRO_SNAPSHOT_ANCHOR = "- (UIView *)createAnimationSnapshot {\n"
INTRO_SNAPSHOT = src(" " * 4, """
    // pluma: on the first page the picture is the mark; the GL view shows only
    // the background colour there.
    if (_firstPageMarkContainer != nil && _currentPage == 0) {
        UIView *snapshotView = [_firstPageMarkContainer snapshotViewAfterScreenUpdates:false];
        snapshotView.frame = _firstPageMarkContainer.frame;
        return snapshotView;
    }
""")

# updateLayout: upstream's heights for each screen size, then the frames of
# the page control and the GL view.
INTRO_LAYOUT_OLD = src(" " * 4, """
    UIInterfaceOrientation isVertical = (self.view.bounds.size.height / self.view.bounds.size.width > 1.0f);

    CGFloat statusBarHeight = 0;

    CGFloat pageControlY = 0;
    CGFloat glViewY = 0;
    CGFloat startButtonY = 0;
    CGFloat pageY = 0;

    CGFloat languageButtonSpread = 60.0f;
    CGFloat languageButtonOffset = 26.0f;

    DeviceScreen deviceScreen = [self deviceScreen];
    switch (deviceScreen)
    {
        case iPad:
            glViewY = isVertical ? 121 + 90 : 121;
            startButtonY = 120;
            pageY = isVertical ? 485 : 335;
            pageControlY = pageY + 200.0f;
            break;

        case iPadPro:
            glViewY = isVertical ? 221 + 110 : 221;
            startButtonY = 120;
            pageY = isVertical ? 605 : 435;
            pageControlY = pageY + 200.0f;
            break;

        case Inch35:
            pageControlY = 162 / 2;
            glViewY = 62 - 20;
            startButtonY = 75;
            pageY = 215;
            pageControlY = pageY + 160.0f;
            if (!_alternativeLanguageButton.isHidden) {
                glViewY -= 40.0f;
                pageY -= 40.0f;
                pageControlY -= 40.0f;
                startButtonY -= 30.0f;
            }
            languageButtonSpread = 65.0f;
            languageButtonOffset = 15.0f;
            break;

        case Inch4:
            glViewY = 62;
            startButtonY = 75;
            pageY = 245;
            pageControlY = pageY + 160.0f;
            languageButtonSpread = 50.0f;
            languageButtonOffset = 20.0f;
            break;

        case Inch47:
            pageControlY = 162 / 2 + 10;
            glViewY = 62 + 25;
            startButtonY = 75 + 5;
            pageY = 245 + 50;
            pageControlY = pageY + 160.0f;
            break;

        case Inch55:
            glViewY = 62 + 45;
            startButtonY = 75 + 20;
            pageY = 245 + 85;
            pageControlY = pageY + 160.0f;
            break;

        case Inch65:
            glViewY = 62 + 85;
            startButtonY = 75 + 30;
            pageY = 245 + 125;
            pageControlY = pageY + 160.0f;
            break;

        default:
            break;
    }

    if (!_alternativeLanguageButton.isHidden) {
        startButtonY += languageButtonSpread;
    }

    _pageControl.frame = CGRectMake(0, pageControlY, self.view.bounds.size.width, 7);
    _glkView.frame = CGRectChangedOriginY(_glkView.frame, glViewY - statusBarHeight);
""")
INTRO_LAYOUT = src(" " * 4, """
    // pluma: the pages as one group between the top inset and the start button,
    // placed by the first page (PlumaIntroMarkHeight, PlumaIntroMarkGap,
    // PlumaIntroGroupBias); the start button keeps upstream's place.
    bool isIpad = ([UIDevice currentDevice].userInterfaceIdiom == UIUserInterfaceIdiomPad);

    CGFloat statusBarHeight = 0;

    CGFloat startButtonY = 0;

    CGFloat languageButtonSpread = 60.0f;
    CGFloat languageButtonOffset = 26.0f;

    DeviceScreen deviceScreen = [self deviceScreen];
    switch (deviceScreen)
    {
        case iPad:
        case iPadPro:
            startButtonY = 120;
            break;

        case Inch35:
            startButtonY = 75;
            if (!_alternativeLanguageButton.isHidden) {
                startButtonY -= 30.0f;
            }
            languageButtonSpread = 65.0f;
            languageButtonOffset = 15.0f;
            break;

        case Inch4:
            startButtonY = 75;
            languageButtonSpread = 50.0f;
            languageButtonOffset = 20.0f;
            break;

        case Inch47:
            startButtonY = 75 + 5;
            break;

        case Inch55:
            startButtonY = 75 + 20;
            break;

        case Inch65:
            startButtonY = 75 + 30;
            break;

        default:
            break;
    }

    if (!_alternativeLanguageButton.isHidden) {
        startButtonY += languageButtonSpread;
    }

    // From the top of a page's frame, 20 pt into the scroll view, the wordmark's
    // glyphs start 26.8 pt down (RMIntroPageView's 72-pt title, its baseline at
    // 48.5), and the dots end 7.5 pt below the top of the page control, which
    // is dotsOffset down. The GL view's pictures of the other pages, 148 pt
    // across its 200 (or 240 on iPad), end where the mark ends.
    CGFloat glSize = isIpad ? 240.0f : 200.0f;
    CGFloat dotsOffset = isIpad ? 200.0f : 160.0f;
    CGFloat glyphTop = 20.0f + 26.8f;
    CGFloat groupHeight = PlumaIntroMarkHeight + PlumaIntroMarkGap + (dotsOffset + 7.5f - glyphTop);
    CGFloat buttonTop = self.view.bounds.size.height - startButtonY;
    CGFloat markTop = round(_topInset + PlumaIntroGroupBias * MAX(0.0f, buttonTop - _topInset - groupHeight));

    CGFloat pageY = round(markTop + PlumaIntroMarkHeight + PlumaIntroMarkGap - glyphTop);
    CGFloat pageControlY = pageY + dotsOffset;
    CGFloat glViewY = round(markTop + PlumaIntroMarkHeight - glSize / 2.0f - 74.0f * glSize / 200.0f);

    _pageControl.frame = CGRectMake(0, pageControlY, self.view.bounds.size.width, 7);
    _glkView.frame = CGRectChangedOriginY(_glkView.frame, glViewY - statusBarHeight);

    // The mark's canvas, its ink centred across and at the top of the group;
    // bounds and center, which animateIn's transform leaves alone.
    if (_firstPageMarkContainer != nil) {
        CGFloat markSide = PlumaIntroMarkSide();
        CGFloat markScale = markSide / PlumaIntroMarkCanvas;
        CGFloat markX = round(self.view.bounds.size.width / 2.0f - (PlumaIntroMarkInkLeft + PlumaIntroMarkInkRight) / 2.0f * markScale);
        CGFloat markY = round(markTop - PlumaIntroMarkInkTop * markScale);
        _firstPageMarkContainer.bounds = CGRectMake(0.0f, 0.0f, markSide, markSide);
        _firstPageMarkContainer.center = CGPointMake(markX + markSide / 2.0f, markY + markSide / 2.0f);
        _firstPageMarkView.frame = _firstPageMarkContainer.bounds;
    }
""").replace("            break;\n    \n", "            break;\n            \n")  # the switch's blank lines, as upstream's

INTRO_APPEAR_OLD = ("- (void)viewWillAppear:(BOOL)animated\n{\n    [super viewWillAppear:animated];\n    \n    [self loadGL];\n}\n\n"
                    "- (void)viewDidDisappear:(BOOL)animated\n{\n    [super viewDidDisappear:animated];\n    \n    [self freeGL];\n}\n")
INTRO_APPEAR = (INTRO_APPEAR_OLD
                .replace("    [self loadGL];\n", "    [self loadGL];\n    \n" + src(" " * 4, """
                    // pluma: on screen again, the first page's mark shows if the page is
                    // current, and writes itself.
                    _firstPageMarkOnScreen = true;
                    [self updateFirstPageMarkAnimated:true];
                """))
                .replace("    [self freeGL];\n", "    [self freeGL];\n    \n" + src(" " * 4, """
                    // pluma: away, it hides at once, to write itself again when it is back.
                    _firstPageMarkOnScreen = false;
                    [self updateFirstPageMarkAnimated:false];
                """)))

INTRO_SCROLL_ANCHOR = "    [_pageControl setCurrentPage:_currentPage];\n}\n"
INTRO_SCROLL = src(" " * 4, """
    [_pageControl setCurrentPage:_currentPage];

    // pluma: the first page's mark follows the scroll and the page.
    [self updateFirstPageMarkAnimated:true];
""") + "}\n"

INTRO_METHODS_ANCHOR = "\n@end\n\n@implementation TGAvailableLocalization\n"
INTRO_METHODS = "\n" + src("", """
    // pluma: the first page's mark shows while the intro is on screen on that
    // page. As the page changes it fades in over 0.24 s and out over 0.3 s, the
    // times of the GL view's sphere (animations.c), now a square of the
    // background colour over the next page's speedometer: the mark and the
    // speedometer cross-fade. On its page it fades with the scroll, gone half way
    // to the next one. Shown again after it was out of sight, it writes itself
    // from its start (firstPageMarkAppeared), once the scroll lets it show: the
    // page changes when the finger lifts (scrollViewDidScroll:), often while the
    // scroll still holds the mark faded out.
    - (void)updateFirstPageMarkAnimated:(bool)animated
    {
        if (_firstPageMarkContainer == nil) {
            return;
        }

        CGFloat pageWidth = _pageScrollView.frame.size.width;
        if (pageWidth > 0.0f) {
            _firstPageMarkView.alpha = MAX(0.0f, MIN(1.0f, 1.0f - _pageScrollView.contentOffset.x / (pageWidth / 2.0f)));
        }

        bool shown = _firstPageMarkOnScreen && _currentPage == 0;
        if (shown != _firstPageMarkShown) {
            _firstPageMarkShown = shown;

            CALayer *layer = _firstPageMarkContainer.layer.presentationLayer;
            float opacity = layer != nil ? layer.opacity : _firstPageMarkContainer.layer.opacity;
            _firstPageMarkWritePending = shown && opacity * _firstPageMarkView.alpha < 0.01f;

            CGFloat alpha = shown ? 1.0f : 0.0f;
            if (animated) {
                [UIView animateWithDuration:shown ? 0.24 : 0.3 delay:0.0 options:UIViewAnimationOptionBeginFromCurrentState | UIViewAnimationOptionCurveLinear animations:^{
                    _firstPageMarkContainer.alpha = alpha;
                } completion:nil];
            } else {
                // At once, with no fade left running into its next appearance.
                [_firstPageMarkContainer.layer removeAllAnimations];
                _firstPageMarkContainer.alpha = alpha;
            }
        }

        if (_firstPageMarkWritePending && _firstPageMarkView.alpha > 0.0f) {
            _firstPageMarkWritePending = false;
            if (_firstPageMarkAppeared != nil) {
                _firstPageMarkAppeared();
            }
        }
    }

    - (void)setTopInset:(CGFloat)topInset
    {
        if (_topInset != topInset) {
            _topInset = topInset;
            [self.viewIfLoaded setNeedsLayout];
        }
    }

    + (CGSize)firstPageMarkSize
    {
        CGFloat side = PlumaIntroMarkSide();
        return CGSizeMake(side, side);
    }
""")

# The host: the mark's node, given to the intro, and the top inset.
INTRO_SPLASH_EDITS = (
    ("import RMIntro\n", "import ManagedAnimationNode\n"),
    ("    private let controller: RMIntroViewController\n", src(" " * 4, """
        // pluma: the mark of the intro's first page.
        private let markNode: IntroMarkNode
    """)),
    ("suggestedLocalizationSignal: localizationSignal)\n", src(" " * 8, """
        self.markNode = IntroMarkNode(size: RMIntroViewController.firstPageMarkSize, dark: theme.overallDarkAppearance)
    """)),
    ("            return self?.startButton.view\n        }\n", "        \n" + src(" " * 8, """
        // pluma: the intro shows the mark on its first page and asks it to write
        // itself whenever the page appears.
        self.controller.firstPageMarkView = self.markNode.view
        self.controller.firstPageMarkAppeared = { [weak self] in
            self?.markNode.write()
        }
    """)),
    ("        self.controller.defaultFrame = controllerFrame\n", src(" " * 8, """
        // pluma: the intro's pages start where the app's screens start under the
        // status bar: the layout's status bar height and top safe inset, both
        // from Display's DeviceMetrics rather than UIKit's safe area.
        self.controller.topInset = max(layout.safeInsets.top, layout.statusBarHeight ?? 0.0)
    """)),
    ("            self.nextPressed?(strings)\n        }\n    }\n}\n", "\n" + src("", """
    // pluma: the mark of the intro's first page writing itself, as on Pluma's
    // site: pluma_mark_write.json (brand/mark_write.py), the ring drawn in 1.05 s
    // with the feathers riding the nib, then one breath of the feathers; at rest
    // from frame 127 of 132. Dark themes take the dark appearance of the app
    // icon (brand/render.sh): the ring, then the feathers from the nib outwards;
    // the middle feather's grey is the same in both.
    private final class IntroMarkNode: ManagedAnimationNode {
        private let writeItem: ManagedAnimationItem
        private let restItem: ManagedAnimationItem

        init(size: CGSize, dark: Bool) {
            let source = ManagedAnimationSource.local("pluma_mark_write")
            let replaceColors: [UInt32: UInt32]? = dark ? [0x111111: 0xe8ece8, 0x4a4a4a: 0xbdbdbd, 0xbdbdbd: 0x6b6f6b] : nil
            self.writeItem = ManagedAnimationItem(source: source, replaceColors: replaceColors)
            self.restItem = ManagedAnimationItem(source: source, replaceColors: replaceColors, frames: .still(.end), duration: 0.01)

            super.init(size: size)

            // Until it first writes itself: the pen alone, at the start of the ring.
            self.trackTo(item: ManagedAnimationItem(source: source, replaceColors: replaceColors, frames: .still(.start), duration: 0.01))
        }

        // From its start, at the file's own 60 frames a second; with Reduce
        // Motion the finished mark at once, as the site shows it.
        func write() {
            self.trackTo(item: UIAccessibility.isReduceMotionEnabled ? self.restItem : self.writeItem, immediately: true)
        }

        // The writing ends on its last frame, the mark at rest, also when a late
        // tick of the display link takes it past the end before that frame.
        override func advanceState() {
            if self.trackStack.isEmpty, let state = self.state, state.item.frames == nil {
                self.trackStack.append(self.restItem)
            }
            super.advanceState()
        }
    }
""")),
)


def patch_intro_mark(tree):
    """The first page of the intro: the mark writing itself where the disc was,
    and the pages laid out around it."""
    # The blank sphere hides the next page's speedometer: upstream's lines it
    # relies on, which nothing here edits.
    for rel, s in INTRO_SPHERE_MASK:
        tree.expect(rel, s)
    tree.replace(INTRO_HEADER, INTRO_HEADER_ANCHOR, INTRO_HEADER_ANCHOR + INTRO_HEADER_MARK)
    tree.replace(INTRO_CONTROLLER, INTRO_DEVICE_SCREEN, INTRO_DEVICE_SCREEN + INTRO_LAYOUT_CONSTANTS)
    tree.replace(INTRO_CONTROLLER, INTRO_IVARS_ANCHOR, INTRO_IVARS)
    for line, added in INTRO_ANIMATE_IN:
        tree.replace(INTRO_CONTROLLER, line, line + added)
    # Both of them: the GL view, and the still picture of a Catalyst build.
    tree.replace(INTRO_CONTROLLER, INTRO_GL_ADD_OLD, INTRO_GL_ADD, count=2)
    tree.replace(INTRO_CONTROLLER, INTRO_LOAD_ANCHOR, INTRO_LOAD_ANCHOR[:-len("}\n")] + INTRO_LOAD_MARK + "}\n")
    tree.replace(INTRO_CONTROLLER, INTRO_SNAPSHOT_ANCHOR, INTRO_SNAPSHOT_ANCHOR + INTRO_SNAPSHOT)
    tree.replace_lines(INTRO_CONTROLLER, INTRO_LAYOUT_OLD, INTRO_LAYOUT)
    tree.replace(INTRO_CONTROLLER, INTRO_APPEAR_OLD, INTRO_APPEAR)
    tree.replace(INTRO_CONTROLLER, INTRO_SCROLL_ANCHOR, INTRO_SCROLL)
    tree.replace(INTRO_CONTROLLER, INTRO_METHODS_ANCHOR, INTRO_METHODS + INTRO_METHODS_ANCHOR)
    for anchor, added in INTRO_SPLASH_EDITS:
        tree.replace(INTRO_SPLASH, anchor, anchor + added)


def verify_intro_mark(tree):
    header, controller, splash = (tree.read(rel) for rel in (INTRO_HEADER, INTRO_CONTROLLER, INTRO_SPLASH))
    if header.count("@property (nonatomic, strong) UIView *firstPageMarkView;\n") != 1:
        raise PatchError(f"{INTRO_HEADER}: the intro takes no mark for its first page")
    if (controller.count(INTRO_LAYOUT_CONSTANTS) != 1 or controller.count(INTRO_LAYOUT) != 1 or "isVertical" in controller
            or controller.count("[self updateFirstPageMarkAnimated:") != 3):
        raise PatchError(f"{INTRO_CONTROLLER}: the intro's pages are not laid out around the first page's mark")
    if "[self.view addSubview:_glkView];" in controller or controller.count("[self.view insertSubview:_glkView atIndex:0];\n") != 2:
        raise PatchError(f"{INTRO_CONTROLLER}: the GL view can come back over the pages and the mark")
    name = pathlib.PurePath(INTRO_MARK).stem
    if (splash.count("self.controller.firstPageMarkView = self.markNode.view\n") != 1
            or splash.count(f'ManagedAnimationSource.local("{name}")') != 1):
        raise PatchError(f"{INTRO_SPLASH}: the intro's first page has no mark")


# --- birthdays ---------------------------------------------------------------
#
# The notice at the top of the chat list about contacts whose birthday is today
# (contacts.getBirthdays) offers to gift them Premium, which Pluma does not
# sell. It stays, shown whenever upstream shows it, and opens the chat instead
# (the owner's decision): the contact's chat, or with several contacts a list
# of them to choose the chat from. The list is an action sheet, as the live
# location panel above the chat list lists its chats
# (LiveLocationHeaderPanelComponent.swift), sorted by the names it shows, the
# id breaking a tie: the notice's peers come in the order of a dictionary
# (GlobalControlPanelsContext.swift), which may change from one launch of the
# app to the next, and upstream's own gift picker has no order to follow
# (ContactSelectionControllerNode.swift). The second line of the notice says "Send Message", the
# action of a contact's context menu in the contact list
# (ContactContextMenus.swift), instead of "Gift them Pluma Premium." The close
# button dismisses it as upstream (help.dismissSuggestion with
# BIRTHDAY_CONTACTS_TODAY), without the toast that sends the user to Settings
# to gift Premium: with Premium purchases blocked and no Stars, Settings offer
# no gifts (PeerInfoSettingsItems.swift).

BIRTHDAY_OPEN_OLD = src(" " * 24, """
    case let .birthdayPremiumGift(peers, birthdays):
        self.effectiveContainerNode.currentItemNode.interaction?.openPremiumGift(peers, birthdays)
""")
BIRTHDAY_OPEN = src(" " * 24, """
    case let .birthdayPremiumGift(peers, _):
        // pluma: no Premium gifts; the chat with the contact (openBirthdayChats).
        self.openBirthdayChats(peers)
""")
# The list of several contacts is a method of its own: the notice's action is
# a closure inside one long expression (the panels of updateNavigationBar),
# which the Swift compiler could not type-check in time with it inside.
BIRTHDAY_METHOD_ANCHOR = ("    private func updateNavigationBar(layout: ContainerViewLayout, deferScrollApplication: Bool, "
                          "transition: ComponentTransition) -> (navigationHeight: CGFloat, storiesInset: CGFloat) {\n")
BIRTHDAY_METHOD = src(" " * 4, """
    // pluma: the chat with a contact whose birthday is today; with several,
    // a list of them to choose the chat from, as the live location panel
    // lists its chats. The list goes by name, the same on every launch: the
    // notice's peers come in the order of a dictionary.
    private func openBirthdayChats(_ peers: [EnginePeer]) {
        if peers.count == 1, let peer = peers.first {
            self.effectiveContainerNode.peerSelected?(peer, nil, true, true, nil)
            return
        }
        guard !peers.isEmpty, let controller = self.controller else {
            return
        }
        let strings = self.presentationData.strings
        let nameDisplayOrder = self.presentationData.nameDisplayOrder
        var named: [(peer: EnginePeer, title: String)] = []
        for peer in peers {
            named.append((peer: peer, title: peer.displayTitle(strings: strings, displayOrder: nameDisplayOrder)))
        }
        named.sort(by: { (lhs: (peer: EnginePeer, title: String), rhs: (peer: EnginePeer, title: String)) -> Bool in
            if lhs.title == rhs.title {
                return lhs.peer.id < rhs.peer.id
            }
            return lhs.title.localizedCaseInsensitiveCompare(rhs.title) == .orderedAscending
        })
        let actionSheet = ActionSheetController(presentationData: self.presentationData)
        let dismissAction: () -> Void = { [weak actionSheet] in
            actionSheet?.dismissAnimated()
        }
        var items: [ActionSheetItem] = []
        items.append(ActionSheetTextItem(title: strings.ChatList_BirthdayMultipleTitle(Int32(peers.count))))
        for (peer, title) in named {
            items.append(ActionSheetButtonItem(title: title, action: { [weak self] in
                dismissAction()
                self?.effectiveContainerNode.peerSelected?(peer, nil, true, true, nil)
            }))
        }
        actionSheet.setItemGroups([
            ActionSheetItemGroup(items: items),
            ActionSheetItemGroup(items: [ActionSheetButtonItem(title: strings.Common_Cancel, action: { dismissAction() })])
        ])
        controller.present(actionSheet, in: .window(.root))
    }

""")

# The same in the new screen of chats (ChatListV2ScreenFolders.swift), whose
# notice is the same component.
BIRTHDAY_OPEN_V2_OLD = BIRTHDAY_OPEN_OLD.replace("self.effectiveContainerNode.currentItemNode", "self.shared.currentPageData.interactionHost")
BIRTHDAY_METHOD_V2_ANCHOR = ("    /// The header's panels (`ChatListControllerNode.updateNavigationBar`, CLCN:1619-1783): the folder tabs when there is\n"
                             "    /// more than one folder.\n")
BIRTHDAY_METHOD_V2 = (BIRTHDAY_METHOD
                      .replace("effectiveContainerNode.peerSelected", "shared.currentPageData.interactionHost.peerSelected")
                      .replace("guard !peers.isEmpty, let controller = self.controller else", "guard !peers.isEmpty else")
                      .replace("        controller.present(actionSheet", "        self.present(actionSheet"))

BIRTHDAY_TEXT_OLD = src(" " * 12, """
    case let .birthdayPremiumGift(peers, _):
        let title: String
        let text: String
        if peers.count == 1, let peer = peers.first {
            var peerName = peer.compactDisplayTitle
            if peerName.count > 20 {
                peerName = peerName.prefix(20).trimmingCharacters(in: .whitespacesAndNewlines) + "\\u{2026}"
            }
            title = item.strings.ChatList_BirthdaySingleTitle(peerName).string
            text = item.strings.ChatList_BirthdaySingleText
        } else {
            title = item.strings.ChatList_BirthdayMultipleTitle(Int32(peers.count))
            text = item.strings.ChatList_BirthdayMultipleText
        }
""")
BIRTHDAY_TEXT = (BIRTHDAY_TEXT_OLD
                 .replace("    case let .birthdayPremiumGift(peers, _):\n",
                          "    case let .birthdayPremiumGift(peers, _):\n" + src(" " * 16, """
                              // pluma: "Send Message", not the offer of a Premium gift: the
                              // notice opens the chat (ChatListControllerNode.swift).
                          """))
                 .replace("text = item.strings.ChatList_BirthdaySingleText\n", "text = item.strings.ContactList_Context_SendMessage\n")
                 .replace("text = item.strings.ChatList_BirthdayMultipleText\n", "text = item.strings.ContactList_Context_SendMessage\n"))
# The key of that line in the built-in strings, with its English text.
BIRTHDAY_TEXT_KEY = '"ContactList.Context.SendMessage" = "Send Message";\n'

BIRTHDAY_CLOSE_OLD = src(" " * 12, """
    case .birthdayPremiumGift:
        let _ = self.context.engine.notices.dismissServerProvidedSuggestion(suggestion: ServerProvidedSuggestion.todayBirthdays.id).startStandalone()
        parentController.present(UndoOverlayController(presentationData: presentationData, content: .universal(animation: "anim_gift", scale: 0.058, colors: ["__allcolors__": UIColor.white], title: nil, text: presentationData.strings.ChatList_PremiumGiftInSettingsInfo, customUndoText: nil, timeout: 5.0), elevatedLayout: false, action: { _ in
            return true
        }), in: .current)
""")
BIRTHDAY_CLOSE = src(" " * 12, """
    case .birthdayPremiumGift:
        // pluma: no toast that sends to Settings to gift Premium; they offer no gifts.
        let _ = self.context.engine.notices.dismissServerProvidedSuggestion(suggestion: ServerProvidedSuggestion.todayBirthdays.id).startStandalone()
""")

# The birthday row of a contact's profile offers a gift on the birthday, by a
# tap and by its gift icon (PeerInfoProfileItems.swift), while the chat checks
# that Premium can be bought first (premium_purchase_blocked,
# ChatControllerOpenAttachmentMenu.swift). The notice leads there in two taps:
# the row offers a gift only while Premium can be bought, as the chat does and
# as the Android and web apps do. As (the pinned upstream's text, Pluma's).
BIRTHDAY_PROFILE = (
    ("                let isBirthdayToday = hasBirthdayToday(birthday: birthday)\n",
     "                let isBirthdayToday = hasBirthdayToday(birthday: birthday)\n"
     "                // pluma: a gift on the birthday only while Premium can be bought.\n"
     "                let canGiftOnBirthday = isBirthdayToday && !PremiumConfiguration.with("
     "appConfiguration: context.currentAppConfiguration.with { $0 }).isPremiumDisabled\n"),
    ("                } else if isBirthdayToday && cachedData.disallowedGifts != TelegramDisallowedGifts.All {\n",
     "                } else if canGiftOnBirthday && cachedData.disallowedGifts != TelegramDisallowedGifts.All {\n"),
    ("icon: isBirthdayToday ? .premiumGift : nil, action: birthdayAction,",
     "icon: canGiftOnBirthday ? .premiumGift : nil, action: birthdayAction,"),
)

# The birthday case of each file, from its head to the case after it:
# (file, head, tail).
BIRTHDAY_CASES = (
    (CHAT_LIST, "                        case let .birthdayPremiumGift(", "                        case .reviewLogin:\n"),
    (CHAT_LIST_V2, "                        case let .birthdayPremiumGift(", "                        case .reviewLogin:\n"),
    (CHAT_LIST_NOTICE, "            case let .birthdayPremiumGift(", "            case let .reviewLogin("),
    (CHAT_LIST_PANELS, "            case .birthdayPremiumGift:\n", "            case .premiumGrace:\n"),
)


def patch_birthdays(tree):
    """The birthday notice of the chat list opens the chat with the contact
    (with several, a list of them) and offers no Premium gift, nor does the
    birthday row of the contact's profile."""
    tree.expect(STRINGS, BIRTHDAY_TEXT_KEY)
    tree.replace(CHAT_LIST, BIRTHDAY_OPEN_OLD, BIRTHDAY_OPEN)
    tree.replace(CHAT_LIST, BIRTHDAY_METHOD_ANCHOR, BIRTHDAY_METHOD + BIRTHDAY_METHOD_ANCHOR)
    tree.replace(CHAT_LIST_V2, BIRTHDAY_OPEN_V2_OLD, BIRTHDAY_OPEN)
    tree.replace(CHAT_LIST_V2, BIRTHDAY_METHOD_V2_ANCHOR, BIRTHDAY_METHOD_V2 + BIRTHDAY_METHOD_V2_ANCHOR)
    tree.replace(CHAT_LIST_NOTICE, BIRTHDAY_TEXT_OLD, BIRTHDAY_TEXT)
    tree.replace(CHAT_LIST_PANELS, BIRTHDAY_CLOSE_OLD, BIRTHDAY_CLOSE)
    for old, new in BIRTHDAY_PROFILE:
        tree.replace(PROFILE_ITEMS, old, new)


def birthday_case(tree, rel, head, tail):
    text = tree.read(rel)
    if text.count(head) != 1:
        raise PatchError(f"{rel}: {text.count(head)} birthday notice cases, expected 1")
    start = text.index(head)
    end = text.find(tail, start)
    if end < 0:
        raise PatchError(f"{rel}: no {tail.strip()!r} after the birthday notice case")
    return text[start:end]


def verify_birthdays(tree):
    opened, opened_v2, text, closed = (birthday_case(tree, *case) for case in BIRTHDAY_CASES)
    for rel, case, method in ((CHAT_LIST, opened, BIRTHDAY_METHOD), (CHAT_LIST_V2, opened_v2, BIRTHDAY_METHOD_V2)):
        if ("openPremiumGift(" in case or "self.openBirthdayChats(peers)\n" not in case
                or tree.read(rel).count(method) != 1 or method.count(".peerSelected?(peer, nil, true, true, nil)") != 2):
            raise PatchError(f"{rel}: the birthday notice does not open the chat")
    if ("ChatList_BirthdaySingleText" in text or "ChatList_BirthdayMultipleText" in text
            or text.count("text = item.strings.ContactList_Context_SendMessage\n") != 2):
        raise PatchError(f"{CHAT_LIST_NOTICE}: the birthday notice still offers a gift")
    if "ChatList_PremiumGiftInSettingsInfo" in closed or "suggestion: ServerProvidedSuggestion.todayBirthdays.id" not in closed:
        raise PatchError(f"{CHAT_LIST_PANELS}: closing the birthday notice does not dismiss it, or offers a gift")
    profile = tree.read(PROFILE_ITEMS)
    if any(old in profile for old, _ in BIRTHDAY_PROFILE[1:]) or not all(new in profile for _, new in BIRTHDAY_PROFILE):
        raise PatchError(f"{PROFILE_ITEMS}: the birthday row offers a gift without Premium for sale")


# --- read date ---------------------------------------------------------------
#
# The context menu of an outgoing message in a private chat shows when it was
# read (messages.getOutboxReadDate), but upstream shows it to a user without
# Premium only where Premium is sold: with premium_purchase_blocked, which the
# Pluma server sends, the row goes (canViewReadStats). The owner's decision
# (task 033): the read date is shown as the Android app shows it, which has no
# such check. Where the date is hidden (the peer's privacy), upstream shows
# "Read" with a badge that opens Premium's privacy screen to buy it; without
# Premium for sale the row says "Read" only, with no badge and no action.

READ_DATE_GATE_OLD = src(" " * 8, """
    if !isPremium {
        let premiumConfiguration = PremiumConfiguration.with(appConfiguration: appConfig)
        if premiumConfiguration.isPremiumDisabled {
            return false
        }
    }
""")
READ_DATE_GATE = src(" " * 8, """
    // pluma: the read date is shown without Premium, which is not sold (task 033).
""")
READ_DATE_TAP_OLD = src(" " * 12, """
    self.buttonNode.isUserInteractionEnabled = self.item.action != nil && stats.peers.isEmpty
""")
READ_DATE_TAP = src(" " * 12, """
    // pluma: a hidden read date offers no Premium where it is not sold.
    self.buttonNode.isUserInteractionEnabled = self.item.action != nil && stats.peers.isEmpty && !PremiumConfiguration.with(appConfiguration: self.item.context.currentAppConfiguration.with { $0 }).isPremiumDisabled
""")
READ_DATE_BADGE_OLD = src(" " * 20, """
    self.textNode.attributedText = text
    showReadBadge = true
""")
READ_DATE_BADGE = src(" " * 20, """
    self.textNode.attributedText = text
    // pluma: no badge offering Premium where it is not sold.
    showReadBadge = !PremiumConfiguration.with(appConfiguration: self.item.context.currentAppConfiguration.with { $0 }).isPremiumDisabled
""")


ROOT_CONTROLLER = "submodules/TelegramUI/Sources/TelegramRootController.swift"
APP_BADGE_OLD = src(" " * 16, """
    context.sharedContext.mainWindow?.setForceBadgeHidden(!value)
""")
APP_BADGE = src(" " * 16, """
    // pluma: the badge above the notch names Telegram, so it stays hidden.
    context.sharedContext.mainWindow?.setForceBadgeHidden(true)
""")


def patch_app_badge(tree):
    """iPhones with a notch show a "TELEGRAM" badge above the tabs."""
    tree.replace(ROOT_CONTROLLER, APP_BADGE_OLD, APP_BADGE)


def patch_read_date(tree):
    """The read date of an outgoing message shows without Premium, which is
    not sold, and a hidden one offers no Premium."""
    tree.replace_lines(CONTEXT_MENUS, READ_DATE_GATE_OLD, READ_DATE_GATE)
    tree.replace(CONTEXT_MENUS, READ_DATE_TAP_OLD, READ_DATE_TAP)
    tree.replace(CONTEXT_MENUS, READ_DATE_BADGE_OLD, READ_DATE_BADGE)


def verify_read_date(tree):
    text = tree.read(CONTEXT_MENUS)
    start = text.find("private func canViewReadStats(")
    end = text.find("\n}\n", start)
    if start < 0 or end < 0:
        raise PatchError(f"{CONTEXT_MENUS}: no canViewReadStats")
    if "isPremiumDisabled" in text[start:end]:
        raise PatchError(f"{CONTEXT_MENUS}: the read date is still hidden without Premium for sale")
    if READ_DATE_TAP not in text or READ_DATE_BADGE not in text or "showReadBadge = true\n" in text:
        raise PatchError(f"{CONTEXT_MENUS}: a hidden read date still offers Premium")


# --- app update ----------------------------------------------------------------
#
# Task 054 of the server repository (ADR 0035). The app asks help.getAppUpdate
# at start and every 12 hours and shows the update screen for whatever the
# server answers (TelegramCore AppUpdate.swift 37-49, ApplicationContext.swift
# 589-600); its button opens the App Store page (UpdateInfoController.swift
# 117-119), which Pluma does not have. TestFlight updates its own builds, so
# the server offers updates only to builds installed from the site (ad hoc),
# with the site's install page as help.appUpdate.url; the button opens it.
# The server tells them apart by app_version: MtProtoKit sends "<version>
# (<build>) <suffix>" (MTApiEnvironment.m 384-394), the suffix empty on iOS;
# a build whose profile lists devices, which only an ad hoc (or a development)
# profile does, gives "adhoc". The App Store build shares the compiled code
# with the ad hoc one (ci/build.sh), so this is decided when the app runs, not
# when it is built.
#
# Task 095 (owner's decision of 2026-11-13): an app learns of a new release
# within about an hour, and the operator can make a release mandatory.
# - The app asks every hour instead of every 12 (AppUpdate.swift 48), and
#   once more each time the account comes to the foreground: the signal that
#   says so is the one upstream keeps the online presence by (primary account
#   and app in the foreground, SharedWakeupManager.swift 1150), which
#   AccountStateManager already takes (AccountStateManager.swift 1157, 1187)
#   and now keeps for this. The hourly delay counts wall-clock time
#   (suspendAwareDelay, Signal_Timing.swift 35-80), so it also catches up
#   within seconds of a long suspension.
# - A mandatory release is help.appUpdate with can_not_skip (flag 0,
#   AppUpdateInfo.blocking, AppUpdate.swift 27). Upstream already makes its
#   screen one that cannot be skipped: no Skip button when blocking
#   (UpdateInfoController.swift 134), no interactive dismissal
#   (ItemListController.swift 176, false by default), on the topmost surface
#   level, above the passcode (PresentationSurfaceLevels.swift 9,
#   ApplicationContext.swift 598). The patch leaves that as it is.
# - Upstream presents a new screen for each new answer and never takes one
#   away (ApplicationContext.swift 589-600), so a release withdrawn or
#   superseded while its screen was up stayed until the app restarted; with
#   a mandatory one that is a locked app. The screen shown now goes away when
#   the server's answer changes. An unchanged answer changes nothing
#   (AccountStateEventHub.swift 458-465), so the hourly poll does not offer a
#   skipped update again.
APP_UPDATE = "submodules/TelegramCore/Sources/State/AppUpdate.swift"
MT_API_ENVIRONMENT = "submodules/MtProtoKit/Sources/MTApiEnvironment.m"
APP_UPDATE_STATE = "submodules/TelegramCore/Sources/State/AccountStateManager.swift"
APP_UPDATE_PRESENTER = "submodules/TelegramUI/Sources/ApplicationContext.swift"
APP_UPDATE_EDITS = (
    (APP_UPDATE,
     "    public let entities: [MessageTextEntity]\n"
     "    \n"
     "    public init(blocking: Bool, version: String, text: String, entities: [MessageTextEntity]) {\n",
     "    public let entities: [MessageTextEntity]\n"
     "    // pluma: the page that installs the update, for a build from the site.\n"
     "    public let url: String?\n"
     "    \n"
     "    public init(blocking: Bool, version: String, text: String, entities: [MessageTextEntity], url: String? = nil) {\n"),
    (APP_UPDATE,
     "        self.entities = entities\n"
     "    }\n",
     "        self.entities = entities\n"
     "        self.url = url\n"
     "    }\n"),
    (APP_UPDATE,
     "                self.entities = messageTextEntitiesFromApiEntities(entities)\n",
     "                self.entities = messageTextEntitiesFromApiEntities(entities)\n"
     "                self.url = appUpdateData.url\n"),
    (UPDATE_INFO,
     "    let arguments = UpdateInfoControllerArguments(openAppStorePage: {\n"
     "        context.sharedContext.applicationBindings.openAppStorePage()\n"
     "    }, linkAction: { action, itemLink in\n",
     "    let arguments = UpdateInfoControllerArguments(openAppStorePage: {\n"
     "        // pluma: the server's install page for a build from the site; Pluma has no App Store page.\n"
     "        if let url = appUpdateInfo.url {\n"
     "            context.sharedContext.applicationBindings.openUrl(url)\n"
     "        } else {\n"
     "            context.sharedContext.applicationBindings.openAppStorePage()\n"
     "        }\n"
     "    }, linkAction: { action, itemLink in\n"),
    # The placeholder of a message the app cannot show, of a rich or widget
    # message, Passport and stories open this page, and the update screen does
    # without a url. appstore_id is 0: the site says how to get the app (its
    # root is outside the app's universal links).
    (APP_DELEGATE,
     "            let appStoreId = buildConfig.appStoreId\n"
     "            if let url = URL(string: \"itms-apps://itunes.apple.com/app/id\\(appStoreId)\") {\n",
     "            // pluma: no App Store page; the site says how to get the current build.\n"
     "            if let url = URL(string: \"https://pluma.chat/\") {\n"),
    (MT_API_ENVIRONMENT,
     "            suffix = [NSString stringWithFormat:@\"%@\", value];\n"
     "        }\n"
     "#endif\n",
     "            suffix = [NSString stringWithFormat:@\"%@\", value];\n"
     "        }\n"
     "#endif\n"
     "#if TARGET_OS_IPHONE\n"
     "        // pluma: a build installed from the site (an ad hoc profile, which lists\n"
     "        // devices) says so in app_version; the server offers it the site's\n"
     "        // install page for an update. TestFlight updates its own builds.\n"
     "        NSString *profilePath = [[NSBundle mainBundle] pathForResource:@\"embedded\" ofType:@\"mobileprovision\"];\n"
     "        NSData *profile = profilePath != nil ? [NSData dataWithContentsOfFile:profilePath] : nil;\n"
     "        NSData *devicesKey = [@\"<key>ProvisionedDevices</key>\" dataUsingEncoding:NSUTF8StringEncoding];\n"
     "        if (profile != nil && [profile rangeOfData:devicesKey options:0 range:NSMakeRange(0, profile.length)].location != NSNotFound) {\n"
     "            suffix = @\"adhoc\";\n"
     "        }\n"
     "#endif\n"),
    (APP_UPDATE,
     "    return (poll |> then(.complete() |> suspendAwareDelay(12.0 * 60.0 * 60.0, queue: Queue.concurrentDefaultQueue()))) |> restart\n",
     "    // pluma: every hour, and once more each time the account comes to the\n"
     "    // foreground, which starts the hour again; a release on the site reaches\n"
     "    // the app within about an hour.\n"
     "    let periodic = (poll |> then(.complete() |> suspendAwareDelay(1.0 * 60.0 * 60.0, queue: Queue.concurrentDefaultQueue()))) |> restart\n"
     "    let polls: Signal<Bool, NoError> = Signal<Bool, NoError>.single(true) |> then(stateManager.shouldKeepOnlinePresence)\n"
     "    return polls\n"
     "    |> distinctUntilChanged\n"
     "    |> filter { $0 }\n"
     "    |> mapToSignal { _ -> Signal<Never, NoError> in\n"
     "        return periodic\n"
     "    }\n"),
    (APP_UPDATE_STATE,
     "    public let network: Network\n"
     "    let auxiliaryMethods: AccountAuxiliaryMethods\n",
     "    public let network: Network\n"
     "    let auxiliaryMethods: AccountAuxiliaryMethods\n"
     "    // pluma: whether the account is the primary one and the app is in the\n"
     "    // foreground; the update check asks again when it becomes so.\n"
     "    let shouldKeepOnlinePresence: Signal<Bool, NoError>\n"),
    (APP_UPDATE_STATE,
     "        let queue = Queue(name: \"AccountStateManager\")\n"
     "        \n"
     "        self.accountPeerId = accountPeerId\n",
     "        let queue = Queue(name: \"AccountStateManager\")\n"
     "        \n"
     "        self.accountPeerId = accountPeerId\n"
     "        self.shouldKeepOnlinePresence = shouldKeepOnlinePresence\n"),
    (APP_UPDATE_PRESENTER,
     "    private var currentAppUpdateInfo: AppUpdateInfo?\n",
     "    private var currentAppUpdateInfo: AppUpdateInfo?\n"
     "    // pluma: the update screen shown, taken away when the server's answer changes.\n"
     "    private weak var currentAppUpdateController: ViewController?\n"),
    (APP_UPDATE_PRESENTER,
     "            strongSelf.currentAppUpdateInfo = appUpdateInfo\n"
     "            if let appUpdateInfo = appUpdateInfo {\n"
     "                let controller = updateInfoController(context: strongSelf.context, appUpdateInfo: appUpdateInfo)\n"
     "                strongSelf.mainWindow.present(controller, on: .update)\n",
     "            strongSelf.currentAppUpdateInfo = appUpdateInfo\n"
     "            // pluma: a release withdrawn, made mandatory or superseded replaces\n"
     "            // the screen of the old answer, which would otherwise stay (a\n"
     "            // mandatory one, until the app restarts).\n"
     "            strongSelf.currentAppUpdateController?.dismiss()\n"
     "            strongSelf.currentAppUpdateController = nil\n"
     "            if let appUpdateInfo = appUpdateInfo {\n"
     "                let controller = updateInfoController(context: strongSelf.context, appUpdateInfo: appUpdateInfo)\n"
     "                strongSelf.currentAppUpdateController = controller\n"
     "                strongSelf.mainWindow.present(controller, on: .update)\n"),
)
# Read from the pinned commit by the upstream tests.
UPSTREAM_PATHS += tuple(sorted({rel for rel, _, _ in APP_UPDATE_EDITS} - set(UPSTREAM_PATHS)))
# What keeps the screen of a mandatory release up: no Skip button when the
# server says it cannot be skipped, and no swipe that dismisses it.
APP_UPDATE_NO_SKIP = "        let leftNavigationButton = appUpdateInfo.blocking ? nil : ItemListNavigationButton(content: .text(presentationData.strings.Update_Skip)"
APP_UPDATE_BLOCKING = "                self.blocking = (flags & (1 << 0)) != 0\n"


def patch_app_update(tree):
    """The update screen opens the server's install page, a build from the
    site says so in app_version, and the app asks every hour and on coming to
    the foreground."""
    for rel, old, new in APP_UPDATE_EDITS:
        tree.replace(rel, old, new)


def verify_app_update(tree):
    for rel, old, new in APP_UPDATE_EDITS:
        text = tree.read(rel)
        if text.count(new) != 1 or old in text.replace(new, ""):
            raise PatchError(f"{rel}: the app update edit {new.strip().splitlines()[-1]!r} is not there")
    screen = tree.read(UPDATE_INFO)
    if (tree.read(APP_UPDATE).count(APP_UPDATE_BLOCKING) != 1 or screen.count(APP_UPDATE_NO_SKIP) != 1
            or "enableInteractiveDismiss" in screen):
        raise PatchError(f"{UPDATE_INFO}: the screen of a mandatory release (can_not_skip) can be skipped")


# --- tags of Saved Messages ----------------------------------------------------
#
# Task 053 of the server repository. In Saved Messages the reactions of a
# message are its tags (messageReactions.reactions_as_tags; areReactionsTags in
# MessageUtils.swift): the user tags messages, filters the chat by a tag
# (messages.search with saved_reaction) and names the tags
# (messages.getSavedReactionTags, messages.updateSavedReactionTag). Upstream
# lets only Premium users do it, and Pluma does not sell Premium. The owner's
# decision: tags for every user, with as many tags on a message as Premium
# allows in Telegram.
#
# No key of appConfiguration says whether tags are available: every gate
# checks isPremium of the chat's state. canUseSavedTags, true, takes its place
# at the gates of tags only; isPremium stays everywhere else, and so does every
# other Premium feature. The gates:
#   a. a tap on a tag of a message (ChatController.swift, updateMessageReaction);
#   b. the context menu of a tag: rename, filter, remove
#      (ChatControllerOpenMessageReactionContextMenu.swift);
#   c. the bar of tags in a message's context menu, locked with its title
#      Chat_MessageContextMenu_NonPremiumTagsTitle
#      (ChatControllerOpenMessageContextMenu.swift);
#   d. a tag outside the bar's top list, from the expanded list; a custom
#      emoji tag still needs Premium, as a custom emoji reaction does in other
#      chats (the same function);
#   e-h. the panel of tags over the chat: the promo "unlock / add tags" in its
#      place, a tap that filters, a long press that renames, the locks
#      (ChatSearchTitleAccessoryPanelNode.swift);
#   i-j. when the panel shows: as for Premium, only once the chat has tags,
#      and in the embedded chat too (ChatInterfaceTitlePanelNodes.swift).
#
# How many reactions a message takes (updateMessageReactionsInteractively,
# MessageReactions.swift): Premium takes reactions_user_max_premium of
# appConfiguration, everybody else 1, whatever reactions_user_max_default says.
# Now everybody takes the server's limit (UserLimitsConfiguration), and in
# Saved Messages the Premium one: the Pluma server sends 3 for both. The
# toast that more reactions need Premium (ChatController.swift,
# Chat_Reactions_MultiplePremiumTooltip) shows only while Premium is sold.
#
# The texts of the promos become unreachable; the patch adds none.

SAVED_TAGS_FLAG_ANCHOR = "    public let isPremium: Bool\n"
SAVED_TAGS_FLAG = SAVED_TAGS_FLAG_ANCHOR + src(" " * 4, """
    // pluma: the tags of Saved Messages without Premium, which Pluma does not
    // sell (task 053). The gates of tags check this; all others isPremium.
    public var canUseSavedTags: Bool {
        return true
    }
""")

# (file, upstream, Pluma) for each gate of tags.
SAVED_TAGS_GATES = (
    # a. A tap on a tag of a message.
    (CHAT_CONTROLLER, src(" " * 16, """
        if !strongSelf.presentationInterfaceState.isPremium {
            strongSelf.presentTagPremiumPaywall()
            return
        }
    """), src(" " * 16, """
        // pluma: tags without Premium (task 053).
        if !strongSelf.presentationInterfaceState.canUseSavedTags {
            strongSelf.presentTagPremiumPaywall()
            return
        }
    """)),
    # b. The context menu of a tag.
    (TAG_CONTEXT_MENU, src(" " * 12, """
        if !self.presentationInterfaceState.isPremium {
            self.presentTagPremiumPaywall()
            return
        }
    """), src(" " * 12, """
        // pluma: tags without Premium (task 053).
        if !self.presentationInterfaceState.canUseSavedTags {
            self.presentTagPremiumPaywall()
            return
        }
    """)),
    # c. The bar of tags in a message's context menu.
    (MESSAGE_CONTEXT_MENU, src(" " * 24, """
        if self.presentationInterfaceState.isPremium {
            actions.reactionsTitle = presentationData.strings.Chat_ContextMenuTagsTitle
    """), src(" " * 24, """
        // pluma: tags without Premium (task 053).
        if self.presentationInterfaceState.canUseSavedTags {
            actions.reactionsTitle = presentationData.strings.Chat_ContextMenuTagsTitle
    """)),
    # d. A tag outside the top list.
    (MESSAGE_CONTEXT_MENU, src(" " * 32, """
        if !self.presentationInterfaceState.isPremium {
            controller?.premiumReactionsSelected?()
            return
        }
    """), src(" " * 32, """
        // pluma: tags without Premium (task 053); a custom emoji tag still
        // needs it, as a custom emoji reaction does in other chats.
        var isTagLocked = !self.presentationInterfaceState.canUseSavedTags
        if case .custom = chosenReaction, !self.presentationInterfaceState.isPremium {
            isTagLocked = true
        }
        if isTagLocked {
            controller?.premiumReactionsSelected?()
            return
        }
    """)),
    # e. The promo in place of the panel's tags.
    (TAG_PANEL, src(" " * 8, """
        if !params.interfaceState.isPremium {
            let promoView: PromoView
    """), src(" " * 8, """
        // pluma: tags without Premium (task 053).
        if !params.interfaceState.canUseSavedTags {
            let promoView: PromoView
    """)),
    # f. A tap on a tag of the panel: the filter.
    (TAG_PANEL, src(" " * 20, """
        if !params.interfaceState.isPremium {
            if let chatController = self.interfaceInteraction?.chatController() {
    """), src(" " * 20, """
        // pluma: tags without Premium (task 053).
        if !params.interfaceState.canUseSavedTags {
            if let chatController = self.interfaceInteraction?.chatController() {
    """)),
    # g. A long press on it: the name.
    (TAG_PANEL, src(" " * 20, """
        if !params.interfaceState.isPremium {
            (chatController as? ChatControllerImpl)?.presentTagPremiumPaywall()
    """), src(" " * 20, """
        // pluma: tags without Premium (task 053).
        if !params.interfaceState.canUseSavedTags {
            (chatController as? ChatControllerImpl)?.presentTagPremiumPaywall()
    """)),
    # h. The locks on the panel's tags.
    (TAG_PANEL, "isLocked: !params.interfaceState.isPremium,", "isLocked: !params.interfaceState.canUseSavedTags,"),
    # i. The panel shows without tags only to offer them.
    (TITLE_PANELS, src(" " * 12, """
        if chatPresentationInterfaceState.hasSearchTags || !chatPresentationInterfaceState.isPremium {
    """), src(" " * 12, """
        // pluma: tags without Premium (task 053): the panel once there are tags.
        if chatPresentationInterfaceState.hasSearchTags || !chatPresentationInterfaceState.canUseSavedTags {
    """)),
    # j. The embedded chat hides it without Premium.
    (TITLE_PANELS, src(" " * 8, """
        if case .standard(.embedded) = chatPresentationInterfaceState.mode {
            if !chatPresentationInterfaceState.isPremium {
    """), src(" " * 8, """
        if case .standard(.embedded) = chatPresentationInterfaceState.mode {
            // pluma: tags without Premium (task 053).
            if !chatPresentationInterfaceState.canUseSavedTags {
    """)),
)

REACTIONS_LIMIT_OLD = src(" " * 8, """
    let maxCount: Int
    if isPremium {
        let limitsConfiguration = UserLimitsConfiguration(appConfiguration: appConfiguration, isPremium: isPremium)
        maxCount = Int(limitsConfiguration.maxReactionsPerMessage)
    } else {
        maxCount = 1
    }
""")
REACTIONS_LIMIT = src(" " * 8, """
    // pluma: the server's limit without Premium too, not 1, and in Saved
    // Messages, where reactions are tags, the limit of Premium (task 053).
    let limitsConfiguration = UserLimitsConfiguration(appConfiguration: appConfiguration, isPremium: isPremium || chatPeerId == account.peerId)
    let maxCount = Int(limitsConfiguration.maxReactionsPerMessage)
""")

REACTIONS_TOAST_OLD = ("                        if !strongSelf.presentationInterfaceState.isPremium && mappedUpdatedReactions.count > "
                       "strongSelf.context.userLimits.maxReactionsPerMessage {\n")
REACTIONS_TOAST = ("                        // pluma: no offer of Premium for more reactions where it is not sold (task 053).\n"
                   "                        if !strongSelf.presentationInterfaceState.isPremium && mappedUpdatedReactions.count > "
                   "strongSelf.context.userLimits.maxReactionsPerMessage && !PremiumConfiguration.with(appConfiguration: "
                   "strongSelf.context.currentAppConfiguration.with { $0 }).isPremiumDisabled {\n")


# --- premium stickers ---------------------------------------------------------
# Task 058 of the server repository: a premium sticker (a file with a video
# thumbnail of size "f", SyncCore_TelegramMediaFile.swift 1060) is sent and
# played by every user, as with Premium in Telegram. Pluma sells no Premium
# and the owner reported the gate as a defect. No key of appConfiguration
# opens it: each place checks the account's isPremium, and
# PremiumConfiguration.isPremiumDisabled (the server's
# premium_purchase_blocked) drops premium stickers from every list. The
# function premiumStickersAvailable(), true, stands in at these places only:
#   a. the sticker pane: a tap opens the Premium screen instead of sending
#      (ChatEntityKeyboardInputNode.swift 1278); the long press shows no send
#      items and an unlock accessory (2996);
#   b. the pane's lists drop or lock them (EmojiPagerContentSignals.swift 1282,
#      1825, 1862, 1897, 1945, 2089; the same text at 327 is of the emoji pane,
#      where no file has the "f" thumbnail);
#   c. a sticker set: they are left out while Premium is not sold and locked
#      otherwise (StickerPackScreen.swift 594, 1748-1751, 1867-1870);
#   d. "add to favourites" in the context menu of a sticker message
#      (ChatInterfaceStateContextMenus.swift 1007);
#   e. stickers found for an emoji or a search, in the three functions of
#      stickers (SearchStickers.swift 166, 756, 1154); searchEmoji (1545) keeps
#      isPremium.
# The recipient plays the effect from the file alone (ChatMessageAnimatedSticker
# ItemNode.swift 2591, unless the server sends nopremium, which Pluma's does
# not). Custom emoji are another matter and stay.

PREMIUM_STICKERS_FLAG_ANCHOR = "public final class TelegramMediaFile: Media, Equatable, Codable {\n"
PREMIUM_STICKERS_FLAG = """// pluma: premium stickers are open to every user; Pluma does not sell Premium
// (task 058). Only the gates of premium stickers ask this.
public func premiumStickersAvailable() -> Bool {
    return true
}

""" + PREMIUM_STICKERS_FLAG_ANCHOR
PREMIUM_STICKERS_COMMENT = "// pluma: premium stickers without Premium (task 058).\n"
_SEARCH_PREMIUM = "        let isPremium = transaction.getPeer(account.peerId)?.isPremium ?? false\n"
_SEARCH_FREE = "        " + PREMIUM_STICKERS_COMMENT + (
    "        let isPremium = (transaction.getPeer(account.peerId)?.isPremium ?? false) || premiumStickersAvailable()\n")
_SEARCH_AFTER = ("        \n"
                 "        var result: [FoundStickerItem] = []\n"
                 "        if scope.contains(.installed) {\n"
                 "            for entry in transaction.getOrderedListItems(collectionId: Namespaces.OrderedItemList.CloudSavedStickers) {\n")

# (file, upstream, Pluma, how many times upstream has it)
PREMIUM_STICKERS_GATES = (
    (SEARCH_STICKERS, _SEARCH_PREMIUM + _SEARCH_AFTER, _SEARCH_FREE + _SEARCH_AFTER, 3),
    (ENTITY_KEYBOARD_INPUT,
     "                        if file.isPremiumSticker && !hasPremium {\n",
     "                        " + PREMIUM_STICKERS_COMMENT +
     "                        if file.isPremiumSticker && !hasPremium && !premiumStickersAvailable() {\n", 1),
    (ENTITY_KEYBOARD_INPUT,
     "                        let isLocked = file.isPremiumSticker && !hasPremium\n",
     "                        " + PREMIUM_STICKERS_COMMENT +
     "                        let isLocked = file.isPremiumSticker && !hasPremium && !premiumStickersAvailable()\n", 1),
    (ENTITY_KEYBOARD_SIGNALS,
     "                    let isPremiumLocked: Bool = item.file.isPremiumSticker && !hasPremium\n",
     "                    " + PREMIUM_STICKERS_COMMENT +
     "                    let isPremiumLocked: Bool = item.file.isPremiumSticker && !hasPremium && !premiumStickersAvailable()\n", 3),
    (ENTITY_KEYBOARD_SIGNALS,
     "                    if isPremiumDisabled && item.file.isPremiumSticker {\n",
     "                    " + PREMIUM_STICKERS_COMMENT +
     "                    if isPremiumDisabled && !premiumStickersAvailable() && item.file.isPremiumSticker {\n", 3),
    (ENTITY_KEYBOARD_SIGNALS,
     "                    if isPremiumDisabled && item.media.isPremiumSticker {\n",
     "                    " + PREMIUM_STICKERS_COMMENT +
     "                    if isPremiumDisabled && !premiumStickersAvailable() && item.media.isPremiumSticker {\n", 1),
    (STICKER_PACK_SCREEN,
     "isLocked: item.file.isPremiumSticker && !hasPremium,",
     "isLocked: item.file.isPremiumSticker && !hasPremium && !premiumStickersAvailable(),", 1),
    (STICKER_PACK_SCREEN,
     "                    if !premiumConfiguration.isPremiumDisabled {\n",
     "                    " + PREMIUM_STICKERS_COMMENT +
     "                    if !premiumConfiguration.isPremiumDisabled || premiumStickersAvailable() {\n", 1),
    (STICKER_PACK_SCREEN,
     "                                addItem(item, true, !hasPremium)\n",
     "                                addItem(item, true, !hasPremium && !premiumStickersAvailable())\n", 1),
    (STICKER_PACK_SCREEN,
     "        if !premiumConfiguration.isPremiumDisabled {\n"
     "            if !premiumItems.isEmpty {\n",
     "        " + PREMIUM_STICKERS_COMMENT +
     "        if !premiumConfiguration.isPremiumDisabled || premiumStickersAvailable() {\n"
     "            if !premiumItems.isEmpty {\n", 1),
    (STICKER_PACK_SCREEN,
     "                    addItem(item, true, !hasPremium)\n"
     "                    currentIndex += 1\n",
     "                    addItem(item, true, !hasPremium && !premiumStickersAvailable())\n"
     "                    currentIndex += 1\n", 1),
    (CONTEXT_MENUS,
     "            if !isPremiumSticker || chatPresentationInterfaceState.isPremium {\n",
     "            " + PREMIUM_STICKERS_COMMENT +
     "            if !isPremiumSticker || chatPresentationInterfaceState.isPremium || premiumStickersAvailable() {\n", 1),
)
# How many times each file asks premiumStickersAvailable(); nothing else may.
PREMIUM_STICKERS_USES = {
    SEARCH_STICKERS: 3,
    ENTITY_KEYBOARD_INPUT: 2,
    ENTITY_KEYBOARD_SIGNALS: 7,
    STICKER_PACK_SCREEN: 5,
    CONTEXT_MENUS: 1,
}


def patch_premium_stickers(tree):
    """Premium stickers are sent, shown and suggested without Premium, which
    Pluma does not sell; custom emoji keep their gates."""
    tree.expect(MEDIA_FILE, "premiumStickersAvailable", count=0)
    tree.replace(MEDIA_FILE, PREMIUM_STICKERS_FLAG_ANCHOR, PREMIUM_STICKERS_FLAG)
    for rel, old, new, count in PREMIUM_STICKERS_GATES:
        tree.replace_lines(rel, old, new, count=count)


def verify_premium_stickers(tree):
    if tree.read(MEDIA_FILE).count(PREMIUM_STICKERS_FLAG) != 1:
        raise PatchError(f"{MEDIA_FILE}: no premiumStickersAvailable() that is true")
    for rel, old, new, count in PREMIUM_STICKERS_GATES:
        text = tree.read(rel)
        if text.count(new) != count or old in text.replace(new, ""):
            raise PatchError(f"{rel}: a gate of premium stickers still checks Premium")
    for rel, count in PREMIUM_STICKERS_USES.items():
        found = tree.read(rel).count("premiumStickersAvailable()")
        if found != count:
            raise PatchError(f"{rel}: {found} uses of premiumStickersAvailable(), expected {count}")
    if tree.read(SEARCH_STICKERS).count("?.isPremium ?? false\n") != 1:
        raise PatchError(f"{SEARCH_STICKERS}: the search of custom emoji must keep isPremium")


def patch_saved_tags(tree):
    """Tags of Saved Messages without Premium, which Pluma does not sell, and
    the server's limit of reactions on a message for everybody."""
    tree.expect(CHAT_STATE, "canUseSavedTags", count=0)
    tree.replace(CHAT_STATE, SAVED_TAGS_FLAG_ANCHOR, SAVED_TAGS_FLAG)
    for rel, old, new in SAVED_TAGS_GATES:
        tree.replace_lines(rel, old, new)
    tree.replace(MESSAGE_REACTIONS, REACTIONS_LIMIT_OLD, REACTIONS_LIMIT)
    tree.replace(CHAT_CONTROLLER, REACTIONS_TOAST_OLD, REACTIONS_TOAST)


def verify_saved_tags(tree):
    if tree.read(CHAT_STATE).count(SAVED_TAGS_FLAG) != 1:
        raise PatchError(f"{CHAT_STATE}: no canUseSavedTags that is true")
    uses = {}
    for rel, old, new in SAVED_TAGS_GATES:
        text = tree.read(rel)
        if new not in text or old in text:
            raise PatchError(f"{rel}: a gate of tags still checks Premium")
        uses[rel] = uses.get(rel, 0) + new.count("canUseSavedTags")
    # The flag stays at the gates of tags.
    for rel, count in uses.items():
        if tree.read(rel).count("canUseSavedTags") != count:
            raise PatchError(f"{rel}: canUseSavedTags outside the gates of tags")
    # The panel of tags and when it shows no longer look at Premium at all.
    for rel in (TAG_PANEL, TITLE_PANELS):
        if "isPremium" in tree.read(rel):
            raise PatchError(f"{rel}: a gate of tags still checks Premium")
    reactions = tree.read(MESSAGE_REACTIONS)
    if REACTIONS_LIMIT not in reactions or "maxCount = 1\n" in reactions:
        raise PatchError(f"{MESSAGE_REACTIONS}: a message takes one reaction without Premium")
    if REACTIONS_TOAST not in tree.read(CHAT_CONTROLLER):
        raise PatchError(f"{CHAT_CONTROLLER}: the toast offers Premium for more reactions where it is not sold")


# --- video quality -------------------------------------------------------------
#
# Task 052 of the server repository. The owner's decision: the user chooses
# the quality of a video as in Telegram (240p-1080p in the editor's quality
# tab, TGPhotoQualityController.m), but every quality is sent at a higher
# bitrate than Telegram's.
#
# The app re-encodes a video before sending (H.264, AVFoundation) at a fixed
# bitrate per preset, whatever the source's. The presets are in two tables
# that must agree:
#   - TGMediaVideoConverter.m, _videoBitrateKbpsForPreset (1408-1445),
#     _audioBitrateKbpsForPreset (1447-1479), _audioChannelsCountForPreset
#     (1481-1510): an unedited video, the size estimate of the quality slider
#     and the legacy round video recorder (TGVideoCameraPipeline.m 683-689);
#   - MediaQualityPreset in MediaEditorValues.swift, videoBitrateKbps
#     (180-207), audioBitrateKbps (209-218), audioChannelsCount (220-227): an
#     edited video and a trimmed round video, through MediaEditorVideoExport
#     (recommendedVideoExportConfiguration, 1929-2050).
# The sizes of the presets stay upstream's.
#
#   preset        Telegram: video kbit/s, audio   Pluma
#   240p          400, 32 mono                    800, 64 stereo
#   360p          700, 32 mono                    1500, 64 stereo
#   480p          1600, 64 stereo                 2500, 128 stereo
#   720p          3000, 64 stereo                 5000, 128 stereo
#   1080p         6600, 64 stereo                 12000, 128 stereo
#   animation     900, no sound                   1800 (a video sent as a GIF)
#   round video   1000, 64                        2000, 96 (channels upstream's)
#
# A round video without a trim is sent as CameraOutput.swift records it
# (VideoMessageCameraScreen.swift 2000), at the recorder's own bitrate (374):
# 1000 kbit/s there too. A GIF file becomes an mp4 in TGGifConverter.m at 500
# kbit/s (103).
#
# No video is scaled up to a preset. An unedited one goes through the legacy
# converter, which caps the preset by the source's size
# (TGMediaVideoConverter.m 134-139, bestAvailablePresetForDimensions 930-943),
# and so does the quality slider (TGPhotoQualityController.m 136). An edited
# one with no quality chosen takes the default preset as it is
# (FetchVideoMediaResource.swift 1022-1025), and the export fits the source
# into the preset's size, larger or smaller (MediaEditorValues.swift
# 1967-1973, aspectFitted in UIKitUtils.swift 517-520): a trimmed 720p video
# went out as 1080p. The patch caps that default the way the legacy
# converter does.
#
# Not changed: the default quality is the server's video_upload_maxbitrate
# (LegacyAttachmentMenu.swift 14-53): v*5/100, so 85 on mobile data gives 720p
# and 100 on Wi-Fi 1080p.

# (preset, Telegram's value, Pluma's) for the legacy table's functions.
LEGACY_VIDEO_KBPS = (("CompressedVeryLow", 400, 800), ("CompressedLow", 700, 1500), ("CompressedMedium", 1600, 2500),
                     ("CompressedHigh", 3000, 5000), ("CompressedVeryHigh", 6600, 12000), ("VideoMessage", 1000, 2000))
LEGACY_AUDIO_KBPS = (("CompressedVeryLow", 32, 64), ("CompressedLow", 32, 64), ("CompressedMedium", 64, 128),
                     ("CompressedHigh", 64, 128), ("CompressedVeryHigh", 64, 128), ("VideoMessage", 64, 96))
LEGACY_AUDIO_CHANNELS = (("CompressedVeryLow", 1, 2), ("CompressedLow", 1, 2))
# (case, Telegram's value, Pluma's) for MediaQualityPreset.videoBitrateKbps.
VIDEO_KBPS = (("compressedVeryLow", 400, 800), ("compressedLow", 700, 1500), ("compressedMedium", 1600, 2500),
              ("compressedHigh", 3000, 5000), ("compressedVeryHigh", 6600, 12000), ("videoMessage", 1200, 2000))
ANIMATION_KBPS = (900, 1800)
# The default preset of an edited video, capped by the source's size.
VIDEO_DEFAULT_PRESET_OLD = src(" " * 8, """
    var qualityPreset = MediaQualityPreset(preset: legacyAdjustments.preset)
    if qualityPreset == .compressedDefault {
        qualityPreset = defaultPreset
    }
""")
VIDEO_DEFAULT_PRESET = src(" " * 8, """
    var qualityPreset = MediaQualityPreset(preset: legacyAdjustments.preset)
    if qualityPreset == .compressedDefault {
        qualityPreset = defaultPreset
        // pluma: no larger than the source, as the legacy converter caps it
        // (TGMediaVideoConverter.m 134-139); the export scales a source up to
        // the preset's size (task 052).
        let dimensions = legacyAdjustments.originalSize
        if dimensions != .zero && qualityPreset.rawValue >= MediaQualityPreset.compressedVeryLow.rawValue && qualityPreset.rawValue <= MediaQualityPreset.compressedVeryHigh.rawValue {
            let bestPreset = MediaQualityPreset(preset: TGMediaVideoConverter.bestAvailablePreset(forDimensions: dimensions))
            if qualityPreset.rawValue > bestPreset.rawValue {
                qualityPreset = bestPreset
            }
        }
    }
""")

# A trim made in the gallery is saved when the handle is let go, as the legacy
# gallery does (TGMediaPickerGalleryVideoItemView.m 1654-1660). Upstream keeps
# it only in the live editor: the per-item store that sending reads is
# written on a send from the gallery, a swipe or a tool's commit
# (ChatMediaEditorScreenGallery.swift saveCurrentItemEdits), so a video
# trimmed, ticked and sent from the picker's grid went out whole.
TRIM_SAVE_OLD = src(" " * 20, """
    mediaEditor.setVideoTrimRange(start ..< end, apply: apply)
    if apply {
""")
TRIM_SAVE = src(" " * 20, """
    mediaEditor.setVideoTrimRange(start ..< end, apply: apply)
    if apply {
        // pluma: into the item's edits now, so that a send from the grid
        // keeps the trim (upstream keeps it in the live editor only).
        self?.saveCurrentItemEdits()
""")


def video_quality_edits():
    """The edits of the presets, as (file, upstream's text, Pluma's)."""
    edits = []
    for table in (LEGACY_VIDEO_KBPS, LEGACY_AUDIO_KBPS, LEGACY_AUDIO_CHANNELS):
        for preset, old, new in table:
            case = f"        case TGMediaVideoConversionPreset{preset}:\n"
            edits.append((VIDEO_PRESETS_LEGACY, f"{case}            return {old};\n",
                          f"{case}            return {new}; // pluma: {old} in Telegram (task 052)\n"))
    old, new = ANIMATION_KBPS
    edits.append((VIDEO_PRESETS_LEGACY, f"        default:\n            return {old};\n",
                  "        case TGMediaVideoConversionPresetAnimation:\n"
                  f"            return {new}; // pluma: {old} in Telegram, the default below (task 052)\n"
                  f"        default:\n            return {old};\n"))
    for case, old, new in VIDEO_KBPS:
        edits.append((VIDEO_PRESETS, f"        case .{case}:\n            return {old}\n",
                      f"        case .{case}:\n            return {new} // pluma: {old} in Telegram (task 052)\n"))
    old, new = ANIMATION_KBPS
    edits.append((VIDEO_PRESETS, f"        default:\n            return {old}\n",
                  f"        case .animation:\n            return {new} // pluma: {old} in Telegram, the default below (task 052)\n"
                  f"        default:\n            return {old}\n"))
    edits.append((VIDEO_PRESETS, src(" " * 8, """
        case .compressedVeryLow, .compressedLow:
            return 32
        case .compressedMedium, .compressedHigh, .compressedVeryHigh, .videoMessage:
            return 64
        default:
            return 0
    """), src(" " * 8, """
        // pluma: Telegram's are 32 for 240p and 360p, 64 for the rest (task 052).
        case .compressedVeryLow, .compressedLow:
            return 64
        case .compressedMedium, .compressedHigh, .compressedVeryHigh:
            return 128
        case .videoMessage:
            return 96
        default:
            return 0
    """)))
    edits.append((VIDEO_PRESETS, src(" " * 8, """
        case .compressedVeryLow, .compressedLow:
            return 1
        default:
            return 2
    """), src(" " * 8, """
        // pluma: 240p and 360p in stereo too; mono in Telegram (task 052).
        default:
            return 2
    """)))
    # A round video is exported with these two, not with the preset's bitrate.
    edits.append((VIDEO_PRESETS, "        self.bitrateKbps = max(self.dimensions.width, self.dimensions.height) <= 400.0 ? 1000 : 1200\n",
                  "        self.bitrateKbps = 2000 // pluma: 1000 up to 400 px and 1200 above in Telegram (task 052)\n"))
    edits.append((ROUND_VIDEO_RECORDER, "                AVVideoAverageBitRateKey: 1000 * 1000,\n",
                   "                AVVideoAverageBitRateKey: 2000 * 1000, // pluma: 1000 kbit/s in Telegram (task 052)\n"))
    edits.append((ROUND_VIDEO_RECORDER_NEO, "            AVVideoAverageBitRateKey: 1_200_000,\n",
                   "            AVVideoAverageBitRateKey: 2_000_000, // pluma: 1200 kbit/s in Telegram (task 052)\n"))
    # A round video that is not cropped is sent as recorded, so the table's
    # 96 kbit/s must be set here as well, for the built-in microphone only.
    # Any other input keeps upstream's 64: the recording fails if the writer
    # refuses the settings. A recording through AirPods on iOS 27.2.1 reset
    # as soon as the camera image came, and not without them (13.5 build 114,
    # 2026-12-11); with a headset the writer now gets upstream's settings.
    edits.append((ROUND_VIDEO_RECORDER_NEO, "                audioSettings[AVSampleRateKey] = format.sampleRate\n",
                   "                audioSettings[AVSampleRateKey] = format.sampleRate\n"
                   "                let inputs = AVAudioSession.sharedInstance().currentRoute.inputs\n"
                   "                if format.sampleRate >= 44100.0 && !inputs.isEmpty && inputs.allSatisfy({ $0.portType == .builtInMic }) {\n"
                   "                    audioSettings[AVEncoderBitRateKey] = 96_000 // pluma: 64 kbit/s in Telegram (task 052), built-in microphone only\n"
                   "                }\n"))
    edits.append((GIF_CONVERTER, "              AVVideoAverageBitRateKey: @(500000),\n",
                   "              AVVideoAverageBitRateKey: @(1000000), // pluma: 500000 in Telegram (task 052)\n"))
    edits.append((VIDEO_FETCH, VIDEO_DEFAULT_PRESET_OLD, VIDEO_DEFAULT_PRESET))
    edits.append((CHAT_EDITOR_VIDEO, TRIM_SAVE_OLD, TRIM_SAVE))
    return tuple(edits)


def patch_video_quality(tree):
    """Higher bitrates than Telegram's for every video quality, round videos
    and GIF files."""
    for rel, old, new in video_quality_edits():
        tree.replace(rel, old, new)


def verify_video_quality(tree):
    for rel, old, new in video_quality_edits():
        text = tree.read(rel)
        if text.count(new) != 1 or (old not in new and old in text):
            raise PatchError(f"{rel}: not Pluma's video bitrates ({old.strip().splitlines()[-1]!r} in Telegram)")


# --- palette "graphite and sage" ----------------------------------------------
#
# Task 017 of the server repository. Graphite for text, icons and headers;
# sage the single accent:
#
#   role                         light                       dark
#   accent (buttons, switches,   #5B7A5E, white text         #9DBB9F, text #131513
#     counters, selection)
#   soft accent                  #6F8F72 on #E3EAE2          #7FA082 on #2C3A2D
#   links                        #4F6E52                     #B2CEB4
#   incoming bubble              #F1F2F0                     #232623
#   outgoing bubble              #E3EAE2 -> #D5E1D4,         #2C3A2D -> #36473A,
#                                  text #1F2E20                text #E8ECE8
#   time and checks, outgoing    #5B7A5E                     #B2CEB4
#   background                   #FFFFFF                     #131513
#
# The default themes of a fresh install are Day Classic and, with the system's
# dark mode, Night; both take these colours. Text and secondary text keep
# upstream's greys, which differ from the palette's by a shade.

# Night with the palette's accent picked in the theme settings (the first
# accent there, PresentationThemeSettings): the text and marks on the accent
# (unread counters, check boxes, the verified badge's check) are the palette's
# #131513, as in Night itself, not upstream's black for light accents.
NIGHT_SAGE_TEXT = ("            if initialAccentColor.rgb == 0x9dbb9f {\n"
                   "                // pluma: the palette's text on its accent, as in Night itself.\n"
                   "                secondaryBadgeTextColor = UIColor(rgb: 0x131513)\n")

# The colours of the avatars that stand for Saved Messages and for reposts.
AVATAR_SAVED_MESSAGES = ("    static let savedMessagesColors: [UIColor] = [\n"
                         "        UIColor(rgb: 0x2a9ef1), UIColor(rgb: 0x72d5fd)\n")
AVATAR_REPOST = ("    static let repostColors: [UIColor] = [\n"
                 "        UIColor(rgb: 0x3DA1FD), UIColor(rgb: 0x34C76F)\n")

# Sage is pale enough (HSB saturation 0.16) for the send button without bubbles
# to take it for a black or white accent and turn system blue.
SEND_GLASS_OLD = "    if saturation < 0.2 || builtInBlues.contains(accentColor.rgb) {\n"
SEND_GLASS = ("    // pluma: Night's sage is the accent, not a colourless one.\n"
              "    if accentColor.rgb != 0x9dbb9f && (saturation < 0.2 || builtInBlues.contains(accentColor.rgb)) {\n")
SEND_GLASS_ICON_OLD = "        guard let tinted = generateTintedImage(image: image, color: .white) else {\n"
SEND_GLASS_ICON = ("        // pluma: a dark glyph on Night's sage, as on every control of that accent.\n"
                   "        guard let tinted = generateTintedImage(image: image, color: interfaceState.theme.chat.inputPanel.panelControlAccentColor.rgb == 0x9dbb9f ? UIColor(rgb: 0x131513) : .white) else {\n")

# (file, text, replacement, how many times).
PALETTE_EDITS = (
    # Day Classic (and Day): the accent, the source of 64 colours.
    (DAY_THEME, "public let defaultDayAccentColor = UIColor(rgb: 0x0088ff)\n",
     "public let defaultDayAccentColor = UIColor(rgb: 0x5b7a5e) // pluma: sage\n", 1),
    (DAY_THEME, "        startButtonColor: UIColor(rgb: 0x2ca5e0),\n", "        startButtonColor: defaultDayAccentColor,\n", 1),
    (DAY_THEME, "PresentationThemeGradientColors(topColor: UIColor(rgb: 0x46739e), bottomColor: UIColor(rgb: 0x2a5982))",
     "PresentationThemeGradientColors(topColor: UIColor(rgb: 0x5b7a5e), bottomColor: UIColor(rgb: 0x4f6e52))", 1),
    (DAY_THEME, "        contentColor: UIColor(rgb: 0x35c759),\n", "        contentColor: defaultDayAccentColor,\n", 1),
    (DAY_THEME, "neutral1: PresentationThemeFillForeground(fillColor: UIColor(rgb: 0x4892f2),",
     "neutral1: PresentationThemeFillForeground(fillColor: UIColor(rgb: 0x6f8f72),", 1),
    (DAY_THEME, "        itemSelectedBackgroundColor: UIColor(rgb: 0xe9f0fa),\n",
     "        itemSelectedBackgroundColor: UIColor(rgb: 0xe3eae2),\n", 1),
    (DAY_THEME, "        checkmarkColor: day ? defaultDayAccentColor : UIColor(rgb: 0x21c004),\n",
     "        checkmarkColor: defaultDayAccentColor,\n", 1),
    (DAY_THEME, "PresentationThemeGradientColors(topColor: UIColor(rgb: 0x72d5fd), bottomColor: UIColor(rgb: 0x2a9ef1))",
     "PresentationThemeGradientColors(topColor: UIColor(rgb: 0x9dbb9f), bottomColor: UIColor(rgb: 0x5b7a5e))", 1),
    (DAY_THEME, "storyUnseenColors: PresentationThemeGradientColors(topColor: UIColor(rgb: 0x34C76F), bottomColor: UIColor(rgb: 0x3DA1FD))",
     "storyUnseenColors: PresentationThemeGradientColors(topColor: UIColor(rgb: 0x9dbb9f), bottomColor: UIColor(rgb: 0x4f6e52))", 1),
    # Day Classic's messages: the incoming bubble (and its highlight)...
    (DAY_THEME, "                    fill: [UIColor(rgb: 0xffffff)],\n                    highlightedFill: UIColor(rgb: 0xd9f4ff),\n",
     "                    fill: [UIColor(rgb: 0xf1f2f0)],\n                    highlightedFill: UIColor(rgb: 0xe3eae2),\n", 2),
    (DAY_THEME, "highlightedFill: UIColor(rgb: 0xd9f4ff),", "highlightedFill: UIColor(rgb: 0xe3eae2),", 2),
    (DAY_THEME, "UIColor(rgb: 0x004bad)", "UIColor(rgb: 0x4f6e52)", 6),
    (DAY_THEME, "fileTitleColor: UIColor(rgb: 0x0b8bed),", "fileTitleColor: UIColor(rgb: 0x4f6e52),", 1),
    # ... the outgoing one, sage instead of green, with its time and checks.
    (DAY_THEME, "fill: [UIColor(rgb: 0xe1ffc7)],", "fill: [UIColor(rgb: 0xe3eae2), UIColor(rgb: 0xd5e1d4)],", 2),
    (DAY_THEME, "highlightedFill: UIColor(rgb: 0xbaff93),", "highlightedFill: UIColor(rgb: 0xc5d4c4),", 2),
    (DAY_THEME, "UIColor(rgb: 0x3fc33b)", "UIColor(rgb: 0x5b7a5e)", 12),
    (DAY_THEME, "            primaryTextColor: UIColor(rgb: 0x000000),\n"
                "            secondaryTextColor: UIColor(rgb: 0x008c09, alpha: 0.8),\n",
     "            primaryTextColor: UIColor(rgb: 0x1f2e20),\n"
     "            secondaryTextColor: UIColor(rgb: 0x5b7a5e),\n", 1),
    (DAY_THEME, "fileDurationColor: UIColor(rgb: 0x008c09, alpha: 0.8),", "fileDurationColor: UIColor(rgb: 0x5b7a5e),", 1),
    (DAY_THEME, "accentTextColor: UIColor(rgb: 0x00a700),", "accentTextColor: UIColor(rgb: 0x4f6e52),", 1),
    (DAY_THEME, "UIColor(rgb: 0x93d987)", "UIColor(rgb: 0x9dbb9f)", 3),
    (DAY_THEME, "mediaControlInnerBackgroundColor: UIColor(rgb: 0xe1ffc7),", "mediaControlInnerBackgroundColor: UIColor(rgb: 0xe3eae2),", 1),
    (DAY_THEME, "pendingActivityColor: UIColor(rgb: 0x42b649),", "pendingActivityColor: UIColor(rgb: 0x5b7a5e),", 1),
    (DAY_THEME, "fileTitleColor: UIColor(rgb: 0x3faa3c),", "fileTitleColor: UIColor(rgb: 0x4f6e52),", 1),
    (DAY_THEME, "fileDescriptionColor: UIColor(rgb: 0x6fb26a),", "fileDescriptionColor: UIColor(rgb: 0x6f8f72),", 1),
    (DAY_THEME, "mediaPlaceholderColor: UIColor(rgb: 0xd2f2b6),", "mediaPlaceholderColor: UIColor(rgb: 0xd5e1d4),", 1),
    (DAY_THEME, "UIColor(rgb: 0x00A700)", "UIColor(rgb: 0x5b7a5e)", 4),
    (DAY_THEME, "textSelectionColor: UIColor(rgb: 0xbbde9f),", "textSelectionColor: UIColor(rgb: 0x5b7a5e, alpha: 0.25),", 1),
    (DAY_THEME, "outgoingCheckColor: UIColor(rgb: 0x19c700),", "outgoingCheckColor: UIColor(rgb: 0x5b7a5e),", 1),
    # Bluish greys of buttons in chats and of sticker outlines.
    (DAY_THEME, "UIColor(rgb: 0x596e89, alpha: 0.35)", "UIColor(rgb: 0x6b6f6b, alpha: 0.35)", 2),
    (DAY_THEME, "UIColor(rgb: 0x86a9c9, alpha: 0.5)", "UIColor(rgb: 0x9aa29a, alpha: 0.5)", 2),
    # Day's outgoing gradient, which ends in the accent.
    (DAY_THEME, "fill: [UIColor(rgb: 0x57b2e0), defaultDayAccentColor],", "fill: [UIColor(rgb: 0x6f8f72), defaultDayAccentColor],", 2),
    (DAY_THEME, "highlightedFill: UIColor(rgb: 0x57b2e0).withMultipliedBrightnessBy(0.7),",
     "highlightedFill: UIColor(rgb: 0x6f8f72).withMultipliedBrightnessBy(0.7),", 2),
    (DAY_THEME, "mediaPlaceholderColor: UIColor(rgb: 0x0077d9),", "mediaPlaceholderColor: UIColor(rgb: 0x4f6e52),", 1),
    # Day Classic's chat background: plain white, not Telegram's pattern (a
    # file on Telegram's servers). The dates and service messages on it: grey
    # on #F1F2F0, as Day has them on white.
    (DAY_THEME, "    let defaultPatternWallpaper: TelegramWallpaper = defaultBuiltinWallpaper(data: .default, "
                "colors: defaultBuiltinWallpaperGradientColors.map(\\.rgb))\n",
     "    // pluma: a plain white chat background.\n"
     "    let defaultPatternWallpaper: TelegramWallpaper = .color(0xffffff)\n", 1),
    (DAY_THEME, "withDefaultWallpaper: PresentationThemeServiceMessageColorComponents(fill: UIColor(rgb: 0x939fab, alpha: 0.5), "
                "primaryText: UIColor(rgb: 0xffffff), linkHighlight: UIColor(rgb: 0x748391, alpha: 0.25), scam: UIColor(rgb: 0xffffff), "
                "dateFillStatic: UIColor(rgb: 0x000000, alpha: 0.2), dateFillFloating: UIColor(rgb: 0x939fab, alpha: 0.5))",
     "withDefaultWallpaper: PresentationThemeServiceMessageColorComponents(fill: UIColor(rgb: 0xf1f2f0), "
     "primaryText: UIColor(rgb: 0x6b6f6b), linkHighlight: UIColor(rgb: 0x748391, alpha: 0.25), scam: UIColor(rgb: 0xff3b30), "
     "dateFillStatic: UIColor(rgb: 0xf1f2f0), dateFillFloating: UIColor(rgb: 0xf1f2f0, alpha: 0.9))", 1),
    (DAY_THEME, "        dateTextColor: PresentationThemeVariableColor(color: UIColor(rgb: 0xffffff))\n",
     "        dateTextColor: PresentationThemeVariableColor(withWallpaper: UIColor(rgb: 0xffffff), "
     "withoutWallpaper: UIColor(rgb: 0x6b6f6b))\n", 1),

    # Night: sage where it is white (its accent), the palette's bubbles and
    # background, dark text on the accent.
    # NIGHT_ONE_FILL: the outgoing bubble is one colour, the palette's
    # 0x2c3a2d (0x36473a stays its highlight). Two colours make a gradient image, and
    # with the plain .color background below (hasWallpaper false) such a
    # bubble is a clipped gradient rectangle that only a knockout image in
    # the background's colour rounds off and gives its tail
    # (PresentationThemeEssentialGraphics.swift:239-243,
    # WallpaperBackgroundNode.swift:1965-1969, ChatMessageBubbleItemNode
    # backgroundMaskMode, ChatMessageBackground.swift:609,668,692-730);
    # whenever the two layers disagree the bubbles showed as square blocks.
    # Upstream's Night has a pattern background, so its gradient is masked.
    (DARK_THEME, "accentColor: UIColor(rgb: 0x3e88f7), backgroundColors: [], bubbleColors: [], animateBubbleColors: false,",
     "accentColor: UIColor(rgb: 0x9dbb9f), backgroundColors: [], bubbleColors: [], animateBubbleColors: false,", 1),
    (DARK_THEME, "        } else if accentColor.rgb == 0x3e88f7 {\n            bubbleColors = [\n                0x0771ff,\n"
                 "                0x9047ff,\n                0xa256bf,\n            ].reversed()\n",
     "        } else if accentColor.rgb == 0x9dbb9f {\n            // pluma: the palette's outgoing bubbles with its accent, one colour\n"
     "            // (NIGHT_ONE_FILL).\n"
     "            bubbleColors = [0x2c3a2d]\n", 1),
    (DARK_THEME, "            if initialAccentColor.lightness > 0.735 {\n                secondaryBadgeTextColor = UIColor(rgb: 0x000000)\n",
     NIGHT_SAGE_TEXT + "            } else if initialAccentColor.lightness > 0.735 {\n"
     "                secondaryBadgeTextColor = UIColor(rgb: 0x000000)\n", 1),
    (DARK_THEME, "    let rootNavigationBar = PresentationThemeRootNavigationBar(\n        buttonColor: UIColor(rgb: 0xffffff),\n",
     "    let rootNavigationBar = PresentationThemeRootNavigationBar(\n        buttonColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        accentTextColor: UIColor(rgb: 0xffffff),\n        blurredBackgroundColor:",
     "        accentTextColor: UIColor(rgb: 0x9dbb9f),\n        blurredBackgroundColor:", 1),
    (DARK_THEME, "        badgeBackgroundColor:  UIColor(rgb: 0xffffff),\n        badgeStrokeColor: UIColor(rgb: 0x1c1c1d),\n"
                 "        badgeTextColor:  UIColor(rgb: 0x000000)",
     "        badgeBackgroundColor:  UIColor(rgb: 0x9dbb9f),\n        badgeStrokeColor: UIColor(rgb: 0x1c1c1d),\n"
     "        badgeTextColor:  UIColor(rgb: 0x131513)", 2),
    (DARK_THEME, "        selectedIconColor: UIColor(rgb: 0xffffff),\n", "        selectedIconColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        selectedTextColor: UIColor(rgb: 0xffffff),\n", "        selectedTextColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        accentColor: UIColor(rgb: 0xffffff),\n", "        accentColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        accentTextColor: UIColor(rgb: 0xffffff),\n        disabledTextColor: UIColor(rgb: 0x525252),\n"
                 "        startButtonColor: UIColor(rgb: 0xffffff),\n",
     "        accentTextColor: UIColor(rgb: 0x9dbb9f),\n        disabledTextColor: UIColor(rgb: 0x525252),\n"
     "        startButtonColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        contentColor: UIColor(rgb: 0x67ce67),\n", "        contentColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        blocksBackgroundColor: UIColor(rgb: 0x000000),\n", "        blocksBackgroundColor: UIColor(rgb: 0x131513),\n", 1),
    (DARK_THEME, "        plainBackgroundColor: UIColor(rgb: 0x000000),\n", "        plainBackgroundColor: UIColor(rgb: 0x131513),\n", 1),
    (DARK_THEME, "        itemAccentColor: UIColor(rgb: 0xffffff),\n", "        itemAccentColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "            fillColor: UIColor(rgb: 0xffffff),\n            strokeColor: UIColor(rgb: 0xffffff, alpha: 0.3),\n"
                 "            foregroundColor:  UIColor(rgb: 0x000000)\n",
     "            fillColor: UIColor(rgb: 0x9dbb9f),\n            strokeColor: UIColor(rgb: 0xffffff, alpha: 0.3),\n"
     "            foregroundColor:  UIColor(rgb: 0x131513)\n", 1),
    (DARK_THEME, "itemBarChart: PresentationThemeItemBarChart(color1: UIColor(rgb: 0xffffff),",
     "itemBarChart: PresentationThemeItemBarChart(color1: UIColor(rgb: 0x9dbb9f),", 1),
    (DARK_THEME, "        backgroundColor: UIColor(rgb: 0x000000),\n        itemSeparatorColor:",
     "        backgroundColor: UIColor(rgb: 0x131513),\n        itemSeparatorColor:", 1),
    (DARK_THEME, "        itemBackgroundColor: UIColor(rgb: 0x000000),\n        pinnedItemBackgroundColor:",
     "        itemBackgroundColor: UIColor(rgb: 0x131513),\n        pinnedItemBackgroundColor:", 1),
    (DARK_THEME, "        checkmarkColor: UIColor(rgb: 0xffffff),\n", "        checkmarkColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        unreadBadgeActiveBackgroundColor: UIColor(rgb: 0xffffff),\n        unreadBadgeActiveTextColor: UIColor(rgb: 0x000000),\n",
     "        unreadBadgeActiveBackgroundColor: UIColor(rgb: 0x9dbb9f),\n        unreadBadgeActiveTextColor: UIColor(rgb: 0x131513),\n", 1),
    (DARK_THEME, "        verifiedIconFillColor: UIColor(rgb: 0xffffff),\n        verifiedIconForegroundColor:  UIColor(rgb: 0x000000),\n",
     "        verifiedIconFillColor: UIColor(rgb: 0x9dbb9f),\n        verifiedIconForegroundColor:  UIColor(rgb: 0x131513),\n", 1),
    (DARK_THEME, "PresentationThemeGradientColors(topColor: UIColor(rgb: 0x72d5fd), bottomColor: UIColor(rgb: 0x2a9ef1))",
     "PresentationThemeGradientColors(topColor: UIColor(rgb: 0x9dbb9f), bottomColor: UIColor(rgb: 0x5b7a5e))", 1),
    (DARK_THEME, "storyUnseenColors: PresentationThemeGradientColors(topColor: UIColor(rgb: 0x34C76F), bottomColor: UIColor(rgb: 0x3DA1FD))",
     "storyUnseenColors: PresentationThemeGradientColors(topColor: UIColor(rgb: 0xb2ceb4), bottomColor: UIColor(rgb: 0x7fa082))", 1),
    (DARK_THEME, "fill: [UIColor(rgb: 0x1D1D1D, alpha: incomingBubbleAlpha)],", "fill: [UIColor(rgb: 0x232623, alpha: incomingBubbleAlpha)],", 2),
    (DARK_THEME, "fill: [UIColor(rgb: 0x61BCF9), UIColor(rgb: 0x0088ff)],\n                    highlightedFill: UIColor(rgb: 0x61BCF9),",
     "fill: [UIColor(rgb: 0x2c3a2d)],\n                    highlightedFill: UIColor(rgb: 0x36473a),", 2),
    (DARK_THEME, "        infoLinkTextColor: UIColor(rgb: 0xffffff),\n        outgoingCheckColor: UIColor(rgb: 0xffffff),\n",
     "        infoLinkTextColor: UIColor(rgb: 0xb2ceb4),\n        outgoingCheckColor: UIColor(rgb: 0xb2ceb4),\n", 1),
    (DARK_THEME, "selectionControlColors: PresentationThemeFillStrokeForeground(fillColor: UIColor(rgb: 0xffffff), "
                 "strokeColor: UIColor(rgb: 0xffffff), foregroundColor:  UIColor(rgb: 0x000000)),",
     "selectionControlColors: PresentationThemeFillStrokeForeground(fillColor: UIColor(rgb: 0x9dbb9f), "
     "strokeColor: UIColor(rgb: 0xffffff), foregroundColor:  UIColor(rgb: 0x131513)),", 1),
    (DARK_THEME, "        buttonColor: UIColor(rgb: 0xffffff),\n        micLevelColor: UIColor(rgb: 0xffffff, alpha: 0.2),\n"
                 "        activeIconColor:  UIColor(rgb: 0x000000)\n",
     "        buttonColor: UIColor(rgb: 0x9dbb9f),\n        micLevelColor: UIColor(rgb: 0x9dbb9f, alpha: 0.2),\n"
     "        activeIconColor:  UIColor(rgb: 0x131513)\n", 1),
    (DARK_THEME, "        panelBackgroundColorNoWallpaper: UIColor(rgb: 0x000000),\n",
     "        panelBackgroundColorNoWallpaper: UIColor(rgb: 0x131513),\n", 1),
    (DARK_THEME, "        panelControlAccentColor: UIColor(rgb: 0xffffff),\n", "        panelControlAccentColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        actionControlFillColor: UIColor(rgb: 0xffffff),\n        actionControlForegroundColor:  UIColor(rgb: 0x000000),\n",
     "        actionControlFillColor: UIColor(rgb: 0x9dbb9f),\n        actionControlForegroundColor:  UIColor(rgb: 0x131513),\n", 1),
    (DARK_THEME, "        badgeBackgroundColor: UIColor(rgb: 0xffffff),\n        badgeStrokeColor: UIColor(rgb: 0xffffff),\n"
                 "        badgeTextColor:  UIColor(rgb: 0x000000)\n",
     "        badgeBackgroundColor: UIColor(rgb: 0x9dbb9f),\n        badgeStrokeColor: UIColor(rgb: 0x9dbb9f),\n"
     "        badgeTextColor:  UIColor(rgb: 0x131513)\n", 1),
    (DARK_THEME, "        standardActionTextColor: UIColor(rgb: 0xffffff),\n", "        standardActionTextColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        controlAccentColor: UIColor(rgb: 0xffffff),\n", "        controlAccentColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    (DARK_THEME, "        checkContentColor:  UIColor(rgb: 0x000000)\n", "        checkContentColor:  UIColor(rgb: 0x131513)\n", 1),
    (DARK_THEME, "        badgeFillColor: UIColor(rgb: 0xffffff),\n        badgeForegroundColor: UIColor(rgb: 0x000000),\n",
     "        badgeFillColor: UIColor(rgb: 0x9dbb9f),\n        badgeForegroundColor: UIColor(rgb: 0x131513),\n", 1),
    # Night's chat background: plain graphite, not Telegram's pattern.
    (DARK_THEME, "    let defaultPatternWallpaper: TelegramWallpaper = defaultBuiltinWallpaper(data: .default, "
                 "colors: defaultDarkWallpaperGradientColors.map(\\.rgb), intensity: -34)\n",
     "    // pluma: a plain graphite chat background.\n"
     "    let defaultPatternWallpaper: TelegramWallpaper = .color(0x131513)\n", 1),

    # With the system's dark mode the app gave Night the blue accent; Night
    # is in Pluma's colours itself now.
    (PRESENTATION_DATA, "                            if automaticTheme == .builtin(.night) && effectiveColors == nil {\n"
                        "                                effectiveColors = PresentationThemeAccentColor(baseColor: .blue)\n"
                        "                            }\n",
     "                            // pluma: no blue accent for Night; it has Pluma's colours itself.\n", 1),
    # The first accent the theme settings offer, the default one: sage.
    (THEME_SETTINGS, "            case .blue:\n                value = 0x0088ff\n",
     "            case .blue:\n                value = 0x5b7a5e // pluma: sage\n", 1),
    (THEME_SETTINGS, "            if baseTheme == .night && self.baseColor == .blue {\n                return UIColor(rgb: 0x3e88f7)\n",
     "            if baseTheme == .night && self.baseColor == .blue {\n                return UIColor(rgb: 0x9dbb9f) // pluma: sage\n", 1),
    # The accent of the legacy screens (camera, media editor, location).
    (LEGACY_COLORS, "        color = TGColorWithHex(0x0088ff);\n", "        color = TGColorWithHex(0x5b7a5e); // pluma: sage\n", 1),
    # The avatars drawn instead of a photo: Saved Messages (also replies and
    # notes) and reposted stories, gradients of Telegram's blue in any theme.
    (AVATAR_NODE, AVATAR_SAVED_MESSAGES, AVATAR_SAVED_MESSAGES.replace(
        "UIColor(rgb: 0x2a9ef1), UIColor(rgb: 0x72d5fd)\n",
        "UIColor(rgb: 0x5b7a5e), UIColor(rgb: 0x9dbb9f) // pluma: sage\n"), 1),
    (AVATAR_NODE, AVATAR_REPOST, AVATAR_REPOST.replace(
        "UIColor(rgb: 0x3DA1FD), UIColor(rgb: 0x34C76F)\n",
        "UIColor(rgb: 0x4f6e52), UIColor(rgb: 0x9dbb9f) // pluma: sage\n"), 1),
    # Night without bubbles (13.2).
    (MAKE_THEME, "/// Only the bubbles are gray: the night half keeps Telegram's blue accent instead of Night's white.\n"
     "private let neutralNightAccentColor = UIColor(rgb: 0x3e88f7)\n",
     "/// Only the bubbles are gray: the night half keeps Night's accent.\n"
     "private let neutralNightAccentColor = UIColor(rgb: 0x9dbb9f) // pluma: sage\n", 1),
    (SEND_BUTTON, SEND_GLASS_OLD, SEND_GLASS, 1),
    (SEND_BUTTON, SEND_GLASS_ICON_OLD, SEND_GLASS_ICON, 1),
) + tuple((rel, "UIColor(rgb: 0x0088ff)", "UIColor(rgb: 0x5b7a5e)", count) for rel, count in MEDIA_EDITOR_ACCENTS)

# Night's message colours, each kind on one long line: (file, a text that
# only that line has, edits within the line).
PALETTE_LINE_EDITS = (
    # Incoming: sage links and controls.
    (DARK_THEME, "            secondaryTextColor: UIColor(rgb: 0xffffff, alpha: 0.5), linkTextColor: UIColor(rgb: 0xffffff),", (
        ("linkTextColor: UIColor(rgb: 0xffffff),", "linkTextColor: UIColor(rgb: 0xb2ceb4),", 1),
        ("accentTextColor: UIColor(rgb: 0xffffff),", "accentTextColor: UIColor(rgb: 0x9dbb9f),", 1),
        ("accentControlColor: UIColor(rgb: 0xffffff),", "accentControlColor: UIColor(rgb: 0x9dbb9f),", 1),
        ("mediaActiveControlColor: UIColor(rgb: 0xffffff),", "mediaActiveControlColor: UIColor(rgb: 0x9dbb9f),", 1),
        ("radioProgress: UIColor(rgb: 0xffffff),", "radioProgress: UIColor(rgb: 0x9dbb9f),", 1),
        (" bar: UIColor(rgb: 0xffffff),", " bar: UIColor(rgb: 0x9dbb9f),", 1),
        ("textSelectionColor: UIColor(rgb: 0xffffff, alpha: 0.2),", "textSelectionColor: UIColor(rgb: 0x9dbb9f, alpha: 0.3),", 1),
        ("textSelectionKnobColor: UIColor(rgb: 0xffffff)", "textSelectionKnobColor: UIColor(rgb: 0x9dbb9f)", 1),
    )),
    # Outgoing: light text, light sage time, checks, links and controls.
    (DARK_THEME, "            ), primaryTextColor: UIColor(rgb: 0xffffff), secondaryTextColor: UIColor(rgb: 0xffffff, alpha: 0.5),", (
        ("primaryTextColor: UIColor(rgb: 0xffffff),", "primaryTextColor: UIColor(rgb: 0xe8ece8),", 1),
        ("secondaryTextColor: UIColor(rgb: 0xffffff, alpha: 0.5),", "secondaryTextColor: UIColor(rgb: 0xb2ceb4),", 1),
        ("linkTextColor: UIColor(rgb: 0xffffff),", "linkTextColor: UIColor(rgb: 0xb2ceb4),", 1),
        ("accentTextColor: UIColor(rgb: 0xffffff),", "accentTextColor: UIColor(rgb: 0xb2ceb4),", 1),
        ("accentControlColor: UIColor(rgb: 0xffffff),", "accentControlColor: UIColor(rgb: 0xb2ceb4),", 1),
        ("mediaActiveControlColor: UIColor(rgb: 0xffffff),", "mediaActiveControlColor: UIColor(rgb: 0xb2ceb4),", 1),
        ("mediaControlInnerBackgroundColor:  UIColor(rgb: 0x313131),", "mediaControlInnerBackgroundColor:  UIColor(rgb: 0x2c3a2d),", 1),
        ("radioProgress: UIColor(rgb: 0xffffff),", "radioProgress: UIColor(rgb: 0xb2ceb4),", 1),
        (" bar: UIColor(rgb: 0xffffff),", " bar: UIColor(rgb: 0xb2ceb4),", 1),
        ("textSelectionKnobColor: UIColor(rgb: 0xffffff)", "textSelectionKnobColor: UIColor(rgb: 0xb2ceb4)", 1),
    )),
)

# Telegram's blues of the default themes; none may be left.
TELEGRAM_BLUES = ("0x0088ff", "0x3e88f7", "0x2ca5e0", "0x46739e", "0x4892f2", "0xe9f0fa", "0x72d5fd", "0x2a9ef1",
                  "0x3DA1FD", "0xd9f4ff", "0x004bad", "0x0b8bed", "0x57b2e0", "0x0077d9", "0x61BCF9")


SUPPORT_ITEMS_OLD = src(" " * 4, """
    items[.support]!.append(PeerInfoScreenDisclosureItem(id: 0, text: presentationData.strings.Settings_Support, icon: PresentationResourcesSettings.support, action: {
        interaction.openSettings(.support)
    }))
    items[.support]!.append(PeerInfoScreenDisclosureItem(id: 1, text: presentationData.strings.Settings_FAQ, icon: PresentationResourcesSettings.faq, action: {
        interaction.openSettings(.faq)
    }))
    items[.support]!.append(PeerInfoScreenDisclosureItem(id: 2, text: presentationData.strings.Settings_Tips, icon: PresentationResourcesSettings.tips, action: {
        interaction.openSettings(.tips)
    }))
""")

SUPPORT_SEARCH_OLD = src(" " * 8, """
    let helpItems = helpSearchableItems(context: context)
    allItems.append(contentsOf: helpItems)
""")


# The menu of a crash log: this item sends it to a bot of Telegram's team, by a
# username anybody could take on the server.
CRASH_REPORT_TEAM_OLD = src(" " * 12, """
    .action(ContextMenuActionItem(text: "Send to Telegram Team", icon: { theme in
        return generateTintedImage(image: UIImage(bundleImageName: "Chat/Context Menu/Forward"), color: theme.contextMenu.primaryColor)
    }, action: { controller, _ in
        controller?.dismiss(completion: {
            self.confirmSend(report)
        })
    })),
""")
CRASH_REPORT_TEAM = "            // pluma: no item that sends the log to Telegram's team.\n"
# The prompt after a crash (off by default, a switch on the Crash Logs screen)
# sent to the same bot. Its button lets the user pick the chat, as "Share Log".
CRASH_REPORT_SHARE_OLD = "    private func share(_ report: CrashReport) {\n"
CRASH_REPORT_SHARE = "    func share(_ report: CrashReport) {\n"
CRASH_REPORT_PROMPT_OLD = "                actions.send(pending[0], context: context)\n"
CRASH_REPORT_PROMPT = ("                // pluma: to a chat the user picks; the username of Telegram's crash bot is anybody's here.\n"
                       "                actions.share(pending[0])\n")


def patch_support(tree):
    """The last section of Settings leads to Telegram's services only: "Ask a
    Question" asks the server for Telegram's support account (help.getSupport,
    which Pluma's server does not serve), the FAQ is telegram.org/faq and
    "Features" is the channel @TelegramTips. The section goes, and so do its
    items in the settings search."""
    tree.replace_lines(SETTINGS_ITEMS, SUPPORT_ITEMS_OLD,
                       "    // pluma: no support section; its items lead to Telegram's support, FAQ and channel.\n")
    tree.replace_lines(SETTINGS_SEARCH, SUPPORT_SEARCH_OLD,
                       "        // pluma: no support, FAQ or features items (see PeerInfoSettingsItems.swift).\n")
    tree.replace(CRASH_REPORTS, CRASH_REPORT_TEAM_OLD, CRASH_REPORT_TEAM)
    tree.replace(CRASH_REPORTS, CRASH_REPORT_SHARE_OLD, CRASH_REPORT_SHARE)
    tree.replace(CRASH_REPORTS, CRASH_REPORT_PROMPT_OLD, CRASH_REPORT_PROMPT)


def verify_crash_reports(tree):
    """Nothing may reach the send to the bot: confirmSend has no caller, and
    the one call of send left is its own."""
    text = tree.read(CRASH_REPORTS)
    if (text.count(CRASH_REPORT_TEAM) != 1 or text.count(CRASH_REPORT_PROMPT) != 1
            or ".confirmSend(" in text or len(re.findall(r"\.send\(", text)) != 1):
        raise PatchError(f"{CRASH_REPORTS}: a crash log can still be sent to Telegram's team")


def verify_support(tree):
    if "items[.support]!.append(" in tree.read(SETTINGS_ITEMS):
        raise PatchError(f"{SETTINGS_ITEMS}: Settings still lead to Telegram's support")
    if "helpSearchableItems(context: context)" in tree.read(SETTINGS_SEARCH):
        raise PatchError(f"{SETTINGS_SEARCH}: the settings search still leads to Telegram's support")
    verify_crash_reports(tree)


# --- login code screens ----------------------------------------------------------
#
# Task 076 of the server repository (ADR 0044). Pluma sends no SMS: a login
# code goes to the person's other Pluma sessions (auth.sentCodeTypeApp), or to
# the person's own Telegram account, written by an account of Pluma's there
# (auth.sentCodeTypeFragmentSms, its url "tg://resolve?domain=<that account>"
# or "" when unknown), or nowhere, and the administrator issues it
# (auth.sentCodeTypeSms, the screen of a code that did not reach Telegram).
# next_type is codeTypeSms whenever auth.resendCode can move on: from a code
# in the app or in Telegram to the screen of one that did not reach Telegram,
# and from that one (after a countdown, the timeout) to a new delivery
# through Telegram. The screens say so:
#   - the App screen stays as it is (Login_EnterCodeTelegramText, "the Pluma
#     app on your other device"); its link, "Get the code via SMS" upstream
#     (AuthorizationOptionText.swift 109, 122), is "Didn't get the code?";
#   - FragmentSms keeps the layout of Fragment's screen
#     (AuthorizationSequenceCodeEntryControllerNode.swift 546-555, 759-762):
#     the title "Check Telegram", the text naming the phone, and the big
#     button "Open Telegram", which opens the chat with the account in the
#     Telegram app; not Fragment's sticker, icon and colours but the sticker
#     of the other code screens (played three times, as Fragment's is) and
#     the accent of the app. Fragment's screen has no link; it gets "Didn't
#     get the code?" over the button, laid out as the word and phrase codes
#     lay out theirs (780-792);
#   - Sms takes the same layout: "Code didn't reach Telegram", the way to let
#     Telegram find the person by number, the button "Open Telegram settings"
#     (tg://settings/phone_privacy, which Telegram opens on that setting:
#     OpenUrl.swift 1025-1026), and "Send again in m:ss", then "Send again";
#   - with no next_type, "Didn't get the code?" shows "Ask the administrator"
#     instead of a mail to Telegram's sms@telegram.org with
#     auth.reportMissingCode (AuthorizationSequenceController.swift 642-649,
#     presentDidNotGetCodeUI 1453-1475), in the login and in the change of the
#     phone number (ChangePhoneNumberController.swift 104-113), which shows
#     the same screen and never offers a next_type.
# A new type after auth.resendCode is a new screen: the sequence controller
# reuses the code screen only for the same type (AuthorizationSequence-
# Controller.swift 366-373), so the button, the texts and the countdown follow
# each answer. The same type with the same data (Sms after Sms) keeps the
# screen and its data, and updateData passes it over (AuthorizationSequence-
# CodeEntryController.swift 204); so each answer also restarts the countdown
# of the screen it reaches: "Send again in 0:30" again.
#
# The link asks for one resend at a time: while the answer is awaited it is
# dimmed, as the code is, and a tap does nothing. The answers it may get:
#   - PHONE_CODE_EXPIRED: back to the phone number, as a code that expired at
#     sign in goes (AuthorizationSequenceController.swift 612-615);
#   - SEND_CODE_UNAVAILABLE (nothing more can be sent): "Ask the
#     administrator", as "Didn't get the code?" says without a next_type;
#   - FLOOD_WAIT: upstream's "Too many attempts" (Login_CodeFloodError), and
#     the link waits before it offers another try: the screen's countdown, or
#     60 s on a screen without one, the default of Telegram's Android app
#     (LoginActivity.java 1903-1905): TelegramCore keeps no seconds of
#     FLOOD_WAIT (Authorization.swift 550-551).
#
# The text of a code that did not reach Telegram is long. Upstream makes
# every code screen fit between the bars and the keyboard (Authorization-
# SequenceCodeEntryControllerNode.swift 813-822): the sticker goes when the
# content does not fit, and the navigation bar becomes the top. What still
# does not fit on the screens of task 076 (an iPhone SE or mini with the
# keyboard up) is the text: it scrolls between the title and the code, so
# the field, the link and the button stay in view. Under the
# code there is room for the error line (40 pt: animateError puts it 24 pt
# under the field), not Fragment's 104 pt for a screen without a link.
#
# The buttons open Telegram's links in the Telegram app: Pluma does not
# register tg:// (patch_scheme). openUrl drops every tg:// link
# (AppDelegate.swift 851-853); it lets these two through and nothing else.
# Each button shows only when the Telegram app is there to open its link
# (canOpenURL, with tg in LSApplicationQueriesSchemes), checked again in the
# login when the app becomes active (the change of the phone number checks it
# when its code screen opens).
#
# The texts are the Telegram app's, not Pluma's: added after the rename
# (patch_names) and kept by verify_names exactly as they are. English is
# bundled; the other languages come with the server's language pack, under
# the same keys (the generated strings fall back to English).
LOGIN_OPTION_TEXT = "submodules/AuthorizationUtils/Sources/AuthorizationOptionText.swift"
LOGIN_CODE_NODE = "submodules/AuthorizationUI/Sources/AuthorizationSequenceCodeEntryControllerNode.swift"
LOGIN_CODE_CONTROLLER = "submodules/AuthorizationUI/Sources/AuthorizationSequenceCodeEntryController.swift"
LOGIN_SEQUENCE = "submodules/AuthorizationUI/Sources/AuthorizationSequenceController.swift"
CHANGE_PHONE = "submodules/SettingsUI/Sources/ChangePhoneNumberController.swift"
# (key, value with {name} for the app's name), as the entries of the English
# strings write them.
LOGIN_CODE_STRINGS = (
    ("Pluma.Login.CheckTelegramTitle", "Check Telegram"),
    ("Pluma.Login.CheckTelegramText",
     "We've sent the code for **%@** to your Telegram, in a message from the {name} account."),
    ("Pluma.Login.OpenTelegram", "Open Telegram"),
    ("Pluma.Login.DidNotGetCode", "Didn't get the code?"),
    ("Pluma.Login.NotDeliveredTitle", "Code didn't reach Telegram"),
    ("Pluma.Login.NotDeliveredText",
     "The code for **%@** didn't reach your Telegram. Let Telegram find you by your number: "
     "**Settings → Privacy and Security → Phone Number → Who can find me by my number? → Everybody**."
     "\\n\\nNo Telegram? Ask the administrator for the code and enter it here."),
    ("Pluma.Login.OpenTelegramSettings", "Open Telegram settings"),
    ("Pluma.Login.SendAgainIn", "Send again in %@"),
    ("Pluma.Login.SendAgain", "Send again"),
    ("Pluma.Login.AskAdministratorTitle", "Ask the administrator"),
    ("Pluma.Login.AskAdministratorText", "Ask the {name} administrator for your code and enter it here."),
)
LOGIN_CODE_STRINGS_HEAD = "\n// pluma: the login code screens (task 076); Telegram here is the Telegram app.\n"
TELEGRAM_PHONE_PRIVACY = "tg://settings/phone_privacy"

LOGIN_ALERT = ("title: {strings}.Pluma_Login_AskAdministratorTitle, text: {strings}.Pluma_Login_AskAdministratorText, "
               "actions: [TextAlertAction(type: .defaultAction, title: {strings}.Common_OK, action: {{}})]), in: .window(.root))\n")
LOGIN_CODE_EDITS = (
    # The texts under the title.
    (LOGIN_OPTION_TEXT,
     "    case .sms:\n"
     "        return parseMarkdownIntoAttributedString(strings.Login_EnterCodeSMSText(phoneNumber).string, attributes: attributes, textAlignment: .center)\n"
     "    case .otherSession:\n",
     "    case .sms:\n"
     "        // pluma: no code goes by SMS; this one did not reach the person's Telegram (task 076).\n"
     "        return parseMarkdownIntoAttributedString(strings.Pluma_Login_NotDeliveredText(phoneNumber).string, attributes: attributes, textAlignment: .center)\n"
     "    case .otherSession:\n"),
    (LOGIN_OPTION_TEXT,
     "    case .fragment:\n"
     "        return parseMarkdownIntoAttributedString(strings.Login_EnterCodeFragmentText(phoneNumber).string, attributes: attributes, textAlignment: .center)\n",
     "    case .fragment:\n"
     "        // pluma: no Fragment numbers; this code went to the person's Telegram (task 076).\n"
     "        return parseMarkdownIntoAttributedString(strings.Pluma_Login_CheckTelegramText(phoneNumber).string, attributes: attributes, textAlignment: .center)\n"),
    # The link under the code.
    (LOGIN_OPTION_TEXT,
     "    if let nextType = nextType, let timeout = timeout, timeout > 0 {\n",
     src(" " * 4, """
         // pluma: no code goes by SMS (task 076). A code in the app or in Telegram (FragmentSms)
         // offers "Didn't get the code?", which leads to the screen of a code that did not reach
         // Telegram (Sms); that one counts down to "Send again", which tries Telegram anew.
         // Without a next type "Didn't get the code?" tells where else the code comes from.
         // A countdown on a screen that has none from the server is the wait after FLOOD_WAIT:
         // the link is inactive until it ends.
         switch currentType {
         case .otherSession, .fragment, .sms:
             if case .sms = currentType, nextType != nil {
                 if let timeout, timeout > 0 {
                     let timeString = NSString(format: "%d:%.02d", Int(timeout / 60), Int(timeout % 60))
                     return (NSAttributedString(string: strings.Pluma_Login_SendAgainIn(timeString as String).string, font: font, textColor: primaryColor, paragraphAlignment: .center), false)
                 }
                 return (NSAttributedString(string: strings.Pluma_Login_SendAgain, font: font, textColor: accentColor, paragraphAlignment: .center), true)
             }
             if nextType != nil, let timeout, timeout > 0 {
                 return (NSAttributedString(string: strings.Pluma_Login_DidNotGetCode, font: font, textColor: primaryColor, paragraphAlignment: .center), false)
             }
             return (NSAttributedString(string: strings.Pluma_Login_DidNotGetCode, font: font, textColor: accentColor, paragraphAlignment: .center), true)
         default:
             break
         }

         if let nextType = nextType, let timeout = timeout, timeout > 0 {
     """)),
    # The screen: whether Telegram can open the button's link, and the link.
    (LOGIN_CODE_NODE,
     "    var openFragment: ((String) -> Void)?\n",
     "    var openFragment: ((String) -> Void)?\n"
     "    // pluma: whether another app (the Telegram app, which owns tg://) opens a link (task 076).\n"
     "    var canOpenUrl: ((String) -> Bool)?\n"
     "    private var telegramUrl: String?\n"
     "    // pluma: the text of a screen of a code in Telegram or of one that did not reach it, scrolled\n"
     "    // when the screen cannot show it whole (task 076).\n"
     "    private let currentOptionScrollNode = ASScrollNode()\n"),
    (LOGIN_CODE_NODE,
     "    func updateData(number: String, email: String?, codeType: SentAuthorizationCodeType, nextType: AuthorizationCodeNextType?, timeout: Int32?, appleSignInAllowed: Bool, previousCodeType: SentAuthorizationCodeType?, isPrevious: Bool) {\n",
     src(" " * 4, """
         // pluma: the screens of a code sent to the person's Telegram (FragmentSms) and of one
         // that did not reach it (Sms): Fragment's layout, with a button that opens the Telegram
         // app (task 076).
         private var isTelegramCodeScreen: Bool {
             switch self.codeType {
             case .fragment, .sms:
                 return true
             default:
                 return false
             }
         }

         // pluma: the button's link: the chat with the account that wrote the code, or Telegram's
         // privacy settings of the phone number; nil, and no button, without a link or without the
         // Telegram app to open it.
         private func currentTelegramUrl() -> String? {
             let url: String
             switch self.codeType {
             case let .fragment(chatUrl, _):
                 url = chatUrl
             case .sms:
                 url = "tg://settings/phone_privacy"
             default:
                 return nil
             }
             if url.isEmpty || self.canOpenUrl?(url) != true {
                 return nil
             }
             return url
         }

         // pluma: Telegram may have been installed or removed while the app was in the background.
         func updateTelegramUrl() {
             let url = self.currentTelegramUrl()
             if url != self.telegramUrl {
                 self.telegramUrl = url
                 if let (layout, navigationHeight) = self.layoutArguments {
                     self.containerLayoutUpdated(layout, navigationBarHeight: navigationHeight, transition: .immediate)
                 }
             }
         }

         // pluma: the screens whose link asks the server for the code anew: a code in the other
         // sessions, in Telegram, or one that did not reach Telegram (task 076).
         private var hasResendLink: Bool {
             switch self.codeType {
             case .otherSession, .fragment, .sms:
                 return true
             default:
                 return false
             }
         }

         // pluma: a screen of a code in Telegram or of one that did not reach it fits between the
         // bars and the keyboard (task 076). Without the sticker, which goes as on every code screen
         // when the content does not fit at half its spacing (authorizationLayoutItemsFit), what
         // still does not fit is the text: it scrolls between the title and the code, so the field,
         // the link and the button stay in view. Its spacing goes too when it would leave less than
         // three lines of the text.
         private func fitTelegramCodeScreen(items: inout [AuthorizationLayoutItem], height: CGFloat, textSize: CGSize) {
             guard self.isTelegramCodeScreen, let textIndex = items.firstIndex(where: { $0.node === self.currentOptionNode }) else {
                 return
             }
             func spacing(_ items: [AuthorizationLayoutItem]) -> CGFloat {
                 return items.reduce(0.0, { $0 + (min($1.spacingBefore.weight, $1.spacingBefore.maxValue) + min($1.spacingAfter.weight, $1.spacingAfter.maxValue)) * 0.5 })
             }
             func heights(_ items: [AuthorizationLayoutItem]) -> CGFloat {
                 return items.reduce(0.0, { $0 + $1.size.height })
             }
             let otherHeights = heights(items) - textSize.height
             var textHeight = height - otherHeights - spacing(items)
             if textHeight < min(textSize.height, ceil(Font.regular(17.0).lineHeight * 3.0)) {
                 textHeight = height - otherHeights
             }
             textHeight = max(0.0, min(textSize.height, floorToScreenPixels(textHeight)))

             let scrollNode = self.currentOptionScrollNode
             if self.currentOptionNode.supernode !== scrollNode {
                 self.insertSubnode(scrollNode, aboveSubnode: self.currentOptionNode)
                 scrollNode.addSubnode(self.currentOptionNode)
                 scrollNode.view.showsHorizontalScrollIndicator = false
                 scrollNode.view.contentInsetAdjustmentBehavior = .never
             }
             let scrolled = scrollNode.view.contentSize.height > scrollNode.bounds.height
             self.currentOptionNode.frame = CGRect(origin: CGPoint(), size: textSize)
             scrollNode.view.contentSize = textSize
             let maxOffset = textSize.height - textHeight
             if scrollNode.view.contentOffset.y > maxOffset {
                 scrollNode.view.contentOffset = CGPoint(x: 0.0, y: maxOffset)
             }
             if maxOffset > 0.0 && !scrolled {
                 Queue.mainQueue().justDispatch { [weak self] in
                     self?.currentOptionScrollNode.view.flashScrollIndicators()
                 }
             }
             items[textIndex].node = scrollNode
             items[textIndex].size = CGSize(width: textSize.width, height: textHeight)
         }

         func updateData(number: String, email: String?, codeType: SentAuthorizationCodeType, nextType: AuthorizationCodeNextType?, timeout: Int32?, appleSignInAllowed: Bool, previousCodeType: SentAuthorizationCodeType?, isPrevious: Bool) {
     """)),
    (LOGIN_CODE_NODE,
     "        self.nextOptionArrowNode.isHidden = previousCodeType == nil || !isPrevious\n",
     "        self.nextOptionArrowNode.isHidden = previousCodeType == nil || !isPrevious\n"
     "        // pluma: the link of the button of a code in Telegram or of one that did not reach it (task 076).\n"
     "        self.telegramUrl = self.currentTelegramUrl()\n"),
    # The titles and the buttons.
    (LOGIN_CODE_NODE,
     "            case .sms:\n"
     "                self.titleNode.attributedText = NSAttributedString(string: self.strings.Login_EnterCodeSMSTitle, font: Font.semibold(28.0), textColor: self.theme.list.itemPrimaryTextColor)\n"
     "            case .fragment:\n"
     "                self.titleNode.attributedText = NSAttributedString(string: self.strings.Login_EnterCodeFragmentTitle, font: Font.semibold(28.0), textColor: self.theme.list.itemPrimaryTextColor)\n"
     "               \n"
     "                self.proceedNode.title = self.strings.Login_OpenFragment\n"
     "                self.proceedNode.updateTheme(SolidRoundedButtonTheme(backgroundColor: UIColor(rgb: 0x37475a), foregroundColor: .white))\n"
     "                self.proceedNode.isEnabled = true\n"
     "                \n"
     "                animationName = \"IntroFragment\"\n"
     "                animationPlaybackMode = .count(3)\n"
     "                self.proceedNode.animation = \"anim_fragment\"\n",
     "            case .sms:\n"
     "                // pluma: no code goes by SMS; this one did not reach the person's Telegram. Fragment's\n"
     "                // layout and its sticker's playback, with the sticker and the accent of the other code\n"
     "                // screens; the button opens Telegram's privacy settings of the phone number (task 076).\n"
     "                self.titleNode.attributedText = NSAttributedString(string: self.strings.Pluma_Login_NotDeliveredTitle, font: Font.semibold(28.0), textColor: self.theme.list.itemPrimaryTextColor)\n"
     "                \n"
     "                self.proceedNode.title = self.strings.Pluma_Login_OpenTelegramSettings\n"
     "                self.proceedNode.isEnabled = true\n"
     "                \n"
     "                animationPlaybackMode = .count(3)\n"
     "            case .fragment:\n"
     "                // pluma: no Fragment numbers; this code went to the person's Telegram. Fragment's\n"
     "                // layout without its sticker, icon and colours; the button opens the chat with the\n"
     "                // account that wrote the code in the Telegram app (task 076).\n"
     "                self.titleNode.attributedText = NSAttributedString(string: self.strings.Pluma_Login_CheckTelegramTitle, font: Font.semibold(28.0), textColor: self.theme.list.itemPrimaryTextColor)\n"
     "                \n"
     "                self.proceedNode.title = self.strings.Pluma_Login_OpenTelegram\n"
     "                self.proceedNode.isEnabled = true\n"
     "                \n"
     "                animationPlaybackMode = .count(3)\n"),
    # The button stands over the keyboard, as Fragment's does.
    (LOGIN_CODE_NODE,
     "            case .email, .fragment:\n"
     "                insets.bottom = max(inputHeight, insets.bottom)\n",
     "            case .email, .fragment, .sms: // pluma: .sms has Fragment's button (task 076).\n"
     "                insets.bottom = max(inputHeight, insets.bottom)\n"),
    # The link over the button.
    (LOGIN_CODE_NODE,
     "                if case .fragment = codeType {\n"
     "                    self.proceedNode.isHidden = false\n",
     src(" " * 16, """
         if self.isTelegramCodeScreen {
             // pluma: "Didn't get the code?" or "Send again" over the button, as the word and phrase
             // codes lay them out (Fragment's screen has no link); the button only when the
             // Telegram app is there to open its link (task 076).
             self.nextOptionButtonNode.isHidden = false
             items.append(AuthorizationLayoutItem(node: self.nextOptionButtonNode, size: nextOptionSize, spacingBefore: AuthorizationLayoutItemSpacing(weight: 50.0, maxValue: 120.0), spacingAfter: AuthorizationLayoutItemSpacing(weight: 0.0, maxValue: 0.0)))
             self.proceedNode.isHidden = self.telegramUrl == nil
             if !self.proceedNode.isHidden {
                 additionalBottomInset = 100.0
             }
     """)),
    (LOGIN_CODE_NODE,
     "        case let .fragment(url, _):\n"
     "            self.openFragment?(url)\n",
     "        case .fragment, .sms:\n"
     "            // pluma: the link of the Telegram app (task 076).\n"
     "            if let url = self.telegramUrl {\n"
     "                self.openFragment?(url)\n"
     "            }\n"),
    # Under the code, room for the error line instead of Fragment's room for a
    # screen without a link.
    (LOGIN_CODE_NODE,
     "                    items.append(AuthorizationLayoutItem(node: self.codeInputView, size: codeFieldSize, spacingBefore: AuthorizationLayoutItemSpacing(weight: 30.0, maxValue: 30.0), spacingAfter: AuthorizationLayoutItemSpacing(weight: canReset || pendingDate != nil ? 0.0 : 104.0, maxValue: canReset || pendingDate != nil ? 0.0 : 104.0)))\n",
     "                    // pluma: the screens of a code in Telegram and of one that did not reach it keep room for\n"
     "                    // the error line under the code (24 pt under it, animateError) over their link, not\n"
     "                    // Fragment's 104 pt for a screen without one (task 076).\n"
     "                    let codeSpacingAfter = self.isTelegramCodeScreen ? AuthorizationLayoutItemSpacing(weight: 30.0, maxValue: 30.0) : AuthorizationLayoutItemSpacing(weight: canReset || pendingDate != nil ? 0.0 : 104.0, maxValue: canReset || pendingDate != nil ? 0.0 : 104.0)\n"
     "                    items.append(AuthorizationLayoutItem(node: self.codeInputView, size: codeFieldSize, spacingBefore: AuthorizationLayoutItemSpacing(weight: 30.0, maxValue: 30.0), spacingAfter: codeSpacingAfter))\n"),
    # The screen fits between the bars and the keyboard.
    (LOGIN_CODE_NODE,
     "        let _ = layoutAuthorizationItems(bounds: CGRect(origin: CGPoint(x: bandMinX, y: insets.top), size: CGSize(width: bandWidth, height: layout.size.height - insets.top - insets.bottom - additionalBottomInset)), items: items, transition: transition, failIfDoesNotFit: false)\n",
     "        // pluma: with the text scrolled when the content does not fit without the sticker either (task 076).\n"
     "        self.fitTelegramCodeScreen(items: &items, height: layout.size.height - insets.top - insets.bottom - additionalBottomInset, textSize: currentOptionSize)\n"
     "        let _ = layoutAuthorizationItems(bounds: CGRect(origin: CGPoint(x: bandMinX, y: insets.top), size: CGSize(width: bandWidth, height: layout.size.height - insets.top - insets.bottom - additionalBottomInset)), items: items, transition: transition, failIfDoesNotFit: false)\n"),
    (LOGIN_CODE_NODE,
     "        self.currentOptionActivateAreaNode.frame = self.currentOptionNode.frame\n",
     "        // pluma: the text of a screen of task 076 lies in its scroll node.\n"
     "        self.currentOptionActivateAreaNode.frame = self.currentOptionNode.supernode === self.currentOptionScrollNode ? self.currentOptionScrollNode.frame : self.currentOptionNode.frame\n"),
    # One resend at a time.
    (LOGIN_CODE_NODE,
     "            self.codeInputView.alpha = self.inProgress ? 0.6 : 1.0\n",
     "            self.codeInputView.alpha = self.inProgress ? 0.6 : 1.0\n"
     "            // pluma: the link waits for the answer it asked for, dimmed as the code is; a tap does\n"
     "            // nothing meanwhile (nextOptionNodePressed) (task 076).\n"
     "            if self.hasResendLink {\n"
     "                self.nextOptionButtonNode.alpha = self.inProgress ? 0.6 : 1.0\n"
     "            }\n"),
    (LOGIN_CODE_NODE,
     "    @objc func nextOptionNodePressed() {\n"
     "        self.requestAnotherOption?()\n",
     "    @objc func nextOptionNodePressed() {\n"
     "        // pluma: one request at a time from the link of a code screen of task 076.\n"
     "        if self.hasResendLink && self.inProgress {\n"
     "            return\n"
     "        }\n"
     "        self.requestAnotherOption?()\n"),
    # The controller of the screen passes the check through.
    (LOGIN_CODE_CONTROLLER,
     "    public var openFragment: ((String) -> Void)?\n",
     "    public var openFragment: ((String) -> Void)?\n"
     "    // pluma: whether the Telegram app opens a link of the screen (task 076).\n"
     "    public var canOpenUrl: ((String) -> Bool)?\n"),
    (LOGIN_CODE_CONTROLLER,
     "        self.controllerNode.openFragment = { [weak self] url in\n"
     "            self?.openFragment?(url)\n"
     "        }\n",
     "        self.controllerNode.openFragment = { [weak self] url in\n"
     "            self?.openFragment?(url)\n"
     "        }\n"
     "        \n"
     "        self.controllerNode.canOpenUrl = { [weak self] url in\n"
     "            return self?.canOpenUrl?(url) ?? false\n"
     "        }\n"),
    (LOGIN_CODE_CONTROLLER,
     "    func updateAppIsActive(_ isActive: Bool) {\n"
     "        self.controllerNode.updatePasteVisibility()\n",
     "    func updateAppIsActive(_ isActive: Bool) {\n"
     "        self.controllerNode.updatePasteVisibility()\n"
     "        self.controllerNode.updateTelegramUrl() // pluma: Telegram may have been installed meanwhile (task 076).\n"),
    (LOGIN_CODE_CONTROLLER,
     "    public func updateData(number: String, email: String?, codeType: SentAuthorizationCodeType, nextType: AuthorizationCodeNextType?, timeout: Int32?, termsOfService: (UnauthorizedAccountTermsOfService, Bool)?, previousCodeType: SentAuthorizationCodeType?, isPrevious: Bool) {\n",
     src(" " * 4, """
         // pluma: an answer of auth.resendCode restarts the countdown of the screen it reaches, also
         // when that is this screen with the same data, which updateData passes over (Sms after Sms
         // counts down to "Send again" anew). After FLOOD_WAIT the link waits the screen's countdown,
         // or 60 s without one, the default of Telegram's Android app (LoginActivity.java 1903-1905):
         // TelegramCore keeps no seconds of FLOOD_WAIT (task 076).
         func restartCountdown(afterFloodWait: Bool) {
             guard let (number, email, codeType, nextType, timeout, previousCodeType, isPrevious) = self.data, self.isNodeLoaded else {
                 return
             }
             var countdown = timeout
             if afterFloodWait && (timeout ?? 0) <= 0 {
                 countdown = 60
             }
             var appleSignInAllowed = false
             if case let .email(_, _, _, _, appleSignInAllowedValue, _) = codeType {
                 appleSignInAllowed = appleSignInAllowedValue
             }
             self.controllerNode.updateData(number: number, email: email, codeType: codeType, nextType: nextType, timeout: countdown, appleSignInAllowed: appleSignInAllowed, previousCodeType: previousCodeType, isPrevious: isPrevious)
             self.requestLayout(transition: .immediate)
         }

         public func updateData(number: String, email: String?, codeType: SentAuthorizationCodeType, nextType: AuthorizationCodeNextType?, timeout: Int32?, termsOfService: (UnauthorizedAccountTermsOfService, Bool)?, previousCodeType: SentAuthorizationCodeType?, isPrevious: Bool) {
     """)),
    # The login: "Didn't get the code?" with nothing more to send, and the check.
    (LOGIN_SEQUENCE,
     "                if nextType == nil {\n"
     "                    if let controller {\n"
     "                        let carrier = CTCarrier()\n"
     "                        let mnc = carrier.mobileNetworkCode ?? \"none\"\n"
     "                        let _ = strongSelf.engine.auth.reportMissingCode(phoneNumber: number, phoneCodeHash: phoneCodeHash, mnc: mnc).start()\n"
     "                        \n"
     "                        AuthorizationSequenceController.presentDidNotGetCodeUI(sharedContext: strongSelf.sharedContext, controller: controller, presentationData: strongSelf.presentationData, phoneNumber: number, mnc: mnc)\n"
     "                    }\n",
     "                if nextType == nil {\n"
     "                    // pluma: nothing more can be sent; the administrator issues the code. No mail to\n"
     "                    // Telegram's support about a missing SMS, no auth.reportMissingCode (task 076).\n"
     "                    if let controller {\n"
     "                        controller.present(textAlertController(sharedContext: strongSelf.sharedContext, "
     + LOGIN_ALERT.format(strings="strongSelf.presentationData.strings") +
     "                    }\n"),
    # The answers of auth.resendCode.
    (LOGIN_SEQUENCE,
     "                    |> deliverOnMainQueue).startStrict(next: { result in\n"
     "                        controller?.inProgress = false\n",
     "                    |> deliverOnMainQueue).startStrict(next: { result in\n"
     "                        controller?.inProgress = false\n"
     "                        // pluma: the countdown starts anew, also on the same screen (task 076).\n"
     "                        controller?.restartCountdown(afterFloodWait: false)\n"),
    (LOGIN_SEQUENCE,
     "                            controller.inProgress = false\n"
     "                            \n"
     "                            var actions: [TextAlertAction] = [TextAlertAction(type: .defaultAction, title: strongSelf.presentationData.strings.Common_OK, action: {})]\n",
     "                            controller.inProgress = false\n"
     "                            \n"
     + src(" " * 28, """
         // pluma: a code that expired goes back to the phone number, as at sign in (codeExpired
         // above); with nothing more to send, the administrator issues the code; after FLOOD_WAIT
         // the link waits before it offers another try (task 076).
         if case let .generic(info) = error, let description = info?.1 {
             if description == "PHONE_CODE_EXPIRED" {
                 let account = strongSelf.account
                 let _ = strongSelf.engine.auth.setState(state: UnauthorizedAccountState(isTestingEnvironment: account.testingEnvironment, masterDatacenterId: account.masterDatacenterId, contents: .empty)).startStandalone()
                 controller.present(textAlertController(sharedContext: strongSelf.sharedContext, title: nil, text: strongSelf.presentationData.strings.Login_CodeExpired, actions: [TextAlertAction(type: .defaultAction, title: strongSelf.presentationData.strings.Common_OK, action: {})]), in: .window(.root))
                 return
             }
             if description == "SEND_CODE_UNAVAILABLE" {
                 controller.present(textAlertController(sharedContext: strongSelf.sharedContext, %s
                 return
             }
         }
         if case .limitExceeded = error {
             controller.restartCountdown(afterFloodWait: true)
         }

         var actions: [TextAlertAction] = [TextAlertAction(type: .defaultAction, title: strongSelf.presentationData.strings.Common_OK, action: {})]
     """) % LOGIN_ALERT.format(strings="strongSelf.presentationData.strings").rstrip("\n")),
    (LOGIN_SEQUENCE,
     "        controller.openFragment = { [weak self] url in\n"
     "            if let strongSelf = self {\n"
     "                strongSelf.sharedContext.applicationBindings.openUrl(url)\n"
     "            }\n"
     "        }\n",
     "        controller.openFragment = { [weak self] url in\n"
     "            if let strongSelf = self {\n"
     "                strongSelf.sharedContext.applicationBindings.openUrl(url)\n"
     "            }\n"
     "        }\n"
     "        // pluma: the button of a code in Telegram or of one that did not reach it shows when the\n"
     "        // Telegram app is there to open its link (task 076).\n"
     "        controller.canOpenUrl = { [weak self] url in\n"
     "            return self?.sharedContext.applicationBindings.canOpenUrl(url) ?? false\n"
     "        }\n"),
    # The change of the phone number: the same screen, never a next type.
    (CHANGE_PHONE,
     "                let carrier = CTCarrier()\n"
     "                let mnc = carrier.mobileNetworkCode ?? \"none\"\n"
     "                let _ = context.engine.auth.reportMissingCode(phoneNumber: phoneNumber, phoneCodeHash: next.hash, mnc: mnc).start()\n"
     "                \n"
     "                AuthorizationSequenceController.presentDidNotGetCodeUI(sharedContext: context.sharedContext, controller: codeController, presentationData: context.sharedContext.currentPresentationData.with({ $0 }), phoneNumber: phoneNumber, mnc: mnc)\n"
     "            }\n"
     "            codeController.openFragment = { url in\n"
     "                context.sharedContext.applicationBindings.openUrl(url)\n"
     "            }\n",
     "                // pluma: the administrator issues the code that does not come. No mail to Telegram's\n"
     "                // support about a missing SMS, no auth.reportMissingCode (task 076).\n"
     "                codeController.present(textAlertController(context: context, "
     + LOGIN_ALERT.format(strings="presentationData.strings") +
     "            }\n"
     "            codeController.openFragment = { url in\n"
     "                context.sharedContext.applicationBindings.openUrl(url)\n"
     "            }\n"
     "            // pluma: the button of a code that did not reach Telegram, when the Telegram app is there (task 076).\n"
     "            codeController.canOpenUrl = { url in\n"
     "                return context.sharedContext.applicationBindings.canOpenUrl(url)\n"
     "            }\n"),
    # Telegram's two links open the Telegram app; any other tg:// link is dropped.
    (APP_DELEGATE,
     "                if parsed.scheme == \"tg\" {\n"
     "                    return\n"
     "                }\n",
     src(" " * 16, """
         // pluma: tg:// is Telegram's scheme, not Pluma's (patch_scheme). Two links of the login
         // code screen open the Telegram app: the chat with the account that wrote the code and
         // the privacy settings of the phone number (task 076). Any other one is dropped.
         let opensTelegram = (parsed.host == "resolve" && parsed.path.isEmpty && parsed.query?.range(of: "^domain=[A-Za-z0-9_]+$", options: .regularExpression) != nil) || (parsed.host == "settings" && parsed.path == "/phone_privacy" && parsed.query == nil)
         if parsed.scheme == "tg" && !opensTelegram {
             return
         }
     """)),
    # canOpenURL answers for the schemes the app declares only.
    (APP_BUILD,
     "        <string>rizogo</string>\n"
     "    </array>\n",
     "        <string>rizogo</string>\n"
     "        <string>tg</string>\n"
     "    </array>\n"),
)
# The check job fetches only the paths the patch reads (ci/fetch-upstream.sh sparse).
UPSTREAM_PATHS += tuple(sorted({rel for rel, _, _ in LOGIN_CODE_EDITS} - set(UPSTREAM_PATHS)))


def login_code_entries(c):
    """The entries of the English strings, as the file writes them."""
    return [f'"{key}" = "{value.replace("{name}", c.app_name)}";' for key, value in LOGIN_CODE_STRINGS]


def patch_login_codes(tree, c):
    """The login code screens tell where the code went: the other sessions,
    the person's Telegram, or nowhere, and the administrator issues it; no
    SMS and no Telegram's support. After patch_names: the texts name the
    Telegram app."""
    for key, _ in LOGIN_CODE_STRINGS:
        tree.expect(STRINGS, f'"{key}" = ', 0)
    text = tree.read(STRINGS)
    tree.write(STRINGS, text + ("" if text.endswith("\n") else "\n") + LOGIN_CODE_STRINGS_HEAD
               + "".join(entry + "\n" for entry in login_code_entries(c)))
    for rel, old, new in LOGIN_CODE_EDITS:
        tree.replace(rel, old, new)


def verify_login_codes(tree, c):
    strings = tree.read(STRINGS)
    for (key, _), entry in zip(LOGIN_CODE_STRINGS, login_code_entries(c)):
        if strings.count(f'"{key}" = ') != 1 or entry + "\n" not in strings:
            raise PatchError(f"{STRINGS}: {key} is not the text of the login code screens")
    for rel, old, new in LOGIN_CODE_EDITS:
        text = tree.read(rel)
        if text.count(new) != 1 or old in text.replace(new, ""):
            raise PatchError(f"{rel}: the login code edit {new.strip().splitlines()[0]!r} is not there")
    # Nothing leads to Telegram's support: presentDidNotGetCodeUI stays
    # defined, with no caller.
    for rel in (LOGIN_SEQUENCE, CHANGE_PHONE):
        text = tree.read(rel)
        if "reportMissingCode(" in text or text.count("presentDidNotGetCodeUI(") != text.count("func presentDidNotGetCodeUI("):
            raise PatchError(f"{rel}: \"Didn't get the code?\" still writes to Telegram's support")
    node = tree.read(LOGIN_CODE_NODE)
    for fragment in ("Login_OpenFragment", "IntroFragment", "anim_fragment", "0x37475a"):
        if fragment in node:
            raise PatchError(f"{LOGIN_CODE_NODE}: the code screen still shows Fragment ({fragment})")
    options = tree.read(LOGIN_OPTION_TEXT)
    if "Login_EnterCodeFragmentText" in options:
        raise PatchError(f"{LOGIN_OPTION_TEXT}: a code in Telegram still reads as Fragment's")

# --- App Store ---------------------------------------------------------------


def infoplist_value(tree, rel, key):
    """The value of key in an InfoPlist.strings, unescaped."""
    m = re.search(r'^"' + re.escape(key) + r'" = "((?:[^"\\]|\\.)*)";$', tree.read(rel), re.M)
    if not m:
        raise PatchError(f"{rel}: no {key}; upstream changed it")
    return re.sub(r"\\(.)", r"\1", m.group(1))


def xml_text(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def siri_vocabulary(phrases, name):
    """An AppIntentVocabulary.plist with one example phrase per intent, laid
    out as upstream's."""
    entries = "".join(
        "\t\t<dict>\n"
        "\t\t\t<key>IntentName</key>\n"
        f"\t\t\t<string>{intent}</string>\n"
        "\t\t\t<key>IntentExamples</key>\n"
        "\t\t\t<array>\n"
        f"\t\t\t\t<string>{xml_text(phrase.format(name=name))}</string>\n"
        "\t\t\t</array>\n"
        "\t\t</dict>\n"
        for intent, phrase in zip(SIRI_INTENTS, phrases))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n<dict>\n\t<key>IntentPhrases</key>\n\t<array>\n'
            + entries + "\t</array>\n</dict>\n</plist>\n")


def patch_store(tree, c):
    """What App Store Connect warns about on upload: the purpose of
    background location, that of the Apple Music library, no Apple font in the bundle, and Siri phrases for
    every intent in every language."""
    purpose = infoplist_value(tree, INFOPLIST_STRINGS.format("en"), LOCATION_KEY)
    tree.replace(APP_BUILD, LOCATION_ANCHOR,
                 f"    <key>{LOCATION_KEY}</key>\n    <string>{xml_text(purpose)}</string>\n" + LOCATION_ANCHOR)

    tree.replace(APP_BUILD, LIBRARY_ANCHOR,
                 f"    <key>{LIBRARY_KEY}</key>\n    <string>{xml_text(LIBRARY_PURPOSE['en'])}</string>\n" + LIBRARY_ANCHOR)
    for lang, text in LIBRARY_PURPOSE.items():
        tree.replace(INFOPLIST_STRINGS.format(lang), LIBRARY_STRINGS_ANCHOR,
                     f'"{LIBRARY_KEY}" = "{text}";\n' + LIBRARY_STRINGS_ANCHOR)

    for fallback in CAMERA_FONT_FALLBACKS:
        tree.expect(FONT, fallback)
    for old, new in CAMERA_ASSETS_FALLBACKS:
        tree.replace(CAMERA_ASSETS, old, new)
    tree.replace(APP_BUILD, CAMERA_FONTS_PLIST, "")
    for rel, sha256 in CAMERA_FONTS.items():
        tree.remove_file(rel, sha256)

    tree.expect(APP_BUILD, SIRI_EXTENSION_INTENTS)
    for lang, phrases in SIRI_PHRASES.items():
        tree.replace_file(SIRI_VOCABULARY.format(lang), SIRI_UPSTREAM[lang],
                          siri_vocabulary(phrases, c.app_name).encode("utf-8"))


def verify_store(tree, c):
    build = tree.read(APP_BUILD)
    if f"<key>{LOCATION_KEY}</key>" not in build:
        raise PatchError(f"{APP_BUILD}: no purpose of background location ({LOCATION_KEY})")
    if f"<key>{LIBRARY_KEY}</key>" not in build:
        raise PatchError(f"{APP_BUILD}: no purpose of the Apple Music library ({LIBRARY_KEY})")
    for lang in INFOPLIST_NAMES:
        rel = INFOPLIST_STRINGS.format(lang)
        if f'"{LIBRARY_KEY}" = "' not in tree.read(rel):
            raise PatchError(f"{rel}: no purpose of the Apple Music library ({LIBRARY_KEY})")
    if "AremacFS" in build or any(tree.sha256(rel) for rel in CAMERA_FONTS):
        raise PatchError(f"{APP_BUILD}: the bundle still carries SF Camera, an Apple font")
    assets = tree.read(CAMERA_ASSETS)
    if any(new not in assets for _, new in CAMERA_ASSETS_FALLBACKS):
        raise PatchError(f"{CAMERA_ASSETS}: the camera's font has no fallback without SF Camera")
    bundled = (p.parent.name.removesuffix(".lproj") for p in (tree.root / SIRI_VOCABULARY).parent.parent.glob("*.lproj/AppIntentVocabulary.plist"))
    unknown = sorted(set(bundled) - set(SIRI_PHRASES))
    if unknown:
        raise PatchError(f"{SIRI_VOCABULARY.format(unknown[0])}: a vocabulary the patch does not replace")
    for lang, phrases in SIRI_PHRASES.items():
        rel = SIRI_VOCABULARY.format(lang)
        text = tree.read(rel)
        if TELEGRAM_WORD.search(text) or any(f"<string>{i}</string>" not in text for i in SIRI_INTENTS):
            raise PatchError(f"{rel}: not a phrase in {c.app_name}'s name for every Siri intent")


def patch_palette(tree):
    for rel, old, new, count in PALETTE_EDITS:
        tree.replace(rel, old, new, count=count)
    for rel, anchor, edits in PALETTE_LINE_EDITS:
        tree.replace_in_line(rel, anchor, edits)


def verify_media_editor_accent(tree):
    for rel, _ in MEDIA_EDITOR_ACCENTS:
        if "0x0088ff" in tree.read(rel).lower():
            raise PatchError(f"{rel}: a media editor still has Telegram's blue")


def verify_palette(tree):
    for rel in (DAY_THEME, DARK_THEME, MAKE_THEME):
        text = tree.read(rel)
        for blue in TELEGRAM_BLUES:
            if blue in text:
                raise PatchError(f"{rel}: Telegram's blue {blue} is still there")
    verify_media_editor_accent(tree)
    send_button = tree.read(SEND_BUTTON)
    if send_button.count(SEND_GLASS) != 1 or send_button.count(SEND_GLASS_ICON) != 1:
        raise PatchError(f"{SEND_BUTTON}: Night's sage does not reach the send button")
    if "PresentationThemeAccentColor(baseColor: .blue)" in tree.read(PRESENTATION_DATA):
        raise PatchError(f"{PRESENTATION_DATA}: Night still gets the blue accent")
    # The other avatar colours are the peer colours, one per user
    # (verify_identity).
    avatars = tree.read(AVATAR_NODE)
    for name in ("savedMessagesColors", "repostColors"):
        found = re.search(r"    static let %s: \[UIColor\] = \[\n(.*)\n" % name, avatars)
        if not found or any(blue.lower() in found.group(1).lower() for blue in TELEGRAM_BLUES):
            raise PatchError(f"{AVATAR_NODE}: {name} is not sage")


# --- people's identity colours -----------------------------------------------
#
# Telegram gives every user and chat one of seven colours: its own, or the
# one of its id, id % 7 (nameColor, PeerUtils.swift). 0 red, 1 orange,
# 2 violet, 3 green, 4 cyan, 5 blue, 6 pink. It is the letter avatar, the
# name in groups, the bar and title of replies and link previews
# (PeerNameColors.get in ChatMessageBubbleItemNode, ChatMessageReplyInfoNode,
# ChatMessageAttachedContentNode) and, chosen by the user, the tag of a chat
# folder (getChatFolderTag in ChatListItem.swift). Blue becomes the palette's
# sage and cyan a teal without Telegram's blue; the other five stay
# Telegram's (the owner's decision, as in the Android client). Colours 7 and
# above are the server's (help.getPeerColors) and stay as they come.
#
# The app keeps the seven in tables of its own, by number:
# - letter avatars: a gradient each, the same in light and dark themes, as
#   (bottom, top), since AvatarNode draws the pair from the top with the
#   locations [1, 0]. avatarPlaceholderGradientColors, which AvatarNode, the
#   notifications, the widget and the chat picker of the widget's settings
#   (the SiriIntents extension) draw, and a copy of it for the reactions of a
#   live stream. Upstream's avatars of colours 7 to 13 take
#   the gradient of their number % 7, and of the others the one their hue
#   falls on (calculateAvatarColors), so a blue one among them is sage too.
#   That hue is the one of the light name colour, so a colour above 13 the
#   app has none for, whose name colour is the fallback (below), falls on
#   green: the hue of sage is green's;
# - names, bars and folder tags: one colour each. defaultSingleColors
#   (PeerNameColors.swift), which the app takes while the server lists no
#   colours (PeerNameColors.with), and the map TelegramCore takes for colours
#   0-6 that the server lists without values (ManagedPeerColorUpdates.swift);
#   colours the server lists with values are the server's. Neither table has
#   colours for dark themes, which show the light ones
#   (PeerNameColors.get(_:dark:)). Pluma's cyan and blue get dark colours of
#   their own: the dark name colour of the palette for blue, and for cyan the
#   teal Telegram's Android app shows at night (this app's one cyan, which
#   it shows in dark themes too, leans to blue). The fallback of
#   get and getChatFolderTag, for a colour the app has none for, is blue's
#   light colour in any theme; Telegram's blue reads on dark backgrounds, the
#   palette's light sage does not, so it takes blue's dark one in dark themes.
#   Callers that do not pass dark (the quote of a channel in the text input,
#   ChatTextInputPanelNode and AttachmentTextInputPanelNode) get the light
#   colours in any theme, as upstream.
# The places that take the blue slot as a plain blue take it from these
# tables: the name colour of an author the app has none for and of the theme
# previews (.blue, also the fallback of PeerNameColors.get), and the icons
# generateAvatarImage draws in AvatarBackgroundColor.blue: the "Contacts" and
# "Read" chats of a folder (ChatListFilterPresetController.swift), the
# contacts among the recipients of business messages, Saved Messages in the
# menu of a profile (PeerInfoScreen.swift; upstream's Saved Messages avatar
# is the same blue, Pluma's is the palette's sage, AVATAR_SAVED_MESSAGES).

# Telegram's seven colours, by number: the letter avatar's gradient as
# (bottom, top), and the name colour.
TELEGRAM_IDENTITY = (
    ((0xff516a, 0xff885e), 0xcc5049),  # 0 red
    ((0xffa85c, 0xffcd6a), 0xd67722),  # 1 orange
    ((0x665fff, 0x82b1ff), 0x955cdb),  # 2 violet
    ((0x54cb68, 0xa0de7e), 0x40a920),  # 3 green
    ((0x4acccd, 0x00fcfd), 0x309eba),  # 4 cyan
    ((0x2a9ef1, 0x72d5fd), 0x368ad1),  # 5 blue
    ((0xd669ed, 0xe0a2f3), 0xc7508b),  # 6 pink
)
# Pluma's, where they differ: number -> (name, the letter avatar's gradient as
# (bottom, top), the name colour, the name colour of dark themes or None for
# Telegram's).
IDENTITY_COLOURS = {
    4: ("teal", (0x2c9c98, 0x5bcbc4), 0x1f8a80, 0x53ccc6),
    5: ("sage", (0x5b7a5e, 0x7fa082), 0x4f6e52, 0x9dbb9f),
}

# The tables of the seven: (file, the line that opens the table, a row, the
# line that closes it, whether the last row has a comma). A row takes {bottom}
# and {top}, a letter avatar, or {id} and {colour}, a name colour.
_AVATAR_COPY = ("private let gradientColors: [NSArray] = [\n",
                "    [UIColor(rgb: {bottom}).cgColor, UIColor(rgb: {top}).cgColor]", "]\n", True)
IDENTITY_TABLES = (
    (AVATAR_COLORS, "public let avatarPlaceholderGradientColors: [[UIColor]] = [\n",
     "    [UIColor(rgb: {bottom}), UIColor(rgb: {top})]", "]\n", True),
    (LIVE_STREAM_AVATARS, *_AVATAR_COPY),
    (PEER_NAME_COLORS, "    public static var defaultSingleColors: [Int32: Colors] {\n        return [\n",
     "            {id}: Colors(main: UIColor(rgb: {colour}))", "        ]\n    }\n", False),
    (PEER_COLOR_UPDATES, "                    let staticMap: [UInt32] = [\n",
     "                        {colour}", "                    ]\n", False),
)

# The extensions have no PeerNameColors: for a colour above 13 the server does
# not list they take the hue of this copy of its fallback, blue.
AVATAR_FALLBACK = "        return UIColor(rgb: 0x{colour:06x})\n"
# Where the dark name colours go: the default colours of PeerNameColors, and
# the options TelegramCore makes of its map.
NAME_DARK_OLD = "            colors: defaultSingleColors,\n            darkColors: [:],\n"
STATIC_DARK_OLD = src(" " * 20, """
    let colorPack = MultiColorPack(colors: [staticMap[Int(colorId)]])
    let defaultColors = EngineAvailableColorOptions.ColorOption(palette: colorPack, background: colorPack, stories: nil)
    mappedOptions.append(Option(key: colorId, value: ColorOptionPack(light: defaultColors, dark: nil, isHidden: isHidden, requiredChannelMinBoostLevel: requiredChannelMinBoostLevel, requiredGroupMinBoostLevel: requiredGroupMinBoostLevel)))
""")
# The fallback of PeerNameColors.get and getChatFolderTag, the same line in
# both: blue, its light colour in any theme.
NAME_FALLBACK_OLD = "            return PeerNameColors.defaultSingleColors[5]!\n"
NAME_FALLBACK = ("            // pluma: dark themes take blue's dark colour (Pluma's sage has one).\n"
                 "            return dark ? (PeerNameColors.defaultValue.darkColors[5] ?? PeerNameColors.defaultSingleColors[5]!) "
                 ": PeerNameColors.defaultSingleColors[5]!\n")


def identity_colours():
    """The seven colours of the patched app, [(letter avatar, name colour)],
    and the name colours of dark themes, {number: colour}."""
    colours, dark = [], {}
    for i, (avatar, name) in enumerate(TELEGRAM_IDENTITY):
        if i in IDENTITY_COLOURS:
            _, avatar, light, dark_name = IDENTITY_COLOURS[i]
            colours.append((avatar, light))
            dark[i] = name if dark_name is None else dark_name
        else:
            colours.append((avatar, name))
    return colours, dark


def identity_table(table, colours, marks):
    """The text of one of IDENTITY_TABLES with these colours; marks names
    Pluma's in a comment after their rows."""
    _, head, row, tail, last_comma = table
    out = head
    for i, ((bottom, top), name) in enumerate(colours):
        line = row.format(id=i, bottom=f"0x{bottom:06x}", top=f"0x{top:06x}", colour=f"0x{name:06x}")
        if last_comma or i < len(colours) - 1:
            line += ","
        if i in marks:
            line += f" // pluma: {marks[i]}"
        out += line + "\n"
    return out + tail


def name_dark(dark):
    """The colours of PeerNameColors.defaultValue, with the dark name colours."""
    rows = ",\n".join(f"                {i}: Colors(main: UIColor(rgb: 0x{c:06x}))" for i, c in sorted(dark.items()))
    return ("            colors: defaultSingleColors,\n"
            "            // pluma: Pluma's cyan and blue have colours of their own in dark themes.\n"
            f"            darkColors: [\n{rows}\n            ],\n")


def static_dark(dark):
    """TelegramCore's options for the colours 0-6 the server lists without
    values, with the dark name colours."""
    entries = ", ".join(f"{i}: 0x{c:06x}" for i, c in sorted(dark.items()))
    return src(" " * 20, f"""
        let colorPack = MultiColorPack(colors: [staticMap[Int(colorId)]])
        let defaultColors = EngineAvailableColorOptions.ColorOption(palette: colorPack, background: colorPack, stories: nil)
        // pluma: Pluma's cyan and blue have colours of their own in dark themes,
        // as in PeerNameColors.defaultValue.
        let staticDarkMap: [Int32: UInt32] = [{entries}]
        let defaultDarkColors = staticDarkMap[colorId].map {{ darkColor -> EngineAvailableColorOptions.ColorOption in
            let darkColorPack = MultiColorPack(colors: [darkColor])
            return EngineAvailableColorOptions.ColorOption(palette: darkColorPack, background: darkColorPack, stories: nil)
        }}
        mappedOptions.append(Option(key: colorId, value: ColorOptionPack(light: defaultColors, dark: defaultDarkColors, isHidden: isHidden, requiredChannelMinBoostLevel: requiredChannelMinBoostLevel, requiredGroupMinBoostLevel: requiredGroupMinBoostLevel)))
    """)


def patch_identity(tree):
    """Sage for blue and teal for cyan in every table of the seven colours
    (each one must hold Telegram's seven, in order), and dark name colours of
    their own for both; the fallback of the name colours, blue, takes its dark
    one in dark themes."""
    colours, dark = identity_colours()
    marks = {i: c[0] for i, c in IDENTITY_COLOURS.items()}
    for table in IDENTITY_TABLES:
        tree.replace(table[0], identity_table(table, TELEGRAM_IDENTITY, {}), identity_table(table, colours, marks))
    tree.replace(AVATAR_COLORS, AVATAR_FALLBACK.format(colour=TELEGRAM_IDENTITY[5][1]), AVATAR_FALLBACK.format(colour=colours[5][1]))
    tree.replace(PEER_NAME_COLORS, NAME_DARK_OLD, name_dark(dark))
    tree.replace(PEER_NAME_COLORS, NAME_FALLBACK_OLD, NAME_FALLBACK, count=2)
    tree.replace(PEER_COLOR_UPDATES, STATIC_DARK_OLD, static_dark(dark))


def table_colours(tree, table):
    """The colours of one of IDENTITY_TABLES as the file has them, in order."""
    rel, head, _, tail, _ = table
    text = tree.read(rel)
    if text.count(head) != 1:
        raise PatchError(f"{rel}: {text.count(head)} tables {head.strip()!r}, expected 1")
    start = text.index(head) + len(head)
    end = text.find(tail, start)
    if end < 0:
        raise PatchError(f"{rel}: no {tail.strip()!r} after {head.strip()!r}")
    return [int(c, 16) for c in re.findall(r"\b0x([0-9A-Fa-f]{6})\b", text[start:end])]


def verify_identity(tree):
    colours, dark = identity_colours()
    for table in IDENTITY_TABLES:
        avatars = "{bottom}" in table[2]
        want = [c for avatar, name in colours for c in (avatar if avatars else (name,))]
        if table_colours(tree, table) != want:
            raise PatchError(f"{table[0]}: the seven {'letter avatars' if avatars else 'name colours'} are not Pluma's")
    if tree.read(AVATAR_COLORS).count(AVATAR_FALLBACK.format(colour=colours[5][1])) != 1:
        raise PatchError(f"{AVATAR_COLORS}: a colour the server does not list falls on Telegram's blue")
    names = tree.read(PEER_NAME_COLORS)
    if name_dark(dark) not in names:
        raise PatchError(f"{PEER_NAME_COLORS}: no dark name colours of Pluma's")
    if names.count(NAME_FALLBACK) != 2 or NAME_FALLBACK_OLD in names:
        raise PatchError(f"{PEER_NAME_COLORS}: the fallback name colour is the light one in dark themes")
    updates = tree.read(PEER_COLOR_UPDATES)
    if static_dark(dark) not in updates or "ColorOptionPack(light: defaultColors, dark: nil," in updates:
        raise PatchError(f"{PEER_COLOR_UPDATES}: no dark name colours of Pluma's")


# --- the verified badge --------------------------------------------------------
#
# Task 080: the badge of a verified account (user.verified, channel.verified)
# is Telegram's rosette with a check, in the palette's colours. The app draws
# it from two masks, "Chat List/PeerVerifiedIcon{Background,Foreground}" and
# "Peer Info/VerifiedIcon{Background,Foreground}" (EmojiStatusComponent,
# content .verified(fillColor:foregroundColor:sizeType:)), filled with colours
# the caller passes, so no image of the app is blue. Every place on a theme's
# background passes the theme's check colours, list.itemCheckColors: the chat
# list, the chat title, the profile, member, contact and call lists, search,
# reactions, the stories bar, messages of channels, the news feed, voice
# chats, link previews and mini apps. The two images that resources draw take the same colours
# (PresentationResourcesChatList.verifiedIcon, the call list) or the unread
# counter's (PresentationResourcesItemList.verifiedPeerIcon, the profile's
# name in item lists). The palette makes all of them sage with the text colour
# on the accent: #5B7A5E with white in Day Classic and Day, #9DBB9F with
# #131513 in Night (PALETTE_EDITS, NIGHT_SAGE_TEXT); Night Tinted keeps its
# own accent, as everything in it. The places over a photo or a video (an
# expanded profile photo, stories, a live stream) draw the badge white with a
# transparent check, as upstream; the mask that text attachments tint
# (EmojiTextAttachmentView) and the template of a full-screen mini app's
# controls ("Instant View/Verified", FullscreenControlsComponent) take the
# colour of their text.
# chatList.verifiedIconFillColor and verifiedIconForegroundColor, which the
# themes also set, are drawn nowhere.
#
# The patch changes no line for it beyond the palette; it checks that every
# place still takes these colours, so that an upstream update that draws the
# badge in a colour of its own fails here.

# (file, the calls with the theme's check colours, the other calls as their
# text): every .verified(fillColor: of the file.
VERIFIED_THEME_CALL = re.compile(
    r"\.verified\(fillColor: ([\w.]+)\.list\.itemCheckColors\.fillColor, "
    r"foregroundColor: \1\.list\.itemCheckColors\.foregroundColor, sizeType: \.\w+\)")
VERIFIED_OVER_MEDIA = ".verified(fillColor: navigationContentsAccentColor, foregroundColor: .clear, sizeType: .large)"
VERIFIED_BADGE_SITES = (
    ("submodules/ChatListUI/Sources/Node/ChatListItem.swift", 2, ()),
    ("submodules/Components/ReactionListContextMenuContent/Sources/ReactionListContextMenuContent.swift", 1, ()),
    ("submodules/ContactsPeerItem/Sources/ContactsPeerItem.swift", 1, ()),
    ("submodules/ItemListPeerItem/Sources/ItemListPeerItem.swift", 1, ()),
    ("submodules/JoinLinkPreviewUI/Sources/JoinLinkPreviewPeerContentNode.swift", 1, ()),
    ("submodules/TelegramCallsUI/Sources/VoiceChatParticipantItem.swift", 1, ()),
    ("submodules/TelegramUI/Components/Chat/ChatMessageBubbleItemNode/Sources/ChatMessageBubbleItemNode.swift", 1, ()),
    ("submodules/TelegramUI/Components/ChatTitleView/Sources/ChatTitleComponent.swift", 1, ()),
    ("submodules/TelegramUI/Components/ChatTitleView/Sources/ChatTitleView.swift", 2, ()),
    ("submodules/TelegramUI/Components/JoinSubjectScreen/Sources/JoinSubjectScreen.swift", 1, ()),
    ("submodules/TelegramUI/Components/News/NewsFeedComponents/Sources/NewsFeedPostComponent.swift", 2, ()),
    ("submodules/TelegramUI/Components/Stories/PeerListItemComponent/Sources/PeerListItemComponent.swift", 1, ()),
    ("submodules/TelegramUI/Components/Stories/StoryPeerListComponent/Sources/StoryPeerListItemComponent.swift", 1, ()),
    ("submodules/WebUI/Sources/WebAppLaunchConfirmationController.swift", 1, ()),
    ("submodules/WebUI/Sources/WebAppTitleView.swift", 1, ()),
    # The profile: the theme's colours under the photo, white over it.
    ("submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoHeaderNode.swift", 2,
     (VERIFIED_OVER_MEDIA, VERIFIED_OVER_MEDIA)),
    # The preview of the profile's colour: white on the colour, the theme's
    # check colour without one.
    ("submodules/TelegramUI/Components/Settings/PeerNameColorScreen/Sources/PeerNameColorProfilePreviewItem.swift", 0,
     (".verified(fillColor: statusColor, foregroundColor: .clear, sizeType: .large)",)),
    # A name with its badge, in the colours the caller gives (below).
    ("submodules/TelegramUI/Components/PeerNameTextComponent/Sources/PeerNameTextComponent.swift", 0,
     (".verified(fillColor: component.iconBackgroundColor, foregroundColor: component.iconForegroundColor, sizeType: .compact)",)),
)
# The colours of the profile preview and of PeerNameTextComponent's callers:
# (file, text, how many times).
VERIFIED_BADGE_COLOURS = (
    ("submodules/TelegramUI/Components/Settings/PeerNameColorScreen/Sources/PeerNameColorProfilePreviewItem.swift",
     "                    statusColor = item.theme.list.itemCheckColors.fillColor\n", 1),
    # The author of a story, on the story's dark header.
    ("submodules/TelegramUI/Components/Stories/StoryContainerScreen/Sources/StoryAuthorInfoComponent.swift",
     "                    iconBackgroundColor: component.theme.list.itemCheckColors.fillColor,\n", 1),
    # Over the video of a story or a live stream: white, as upstream.
    ("submodules/TelegramUI/Components/Stories/StoryContainerScreen/Sources/PinnedBarComponent.swift",
     "                    iconBackgroundColor: .white,\n", 1),
    ("submodules/TelegramUI/Components/Stories/LiveChat/StoryLiveChatMessageComponent/Sources/StoryLiveChatMessageComponent.swift",
     "                    iconBackgroundColor: .white,\n", 1),
)
# The images the resources draw: (file, the function, the colours it fills
# the two masks with).
VERIFIED_BADGE_IMAGES = (
    ("submodules/TelegramPresentationData/Sources/Resources/PresentationResourcesChatList.swift",
     "    public static func verifiedIcon(_ theme: PresentationTheme) -> UIImage? {\n",
     ("context.setFillColor(theme.list.itemCheckColors.fillColor.cgColor)",
      "context.setFillColor(theme.list.itemCheckColors.foregroundColor.cgColor)")),
    ("submodules/TelegramPresentationData/Sources/Resources/PresentationResourcesItemList.swift",
     "    public static func verifiedPeerIcon(_ theme: PresentationTheme) -> UIImage? {\n",
     ("context.setFillColor(theme.chatList.unreadBadgeActiveBackgroundColor.cgColor)",
      "context.setFillColor(theme.chatList.unreadBadgeActiveTextColor.cgColor)")),
)
# The colours themselves, in the patched themes: Day Classic and Day (the
# accent of a custom accent replaces the fill, the check stays white), Night
# and Night with an accent picked.
VERIFIED_BADGE_THEMES = (
    (DAY_THEME, "public let defaultDayAccentColor = UIColor(rgb: 0x5b7a5e) // pluma: sage\n"),
    (DAY_THEME, "        itemCheckColors: PresentationThemeFillStrokeForeground(\n"
                "            fillColor: defaultDayAccentColor,\n"
                "            strokeColor: UIColor(rgb: 0xc7c7cc),\n"
                "            foregroundColor: UIColor(rgb: 0xffffff)\n"),
    (DAY_THEME, "            itemCheckColors: list.itemCheckColors.withUpdated(fillColor: accentColor),\n"),
    (DAY_THEME, "        unreadBadgeActiveBackgroundColor: defaultDayAccentColor,\n"
                "        unreadBadgeActiveTextColor: UIColor(rgb: 0xffffff),\n"),
    (DARK_THEME, "        itemCheckColors: PresentationThemeFillStrokeForeground(\n"
                 "            fillColor: UIColor(rgb: 0x9dbb9f),\n"
                 "            strokeColor: UIColor(rgb: 0xffffff, alpha: 0.3),\n"
                 "            foregroundColor:  UIColor(rgb: 0x131513)\n"),
    (DARK_THEME, "        unreadBadgeActiveBackgroundColor: UIColor(rgb: 0x9dbb9f),\n"
                 "        unreadBadgeActiveTextColor: UIColor(rgb: 0x131513),\n"),
    (DARK_THEME, NIGHT_SAGE_TEXT),
    (DARK_THEME, "            itemCheckColors: list.itemCheckColors.withUpdated(fillColor: accentColor, foregroundColor: secondaryBadgeTextColor),\n"),
)
VERIFIED_BADGE_PATHS = tuple(sorted(
    {rel for rel, _, _ in VERIFIED_BADGE_SITES} | {rel for rel, _, _ in VERIFIED_BADGE_COLOURS}
    | {rel for rel, _, _ in VERIFIED_BADGE_IMAGES}))
# The check job fetches only the paths the patch reads (ci/fetch-upstream.sh sparse).
UPSTREAM_PATHS += tuple(rel for rel in VERIFIED_BADGE_PATHS if rel not in UPSTREAM_PATHS)


def verify_verified_badge(tree):
    for rel, theme_calls, others in VERIFIED_BADGE_SITES:
        text = tree.read(rel)
        found = len(VERIFIED_THEME_CALL.findall(text))
        if found != theme_calls:
            raise PatchError(f"{rel}: {found} verified badges in the theme's check colours, expected {theme_calls}")
        rest = VERIFIED_THEME_CALL.sub("", text)
        for other in set(others):
            if rest.count(other) != others.count(other):
                raise PatchError(f"{rel}: {rest.count(other)} verified badges {other!r}, expected {others.count(other)}")
            rest = rest.replace(other, "")
        if ".verified(fillColor:" in rest:
            raise PatchError(f"{rel}: a verified badge in colours other than the theme's")
    for rel, s, count in VERIFIED_BADGE_COLOURS:
        if tree.read(rel).count(s) != count:
            raise PatchError(f"{rel}: the verified badge is not in {s.strip()!r}")
    for rel, head, fills in VERIFIED_BADGE_IMAGES:
        text = tree.read(rel)
        if text.count(head) != 1:
            raise PatchError(f"{rel}: {text.count(head)} functions {head.strip()!r}, expected 1")
        start = text.index(head)
        end = text.find("\n    }\n", start)
        if end < 0:
            raise PatchError(f"{rel}: no end of {head.strip()!r}")
        body = text[start:end]
        if re.findall(r"context\.setFillColor\([^)]*\)", body) != list(fills):
            raise PatchError(f"{rel}: the verified badge of {head.strip()!r} is not in the theme's colours")
    for rel, s in VERIFIED_BADGE_THEMES:
        if tree.read(rel).count(s) != 1:
            raise PatchError(f"{rel}: the verified badge is not in the palette's colours ({s.strip()[:60]!r}...)")


# An entry of a .strings file, "key" = "value";, where the value may span
# lines: the key with what precedes the value, the value, the end.
STRINGS_ENTRY = re.compile(r'^("(?:[^"\\]|\\.)*"\s*=\s*")((?:[^"\\]|\\.)*)(";)', re.M)
# The name as a word, also right after an escaped line break (\nTelegram).
TELEGRAM_WORD = re.compile(r"(?:(?<![0-9A-Za-z_])|(?<=\\n))(Telegram|TELEGRAM)(?![0-9A-Za-z_])")
# The entries of the English strings that name Telegram, and how many times
# they do, in the pinned commit. Keys never change (the code refers to them),
# nor do URLs, user names or link targets: they are lower case or part of
# another word (telegram.org, t.me, TelegramTips, (telegram)).
STRINGS_RENAMED = (590, 643)
# The texts that keep the name: who trained the speech recognition the app
# runs on the device.
STRINGS_NAME_KEPT = ("SpeechToTextInfo.Models.Title", "SpeechToTextInfo.Models.Text")


def rename_strings(text, name):
    """The values of a .strings file with the word Telegram (TELEGRAM) as
    name; returns the text, the entries changed and the occurrences."""
    entries = occurrences = 0

    def entry(m):
        nonlocal entries, occurrences
        if m.group(1).split('"')[1] in STRINGS_NAME_KEPT:
            return m.group(0)
        value, n = TELEGRAM_WORD.subn(lambda w: name if w.group(1) == "Telegram" else name.upper(), m.group(2))
        if n:
            entries += 1
            occurrences += n
        return m.group(1) + value + m.group(3)

    return STRINGS_ENTRY.sub(entry, text), entries, occurrences


def patch_names(tree, c):
    """Pluma, not Telegram, in what the user reads: the built-in strings, the
    permission prompts, the name in other languages and a few texts of the
    code."""
    text, entries, occurrences = rename_strings(tree.read(STRINGS), c.app_name)
    if (entries, occurrences) != STRINGS_RENAMED:
        raise PatchError(f"{STRINGS}: Telegram in {entries} entries ({occurrences} times), expected "
                         f"{STRINGS_RENAMED[0]} ({STRINGS_RENAMED[1]} times); upstream changed the strings")
    tree.write(STRINGS, text)

    for lang, names in INFOPLIST_NAMES.items():
        rel = INFOPLIST_STRINGS.format(lang)
        for old, count in names.items():
            new = c.app_name + KOREAN_SUBJECT[1] if old == KOREAN_SUBJECT[0] else c.app_name
            tree.replace(rel, old, new, count=count)

    # The main Info.plist: the permission prompts in English (the
    # InfoPlist.strings of the language override them) and the theme files.
    tree.replace(APP_BUILD, "    <string>Telegram stores your contacts heavily encrypted",
                 f"    <string>{c.app_name} stores your contacts heavily encrypted")
    tree.replace(APP_BUILD, "When you send your location to your friends, Telegram needs access to show them a map.",
                 f"When you send your location to your friends, {c.app_name} needs access to show them a map.", count=3)
    tree.replace(APP_BUILD, "<string>Telegram iOS Color Theme File</string>",
                 f"<string>{c.app_name} iOS Color Theme File</string>")

    patch_code_names(tree, c)


def patch_code_names(tree, c):
    for rel, text, count in CODE_NAMES:
        tree.replace(rel, text.replace("{name}", "Telegram"), text.replace("{name}", c.app_name), count=count)


def patch_scheme(tree, c):
    """plm:// instead of tg://. The app registers its own scheme, not
    Telegram's: tg:// links from other apps open Telegram, if it is installed.
    The links the app makes use its scheme, and the QR code sign-in works
    between Pluma clients only. Links of Telegram's scheme inside the app
    (in messages, from bots) still open in the app, as they always did."""
    # The scheme of the app's own links (the build configuration) already
    # replaces telegram:// (patch()); tg:// is no longer registered beside it,
    # nor TON's ton:// and tc://, which open the wallet Pluma's server does not
    # offer (wallet_available) and are for the apps that have one.
    tree.replace(APP_BUILD, "                <string>tg</string>\n                <string>tonsite</string>\n"
                 "                <string>ton</string>\n                <string>tc</string>\n",
                 "                <string>tonsite</string>\n")
    for rel, text, count in SCHEME_LINKS:
        tree.replace(rel, text.replace("{scheme}", "tg"), text.replace("{scheme}", c.url_scheme), count=count)
    # The switch of a proxy's QR code names the scheme of the link it makes.
    tree.replace(STRINGS, SCHEME_TEXT.format(scheme="tg"), SCHEME_TEXT.format(scheme=c.url_scheme))
    tree.replace(URL_HANDLING, URL_HANDLING_TG, URL_HANDLING_OWN, count=4)


def patch_client_links(tree):
    """Pluma's site and web client, not Telegram's, behind the links of
    Settings > Devices and of its QR scanner, and named in the scanner's text."""
    for rel, text, old, new, count in CLIENT_LINKS:
        tree.replace(rel, text.replace("{url}", old), text.replace("{url}", new), count=count)
    for rel, old, new, count in CLIENT_TEXTS:
        tree.replace(rel, old, new, count=count)


def verify_client_links(tree):
    for rel in sorted({rel for rel, _, _, _, _ in CLIENT_LINKS}):
        left = CLIENT_SITES.search(tree.read(rel))
        if left:
            raise PatchError(f"{rel}: still opens {left.group(0)}")
    for rel, text, _, new, count in CLIENT_LINKS:
        if tree.read(rel).count(text.replace("{url}", new)) != count:
            raise PatchError(f"{rel}: does not open {new}")
    for rel, old, new, count in CLIENT_TEXTS:
        text = tree.read(rel)
        if old in text or text.count(new) != count:
            raise PatchError(f"{rel}: the scanner's text does not name Pluma's sites")


# The app's universal links (task 026): upstream gives the associated
# domains of t.me only to Telegram's own bundle ids and none to another.
# Pluma's app opens https://pluma.chat links itself; the App ID has the
# Associated Domains capability and the site serves
# /.well-known/apple-app-site-association.
ASSOCIATED_DOMAINS_OLD = 'associated_domains_fragment = "" if telegram_bundle_id not in official_bundle_ids else """\n'
ASSOCIATED_DOMAINS = (
    'associated_domains_fragment = """\n'
    "<key>com.apple.developer.associated-domains</key>\n"
    "<array>\n"
    "    <string>applinks:" + LINK_HOST + "</string>\n"
    "</array>\n"
    '""" if telegram_bundle_id not in official_bundle_ids else """\n'
)


def patch_links(tree):
    """pluma.chat for the links the app makes, and among the hosts whose
    links it opens itself."""
    tree.replace(APP_BUILD, ASSOCIATED_DOMAINS_OLD, ASSOCIATED_DOMAINS)
    for rel, old, new, count in LINK_HOSTS:
        tree.replace(rel, old, new, count=count)
    tree.replace(URL_HANDLING, URL_SUBDOMAIN_OLD, URL_SUBDOMAIN)
    for rel, old, new, count in PLUMA_SITE:
        tree.replace(rel, old, new, count=count)
    for rel, text, count in SHARE_LINKS:
        tree.replace(rel, text.replace("{host}", "t.me"), text.replace("{host}", LINK_HOST), count=count)
    for key, count in STRINGS_LINKS:
        tree.replace_in_line(STRINGS, f'"{key}" = "', (("t.me", LINK_HOST, count),))


def link_sources(tree):
    """The app's source files in the tree (all of them in a full checkout)."""
    for top in ("submodules", "Telegram"):
        for p in sorted((tree.root / top).rglob("*")):
            if p.suffix in (".swift", ".m", ".mm", ".h", ".cpp") and p.is_file() and not is_unit_test(p.relative_to(tree.root).as_posix()):
                yield p.relative_to(tree.root).as_posix()


def verify_links(tree):
    if tree.read(APP_BUILD).count("<string>applinks:" + LINK_HOST + "</string>") != 1:
        raise PatchError(f"{APP_BUILD}: the app has no universal links of {LINK_HOST}")
    for rel, _, new, count in LINK_HOSTS:
        if tree.read(rel).count(new) != count:
            raise PatchError(f"{rel}: does not take {LINK_HOST} for the app's own links")
    if tree.read(URL_HANDLING).count(URL_SUBDOMAIN) != 1:
        raise PatchError(f"{URL_HANDLING}: reads a subdomain of {LINK_HOST} as a username")
    for rel, _, new, count in PLUMA_SITE:
        if tree.read(rel).count(new) != count:
            raise PatchError(f"{rel}: takes the pages of the site {LINK_HOST} for the app's own links")
    if tree.read(URL_HANDLING).count(PLUMA_SITE_CHECK + "(") != 3:
        raise PatchError(f"{URL_HANDLING}: the check of the pages of {LINK_HOST} is not where the patch put it")
    for rel, text, count in SHARE_LINKS:
        if tree.read(rel).count(text.replace("{host}", LINK_HOST)) != count:
            raise PatchError(f"{rel}: does not make its links with {LINK_HOST}")
    kept = {}
    for rel, text, count in SHARE_KEEP:
        found = tree.read(rel).count(text)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of the t.me link {text.strip()!r}, expected {count}; "
                             "upstream changed it")
        kept[rel] = kept.get(rel, 0) + count * len(TME_LITERAL.findall(text.encode("utf-8")))
    for rel in link_sources(tree):
        found = len(TME_LITERAL.findall((tree.root / rel).read_bytes()))
        if found != kept.get(rel, 0):
            raise PatchError(f"{rel}: {found} t.me links, {kept.get(rel, 0)} of them kept (SHARE_KEEP); "
                             f"the links the app makes are {LINK_HOST}'s")
    for rel in link_sources(tree):
        data = (tree.root / rel).read_bytes()
        for literal, kept_table, what in ((TG_LITERAL, KEPT_TG_LINKS, "tg://"), (TELEGRAM_SITE, KEPT_TELEGRAM_SITES, "telegram.org"),
                                          (TELEGRAM_NAME_LITERAL, KEPT_TELEGRAM_NAMES, "Telegram")):
            found = len(literal.findall(data))
            if found != kept_table.get(rel, 0):
                raise PatchError(f"{rel}: {found} {what} literals, {kept_table.get(rel, 0)} of them kept; upstream changed them")
    strings = tree.read(STRINGS)
    for m in STRINGS_ENTRY.finditer(strings):
        if STRINGS_TME.search(m.group(2)) and m.group(1).split('"')[1] not in STRINGS_KEEP:
            raise PatchError(f"{STRINGS}: {m.group(0)[:80]!r} still shows a t.me link")
    sites = sum(1 for m in STRINGS_ENTRY.finditer(strings) if TELEGRAM_SITE.search(m.group(2).encode("utf-8")))
    if sites != STRINGS_TELEGRAM_SITES:
        raise PatchError(f"{STRINGS}: {sites} entries name Telegram's sites, expected {STRINGS_TELEGRAM_SITES}; upstream changed them")
    for key, count in STRINGS_LINKS:
        lines = [line for line in strings.split("\n") if line.startswith(f'"{key}" = "')]
        if len(lines) != 1 or lines[0].count(LINK_HOST) != count:
            raise PatchError(f"{STRINGS}: {key} does not show a {LINK_HOST} link")


def verify_scheme(tree, c):
    build = tree.read(APP_BUILD)
    schemes = re.findall(r"<key>CFBundleURLSchemes</key>\s*<array>(.*?)</array>", build, re.S)
    registered = [v for block in schemes for v in re.findall(r"<string>([^<]*)</string>", block)]
    if sorted(registered) != sorted([c.url_scheme, "tonsite"]):
        raise PatchError(f"{APP_BUILD}: the app registers the URL schemes {registered}")
    for rel in sorted({rel for rel, _, _ in SCHEME_LINKS}):
        text = tree.read(rel)
        if '"tg://' in text or 'appSpecificScheme: "tg"' in text:
            raise PatchError(f"{rel}: still makes tg:// links")
    if SCHEME_TEXT.format(scheme=c.url_scheme) not in tree.read(STRINGS):
        raise PatchError(f"{STRINGS}: the QR code of a proxy does not name {c.url_scheme}://")


def verify_names(tree, c):
    # The texts of the login code screens name the Telegram app, exactly as
    # patch_login_codes writes them; no other entry names Telegram.
    telegram_app = set(login_code_entries(c))
    for m in STRINGS_ENTRY.finditer(tree.read(STRINGS)):
        kept = m.group(1).split('"')[1] in STRINGS_NAME_KEPT or m.group(0) in telegram_app
        if TELEGRAM_WORD.search(m.group(2)) and not kept:
            raise PatchError(f"{STRINGS}: {m.group(0)[:80]!r} still names Telegram")
    for lang, names in INFOPLIST_NAMES.items():
        rel = INFOPLIST_STRINGS.format(lang)
        text = tree.read(rel)
        for old in names:
            if old in text:
                raise PatchError(f"{rel}: still names Telegram ({old})")
        if "CFBundleDisplayName" in text and f'"CFBundleDisplayName" = "{c.app_name}";' not in text:
            raise PatchError(f"{rel}: the name under the icon is not {c.app_name}")
    for value in re.findall(r"<string>([^<]*)</string>", tree.read(APP_BUILD)):
        if " " in value and TELEGRAM_WORD.search(value):
            raise PatchError(f"{APP_BUILD}: {value[:60]!r} still names Telegram")
    for rel, text, _ in CODE_NAMES:
        if text.replace("{name}", "Telegram") in tree.read(rel):
            raise PatchError(f"{rel}: still names Telegram")


def verify_brand(tree):
    for rel in sorted(set(BRAND_REPLACED) | set(BRAND_ADDED)):
        if tree.sha256(rel) != hashlib.sha256((BRAND / rel).read_bytes()).hexdigest():
            raise PatchError(f"{rel}: not Pluma's image of brand/ios")
    for rel in BRAND_REMOVED:
        if (tree.root / rel).exists():
            raise PatchError(f"{rel}: Telegram's image is still there")
    m = re.search(r"^alternate_icon_folders = \[(.*?)\]", tree.read(APP_BUILD), re.S | re.M)
    if not m or re.findall(r'"([^"]+)"', m.group(1)) != ["BlueIcon"]:
        raise PatchError(f"{APP_BUILD}: alternate icons other than Pluma's")
    if tree.read(APP_DELEGATE).count("PresentationAppIcon(") != 1:
        raise PatchError(f"{APP_DELEGATE}: the icon picker offers Telegram's icons")
    if tree.read(INTRO_CONTROLLER).count('[UIImage imageNamed:@"pluma_wordmark.png"]') != 1:
        raise PatchError(f"{INTRO_CONTROLLER}: the first page of the intro has no wordmark")
    if "TARGET_OS_SIMULATOR" in tree.read(INTRO_CONTROLLER):
        raise PatchError(f"{INTRO_CONTROLLER}: the intro's animations are off in the simulator")


IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
IPV6 = re.compile(r"(?<![0-9A-Za-z:])[0-9A-Fa-f]{1,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![0-9A-Za-z:])")
PEM_BLOCK = re.compile(r"-----BEGIN RSA PUBLIC KEY-----(.*?)-----END RSA PUBLIC KEY-----", re.S)


def telegram_addresses(text):
    found = []
    for m in IPV4.finditer(text):
        try:
            a = ipaddress.IPv4Address(m.group(0))
        except ValueError:
            continue
        if any(a in net for net in TELEGRAM_NETWORKS):
            found.append(str(a))
    for m in IPV6.finditer(text):
        try:
            a = ipaddress.IPv6Address(m.group(0))
        except ValueError:
            continue
        if any(a in net for net in TELEGRAM_NETWORKS):
            found.append(str(a))
    return found


def embedded_keys(text):
    """The RSA keys in a source file: every PEM block whose body is base64
    once the string literal syntax (quotes, \\n, line breaks) is gone."""
    keys = []
    for m in PEM_BLOCK.finditer(text):
        body = re.sub(r'\\n|["\s]', "", m.group(1))
        if len(body) < 300 or not re.fullmatch(r"[A-Za-z0-9+/]+=*", body):
            continue  # code around the markers, not a key (MTRsa.m)
        try:
            keys.append(parse_pkcs1_der(base64.b64decode(body, validate=True)))
        except (ValueError, IndexError, PatchError):
            raise PatchError(f"an RSA key that does not parse: {body[:40]}...")
    return keys


def verify(tree, c):
    """Checks the result independently of how the edits were made."""
    keys = 0
    for rel in tree.network_sources():
        text = tree.read(rel)
        addresses = telegram_addresses(text)
        if addresses:
            raise PatchError(f"{rel}: Telegram's address {addresses[0]} is still there")
        for line in TELEGRAM_KEY_LINES:
            if line in text:
                raise PatchError(f"{rel}: Telegram's key {line[:24]}... is still there")
        try:
            found = embedded_keys(text)
        except PatchError as e:
            raise PatchError(f"{rel}: {e}")
        for n, e in found:
            if (n, e) != (c.n, c.e):
                raise PatchError(f"{rel}: an RSA key other than the server's ({key_fingerprint(n, e):#018x})")
        keys += len(found)
    if keys != 3:
        raise PatchError(f"the network code holds {keys} RSA keys, expected 3 (production, test, backup records)")

    net = tree.read(NETWORK)
    addresses = ", ".join(f'"{a}"' for a in (c.ipv4, c.ipv6) if a)
    if (net.count("setSeedAddressSetForDatacenterWithId(") != 1 or net.count("seedAddressList = ") != 0
            or f"                1: [{addresses}]\n            ]\n" not in net
            or net.count(f"MTDatacenterAddress(ip: $0, port: {c.port}, ") != 1):
        raise PatchError(f"{NETWORK}: the seed addresses are not the server's alone")
    if "fetchBackupIps(" in net or "setDiscoverBackupAddressListSignal(" in net:
        raise PatchError(f"{NETWORK}: still asks for backup addresses")
    for rel in tree.network_sources():
        if rel.endswith(".swift") and "fetchBackupIps(" in tree.read(rel):
            raise PatchError(f"{rel}: still asks for backup addresses")
    account = tree.read(ACCOUNT)
    if "let initialDatacenterId: Int = 1\n" not in account or "initialDatacenterId: Int = 2" in account:
        raise PatchError(f"{ACCOUNT}: a fresh install does not start on datacenter 1")
    if "[MTSignal complete];\n}\n\n@end\n" not in tree.read(BACKUP):
        raise PatchError(f"{BACKUP}: backup addresses are not off")

    verify_brand(tree)
    verify_intro_mark(tree)
    verify_names(tree, c)
    verify_scheme(tree, c)
    verify_login_codes(tree, c)
    verify_client_links(tree)
    verify_links(tree)
    verify_palette(tree)
    verify_identity(tree)
    verify_verified_badge(tree)
    verify_support(tree)
    verify_birthdays(tree)
    verify_read_date(tree)
    verify_saved_tags(tree)
    verify_premium_stickers(tree)
    verify_premium_for_everyone(tree)
    verify_business(tree)
    verify_transcribe_view_once(tree)
    verify_speech_default(tree)
    verify_speech_language(tree)
    verify_no_ai_editor(tree)
    verify_translate_emojify(tree)
    verify_app_update(tree)
    verify_video_quality(tree)
    verify_store(tree, c)
    verify_account_cleanup(tree)
    verify_call_parameters(tree)
    verify_service_account(tree)
    verify_group_calls(tree)
    verify_call_colors(tree)
    verify_app_colors(tree)
    verify_upstream_texts(tree)
    verify_premium_colors(tree)
    verify_cdn_downloads(tree, c)
    verify_edges(tree, c)
    verify_paths(tree, c)
    verify_mention_all(tree)
    verify_upload_restart(tree)
    verify_round_video_length(tree)
    verify_music(tree)
    verify_music_core(tree)
    verify_music_app(tree, c)

    build = tree.read(APP_BUILD)
    if "<string>Telegram</string>" in build or "<string>telegram</string>" in build:
        raise PatchError(f"{APP_BUILD}: Telegram's name or URL scheme is still there")
    conf = json.loads(tree.read(CONFIGURATION))
    if (conf["bundle_id"], conf["api_id"], conf["team_id"]) != (c.bundle_id, str(c.api_id), c.team_id):
        raise PatchError(f"{CONFIGURATION}: not the Pluma app")



# --- Premium for everyone -----------------------------------------------------
# Task 071 (ADR 0041): every user has Premium and every boost-gated feature is
# open, so the server sends the Premium flag for everybody. Only what the flag
# would make wrong is edited: the star by every name, the purchase rows that
# show for anyone with Premium, and what the server does not serve.
PREMIUM_FOR_EVERYONE_EDITS = (
    ("submodules/TelegramUI/Sources/Chat/ChatControllerOpenMessageContextMenu.swift",
     "                        if allReactionsAreAvailable {\n                            let premiumConfiguration = PremiumConfiguration.with(appConfiguration: context.currentAppConfiguration.with { $0 })\n",
     "                        if allReactionsAreAvailable { // pluma: custom emoji for everybody (ADR 0041)\n",
     1),
    ("submodules/TelegramUI/Sources/Chat/ChatControllerOpenMessageContextMenu.swift",
     "                                    areCustomEmojiEnabled: !premiumConfiguration.isPremiumDisabled,\n",
     "                                    areCustomEmojiEnabled: true, // pluma: everybody has Premium\n",
     1),
    ("submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoSettingsItems.swift",
     "    if !isPremiumDisabled || context.isPremium {\n        items[.payment]!.append(PeerInfoScreenDisclosureItem(id: 100,",
     "    if !isPremiumDisabled { // pluma: the row is the purchase; everybody has Premium\n        items[.payment]!.append(PeerInfoScreenDisclosureItem(id: 100,", 1),
    ("submodules/TelegramUI/Components/EntityKeyboard/Sources/EmojiPagerContentSignals.swift",
     "        let isPremiumDisabled = premiumConfiguration.isPremiumDisabled\n",
     "        // pluma: custom emoji and premium stickers stay in the keyboard: everybody has Premium.\n        _ = premiumConfiguration\n        let isPremiumDisabled = false\n", 3),
    # Boosts do not exist here: nothing waits for a level of a channel, no
    # screen, prompt or link offers one.
    ("submodules/TelegramUI/Components/PeerAllowedReactionsScreen/Sources/PeerAllowedReactionsScreen.swift",
     "            if let boostStatus = self.boostStatus, !customReactions.isEmpty, customReactions.count > boostStatus.level {\n",
     "            if let boostStatus = self.boostStatus, false && !customReactions.isEmpty && customReactions.count > boostStatus.level { // pluma: custom reactions need no boost level\n", 1),
    ("submodules/TelegramUI/Components/PeerAllowedReactionsScreen/Sources/PeerAllowedReactionsScreen.swift",
     "                                        if nextCustomReactionCount > boostStatus.level {\n",
     "                                        if false && nextCustomReactionCount > boostStatus.level { // pluma: custom reactions need no boost level\n", 1),
    ("submodules/TelegramUI/Components/PeerAllowedReactionsScreen/Sources/PeerAllowedReactionsScreen.swift",
     "            if let boostStatus = self.boostStatus, customReactionCount > boostStatus.level {\n",
     "            if let boostStatus = self.boostStatus, false && customReactionCount > boostStatus.level { // pluma: custom reactions need no boost level\n", 1),
    ("submodules/PremiumUI/Sources/PremiumBoostLevelsScreen.swift",
     "func requiredBoostSubjectLevel(subject: BoostSubject, group: Bool, context: AccountContext, configuration: PremiumConfiguration) -> Int32 {\n    switch subject {\n",
     "func requiredBoostSubjectLevel(subject: BoostSubject, group: Bool, context: AccountContext, configuration: PremiumConfiguration) -> Int32 {\n    // pluma: nothing needs a boost level, colours included: some have none in the\n    // server's list and fall back to 1 below (ADR 0041).\n    if true || group {\n        return 0\n    }\n    switch subject {\n", 1),
    ("submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoScreenPerformButtonAction.swift",
     "                        let boostTitle: String\n                        switch channel.info {\n                        case .group:\n                            boostTitle = presentationData.strings.PeerInfo_Group_Boost\n                        case .broadcast:\n                            boostTitle = presentationData.strings.PeerInfo_Channel_Boost\n                        }\n                        items.append(.action(ContextMenuActionItem(text: boostTitle, badge: nil, icon: { theme in\n                            generateTintedImage(image: UIImage(bundleImageName: \"Chat/Context Menu/Boost\"), color: theme.contextMenu.primaryColor)\n                        }, action: { [weak self] _, f in\n                            f(.dismissWithoutContent)\n                            \n                            self?.openBoost()\n                        })))\n",
     "                        // pluma: boosts do not exist here (ADR 0041), no item to boost.\n", 1),
    ("submodules/UrlHandling/Sources/UrlHandling.swift",
     "                            case .boost:\n                                return .single(.progress) \n                                |> then(\n                                    combineLatest(\n                                        context.engine.peers.getChannelBoostStatus(peerId: peer.id),\n                                        context.engine.peers.getMyBoostStatus()\n                                    )\n                                    |> map { boostStatus, myBoostStatus -> ResolveInternalUrlResult in\n                                        return .result(.boost(peerId: peer.id, status: boostStatus, myBoostStatus: myBoostStatus))\n                                    }\n                                )\n",
     "                            case .boost:\n                                // pluma: a boost link opens the channel.\n                                return .single(.result(.peer(peer._asPeer(), .chat(textInputState: nil, subject: nil, peekData: nil))))\n", 1),
    ("submodules/UrlHandling/Sources/UrlHandling.swift",
     "                    if case .boost = parameter {\n                        return .single(.result(.boost(peerId: nil, status: nil, myBoostStatus: nil)))\n                    } else {\n                        return .single(.result(.peer(nil, .info(nil))))\n                    }\n",
     "                    // pluma: a boost link of an unknown channel is a link to nothing, like any other.\n                    return .single(.result(.peer(nil, .info(nil))))\n", 1),
    ("submodules/PeerInfoUI/Sources/ChannelPermissionsController.swift",
     "        if !canSendText || !canSendMedia || slowModeTimeout > 0 {\n            let unrestrictBoosters = state.modifiedUnrestrictBoosters ?? (cachedData.boostsToUnrestrict ?? 0)\n",
     "        if false && (!canSendText || !canSendMedia || slowModeTimeout > 0) { // pluma: boosts do not exist here (ADR 0041)\n            let unrestrictBoosters = state.modifiedUnrestrictBoosters ?? (cachedData.boostsToUnrestrict ?? 0)\n", 1),
    # The tab of collectibles: the server has none, and when empty it offers the gift shop.
    ("submodules/TelegramUI/Components/QrStudioScreen/Sources/QrStudioLook.swift",
     "        return [.color, .emoji, .gift]\n",
     "        return [.color, .emoji] // pluma: no gifts to buy or show (ADR 0041)\n", 1),
    ("submodules/TelegramUI/Components/Settings/PeerNameColorScreen/Sources/ChannelAppearanceScreen.swift",
     "            let boostSectionFrame = CGRect(origin: CGPoint(x: sideInset, y: contentHeight), size: boostSectionSize)\n            if let boostSectionView = self.boostSection.view {\n                if boostSectionView.superview == nil {\n                    self.scrollView.addSubview(boostSectionView)\n                }\n                transition.setFrame(view: boostSectionView, frame: boostSectionFrame)\n            }\n            contentHeight += boostSectionSize.height\n            contentHeight += sectionSpacing - 8.0\n",
     "            // pluma: boosts do not exist here (ADR 0041), the section is never added.\n            let _ = boostSectionSize\n", 1),
)
# The check job fetches only the paths the patch reads (ci/fetch-upstream.sh sparse).
UPSTREAM_PATHS += tuple(sorted({edit[0] for edit in PREMIUM_FOR_EVERYONE_EDITS} - set(UPSTREAM_PATHS)))


def premium_for_everyone(tree):
    for rel, old, new, count in PREMIUM_FOR_EVERYONE_EDITS:
        tree.replace(rel, old, new, count=count)


def verify_premium_for_everyone(tree):
    for rel, old, new, count in PREMIUM_FOR_EVERYONE_EDITS:
        text = tree.read(rel)
        if text.count(new) != count or old in text.replace(new, ""):
            raise PatchError(f"{rel}: the edit of task 071 is not there")


# --- Telegram Business --------------------------------------------------------
# Task 105 (ADR 0067): the server serves Telegram Business to everybody with
# Premium (everybody, ADR 0041), so the Business row of the settings is
# upstream's again (it shows with Premium; task 071 had hidden it). With
# Premium, PremiumIntroScreen in its business mode opens the editors. Its
# "Do Not Hide Ads" section is never added: Pluma has no ads and does not
# serve account.toggleSponsoredMessages. The settings search loses the entry
# that led to that switch; its "business" entry stays.
PREMIUM_INTRO = "submodules/PremiumUI/Sources/PremiumIntroScreen.swift"
BUSINESS_EDITS = (
    (PREMIUM_INTRO,
     "                        layoutMoreBusinessPerks()\n                        layoutAdsSettings()\n",
     "                        layoutMoreBusinessPerks()\n"
     "                        // pluma: no ads to hide (ADR 0067), the section is never added.\n"
     "                        let _ = layoutAdsSettings\n"),
    (SETTINGS_SEARCH,
     "    items.append(\n"
     "        SettingsSearchableItem(\n"
     "            id: \"business/do-not-hide-ads\",\n"
     "            title: strings.Business_DontHideAds,\n"
     "            alternate: [],\n"
     "            icon: .business,\n"
     "            breadcrumbs: [strings.Settings_Business],\n"
     "            present: { context, _, present in\n"
     "                present(.push, PremiumIntroScreen(context: context, mode: .business, source: .settings, modal: false, focusOnItemTag: .doNotHideAds))\n"
     "            }\n"
     "        )\n"
     "    )\n",
     "    // pluma: no ads to hide (ADR 0067), no entry for the switch.\n"),
)
# Upstream's Business row and search entry, which must stay; a build that
# hides them again, or an upstream that moved them, stops here.
BUSINESS_KEPT = (
    (SETTINGS_ITEMS,
     "    if !isPremiumDisabled || context.isPremium {\n"
     "        items[.payment]!.append(PeerInfoScreenDisclosureItem(id: 104, label: .text(\"\"), additionalBadgeLabel: nil, "
     "text: presentationData.strings.Settings_Business, icon: PresentationResourcesSettings.business, action: {\n"),
    (SETTINGS_SEARCH,
     "            id: \"business\",\n            title: strings.Settings_Business,\n"),
)
UPSTREAM_PATHS += tuple(sorted({rel for rel, _, _ in BUSINESS_EDITS} - set(UPSTREAM_PATHS)))


def patch_business(tree):
    for rel, old, new in BUSINESS_EDITS:
        tree.replace(rel, old, new)


def verify_business(tree):
    for rel, old, new in BUSINESS_EDITS:
        text = tree.read(rel)
        if text.count(new) != 1 or old in text:
            raise PatchError(f"{rel}: the Business edit of task 105 is not there")
    for rel, kept in BUSINESS_KEPT:
        if tree.read(rel).count(kept) != 1:
            raise PatchError(f"{rel}: the Business row is not upstream's; read it")
    # Nothing else lays out or leads to the switch.
    text = tree.read(PREMIUM_INTRO)
    if text.count("layoutAdsSettings()") != 0 or text.count("doNotHideAdsTag") != 3:
        raise PatchError(f"{PREMIUM_INTRO}: the ads switch is shown elsewhere; read it")
    if ".doNotHideAds" in tree.read(SETTINGS_SEARCH):
        raise PatchError(f"{SETTINGS_SEARCH}: the search still leads to the ads switch")


# --- Transcription of voice and round messages ---------------------------------
# The server transcribes for everybody (messages.transcribeAudio; everybody has
# Premium, ADR 0041), so the button shows as for a Premium user of Telegram.
# From 13.5 the device transcribes too, with the models the server lists
# (messages.getTranscriptionModels). Telegram starts with the server for
# Premium users and with the device for the others; Pluma starts with the
# device for everybody, and the server stays a choice (Settings > Data and
# Storage > Transcription). Without models, or on a device that cannot run
# them, the server transcribes as before (LocalMessageTranscriptionGate).
# The server refuses a view-once message, and upstream never offers the button
# on one: these are its gates, in the layout of a voice message and of a round
# one. Each gate is the first condition on displayTranscribe, and every place
# that sets it is inside the gate. An update that drops, moves or bypasses them
# stops the patch until it is read.
TRANSCRIBE_FILE_NODE = "submodules/TelegramUI/Components/Chat/ChatMessageInteractiveFileNode/Sources/ChatMessageInteractiveFileNode.swift"
TRANSCRIBE_VIDEO_NODE = "submodules/TelegramUI/Components/Chat/ChatMessageInteractiveInstantVideoNode/Sources/ChatMessageInteractiveInstantVideoNode.swift"
TRANSCRIBE_VIEW_ONCE_GATES = (
    (TRANSCRIBE_FILE_NODE,
     "                let isViewOnceMessage = isVoice && arguments.message.minAutoremoveOrClearTimeout == viewOnceTimeout\n", 1),
    (TRANSCRIBE_FILE_NODE,
     "                var displayTranscribe = false\n"
     "                if Namespaces.Message.allNonRegular.contains(arguments.message.id.namespace) {\n"
     "                    displayTranscribe = false\n"
     "                } else if !isViewOnceMessage && !arguments.presentationData.isPreview {\n", 1),
    (TRANSCRIBE_VIDEO_NODE,
     "            let isViewOnceMessage = item.message.minAutoremoveOrClearTimeout == viewOnceTimeout\n", 1),
    (TRANSCRIBE_VIDEO_NODE,
     "                    var displayTranscribe = false\n"
     "                    if statusDisplayType == .free && !isViewOnceMessage && !item.presentationData.isPreview {\n", 1),
)
# The places that show the button, all inside the gates above.
TRANSCRIBE_BUTTON_SETTERS = (
    (TRANSCRIBE_FILE_NODE, "displayTranscribe = true\n", 5),
    (TRANSCRIBE_VIDEO_NODE, "displayTranscribe = true\n", 4),
)
UPSTREAM_PATHS += tuple(sorted({TRANSCRIBE_FILE_NODE, TRANSCRIBE_VIDEO_NODE} - set(UPSTREAM_PATHS)))


SPEECH_SETTINGS = "submodules/TelegramUIPreferences/Sources/SpeechRecognitionSettings.swift"
SPEECH_DEFAULT_OLD = "            return self.localTranscriptionPremium ?? false\n"
SPEECH_DEFAULT = ("            // pluma: on the device until the user chooses the server, as without Premium.\n"
                  "            return self.localTranscriptionPremium ?? true\n")
UPSTREAM_PATHS += (SPEECH_SETTINGS,)


def patch_speech_default(tree):
    tree.replace(SPEECH_SETTINGS, SPEECH_DEFAULT_OLD, SPEECH_DEFAULT)


def verify_speech_default(tree):
    text = tree.read(SPEECH_SETTINGS)
    if text.count(SPEECH_DEFAULT) != 1 or "localTranscriptionPremium ?? false" in text:
        raise PatchError(f"{SPEECH_SETTINGS}: voice messages are not transcribed on the device by default")


# --- The language of a recorded message (task 127, ADR 0077) -------------------
# Upstream chooses the language of a voice message or a round video by tinylid
# alone: 60 % after half a second of speech downloads any language's model, and
# without a verdict the first model on the device is used; one mistake and
# Russian messages are written in Arabic. Here the app knows the person's
# languages, Russian first: without a verdict the message is read in Russian;
# another language needs a verdict as sure as a live dictation's for the speech
# heard (SpeechVerdict.bar), never under 60 %; else the person's languages are
# compared. The Russian model, tinylid and the VAD are downloaded ahead by the
# rule of the updates: on Wi-Fi with auto-download on.
DICTATION_ENGINE = "submodules/TelegramUI/Components/Chat/ChatInputDictationEngine/Sources/"
DICTATION_UI = "submodules/TelegramUI/Components/Chat/ChatInputDictation/Sources/"
SPEECH_LANGUAGE_EDITS = (
    (DICTATION_ENGINE + "MessageTranscriber.swift",
     "        guard verdict.probability >= sureBar else {\n",
     "        // pluma: a language that isn't the person's needs a surer verdict; else theirs are compared.\n"
     "        if !routing.candidates.isEmpty {\n"
     "            let isOther = SpeechVerdict.catchAll.contains(verdict.language)\n"
     "            let isForeign = !isOther && !routing.candidates.contains(verdict.language)\n"
     "            let bar = isForeign ? max(sureBar, SpeechVerdict.bar(speechSeconds: speechSeconds) ?? .infinity) : sureBar\n"
     "            if verdict.probability < bar {\n"
     "                let route = routing.routeAmong(scores.filter { routing.candidates.contains($0.key) }, current: nil) ?? routing.startingRoute()\n"
     "                return Route(route: route, server: route == nil ? .noModel : nil)\n"
     "            }\n"
     "        }\n"
     "        guard verdict.probability >= sureBar else {\n"),
    (DICTATION_ENGINE + "MessageTranscriber.swift",
     "    public static func routing(packs: [TinyASRPack], downloaded: Set<TinyASRPack>, qualities: [TinyASRPack: [String: Int]] = [:], fileLanguages: [TinyASRPack: [String]] = [:]) -> SpeechRouting {\n"
     "        return SpeechRouting(packs: packs, downloaded: downloaded, candidates: [], systemLanguages: [],",
     "    /// pluma: `candidates` are the person's languages, the first one for a message without a verdict; none: as upstream.\n"
     "    public static func routing(packs: [TinyASRPack], downloaded: Set<TinyASRPack>, candidates: [String] = [], qualities: [TinyASRPack: [String: Int]] = [:], fileLanguages: [TinyASRPack: [String]] = [:]) -> SpeechRouting {\n"
     "        return SpeechRouting(packs: packs, downloaded: downloaded, candidates: candidates, systemLanguages: [],"),
    (DICTATION_UI + "ChatInputDictationMessageTranscriber.swift",
     "downloaded: Set(packRecords.filter { library.localURL(for: $0) != nil }.compactMap(\\.pack)), qualities:",
     "downloaded: Set(packRecords.filter { library.localURL(for: $0) != nil }.compactMap(\\.pack)), candidates: ChatInputDictationModels.personLanguages(context: context), qualities:"),
    (DICTATION_UI + "ChatInputDictationMessageTranscriber.swift",
     "public extension ChatInputDictationModels {\n",
     "public extension ChatInputDictationModels {\n"
     "    /// pluma: the languages a recorded message is likely in: Russian, then the app's, the system's, the keyboards' and\n"
     "    /// the ones checked in Speech to Text. Main queue.\n"
     "    internal static func personLanguages(context: AccountContext) -> [String] {\n"
     "        var identifiers = [SpeechModelLibrary.homeLanguage, context.sharedContext.currentPresentationData.with { $0 }.strings.baseLanguageCode]\n"
     "        identifiers += Locale.preferredLanguages\n"
     "        identifiers += UITextInputMode.activeInputModes.compactMap { $0.primaryLanguage }\n"
     "        identifiers += ChatInputDictationModels.speechSettings.enabledLanguages\n"
     "        var seen = Set<String>()\n"
     "        return identifiers.map { DictationLanguageLabel.label(forIdentifier: $0) }.filter { !$0.isEmpty && seen.insert($0).inserted }\n"
     "    }\n"
     "\n"),
    (DICTATION_UI + "ChatInputDictationMessageTranscriber.swift",
     "import AccountContext\n",
     "import AccountContext\n"
     "import TelegramPresentationData\n"),
    (DICTATION_ENGINE + "SpeechModelLibrary.swift",
     "    private let maxFailedUpdates = 2\n",
     "    private let maxFailedUpdates = 2\n"
     "    /// pluma: the language of Pluma's people: first among a recorded message's, its model downloaded ahead.\n"
     "    public static let homeLanguage = \"ru\"\n"
     "    /// pluma: files the person paused: not downloaded ahead this launch, unless one is needed.\n"
     "    private var pausedAhead: Set<Int64> = []\n"),
    (DICTATION_ENGINE + "SpeechModelLibrary.swift",
     "        var fileLanguages: [String: [String]]?\n"
     "    }\n",
     "        var fileLanguages: [String: [String]]?\n"
     "        /// pluma: the person deleted the models: none is downloaded ahead until one is needed.\n"
     "        var aheadDeclined: Bool?\n"
     "    }\n"),
    (DICTATION_ENGINE + "SpeechModelLibrary.swift",
     "            self.manifest = Manifest()\n"
     "            self.badCopies = [:]\n",
     "            self.manifest = Manifest()\n"
     "            self.manifest.aheadDeclined = true // pluma\n"
     "            self.pausedAhead = []\n"
     "            self.badCopies = [:]\n"),
    (DICTATION_ENGINE + "SpeechModelLibrary.swift",
     "            let liveness = SpeechModelRequestLiveness()\n",
     "            // pluma: models are wanted again.\n"
     "            if !awaited.isEmpty {\n"
     "                self.pausedAhead.subtract(awaited.map(\\.documentId))\n"
     "                if self.manifest.aheadDeclined == true {\n"
     "                    self.manifest.aheadDeclined = nil\n"
     "                    self.saveManifest()\n"
     "                }\n"
     "            }\n"
     "            let liveness = SpeechModelRequestLiveness()\n"),
    (DICTATION_ENGINE + "SpeechModelLibrary.swift",
     "                    self.log?(\"models: \\(download.record.fileName) paused\")\n",
     "                    self.log?(\"models: \\(download.record.fileName) paused\")\n"
     "                    self.pausedAhead.insert(download.record.documentId) // pluma\n"),
    (DICTATION_ENGINE + "SpeechModelLibrary.swift",
     "                    continue\n"
     "                }\n"
     "                self.startDownload(record, keep: true)\n"
     "            }\n",
     "                    continue\n"
     "                }\n"
     "                self.startDownload(record, keep: true)\n"
     "            }\n"
     "            // pluma: Russian with the VAD, and tinylid, before anyone asks for them.\n"
     "            guard allowed, DictationDeviceCapability.supportsTinyASR, self.manifest.aheadDeclined != true else {\n"
     "                return\n"
     "            }\n"
     "            let ahead = [catalog.languageIdentifier, catalog.voiceActivity, catalog.pack(for: SpeechModelLibrary.homeLanguage)].compactMap { $0 }\n"
     "            for record in ahead where self.ownFile(record) == nil && self.servingFile(record) == nil && !self.pausedAhead.contains(record.documentId) && (self.failedUpdates[record.documentId] ?? 0) < self.maxFailedUpdates {\n"
     "                self.startDownload(record, keep: true)\n"
     "            }\n"),
)
UPSTREAM_PATHS += tuple(sorted({rel for rel, _, _ in SPEECH_LANGUAGE_EDITS} - set(UPSTREAM_PATHS)))


def patch_speech_language(tree):
    for rel, old, new in SPEECH_LANGUAGE_EDITS:
        tree.replace(rel, old, new)


def verify_speech_language(tree):
    for rel, _, new in SPEECH_LANGUAGE_EDITS:
        if tree.read(rel).count(new) != 1:
            line = next((x for x in new.splitlines() if "pluma" in x), new.splitlines()[0])
            raise PatchError(f"{rel}: the language of recorded messages, {line.strip()!r}, is not there")


def verify_transcribe_view_once(tree):
    for rel, s, count in TRANSCRIBE_VIEW_ONCE_GATES + TRANSCRIBE_BUTTON_SETTERS:
        tree.expect(rel, s, count=count)


# --- No AI message editor (task 079) ------------------------------------------
# The AI editor rewrites, proofreads, restyles and translates a typed message
# (TextProcessingScreen in its edit and generate modes, through
# messages.composeMessageWithAI, messages.composeRichMessageWithAI and the
# aicompose.* tones); Pluma runs no language model to answer them (the
# owner's decision, 2026-11-11). Upstream offers it from the AI button of the
# chat's text field (ChatTextInputPanelNode), of the attachment caption
# (AttachmentPanel), of the legacy media caption (LegacyMessageInputPanel) and
# of the rich text editor (RichTextAttachmentScreen). The chat field keeps
# isAIEnabled, which also enables its expand button; only the AI button never
# shows. The two caption panels never enable it. The rich editor leaves its
# button out, as it does in secret chats. Release 13.5 also offers the model
# from the menu of the send button and after a dictation (Enhance), and can
# rewrite every message of a chat: the panel's offersAIEditor, false, stands
# before each. The translate mode of the same screen (messages, bios, gallery,
# Instant View) is left to message translation (task 101, below), which the
# server turns off until it has a provider.
CHAT_INPUT_PANEL = "submodules/TelegramUI/Components/Chat/ChatTextInputPanelNode/Sources/"
SEND_MENU = "submodules/TelegramUI/Sources/Chat/ChatMessageDisplaySendMessageOptions.swift"
NO_AI_EDITOR_EDITS = (
    (CHAT_INPUT_PANEL + "ChatTextInputPanelNode.swift",
     "    public var isAIEnabled: Bool = false\n",
     "    public var isAIEnabled: Bool = false\n"
     "    /// pluma: no AI editor, Pluma runs no language model (task 079); isAIEnabled keeps the expand button.\n"
     "    public var offersAIEditor: Bool {\n"
     "        return false\n"
     "    }\n", 1),
    (CHAT_INPUT_PANEL + "ChatTextInputPanelNode.swift",
     "        if self.isAIEnabled, inputHasNonWhitespaceText, !isDictating, ",
     "        if self.offersAIEditor, inputHasNonWhitespaceText, !isDictating, ", 1),
    # A dictated text is offered to the same model: Enhance over the field and on
    # the live card, and the rewriting of every message a chat sends.
    (CHAT_INPUT_PANEL + "ChatTextInputPanelDictationEnhance.swift",
     "guard let panel = self.panel, panel.isAIEnabled, let context = panel.context,",
     "guard let panel = self.panel, panel.offersAIEditor, let context = panel.context,", 1),
    (CHAT_INPUT_PANEL + "ChatTextInputPanelDictationLive.swift",
     "        card.isEnhanceAvailable = panel.isAIEnabled\n",
     "        card.isEnhanceAvailable = panel.offersAIEditor\n", 1),
    (CHAT_INPUT_PANEL + "ChatTextInputPanelDictationLive.swift",
     "        guard panel.isAIEnabled, island.superview === glassContainer,",
     "        guard panel.offersAIEditor, island.superview === glassContainer,", 1),
    (CHAT_INPUT_PANEL + "ChatTextInputPanelDictationAlwaysUse.swift",
     "guard let panel = self.panel, panel.isAIEnabled, self.alwaysAISettings?.mode != nil,",
     "guard let panel = self.panel, panel.offersAIEditor, self.alwaysAISettings?.mode != nil,", 1),
    (SEND_MENU,
     "if mediaPreview == nil, selfController.chatDisplayNode.textInputPanelNode?.isAIEnabled == true, ",
     "if mediaPreview == nil, selfController.chatDisplayNode.textInputPanelNode?.offersAIEditor == true, ", 1),
    ("submodules/AttachmentUI/Sources/AttachmentPanel.swift",
     "            if let data = self.context.currentAppConfiguration.with({ $0 }).data, let value = data[\"ios_disable_ai_chat\"] as? Double, value == 1.0 {\n"
     "            } else if let peerId = self.presentationInterfaceState.chatLocation.peerId, peerId.namespace != Namespaces.Peer.SecretChat {\n"
     "                textInputPanelNode.isAIEnabled = true\n"
     "            }\n",
     "            // pluma: no AI editor for a caption, Pluma runs no language model (task 079).\n", 1),
    ("submodules/TelegramUI/Components/LegacyMessageInputPanel/Sources/LegacyMessageInputPanel.swift",
     "        if let data = context.currentAppConfiguration.with({ $0 }).data, let value = data[\"ios_disable_ai_attach\"] as? Double, value == 1.0 {\n"
     "        } else if let peerId = chatLocation.peerId, peerId.namespace != Namespaces.Peer.SecretChat {\n"
     "            self.isAIEnabled = true\n"
     "        }\n",
     "        // pluma: no AI editor for a caption, Pluma runs no language model (task 079).\n", 1),
    ("submodules/TelegramUI/Components/RichTextAttachmentScreen/Sources/RichTextAttachmentScreen.swift",
     "            let aiButtonSize: CGSize\n"
     "            if self.isSecretChat {\n",
     "            let aiButtonSize: CGSize\n"
     "            // pluma: no AI editor, Pluma runs no language model (task 079): the button is left out of every chat,\n"
     "            // as upstream leaves it out of secret ones.\n"
     "            if true || self.isSecretChat {\n", 1),
)
# What would open the editor past the edits: another place that enables a
# caption's AI button or adds the rich editor's. Upstream adding one stops
# the patch until it is read.
NO_AI_EDITOR_GUARDS = (
    ("submodules/AttachmentUI/Sources/AttachmentPanel.swift", "isAIEnabled = true", 0),
    ("submodules/TelegramUI/Components/LegacyMessageInputPanel/Sources/LegacyMessageInputPanel.swift", "isAIEnabled = true", 0),
    ("submodules/TelegramUI/Components/RichTextAttachmentScreen/Sources/RichTextAttachmentScreen.swift", "self.aiButton.update(", 1),
    ("submodules/TelegramUI/Components/Chat/ChatTextInputPanelNode/Sources/ChatTextInputPanelNode.swift", "isAIButtonVisible = true", 1),
    # Enabling the panel, its button made but not shown, and the expand button.
    (CHAT_INPUT_PANEL + "ChatTextInputPanelNode.swift", "self.isAIEnabled", 2),
    (CHAT_INPUT_PANEL + "ChatTextInputPanelDictation.swift", "isAIEnabled", 0),
    (CHAT_INPUT_PANEL + "ChatTextInputPanelDictationEnhance.swift", "isAIEnabled", 0),
    (CHAT_INPUT_PANEL + "ChatTextInputPanelDictationLive.swift", "isAIEnabled", 0),
    (CHAT_INPUT_PANEL + "ChatTextInputPanelDictationAlwaysUse.swift", "isAIEnabled", 0),
    (SEND_MENU, "isAIEnabled", 0),
)
UPSTREAM_PATHS += tuple(sorted({edit[0] for edit in NO_AI_EDITOR_EDITS + NO_AI_EDITOR_GUARDS} - set(UPSTREAM_PATHS)))


def patch_no_ai_editor(tree):
    for rel, old, new, count in NO_AI_EDITOR_EDITS:
        tree.replace(rel, old, new, count=count)


def verify_no_ai_editor(tree):
    for rel, old, new, count in NO_AI_EDITOR_EDITS:
        text = tree.read(rel)
        if text.count(new) != count or old in text.replace(new, ""):
            raise PatchError(f"{rel}: the AI editor is offered again")
    for rel, s, count in NO_AI_EDITOR_GUARDS:
        found = tree.read(rel).count(s)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {s!r}, expected {count}; another way into the AI editor")


# --- No emojify in translation (task 101) --------------------------------------
# The translate mode of TextProcessingScreen (a message, a bio, the gallery,
# Instant View) offers an "emojify" toggle under the translation
# (TextProcessingTranslateContentComponent.swift 715-720 and 757-768): turned
# on, it asks for the translation again with the emojify flag
# (messages.composeMessageWithAI flags.3; line 242 of the component,
# Translate.swift 860-866). Adding emoji is the AI editor's work, not
# translation: the server translates with its own translation model and
# answers that form ERR_ENTERPRISE_IS_BLOCKED, so the toggle would only ever
# turn a translation into an error. It is hidden in translate mode; without
# it the text area lays out no button (TextProcessingTextAreaComponent.swift
# 288-341). The flag in the request is state that only the toggle sets, so
# it stays false. The stylize mode's toggle belongs to the AI editor (task
# 079) and is left as it is.
TRANSLATE_CONTENT = _UI_COMPONENTS + "TextProcessingScreen/Sources/TextProcessingTranslateContentComponent.swift"
TRANSLATE_EMOJIFY_OLD = src(" " * 12, """
    if isTranslate {
        displayEmojify = true
    } else if case let .stylize(isComposeWithAI) = component.mode, !isComposeWithAI {
""")
TRANSLATE_EMOJIFY = src(" " * 12, """
    if isTranslate {
        // pluma: no emojify toggle in translation; the server translates, it does not add emoji (task 101).
        displayEmojify = false
    } else if case let .stylize(isComposeWithAI) = component.mode, !isComposeWithAI {
""")
# What would bring the toggle or the flag back past the edit: the toggle
# shown on another condition, the flag set other than by the toggle, or the
# translate request no longer taking it from that state.
TRANSLATE_EMOJIFY_GUARDS = (
    (TRANSLATE_CONTENT, "displayEmojify = true\n", 1),
    (TRANSLATE_CONTENT, "emojify: displayEmojify ? (\n", 1),
    (TRANSLATE_CONTENT, "component.externalState.emojify = ", 1),
    (TRANSLATE_CONTENT, "component.externalState.emojify = !component.externalState.emojify\n", 1),
    (TRANSLATE_CONTENT, "mappedMode = .translate(toLanguage: result.language, emojify: component.externalState.emojify, "
                        "style: component.externalState.style)\n", 1),
)
UPSTREAM_PATHS += tuple(sorted({TRANSLATE_CONTENT} - set(UPSTREAM_PATHS)))


def patch_translate_emojify(tree):
    tree.replace(TRANSLATE_CONTENT, TRANSLATE_EMOJIFY_OLD, TRANSLATE_EMOJIFY)


def verify_translate_emojify(tree):
    text = tree.read(TRANSLATE_CONTENT)
    if text.count(TRANSLATE_EMOJIFY) != 1 or TRANSLATE_EMOJIFY_OLD in text:
        raise PatchError(f"{TRANSLATE_CONTENT}: translation offers the emojify toggle again")
    for rel, s, count in TRANSLATE_EMOJIFY_GUARDS:
        found = tree.read(rel).count(s)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {s!r}, expected {count}; "
                             "another way to emojify a translation")


# --- account directories on a fresh install ----------------------------------
#
# Task 080 of the server repository: on the first launch after an install the
# cleanup at launch could delete the directory of a login and bring the app back
# to the intro right after a successful auth.signUp. Upstream matches the
# directories with the records in one transaction from 13.5 on
# (removeUnusedAccountDirectories), as Pluma's edit did before; it must stay so.
ACCOUNT_CLEANUP_GUARDS = (
    ("removeUnusedAccountDirectories(accountManager: accountManager, rootPath: rootPath, "
     "currentTemporarySessionId: currentTemporarySessionId)", 1),
    ("    return accountManager.transaction { transaction -> [URL] in\n        var validPaths = Set<String>()\n"
     "        for record in transaction.getRecords() {\n", 1),
    ("        if let record = transaction.getCurrentAuth() {\n", 1),
)


def verify_account_cleanup(tree):
    for s, count in ACCOUNT_CLEANUP_GUARDS:
        tree.expect(ACCOUNT_MANAGER, s, count=count)


# --- call quality from the server ---------------------------------------------
#
# Task 077 of the server repository, stage 2 (research in
# docs/tasks/077-research/{audio,video}.md there). The quality of a 1:1 call
# is fixed in tgcalls; the server can set none of it (phone.getCallConfig is
# stored and never applied: OngoingCallContext.swift 944,
# OngoingCallThreadLocalContext.mm applyServerConfig). phoneCall.custom_parameters
# does reach the engine: CallSessionManager.swift 1214-1226 keeps it,
# PresentationCall.swift 1219 and OngoingCallContext.swift 1058-1090 pass it,
# extended only by network_* keys, to tgcalls::Config.customParameters, which
# InstanceV2Impl parses into _customParameters.
# The patch makes the engine of library versions 7, 8, 9, 12 and 13
# (InstanceV2Impl; 9.0.0 is what the server negotiates between native
# clients) read these keys. A key that is absent, not a number or out of its
# range keeps Telegram's value, so a call without them is Telegram's call and
# the server switches each value for an A/B test:
#
#   key                      Telegram's              range           where
#   audio_ptime_ms           60                      10,20,40,60,120 OutgoingAudioChannel, kCodecParamPTime
#   audio_max_bitrate_kbps   32 * 1024 bit/s         6-128           adjustBitratePreferences, audio setMaxBitrate
#   audio_min_bitrate_kbps   none: min = max         6-max           field trial WebRTC-Audio-Allocation
#   audio_jitter_min_ms      50                      1-500           IncomingV2AudioChannel, jitter buffer floor
#   audio_rnnoise            false                   bool            RNNoise after the APM, as in group calls
#   video_max_bitrate_kbps   1000 * 1024 bit/s       100-20000       adjustBitratePreferences, camera setMaxBitrate
#   screen_max_bitrate_kbps  none: WebRTC's by size  100-20000       adjustBitratePreferences, screen setMaxBitrate
#   start_bitrate_kbps       none: WebRTC's 300      30-20000        CallConfig bitrate_config.start_bitrate_bps
#   video_fps                30                      1-60            VideoCaptureInterfaceObject, adaptVideoSource
#
# The keys, units and ranges are the server's (pkg/phonecalls/parameters.go,
# docs/ops/calls.md there): a kbit/s is 1000 bit/s, while tgcalls writes its
# own values as kbit * 1024, so without a key the upstream number stays.
#   - audio_ptime_ms: 60 ms packets are three 20 ms Opus frames, and in-band
#     FEC carries only the last one, so a lost packet loses 40 ms to
#     concealment; WebRTC rounds a ptime up to 10, 20, 40 or 60
#     (audio_encoder_opus.cc 61-64, 131-146).
#   - audio_*_bitrate_kbps: setMaxBitrate makes the target the whole range
#     (webrtc_voice_engine.cc UpdateAllowedBitrateRange 1105-1126); the trial's
#     min and max replace it in the allocator's constraints
#     (audio_send_stream.cc 847-850), so the estimate moves Opus inside it.
#     Field trials are process-wide and DeprecatedGlobalFieldTrials::Set keeps
#     the pointer (deprecated_global_field_trials.cc): every string set is kept
#     for the life of the process. The engine sets its own trials with each call,
#     so a call without the key does not inherit the range of the one before.
#   - Every integer key is read with its presence, not as tgcalls'
#     getCustomParameterInt, which answers 0 for an absent key; the server
#     never sends 0.
#   - audio_rnnoise: GroupInstanceCustomImpl's AudioCapturePostProcessor
#     (12.9.2: GroupInstanceCustomImpl.cpp 717-880; 13.2:
#     group/GroupAudioCapturePostProcessor.cpp) without its level metering:
#     a non-silent 10 ms frame at 48 kHz is denoised; a frame of another size
#     is left as it is, as the group discards its result for one (12.9.2
#     756-764, 865-867). On iOS it runs after VPIO's own processing, as in
#     group calls.
#   - screen_max_bitrate_kbps: Telegram caps the camera only; the screen gets
#     WebRTC's default by frame size (encoder_stream_factory.cc 79-96).
#   - start_bitrate_kbps: the start of the bandwidth estimate; below 500
#     kbit/s WebRTC drops the first 720p frames and steps the resolution down
#     (research video.md, "Start bitrate"). WebRTC's default is 300000
#     (bitrate_settings.h 41-45). It covers the start of the call only.
#   - video_fps: the camera is captured at 30 and not held lower
#     (VideoCaptureInterfaceImpl.cpp 112, 130, 132; 25 before 13.5);
#     the key is applied when the call takes the camera. The capture object
#     is the call's own (PresentationCall.swift 1570-1572); a call moved to a
#     conference hands it over (1094-1095), so the conference keeps the rate.
# Not read here: screen_fps and screen_max_size_px, because nothing in the
# call sets a screen size or rate for them to replace. iOS shares its screen
# from the broadcast extension, a separate process that gets no call
# parameters: it drops frames to 30 a second and sends the screen at its own
# size (BroadcastUploadExtension.swift 234-254). The app hands those frames to
# tgcalls through the custom capture (":ios_custom",
# OngoingCallThreadLocalContext.mm 1532), which has no format and so no
# resolution (VideoCapturerInterfaceImpl.mm 193-195, 359-361), and
# updateAspectRateAdaptation adapts nothing without one. The server's 30
# frames a second is what the extension sends; a smaller long side than the
# screen's would need scaling in the app, which upstream does not do and this
# patch does not add. Not here either: TURN over TCP or TLS (the
# TL type and the three clients carry no TLS flag, research network.md "TURN
# over TCP and TLS on 443") and 1080p capture; the engines of versions 10, 11
# (Reference), 14 (Compat), 18 and 19 (Pump) keep Telegram's values.

CALL_ENGINE_INCLUDES_ANCHOR = '#include "utils/gzip.h"\n'
CALL_ENGINE_INCLUDES = src("", """
    // pluma: call quality from phoneCall.custom_parameters (task 077).
    #include "rnnoise.h"
    #include "modules/audio_processing/include/audio_processing.h"
    #include <algorithm>
    #include <cmath>
    #include <cstring>
    #include <mutex>
    #include <set>
""")
CALL_ENGINE_HELPERS_ANCHOR = "namespace tgcalls {\nnamespace {\n\n"
CALL_ENGINE_HELPERS = src("", """
    // pluma: the call quality the server sets in phoneCall.custom_parameters
    // (task 077). A key that is absent, of another type or out of its range
    // keeps Telegram's value. The server's kbit/s is 1000 bit/s; Telegram's
    // own rates are written as tgcalls writes them, kbit * 1024.
    struct PlumaCallParameters {
        int audioPacketMs = 60;
        int audioMaxBitrateBps = 32 * 1024;
        int audioMinBitrateBps = 0; // none: the target is the whole range
        int audioJitterMinDelayMs = 50;
        bool audioNoiseSuppression = false;
        int videoMaxBitrateBps = 1000 * 1024;
        int screencastMaxBitrateBps = 0; // none: WebRTC's default by frame size
        int startBitrateBps = 0; // none: WebRTC's 300 kbit/s
        int videoFps = 0; // none: the capture's own adaptation, 30
    };

    int plumaCustomParameterInt(std::map<std::string, json11::Json> const &parameters, std::string const &name, int min, int max, int fallback) {
        const auto value = parameters.find(name);
        if (value == parameters.end() || !value->second.is_number()) {
            return fallback;
        }
        const double number = value->second.number_value();
        if (number < min || number > max || number != std::floor(number)) {
            return fallback;
        }
        return (int)number;
    }

    PlumaCallParameters plumaCallParameters(std::map<std::string, json11::Json> const &parameters) {
        PlumaCallParameters result;
        const int packetMs = plumaCustomParameterInt(parameters, "audio_ptime_ms", 10, 120, 0);
        if (packetMs == 10 || packetMs == 20 || packetMs == 40 || packetMs == 60 || packetMs == 120) {
            result.audioPacketMs = packetMs;
        }
        if (const int kbps = plumaCustomParameterInt(parameters, "audio_max_bitrate_kbps", 6, 128, 0)) {
            result.audioMaxBitrateBps = kbps * 1000;
        }
        const int audioMinKbps = plumaCustomParameterInt(parameters, "audio_min_bitrate_kbps", 6, 128, 0);
        if (audioMinKbps != 0 && audioMinKbps * 1000 <= result.audioMaxBitrateBps) {
            result.audioMinBitrateBps = audioMinKbps * 1000;
        }
        result.audioJitterMinDelayMs = plumaCustomParameterInt(parameters, "audio_jitter_min_ms", 1, 500, 50);
        const auto noiseSuppression = parameters.find("audio_rnnoise");
        result.audioNoiseSuppression = noiseSuppression != parameters.end() && noiseSuppression->second.is_bool() && noiseSuppression->second.bool_value();
        if (const int kbps = plumaCustomParameterInt(parameters, "video_max_bitrate_kbps", 100, 20000, 0)) {
            result.videoMaxBitrateBps = kbps * 1000;
        }
        result.screencastMaxBitrateBps = plumaCustomParameterInt(parameters, "screen_max_bitrate_kbps", 100, 20000, 0) * 1000;
        result.startBitrateBps = plumaCustomParameterInt(parameters, "start_bitrate_kbps", 30, 20000, 0) * 1000;
        result.videoFps = plumaCustomParameterInt(parameters, "video_fps", 1, 60, 0);
        return result;
    }

    // The field trials with Opus' bitrate range added. The trials are
    // process-wide and keep the pointer, so each string set lives as long as
    // the process.
    const char *plumaFieldTrials(const char *trials, PlumaCallParameters const &parameters) {
        std::ostringstream string;
        string << trials << "WebRTC-Audio-Allocation/min:" << parameters.audioMinBitrateBps << "bps,max:" << parameters.audioMaxBitrateBps << "bps/";
        static std::mutex mutex;
        static std::set<std::string> *kept = new std::set<std::string>();
        std::lock_guard<std::mutex> lock(mutex);
        return kept->insert(string.str()).first->c_str();
    }

    // RNNoise on the captured voice after the APM, as group calls run it
    // (AudioCapturePostProcessor of GroupInstanceCustomImpl): a 10 ms frame of
    // 48 kHz, which RNNoise takes, is denoised when it is not silent; a frame of
    // another size passes as it is, as the group's result is dropped then.
    class PlumaNoiseSuppressor : public webrtc::CustomProcessing {
    public:
        PlumaNoiseSuppressor() {
            _frameSamples.resize(rnnoise_get_frame_size());
            _denoiseState = rnnoise_create(nullptr);
        }

        ~PlumaNoiseSuppressor() override {
            if (_denoiseState) {
                rnnoise_destroy(_denoiseState);
            }
        }

    private:
        void Initialize(int sample_rate_hz, int num_channels) override {
        }

        void Process(webrtc::AudioBuffer *buffer) override {
            if (!buffer || buffer->num_channels() != 1 || !_denoiseState) {
                return;
            }
            if (buffer->num_frames() != _frameSamples.size()) {
                return;
            }
            float *samples = buffer->channels()[0];
            float peak = 0.0f;
            for (size_t i = 0; i < _frameSamples.size(); i++) {
                peak = std::max(std::fabs(samples[i]), peak);
            }
            if (peak >= 0.01f) {
                rnnoise_process_frame(_denoiseState, _frameSamples.data(), samples);
                memcpy(samples, _frameSamples.data(), _frameSamples.size() * sizeof(float));
            }
        }

        std::string ToString() const override {
            return "PlumaNoiseSuppressor";
        }

        void SetRuntimeSetting(webrtc::AudioProcessing::RuntimeSetting setting) override {
        }

        DenoiseState *_denoiseState = nullptr;
        std::vector<float> _frameSamples;
    };
""") + "\n"
CALL_OUTGOING_AUDIO_OLD = ("        signaling::MediaContent const &mediaContent,\n        std::shared_ptr<Threads> threads\n"
                           "    ) :\n    _threads(threads),\n    _ssrc(mediaContent.ssrc),\n    _call(call),\n")
CALL_OUTGOING_AUDIO = CALL_OUTGOING_AUDIO_OLD.replace(
    "        std::shared_ptr<Threads> threads\n",
    "        std::shared_ptr<Threads> threads,\n        int audioPacketMs // pluma: 60 in Telegram (task 077)\n")
CALL_PARSED_ANCHOR = ("                _customParameters = customParametersJson.object_items();\n"
                      "            }\n        }\n")
CALL_PARSED = "        \n" + src(" " * 8, """
    // pluma: call quality from phoneCall.custom_parameters (task 077).
    _plumaParameters = plumaCallParameters(_customParameters);
    if (_plumaParameters.audioMinBitrateBps != 0) {
        webrtc::DeprecatedGlobalFieldTrials::Set(plumaFieldTrials(fieldTrials, _plumaParameters));
    }
""")
# The engine's own field trials, named so that Opus' range can be added to them.
CALL_TRIALS = src("", """
    "WebRTC-Audio-MinimizeResamplingOnMobile/Enabled/"
    "WebRTC-Audio-iOS-Holding/Enabled/"
    "WebRTC-IceFieldTrials/skip_relay_to_non_relay_connections:true/"
""")
CALL_TRIALS_OLD = ("        webrtc::DeprecatedGlobalFieldTrials::Set(\n" + textwrap.indent(CALL_TRIALS, " " * 12) + "        );\n")
CALL_TRIALS_NEW = ("        const char *fieldTrials =\n" + textwrap.indent(CALL_TRIALS, " " * 12).rstrip("\n") + ";\n"
                   "        webrtc::DeprecatedGlobalFieldTrials::Set(fieldTrials);\n")
CALL_PROCESSING_OLD = ("        peerConnectionFactoryDependencies.audio_processing_builder = webrtc::CustomAudioProcessing("
                       "webrtc::BuiltinAudioProcessingBuilder().Build(_webrtcEnvironment));\n")
CALL_PROCESSING = src(" " * 8, """
    webrtc::BuiltinAudioProcessingBuilder audioProcessingBuilder;
    // pluma: RNNoise as in group calls when the server asks (task 077).
    if (_plumaParameters.audioNoiseSuppression) {
        audioProcessingBuilder.SetCapturePostProcessing(std::make_unique<PlumaNoiseSuppressor>());
    }
    peerConnectionFactoryDependencies.audio_processing_builder = webrtc::CustomAudioProcessing(audioProcessingBuilder.Build(_webrtcEnvironment));
""")
CALL_START_ANCHOR = "            callConfig.audio_state = _channelManager->media_engine()->voice().GetAudioState();\n"
CALL_INCOMING_AUDIO_OLD = "        std::function<void(float)> onAudioLevelUpdated,\n        std::shared_ptr<Threads> threads) :\n"
CALL_INCOMING_AUDIO = ("        std::function<void(float)> onAudioLevelUpdated,\n        std::shared_ptr<Threads> threads,\n"
                       "        int jitterBufferMinDelayMs) : // pluma: 50 in Telegram (task 077)\n")


def call_parameter_edits():
    """The edits of tgcalls, as (file, upstream's text, Pluma's)."""
    return (
        (CALL_ENGINE, CALL_ENGINE_INCLUDES_ANCHOR, CALL_ENGINE_INCLUDES_ANCHOR + CALL_ENGINE_INCLUDES),
        (CALL_ENGINE, CALL_ENGINE_HELPERS_ANCHOR, CALL_ENGINE_HELPERS_ANCHOR + CALL_ENGINE_HELPERS),
        # Opus' packet.
        (CALL_ENGINE, CALL_OUTGOING_AUDIO_OLD, CALL_OUTGOING_AUDIO),
        (CALL_ENGINE, "                codec.SetParam(webrtc::kCodecParamPTime, 60);\n",
         "                codec.SetParam(webrtc::kCodecParamPTime, audioPacketMs);\n"),
        (CALL_ENGINE, "                            outgoingAudioContent.value(),\n                            _threads\n",
         "                            outgoingAudioContent.value(),\n                            _threads,\n"
         "                            _plumaParameters.audioPacketMs\n"),
        # The jitter buffer's floor.
        (CALL_ENGINE, CALL_INCOMING_AUDIO_OLD, CALL_INCOMING_AUDIO),
        (CALL_ENGINE, "        audioOptions.audio_jitter_buffer_min_delay_ms = 50;\n",
         "        audioOptions.audio_jitter_buffer_min_delay_ms = jitterBufferMinDelayMs;\n"),
        (CALL_ENGINE, "                            _audioLevelUpdated,\n                            _threads\n",
         "                            _audioLevelUpdated,\n                            _threads,\n"
         "                            _plumaParameters.audioJitterMinDelayMs\n"),
        # The values, once the parameters are parsed; Opus' range among the
        # field trials.
        (CALL_ENGINE, CALL_TRIALS_OLD, CALL_TRIALS_NEW),
        (CALL_ENGINE, CALL_PARSED_ANCHOR, CALL_PARSED_ANCHOR + CALL_PARSED),
        (CALL_ENGINE, "    std::map<std::string, json11::Json> _customParameters;\n",
         "    std::map<std::string, json11::Json> _customParameters;\n"
         "    PlumaCallParameters _plumaParameters; // pluma: task 077\n"),
        # The start of the bandwidth estimate.
        (CALL_ENGINE, CALL_START_ANCHOR, CALL_START_ANCHOR + src(" " * 12, """
             // pluma: WebRTC's 300 kbit/s in Telegram; phoneCall.custom_parameters may set it (task 077).
             if (_plumaParameters.startBitrateBps != 0) {
                 callConfig.bitrate_config.start_bitrate_bps = _plumaParameters.startBitrateBps;
             }
         """)),
        # RNNoise.
        (CALL_ENGINE, CALL_PROCESSING_OLD, CALL_PROCESSING),
        # The caps.
        (CALL_ENGINE, src(" " * 4, """
            void adjustBitratePreferences(bool resetStartBitrate) {
                if (_outgoingAudioChannel) {
                    _outgoingAudioChannel->setMaxBitrate(32 * 1024);
                }
                if (_outgoingVideoChannel) {
                    _outgoingVideoChannel->setMaxBitrate(1000 * 1024);
                }
            }
        """), src(" " * 4, """
            void adjustBitratePreferences(bool resetStartBitrate) {
                // pluma: 32 * 1024 and 1000 * 1024 in Telegram, which leaves the
                // screen at WebRTC's default; phoneCall.custom_parameters may set
                // all three (task 077).
                if (_outgoingAudioChannel) {
                    _outgoingAudioChannel->setMaxBitrate(_plumaParameters.audioMaxBitrateBps);
                }
                if (_outgoingVideoChannel) {
                    _outgoingVideoChannel->setMaxBitrate(_plumaParameters.videoMaxBitrateBps);
                }
                if (_outgoingScreencastChannel && _plumaParameters.screencastMaxBitrateBps != 0) {
                    _outgoingScreencastChannel->setMaxBitrate(_plumaParameters.screencastMaxBitrateBps);
                }
            }
        """)),
        # The camera's frame rate.
        (CALL_ENGINE, src(" " * 16, """
            _videoCapture = videoCapture;
            _screencastCapture = nullptr;
        """), src(" " * 16, """
            _videoCapture = videoCapture;
            _screencastCapture = nullptr;
            // pluma: 30 in Telegram; phoneCall.custom_parameters may set it (task 077).
            if (_plumaParameters.videoFps != 0) {
                videoCaptureImpl->setAdaptationFramerate(_plumaParameters.videoFps);
            }
        """)),
        (CALL_CAPTURE_HEADER, "    void setPreferredAspectRatio(float aspectRatio);\n",
         "    void setPreferredAspectRatio(float aspectRatio);\n"
         "    void setAdaptationFramerate(int framerate); // pluma: task 077\n"),
        (CALL_CAPTURE_HEADER, "    bool _isScreenCapture = false;\n",
         "    bool _isScreenCapture = false;\n"
         "    int _adaptationFramerate = 0; // pluma: 0 for Telegram's kMaxCaptureFramerate (task 077)\n"),
        (CALL_CAPTURE, src("", """
            void VideoCaptureInterfaceObject::setPreferredAspectRatio(float aspectRatio) {
                _preferredAspectRatio = aspectRatio;
                updateAspectRateAdaptation();
            }
        """), src("", """
            void VideoCaptureInterfaceObject::setPreferredAspectRatio(float aspectRatio) {
                _preferredAspectRatio = aspectRatio;
                updateAspectRateAdaptation();
            }

            // pluma: the frame rate the camera is adapted to, 30 in Telegram (task 077).
            void VideoCaptureInterfaceObject::setAdaptationFramerate(int framerate) {
                if (_adaptationFramerate != framerate) {
                    _adaptationFramerate = framerate;
                    updateAspectRateAdaptation();
                }
            }
        """)),
        (CALL_CAPTURE, "adaptVideoSource(_videoSource, (int)width, (int)height, kMaxCaptureFramerate);\n",
         "adaptVideoSource(_videoSource, (int)width, (int)height, _adaptationFramerate != 0 ? _adaptationFramerate : kMaxCaptureFramerate);\n"),
        (CALL_CAPTURE, "adaptVideoSource(_videoSource, _videoCapturerResolution.first, _videoCapturerResolution.second, kMaxCaptureFramerate);\n",
         "adaptVideoSource(_videoSource, _videoCapturerResolution.first, _videoCapturerResolution.second, _adaptationFramerate != 0 ? _adaptationFramerate : kMaxCaptureFramerate);\n"),
    )


def patch_call_parameters(tree):
    """1:1 calls take their quality from phoneCall.custom_parameters, with
    Telegram's values where the server sets none."""
    for rel, old, new in call_parameter_edits():
        tree.replace(rel, old, new)


def verify_call_parameters(tree):
    for rel, old, new in call_parameter_edits():
        text = tree.read(rel)
        if text.count(new) != 1 or (old not in new and old in text):
            raise PatchError(f"{rel}: the call quality from the server is not there ({old.strip().splitlines()[-1]!r})")
    engine = tree.read(CALL_ENGINE)
    # Every value the patch replaced comes from the parameters now.
    for literal in ("kCodecParamPTime, 60)", "setMaxBitrate(32 * 1024)", "setMaxBitrate(1000 * 1024)",
                    "audio_jitter_buffer_min_delay_ms = 50;"):
        if literal in engine:
            raise PatchError(f"{CALL_ENGINE}: {literal} is still Telegram's literal")
    if ", kMaxCaptureFramerate);" in tree.read(CALL_CAPTURE):
        raise PatchError(f"{CALL_CAPTURE}: the camera is still held to Telegram's frame rate alone")


# --- the service account ----------------------------------------------------
#
# The server's support account (user.support, no status: ADR 0048 of the
# server) is a service account here, not Telegram's support: where a last
# seen goes it reads "service account". That line is upstream's
# Bot.GenericSupportStatus ("support"); its text changes, the key and the
# places that read it stay. English is bundled; the other languages come with
# the server's language pack, which writes the same key in Pluma's words
# (pkg/langpack/override.json of the server), so a downloaded pack does not
# bring Telegram's "support" back.
SERVICE_ACCOUNT_OLD = '"Bot.GenericSupportStatus" = "support";\n'
SERVICE_ACCOUNT_ENTRY = '"Bot.GenericSupportStatus" = "service account";\n'
SERVICE_ACCOUNT_NAME = "Bot_GenericSupportStatus"
CONTACTS_ITEM = "submodules/ContactsPeerItem/Sources/ContactsPeerItem.swift"
# Where upstream shows the line, each for a user with the support flag only:
# (file, how many times). The chat's title (both views), the profile, the
# header of the profile's edit and the search of the chat list.
SERVICE_ACCOUNT_SITES = (
    ("submodules/ChatListUI/Sources/ChatListSearchListPaneNode.swift", 2),
    ("submodules/ItemListAvatarAndNameInfoItem/Sources/ItemListAvatarAndNameItem.swift", 1),
    ("submodules/TelegramUI/Components/ChatTitleView/Sources/ChatTitleComponent.swift", 1),
    ("submodules/TelegramUI/Components/ChatTitleView/Sources/ChatTitleView.swift", 1),
    (_UI_COMPONENTS + "PeerInfo/PeerInfoData/Sources/PeerInfoData.swift", 1),
)
# The rows of contacts (the contact list, the pickers of people) show a last
# seen to every user but a bot: upstream has no line for a support account
# there, and with no status its row would read "last seen a long time ago"
# (ContactListNode.swift:183). The same line as everywhere else, next to the
# bot's.
SERVICE_ACCOUNT_CONTACT_OLD = ("                            }\n"
                               "                        } else {\n"
                               "                            userPresence = presence\n")
SERVICE_ACCOUNT_CONTACT = ("                            }\n" + src(" " * 24, """
    } else if case let .peer(peer, _) = item.peer, let peer, case let .user(user) = peer, user.flags.contains(.isSupport) {
        // pluma: a support account is a service account with no last seen (task 080).
        statusAttributedString = NSAttributedString(string: item.presentationData.strings.Bot_GenericSupportStatus, font: statusFont, textColor: item.presentationData.theme.list.itemSecondaryTextColor)
    } else {
        userPresence = presence
"""))
# The rows of the settings' lists (the blocked users, the exceptions of a
# privacy rule, the members of a group) do the same: a bot's line, then the
# last seen, and "offline" with no status. The same line there too.
PEER_ITEM = "submodules/ItemListPeerItem/Sources/ItemListPeerItem.swift"
SERVICE_ACCOUNT_PEER_OLD = (
    "                    statusAttributedString = NSAttributedString(string: botStatus, font: statusFont, "
    "textColor: item.presentationData.theme.list.itemSecondaryTextColor)\n"
    "                } else if let presence = item.presence {\n")
SERVICE_ACCOUNT_PEER = SERVICE_ACCOUNT_PEER_OLD.replace("                } else if let presence", src(" " * 16, """
    } else if case let .user(user) = item.peer, user.flags.contains(.isSupport) {
        // pluma: a support account is a service account with no last seen (task 080).
        statusAttributedString = NSAttributedString(string: item.presentationData.strings.Bot_GenericSupportStatus, font: statusFont, textColor: item.presentationData.theme.list.itemSecondaryTextColor)
""") + "                } else if let presence")
# The rows the patch adds the line to: (file, upstream's text, the patched one).
SERVICE_ACCOUNT_ROWS = (
    (CONTACTS_ITEM, SERVICE_ACCOUNT_CONTACT_OLD, SERVICE_ACCOUNT_CONTACT),
    (PEER_ITEM, SERVICE_ACCOUNT_PEER_OLD, SERVICE_ACCOUNT_PEER),
)
# The check job fetches only the paths the patch reads (ci/fetch-upstream.sh sparse).
UPSTREAM_PATHS += tuple(rel for rel in sorted({rel for rel, _ in SERVICE_ACCOUNT_SITES} | {rel for rel, _, _ in SERVICE_ACCOUNT_ROWS})
                        if rel not in UPSTREAM_PATHS)


def patch_service_account(tree):
    """A support account reads "service account" where a last seen goes."""
    tree.replace(STRINGS, SERVICE_ACCOUNT_OLD, SERVICE_ACCOUNT_ENTRY)
    for rel, count in SERVICE_ACCOUNT_SITES:
        tree.expect(rel, SERVICE_ACCOUNT_NAME, count)
    for rel, old, new in SERVICE_ACCOUNT_ROWS:
        tree.expect(rel, ".isSupport", 0)
        tree.replace(rel, old, new)


def verify_service_account(tree):
    strings = tree.read(STRINGS)
    if strings.count('"Bot.GenericSupportStatus" = ') != 1 or strings.count(SERVICE_ACCOUNT_ENTRY) != 1:
        raise PatchError(f"{STRINGS}: Bot.GenericSupportStatus is not the line of a service account")
    for rel, _, new in SERVICE_ACCOUNT_ROWS:
        if tree.read(rel).count(new) != 1:
            raise PatchError(f"{rel}: a support account does not read as a service account")
    # The line is read where the patch knows it and nowhere else: a new place
    # may show it to someone who is not a support account (every source file
    # of a full checkout, the fetched ones of a sparse one).
    sites = dict(SERVICE_ACCOUNT_SITES + tuple((rel, 1) for rel, _, _ in SERVICE_ACCOUNT_ROWS))
    for rel in link_sources(tree):
        found = tree.read(rel).count(SERVICE_ACCOUNT_NAME)
        if found != sites.get(rel, 0):
            raise PatchError(f"{rel}: {found} uses of {SERVICE_ACCOUNT_NAME}, expected {sites.get(rel, 0)}; "
                             "check who reads as a service account there")


# --- group calls end to end -------------------------------------------------
#
# Every group call of Pluma is end-to-end encrypted (task 094 of the server,
# ADR 0060): a call of a group or a channel keeps the interface and the rights
# of a chat's call, and takes the cryptography of a conference: the join
# carries a public key and a block of the call's chain, the client keeps the
# chain (ConferenceCallE2EContext over tde2e) and tgcalls encrypts every frame.
# Upstream does that for conferences only: a chat's call is made with
# keyPair: nil and isConference: false (PresentationCallManager.swift 917,
# 1101), and with no key PresentationGroupCallImpl makes no end-to-end
# context (PresentationGroupCall.swift 922-942) and passes tgcalls no
# encryption (1872-1878). isConference stays false: it is the interface of a
# conference (invitations and links, VideoChatScreen.swift 2151-2167, the
# microphone of 3165) and its single video layer in tgcalls
# (GroupInstanceCustomImpl.cpp 2963-2966); encryption in tgcalls follows the
# encryption callback alone (869-870, 1383, 1798-1800, 2009-2011). What
# changes:
#   - every group call gets a key: one the manager joins (createGroupCall)
#     and one this client schedules, whose context is made once the server
#     has made the call (schedule(); upstream makes the context at init only,
#     from the call it joins);
#   - the block of the join and the context are the account's own: a group
#     call is joined as oneself only. The chain holds the account's key, and
#     the server refuses another join_as. No channel to join as is offered
#     anywhere: the peers to join as come from one engine call
#     (cachedGroupCallDisplayAsAvailablePeers), which returns none, the
#     manager ignores a channel a caller picked, and reconnect(as:) goes to
#     nobody else;
#   - no frame goes unencrypted: without a context tgcalls gets a dead one,
#     as upstream does for a conference (1873-1878; GroupCallScreencast.swift
#     70-75), and the screen goes out of the app's own engine, never the
#     broadcast extension's, which has no encryption
#     (BroadcastUploadExtension.swift 174), whatever the server's
#     ios_use_inprocess_screencast says;
#   - the emoji of the key show in every group call, as in a conference
#     (VideoChatScreen.swift 2549-2556);
#   - a failure of the end-to-end state rejoins the call with a new key.
#     Upstream leaves the call: ConferenceCallE2EContext.isFailed (176-178,
#     217-219) becomes the participants context's isFailedEvent
#     (GroupCalls.swift 1988-1997), on which the call leaves
#     (PresentationGroupCall.swift 2774-2782). tdesktop rejoins instead
#     ("TdE2E: Got failure, scheduling rejoin!", calls_group_call.cpp
#     787-789). The rejoin needs a new key (tde2e refuses a second call with
#     the same one: Call.cpp 611-617), so the context starts over with it
#     (reset). A state that cannot be made from the last block (TdCall.make
#     returns nil) is a failure too; upstream stays without a state, silent.
#     The other reasons of the self-healing rule of ADR 0060 §5 rejoin the
#     same way: sub-chain 0 behind the server's next_offset with no block
#     applied for over 12 s, GROUPCALL_FORBIDDEN on a write to the chain
#     (upstream drops the error: GroupCalls.swift 1041-1043, 3455-3457; a
#     read's error it drops too, 3421-3423, and the rule leaves that to the
#     first two reasons), and 15 s with no frame decrypted from anyone while
#     frames come and the chain is current (Web K's watchdog has the same
#     15 s, groupCallInstance.ts 51). The rejoins of 5 minutes wait 0, 2 and
#     5 s, each plus up to 1 s, so that members who failed together do not
#     write their joins at once; a fourth leaves the call with a notice
#     (Pluma.GroupCall.EncryptionFailed). A rejoin of the transport keeps its
#     key (PresentationGroupCall.swift 1909-1916, 2050-2077) and is none of
#     these;
#   - a join CONF_WRITE_CHAIN_INVALID refuses goes again on the last block,
#     as upstream does (GroupCalls.swift 746-747, 963-966), but within the
#     caps of ADR 0060 §5: 10 refusals in a row after which the last block
#     is the same (the chain stands), 100 joins while it moves. Then it is
#     the error of a join, on which the call ends (2173-2193 of
#     PresentationGroupCall.swift). Upstream has no cap;
#   - every 5 s the client reports the state of its encryption to the SFU
#     over the call's data channel: PlumaE2EStatus v1 of ADR 0060 §5, its
#     fields, no others. The height of sub-chain 0 and the hash of its last
#     block as the server keeps it, the next blocks it polls for, the
#     sticky error of tde2e, the epochs it encrypts with, decrypted and did
#     not know, and per sender what it decrypted and why it could not.
#     Counters of frames and the epochs of received frames are since the
#     last report; tgcalls takes the report only while the channel is open,
#     so one that cannot go is not made and its counters go with the next.
#     No key, nonce, emoji or byte of a frame. tde2e has no counters
#     (e2e_api.h 300-340): TdCall counts in encrypt, decrypt and applyBlock
#     (TdBinding.mm), the context makes the report, tgcalls sends it next to
#     ReceiverVideoConstraints (GroupInstanceCustomImpl.cpp 2769-2834).
# RTMP streams and live stories go too (ADR 0060 §4): no "Stream with…" in
# the call menu of a profile, no stream key in a stream's menu, no live mode
# in the story camera. The rest of their code is left: nothing leads to it.
# The server does not record a call (phone.toggleGroupCallRecord is not
# served, ADR 0060 §4), so no menu offers to start a recording: the call's
# menu (VideoChatScreenMoreMenu.swift 426-493) and a stream's
# (MediaStreamComponent.swift 562-602). A recording that is on shows as
# upstream shows it; the server never starts one.
CALL_MANAGER = "submodules/TelegramCallsUI/Sources/PresentationCallManager.swift"
GROUP_CALL = "submodules/TelegramCallsUI/Sources/PresentationGroupCall.swift"
GROUP_CALL_ENGINE = "submodules/TelegramCallsUI/Sources/GroupCallEngineSelection.swift"
GROUP_CALL_SCREENCAST = "submodules/TelegramCallsUI/Sources/GroupCallScreencast.swift"
VIDEO_CHAT_SCREEN = "submodules/TelegramCallsUI/Sources/VideoChatScreen.swift"
MEDIA_STREAM = "submodules/TelegramCallsUI/Sources/Components/MediaStreamComponent.swift"
E2E_CONTEXT = "submodules/TelegramCore/Sources/State/ConferenceCallE2EContext.swift"
ENGINE_CALLS = "submodules/TelegramCore/Sources/TelegramEngine/Calls/TelegramEngineCalls.swift"
ENGINE_GROUP_CALLS = "submodules/TelegramCore/Sources/TelegramEngine/Calls/GroupCalls.swift"
GROUP_CALL_CONTEXT = "submodules/TelegramVoip/Sources/GroupCallContext.swift"
CALL_CONTEXT_HEADER = "submodules/TgVoipWebrtc/PublicHeaders/TgVoipWebrtc/OngoingCallThreadLocalContext.h"
CALL_CONTEXT = "submodules/TgVoipWebrtc/Sources/OngoingCallThreadLocalContext.mm"
GROUP_INSTANCE = TGCALLS + "/tgcalls/group/GroupInstanceImpl.h"
GROUP_INSTANCE_CUSTOM_HEADER = TGCALLS + "/tgcalls/group/GroupInstanceCustomImpl.h"
GROUP_INSTANCE_CUSTOM = TGCALLS + "/tgcalls/group/GroupInstanceCustomImpl.cpp"
TD_BINDING = "third-party/td/TdBinding/Sources/TdBinding.mm"
TD_BINDING_HEADER = "third-party/td/TdBinding/Public/TdBinding/TdBinding.h"
PEER_INFO_CALLS = _PEER_INFO + "PeerInfoScreenCallActions.swift"
PROFILE_V2_CALLS = _PROFILE_V2 + "ProfileScreen/Sources/Actions/ProfileGroupCallHandler.swift"
STORY_CAMERA = _UI_COMPONENTS + "CameraScreen/Sources/CameraScreen.swift"

GROUP_CALL_STRINGS = (
    ("Pluma.GroupCall.EncryptionFailed", "Couldn't restore end-to-end encryption, so you left the call. Try joining again."),
)
GROUP_CALL_STRINGS_HEAD = "\n// pluma: group calls (task 094).\n"

# The key of a call the manager makes, or none and no call.
_GROUP_CALL_KEY = """
    // pluma: every group call is end-to-end (task 094); with no key there is no call.
    guard let keyPair = TelegramE2EEncryptionProviderImpl.shared.generateKeyPair() else {
        return
    }
"""
# The end-to-end context of a call: made at init from the call it joins, as
# upstream does, or by schedule() for a call this client schedules.
_MAKE_E2E_CONTEXT = """
    // pluma: the end-to-end context of a call, made at init for a call that is
    // joined and by schedule() for one this client schedules (task 094).
    private static func plumaMakeE2EContext(accountContext: AccountContext, callId: Int64, accessHash: Int64, reference: InternalGroupCallReference, keyPair: TelegramKeyPair) -> ConferenceCallE2EContext {
        return ConferenceCallE2EContext(
            engine: accountContext.engine,
            callId: callId,
            accessHash: accessHash,
            userId: accountContext.account.peerId.id._internalGetInt64Value(),
            reference: reference,
            keyPair: keyPair,
            initializeState: { keyPair, userId, block in
                guard let keyPair = TdKeyPair(keyId: keyPair.id, publicKey: keyPair.publicKey.data) else {
                    return nil
                }
                guard let call = TdCall.make(with: keyPair, userId: userId, latestBlock: block) else {
                    return nil
                }
                return ConferenceCallE2EContextStateImpl(call: call)
            }
        )
    }

    // pluma: the state of the end-to-end encryption goes to the SFU over the
    // call's data channel every 5 s (task 094, ADR 0060 §5 of the server).
    // tgcalls takes the report on its thread, and only while the channel is
    // open: a report that cannot go is not made, its counters go with the next.
    private func plumaForwardE2EStatus() {
        self.plumaE2EStatusDisposable?.dispose()
        self.plumaE2EStatusDisposable = nil
        guard let e2eContext = self.e2eContext else {
            return
        }
        self.plumaE2EStatusDisposable = (e2eContext.plumaStatusReportRequests
        |> deliverOnMainQueue).startStrict(next: { [weak self, weak e2eContext] _ in
            guard let self, case let .call(callContext) = self.genericCallContext else {
                return
            }
            callContext.sendE2EStatus({
                return e2eContext?.plumaTakeStatusReport()
            })
        })
    }

    // pluma: a reason of the self-healing rule of ADR 0060 §5 of the server (a
    // failure of the end-to-end state, a chain left behind, a write to the chain
    // the server forbids, nothing decrypted) rejoins the call with a new key, as
    // tdesktop does on a failure; upstream leaves the call. The rejoins of 5
    // minutes wait 0, 2 and 5 s, each plus up to 1 s: a rejoin changes the key
    // of everyone, and members who failed together would write their joins at
    // once. A fourth leaves the call with a notice (task 094). One rejoin at a
    // time; outside an established connection the join under way is let
    // finish: the next participants context sees the failure again.
    private func plumaRejoinAfterE2EFailure() {
        guard self.e2eContext != nil, !self.leaving, !self.plumaE2ERejoinScheduled, case .established = self.internalState else {
            return
        }
        let timestamp = CFAbsoluteTimeGetCurrent()
        self.plumaE2ERejoinTimestamps.removeAll(where: { timestamp - $0 >= 5.0 * 60.0 })
        let delays: [Double] = [0.0, 2.0, 5.0]
        if self.plumaE2ERejoinTimestamps.count >= delays.count {
            self.plumaLeaveAfterE2EFailure()
            return
        }
        self.plumaE2ERejoinScheduled = true
        Queue.mainQueue().after(delays[self.plumaE2ERejoinTimestamps.count] + Double.random(in: 0.0 ..< 1.0), { [weak self] in
            guard let self else {
                return
            }
            self.plumaE2ERejoinScheduled = false
            guard let e2eContext = self.e2eContext, !self.leaving, case .established = self.internalState else {
                return
            }
            guard let keyPair = TelegramE2EEncryptionProviderImpl.shared.generateKeyPair() else {
                self.plumaLeaveAfterE2EFailure()
                return
            }
            self.plumaE2ERejoinTimestamps.append(CFAbsoluteTimeGetCurrent())
            self.keyPair = keyPair
            e2eContext.reset(keyPair: keyPair)
            self.requestCall(movingFromBroadcastToRtc: false)
        })
    }

    // pluma: the end-to-end encryption could not be restored: the call is left with a notice (task 094).
    private func plumaLeaveAfterE2EFailure() {
        let presentationData = self.accountContext.sharedContext.currentPresentationData.with { $0 }
        self.accountContext.sharedContext.mainWindow?.present(textAlertController(context: self.accountContext, title: nil, text: presentationData.strings.Pluma_GroupCall_EncryptionFailed, actions: [
            TextAlertAction(type: .genericAction, title: presentationData.strings.Common_OK, action: {})
        ]), on: .root, blockInteraction: false, completion: {})
        let _ = self.leave(terminateIfPossible: false).startStandalone()
    }

"""
_E2E_CONTEXT_INIT_OLD = """
    if let keyPair, let initialCall {
        self.e2eContext = ConferenceCallE2EContext(
            engine: accountContext.engine,
            callId: initialCall.description.id,
            accessHash: initialCall.description.accessHash,
            userId: accountContext.account.peerId.id._internalGetInt64Value(),
            reference: initialCall.reference,
            keyPair: keyPair,
            initializeState: { keyPair, userId, block in
                guard let keyPair = TdKeyPair(keyId: keyPair.id, publicKey: keyPair.publicKey.data) else {
                    return nil
                }
                guard let call = TdCall.make(with: keyPair, userId: userId, latestBlock: block) else {
                    return nil
                }
                return ConferenceCallE2EContextStateImpl(call: call)
            }
        )
    } else {
"""
_SCHEDULED_OLD = """
    |> deliverOnMainQueue).start(next: { [weak self] callInfo in
        guard let self else {
            return
        }
        self.updateSessionState(internalState: .active(callInfo), audioSessionControl: self.audioSessionControl)
    }, error: { [weak self] error in
"""
_SCHEDULED_CONTEXT = """\
        // pluma: the call's end-to-end context, now that the server has made it (task 094).
        if self.e2eContext == nil, let keyPair = self.keyPair {
            let e2eContext = PresentationGroupCallImpl.plumaMakeE2EContext(accountContext: self.accountContext, callId: callInfo.id, accessHash: callInfo.accessHash, reference: .id(id: callInfo.id, accessHash: callInfo.accessHash), keyPair: keyPair)
            self.e2eContext = e2eContext
            (self.screencastIPCContext as? ScreencastInProcessIPCContext)?.e2eContext = e2eContext
            self.plumaScheduledE2EContext.set(.single(e2eContext))
        }
"""
_FAILED_OLD = """
    |> deliverOnMainQueue).startStrict(next: { [weak self] isFailed in
        guard let self, isFailed else {
            return
        }
        let _ = self.leave(terminateIfPossible: false).startStandalone()
    })
"""
_E2E_CONTEXT_RESET = """
    // pluma: back to before the join, with a new key, for a rejoin of the
    // self-healing rule: tde2e refuses a second call with the same key
    // (CallKeyAlreadyUsed), so the state starts over (task 094). Until the
    // join is done nothing is checked and no report goes; begin() starts both
    // again, the report from seq 1.
    func reset(keyPair: TelegramKeyPair) {
        self.e2ePoll0Timer?.invalidate()
        self.e2ePoll0Timer = nil
        self.e2ePoll0Disposable?.dispose()
        self.e2ePoll0Disposable = nil
        self.e2ePoll0Offset = nil
        self.e2ePoll1Timer?.invalidate()
        self.e2ePoll1Timer = nil
        self.e2ePoll1Disposable?.dispose()
        self.e2ePoll1Disposable = nil
        self.e2ePoll1Offset = nil
        self.synchronizeRemovedParticipantsTimer?.invalidate()
        self.synchronizeRemovedParticipantsTimer = nil
        self.synchronizeRemovedParticipantsDisposable?.dispose()
        self.synchronizeRemovedParticipantsDisposable = nil
        self.isSynchronizingRemovedParticipants = false
        self.scheduledSynchronizeRemovedParticipants = false
        self.scheduledSynchronizeRemovedParticipantsAfterPoll = false
        self.pendingKickPeers.removeAll()
        self.plumaStatusTimer?.invalidate()
        self.plumaStatusTimer = nil
        self.plumaChainTimer?.invalidate()
        self.plumaChainTimer = nil
        self.plumaServerOffset0 = nil
        self.plumaBehindSince = nil
        self.keyPair = keyPair
        self.state.with { callState in
            callState.state = nil
            callState.pendingIncomingBroadcastBlocks.removeAll()
            callState.plumaSeq = 0
            callState.plumaOffset0 = -1
            callState.plumaOffset1 = -1
        }
        self.e2eEncryptionKeyHashValue.set(nil)
        self.blockchainParticipantsValue.set([])
        self.isFailed.set(false)
    }

    // pluma: from a join on, the state report every 5 s, the first 5 s after
    // the join, from seq 1, and the checks of the chain every second (task 094).
    private func plumaBegin() {
        self.state.with { callState in
            callState.plumaSeq = 0
        }
        self.plumaStatusTimer?.invalidate()
        self.plumaStatusTimer = Foundation.Timer.scheduledTimer(withTimeInterval: 5.0, repeats: true, block: { [weak self] _ in
            self?.plumaRequestStatusReport()
        })
        self.plumaBehindSince = nil
        self.plumaChainTimer?.invalidate()
        self.plumaChainTimer = Foundation.Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true, block: { [weak self] _ in
            self?.plumaCheckChain()
        })
    }

    // pluma: the next blocks the client polls for go into the report, which
    // tgcalls takes when the data channel is open (plumaTakeStatusReport).
    private func plumaRequestStatusReport() {
        let offset0 = self.e2ePoll0Offset ?? -1
        let offset1 = self.e2ePoll1Offset ?? -1
        self.state.with { callState in
            callState.plumaOffset0 = offset0
            callState.plumaOffset1 = offset1
        }
        self.statusReportPipe.putNext(Void())
    }

    // pluma: the next_offset of sub-chain 0 the server gave last, in an
    // answer to a poll, a push or the join (task 094).
    private func plumaServerHas(nextOffset: Int) {
        self.plumaServerOffset0 = max(self.plumaServerOffset0 ?? nextOffset, nextOffset)
    }

    // pluma: two reasons of the self-healing rule of ADR 0060 §5 of the
    // server, a failure for the call to rejoin with a new key (task 094): the
    // server has blocks of sub-chain 0 past the height + 1 the client has
    // applied, and none applies for over 12 s (10 s of tde2e's forgetting of an
    // old epoch, Call.h 98, and a margin); or the chain is current, frames come,
    // and none from anyone was decrypted for 15 s. A sender who alone cannot be
    // decrypted is that sender's fault, not a reason here.
    private func plumaCheckChain() {
        let (height, isStalled) = self.state.with { callState -> (Int, Bool) in
            guard let state = callState.state else {
                return (-1, false)
            }
            return (state.plumaHeight(), state.plumaDecryptionStalled(window: 15.0))
        }
        if let serverOffset0 = self.plumaServerOffset0, serverOffset0 > height + 1 {
            let timestamp = CFAbsoluteTimeGetCurrent()
            if let behindSince = self.plumaBehindSince, behindSince.height == height {
                if timestamp - behindSince.since > 12.0 {
                    self.isFailed.set(true)
                }
            } else {
                self.plumaBehindSince = (since: timestamp, height: height)
            }
            return
        }
        self.plumaBehindSince = nil
        if isStalled {
            self.isFailed.set(true)
        }
    }

"""
# The report itself (PlumaE2EStatus v1, ADR 0060 §5 of the server), made on
# tgcalls' thread when the data channel is open: every field of the contract
# and no other. The counters of frames come from TdCall since the last report;
# with no state the report says so (height -1, lastBlock ""). seq counts the
# reports since the join. A report over 16 KiB, or with more than 100 senders,
# loses the senders decrypted longest ago first. Its values are numbers,
# strings and arrays of them; one that is not valid JSON is a bug of the
# counters and is not sent.
_E2E_CONTEXT_TAKE = """
    // pluma: the state report of the end-to-end encryption for the SFU
    // (task 094, PlumaE2EStatus v1 of ADR 0060 §5 of the server), from any
    // thread: tgcalls takes it when the data channel is open.
    public func plumaTakeStatusReport() -> String? {
        return self.state.with { callState -> String? in
            var report: [String: Any] = callState.state?.plumaTakeStatus() ?? [
                "height": -1,
                "lastBlock": "",
                "error": 0,
                "sendEpochs": [String](),
                "decryptEpochs": [String](),
                "unknownEpochs": [String](),
                "encrypted": 0,
                "encryptFailed": 0,
                "senders": [[String: Any]]()
            ]
            callState.plumaSeq += 1
            report["colibriClass"] = "PlumaE2EStatus"
            report["v"] = 1
            report["seq"] = callState.plumaSeq
            report["offset0"] = callState.plumaOffset0
            report["offset1"] = callState.plumaOffset1
            var senders = report["senders"] as? [[String: Any]] ?? []
            while true {
                report["senders"] = senders
                guard JSONSerialization.isValidJSONObject(report), let data = try? JSONSerialization.data(withJSONObject: report) else {
                    assertionFailure("the end-to-end state report is not JSON")
                    return nil
                }
                if data.count <= 16 * 1024 && senders.count <= 100 {
                    return String(data: data, encoding: .utf8)
                }
                guard let index = senders.indices.max(by: { (senders[$0]["lastOkMs"] as? Int ?? 0) < (senders[$1]["lastOkMs"] as? Int ?? 0) }) else {
                    return nil
                }
                senders.remove(at: index)
            }
        }
    }

"""
# TdCall's counters of the state report (PlumaE2EStatus v1, ADR 0060 §5 of
# the server): per sender what was decrypted and why not (tde2e's codes and
# messages: Call.cpp 285-470, Decrypt_UnknownEpoch and the "Message is too
# old" and "Message is already processed" of check_not_seen), the frames
# encrypted and not, the epochs of the open header (Call.cpp 383-440) of the
# frames sent, decrypted and refused for an unknown epoch, the code of the
# error that made the call fail and the hash of the last block. Counters and
# the epochs of received frames are since the last report, which takes them;
# the time of a sender's last decrypted frame stays, and so do the times the
# check of "nothing decrypted for 15 s" reads. TdCall is used under the lock
# of ConferenceCallE2EContext.state, encrypt and decrypt included
# (OngoingGroupCallEncryptionContextImpl), so the counters need none of their
# own.
_TD_BINDING_INCLUDES = """
// pluma: for the counters of the state report (task 094).
#include <algorithm>
#include <cstdio>
#include <map>
#include <string>
#include <vector>

#import <CommonCrypto/CommonDigest.h>
"""
_TD_BINDING_COUNTERS = """
// pluma: the counters of the state report of the end-to-end encryption
// (task 094): what one sender's packets came to since the last report, and
// when one of them was last decrypted.
struct PlumaSenderCounters {
    int64_t ok = 0;
    int64_t unknownEpoch = 0;
    int64_t tooOld = 0;
    int64_t duplicate = 0;
    int64_t failed = 0;
    double lastOkAt = 0.0;
};

static int64_t plumaSenderFrames(PlumaSenderCounters const &counters) {
    return counters.ok + counters.unknownEpoch + counters.tooOld + counters.duplicate + counters.failed;
}

// The first 8 bytes of a 32-byte hash, in hex.
static NSString *plumaHashPrefix(const uint8_t *hash) {
    return [NSString stringWithFormat:@"%02x%02x%02x%02x%02x%02x%02x%02x", hash[0], hash[1], hash[2], hash[3], hash[4], hash[5], hash[6], hash[7]];
}

// The hash of a block the server sent, in the form the server keeps it: the
// block as its author wrote it, whose first int32 is one less than in the form
// the server sends (Blockchain::from_server_to_local). It is tde2e's own hash of
// the block too (Block::calc_hash), so the server finds it among its blocks.
static NSString * _Nullable plumaBlockHashPrefix(NSData *serverBlock) {
    if (serverBlock.length < 4) {
        return nil;
    }
    NSMutableData *block = [serverBlock mutableCopy];
    int32_t magic = 0;
    memcpy(&magic, block.bytes, 4);
    magic -= 1;
    memcpy(block.mutableBytes, &magic, 4);
    uint8_t hash[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(block.bytes, (CC_LONG)block.length, hash);
    return plumaHashPrefix(hash);
}

// The open header of an encrypted packet after its open prefix: an int32
// with the number of epochs in its low byte, then 32 bytes of each epoch's
// hash (CallEncryption::encrypt of tde2e). Empty when the packet has none.
static std::string plumaEpochHeader(const uint8_t *data, size_t size, size_t offset) {
    if (offset > size || size - offset < 4) {
        return std::string();
    }
    uint32_t head = 0;
    memcpy(&head, data + offset, 4);
    size_t count = head & 0xff;
    if (count > 15 || size - offset - 4 < count * 32) {
        return std::string();
    }
    return std::string((const char *)data + offset, 4 + count * 32);
}

// The open header of a received packet: the length of its open prefix is in
// its last 4 bytes (CallEncryption::decrypt).
static std::string plumaReceivedEpochHeader(NSData *message) {
    if (message.length < 4) {
        return std::string();
    }
    const uint8_t *bytes = (const uint8_t *)message.bytes;
    uint32_t prefixLength = 0;
    memcpy(&prefixLength, bytes + message.length - 4, 4);
    return plumaEpochHeader(bytes, message.length - 4, prefixLength);
}

// The epochs of a header that are not among epochs yet, while there are
// fewer than limit.
static void plumaAddEpochs(std::vector<std::string> &epochs, size_t limit, std::string const &header) {
    for (size_t offset = 4; offset + 32 <= header.size() && epochs.size() < limit; offset += 32) {
        std::string hash = header.substr(offset, 32);
        if (std::find(epochs.begin(), epochs.end(), hash) == epochs.end()) {
            epochs.push_back(hash);
        }
    }
}

static NSArray<NSString *> *plumaEpochPrefixes(std::vector<std::string> const &epochs) {
    NSMutableArray<NSString *> *prefixes = [[NSMutableArray alloc] init];
    for (auto const &hash : epochs) {
        [prefixes addObject:plumaHashPrefix((const uint8_t *)hash.data())];
    }
    return prefixes;
}

// The code of the error that made the call fail (e2e_errors.h). Once a block
// fails, call_apply_block answers CallFailed with that failure in its message,
// "CALL_FAILED: [Error : <code> : ...]" (Call::get_status, the Error of
// e2e/utils.h; Status::print of tdutils); its code reads as tde2e reads any
// (to_error, utils.h).
static int plumaFailureCode(tde2e_api::Error const &error) {
    int code = 0;
    std::string::size_type failure = error.message.find("[Error : ");
    if (error.code != tde2e_api::ErrorCode::CallFailed || failure == std::string::npos
        || sscanf(error.message.c_str() + failure, "[Error : %d :", &code) != 1) {
        return (int)error.code;
    }
    if (tde2e_api::error_string(tde2e_api::ErrorCode(code)) == "UNKNOWN_ERROR") {
        return (int)tde2e_api::ErrorCode::UnknownError;
    }
    return code;
}

@interface TdCall () {
    std::map<int64_t, PlumaSenderCounters> _plumaSenders;
    int64_t _plumaEncrypted;
    int64_t _plumaEncryptFailed;
    int _plumaError;
    NSString *_plumaLastBlock;
    std::string _plumaSendHeader;
    NSArray<NSString *> *_plumaSendEpochs;
    std::vector<std::string> _plumaDecryptEpochs;
    std::vector<std::string> _plumaUnknownEpochs;
    double _plumaMadeAt;
    double _plumaLastDecryptedAt;
    double _plumaLastUndecryptableAt;
}
"""
_TD_BINDING_DECRYPT_OLD = """
    auto result = tde2e_api::call_decrypt(_callId, userId, 0, mappedMessage);
    if (!result.is_ok()) {
        return nil;
    }
    return [[NSData alloc] initWithBytes:result.value().data() length:result.value().size()];
"""
_TD_BINDING_DECRYPT = """
    auto result = tde2e_api::call_decrypt(_callId, userId, 0, mappedMessage);
    // pluma: counted for the state report (task 094). A sender keeps its entry
    // for the time of its last decrypted packet; at 1024 the senders with no
    // packet since the last report make room.
    auto counters = _plumaSenders.find(userId);
    if (counters == _plumaSenders.end()) {
        if (_plumaSenders.size() >= 1024) {
            for (auto it = _plumaSenders.begin(); it != _plumaSenders.end();) {
                if (plumaSenderFrames(it->second) == 0) {
                    it = _plumaSenders.erase(it);
                } else {
                    ++it;
                }
            }
        }
        if (_plumaSenders.size() < 1024) {
            counters = _plumaSenders.emplace(userId, PlumaSenderCounters()).first;
        }
    }
    double timestamp = CFAbsoluteTimeGetCurrent();
    if (!result.is_ok()) {
        std::string const &errorMessage = result.error().message;
        bool isUndecryptable = true;
        if (result.error().code == tde2e_api::ErrorCode::Decrypt_UnknownEpoch) {
            if (counters != _plumaSenders.end()) {
                counters->second.unknownEpoch += 1;
            }
            plumaAddEpochs(_plumaUnknownEpochs, 8, plumaReceivedEpochHeader(message));
        } else if (errorMessage.find("Message is too old") != std::string::npos) {
            isUndecryptable = false;
            if (counters != _plumaSenders.end()) {
                counters->second.tooOld += 1;
            }
        } else if (errorMessage.find("Message is already processed") != std::string::npos) {
            isUndecryptable = false;
            if (counters != _plumaSenders.end()) {
                counters->second.duplicate += 1;
            }
        } else if (counters != _plumaSenders.end()) {
            counters->second.failed += 1;
        }
        if (isUndecryptable) {
            _plumaLastUndecryptableAt = timestamp;
        }
        return nil;
    }
    if (counters != _plumaSenders.end()) {
        counters->second.ok += 1;
        counters->second.lastOkAt = timestamp;
    }
    _plumaLastDecryptedAt = timestamp;
    plumaAddEpochs(_plumaDecryptEpochs, 15, plumaReceivedEpochHeader(message));
    return [[NSData alloc] initWithBytes:result.value().data() length:result.value().size()];
}

// pluma: the state report since the last one (task 094, PlumaE2EStatus v1 of
// ADR 0060 §5 of the server): the counters of packets and the epochs of the
// received ones are taken and start over; the rest are current values. The
// senders are those with packets since the last report, by user id.
- (NSDictionary<NSString *, id> *)plumaTakeStatus {
    NSMutableDictionary<NSString *, id> *status = [[NSMutableDictionary alloc] init];
    auto height = tde2e_api::call_get_height(_callId);
    status[@"height"] = @(height.is_ok() ? height.value() : -1);
    status[@"lastBlock"] = (height.is_ok() && _plumaLastBlock != nil) ? _plumaLastBlock : @"";
    status[@"error"] = @(_plumaError);
    status[@"sendEpochs"] = _plumaSendEpochs ?: @[];
    status[@"decryptEpochs"] = plumaEpochPrefixes(_plumaDecryptEpochs);
    status[@"unknownEpochs"] = plumaEpochPrefixes(_plumaUnknownEpochs);
    status[@"encrypted"] = @(_plumaEncrypted);
    status[@"encryptFailed"] = @(_plumaEncryptFailed);
    double timestamp = CFAbsoluteTimeGetCurrent();
    NSMutableArray<NSDictionary<NSString *, id> *> *senders = [[NSMutableArray alloc] init];
    for (auto &it : _plumaSenders) {
        PlumaSenderCounters &counters = it.second;
        if (plumaSenderFrames(counters) == 0) {
            continue;
        }
        int64_t lastOkMs = counters.lastOkAt > 0.0 ? (int64_t)((timestamp - counters.lastOkAt) * 1000.0) : -1;
        [senders addObject:@{
            @"user": @(it.first),
            @"ok": @(counters.ok),
            @"unknownEpoch": @(counters.unknownEpoch),
            @"tooOld": @(counters.tooOld),
            @"duplicate": @(counters.duplicate),
            @"failed": @(counters.failed),
            @"lastOkMs": @(lastOkMs)
        }];
        counters.ok = 0;
        counters.unknownEpoch = 0;
        counters.tooOld = 0;
        counters.duplicate = 0;
        counters.failed = 0;
    }
    status[@"senders"] = senders;
    _plumaEncrypted = 0;
    _plumaEncryptFailed = 0;
    _plumaDecryptEpochs.clear();
    _plumaUnknownEpochs.clear();
    return status;
}

// pluma: the height of sub-chain 0 tde2e has applied, -1 after a failure (task 094).
- (int)plumaHeight {
    auto height = tde2e_api::call_get_height(_callId);
    return height.is_ok() ? height.value() : -1;
}

// pluma: packets came within the last window seconds that could not be
// decrypted, and none from anyone was for window seconds of this call's
// life: a reason to rejoin of the self-healing rule (task 094). Packets too
// old or already processed are neither.
- (bool)plumaDecryptionStalled:(double)window {
    double timestamp = CFAbsoluteTimeGetCurrent();
    if (timestamp - _plumaMadeAt < window || _plumaLastUndecryptableAt == 0.0 || timestamp - _plumaLastUndecryptableAt >= window) {
        return false;
    }
    return _plumaLastDecryptedAt == 0.0 || timestamp - _plumaLastDecryptedAt >= window;
"""
_TGCALLS_SEND_STATUS = """
    // pluma: the client's report of its end-to-end encryption for the SFU (task
    // 094, ADR 0060 §5 of the server), next to ReceiverVideoConstraints. The
    // report is taken only while the data channel is open, so one that cannot
    // go is not made and its counters go with the next; only a status report
    // goes.
    void sendE2EStatus(std::function<std::string()> const &takeStatus) {
        if (!_isDataChannelOpen) {
            return;
        }
        std::string status = takeStatus();
        if (status.empty()) {
            return;
        }
        std::string parsingError;
        auto json = json11::Json::parse(status, parsingError);
        if (!json.is_object() || json["colibriClass"].string_value() != "PlumaE2EStatus") {
            RTC_LOG(LS_WARNING) << "sendE2EStatus: not a status report";
            return;
        }
        _networkManager->perform([status](GroupNetworkManager *networkManager) {
            networkManager->sendDataChannelMessage(status);
        });
    }

"""
_TGCALLS_ADD_EVENT = """
void GroupInstanceCustomImpl::internal_addCustomNetworkEvent(bool isRemoteConnected) {
    _internal->perform([isRemoteConnected](GroupInstanceCustomInternal *internal) {
        internal->internal_addCustomNetworkEvent(isRemoteConnected);
    });
}
"""
_PROFILE_STREAM_OLD = (
    "            var credentialsPromise: Promise<GroupCallStreamCredentials>?\n"
    "            var canCreateStream = false\n"
    "            switch chatPeer {\n"
    "            case let .legacyGroup(group):\n"
    "                if case .creator = group.role {\n"
    "                    canCreateStream = true\n"
    "                }\n"
    "            case let .channel(channel):\n"
    "                if channel.hasPermission(.manageCalls) {\n"
    "                    canCreateStream = true\n"
    "                    credentialsPromise = Promise()\n"
    "                    credentialsPromise?.set(context.engine.calls.getGroupCallStreamCredentials(peerId: peerId, isLiveStream: false, revokePreviousCredentials: false) |> `catch` { _ -> Signal<GroupCallStreamCredentials, NoError> in return .never() })\n"
    "                }\n"
    "            default:\n"
    "                break\n"
    "            }\n"
    "            \n"
    "            if canCreateStream {\n"
    "                items.append(.action(ContextMenuActionItem(text: strongSelf.presentationData.strings.ChannelInfo_CreateExternalStream, icon: { theme in return generateTintedImage(image: UIImage(bundleImageName: \"Chat/Context Menu/VoiceChat\"), color: theme.contextMenu.primaryColor) }, action: { _, f in\n"
    "                    f(.dismissWithoutContent)\n"
    "                    \n"
    "                    self?.createExternalStream(credentialsPromise: credentialsPromise)\n"
    "                })))\n"
    "            }\n")
_PROFILE_V2_STREAM_OLD = (
    "            var canCreateStream = false\n"
    "            var credentialsPromise: Promise<GroupCallStreamCredentials>?\n"
    "            switch chatPeer {\n"
    "            case let .legacyGroup(group):\n"
    "                if case .creator = group.role {\n"
    "                    canCreateStream = true\n"
    "                }\n"
    "            case let .channel(channel):\n"
    "                if channel.hasPermission(.manageCalls) {\n"
    "                    canCreateStream = true\n"
    "                    let promise = Promise<GroupCallStreamCredentials>()\n"
    "                    promise.set(context.engine.calls.getGroupCallStreamCredentials(peerId: peerId, isLiveStream: false, revokePreviousCredentials: false) |> `catch` { _ -> Signal<GroupCallStreamCredentials, NoError> in\n"
    "                        return .never()\n"
    "                    })\n"
    "                    credentialsPromise = promise\n"
    "                }\n"
    "            default:\n"
    "                break\n"
    "            }\n"
    "            if canCreateStream {\n"
    "                items.append(.action(ContextMenuActionItem(text: strings.ChannelInfo_CreateExternalStream, icon: { theme in\n"
    "                    return generateTintedImage(image: UIImage(bundleImageName: \"Chat/Context Menu/VoiceChat\"), color: theme.contextMenu.primaryColor)\n"
    "                }, action: { [weak self] _, f in\n"
    "                    f(.dismissWithoutContent)\n"
    "                    guard let self, !self.environment.presentAccountFrozenInfoIfNeeded() else {\n"
    "                        return\n"
    "                    }\n"
    "                    self.environment.push(CreateExternalMediaStreamScreen(context: context, peerId: peerId, credentialsPromise: credentialsPromise, mode: .create(liveStream: false)))\n"
    "                })))\n"
    "            }\n")
_STREAM_KEY_OLD = (
    "                        let credentialsPromise = Promise<GroupCallStreamCredentials>()\n"
    "                        credentialsPromise.set(call.accountContext.engine.calls.getGroupCallStreamCredentials(peerId: peerId, isLiveStream: false, revokePreviousCredentials: false) |> `catch` { _ -> Signal<GroupCallStreamCredentials, NoError> in return .never() })\n"
    "                        \n"
    "                        items.append(.action(ContextMenuActionItem(id: nil, text: presentationData.strings.LiveStream_ViewCredentials, textColor: .primary, textLayout: .singleLine, textFont: .regular, badge: nil, icon: { theme in\n"
    "                            return generateTintedImage(image: UIImage(bundleImageName: \"Chat/Context Menu/Info\"), color: theme.contextMenu.primaryColor, backgroundColor: nil)\n"
    "                        }, action: { [weak call, weak controller] _, a in\n"
    "                            guard let call = call, let controller = controller else {\n"
    "                                return\n"
    "                            }\n"
    "                            \n"
    "                            controller.push(CreateExternalMediaStreamScreen(context: call.accountContext, peerId: peerId, credentialsPromise: credentialsPromise, mode: .view))\n"
    "                            \n"
    "                            a(.default)\n"
    "                        })))\n")


_REMOVE_KICK = ("                    self.synchronizeRemovedParticipantsDisposable = (engine.calls.removeGroupCallBlockchainParticipants("
                "callId: callId, accessHash: accessHash, mode: .kick, participantIds: pendingKickPeers.map { $0.id._internalGetInt64Value() }, "
                "block: removeBlock)\n")
_REMOVE_CLEANUP = ("                    return engine.calls.removeGroupCallBlockchainParticipants(callId: callId, accessHash: accessHash, "
                   "mode: .cleanup, participantIds: removedPeerIds, block: removeBlock)\n")
_REMOVE_RESULT = """\
                    |> map { result -> Bool in
                        switch result {
                        case .success:
                            return true
                        case .pollBlocksAndRetry:
                            return false
                        }
                    }
"""
_REMOVE_RESULT_FORBIDDEN = """\
                    |> map { result -> Bool in
                        switch result {
                        case .success:
                            return true
                        case .pollBlocksAndRetry:
                            return false
                        case .forbidden:
                            // pluma: a write the server forbids is a reason to rejoin (task 094).
                            isFailed.set(true)
                            return false
                        }
                    }
"""
_SEND_BROADCAST_OLD = """\
func _internal_sendConferenceCallBroadcast(account: Account, callId: Int64, accessHash: Int64, block: Data) -> Signal<Never, NoError> {
    return account.network.request(Api.functions.phone.sendConferenceCallBroadcast(call: .inputGroupCall(.init(id: callId, accessHash: accessHash)), block: Buffer(data: block)))
    |> retry(retryOnError: { _ in
        return true
    }, delayIncrement: 0.1, maxDelay: 1.0, maxRetries: 5, onQueue: Queue.concurrentDefaultQueue())
    |> map(Optional.init)
    |> `catch` { error -> Signal<Api.Updates?, NoError> in
        return .single(nil)
    }
    |> mapToSignal { result -> Signal<Never, NoError> in
        guard let result = result else {
            return .complete()
        }
        account.stateManager.addUpdates(result)

        return .complete()
    }
}
"""
_SEND_BROADCAST = """\
// pluma: true when the server forbids the write (GROUPCALL_FORBIDDEN), which
// is not tried again: a reason to rejoin of the self-healing rule (task 094).
func _internal_sendConferenceCallBroadcast(account: Account, callId: Int64, accessHash: Int64, block: Data) -> Signal<Bool, NoError> {
    return account.network.request(Api.functions.phone.sendConferenceCallBroadcast(call: .inputGroupCall(.init(id: callId, accessHash: accessHash)), block: Buffer(data: block)))
    |> retry(retryOnError: { error in
        return error.errorDescription != "GROUPCALL_FORBIDDEN"
    }, delayIncrement: 0.1, maxDelay: 1.0, maxRetries: 5, onQueue: Queue.concurrentDefaultQueue())
    |> map { result -> Bool in
        account.stateManager.addUpdates(result)
        return false
    }
    |> `catch` { error -> Signal<Bool, NoError> in
        return .single(error.errorDescription == "GROUPCALL_FORBIDDEN")
    }
}
"""
# The join of a group call (GroupCalls.swift 655-968): it reads the last block
# of sub-chain 0, builds its own on it and joins; CONF_WRITE_CHAIN_INVALID
# (another block took that height) makes the whole of it start over with a
# new read (.restart, 746-747, 963-966), with no cap upstream.
_JOIN_ERROR_OLD = "    enum InternalJoinError {\n        case error(JoinGroupCallError)\n        case restart\n    }\n"
_JOIN_LAST_BLOCK_OLD = "            guard let block = result.blocks.last else {\n                return generateE2E(nil)\n            }\n"
_JOIN_START_OLD = "    |> mapToSignal { e2eData -> Signal<JoinGroupCallResult, InternalJoinError> in\n"
_JOIN_RESTART_OLD = "    return signal |> restartOrMapError { error in\n        switch error {\n        case .restart:\n            return .restart\n"
_CHAIN_RETRIES = """
    // pluma: the caps on the joins CONF_WRITE_CHAIN_INVALID repeats (ADR 0060 §5, task 094).
    // A refusal counts toward 10 in a row only when the last block is the same after it:
    // the chain stands, so the refusal is no race. While the chain moves, as when every
    // member joins again at once after a restart of the SFU and one join a round goes
    // through, the join goes on, but for 100 joins at most (conference_call_size_limit).
    // Then it is the error of a join. The counts are of this join: the call makes the
    // signal anew for each (PresentationGroupCall.swift 2093).
    struct PlumaChainRetries {
        var joins = 0
        var stalled = 0
        var block: Data?
        var refused = false
    }
    let plumaChainStalledLimit = 10
    let plumaChainJoinsLimit = 100
    let plumaChainRetries = Atomic<PlumaChainRetries>(value: PlumaChainRetries())
"""
_CHAIN_RETRIES_POLLED = """
// pluma: the last block after a refused join, the same or another (task 094).
let lastBlock = result.blocks.last
let _ = plumaChainRetries.modify { value in
    var value = value
    if value.refused {
        value.stalled = value.block == lastBlock ? value.stalled + 1 : 0
        value.refused = false
    }
    value.block = lastBlock
    return value
}
"""
_CHAIN_RETRIES_STOOD = """
// pluma: the chain stood through 10 refused joins in a row: the error of a join (task 094).
if plumaChainRetries.with({ $0.stalled >= plumaChainStalledLimit }) {
    return .fail(.error(.generic))
}
"""
_JOIN_RESTART = src(" " * 4, """
    return signal |> restartOrMapError { error -> RestartOrMapErrorCondition<JoinGroupCallError> in
        switch error {
        case .restart:
            // pluma: the join goes again on the last block, 100 joins at most (task 094).
            let joins = plumaChainRetries.modify { value in
                var value = value
                value.joins += 1
                value.refused = true
                return value
            }.joins
            if joins >= plumaChainJoinsLimit {
                return .error(.generic)
            }
            return .restart
""")


VIDEO_CHAT_MORE_MENU = "submodules/TelegramCallsUI/Sources/VideoChatScreenMoreMenu.swift"
# The entries that start a recording, as (file, the first lines of the
# branch, its last, what is left in its place, what the branch must hold).
_NO_RECORDING = "no entry to start a recording (task 094): the server does not record a call"
RECORDING_STARTS = (
    (VIDEO_CHAT_MORE_MENU,
     "            } else {\n"
     "                let text: String\n"
     "                if case let .channel(channel) = peer, case .broadcast = channel.info {\n"
     "                    text = environment.strings.LiveStream_StartRecording\n",
     "                    })))\n                }\n            }\n",
     "            }\n            // pluma: " + _NO_RECORDING + "\n"
     "            // (phone.toggleGroupCallRecord); end to end it would have nothing to record.\n",
     ("VoiceChatRecordingSetupController(", "groupCall.setShouldBeRecording(true, ")),
    (MEDIA_STREAM,
     "                        } else {\n"
     "                            let text = presentationData.strings.LiveStream_StartRecording\n",
     "                                controller.present(editController, in: .window(.root))\n"
     "                            })))\n                        }\n",
     "                        }\n                        // pluma: " + _NO_RECORDING + ".\n",
     ("call.setShouldBeRecording(true, ",)),
)
RECORDING_START = re.compile(r"strings\.(?:VoiceChat|LiveStream)_StartRecording\b|setShouldBeRecording\(true\b")


def group_call_edits():
    """The edits of the end-to-end group calls, RTMP and live stories, as
    (file, upstream's text, Pluma's)."""
    return (
        # Every group call gets a key: one this client schedules ...
        (CALL_MANAGER,
         "                        let call = PresentationGroupCallImpl(\n"
         "                            accountContext: accountContext,\n"
         "                            audioSession: self.audioSession,\n"
         "                            callKitIntegration: nil,\n"
         "                            getDeviceAccessData: self.getDeviceAccessData,\n"
         "                            initialCall: nil,\n",
         src(" " * 24, _GROUP_CALL_KEY)
         + "                        let call = PresentationGroupCallImpl(\n"
           "                            accountContext: accountContext,\n"
           "                            audioSession: self.audioSession,\n"
           "                            callKitIntegration: nil,\n"
           "                            getDeviceAccessData: self.getDeviceAccessData,\n"
           "                            initialCall: nil,\n"),
        (CALL_MANAGER,
         "                            joinAsPeerId: nil,\n                            isStream: false,\n"
         "                            streamPeerId: nil,\n                            keyPair: nil,\n",
         "                            joinAsPeerId: nil,\n                            isStream: false,\n"
         "                            streamPeerId: nil,\n                            keyPair: keyPair, // pluma: task 094\n"),
        # ... and one the manager joins, as oneself.
        (CALL_MANAGER,
         "        let call = PresentationGroupCallImpl(\n"
         "            accountContext: accountContext,\n"
         "            audioSession: self.audioSession,\n"
         "            callKitIntegration: nil,\n"
         "            getDeviceAccessData: self.getDeviceAccessData,\n"
         "            initialCall: (initialCall, .id(id: initialCall.id, accessHash: initialCall.accessHash)),\n",
         src(" " * 8, _GROUP_CALL_KEY)
         + "        let call = PresentationGroupCallImpl(\n"
           "            accountContext: accountContext,\n"
           "            audioSession: self.audioSession,\n"
           "            callKitIntegration: nil,\n"
           "            getDeviceAccessData: self.getDeviceAccessData,\n"
           "            initialCall: (initialCall, .id(id: initialCall.id, accessHash: initialCall.accessHash)),\n"),
        (CALL_MANAGER,
         "            joinAsPeerId: joinAsPeerId,\n            isStream: initialCall.isStream ?? false,\n"
         "            streamPeerId: nil,\n            keyPair: nil,\n",
         "            joinAsPeerId: nil, // pluma: a group call is joined as oneself only (task 094)\n"
         "            isStream: initialCall.isStream ?? false,\n"
         "            streamPeerId: nil,\n            keyPair: keyPair,\n"),
        # The call keeps its key and its context where both can change.
        (GROUP_CALL, "    private let keyPair: TelegramKeyPair?\n",
         "    private var keyPair: TelegramKeyPair? // pluma: a new one for a rejoin after a failure of the end-to-end state (task 094)\n"),
        (GROUP_CALL, "    private let e2eContext: ConferenceCallE2EContext?\n",
         "    private var e2eContext: ConferenceCallE2EContext? // pluma: made by schedule() for a call this client schedules (task 094)\n"),
        (GROUP_CALL, "    private var isFailedEventDisposable: Disposable?\n",
         "    private var isFailedEventDisposable: Disposable?\n"
         "    private var plumaE2EStatusDisposable: Disposable? // pluma: task 094\n"
         "    private var plumaE2ERejoinTimestamps: [Double] = [] // pluma: task 094\n"
         "    private var plumaE2ERejoinScheduled = false // pluma: task 094\n"),
        (GROUP_CALL,
         "    public var e2eEncryptionKeyHash: Signal<Data?, NoError> {\n"
         "        return self.e2eContext?.e2eEncryptionKeyHash ?? .single(nil)\n    }\n",
         src(" " * 4, """
             public var e2eEncryptionKeyHash: Signal<Data?, NoError> {
                 if let e2eContext = self.e2eContext {
                     return e2eContext.e2eEncryptionKeyHash
                 }
                 // pluma: a call this client schedules gets its end-to-end context once the server has made it (task 094).
                 return self.plumaScheduledE2EContext.get()
                 |> take(1)
                 |> mapToSignal { e2eContext -> Signal<Data?, NoError> in
                     return e2eContext.e2eEncryptionKeyHash
                 }
             }
             private let plumaScheduledE2EContext = Promise<ConferenceCallE2EContext>() // pluma: task 094
         """)),
        (GROUP_CALL, src(" " * 8, _E2E_CONTEXT_INIT_OLD),
         src(" " * 8, """
             if let keyPair, let initialCall {
                 // pluma: the same context as schedule() makes for a call this client schedules (task 094).
                 self.e2eContext = PresentationGroupCallImpl.plumaMakeE2EContext(accountContext: accountContext, callId: initialCall.description.id, accessHash: initialCall.description.accessHash, reference: initialCall.reference, keyPair: keyPair)
             } else {
         """)),
        # No screen from the broadcast extension's engine. The branch goes
        # whole: a constant condition would leave code that is never run,
        # which Swift warns about, and the module builds with
        # -warnings-as-errors. The in-app capture of iOS 27 stays: its frames go
        # out of the app's own engine too.
        (GROUP_CALL,
         "        var useIPCContext = false\n"
         "        if let data = appConfiguration.data, let value = data[\"ios_use_inprocess_screencast\"] as? Double {\n"
         "            useIPCContext = value != 0.0\n        }\n"
         "\n"
         "        let embeddedBroadcastImplementationTypePath = ",
         src(" " * 8, """
             // pluma: the screen goes out of the app's own engine, which encrypts it end to end, not the broadcast
             // extension's, which does not, whatever ios_use_inprocess_screencast says (task 094). "legacy" tells the
             // extension to hand its frames to the app (BroadcastUploadExtension.swift 339-351).
         """)
         + "        let embeddedBroadcastImplementationTypePath = "),
        (GROUP_CALL,
         "        } else if useIPCContext {\n"
         "            screencastIPCContext = ScreencastEmbeddedIPCContext(basePath: self.accountContext.sharedContext.basePath)\n"
         "            let _ = try? \"ipc\".write(toFile: embeddedBroadcastImplementationTypePath, atomically: true, encoding: .utf8)\n"
         "        } else {\n"
         "            screencastIPCContext = ScreencastInProcessIPCContext(source: IpcScreencastFrameSource(",
         "        } else {\n"
         "            // pluma: never the broadcast extension's engine (task 094).\n"
         "            screencastIPCContext = ScreencastInProcessIPCContext(source: IpcScreencastFrameSource("),
        # The engine Pluma's SFU was built with and tested on, which carries the
        # state report. 13.5 makes the other one, on a PeerConnection, its
        # default; it has no report and has not joined the SFU.
        (GROUP_CALL_ENGINE,
         "        if isStream {\n"
         "            return GroupCallEngineSelection(usesReferenceEngine: false, sendsScreenAsCamera: false)\n"
         "        }\n"
         "        return GroupCallEngineSelection(\n"
         "            usesReferenceEngine: debugScreenAsCamera || !(debugCustomEngine || appConfigCustomEngine),\n"
         "            sendsScreenAsCamera: debugScreenAsCamera,\n"
         "            allowsAv1ScreenSharing: debugAv1ScreenSharing\n"
         "        )\n",
         src(" " * 8, """
             // pluma: always the custom engine: it reports the state of the call's encryption to the SFU (task 094).
             return GroupCallEngineSelection(usesReferenceEngine: false, sendsScreenAsCamera: false)
         """)),
        # No frame goes unencrypted.
        (GROUP_CALL,
         "                    } else if self.isConference {\n"
         "                        // Prevent non-encrypted conference calls\n",
         "                    } else {\n"
         "                        // pluma: no group call goes unencrypted (task 094); with no end-to-end context its frames are dropped.\n"),
        (GROUP_CALL_SCREENCAST,
         "            } else if self.isConference {\n"
         "                // Prevent non-encrypted conference calls\n",
         "            } else {\n"
         "                // pluma: no group call goes unencrypted (task 094); with no end-to-end context its frames are dropped.\n"),
        (GROUP_CALL_SCREENCAST, "    private let e2eContext: ConferenceCallE2EContext?\n",
         "    var e2eContext: ConferenceCallE2EContext? // pluma: set by schedule() for a call this client schedules (task 094)\n"),
        # The block of the join is the account's own, as the context.
        (GROUP_CALL, "                        let userId = self.joinAsPeerId.id._internalGetInt64Value()\n",
         "                        let userId = self.accountContext.account.peerId.id._internalGetInt64Value() // pluma: as the end-to-end context's (task 094)\n"),
        # The state report, once the engine is there.
        (GROUP_CALL, "                self.genericCallContext = genericCallContext\n                self.stateVersionValue += 1\n",
         "                self.genericCallContext = genericCallContext\n                self.stateVersionValue += 1\n"
         "                self.plumaForwardE2EStatus() // pluma: task 094\n"),
        # A failure of the end-to-end state rejoins.
        (GROUP_CALL, src(" " * 16, _FAILED_OLD),
         src(" " * 16, _FAILED_OLD.replace(
             "    let _ = self.leave(terminateIfPossible: false).startStandalone()\n",
             "    self.plumaRejoinAfterE2EFailure() // pluma: upstream leaves the call (task 094)\n"))),
        # The context of a call this client schedules.
        (GROUP_CALL, src(" " * 8, _SCHEDULED_OLD),
         src(" " * 8, _SCHEDULED_OLD.replace("        self.updateSessionState(", _SCHEDULED_CONTEXT + "        self.updateSessionState("))),
        # Nobody else to join as.
        (GROUP_CALL,
         "    public func reconnect(as peerId: EnginePeer.Id) {\n        if peerId == self.joinAsPeerId {\n",
         "    public func reconnect(as peerId: EnginePeer.Id) {\n"
         "        // pluma: a group call is joined as oneself only (task 094).\n"
         "        if peerId == self.joinAsPeerId || peerId != self.accountContext.account.peerId {\n"),
        (ENGINE_CALLS,
         "            return _internal_cachedGroupCallDisplayAsAvailablePeers(account: self.account, peerId: peerId)\n",
         "            // pluma: a group call is joined as oneself only (task 094): its end-to-end chain\n"
         "            // holds the account's own key, and the server refuses another join_as.\n"
         "            return .single([])\n"),
        (GROUP_CALL, "    public func reconnect(with invite: String) {\n",
         src(" " * 4, _MAKE_E2E_CONTEXT) + "\n    public func reconnect(with invite: String) {\n"),
        (GROUP_CALL, "        self.participantsContextStateDisposable.dispose()\n        self.isFailedEventDisposable?.dispose()\n    }\n",
         "        self.participantsContextStateDisposable.dispose()\n        self.isFailedEventDisposable?.dispose()\n"
         "        self.plumaE2EStatusDisposable?.dispose() // pluma: task 094\n    }\n"),
        (GROUP_CALL,
         "    func decrypt(message: Data, userId: Int64) -> Data? {\n"
         "        return self.call.decrypt(message, userId: userId)\n    }\n",
         "    func decrypt(message: Data, userId: Int64) -> Data? {\n"
         "        return self.call.decrypt(message, userId: userId)\n    }\n\n"
         "    // pluma: the state report and the checks of the self-healing rule (task 094).\n"
         "    func plumaTakeStatus() -> [String: Any] {\n        return self.call.plumaTakeStatus()\n    }\n\n"
         "    func plumaHeight() -> Int {\n        return Int(self.call.plumaHeight())\n    }\n\n"
         "    func plumaDecryptionStalled(window: Double) -> Bool {\n        return self.call.plumaDecryptionStalled(window)\n    }\n"),
        # The emoji of the key in every group call.
        (VIDEO_CHAT_SCREEN,
         "            if isConference {\n                if !isLandscape {\n                    navigationHeight -= 2.0\n",
         src(" " * 12, """
             // pluma: every group call is end-to-end (task 094); the emoji of its key show in each, as in a conference.
             var showsEncryptionKey = isConference
             if case .group = self.currentCall {
                 showsEncryptionKey = true
             }
             if showsEncryptionKey {
                 if !isLandscape {
                     navigationHeight -= 2.0
         """)),
        # The context: its report, its new start, a state that cannot be made.
        (E2E_CONTEXT,
         "    func decrypt(message: Data, userId: Int64) -> Data?\n}\n",
         "    func decrypt(message: Data, userId: Int64) -> Data?\n\n"
         "    // pluma: the state report of the end-to-end encryption and the checks of the\n"
         "    // self-healing rule (task 094).\n"
         "    func plumaTakeStatus() -> [String: Any]\n"
         "    func plumaHeight() -> Int\n"
         "    func plumaDecryptionStalled(window: Double) -> Bool\n}\n"),
        (E2E_CONTEXT, "        private let keyPair: TelegramKeyPair\n",
         "        private var keyPair: TelegramKeyPair // pluma: a new one by reset(keyPair:) (task 094)\n"
         "        let statusReportPipe = ValuePipe<Void>() // pluma: task 094\n"
         "        private var plumaStatusTimer: Foundation.Timer? // pluma: task 094\n"
         "        private var plumaChainTimer: Foundation.Timer? // pluma: task 094\n"
         "        private var plumaServerOffset0: Int? // pluma: task 094\n"
         "        private var plumaBehindSince: (since: Double, height: Int)? // pluma: task 094\n"),
        (E2E_CONTEXT,
         "            self.synchronizeRemovedParticipantsTimer?.invalidate()\n        }\n\n"
         "        func begin(initialState: JoinGroupCallResult.E2EState?) {\n",
         "            self.synchronizeRemovedParticipantsTimer?.invalidate()\n"
         "            self.plumaStatusTimer?.invalidate() // pluma: task 094\n"
         "            self.plumaChainTimer?.invalidate() // pluma: task 094\n        }\n\n"
         "        func begin(initialState: JoinGroupCallResult.E2EState?) {\n"
         "            self.plumaBegin() // pluma: the state report and the checks of the chain (task 094)\n"),
        # The next_offset of sub-chain 0 the server has: the join's, a push's,
        # a poll's.
        (E2E_CONTEXT, "                self.e2ePoll0Offset = initialState.subChain0.offset\n",
         "                self.e2ePoll0Offset = initialState.subChain0.offset\n"
         "                self.plumaServerHas(nextOffset: initialState.subChain0.offset) // pluma: task 094\n"),
        (E2E_CONTEXT, "            let updateBaseOffset = nextOffset - blocks.count\n",
         "            let updateBaseOffset = nextOffset - blocks.count\n"
         "            if subChainId == 0 {\n                self.plumaServerHas(nextOffset: nextOffset) // pluma: task 094\n            }\n"),
        (E2E_CONTEXT,
         "                    if subChainId == 0 {\n"
         "                        if let e2ePoll0Offset = self.e2ePoll0Offset, e2ePoll0Offset < result.nextOffset {\n",
         "                    if subChainId == 0 {\n"
         "                        self.plumaServerHas(nextOffset: result.nextOffset) // pluma: task 094\n"
         "                        if let e2ePoll0Offset = self.e2ePoll0Offset, e2ePoll0Offset < result.nextOffset {\n"),
        # What the report needs of the state, under its lock.
        (E2E_CONTEXT, "        public var pendingIncomingBroadcastBlocks: [Data] = []\n",
         "        public var pendingIncomingBroadcastBlocks: [Data] = []\n"
         "        // pluma: the number of the last state report since the join, and the next\n"
         "        // blocks the client polls for, for the report (task 094).\n"
         "        public var plumaSeq: Int = 0\n"
         "        public var plumaOffset0: Int = -1\n"
         "        public var plumaOffset1: Int = -1\n"),
        # A write to the chain the server forbids is a reason to rejoin.
        (E2E_CONTEXT,
         "                let _ = self.engine.calls.sendConferenceCallBroadcast(callId: self.callId, accessHash: self.accessHash, block: outBlock).startStandalone()\n",
         src(" " * 16, """
             // pluma: a write the server forbids (GROUPCALL_FORBIDDEN) is a reason to rejoin (task 094).
             let isFailed = self.isFailed
             let _ = self.engine.calls.sendConferenceCallBroadcast(callId: self.callId, accessHash: self.accessHash, block: outBlock).startStandalone(next: { isForbidden in
                 if isForbidden {
                     isFailed.set(true)
                 }
             })
         """)),
        (E2E_CONTEXT, "            let accountPeerId = engine.account.peerId\n",
         "            let accountPeerId = engine.account.peerId\n"
         "            let isFailed = self.isFailed // pluma: task 094\n"),
        (E2E_CONTEXT, _REMOVE_KICK + _REMOVE_RESULT, _REMOVE_KICK + _REMOVE_RESULT_FORBIDDEN),
        (E2E_CONTEXT, _REMOVE_CLEANUP + _REMOVE_RESULT, _REMOVE_CLEANUP + _REMOVE_RESULT_FORBIDDEN),
        (ENGINE_GROUP_CALLS, "public enum RemoveGroupCallBlockchainParticipantsResult {\n    case success\n    case pollBlocksAndRetry\n",
         "public enum RemoveGroupCallBlockchainParticipantsResult {\n    case success\n    case pollBlocksAndRetry\n"
         "    case forbidden // pluma: GROUPCALL_FORBIDDEN, a reason to rejoin (task 094)\n"),
        (ENGINE_GROUP_CALLS,
         "    |> `catch` { _ -> Signal<RemoveGroupCallBlockchainParticipantsResult, NoError> in\n"
         "        return .single(.pollBlocksAndRetry)\n    }\n",
         "    |> `catch` { error -> Signal<RemoveGroupCallBlockchainParticipantsResult, NoError> in\n"
         "        // pluma: the server forbids this client to write to the chain (task 094).\n"
         "        if error.errorDescription == \"GROUPCALL_FORBIDDEN\" {\n            return .single(.forbidden)\n        }\n"
         "        return .single(.pollBlocksAndRetry)\n    }\n"),
        (ENGINE_GROUP_CALLS, _SEND_BROADCAST_OLD, _SEND_BROADCAST),
        # A join CONF_WRITE_CHAIN_INVALID refuses goes again, within the caps.
        (ENGINE_GROUP_CALLS, _JOIN_ERROR_OLD, _JOIN_ERROR_OLD + "    \n" + src(" " * 4, _CHAIN_RETRIES)),
        (ENGINE_GROUP_CALLS, _JOIN_LAST_BLOCK_OLD, src(" " * 12, _CHAIN_RETRIES_POLLED) + _JOIN_LAST_BLOCK_OLD),
        (ENGINE_GROUP_CALLS, _JOIN_START_OLD, _JOIN_START_OLD + src(" " * 8, _CHAIN_RETRIES_STOOD)),
        (ENGINE_GROUP_CALLS, _JOIN_RESTART_OLD, _JOIN_RESTART),
        (ENGINE_CALLS,
         "        public func sendConferenceCallBroadcast(callId: Int64, accessHash: Int64, block: Data) -> Signal<Never, NoError> {\n",
         "        // pluma: true when the server forbids the write (task 094).\n"
         "        public func sendConferenceCallBroadcast(callId: Int64, accessHash: Int64, block: Data) -> Signal<Bool, NoError> {\n"),
        (E2E_CONTEXT,
         "                        guard let state = initializeState(keyPair, userId, block) else {\n"
         "                            return ([], Data(), [], [:], false)\n                        }\n",
         "                        guard let state = initializeState(keyPair, userId, block) else {\n"
         "                            // pluma: a failure, as a block that does not apply; upstream stays without a state (task 094).\n"
         "                            return ([], Data(), [], [:], true)\n                        }\n"),
        (E2E_CONTEXT, "        func kickPeer(id: EnginePeer.Id) {\n",
         src(" " * 8, _E2E_CONTEXT_RESET) + "\n        func kickPeer(id: EnginePeer.Id) {\n"),
        (E2E_CONTEXT, "    public func begin(initialState: JoinGroupCallResult.E2EState?) {\n",
         src(" " * 4, """
             // pluma: every 5 s from the join on, a state report is due (task 094).
             public var plumaStatusReportRequests: Signal<Void, NoError> {
                 return self.impl.signalWith { impl, subscriber in
                     return impl.statusReportPipe.signal().start(next: subscriber.putNext)
                 }
             }

             // pluma: a new start with a new key, for a rejoin of the self-healing rule (task 094).
             public func reset(keyPair: TelegramKeyPair) {
                 self.impl.with { impl in
                     impl.reset(keyPair: keyPair)
                 }
             }

         """) + "\n" + src(" " * 4, _E2E_CONTEXT_TAKE) + "\n    public func begin(initialState: JoinGroupCallResult.E2EState?) {\n"),
        # The report through the engine to the data channel.
        (GROUP_CALL_CONTEXT,
         "        func addExternalAudioData(data: Data) {\n            self.context.addExternalAudioData(data)\n        }\n",
         "        func addExternalAudioData(data: Data) {\n            self.context.addExternalAudioData(data)\n        }\n\n"
         "        // pluma: task 094\n"
         "        func sendE2EStatus(_ takeStatus: @escaping () -> String?) {\n            self.context.sendE2EStatus(takeStatus)\n        }\n"),
        (GROUP_CALL_CONTEXT,
         "    public func addExternalAudioData(data: Data) {\n        self.impl.with { impl in\n"
         "            impl.addExternalAudioData(data: data)\n        }\n    }\n",
         "    public func addExternalAudioData(data: Data) {\n        self.impl.with { impl in\n"
         "            impl.addExternalAudioData(data: data)\n        }\n    }\n\n"
         "    // pluma: the state report of the end-to-end encryption, for the SFU over the data channel (task 094).\n"
         "    // tgcalls calls takeStatus on its thread, and only while the channel is open.\n"
         "    public func sendE2EStatus(_ takeStatus: @escaping () -> String?) {\n        self.impl.with { impl in\n"
         "            impl.sendE2EStatus(takeStatus)\n        }\n    }\n"),
        (CALL_CONTEXT_HEADER,
         "- (void)getStats:(void (^ _Nonnull)(OngoingGroupCallStats * _Nonnull))completion;\n",
         "- (void)sendE2EStatus:(NSString * _Nullable (^ _Nonnull)(void))takeStatus; // pluma: task 094\n\n"
         "- (void)getStats:(void (^ _Nonnull)(OngoingGroupCallStats * _Nonnull))completion;\n"),
        (CALL_CONTEXT,
         "- (void)getStats:(void (^ _Nonnull)(OngoingGroupCallStats * _Nonnull))completion {\n",
         "// pluma: the state report of the end-to-end encryption, for the SFU (task 094).\n"
         "- (void)sendE2EStatus:(NSString * _Nullable (^ _Nonnull)(void))takeStatus {\n    if (_instance) {\n"
         "        _instance->sendE2EStatus([takeStatus]() -> std::string {\n"
         "            NSString *status = takeStatus();\n"
         "            return status != nil ? std::string(status.UTF8String ?: \"\") : std::string();\n"
         "        });\n    }\n}\n\n"
         "- (void)getStats:(void (^ _Nonnull)(OngoingGroupCallStats * _Nonnull))completion {\n"),
        (GROUP_INSTANCE, "    virtual void internal_addCustomNetworkEvent(bool isRemoteConnected) = 0;\n",
         "    virtual void internal_addCustomNetworkEvent(bool isRemoteConnected) = 0;\n"
         "    // pluma: the state report of the end-to-end encryption for the SFU (task 094); an engine\n"
         "    // with no data channel to it has nothing to send it over.\n"
         "    virtual void sendE2EStatus(std::function<std::string()> const &) {}\n"),
        (GROUP_INSTANCE_CUSTOM_HEADER, "    void internal_addCustomNetworkEvent(bool isRemoteConnected);\n",
         "    void internal_addCustomNetworkEvent(bool isRemoteConnected);\n"
         "    void sendE2EStatus(std::function<std::string()> const &takeStatus); // pluma: task 094\n"),
        (GROUP_INSTANCE_CUSTOM, "    void internal_addCustomNetworkEvent(bool isRemoteConnected) {\n",
         src(" " * 4, _TGCALLS_SEND_STATUS) + "\n    void internal_addCustomNetworkEvent(bool isRemoteConnected) {\n"),
        (GROUP_INSTANCE_CUSTOM, src("", _TGCALLS_ADD_EVENT),
         src("", _TGCALLS_ADD_EVENT) + "\n" + src("", """
             // pluma: task 094
             void GroupInstanceCustomImpl::sendE2EStatus(std::function<std::string()> const &takeStatus) {
                 _internal->perform([takeStatus](GroupInstanceCustomInternal *internal) {
                     internal->sendE2EStatus(takeStatus);
                 });
             }
         """)),
        # TdCall counts.
        (TD_BINDING, "#include <td/e2e/e2e_api.h>\n",
         "#include <td/e2e/e2e_api.h>\n" + src("", _TD_BINDING_INCLUDES)),
        (TD_BINDING, "@interface TdCall ()\n\n@property (nonatomic, strong) TdKeyPair *keyPair;\n",
         src("", _TD_BINDING_COUNTERS) + "\n@property (nonatomic, strong) TdKeyPair *keyPair;\n"),
        (TD_BINDING, "        _callId = callId;\n        _keyPair = keyPair;\n",
         "        _callId = callId;\n        _keyPair = keyPair;\n"
         "        _plumaMadeAt = CFAbsoluteTimeGetCurrent(); // pluma: task 094\n"),
        (TD_BINDING, "    return [[TdCall alloc] initWithId:call.value() keyPair: keyPair];\n",
         "    TdCall *result = [[TdCall alloc] initWithId:call.value() keyPair: keyPair];\n"
         "    result->_plumaLastBlock = plumaBlockHashPrefix(latestBlock); // pluma: task 094\n"
         "    return result;\n"),
        (TD_BINDING,
         "    auto result = tde2e_api::call_apply_block(_callId, mappedBlock);\n"
         "    if (!result.is_ok()) {\n        return false;\n    }\n    return true;\n",
         "    auto result = tde2e_api::call_apply_block(_callId, mappedBlock);\n"
         "    if (!result.is_ok()) {\n"
         "        // pluma: the error that made the call fail, for the state report (task 094).\n"
         "        if (_plumaError == 0) {\n            _plumaError = plumaFailureCode(result.error());\n        }\n"
         "        return false;\n    }\n"
         "    _plumaLastBlock = plumaBlockHashPrefix(block); // pluma: task 094\n"
         "    return true;\n"),
        (TD_BINDING,
         "    auto result = tde2e_api::call_encrypt(_callId, channelId, mappedMessage, (size_t)plaintextPrefixLength);\n"
         "    if (!result.is_ok()) {\n        return nil;\n    }\n",
         "    auto result = tde2e_api::call_encrypt(_callId, channelId, mappedMessage, (size_t)plaintextPrefixLength);\n"
         "    if (!result.is_ok()) {\n"
         "        _plumaEncryptFailed += 1; // pluma: task 094\n"
         "        return nil;\n    }\n" + src(" " * 4, """
             // pluma: counted for the state report, with the epochs the packets go out with (task 094).
             _plumaEncrypted += 1;
             std::string header = plumaEpochHeader((const uint8_t *)result.value().data(), result.value().size(), (size_t)plaintextPrefixLength);
             if (header != _plumaSendHeader) {
                 _plumaSendHeader = header;
                 std::vector<std::string> epochs;
                 plumaAddEpochs(epochs, 15, header);
                 _plumaSendEpochs = plumaEpochPrefixes(epochs);
             }
         """)),
        (TD_BINDING, src(" " * 4, _TD_BINDING_DECRYPT_OLD), _TD_BINDING_DECRYPT.lstrip("\n")),
        (TD_BINDING_HEADER, "- (nullable NSData *)decrypt:(NSData *)message userId:(int64_t)userId;\n",
         "- (nullable NSData *)decrypt:(NSData *)message userId:(int64_t)userId;\n\n"
         "// pluma: the state report of the end-to-end encryption since the last one, and\n"
         "// what the self-healing rule checks (task 094).\n"
         "- (NSDictionary<NSString *, id> *)plumaTakeStatus;\n"
         "- (int)plumaHeight;\n"
         "- (bool)plumaDecryptionStalled:(double)window;\n"),
        # No RTMP stream and no live story.
        (PEER_INFO_CALLS, _PROFILE_STREAM_OLD,
         "            // pluma: no RTMP stream (task 094): no \"Stream with…\".\n"
         "            let _ = chatPeer\n"),
        (PROFILE_V2_CALLS, _PROFILE_V2_STREAM_OLD,
         "            // pluma: no RTMP stream (task 094): no \"Stream with…\".\n"
         "            let _ = chatPeer\n"),
        (MEDIA_STREAM, _STREAM_KEY_OLD,
         "                        // pluma: no RTMP stream (task 094): no stream key.\n"
         "                        let _ = peerId\n"),
        (STORY_CAMERA, "            if case .story = mode {\n                self.canLivestream = true\n            }\n",
         "            // pluma: no live stories (task 094): they are group calls with no end-to-end\n"
         "            // encryption and an RTMP option; the story camera has no live mode.\n"),
    )


# The check job fetches only the paths the patch reads (ci/fetch-upstream.sh
# sparse); the files of tgcalls come from the submodule.
UPSTREAM_PATHS += tuple(sorted(({rel for rel, _, _ in group_call_edits() if not rel.startswith(TGCALLS + "/")}
                                | {rel for rel, _, _, _, _ in RECORDING_STARTS}) - set(UPSTREAM_PATHS)))
SUBMODULES = tuple((sub, url, paths + tuple(sorted({rel for rel, _, _ in group_call_edits() if rel.startswith(sub + "/")} - set(paths))))
                   for sub, url, paths in SUBMODULES)


def group_call_entries():
    """The entries of the English strings, as the file writes them."""
    return [f'"{key}" = "{value}";' for key, value in GROUP_CALL_STRINGS]


def patch_group_calls(tree):
    """Every group call end to end, joined as oneself; no RTMP stream and no
    live story."""
    for key, _ in GROUP_CALL_STRINGS:
        tree.expect(STRINGS, f'"{key}" = ', 0)
    text = tree.read(STRINGS)
    tree.write(STRINGS, text + ("" if text.endswith("\n") else "\n") + GROUP_CALL_STRINGS_HEAD
               + "".join(entry + "\n" for entry in group_call_entries()))
    for rel, old, new in group_call_edits():
        tree.replace(rel, old, new)
    for rel, head, tail, block, must_contain in RECORDING_STARTS:
        tree.replace_block(rel, head, tail, block, must_contain)


def verify_group_calls(tree):
    strings = tree.read(STRINGS)
    for (key, _), entry in zip(GROUP_CALL_STRINGS, group_call_entries()):
        if strings.count(f'"{key}" = ') != 1 or entry + "\n" not in strings:
            raise PatchError(f"{STRINGS}: {key} is not the text of group calls")
    for rel, old, new in group_call_edits():
        text = tree.read(rel)
        if text.count(new) != 1 or old in text.replace(new, ""):
            raise PatchError(f"{rel}: the group call edit {new.strip().splitlines()[0]!r} is not there")
    # Every group call the manager makes has a key, joins as oneself, and
    # has no conference interface.
    calls = re.findall(r"PresentationGroupCallImpl\((.*?)\n *\)\n", tree.read(CALL_MANAGER), re.S)
    if len(calls) != 3:
        raise PatchError(f"{CALL_MANAGER}: {len(calls)} group calls made, expected 3 (scheduled, joined, conference)")
    for arguments in calls:
        if "keyPair: nil" in arguments:
            raise PatchError(f"{CALL_MANAGER}: a group call is made without an end-to-end key")
        if "joinAsPeerId: nil" not in arguments:
            raise PatchError(f"{CALL_MANAGER}: a group call is joined as a peer the caller picked")
    call = tree.read(GROUP_CALL)
    for s in ("self.joinAsPeerId.id._internalGetInt64Value()", "else if self.isConference {", 'data["ios_use_inprocess_screencast"]',
              "ScreencastEmbeddedIPCContext(", "if useIPCContext {"):
        if s in call:
            raise PatchError(f"{GROUP_CALL}: {s!r} is still there")
    if "else if self.isConference {" in tree.read(GROUP_CALL_SCREENCAST):
        raise PatchError(f"{GROUP_CALL_SCREENCAST}: a screen of a group call may go unencrypted")
    # Every place of the fetched sources: no entry to RTMP or a live story,
    # no picker of whom to join as, nothing else that sends over the data
    # channel or reads the counters.
    for rel in link_sources(tree):
        text = tree.read(rel)
        for s, why in (("strings.ChannelInfo_CreateExternalStream", "offers an RTMP stream"),
                       ("strings.LiveStream_ViewCredentials", "shows a stream key"),
                       ("self?.createExternalStream(", "opens an RTMP stream"),
                       ("canLivestream = true", "offers a live story")):
            if s in text:
                raise PatchError(f"{rel}: {why} ({s})")
        m = RECORDING_START.search(text)
        if m:
            raise PatchError(f"{rel}: offers to record a call, which the server does not ({m.group(0)})")
    for rel, head, _, block, _ in RECORDING_STARTS:
        text = tree.read(rel)
        if text.count(block) != 1 or head in text:
            raise PatchError(f"{rel}: the entry to start a recording is not where the patch left it")
    if "_internal_cachedGroupCallDisplayAsAvailablePeers(" in tree.read(ENGINE_CALLS):
        raise PatchError(f"{ENGINE_CALLS}: a group call offers peers to join as")
    custom = tree.read(GROUP_INSTANCE_CUSTOM)
    if custom.count("networkManager->sendDataChannelMessage(") != 2:
        raise PatchError(f"{GROUP_INSTANCE_CUSTOM}: {custom.count('networkManager->sendDataChannelMessage(')} sends over "
                         "the data channel, expected 2 (video constraints, the state report)")



# --- call colours -------------------------------------------------------------
#
# The call screens take the sage palette (owner's decision of 2026-11-12,
# variant A "Шалфей"; the palette is that of task 017 of the server). The
# 1:1 call screen draws three four-point gradients by the state of the call
# (CallBackgroundLayer.swift 108-124): connecting, connected, weak signal.
# Each becomes Pluma's set, point for point. The group call screens, the
# call bar and a chat's panel of its call (GroupCallNavigationAccessoryPanel)
# take the colours of the same meaning: Telegram's blues and purples
# (connecting, muted, can speak, scheduled) the connecting set and the dark
# sage of the palette, its greens (speaking, unmuted, connected) the connected
# set, its reds, pinks and oranges (cannot speak, late, recording) the weak
# set, and its accents on the dark screens (links, selections) the palette's
# accents for a dark theme. Greys stay. The buttons that end, decline or leave
# a call keep Telegram's red and the button that answers one its green
# (owner's decision of 2026-11-13, as in Telegram's other clients):
# CALL_BUTTON_COLORS, each only in its file. Every other colour literal of the
# call screens' sources is one of Pluma's or a grey of upstream's
# (CALL_GREYS); a colour upstream adds stops the patch until it is placed.
CALL_UI_DIRS = ("submodules/TelegramCallsUI/Sources", "submodules/TelegramUI/Components/Calls",
                "submodules/TelegramUI/Components/GroupCallHeaderPanelComponent")
CALL_BACKGROUND = "submodules/TelegramUI/Components/Calls/CallScreen/Sources/Components/CallBackgroundLayer.swift"
# (Telegram's colour, Pluma's, the literals of it upstream has).
CALL_COLORS = (
    # The 1:1 call's background: connecting, connected, weak signal.
    ("568FD6", "3A4A3C", 1), ("626ED5", "4F6E52", 1), ("A667D5", "2C3A2D", 1), ("7664DA", "5B7A5E", 1),
    ("ACBD65", "5B7A5E", 1), ("459F8D", "6F8F72", 1), ("53A4D1", "4F6E52", 1), ("3E917A", "7FA082", 1),
    ("C0508D", "8A5A44", 1), ("F09536", "A86B4C", 1), ("CE5081", "7A4E3B", 1), ("FC7C4C", "B97A55", 1),
    # Blues and purples: connecting, muted, can speak, raised hand, scheduled.
    ("007FFF", "4F6E52", 4), ("00AFFE", "5B7A5E", 4), ("3252EF", "4F6E52", 18), ("21477D", "3A4A3C", 1),
    ("23306B", "2C3A2D", 1), ("24306B", "2C3A2D", 1), ("002E5D", "2C3A2D", 1), ("55B3F8", "5B7A5E", 1),
    ("55ADFE", "4F6E52", 1), ("397CD8", "4F6E52", 1), ("914BAD", "3A4A3C", 3), ("974AA9", "3A4A3C", 2),
    ("AA56A6", "3A4A3C", 2), ("3851EB", "4F6E52", 1), ("5064FD", "4F6E52", 1), ("834FFF", "4F6E52", 1),
    ("2A9EF1", "4F6E52", 1), ("72D5FD", "7FA082", 1), ("5D4ED1", "4F6E52", 1),
    # Accents on the dark screens: texts, links, selections.
    ("0088FF", "9DBB9F", 4), ("42A2FF", "9DBB9F", 1), ("B56DF4", "9DBB9F", 2), ("59B6FA", "B2CEB4", 1),
    ("FFD60A", "9DBB9F", 1),
    # Greens: speaking, unmuted, connected.
    ("34C759", "7FA082", 8), ("33C758", "7FA082", 8), ("33C659", "6F8F72", 5), ("34C659", "6F8F72", 3),
    ("00A0B9", "4F6E52", 4), ("0BA8A5", "4F6E52", 1), ("134B22", "2C3A2D", 1),
    ("A0D875", "7FA082", 1), ("63D5C9", "6F8F72", 1), ("CCFF60", "9DBB9F", 1), ("30B251", "6F8F72", 3),
    # Reds, pinks and oranges: cannot speak, late, recording.
    ("FF3B30", "A86B4C", 6), ("FF3B2F", "A86B4C", 1),
    ("EF436C", "A86B4C", 6), ("F0436C", "B97A55", 2), ("EF476F", "B97A55", 2), ("E4436C", "A86B4C", 1),
    ("DF44B8", "8A5A44", 1), ("C64688", "8A5A44", 3), ("E76598", "B97A55", 1), ("F5512A", "B97A55", 1),
    ("EA436F", "A86B4C", 1),
)
# (the file, Telegram's colour it keeps, the literals of it there): the red of
# the 1:1 call's End (ButtonGroupView.swift 323-327 marks it destructive), of
# End and Decline of the call screen with an incoming call and its legacy one
# (CallControllerButtonsNode.swift 443-452, LegacyCallControllerButton.swift
# 113-118), the green of their Accept, the dark red of a group call's Leave
# (VideoChatActionButtonComponent.swift 216-218).
CALL_BUTTON_COLORS = (
    ("submodules/TelegramUI/Components/Calls/CallScreen/Sources/Components/ContentOverlayButton.swift", "FF3B30", 1),
    ("submodules/TelegramCallsUI/Sources/CallControllerButton.swift", "D92326", 2),
    ("submodules/TelegramCallsUI/Sources/CallControllerButton.swift", "74DB58", 2),
    ("submodules/TelegramCallsUI/Sources/LegacyCallControllerButton.swift", "D92326", 4),
    ("submodules/TelegramCallsUI/Sources/LegacyCallControllerButton.swift", "74DB58", 4),
    ("submodules/TelegramCallsUI/Sources/VideoChatActionButtonComponent.swift", "330D0B", 1),
)
# The same colours as fractions of 1 in a stream's screen.
CALL_COLOR_LITERALS = (
    (MEDIA_STREAM, "UIColor(red: 0.165, green: 0.173, blue: 0.357, alpha: 1)", "UIColor(rgb: 0x2C3A2D)", 2),
    (MEDIA_STREAM, "UIColor(red: 0.314, green: 0.161, blue: 0.197, alpha: 1)", "UIColor(rgb: 0x7A4E3B)", 1),
    (MEDIA_STREAM, "UIColor(red: 1, green: 0.176, blue: 0.333, alpha: 1)", "UIColor(rgb: 0xA86B4C)", 1),
)
CALL_GREYS = ("000000", "161616", "1C1C1E", "25272E", "26282C", "2B2B2F", "2C2C2E", "303032", "404041", "4F5352",
              "8E8E93", "979797", "98989E", "A6A9A8", "B6B6BB", "FFFFFF")
# The 1:1 call's background as Pluma's sets, in upstream's order of points.
CALL_BACKGROUND_SETS = (("3A4A3C", "4F6E52", "2C3A2D", "5B7A5E"),
                        ("5B7A5E", "6F8F72", "4F6E52", "7FA082"),
                        ("8A5A44", "A86B4C", "7A4E3B", "B97A55"))
CALL_COLOR = re.compile(r"\b0x([0-9A-Fa-f]{6})\b")
CALL_OTHER_COLOR = re.compile(r"UIColor\(argb:|\.system(?:Blue|Green|Red|Orange|Pink|Purple|Teal|Indigo|Yellow|Mint|Cyan|Brown)\b")
UPSTREAM_PATHS += tuple(d for d in CALL_UI_DIRS if d not in UPSTREAM_PATHS)


def call_ui_sources(tree):
    """The sources of the call screens in the tree."""
    for d in CALL_UI_DIRS:
        base = tree.root / d
        if not base.is_dir():
            raise PatchError(f"{d}: missing; the call screens are not in the checkout")
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix in (".swift", ".m", ".mm", ".h", ".metal"):
                yield p.relative_to(tree.root).as_posix()


def patch_call_colors(tree):
    """The call screens in the sage palette."""
    pluma = {old: new for old, new, _ in CALL_COLORS}
    found = {old: [] for old in pluma}
    buttons = {(rel, color): 0 for rel, color, _ in CALL_BUTTON_COLORS}
    recolored = {}
    for rel in call_ui_sources(tree):
        text = tree.read(rel)

        def recolor(m):
            old = m.group(1).upper()
            if (rel, old) in buttons:
                buttons[(rel, old)] += 1
                return m.group(0)
            if old not in pluma:
                return m.group(0)
            found[old].append(rel)
            return "0x" + pluma[old]

        new = CALL_COLOR.sub(recolor, text)
        if new != text:
            recolored[rel] = new
    for old, _, count in CALL_COLORS:
        if len(found[old]) != count:
            where = ", ".join(sorted(set(found[old]))) or " and ".join(CALL_UI_DIRS)
            raise PatchError(f"{where}: {len(found[old])} literals of 0x{old}, expected {count}; upstream changed its call colours")
    for rel, color, count in CALL_BUTTON_COLORS:
        if buttons[(rel, color)] != count:
            raise PatchError(f"{rel}: {buttons[(rel, color)]} literals of 0x{color}, expected {count}; "
                             "upstream changed the colours of its call buttons")
    for rel, text in recolored.items():
        tree.write(rel, text)
    for rel, old, new, count in CALL_COLOR_LITERALS:
        tree.replace(rel, old, new, count)


def verify_call_colors(tree):
    allowed = {new for _, new, _ in CALL_COLORS} | set(CALL_GREYS)
    for rel in call_ui_sources(tree):
        text = tree.read(rel)
        buttons = {color: count for r, color, count in CALL_BUTTON_COLORS if r == rel}
        kept = {color: 0 for color in buttons}
        for m in CALL_COLOR.finditer(text):
            color = m.group(1).upper()
            if color in kept:
                kept[color] += 1
            elif color not in allowed:
                raise PatchError(f"{rel}: the call colour 0x{m.group(1)} is not of Pluma's palette")
        for color, count in buttons.items():
            if kept[color] != count:
                raise PatchError(f"{rel}: {kept[color]} literals of 0x{color}, the colour of its call buttons, expected {count}")
        if "UIColor(red:" in text:
            raise PatchError(f"{rel}: a call colour as fractions, not of Pluma's palette")
        # Nor as ARGB or one of the system's tints (none upstream, task 118).
        m = CALL_OTHER_COLOR.search(text)
        if m:
            raise PatchError(f"{rel}: the call colour {m.group(0)} is not of Pluma's palette")
    # The three sets, in upstream's order: connecting, connected, weak signal.
    sets = ",\n".join("            ColorSet(colors: [\n" + ",\n".join(f"                hexToFloat(0x{c})" for c in colors)
                      + "\n            ])" for colors in CALL_BACKGROUND_SETS)
    if tree.read(CALL_BACKGROUND).count("self.colorSets = [\n" + sets + "\n        ]\n") != 1:
        raise PatchError(f"{CALL_BACKGROUND}: the call's background is not Pluma's three sets in their order")
    for rel, _, new, count in CALL_COLOR_LITERALS:
        if tree.read(rel).count(new) < count:
            raise PatchError(f"{rel}: {new} is not where the patch put it")


# --- Telegram's colours outside the themes and the call screens ---------------
#
# Task 118 of the server repository. The themes (PALETTE_EDITS) and the call
# screens (CALL_COLORS) are Pluma's; these are the literals of Telegram's
# colours that other components draw whatever the theme, each turned into the
# colour of the same role in the palette of task 017:
#   - inside the call screens, from modules the call check does not read: the
#     "speaking" status of a participant (PeerListItemComponent, its one
#     .constructive caller, VideoChatParticipantsComponent.swift 1260-1262),
#     the connected green of CALL_COLORS (33C758 -> 7FA082); the send button of
#     a call's chat (MessageInputActionButtonComponent, .glass(isTinted:) only
#     for .videoChat, MessageInputPanelComponent.swift 2138-2139), the
#     "can speak" blue of CALL_COLORS (3252EF/007FFF -> 4F6E52), which keeps its
#     white glyph readable;
#   - links on dark surfaces: the hints of a context menu in a dark theme
#     (ContextActionsContainerNode; a light theme takes contextMenu.
#     badgeFillColor, already sage), dark tooltips and the caption of a photo
#     or a video in the viewer: Night's links, #B2CEB4;
#   - Saved Messages drawn outside AvatarNode: the widget, Siri's and the
#     share sheet's suggestions (INSendMessageIntent), as AVATAR_SAVED_MESSAGES;
#   - the icon of a file of no known extension (shared media, search,
#     downloads, storage, poll options): sage light to dark, as the theme's
#     file icons;
#   - the theme settings: the swatch of Day Classic's default accent and the
#     preview of Night, drawn in Telegram's blue though choosing them gives
#     sage (I-042, I-046);
#   - Day Classic's round share button and sticker placeholder without a
#     wallpaper: the grey of the palette, as its other bluish greys;
#   - the location: the pulse of one's own point and of live locations;
#   - the ring of an unseen story outside the themes (a notification's avatar,
#     a live stream, stealth mode) and the fallback of a theme file without
#     one: Day's storyUnseenColors;
#   - chats without bubbles (13.2): the outgoing colour of a theme without
#     colours of its own is the palette's outgoing bubble, not Telegram's green;
#   - rarer screens: the hashtag suggestions of a story's caption, a story's
#     privacy (the "everyone" category), the link of the story recipients'
#     screen, the progress of a video's timestamp, the caret of token fields,
#     Instant View's light, grey and dark themes, the dark default of a chat's
#     QR code and of a hashtag search (Night's graphite, as Night itself), the
#     "active" state of invite links.
# Semantic colours stay (red, orange, the green of "joined", Telegram's
# category colours other than blue), as on the call screens.
TELEGRAM_INTENTS = "submodules/TelegramIntents/Sources/TelegramIntents.swift"
CALL_PARTICIPANT_ITEM = _UI_COMPONENTS + "Stories/PeerListItemComponent/Sources/PeerListItemComponent.swift"
CALL_CHAT_SEND = _UI_COMPONENTS + "MessageInputActionButtonComponent/Sources/MessageInputActionButtonComponent.swift"
_STORY_UNSEEN = (("UIColor(rgb: 0x34C76F)", "UIColor(rgb: 0x9dbb9f)"), ("UIColor(rgb: 0x3DA1FD)", "UIColor(rgb: 0x4f6e52)"))
_FILE_ICON_BLUE = ("private let blueColors: (UInt32, UInt32) = (0x72d5fd, 0x2a9ef1)\n",
                   "private let blueColors: (UInt32, UInt32) = (0x9dbb9f, 0x5b7a5e) // pluma: sage\n")
_INSTANT_PAGE_LIGHT = (
    ("linkColor: UIColor(rgb: 0x0088ff),", "linkColor: UIColor(rgb: 0x4f6e52),"),
    ("linkHighlightColor: UIColor(rgb: 0x0088ff, alpha: 0.07),", "linkHighlightColor: UIColor(rgb: 0x4f6e52, alpha: 0.07),"),
    ("panelAccentColor: UIColor(rgb: 0x0088ff),", "panelAccentColor: UIColor(rgb: 0x5b7a5e),"),
)
_SAVED_MESSAGES_COPY = ("private let savedMessagesColors: NSArray = [\n    UIColor(rgb: 0x2a9ef1).cgColor, UIColor(rgb: 0x72d5fd).cgColor\n",
                        "private let savedMessagesColors: NSArray = [\n    UIColor(rgb: 0x5b7a5e).cgColor, UIColor(rgb: 0x9dbb9f).cgColor // pluma: sage\n")
# (file, text, replacement, how many times).
APP_COLOR_EDITS = (
    # The call screens.
    (CALL_PARTICIPANT_ITEM, "                labelColor = UIColor(rgb: 0x33C758)\n",
     "                labelColor = UIColor(rgb: 0x7FA082) // pluma: the call screens' speaking colour\n", 1),
    (CALL_CHAT_SEND, "                    tintColor = UIColor(rgb: 0x029dff)\n",
     "                    tintColor = UIColor(rgb: 0x4F6E52) // pluma: the call screens' accent\n", 1),
    # The light of a dictation: shades of the accent, and Telegram's blue for an
    # accent of little colour, which Night's sage is.
    (_UI_COMPONENTS + "Chat/ChatInputDictation/Sources/ChatInputDictationPalette.swift", "UIColor(rgb: 0x3e88f7)",
     "UIColor(rgb: 0x9dbb9f)", 2),
    # Links on dark surfaces.
    (_UI_COMPONENTS + "ContextControllerImpl/Sources/ContextActionsContainerNode.swift",
     "let linkColor = self.presentationData.theme.overallDarkAppearance ? UIColor(rgb: 0x64d2ff) :",
     "let linkColor = self.presentationData.theme.overallDarkAppearance ? UIColor(rgb: 0xb2ceb4) :", 1),
    ("submodules/TooltipUI/Sources/TooltipScreen.swift", "            let linkColor = UIColor(rgb: 0x64d2ff)\n",
     "            let linkColor = UIColor(rgb: 0xb2ceb4) // pluma: Night's links\n", 1),
    ("submodules/GalleryUI/Sources/GalleryController.swift", "        linkColor: UIColor(rgb: 0x5ac8fa),\n",
     "        linkColor: UIColor(rgb: 0xb2ceb4),\n", 1),
    ("submodules/GalleryUI/Sources/ChatItemGalleryFooterContentNode.swift", "linkHighlightColor = UIColor(rgb: 0x5ac8fa, alpha: 0.2)\n",
     "linkHighlightColor = UIColor(rgb: 0xb2ceb4, alpha: 0.2)\n", 2),
    # Saved Messages outside AvatarNode.
    (WIDGET_AVATARS, *_SAVED_MESSAGES_COPY, 1),
    (INTENT_AVATARS, *_SAVED_MESSAGES_COPY, 1),
    (TELEGRAM_INTENTS, "colors: [UIColor(rgb: 0x2a9ef1).cgColor, UIColor(rgb: 0x72d5fd).cgColor] as CFArray",
     "colors: [UIColor(rgb: 0x5b7a5e).cgColor, UIColor(rgb: 0x9dbb9f).cgColor] as CFArray", 1),
    # The icon of a file of no known extension.
    ("submodules/ListMessageItem/Sources/ListMessageFileItemNode.swift", *_FILE_ICON_BLUE, 1),
    (_UI_COMPONENTS + "StorageUsageScreen/Sources/StorageFileListPanelComponent.swift", *_FILE_ICON_BLUE, 1),
    (_UI_COMPONENTS + "ListComposePollOptionComponent/Sources/ListComposePollOptionComponent.swift", *_FILE_ICON_BLUE, 1),
    # The theme settings.
    (_SETTINGS_UI + "Themes/ThemeSettingsAccentColorItem.swift",
     "                                fillColor = UIColor(rgb: 0x0088ff)\n                                strokeColor = fillColor\n"
     "                                topColor = UIColor(rgb: 0xe1ffc7)\n",
     "                                // pluma: Day Classic's default accent and outgoing bubble are sage.\n"
     "                                fillColor = UIColor(rgb: 0x5b7a5e)\n                                strokeColor = fillColor\n"
     "                                topColor = UIColor(rgb: 0xe3eae2)\n", 1),
    (_SETTINGS_UI + "ThemePickerController.swift", "                    effectiveAccentColor = UIColor(rgb: 0x3e88f7)\n",
     "                    effectiveAccentColor = UIColor(rgb: 0x9dbb9f) // pluma: Night's sage\n", 1),
    ("submodules/WallpaperResources/Sources/WallpaperResources.swift",
     "defaultTheme = customizePresentationTheme(defaultTheme, editing: true, accentColor: UIColor(rgb: 0x3e88f7),",
     "defaultTheme = customizePresentationTheme(defaultTheme, editing: true, accentColor: UIColor(rgb: 0x9dbb9f),", 1),
    # Day Classic without a wallpaper.
    (DAY_THEME, "shareButtonFillColor: PresentationThemeVariableColor(withWallpaper: serviceBackgroundColor, "
                "withoutWallpaper: UIColor(rgb: 0x748391, alpha: 0.45)),",
     "shareButtonFillColor: PresentationThemeVariableColor(withWallpaper: serviceBackgroundColor, "
     "withoutWallpaper: UIColor(rgb: 0x6b6f6b, alpha: 0.45)),", 1),
    (DAY_THEME, "stickerPlaceholderColor: PresentationThemeVariableColor(withWallpaper: serviceBackgroundColor, "
                "withoutWallpaper: UIColor(rgb: 0x748391, alpha: 0.25)),",
     "stickerPlaceholderColor: PresentationThemeVariableColor(withWallpaper: serviceBackgroundColor, "
     "withoutWallpaper: UIColor(rgb: 0x6b6f6b, alpha: 0.25)),", 1),
    # The location.
    ("submodules/LocationUI/Sources/LocationMapNode.swift", "UIColor(rgb: 0x0088ff, ", "UIColor(rgb: 0x5b7a5e, ", 3),
    ("submodules/LocationUI/Sources/LocationAnnotation.swift", "UIColor(rgb: 0x0088ff, alpha: 0.27)", "UIColor(rgb: 0x5b7a5e, alpha: 0.27)", 1),
    ("submodules/LiveLocationPositionNode/Sources/ChatMessageLiveLocationPositionNode.swift", "UIColor(rgb: 0x0088ff, ",
     "UIColor(rgb: 0x5b7a5e, ", 4),
    # The ring of an unseen story.
    *((NOTIFICATION_AVATARS, old, new, 2) for old, new in _STORY_UNSEEN),
    *((LIVE_STREAM_AVATARS, old, new, 1) for old, new in _STORY_UNSEEN),
    (_UI_COMPONENTS + "Stories/StoryStealthModeSheetScreen/Sources/StoryStealthModeInfoContentComponent.swift",
     "[UIColor(rgb: 0x3DA1FD), UIColor(rgb: 0x34C76F)]", "[UIColor(rgb: 0x4f6e52), UIColor(rgb: 0x9dbb9f)]", 1),
    ("submodules/TelegramPresentationData/Sources/PresentationThemeCodable.swift",
     "PresentationThemeGradientColors(topColor: UIColor(rgb: 0x34C76F), bottomColor: UIColor(rgb: 0x3DA1FD))",
     "PresentationThemeGradientColors(topColor: UIColor(rgb: 0x9dbb9f), bottomColor: UIColor(rgb: 0x4f6e52))", 1),
    # Chats without bubbles.
    ("submodules/TelegramPresentationData/Sources/BubblelessPresentationTheme.swift",
     "// Bubble mode off: outgoing bubbles are light green until the theme gets accent or bubble colors of its own.\n"
     "public func bubblelessDefaultOutgoingBubbleColors(dark: Bool) -> [UInt32] {\n    return dark ? [0x2b5435] : [0xe1ffc7]\n",
     "// Bubble mode off: outgoing bubbles are the palette's until the theme gets accent or bubble colors of its own.\n"
     "public func bubblelessDefaultOutgoingBubbleColors(dark: Bool) -> [UInt32] {\n"
     "    return dark ? [0x2c3a2d] : [0xe3eae2] // pluma: the palette's outgoing bubbles\n", 1),
    # Rarer screens.
    (_UI_COMPONENTS + "MessageInputPanelComponent/Sources/HashtagListItemComponent.swift",
     "                let accentColor = UIColor(rgb: 0x0088ff)\n", "                let accentColor = UIColor(rgb: 0x5b7a5e) // pluma: sage\n", 1),
    (_UI_COMPONENTS + "ShareWithPeersScreen/Sources/ShareWithPeersScreen.swift", "highlightColor: UIColor(rgb: 0x0088ff, alpha: 0.2),",
     "highlightColor: UIColor(rgb: 0x5b7a5e, alpha: 0.2),", 1),
    (_UI_COMPONENTS + "Stories/StoryContainerScreen/Sources/StoryPrivacyIconComponent.swift",
     "colors = [UIColor(rgb: 0x4faaff).cgColor, UIColor(rgb: 0x017aff).cgColor]",
     "colors = [UIColor(rgb: 0x9dbb9f).cgColor, UIColor(rgb: 0x5b7a5e).cgColor]", 1),
    (_UI_COMPONENTS + "ShareWithPeersScreen/Sources/CategoryListItemComponent.swift",
     "colors = [UIColor(rgb: 0x4faaff), UIColor(rgb: 0x017aff)]", "colors = [UIColor(rgb: 0x9dbb9f), UIColor(rgb: 0x5b7a5e)]", 1),
    (_UI_COMPONENTS + "Chat/ChatMessageInteractiveMediaNode/Sources/ChatMessageInteractiveMediaNode.swift",
     "videoTimestampForegroundLayer.backgroundColor = UIColor(rgb: 0x0A84FF).cgColor",
     "videoTimestampForegroundLayer.backgroundColor = UIColor(rgb: 0x5b7a5e).cgColor", 1),
    (_UI_COMPONENTS + "TokenListTextField/Sources/EditableTokenListNode.swift",
     "generateVerticallyStretchableFilledCircleImage(radius: 1.0, color: UIColor(rgb: 0x3350ee))",
     "generateVerticallyStretchableFilledCircleImage(radius: 1.0, color: UIColor(rgb: 0x5b7a5e))", 1),
    *(("submodules/InstantPageUI/Sources/InstantPageTheme.swift", "    " + old + "\n", "    " + new + "\n", 1)
      for old, new in _INSTANT_PAGE_LIGHT),
    *(("submodules/InstantPageUI/Sources/StandaloneInstantPageImageView.swift", " " * 12 + old + "\n", " " * 12 + new + "\n", 1)
      for old, new in _INSTANT_PAGE_LIGHT),
    ("submodules/InstantPageUI/Sources/InstantPageTheme.swift", "    linkColor: UIColor(rgb: 0x5ac8fa),\n",
     "    linkColor: UIColor(rgb: 0xb2ceb4),\n", 2),
    ("submodules/InstantPageUI/Sources/InstantPageTheme.swift", "    linkHighlightColor: UIColor(rgb: 0x5ac8fa, alpha: 0.13),\n",
     "    linkHighlightColor: UIColor(rgb: 0xb2ceb4, alpha: 0.13),\n", 1),
    ("submodules/InstantPageUI/Sources/InstantPageTheme.swift", "    linkHighlightColor: UIColor(rgb: 0x5ac8fa, alpha: 0.2),\n",
     "    linkHighlightColor: UIColor(rgb: 0xb2ceb4, alpha: 0.2),\n", 1),
    ("submodules/InstantPageUI/Sources/InstantPageTheme.swift", "    panelAccentColor: UIColor(rgb: 0x54b9f8),\n",
     "    panelAccentColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    ("submodules/InstantPageUI/Sources/InstantPageTheme.swift", "    panelAccentColor: UIColor(rgb: 0x50b6f3),\n",
     "    panelAccentColor: UIColor(rgb: 0x9dbb9f),\n", 1),
    ("submodules/InstantPageUI/Sources/InstantPageTheme.swift", "checkboxFill: UIColor = UIColor(rgb: 0x007aff),",
     "checkboxFill: UIColor = UIColor(rgb: 0x5b7a5e),", 1),
    (_UI_COMPONENTS + "Chat/ChatQrCodeScreen/Sources/ChatQrCodeScreen.swift",
     "                let dayTheme = makeDefaultPresentationTheme(reference: .dayClassic, serviceBackgroundColor: nil)\n"
     "                defaultWallpaper = dayTheme.chat.defaultWallpaper.withUpdatedSettings(WallpaperSettings(blur: false, "
     "motion: false, colors: [0x00b3dd, 0x3b59f2, 0x358be2, 0xa434cf], intensity: -55, rotation: nil))\n",
     "                // pluma: Night's own graphite background; Day Classic's is plain white here.\n"
     "                defaultWallpaper = .color(0x131513)\n", 1),
    ("submodules/HashtagSearchUI/Sources/HashtagSearchControllerNode.swift",
     "forcedWallpaper: defaultBuiltinWallpaper(data: .default, colors: defaultDarkWallpaperGradientColors.map(\\.rgb), intensity: -34))",
     "forcedWallpaper: .color(0x131513)) // pluma: Night's own graphite background", 1),
    *((rel, "                return (UIColor(rgb: 0x00b5f7), UIColor(rgb: 0x00b2f6), UIColor(rgb: 0xa7f4ff))\n",
       "                return (UIColor(rgb: 0x6f8f72), UIColor(rgb: 0x5b7a5e), UIColor(rgb: 0xe3eae2)) // pluma: sage\n", 1)
      for rel in ("submodules/InviteLinksUI/Sources/ItemListInviteLinkItem.swift",
                  "submodules/InviteLinksUI/Sources/ItemListFolderInviteLinkListItem.swift")),
)
# Colours of these files that stay where they are beside the ones the edits
# take away: Day Classic's grey of links on a wallpaper (linkHighlight) and of
# its service messages.
APP_COLORS_KEPT = {DAY_THEME: {"0x748391"}}
APP_COLOR = re.compile(r"\b0x[0-9A-Fa-f]{6}\b")
UPSTREAM_PATHS += tuple(sorted({rel for rel, _, _, _ in APP_COLOR_EDITS} - set(UPSTREAM_PATHS)))


def app_colors_taken():
    """{file: the colours the edits take away from it}, lower case."""
    taken = {}
    for rel, old, new, _ in APP_COLOR_EDITS:
        gone = {c.lower() for c in APP_COLOR.findall(old)} - {c.lower() for c in APP_COLOR.findall(new)}
        taken.setdefault(rel, set()).update(gone - APP_COLORS_KEPT.get(rel, set()))
    return taken


def patch_app_colors(tree):
    for rel, old, new, count in APP_COLOR_EDITS:
        tree.replace(rel, old, new, count=count)


def verify_app_colors(tree):
    for rel, old, new, count in APP_COLOR_EDITS:
        text = tree.read(rel)
        if old in text or text.count(new) < count:
            raise PatchError(f"{rel}: {new.strip().splitlines()[-1][:60]!r} is not where the patch put it")
    # No colour an edit takes away is left anywhere else in its file.
    for rel, colors in app_colors_taken().items():
        found = {c.lower() for c in APP_COLOR.findall(tree.read(rel))} & colors
        if found:
            raise PatchError(f"{rel}: Telegram's colour {sorted(found)[0]} is still there")


# --- upstream's English literals -------------------------------------------------
#
# Task 118: texts upstream writes in English where the strings have a key for
# them, so they show in the app's language:
#   - the title of an incoming conference call in CallKit (the system's call
#     screen, the Recents of Phone): upstream joins "Group Call", " and 1
#     other", " and N others" (PresentationCall.swift 295-304); the push of
#     the same call builds it with Call.IncomingGroupCallTitle and
#     Call.GenericGroupCallTitle (AppDelegate.swift 2371-2375), and so does
#     this one now;
#   - "Copy Link" in the menu of a settings search result, as the chat's own
#     item (Conversation.ContextMenuCopyLink);
#   - "New Album" in the menu of a story's albums, as the stories' menu
#     (Stories.MenuNewAlbum);
#   - "Play" in the menu of an audio file in the attachment menu
#     (VoiceOver.Media.PlaybackPlay, "Play");
#   - the toast of a copied affiliate link of a bot, as upstream's other copy
#     of it (PeerInfoScreen.swift 4003, AffiliateProgram.ToastLinkCopied);
#   - the browser's HTTP sign-in (the user name and password of the proxy
#     setup, AuthConfirmation.LogIn) and the progress of its downloads
#     (DownloadList.DownloadingHeader, Items.NOfM);
#   - the note under a message only the user sees (an ephemeral one): a key of
#     Pluma's, Pluma.Chat.EphemeralMessageInfo, upstream having none.
UPSTREAM_TEXT_STRINGS = (
    ("Pluma.Chat.EphemeralMessageInfo", "Only you see this message. It will disappear after you log in again."),
)
UPSTREAM_TEXT_STRINGS_HEAD = "\n// pluma: upstream's English literals (task 118).\n"
CONFERENCE_TITLE_OLD = src(" " * 24, """
    var conferenceTitle = "Group Call"
    if let peer = message.peers[message.id.peerId].flatMap(EnginePeer.init) {
        conferenceTitle = peer.compactDisplayTitle

        let otherCount = conferenceCall.otherParticipants.filter({ $0 != peer.id }).count
        if otherCount != 0 {
            if otherCount == 1 {
                conferenceTitle.append(" and 1 other")
            } else {
                conferenceTitle.append(" and \\(otherCount) others")
            }
        }
    }
""")
CONFERENCE_TITLE = src(" " * 24, """
    // pluma: in the app's language, as the push of the call titles it (AppDelegate).
    let strings = self.context.sharedContext.currentPresentationData.with { $0.strings }
    var conferenceTitle = strings.Call_GenericGroupCallTitle
    if let peer = message.peers[message.id.peerId].flatMap(EnginePeer.init) {
        let otherCount = conferenceCall.otherParticipants.filter({ $0 != peer.id }).count
        if otherCount != 0 {
            conferenceTitle = strings.Call_IncomingGroupCallTitle_Multiple(Int32(otherCount)).replacingOccurrences(of: "{}", with: peer.compactDisplayTitle)
        } else {
            conferenceTitle = peer.compactDisplayTitle
        }
    }
""")
PROMPT_UI = "submodules/PromptUI/Sources/PromptController.swift"
# (file, text, replacement, how many times).
UPSTREAM_TEXT_EDITS = (
    ("submodules/TelegramCallsUI/Sources/PresentationCall.swift", CONFERENCE_TITLE_OLD, CONFERENCE_TITLE, 1),
    (_PEER_INFO + "PeerInfoScreen.swift", "                                    text: \"Copy Link\",\n",
     "                                    text: self.presentationData.strings.Conversation_ContextMenuCopyLink,\n", 1),
    (SETTINGS_V2 + "SettingsSearch.swift", '                        text: "Copy Link",\n',
     "                        text: context.sharedContext.currentPresentationData.with { $0 }.strings.Conversation_ContextMenuCopyLink,\n", 1),
    (_UI_COMPONENTS + "ShareWithPeersScreen/Sources/ShareWithPeersScreen.swift", 'ContextMenuActionItem(text: "New Album", ',
     "ContextMenuActionItem(text: presentationData.strings.Stories_MenuNewAlbum, ", 1),
    (_UI_COMPONENTS + "AttachmentFileController/Sources/AttachmentFileController.swift", 'ContextMenuActionItem(text: "Play", ',
     "ContextMenuActionItem(text: presentationData.strings.VoiceOver_Media_PlaybackPlay, ", 1),
    (_PEER_INFO + "PeerInfoScreen.swift",
     'content: .linkCopied(title: "Link copied to clipboard", text: "Share this link and earn **\\(formatPermille(result.commissionPermille))%** '
     'of what people who use it spend in **\\(result.peer.compactDisplayTitle)**!")',
     "content: .linkCopied(title: presentationData.strings.AffiliateProgram_ToastLinkCopied_Title, "
     "text: presentationData.strings.AffiliateProgram_ToastLinkCopied_Text(formatPermille(result.commissionPermille), "
     "result.peer.compactDisplayTitle).string)", 1),
    (PROMPT_UI, 'PromptInputFieldNode(theme: ptheme, placeholder: "User Name", ',
     "PromptInputFieldNode(theme: ptheme, placeholder: strings.SocksProxySetup_UsernamePlaceholder, ", 1),
    (PROMPT_UI, 'PromptInputFieldNode(theme: ptheme, placeholder: "Password", ',
     "PromptInputFieldNode(theme: ptheme, placeholder: strings.SocksProxySetup_PasswordPlaceholder, ", 1),
    (PROMPT_UI, 'TextAlertAction(type: .defaultAction, title: "Sign In", ',
     "TextAlertAction(type: .defaultAction, title: presentationData.strings.AuthConfirmation_LogIn, ", 1),
    (PROMPT_UI, 'TextAlertAction(type: .defaultAction, title: "Cancel", ',
     "TextAlertAction(type: .defaultAction, title: presentationData.strings.Common_Cancel, ", 1),
    (PROMPT_UI, 'actions: actions, title: "Downloading...", text: " ")',
     'actions: actions, title: presentationData.strings.DownloadList_DownloadingHeader, text: " ")', 1),
    (PROMPT_UI, 'contentNode.text = "\\(dataSizeString(Int(current), formatting: DataSizeStringFormatting(presentationData: presentationData))) '
                'of \\(dataSizeString(Int(total), formatting: DataSizeStringFormatting(presentationData: presentationData)))"',
     "contentNode.text = presentationData.strings.Items_NOfM(dataSizeString(Int(current), formatting: DataSizeStringFormatting("
     "presentationData: presentationData)), dataSizeString(Int(total), formatting: DataSizeStringFormatting(presentationData: "
     "presentationData))).string", 1),
    (CONTEXT_MENUS, 'ContextMenuActionItem(text: "Only you see this message. It will disappear after you log in again.", ',
     "ContextMenuActionItem(text: chatPresentationInterfaceState.strings.Pluma_Chat_EphemeralMessageInfo, ", 1),
)
UPSTREAM_PATHS += tuple(sorted({rel for rel, _, _, _ in UPSTREAM_TEXT_EDITS} - set(UPSTREAM_PATHS)))


def upstream_text_entries():
    """The entries of the English strings, as the file writes them."""
    return [f'"{key}" = "{value}";' for key, value in UPSTREAM_TEXT_STRINGS]


def patch_upstream_texts(tree):
    for key, _ in UPSTREAM_TEXT_STRINGS:
        tree.expect(STRINGS, f'"{key}" = ', 0)
    text = tree.read(STRINGS)
    tree.write(STRINGS, text + ("" if text.endswith("\n") else "\n") + UPSTREAM_TEXT_STRINGS_HEAD
               + "".join(entry + "\n" for entry in upstream_text_entries()))
    for rel, old, new, count in UPSTREAM_TEXT_EDITS:
        tree.replace_lines(rel, old, new, count=count)


def verify_upstream_texts(tree):
    strings = tree.read(STRINGS)
    for (key, _), entry in zip(UPSTREAM_TEXT_STRINGS, upstream_text_entries()):
        if strings.count(f'"{key}" = ') != 1 or entry + "\n" not in strings:
            raise PatchError(f"{STRINGS}: {key} is not the text of task 118")
    for rel, old, new, count in UPSTREAM_TEXT_EDITS:
        text = tree.read(rel)
        if re.search(lines_pattern(old), text) or text.count(new) < count:
            raise PatchError(f"{rel}: {new.strip().splitlines()[0][:60]!r} is not where the patch put it")
    call = tree.read(UPSTREAM_TEXT_EDITS[0][0])
    for literal in ('"Group Call"', '" and 1 other"', " others\")"):
        if literal in call:
            raise PatchError(f"{UPSTREAM_TEXT_EDITS[0][0]}: the conference title is English again ({literal})")


# --- Premium's gradient -----------------------------------------------------------
#
# The owner's decision of 2026-11-21 on task 118 of the server repository:
# Premium is everybody's (ADR 0041), and its screens, badges, buttons and stars
# take Pluma's palette instead of Telegram's blue-violet-pink gradient. Each of
# Telegram's Premium colours becomes the sage of the palette (task 017, the
# shades of CALL_BACKGROUND_SETS) by its hue, so that every gradient and every
# list of perks keeps its order from one end to the other:
#   reds, oranges, yellows     #3A4A3C   (the first rows of the perk lists)
#   pinks and crimsons         #4F6E52   (the end of the gradient)
#   violets and purples        #5B7A5E   (its middle, the boosts, the sparkles)
#   blues                      #6F8F72   (its start, the perks' blues)
#   cyans and greens           #7FA082   (the last rows of the perk lists)
# The gradient of the buttons and headers (0x0077ff, 0x6b93ff, 0x8878ff,
# 0xe46ace: PremiumIntroScreen.swift 3932-3937 and fifteen copies) goes from
# the soft accent to the dark links' sage; the star (0x6a94ff, 0x9472fd,
# 0xe26bd3, PremiumIntroScreen.swift 3556-3560), the badge of Premium (0x6b93ff,
# 0x8d77ff, 0xb56eec, PresentationResourcesSettings.swift 179-185) and the boosts'
# 0x9076ff..0xbc6de8 the same way; the rows of perks (PremiumIntroScreen.swift
# 1990-2017, 2343-2352, LimitsPageComponent.swift 401-414, StoriesPageComponent.swift
# 320-329, BusinessPageComponent.swift 306-315) from the dark sage to the light.
# Telegram Stars keep their gold (another product, CreateGiveawayHeaderItem.swift
# 196-201), as do the other gifts' colours beside Premium's in GiftOptionItem
# and the Stars' avatars. Two places draw Premium's colours without a literal of
# them, PREMIUM_EDITS: the star's sparkles keep the purple of the scene file
# until an animated update (PremiumStarComponent.swift 368-373), and the
# Premium category of the privacy settings draws Telegram's gradient from a
# picture (SelectivePrivacySettingsController.swift 1220-1222).
PREMIUM_SHADES = (
    ("3A4A3C", ("ef6922", "e95a2c", "e74e33", "e54937", "e3433c", "df7138", "d6593f", "e95d44", "f2822a", "e79519",
                "e7ad19")),
    ("4F6E52", ("e46ace", "e26bd3", "c456ae", "ae4c92", "bc4395", "cb3e6d", "bc496d", "db374b", "ca4550")),
    ("5B7A5E", ("8878ff", "8d77ff", "8f76ff", "9076ff", "825af6", "9472fd", "9671ff", "976fff", "8958ff", "9153e5",
                "9b4fed", "aa69ea", "ac64f3", "b56eec", "b86dea", "a34cd7", "bb6de8", "bc6de8", "ab4ac4", "908eff",
                "7169ff", "7f76f4")),
    ("6F8F72", ("0088ff", "007afe", "0077ff", "5b99d0", "429bd5", "4492ff", "5494ff", "5991f8", "6a94ff", "6b93ff",
                "597cf5", "6f8fff", "5b79ff", "738cff", "798aff", "6172ff", "676bf7", "676bff")),
    ("7FA082", ("3dbd4a", "3eb26d", "41a6a5", "5ea4a4")),
)
PREMIUM_PLUMA = {telegram: pluma for pluma, colors in PREMIUM_SHADES for telegram in colors}
_PREMIUM_UI = "submodules/PremiumUI/Sources/"
_PREMIUM_GRADIENT = (("0077ff", 1), ("6b93ff", 1), ("8878ff", 1), ("e46ace", 1))
_PREMIUM_STAR = (("6a94ff", 1), ("9472fd", 1), ("e26bd3", 1))
_PREMIUM_BADGE = (("6b93ff", 2), ("8d77ff", 1), ("b56eec", 2))
_PREMIUM_BOOST = (("9076ff", 1), ("bc6de8", 1))
_PREMIUM_BOOST_BADGE = (("9076FF", 1), ("B86DEA", 1))
# (file, (Telegram's Premium colour as upstream writes it, its literals there)):
# every literal of these colours in these files is Premium's.
PREMIUM_COLORS = (
    (_PREMIUM_UI + "PremiumIntroScreen.swift", (
        ("0077ff", 1), ("6b93ff", 1), ("8878ff", 3), ("e46ace", 1), ("6a94ff", 1), ("9472fd", 1), ("e26bd3", 1),
        ("597cf5", 1), ("ef6922", 2), ("e95a2c", 1), ("e74e33", 2), ("e54937", 2), ("e3433c", 1), ("db374b", 2),
        ("cb3e6d", 1), ("bc4395", 3), ("ab4ac4", 2), ("a34cd7", 1), ("9b4fed", 2), ("8958ff", 3), ("676bff", 4),
        ("6172ff", 1), ("5b79ff", 2), ("4492ff", 2), ("429bd5", 1), ("41a6a5", 2), ("3eb26d", 1), ("3dbd4a", 1),
        ("0088ff", 1))),
    (_PREMIUM_UI + "PremiumDemoScreen.swift", (("0077ff", 2), ("6b93ff", 2), ("8878ff", 2), ("e46ace", 2), ("7f76f4", 1))),
    (_PREMIUM_UI + "PremiumLimitScreen.swift", _PREMIUM_GRADIENT + (("007afe", 2), ("5494ff", 2), ("9671ff", 1))),
    (_PREMIUM_UI + "PremiumLimitsListScreen.swift", _PREMIUM_GRADIENT + (("7f76f4", 1), ("7169ff", 1))),
    (_PREMIUM_UI + "PremiumPrivacyScreen.swift", _PREMIUM_GRADIENT),
    (_PREMIUM_UI + "PremiumBoostLevelsScreen.swift", _PREMIUM_GRADIENT + _PREMIUM_BOOST),
    (_PREMIUM_UI + "PremiumGiftCodeScreen.swift", _PREMIUM_STAR),
    (_PREMIUM_UI + "CreateGiveawayHeaderItem.swift", _PREMIUM_STAR),
    (_PREMIUM_UI + "GiftOptionItem.swift", _PREMIUM_BADGE),
    (_PREMIUM_UI + "IncreaseLimitFooterItem.swift", _PREMIUM_GRADIENT),
    (_PREMIUM_UI + "IncreaseLimitHeaderItem.swift", _PREMIUM_GRADIENT + (("007afe", 1), ("5494ff", 1))),
    (_PREMIUM_UI + "BusinessPageComponent.swift", (
        ("ef6922", 1), ("e54937", 1), ("db374b", 1), ("bc4395", 1), ("9b4fed", 1), ("8958ff", 1), ("676bff", 1),
        ("0088ff", 1))),
    (_PREMIUM_UI + "LimitsPageComponent.swift", (
        ("df7138", 1), ("d6593f", 1), ("ca4550", 1), ("bc496d", 1), ("ae4c92", 1), ("9153e5", 1), ("825af6", 1),
        ("676bf7", 2), ("5991f8", 1), ("5b99d0", 1), ("5ea4a4", 1))),
    (_PREMIUM_UI + "StoriesPageComponent.swift", (
        ("bb6de8", 1), ("738cff", 1), ("8f76ff", 1), ("0088ff", 1), ("798aff", 1), ("ac64f3", 1), ("c456ae", 1),
        ("e95d44", 1), ("f2822a", 1), ("e79519", 1), ("e7ad19", 1))),
    ("submodules/AttachmentUI/Sources/AttachmentPanel.swift", (("0077ff", 2), ("6b93ff", 1), ("8878ff", 2), ("e46ace", 1))),
    ("submodules/StatisticsUI/Sources/BoostHeaderItem.swift", _PREMIUM_GRADIENT + (("6f8fff", 1), ("908eff", 1))),
    ("submodules/StatisticsUI/Sources/BoostLevelHeaderItem.swift", _PREMIUM_GRADIENT),
    ("submodules/StickerPeekUI/Sources/StickerPreviewPeekContent.swift", _PREMIUM_GRADIENT),
    ("submodules/TelegramPresentationData/Sources/Resources/PresentationResourcesItemList.swift", _PREMIUM_BADGE),
    ("submodules/TelegramPresentationData/Sources/Resources/PresentationResourcesSettings.swift", _PREMIUM_BADGE),
    (_SETTINGS_UI + "Themes/ThemeSettingsAppIconItem.swift", _PREMIUM_BOOST_BADGE),
    (_UI_COMPONENTS + "Settings/BoostLevelIconComponent/Sources/BoostLevelIconComponent.swift", _PREMIUM_BOOST_BADGE),
    (_UI_COMPONENTS + "Chat/ChatTextInputPanelNode/Sources/BoostSlowModeButton.swift", _PREMIUM_BOOST),
    (_UI_COMPONENTS + "EntityKeyboard/Sources/EmojiPagerContentComponent.swift", _PREMIUM_GRADIENT),
    (_UI_COMPONENTS + "EntityKeyboard/Sources/EntityKeyboardTopPanelComponent.swift",
     (("6B93FF", 2), ("976FFF", 1), ("E46ACE", 2))),
    (_UI_COMPONENTS + "Gifts/GiftDemoScreen/Sources/GiftDemoScreen.swift", _PREMIUM_GRADIENT + (("7f76f4", 1),)),
    (_UI_COMPONENTS + "PremiumAlertController/Sources/PremiumAlertController.swift", _PREMIUM_STAR),
    (_UI_COMPONENTS + "SendInviteLinkScreen/Sources/SendInviteLinkScreen.swift", _PREMIUM_GRADIENT),
    (_UI_COMPONENTS + "Stars/StarsAvatarComponent/Sources/StarsAvatarComponent.swift", _PREMIUM_BADGE),
    (_UI_COMPONENTS + "Stars/StarsImageComponent/Sources/StarsImageComponent.swift", _PREMIUM_BADGE),
    (_UI_COMPONENTS + "Stars/StarsTransactionScreen/Sources/StarsTransactionScreen.swift", (("9671ff", 1),)),
)
PREMIUM_STAR = _UI_COMPONENTS + "Premium/PremiumStarComponent/Sources/PremiumStarComponent.swift"
PREMIUM_PRIVACY_ICON = _SETTINGS_UI + "Privacy and Security/SelectivePrivacySettingsController.swift"
# (file, text, replacement, how many times).
PREMIUM_EDITS = (
    (PREMIUM_STAR, src(" " * 20, """
        } else {
            particleSystem.particleColorVariation = SCNVector4Make(0.12, 0.03, 0.035, 0.0)
            if animated {
                particleSystem.particleColor = UIColor(rgb: 0xaa69ea)
            }
        }
    """), src(" " * 20, """
        } else {
            // pluma: the sparkles in the palette from the first frame, not the scene's purple, and
            // without a spread of hue that would take them out of it.
            particleSystem.particleColorVariation = SCNVector4Make(0.0, 0.03, 0.035, 0.0)
            particleSystem.particleColor = UIColor(rgb: 0x5b7a5e)
        }
    """), 1),
    (PREMIUM_PRIVACY_ICON, src(" " * 8, """
        if let gradientImage = UIImage(bundleImageName: "Premium/PremiumIconBackground"), let cgImage = gradientImage.cgImage {
            context.draw(cgImage, in: CGRect(origin: CGPoint(), size: size))
        }
    """), src(" " * 8, """
        // pluma: Premium's gradient in the palette, not Telegram's picture of it.
        let colors: [CGColor] = [UIColor(rgb: 0x6f8f72).cgColor, UIColor(rgb: 0x5b7a5e).cgColor, UIColor(rgb: 0x4f6e52).cgColor]
        var locations: [CGFloat] = [0.0, 0.5, 1.0]
        if let gradient = CGGradient(colorsSpace: deviceColorSpace, colors: colors as CFArray, locations: &locations) {
            context.drawLinearGradient(gradient, start: CGPoint(x: 0.0, y: 0.0), end: CGPoint(x: size.width, y: size.height), options: CGGradientDrawingOptions())
        }
    """), 1),
)
# What each of them takes away, which must not come back elsewhere in its file.
PREMIUM_GONE = {
    PREMIUM_STAR: ("0xaa69ea", "the star's sparkles are Telegram's purple"),
    PREMIUM_PRIVACY_ICON: ('"Premium/PremiumIconBackground"', "the Premium category draws Telegram's gradient"),
}
PREMIUM_COLOR = re.compile(r"\b0x([0-9A-Fa-f]{6})\b")
UPSTREAM_PATHS += tuple(sorted(({rel for rel, _ in PREMIUM_COLORS} | {rel for rel, _, _, _ in PREMIUM_EDITS})
                               - set(UPSTREAM_PATHS)))


def premium_shade(color):
    """Pluma's shade of a Premium colour of Telegram's, in the case upstream writes it."""
    pluma = PREMIUM_PLUMA[color.lower()]
    return pluma.upper() if color.isupper() else pluma.lower()


def patch_premium_colors(tree):
    for rel, colors in PREMIUM_COLORS:
        text = tree.read(rel)
        expected = dict(colors)
        found = {}

        def recolor(m):
            color = m.group(1)
            if color.lower() not in PREMIUM_PLUMA:
                return m.group(0)
            found[color] = found.get(color, 0) + 1
            if color not in expected:
                return m.group(0)
            return "0x" + premium_shade(color)

        new = PREMIUM_COLOR.sub(recolor, text)
        if found != expected:
            raise PatchError(f"{rel}: Premium's colours {sorted(found.items())}, expected {sorted(expected.items())}; "
                             "upstream changed them")
        tree.write(rel, new)
    for rel, old, new, count in PREMIUM_EDITS:
        tree.replace_lines(rel, old, new, count=count)


def verify_premium_colors(tree):
    for rel, colors in PREMIUM_COLORS:
        text = tree.read(rel)
        left = sorted({c.lower() for c in PREMIUM_COLOR.findall(text)} & set(PREMIUM_PLUMA))
        if left:
            raise PatchError(f"{rel}: Premium's colour 0x{left[0]} of Telegram's is still there")
        shades = {}
        for color, count in colors:
            shades[premium_shade(color)] = shades.get(premium_shade(color), 0) + count
        for shade, count in shades.items():
            if len(re.findall(rf"\b0x{shade}\b", text)) < count:
                raise PatchError(f"{rel}: fewer than {count} literals of 0x{shade}, Pluma's shade of Premium's colours")
    for rel, old, new, count in PREMIUM_EDITS:
        text = tree.read(rel)
        if re.search(lines_pattern(old), text) or text.count(new) != count:
            raise PatchError(f"{rel}: {new.strip().splitlines()[0][:60]!r} is not where the patch put it")
        # Nor anywhere else in the file.
        gone, what = PREMIUM_GONE[rel]
        if re.search(re.escape(gone), text, re.IGNORECASE):
            raise PatchError(f"{rel}: {what} again")


# --- CDN downloads: MtProtoKit and the HTTPS CDN (tasks 102, 107) -------------
#
# Task 102 of the server repository (ADR 0065): large files come from Pluma's
# CDN, as Telegram's do. FetchV2 asks upload.getFile for a CDN redirect
# (flags.1, cdn_supported, line 974) only on the Rust engine (fastDownloads,
# 505), and the same property guards every fallback of the CDN branches: an
# upload.getCdnFile error (952-956), hash checks that keep failing (635, 647,
# 1158) and a reupload of a single block (1092). Without them a CDN error or a
# reupload request fails the whole download (952-956, 1114-1115 and the
# reuploadingToCdn state, 761-800), so turning on the flag alone would break
# downloads. On iOS the engine is MtProtoKit (NETWORK_ENGINE_DEFAULT), so the
# flag and these branches no longer depend on it: cdnFallbacks is always on,
# and the flag is sent until the download has fallen back to its datacenter
# for good (cdnDisabled, fallBackToMaster). A redirect keeps the ranges
# already fetched from the datacenter (1087), as upstream does on the Rust
# engine. What stays on fastDownloads is the engine's own flow control: the
# parts in flight (512-513), the adaptive window (693) and part sizes (1045),
# which MtProtoKit's request manager does not need. Android and tdesktop ask
# for redirects on every download (FileLoadOperation.java 2465-2470,
# download_manager_mtproto.cpp 580-582).
#
# Task 107 (ADR 0071): the CDN is HTTPS. The session says it takes it with
# pluma_cdn = 1 in the params of initConnection (BuildConfig.m, next to
# tz_offset, 157-158), and the server redirects only such sessions. A
# redirect whose file_token starts with PLH1 carries the address of the file's
# cipher (CdnHttpsFetch.swift, new): FetchV2 fetches each part there with a
# Range request instead of upload.getCdnFile (903-956), decrypts it with the
# same code, now shared (925-939), and checks it against the hashes before a
# byte reaches the file (595-640), the redirect's own first (1001). Parts are
# 512 KB up to 1 MB (1077-1086). 403 or 410 is an expired address: a new one
# from the master, as FILE_TOKEN_INVALID (1107-1111, at most 3 times); any
# other failure, a wrong hash included, sends the rest of the download to the
# master without the flag; upload.reuploadCdnFile is never called. The flag
# is sent only for a file of known size, without a proxy (Network.swift
# 1181-1190: MTProxy, SOCKS5 and WEB proxies carry MTProto only) and outside a
# 10-minute pause after transport failures of 3 downloads. A file's last part
# reaches past its end (alignPartFetchRange), while its last hash covers only
# the bytes there are: the hashes a part needs are those of the bytes it got
# (592, 657). A redirect without PLH1 is upstream's CDN datacenter, which the
# server does not send. A development build (configure.sh dev) also takes
# plain HTTP to the development server's address, for the stand's fake CDN.
FETCH_V2 = "submodules/TelegramCore/Sources/Network/FetchV2.swift"
CDN_HTTPS = "submodules/TelegramCore/Sources/Network/CdnHttpsFetch.swift"
CDN_HTTPS_DEV_MARK = "@DEV_HTTP@\n"
CDN_HTTPS_SOURCE = r'''import Foundation
import SwiftSignalKit
import MtProtoKit

// pluma: large files over HTTPS from the server's CDN (task 107 of the server repository, ADR 0071).
//
// The server answers upload.getFile with cdn_supported by an upload.fileCdnRedirect whose file_token is
// "PLH1" | file id (32 bytes) | expiry (uint32, big-endian) | address (UTF-8, to the end). FetchV2 fetches the
// cipher of each block from that address with a Range request, and decrypts and checks it as it does a block of
// upload.getCdnFile: the key, the IV and the hashes come from the master over MTProto only. A redirect without
// the tag is upstream's CDN datacenter, which the server does not send.

private let cdnHttpsTokenTag: [UInt8] = [0x50, 0x4c, 0x48, 0x31]
private let cdnHttpsTokenHeaderLength = 4 + 32 + 4

// Parts of the HTTPS CDN: 512 KB up to 1 MB, aligned by the 128 KB of a hash block; as many in flight as the
// session keeps connections to the host.
let cdnHttpsPartSize: Int64 = 512 * 1024
let cdnHttpsMaxPartSize: Int64 = 1024 * 1024
let cdnHttpsPendingParts = 4

private let cdnHttpsSilenceTimeout: Double = 10.0
private let cdnHttpsRequestTimeout: Double = 30.0
private let cdnHttpsRetryDelay: ClosedRange<Double> = 0.3 ... 0.8
private let cdnHttpsPauseAfterFailures = 3
private let cdnHttpsPauseDuration: Double = 10.0 * 60.0

enum CdnHttpsToken {
    // Not the server's HTTPS redirect: upstream's CDN datacenter.
    case notHttps
    // The tag, but no address the client takes: the download goes on from the master.
    case invalid
    case url(URL)
}

func cdnHttpsParseToken(_ token: Data) -> CdnHttpsToken {
    let bytes = [UInt8](token)
    if bytes.count < cdnHttpsTokenTag.count || Array(bytes[0 ..< cdnHttpsTokenTag.count]) != cdnHttpsTokenTag {
        return .notHttps
    }
    if bytes.count <= cdnHttpsTokenHeaderLength {
        return .invalid
    }
    let raw = bytes[cdnHttpsTokenHeaderLength...]
    // Visible ASCII without the characters an address escapes: URL(string:) would escape them itself, and the
    // request would go to another address than the server's.
    let escaped = Set("\"<>\\^`{|}".utf8)
    for byte in raw {
        if byte <= 0x20 || byte >= 0x7f || escaped.contains(byte) {
            return .invalid
        }
    }
    guard let string = String(bytes: raw, encoding: .utf8), let url = URL(string: string), let host = url.host, !host.isEmpty, url.user == nil, url.password == nil else {
        return .invalid
    }
    if string.hasPrefix("https://") {
        return .url(url)
    }
@DEV_HTTP@
    return .invalid
}

private struct CdnHttpsPause {
    var failedDownloads = Set<Int64>()
    var pausedUntil: Double = 0.0
}

private let cdnHttpsPause = Atomic<CdnHttpsPause>(value: CdnHttpsPause())

// Whether a download may ask the server for a redirect now. Not with a proxy (MTProxy, SOCKS5, WEB): the request
// to the CDN would go around it. Not for 10 minutes after transport failures of 3 downloads in a row.
func cdnHttpsIsAvailable(network: Network) -> Bool {
    if network.isProxyActive {
        return false
    }
    let timestamp = CFAbsoluteTimeGetCurrent()
    return cdnHttpsPause.with { $0.pausedUntil <= timestamp }
}

func cdnHttpsProxyAllows(network: Network) -> Bool {
    return !network.isProxyActive
}

private func cdnHttpsReportSuccess() {
    let _ = cdnHttpsPause.modify { current in
        var updated = current
        updated.failedDownloads.removeAll()
        return updated
    }
}

private func cdnHttpsReportTransportFailure(downloadId: Int64) {
    var paused = false
    let _ = cdnHttpsPause.modify { current in
        var updated = current
        updated.failedDownloads.insert(downloadId)
        if updated.failedDownloads.count >= cdnHttpsPauseAfterFailures {
            updated.failedDownloads.removeAll()
            updated.pausedUntil = CFAbsoluteTimeGetCurrent() + cdnHttpsPauseDuration
            paused = true
        }
        return updated
    }
    if paused {
        Logger.shared.log("CdnHttps", "\(cdnHttpsPauseAfterFailures) downloads failed in a row, downloads go to the master for \(Int(cdnHttpsPauseDuration / 60.0)) minutes")
    }
}

// The cipher of a CDN block at offset, decrypted: AES-256-CTR with the redirect's key, the last 4 bytes of its IV
// the offset / 16 (big-endian). The same for upload.getCdnFile and the HTTPS CDN.
func cdnDecryptPart(_ data: Data, offset: Int64, key: Data, iv: Data) -> Data? {
    var partIv = iv
    let partIvCount = partIv.count
    partIv.withUnsafeMutableBytes { rawBytes -> Void in
        let bytes = rawBytes.baseAddress!.assumingMemoryBound(to: UInt8.self)
        var ivOffset: Int32 = Int32(clamping: (offset / 16)).bigEndian
        memcpy(bytes.advanced(by: partIvCount - 4), &ivOffset, 4)
    }
    return MTAesCtrDecrypt(data, key, partIv)
}

enum CdnHttpsPartResult {
    // The cipher of the range, exactly.
    case data(Data)
    // 403 or 410: the address expired or the CDN does not take its signature; a new one comes from the master.
    case addressExpired
    // Anything else: the download goes on from the master.
    case failed
}

// The cipher of range (clipped to the file) from the address of a redirect.
func cdnHttpsFetchPart(url: URL, range: Range<Int64>, fileSize: Int64, downloadId: Int64, statsBasePath: String, statsCategory: MediaResourceStatsCategory) -> Signal<CdnHttpsPartResult, NoError> {
    return Signal { subscriber in
        let clipped = range.lowerBound ..< min(range.upperBound, fileSize)
        if clipped.isEmpty {
            subscriber.putNext(.failed)
            subscriber.putCompletion()
            return EmptyDisposable
        }
        let request = CdnHttpsPartRequest(url: url, range: clipped, fileSize: fileSize, downloadId: downloadId, completion: { result, isCellular in
            if case let .data(data) = result {
                let bytes = Int64(data.count)
                updateNetworkUsageStats(basePath: statsBasePath, category: statsCategory, delta: NetworkUsageStatsConnectionsEntry(
                    cellular: NetworkUsageStatsDirectionsEntry(incoming: isCellular ? bytes : 0, outgoing: 0),
                    wifi: NetworkUsageStatsDirectionsEntry(incoming: isCellular ? 0 : bytes, outgoing: 0)
                ))
            }
            subscriber.putNext(result)
            subscriber.putCompletion()
        })
        request.start()
        return ActionDisposable {
            request.cancel()
        }
    }
}

private enum CdnHttpsOutcome {
    case success(Data, isCellular: Bool)
    case expired(Int)
    // A network error, a silence of 10 s or 5xx: retried once.
    case transient(String)
    // TLS or the whole request past 30 s: not retried.
    case transport(String)
    // An answer the client does not take: not a failure of the transport.
    case rejected(String)
    case cancelled
}

// One request of a part with its one retry.
private final class CdnHttpsPartRequest {
    private let url: URL
    private let range: Range<Int64>
    private let fileSize: Int64
    private let downloadId: Int64
    private let completion: (CdnHttpsPartResult, Bool) -> Void
    private let host: String

    private let lock = NSLock()
    private var task: URLSessionDataTask?
    private var cancelled = false

    init(url: URL, range: Range<Int64>, fileSize: Int64, downloadId: Int64, completion: @escaping (CdnHttpsPartResult, Bool) -> Void) {
        self.url = url
        self.range = range
        self.fileSize = fileSize
        self.downloadId = downloadId
        self.completion = completion
        self.host = url.host ?? ""
    }

    func start() {
        self.attempt(1)
    }

    func cancel() {
        self.lock.lock()
        self.cancelled = true
        let task = self.task
        self.task = nil
        self.lock.unlock()
        task?.cancel()
    }

    private func attempt(_ number: Int) {
        self.lock.lock()
        defer {
            self.lock.unlock()
        }
        if self.cancelled {
            return
        }
        self.task = cdnHttpsTasks.start(session: cdnHttpsSession, url: self.url, range: self.range, fileSize: self.fileSize, completion: { [weak self] outcome in
            self?.finish(attempt: number, outcome: outcome)
        })
    }

    private func finish(attempt: Int, outcome: CdnHttpsOutcome) {
        self.lock.lock()
        let cancelled = self.cancelled
        self.task = nil
        self.lock.unlock()
        if cancelled {
            return
        }
        let offset = self.range.lowerBound
        switch outcome {
        case let .success(data, isCellular):
            cdnHttpsReportSuccess()
            self.completion(.data(data), isCellular)
        case let .expired(status):
            Logger.shared.log("CdnHttps", "\(self.host): \(status) at \(offset), asking for a new address")
            self.completion(.addressExpired, false)
        case let .transient(reason):
            if attempt == 1 {
                Logger.shared.log("CdnHttps", "\(self.host): \(reason) at \(offset), retrying")
                DispatchQueue.global(qos: .utility).asyncAfter(deadline: .now() + Double.random(in: cdnHttpsRetryDelay), execute: { [weak self] in
                    self?.attempt(2)
                })
            } else {
                Logger.shared.log("CdnHttps", "\(self.host): \(reason) at \(offset) again")
                cdnHttpsReportTransportFailure(downloadId: self.downloadId)
                self.completion(.failed, false)
            }
        case let .transport(reason):
            Logger.shared.log("CdnHttps", "\(self.host): \(reason) at \(offset)")
            cdnHttpsReportTransportFailure(downloadId: self.downloadId)
            self.completion(.failed, false)
        case let .rejected(reason):
            Logger.shared.log("CdnHttps", "\(self.host): \(reason) at \(offset)")
            self.completion(.failed, false)
        case .cancelled:
            break
        }
    }
}

private enum CdnHttpsResponseCheck {
    case accepted(Int64)
    case outcome(CdnHttpsOutcome)
}

// Only 206 with Content-Range "bytes a-b/total" for exactly the range asked for, total the file's size, and a body
// of b - a + 1 bytes without content coding.
private func cdnHttpsCheckResponse(_ response: URLResponse, range: Range<Int64>, fileSize: Int64) -> CdnHttpsResponseCheck {
    guard let response = response as? HTTPURLResponse else {
        return .outcome(.rejected("not an HTTP answer"))
    }
    switch response.statusCode {
    case 206:
        break
    case 403, 410:
        return .outcome(.expired(response.statusCode))
    case 500 ... 599:
        return .outcome(.transient("\(response.statusCode)"))
    default:
        return .outcome(.rejected("\(response.statusCode)"))
    }
    let expected = "bytes \(range.lowerBound)-\(range.upperBound - 1)/\(fileSize)"
    guard let contentRange = cdnHttpsHeader(response, "Content-Range"), contentRange == expected else {
        return .outcome(.rejected("206 for another range"))
    }
    if let coding = cdnHttpsHeader(response, "Content-Encoding"), coding.lowercased() != "identity" {
        return .outcome(.rejected("206 with content coding"))
    }
    let length = range.upperBound - range.lowerBound
    if let contentLength = cdnHttpsHeader(response, "Content-Length"), contentLength != "\(length)" {
        return .outcome(.rejected("206 of another length"))
    }
    return .accepted(length)
}

// A header of the response, its name in any case. value(forHTTPHeaderField:) is macOS 10.15 and later; the macOS app
// shares this core and runs from 10.13.
private func cdnHttpsHeader(_ response: HTTPURLResponse, _ name: String) -> String? {
    if #available(iOS 13.0, macOS 10.15, *) {
        return response.value(forHTTPHeaderField: name)
    }
    for (key, value) in response.allHeaderFields {
        if let key = key as? String, key.caseInsensitiveCompare(name) == .orderedSame {
            return value as? String
        }
    }
    return nil
}

private let cdnHttpsTlsErrors: Set<URLError.Code> = [
    .secureConnectionFailed,
    .serverCertificateHasBadDate,
    .serverCertificateUntrusted,
    .serverCertificateHasUnknownRoot,
    .serverCertificateNotYetValid,
    .clientCertificateRejected,
    .clientCertificateRequired,
    .appTransportSecurityRequiresSecureConnection
]

// The session of the HTTPS CDN and its requests: no cache, cookies or credentials, no redirects, no waiting for
// connectivity; a silence of 10 s or 30 s for the whole request fail it.
private final class CdnHttpsTasks: NSObject, URLSessionDataDelegate {
    private final class Entry {
        let range: Range<Int64>
        let fileSize: Int64
        let started: Double
        let completion: (CdnHttpsOutcome) -> Void
        var expectedLength: Int64 = 0
        var data = Data()
        var outcome: CdnHttpsOutcome?
        var isCellular = false

        init(range: Range<Int64>, fileSize: Int64, started: Double, completion: @escaping (CdnHttpsOutcome) -> Void) {
            self.range = range
            self.fileSize = fileSize
            self.started = started
            self.completion = completion
        }
    }

    private let lock = NSLock()
    private var entries: [Int: Entry] = [:]

    static func makeSession(delegate: CdnHttpsTasks) -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.httpCookieStorage = nil
        configuration.httpCookieAcceptPolicy = .never
        configuration.httpShouldSetCookies = false
        configuration.urlCredentialStorage = nil
        configuration.timeoutIntervalForRequest = cdnHttpsSilenceTimeout
        configuration.timeoutIntervalForResource = cdnHttpsRequestTimeout
        configuration.httpMaximumConnectionsPerHost = cdnHttpsPendingParts
        configuration.waitsForConnectivity = false
        let queue = OperationQueue()
        queue.name = "CdnHttps"
        queue.maxConcurrentOperationCount = 1
        return URLSession(configuration: configuration, delegate: delegate, delegateQueue: queue)
    }

    func start(session: URLSession, url: URL, range: Range<Int64>, fileSize: Int64, completion: @escaping (CdnHttpsOutcome) -> Void) -> URLSessionDataTask {
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: cdnHttpsSilenceTimeout)
        request.httpMethod = "GET"
        request.httpShouldHandleCookies = false
        request.setValue("bytes=\(range.lowerBound)-\(range.upperBound - 1)", forHTTPHeaderField: "Range")
        request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
        request.setValue("Pluma", forHTTPHeaderField: "User-Agent")
        let task = session.dataTask(with: request)
        let entry = Entry(range: range, fileSize: fileSize, started: CFAbsoluteTimeGetCurrent(), completion: completion)
        self.lock.lock()
        self.entries[task.taskIdentifier] = entry
        self.lock.unlock()
        task.resume()
        return task
    }

    private func entry(_ task: URLSessionTask) -> Entry? {
        self.lock.lock()
        defer {
            self.lock.unlock()
        }
        return self.entries[task.taskIdentifier]
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        // The redirect's answer itself is refused below.
        completionHandler(nil)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse, completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        guard let entry = self.entry(dataTask) else {
            completionHandler(.cancel)
            return
        }
        switch cdnHttpsCheckResponse(response, range: entry.range, fileSize: entry.fileSize) {
        case let .accepted(length):
            entry.expectedLength = length
            completionHandler(.allow)
        case let .outcome(outcome):
            entry.outcome = outcome
            completionHandler(.cancel)
        }
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard let entry = self.entry(dataTask), entry.outcome == nil else {
            return
        }
        entry.data.append(data)
        if Int64(entry.data.count) > entry.expectedLength {
            entry.outcome = .rejected("206 longer than its range")
            dataTask.cancel()
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didFinishCollecting metrics: URLSessionTaskMetrics) {
        guard let entry = self.entry(task) else {
            return
        }
        // isCellular is macOS 10.15 and later: before, the bytes count as Wi-Fi.
        if #available(iOS 13.0, macOS 10.15, *) {
            entry.isCellular = metrics.transactionMetrics.last?.isCellular ?? false
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        self.lock.lock()
        let entry = self.entries.removeValue(forKey: task.taskIdentifier)
        self.lock.unlock()
        guard let entry else {
            return
        }
        let outcome: CdnHttpsOutcome
        if let result = entry.outcome {
            outcome = result
        } else if let error = error as? URLError {
            if error.code == .cancelled {
                outcome = .cancelled
            } else if cdnHttpsTlsErrors.contains(error.code) {
                outcome = .transport("TLS error \(error.code.rawValue)")
            } else if error.code == .timedOut && CFAbsoluteTimeGetCurrent() - entry.started >= cdnHttpsRequestTimeout - 1.0 {
                outcome = .transport("request timeout")
            } else {
                outcome = .transient("network error \(error.code.rawValue)")
            }
        } else if error != nil {
            outcome = .transient("network error")
        } else if Int64(entry.data.count) == entry.expectedLength {
            outcome = .success(entry.data, isCellular: entry.isCellular)
        } else {
            outcome = .rejected("206 shorter than its range")
        }
        entry.completion(outcome)
    }
}

private let cdnHttpsTasks = CdnHttpsTasks()
private let cdnHttpsSession = CdnHttpsTasks.makeSession(delegate: cdnHttpsTasks)
'''


def cdn_https_source(dev_host):
    """CdnHttpsFetch.swift; a development build takes plain HTTP to
    dev_host as well."""
    dev = ""
    if dev_host:
        dev = src(" " * 4, f"""
            // A development build: plain HTTP to the development server only (ci/configure.sh dev).
            if string.hasPrefix("http://"), host == "{dev_host}" {{
                return .url(url)
            }}
            """)
    return CDN_HTTPS_SOURCE.replace(CDN_HTTPS_DEV_MARK, dev)


# A clipped range of a ready part: the bytes it got.
_CDN_RECEIVED = ("pendingReadyPart.fetchRange.lowerBound ..< (pendingReadyPart.fetchRange.lowerBound"
                 " + Int64(pendingReadyPart.fetchedData.count))")
CDN_DOWNLOAD_EDITS = (
    (FETCH_V2,
     "        let encryptionIv: Data\n"
     "        \n"
     "        init(\n"
     "            id: Int,\n"
     "            sourceDatacenterId: Int,\n"
     "            fileToken: Data,\n"
     "            encryptionKey: Data,\n"
     "            encryptionIv: Data\n"
     "        ) {\n"
     "            self.id = id\n"
     "            self.sourceDatacenterId = sourceDatacenterId\n"
     "            self.fileToken = fileToken\n"
     "            self.encryptionKey = encryptionKey\n"
     "            self.encryptionIv = encryptionIv\n"
     "        }\n",
     "        let encryptionIv: Data\n"
     "        // pluma: the address of the HTTPS CDN and the hashes of its redirect; nil for a CDN datacenter (task 107).\n"
     "        let httpsUrl: URL?\n"
     "        let httpsHashes: [Api.FileHash]\n"
     "        \n"
     "        init(\n"
     "            id: Int,\n"
     "            sourceDatacenterId: Int,\n"
     "            fileToken: Data,\n"
     "            encryptionKey: Data,\n"
     "            encryptionIv: Data,\n"
     "            httpsUrl: URL? = nil,\n"
     "            httpsHashes: [Api.FileHash] = []\n"
     "        ) {\n"
     "            self.id = id\n"
     "            self.sourceDatacenterId = sourceDatacenterId\n"
     "            self.fileToken = fileToken\n"
     "            self.encryptionKey = encryptionKey\n"
     "            self.encryptionIv = encryptionIv\n"
     "            self.httpsUrl = httpsUrl\n"
     "            self.httpsHashes = httpsHashes\n"
     "        }\n"),
    (FETCH_V2,
     "        private let fastDownloads: Bool\n",
     "        private let fastDownloads: Bool\n"
     "        // pluma: CDN redirects and their fallbacks on any network engine, not only the Rust one (task 102).\n"
     "        private let cdnFallbacks = true\n"),
    (FETCH_V2,
     "                            if state.completedHashRanges.isSuperset(of: RangeSet<Int64>(pendingReadyPart.fetchRange)) {\n",
     "                            // pluma: the hashes of the bytes the part got; the file's last part reaches past its end (task 107).\n"
     f"                            if state.completedHashRanges.isSuperset(of: RangeSet<Int64>({_CDN_RECEIVED})) {{\n"),
    (FETCH_V2,
     "                                    if self.fastDownloads {\n"
     "                                        self.cdnVerificationFailures += 1\n",
     "                                    if self.cdnFallbacks {\n"
     "                                        self.cdnVerificationFailures += 1\n"
     "                                        // pluma: a part of the HTTPS CDN that fails its hash ends the CDN for this download (task 107).\n"
     "                                        if case let .cdn(cdnData) = state.fetchLocation, cdnData.httpsUrl != nil {\n"
     "                                            self.cdnVerificationFailures = maxCdnFailuresBeforeFallback\n"
     "                                        }\n"),
    (FETCH_V2,
     "                if self.fastDownloads, self.cdnVerificationFailures >= maxCdnFailuresBeforeFallback, ",
     "                if self.cdnFallbacks, self.cdnVerificationFailures >= maxCdnFailuresBeforeFallback, "),
    (FETCH_V2,
     "                        requiredHashRanges.formUnion(RangeSet<Int64>(pendingReadyPart.fetchRange))\n",
     f"                        requiredHashRanges.formUnion(RangeSet<Int64>({_CDN_RECEIVED}))\n"),
    (FETCH_V2,
     "                let requestedOffset = part.fetchRange.lowerBound\n"
     "                \n"
     "                let throughputMeter = self.network.downloadThroughputMeter\n"
     "                filePartRequest = self.network.multiplexedRequestManager.requestWithAdditionalInfo(\n"
     "                    to: .cdn(cdnData.id),\n",
     "                let requestedOffset = part.fetchRange.lowerBound\n"
     "                \n"
     + src(" " * 16, """
         // pluma: the part over HTTPS from the server's CDN (task 107). 403 or 410 is an expired address: a new
         // one from the master, as for FILE_TOKEN_INVALID; any other failure sends the download there for good.
         if let httpsUrl = cdnData.httpsUrl {
             guard let fileSize = self.knownSize, cdnHttpsProxyAllows(network: self.network) else {
                 filePartRequest = Signal<FilePartResult, NoError>.single(.cdnFailure(sourceDatacenterId: cdnData.sourceDatacenterId, error: "CDN_HTTPS_UNAVAILABLE"))
                 break
             }
             let statsCategory = (self.parameters?.tag as? TelegramMediaResourceFetchTag)?.statsCategory ?? .generic
             filePartRequest = cdnHttpsFetchPart(url: httpsUrl, range: fetchRange, fileSize: fileSize, downloadId: self.consumerId, statsBasePath: self.network.basePath, statsCategory: statsCategory)
             |> map { result -> FilePartResult in
                 switch result {
                 case let .data(fetchedData):
                     guard let decryptedData = cdnDecryptPart(fetchedData, offset: requestedOffset, key: cdnData.encryptionKey, iv: cdnData.encryptionIv) else {
                         return .cdnFailure(sourceDatacenterId: cdnData.sourceDatacenterId, error: "CDN_HTTPS_DECRYPTION_FAILED")
                     }
                     return .data(data: decryptedData, verifyPartHashData: VerifyPartHashData(fetchRange: fetchRange, fetchedData: fetchedData))
                 case .addressExpired:
                     return .cdnFailure(sourceDatacenterId: cdnData.sourceDatacenterId, error: "FILE_TOKEN_INVALID")
                 case .failed:
                     return .cdnFailure(sourceDatacenterId: cdnData.sourceDatacenterId, error: "CDN_HTTPS_FAILED")
                 }
             }
             break
         }
         """)
     + "                \n"
     + "                let throughputMeter = self.network.downloadThroughputMeter\n"
     "                filePartRequest = self.network.multiplexedRequestManager.requestWithAdditionalInfo(\n"
     "                    to: .cdn(cdnData.id),\n"),
    (FETCH_V2,
     "                            var partIv = cdnData.encryptionIv\n"
     "                            let partIvCount = partIv.count\n"
     "                            partIv.withUnsafeMutableBytes { rawBytes -> Void in\n"
     "                                let bytes = rawBytes.baseAddress!.assumingMemoryBound(to: UInt8.self)\n"
     "                                var ivOffset: Int32 = Int32(clamping: (requestedOffset / 16)).bigEndian\n"
     "                                memcpy(bytes.advanced(by: partIvCount - 4), &ivOffset, 4)\n"
     "                            }\n"
     "                            \n"
     "                            let fetchedData = bytes.makeData()\n"
     "                            guard let decryptedData = MTAesCtrDecrypt(fetchedData, cdnData.encryptionKey, partIv) else {\n",
     "                            // pluma: the decryption, shared with the HTTPS CDN (CdnHttpsFetch.swift, task 107).\n"
     "                            let fetchedData = bytes.makeData()\n"
     "                            guard let decryptedData = cdnDecryptPart(fetchedData, offset: requestedOffset, key: cdnData.encryptionKey, iv: cdnData.encryptionIv) else {\n"),
    (FETCH_V2,
     "                |> `catch` { [fastDownloads = self.fastDownloads] error -> Signal<FilePartResult, NoError> in\n"
     "                    if fastDownloads {\n",
     "                |> `catch` { [cdnFallbacks = self.cdnFallbacks] error -> Signal<FilePartResult, NoError> in\n"
     "                    if cdnFallbacks {\n"),
    (FETCH_V2,
     "                                flags: self.fastDownloads && !self.cdnDisabled ? (1 << 1) : 0,\n",
     "                                // pluma: for a file of known size, without a proxy or a pause of the HTTPS CDN (task 107).\n"
     "                                flags: self.cdnFallbacks && !self.cdnDisabled && self.knownSize != nil && cdnHttpsIsAvailable(network: self.network) ? (1 << 1) : 0,\n"),
    (FETCH_V2,
     "                                return .cdnRedirect(CdnData(\n"
     "                                    id: Int(dcId),\n"
     "                                    sourceDatacenterId: sourceDatacenterId,\n"
     "                                    fileToken: fileToken.makeData(),\n"
     "                                    encryptionKey: encryptionKey,\n"
     "                                    encryptionIv: encryptionIv\n"
     "                                ))\n",
     src(" " * 32, """
         // pluma: a token of the server's HTTPS CDN carries the address (task 107); a token the client does not
         // take sends this download to the master for good.
         var httpsUrl: URL?
         switch cdnHttpsParseToken(fileToken.makeData()) {
         case .notHttps:
             break
         case .invalid:
             return .cdnFailure(sourceDatacenterId: sourceDatacenterId, error: "CDN_HTTPS_TOKEN_INVALID")
         case let .url(url):
             httpsUrl = url
         }
         return .cdnRedirect(CdnData(
             id: Int(dcId),
             sourceDatacenterId: sourceDatacenterId,
             fileToken: fileToken.makeData(),
             encryptionKey: encryptionKey,
             encryptionIv: encryptionIv,
             httpsUrl: httpsUrl,
             httpsHashes: httpsUrl != nil ? fileHashes : []
         ))
         """)),
    (FETCH_V2,
     "                        let cdnState = FetchImpl.FetchingState(\n"
     "                            fetchLocation: .cdn(cdnData),\n"
     "                            partSize: self.cdnPartSize,\n"
     "                            minPartSize: self.cdnPartSize,\n"
     "                            maxPartSize: self.cdnPartSize * 2,\n"
     "                            partAlignment: self.cdnPartSize,\n"
     "                            partDivision: 1 * 1024 * 1024,\n"
     "                            maxPendingParts: self.cdnPendingParts,\n",
     "                        // pluma: over HTTPS, parts of 512 KB up to 1 MB, as many in flight as connections (task 107).\n"
     "                        let isHttps = cdnData.httpsUrl != nil\n"
     "                        let cdnState = FetchImpl.FetchingState(\n"
     "                            fetchLocation: .cdn(cdnData),\n"
     "                            partSize: isHttps ? cdnHttpsPartSize : self.cdnPartSize,\n"
     "                            minPartSize: self.cdnPartSize,\n"
     "                            maxPartSize: isHttps ? cdnHttpsMaxPartSize : self.cdnPartSize * 2,\n"
     "                            partAlignment: self.cdnPartSize,\n"
     "                            partDivision: 1 * 1024 * 1024,\n"
     "                            maxPendingParts: isHttps ? cdnHttpsPendingParts : self.cdnPendingParts,\n"),
    (FETCH_V2,
     "                        if self.fastDownloads {\n"
     "                            cdnState.completedRanges = state.completedRanges\n"
     "                        }\n",
     "                        if self.cdnFallbacks {\n"
     "                            cdnState.completedRanges = state.completedRanges\n"
     "                        }\n"
     "                        // pluma: the redirect's hashes, so the first parts do not wait for upload.getCdnFileHashes (task 107).\n"
     "                        if isHttps {\n"
     "                            self.storeHashes(cdnData.httpsHashes, into: cdnState)\n"
     "                        }\n"),
    (FETCH_V2,
     "                    case let .cdnRefresh(cdnData, refreshToken):\n"
     "                        if self.fastDownloads {\n",
     "                    case let .cdnRefresh(cdnData, refreshToken):\n"
     "                        if self.cdnFallbacks {\n"),
    (FETCH_V2,
     "                    if self.fastDownloads, case let .cdn(cdnData) = state.fetchLocation {\n",
     "                    if self.cdnFallbacks, case let .cdn(cdnData) = state.fetchLocation {\n"),
    (NETWORK,
     "    private let webProxyActive: ValuePromise<Bool>\n",
     "    private let webProxyActive: ValuePromise<Bool>\n"
     "    // pluma: whether a proxy (MTProxy, SOCKS5, WEB) is on; the HTTPS CDN would go around it (task 107).\n"
     "    private let proxyActive: Atomic<Bool>\n"
     "    public var isProxyActive: Bool {\n"
     "        return self.proxyActive.with { $0 }\n"
     "    }\n"),
    (NETWORK,
     "        self.webProxyActive = ValuePromise<Bool>(initialWebProxyActive, ignoreRepeated: true)\n",
     "        self.webProxyActive = ValuePromise<Bool>(initialWebProxyActive, ignoreRepeated: true)\n"
     "        self.proxyActive = Atomic<Bool>(value: context.apiEnvironment.socksProxySettings != nil)\n"),
    (NETWORK,
     "        self.webProxyActive.set(activeServer?.isWebProxy == true)\n",
     "        self.webProxyActive.set(activeServer?.isWebProxy == true)\n"
     "        let _ = self.proxyActive.swap(activeServer != nil)\n"),
    (BUILD_CONFIG,
     "    dataDict[@\"tz_offset\"] = @((int)tzOffset);\n",
     "    dataDict[@\"tz_offset\"] = @((int)tzOffset);\n"
     "    // pluma: the session takes large files over HTTPS from the server's CDN (task 107, ADR 0071).\n"
     "    dataDict[@\"pluma_cdn\"] = @1;\n"),
)
# What would tie a CDN branch to the engine again past the edits, ask for a
# redirect elsewhere, or reach the HTTPS CDN another way: fastDownloads only
# in its declaration, its value and the four places of the engine's flow
# control, one cdn_supported flag, cdnFallbacks only where the edits put it,
# the decryption only in cdnDecryptPart, upstream's CDN requests as they were.
CDN_DOWNLOAD_GUARDS = (
    (FETCH_V2, "fastDownloads", 6),
    (FETCH_V2, "self.fastDownloads ? fastDownload", 2),
    (FETCH_V2, "                if self.fastDownloads {\n                    maxPendingParts = min(maxPendingParts, state.window)\n", 1),
    (FETCH_V2, "                        if self.fastDownloads {\n                            self.adaptWindow(", 1),
    (FETCH_V2, "(1 << 1)", 1),
    (FETCH_V2, "cdnFallbacks", 10),
    (FETCH_V2, "httpsUrl", 14),
    (FETCH_V2, "cdnHttpsIsAvailable(", 1),
    (FETCH_V2, "cdnHttpsFetchPart(", 1),
    (FETCH_V2, "cdnDecryptPart(", 2),
    (FETCH_V2, "MTAesCtrDecrypt(", 0),
    (FETCH_V2, "upload.getCdnFile(", 1),
    (FETCH_V2, "upload.reuploadCdnFile(", 2),
    (FETCH_V2, "storeHashes(", 4),
    (NETWORK, "proxyActive", 4),
    (BUILD_CONFIG, "pluma_cdn", 1),
)
# The log of the HTTPS CDN names the host, the status and the offset: never
# the address (it carries the signature), the token, the key, the IV or bytes.
CDN_HTTPS_LOG = re.compile(r'Logger\.shared\.log\("[^"]*", "((?:[^"\\\n]|\\.)*)"\)')
CDN_HTTPS_LOG_ALLOWED = re.compile(r"\\\((?:self\.host|self\.loggingIdentifier|offset|status|reason|attempt|"
                                   r"cdnHttpsPauseAfterFailures|Int\(cdnHttpsPauseDuration / 60\.0\))\)")
CDN_HTTPS_LOG_SECRETS = re.compile(r"\b(?:url|httpsUrl|string|token|fileToken|key|iv|encryptionKey|encryptionIv|"
                                   r"partIv|data|fetchedData|cdnData)\b")


def patch_cdn_downloads(tree, c):
    """upload.getFile with cdn_supported, the CDN fallbacks on MtProtoKit and
    the HTTPS CDN."""
    for rel, old, new in CDN_DOWNLOAD_EDITS:
        tree.replace(rel, old, new)
    tree.add_file(CDN_HTTPS, cdn_https_source(c.dev_cdn_http).encode("utf-8"))


def verify_cdn_downloads(tree, c):
    if tree.sha256(CDN_HTTPS) is None:
        raise PatchError(f"{CDN_HTTPS}: missing; no HTTPS CDN")
    source = tree.read(CDN_HTTPS)
    if not c.dev_cdn_http and ('"http://"' in source or "A development build" in source):
        raise PatchError(f"{CDN_HTTPS}: a build for the real server takes plain HTTP (a development build's)")
    for m in CDN_HTTPS_LOG.finditer(source):
        rest = CDN_HTTPS_LOG_ALLOWED.sub("", m.group(1))
        if "\\(" in rest or CDN_HTTPS_LOG_SECRETS.search(rest):
            raise PatchError(f"{CDN_HTTPS}: a log line with more than the host, status and offset: {m.group(0)[:80]!r}")
    if source != cdn_https_source(c.dev_cdn_http):
        raise PatchError(f"{CDN_HTTPS}: not the file of the patch")
    for rel, old, new in CDN_DOWNLOAD_EDITS:
        text = tree.read(rel)
        if text.count(new) != 1 or (old not in new and old in text):
            raise PatchError(f"{rel}: CDN downloads are tied to the Rust engine again or miss the HTTPS CDN "
                             f"({new.strip().splitlines()[-1]!r} is not there once)")
    for rel, s, count in CDN_DOWNLOAD_GUARDS:
        found = tree.read(rel).count(s)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {s!r}, expected {count}; "
                             "another CDN branch, engine check or HTTPS CDN path")


# --- edges through a CDN -------------------------------------------------------
# Task 109 (ADR 0072 of the server repository, the brief's "Контракт
# клиентов"): where the server's address is blocked or "freezes", the app
# reaches the server through an edge, wss://<edge>/apiws (Gcore's CDN or the
# Russian node), which to the network is ordinary HTTPS. The binary messages
# carry the bytes MtProtoKit sends over TCP to datacenter 1 (the obfuscated
# header and the transport's frames), without a proxy secret.
#
# The edges are addresses of datacenter 1 like the direct ones, marked
# websocket (MTDatacenterAddress); MTTcpConnection reaches such an address
# over MTWebSocketConnection (URLSessionWebSocketTask) instead of a socket,
# and frames and encrypts as it does for a socket. MTEdgeRoute keeps the
# order: the direct addresses first, the edges after them in their order,
# unless the server's pluma_edge puts the edges first; the move to the edges
# when the direct path does not connect or freezes twice in a row; the stay
# there for sticky_s. MTContext picks the address by it, and its search for a
# working address starts the edges 3 s after the direct ones. A proxy of the
# user's turns the edges off, as it turns off the direct path.
#
# The build's edges are PLUMA_EDGE_WS_URLS (ci/configure.sh); without it no
# edit of this section is made.

MAX_EDGES = 4
# PLUMA_EDGE_WS_URLS: wss://, a host name (TLS checks the name), an optional
# port, a path.
EDGE_URL = re.compile(r"wss://(?P<host>[a-z0-9.-]+)(?::(?P<port>[0-9]{1,5}))?(?P<path>/[A-Za-z0-9._~/-]*)")
EDGE_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
EDGE_TELEGRAM_HOST = re.compile(r"(?:^|\.)(?:telegram\.(?:org|me|dog)|t\.me|telegra\.ph|telesco\.pe|tdesktop\.com)$")

MT_SOURCES = "submodules/MtProtoKit/Sources/"
MT_HEADERS = "submodules/MtProtoKit/PublicHeaders/MtProtoKit/"
EDGE_ADDRESS_H = MT_HEADERS + "MTDatacenterAddress.h"
EDGE_ADDRESS_M = MT_SOURCES + "MTDatacenterAddress.m"
EDGE_CONTEXT_H = MT_HEADERS + "MTContext.h"
EDGE_CONTEXT_M = MT_SOURCES + "MTContext.m"
EDGE_CONNECTION_H = MT_SOURCES + "MTTcpConnection.h"
EDGE_CONNECTION_M = MT_SOURCES + "MTTcpConnection.m"
EDGE_TRANSPORT_M = MT_SOURCES + "MTTcpTransport.m"
EDGE_DISCOVER_M = MT_SOURCES + "MTDiscoverConnectionSignals.m"
EDGE_SOCKET_H = MT_SOURCES + "MTWebSocketConnection.h"
EDGE_SOCKET_M = MT_SOURCES + "MTWebSocketConnection.m"
EDGE_ROUTE_H = MT_SOURCES + "MTEdgeRoute.h"
EDGE_ROUTE_M = MT_SOURCES + "MTEdgeRoute.m"
EDGE_SWIFT = "submodules/TelegramCore/Sources/Network/PlumaEdge.swift"

# The new files, as they go into the checkout.
EDGE_SOCKET_H_SOURCE = r'''#import <Foundation/Foundation.h>

#import <MtProtoKit/MTContext.h>

// pluma: the byte stream of an MTTcpConnection to an edge of the Pluma server
// (task 109, ADR 0072 of the server repository): a WebSocket in TLS,
// wss://<edge>/apiws, through a CDN. Its binary messages carry the bytes the
// connection would send over TCP (the obfuscated header and the transport's
// frames); the connection above frames and encrypts them as it does for a
// socket.
API_AVAILABLE(ios(13.0), macos(10.15))
@interface MTWebSocketConnection : NSObject <MTTcpConnectionInterface>

- (instancetype _Nonnull)initWithDelegate:(id<MTTcpConnectionInterfaceDelegate> _Nonnull)delegate delegateQueue:(dispatch_queue_t _Nonnull)delegateQueue;

@end
'''

EDGE_SOCKET_M_SOURCE = r'''#import "MTWebSocketConnection.h"

#import <SystemConfiguration/SystemConfiguration.h>
#import <netinet/in.h>

#import <MtProtoKit/MTLogging.h>
#import <MtProtoKit/MTNetworkUsageCalculationInfo.h>
#import <MtProtoKit/MTNetworkUsageManager.h>

// The contract of the edges (task 109 of the server repository, "Контракт
// клиентов"): the subprotocol of Web K, a User-Agent of Pluma's own, no
// cookie; binary messages of at most 1 MiB out, while the server's may be
// larger (its gateway takes up to 16 MiB).
static NSString *const MTWebSocketProtocol = @"binary";
static NSString *const MTWebSocketUserAgent = @"Pluma";
static NSString *const MTWebSocketErrorDomain = @"MTWebSocketConnection";
static const NSUInteger MTWebSocketMaxOutgoingMessage = 1024 * 1024;
static const NSInteger MTWebSocketMaxIncomingMessage = 16 * 1024 * 1024;
// No byte from the edge for 45 s, the server's pings included, and the
// connection is dead. URLSession does not show the server's pings, so after
// 15 s of silence the connection pings the edge itself and counts the pong.
static const NSTimeInterval MTWebSocketSilenceLimit = 45.0;
static const NSTimeInterval MTWebSocketPingAfter = 15.0;
static const NSTimeInterval MTWebSocketLivenessTick = 5.0;

typedef NS_ENUM(NSInteger, MTWebSocketError) {
    MTWebSocketErrorBadAddress = 1,
    MTWebSocketErrorConnectTimeout = 2,
    MTWebSocketErrorTextMessage = 3,
    MTWebSocketErrorSilent = 4,
    MTWebSocketErrorClosed = 5
};

static NSError *MTWebSocketMakeError(MTWebSocketError code) {
    return [NSError errorWithDomain:MTWebSocketErrorDomain code:code userInfo:nil];
}

static dispatch_source_t MTWebSocketMakeTimer(dispatch_queue_t queue, NSTimeInterval delay, NSTimeInterval interval, dispatch_block_t block) {
    dispatch_source_t timer = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, queue);
    dispatch_source_set_timer(timer, dispatch_time(DISPATCH_TIME_NOW, (int64_t)(delay * NSEC_PER_SEC)), interval > 0.0 ? (uint64_t)(interval * NSEC_PER_SEC) : DISPATCH_TIME_FOREVER, (uint64_t)(0.25 * NSEC_PER_SEC));
    dispatch_source_set_event_handler(timer, block);
    dispatch_resume(timer);
    return timer;
}

@interface MTWebSocketConnection ()

- (void)taskOpened:(NSURLSessionTask *)task;
- (void)task:(NSURLSessionTask *)task failedWithError:(NSError *)error;

@end

// The session keeps its delegate until it is invalidated; the delegate keeps
// the connection weakly, so a connection nobody holds goes away (and its
// dealloc closes the session).
API_AVAILABLE(ios(13.0), macos(10.15))
@interface MTWebSocketSessionDelegate : NSObject <NSURLSessionWebSocketDelegate>

@property (nonatomic, weak) MTWebSocketConnection *connection;

@end

@implementation MTWebSocketSessionDelegate

- (void)URLSession:(NSURLSession *)__unused session webSocketTask:(NSURLSessionWebSocketTask *)webSocketTask didOpenWithProtocol:(NSString *)__unused protocol {
    [_connection taskOpened:webSocketTask];
}

- (void)URLSession:(NSURLSession *)__unused session webSocketTask:(NSURLSessionWebSocketTask *)webSocketTask didCloseWithCode:(NSURLSessionWebSocketCloseCode)closeCode reason:(NSData *)__unused reason {
    [_connection task:webSocketTask failedWithError:[NSError errorWithDomain:MTWebSocketErrorDomain code:MTWebSocketErrorClosed userInfo:@{@"code": @(closeCode)}]];
}

- (void)URLSession:(NSURLSession *)__unused session task:(NSURLSessionTask *)task didCompleteWithError:(NSError *)error {
    [_connection task:task failedWithError:error != nil ? error : MTWebSocketMakeError(MTWebSocketErrorClosed)];
}

@end

@implementation MTWebSocketConnection
{
    __weak id<MTTcpConnectionInterfaceDelegate> _delegate;
    dispatch_queue_t _queue;
    NSString *(^_getLogPrefix)();

    MTNetworkUsageManager *_usageManager;
    MTNetworkUsageManagerInterface _interface;

    NSString *_host;
    NSURLSession *_session;
    NSURLSessionWebSocketTask *_task;
    bool _opened;
    bool _closed;
    // The messages to send, in order; one is in flight at a time.
    NSMutableArray<NSData *> *_outgoing;
    bool _sending;

    NSMutableData *_buffer;
    bool _reading;
    NSUInteger _readLength;
    NSUInteger _readReported;
    long _readTag;

    dispatch_source_t _connectTimer;
    dispatch_source_t _livenessTimer;
    CFAbsoluteTime _lastReceived;
    CFAbsoluteTime _lastPing;
}

- (instancetype)initWithDelegate:(id<MTTcpConnectionInterfaceDelegate>)delegate delegateQueue:(dispatch_queue_t)delegateQueue {
    self = [super init];
    if (self != nil) {
        _delegate = delegate;
        _queue = delegateQueue;
        _interface = MTNetworkUsageManagerInterfaceOther;
        _outgoing = [[NSMutableArray alloc] init];
        _buffer = [[NSMutableData alloc] init];
    }
    return self;
}

- (void)dealloc {
    if (_connectTimer != nil) {
        dispatch_source_cancel(_connectTimer);
    }
    if (_livenessTimer != nil) {
        dispatch_source_cancel(_livenessTimer);
    }
    [_task cancelWithCloseCode:NSURLSessionWebSocketCloseCodeNormalClosure reason:nil];
    [_session invalidateAndCancel];
}

// The interface the connection goes out on, as GCDAsyncSocket tells it for
// the statistics: cellular when the default route is.
+ (MTNetworkUsageManagerInterface)currentInterface {
#if TARGET_OS_IPHONE
    struct sockaddr_in zeroAddress;
    memset(&zeroAddress, 0, sizeof(zeroAddress));
    zeroAddress.sin_len = sizeof(zeroAddress);
    zeroAddress.sin_family = AF_INET;
    SCNetworkReachabilityRef reachability = SCNetworkReachabilityCreateWithAddress(kCFAllocatorDefault, (const struct sockaddr *)&zeroAddress);
    if (reachability != NULL) {
        SCNetworkReachabilityFlags flags = 0;
        bool cellular = SCNetworkReachabilityGetFlags(reachability, &flags) && (flags & kSCNetworkReachabilityFlagsIsWWAN) != 0;
        CFRelease(reachability);
        if (cellular) {
            return MTNetworkUsageManagerInterfaceWWAN;
        }
    }
#endif
    return MTNetworkUsageManagerInterfaceOther;
}

- (void)setGetLogPrefix:(NSString *(^)())getLogPrefix {
    _getLogPrefix = [getLogPrefix copy];
}

- (void)setUsageCalculationInfo:(MTNetworkUsageCalculationInfo *)usageCalculationInfo {
    _usageManager = usageCalculationInfo == nil ? nil : [[MTNetworkUsageManager alloc] initWithInfo:usageCalculationInfo];
}

// The host is the edge's URL (MTDatacenterAddress initWithWebSocketUrl:),
// which carries the port too.
- (bool)connectToHost:(NSString *)inHost onPort:(uint16_t)__unused port viaInterface:(NSString *)__unused inInterface withTimeout:(NSTimeInterval)timeout error:(NSError **)errPtr {
    NSURL *url = [NSURL URLWithString:inHost];
    if (_task != nil || _closed || url == nil || ![url.scheme isEqualToString:@"wss"] || url.host.length == 0) {
        if (errPtr != NULL) {
            *errPtr = MTWebSocketMakeError(MTWebSocketErrorBadAddress);
        }
        return false;
    }
    _host = url.host;

    // An ephemeral session of its own: no cookie, cache or credential is kept
    // or sent, and nothing waits for a network that is not there.
    NSURLSessionConfiguration *configuration = [NSURLSessionConfiguration ephemeralSessionConfiguration];
    configuration.HTTPCookieStorage = nil;
    configuration.HTTPShouldSetCookies = false;
    configuration.URLCache = nil;
    configuration.URLCredentialStorage = nil;
    configuration.requestCachePolicy = NSURLRequestReloadIgnoringLocalCacheData;
    configuration.waitsForConnectivity = false;
    configuration.HTTPAdditionalHeaders = @{@"User-Agent": MTWebSocketUserAgent};

    NSOperationQueue *delegateQueue = [[NSOperationQueue alloc] init];
    delegateQueue.maxConcurrentOperationCount = 1;
    delegateQueue.underlyingQueue = _queue;
    MTWebSocketSessionDelegate *sessionDelegate = [[MTWebSocketSessionDelegate alloc] init];
    sessionDelegate.connection = self;
    _session = [NSURLSession sessionWithConfiguration:configuration delegate:sessionDelegate delegateQueue:delegateQueue];
    _task = [_session webSocketTaskWithURL:url protocols:@[MTWebSocketProtocol]];
    _task.maximumMessageSize = MTWebSocketMaxIncomingMessage;

    __weak MTWebSocketConnection *weakSelf = self;
    _connectTimer = MTWebSocketMakeTimer(_queue, timeout, 0.0, ^{
        __strong MTWebSocketConnection *strongSelf = weakSelf;
        if (strongSelf != nil && !strongSelf->_opened) {
            [strongSelf failWithError:MTWebSocketMakeError(MTWebSocketErrorConnectTimeout)];
        }
    });

    if (MTLogEnabled()) {
        MTLogWithPrefix(_getLogPrefix, @"[MTWebSocketConnection#%" PRIxPTR " connecting to the edge %@]", (intptr_t)self, _host);
    }
    [_task resume];
    return true;
}

- (void)taskOpened:(NSURLSessionTask *)task {
    __weak MTWebSocketConnection *weakSelf = self;
    dispatch_async(_queue, ^{
        __strong MTWebSocketConnection *strongSelf = weakSelf;
        if (strongSelf == nil || task != strongSelf->_task || strongSelf->_closed || strongSelf->_opened) {
            return;
        }
        [strongSelf opened];
    });
}

- (void)opened {
    _opened = true;
    if (_connectTimer != nil) {
        dispatch_source_cancel(_connectTimer);
        _connectTimer = nil;
    }
    _interface = [MTWebSocketConnection currentInterface];
    _lastReceived = CFAbsoluteTimeGetCurrent();
    _lastPing = _lastReceived;
    if (MTLogEnabled()) {
        MTLogWithPrefix(_getLogPrefix, @"[MTWebSocketConnection#%" PRIxPTR " connected to the edge %@]", (intptr_t)self, _host);
    }

    __weak MTWebSocketConnection *weakSelf = self;
    _livenessTimer = MTWebSocketMakeTimer(_queue, MTWebSocketLivenessTick, MTWebSocketLivenessTick, ^{
        [weakSelf checkLiveness];
    });
    [self receiveNext];
    // What was written before the handshake goes out first, in its order.
    [self sendNext];

    id<MTTcpConnectionInterfaceDelegate> delegate = _delegate;
    [delegate connectionInterfaceDidConnect];
}

- (void)checkLiveness {
    if (_closed || !_opened) {
        return;
    }
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    if (now - _lastReceived >= MTWebSocketSilenceLimit) {
        [self failWithError:MTWebSocketMakeError(MTWebSocketErrorSilent)];
        return;
    }
    if (now - _lastReceived >= MTWebSocketPingAfter && now - _lastPing >= MTWebSocketPingAfter) {
        _lastPing = now;
        NSURLSessionWebSocketTask *task = _task;
        __weak MTWebSocketConnection *weakSelf = self;
        dispatch_queue_t queue = _queue;
        [task sendPingWithPongReceiveHandler:^(NSError *error) {
            dispatch_async(queue, ^{
                __strong MTWebSocketConnection *strongSelf = weakSelf;
                if (strongSelf == nil || task != strongSelf->_task || strongSelf->_closed) {
                    return;
                }
                if (error != nil) {
                    [strongSelf failWithError:error];
                } else {
                    strongSelf->_lastReceived = CFAbsoluteTimeGetCurrent();
                }
            });
        }];
    }
}

- (void)receiveNext {
    NSURLSessionWebSocketTask *task = _task;
    __weak MTWebSocketConnection *weakSelf = self;
    dispatch_queue_t queue = _queue;
    [task receiveMessageWithCompletionHandler:^(NSURLSessionWebSocketMessage *message, NSError *error) {
        dispatch_async(queue, ^{
            __strong MTWebSocketConnection *strongSelf = weakSelf;
            if (strongSelf == nil || task != strongSelf->_task || strongSelf->_closed) {
                return;
            }
            [strongSelf received:message error:error];
        });
    }];
}

- (void)received:(NSURLSessionWebSocketMessage *)message error:(NSError *)error {
    if (error != nil || message == nil) {
        [self failWithError:error != nil ? error : MTWebSocketMakeError(MTWebSocketErrorClosed)];
        return;
    }
    // The server sends binary messages only; a text one is not the edge.
    if (message.type != NSURLSessionWebSocketMessageTypeData) {
        [self failWithError:MTWebSocketMakeError(MTWebSocketErrorTextMessage)];
        return;
    }
    _lastReceived = CFAbsoluteTimeGetCurrent();
    NSData *data = message.data;
    if (data.length != 0) {
        [_usageManager addIncomingBytes:data.length interface:_interface];
        [_buffer appendData:data];
        [self deliverReads];
    }
    if (!_closed) {
        [self receiveNext];
    }
}

// Reads as GCDAsyncSocket makes them: exactly the length asked for, and the
// progress of the read in between.
- (void)deliverReads {
    while (_reading && !_closed && _buffer.length >= _readLength) {
        NSUInteger length = _readLength;
        long tag = _readTag;
        NSData *data = [_buffer subdataWithRange:NSMakeRange(0, length)];
        [_buffer replaceBytesInRange:NSMakeRange(0, length) withBytes:NULL length:0];
        _reading = false;
        id<MTTcpConnectionInterfaceDelegate> delegate = _delegate;
        [delegate connectionInterfaceDidReadData:data withTag:tag networkType:_interface == MTNetworkUsageManagerInterfaceOther ? 0 : 1];
    }
    if (_reading && !_closed) {
        NSUInteger available = MIN(_buffer.length, _readLength);
        if (available > _readReported) {
            NSUInteger partial = available - _readReported;
            _readReported = available;
            id<MTTcpConnectionInterfaceDelegate> delegate = _delegate;
            [delegate connectionInterfaceDidReadPartialDataOfLength:partial tag:_readTag];
        }
    }
}

- (void)readDataToLength:(NSUInteger)length withTimeout:(NSTimeInterval)__unused timeout tag:(long)tag {
    if (_closed) {
        return;
    }
    _reading = true;
    _readLength = length;
    _readReported = 0;
    _readTag = tag;
    // Bytes that are already here go out on the next pass of the queue, as a
    // socket's would: the caller may be inside the callback of the last read.
    if (_buffer.length != 0) {
        __weak MTWebSocketConnection *weakSelf = self;
        dispatch_async(_queue, ^{
            [weakSelf deliverReads];
        });
    }
}

- (void)writeData:(NSData *)data {
    if (_closed || data.length == 0) {
        return;
    }
    for (NSUInteger offset = 0; offset < data.length; offset += MTWebSocketMaxOutgoingMessage) {
        [_outgoing addObject:[data subdataWithRange:NSMakeRange(offset, MIN(MTWebSocketMaxOutgoingMessage, data.length - offset))]];
    }
    [self sendNext];
}

// The bytes are one stream, encrypted in order (obfuscated2), so the next
// message goes out only once the task has taken the last one: URLSession does
// not document the order of messages sent without waiting.
- (void)sendNext {
    if (_closed || !_opened || _sending || _outgoing.count == 0) {
        return;
    }
    NSData *part = _outgoing[0];
    [_outgoing removeObjectAtIndex:0];
    _sending = true;
    NSURLSessionWebSocketTask *task = _task;
    __weak MTWebSocketConnection *weakSelf = self;
    dispatch_queue_t queue = _queue;
    [task sendMessage:[[NSURLSessionWebSocketMessage alloc] initWithData:part] completionHandler:^(NSError *error) {
        dispatch_async(queue, ^{
            __strong MTWebSocketConnection *strongSelf = weakSelf;
            if (strongSelf == nil || task != strongSelf->_task || strongSelf->_closed) {
                return;
            }
            if (error != nil) {
                [strongSelf failWithError:error];
                return;
            }
            strongSelf->_sending = false;
            [strongSelf sendNext];
        });
    }];
    [_usageManager addOutgoingBytes:part.length interface:_interface];
}

- (void)task:(NSURLSessionTask *)task failedWithError:(NSError *)error {
    __weak MTWebSocketConnection *weakSelf = self;
    dispatch_async(_queue, ^{
        __strong MTWebSocketConnection *strongSelf = weakSelf;
        if (strongSelf == nil || task != strongSelf->_task || strongSelf->_closed) {
            return;
        }
        [strongSelf failWithError:error];
    });
}

- (void)failWithError:(NSError *)error {
    if (_closed) {
        return;
    }
    if (MTLogEnabled()) {
        MTLogWithPrefix(_getLogPrefix, @"[MTWebSocketConnection#%" PRIxPTR " the edge %@ is gone (%@ %d)]", (intptr_t)self, _host, error.domain, (int)error.code);
    }
    [self close];
    id<MTTcpConnectionInterfaceDelegate> delegate = _delegate;
    [delegate connectionInterfaceDidDisconnectWithError:error];
}

- (void)close {
    _closed = true;
    _reading = false;
    if (_connectTimer != nil) {
        dispatch_source_cancel(_connectTimer);
        _connectTimer = nil;
    }
    if (_livenessTimer != nil) {
        dispatch_source_cancel(_livenessTimer);
        _livenessTimer = nil;
    }
    [_task cancelWithCloseCode:NSURLSessionWebSocketCloseCodeNormalClosure reason:nil];
    _task = nil;
    [_session invalidateAndCancel];
    _session = nil;
    [_outgoing removeAllObjects];
    _sending = false;
}

// As GCDAsyncSocket after resetDelegate: MTTcpConnection closes itself, no
// callback follows.
- (void)disconnect {
    if (!_closed) {
        [self close];
    }
}

- (void)resetDelegate {
    _delegate = nil;
}

// MTTcpConnection's dealloc clears the delegate of its interface as of a
// GCDAsyncSocket.
- (void)setDelegate:(id<MTTcpConnectionInterfaceDelegate>)delegate {
    _delegate = delegate;
}

@end
'''

EDGE_ROUTE_H_SOURCE = r'''#import <Foundation/Foundation.h>

@class MTContext;
@class MTDatacenterAddress;
@class MTSignal;

// pluma: the path to the Pluma server: the direct addresses or one of its edges (task
// 109, ADR 0072 of the server repository), chosen by probes (task 113, ADR 0073). One
// route for the process, as there is one server; all accounts share it.
//
// With probes (the gateway answers pluma.probe): a path is taken when it carried
// 64 KiB in time, not when it answered req_pq (MTPathProbe); the search for an address
// races the paths that way, the remembered best one first. The choice is remembered by
// network (the country of the server's pluma_probe and the platform's fingerprint of
// the network) in a file all processes of the app read and only the app writes, and
// background measurements move to a clearly better path (MTPathLogic.h).
//
// Without probes (a gateway that closes the connection on pluma.probe), until the next
// app configuration, the order of task 109: the edges go last unless the server's
// pluma_edge puts them first; the client moves to them when the direct path does not
// connect, or goes silent twice within ten minutes, and keeps to them for sticky_s once
// an edge has answered.
@interface MTEdgeRoute : NSObject

+ (MTEdgeRoute * _Nonnull)shared;

// pluma_edge, or the build's order: whether the edges go first, and how long the client
// keeps to them after moving there without probes.
- (void)setEdgesFirst:(bool)edgesFirst stickySeconds:(NSTimeInterval)stickySeconds;

// Whether the edges go first now; forgetBefore receives the time before which the
// choice of an address counts no failure (the start of the process, or the last change
// of the path or of the order).
- (bool)edgesFirstForgettingBefore:(int32_t * _Nullable)forgetBefore;

// The rank of an address among those that failed as long ago, lower first; edges: the
// edges of the datacenter in their order.
- (NSInteger)rankOfAddress:(MTDatacenterAddress * _Nonnull)address edges:(NSArray<MTDatacenterAddress *> * _Nonnull)edges;

// A connection of a transport closed. Returns whether its failure counts for the choice
// of the next address: the first silence of a path does not, so that it is tried again.
- (bool)transportClosedWithAddress:(MTDatacenterAddress * _Nonnull)address opened:(bool)opened silent:(bool)silent error:(bool)error;

// A connection of a transport received its first valid data.
- (void)transportReceivedValidDataWithAddress:(MTDatacenterAddress * _Nonnull)address;

// The values of the server's pluma_probe (or the built-in ones) and its country.
- (void)setProbeValues:(NSDictionary<NSString *, NSNumber *> * _Nonnull)values country:(NSString * _Nonnull)country;

// The platform's fingerprint of the network in use, and whether it is a constrained
// (low data) one.
- (void)setNetworkFingerprint:(NSString * _Nonnull)fingerprint constrained:(bool)constrained;

// The app is on the screen.
- (void)setForeground:(bool)foreground;

// A context to the server: the route probes and resets through it. storagePath: the
// file of the memory; readOnly for a process that only reads it (an extension, a
// supplementary account).
- (void)attachContext:(MTContext * _Nonnull)context storagePath:(NSString * _Nonnull)storagePath readOnly:(bool)readOnly;

// The search for an address of the server by probes, as MTDiscoverConnectionSignals
// gives it: the scheme of the first path that passed; nil for the search of upstream
// (another datacenter, a proxy of the user's, no probes).
- (MTSignal * _Nullable)discoverSchemeWithContext:(MTContext * _Nonnull)context datacenterId:(NSInteger)datacenterId addressList:(NSArray<MTDatacenterAddress *> * _Nonnull)addressList alternatePorts:(NSArray<NSNumber *> * _Nonnull)alternatePorts media:(bool)media;

// How long a request may wait without a byte before the path is measured (suspect_ms);
// 0 where there are no measurements.
- (NSTimeInterval)silenceSuspectSeconds;

// A request of a transport has waited silenceSuspectSeconds without a byte.
- (void)transportSuspectsSilenceWithAddress:(MTDatacenterAddress * _Nonnull)address;

// Bytes a transport sent or received: a file is being transferred while they are many.
- (void)transportMovedBytes:(NSUInteger)length;

@end
'''

EDGE_ROUTE_M_SOURCE = r'''#import "MTEdgeRoute.h"

#import <os/lock.h>

#import <MtProtoKit/MTApiEnvironment.h>
#import <MtProtoKit/MTContext.h>
#import <MtProtoKit/MTDatacenterAddress.h>
#import <MtProtoKit/MTDatacenterAddressSet.h>
#import <MtProtoKit/MTDisposable.h>
#import <MtProtoKit/MTLogging.h>
#import <MtProtoKit/MTQueue.h>
#import <MtProtoKit/MTSignal.h>
#import <MtProtoKit/MTTcpTransport.h>
#import <MtProtoKit/MTTimer.h>
#import <MtProtoKit/MTTransportScheme.h>
#import "MTDiscoverConnectionSignals.h"
#import "MTPathLogic.h"
#import "MTPathProbe.h"
#import "MTTcpConnection.h"

// Without probes (task 109): the direct path is "frozen" when a connection that opened
// stays silent after a request until MTTcpConnection gives up on the response (12 s and
// more); two such within ten minutes, whatever answered in between, move the client to
// the edges. A path that freezes after its first kilobytes still answers small
// requests, so a success between the two does not break the row. With probes the same
// two silences of the path in use move the client off it at once.
static const NSTimeInterval MTEdgeFreezeWindow = 10.0 * 60.0;
static const int MTEdgeFreezesToMove = 2;
static const NSTimeInterval MTEdgeDefaultStickySeconds = 1800.0;

// The server is datacenter 1.
static const NSInteger MTPathDatacenterId = 1;
// A measurement this long after the first working connection of a launch.
static const NSTimeInterval MTPathLaunchDelay = 5.0;
// A return to the app after this long in the background counts as a launch.
static const NSTimeInterval MTPathBackgroundLaunch = 30.0 * 60.0;
// At most one measurement for a change of network in this time, and one for a silence.
static const NSTimeInterval MTPathNetworkInterval = 2.0 * 60.0;
static const NSTimeInterval MTPathSilenceInterval = 60.0;
// A file is being transferred while the transports move this much in this time.
static const NSTimeInterval MTPathTransferWindow = 5.0;
static const NSUInteger MTPathTransferBytes = 128 * 1024;
static const NSTimeInterval MTPathTransferCheck = 10.0;
// The search of upstream retries a round that found nothing after 1 s, doubling to 15 s.
static const NSTimeInterval MTPathRetryFrom = 1.0;
static const NSTimeInterval MTPathRetryUpTo = 15.0;
// Ranks of addresses: those of excluded paths after all others.
static const NSInteger MTPathExcludedRank = 32;

static NSString *MTPathOfAddress(MTDatacenterAddress *address) {
    return address.websocket ? address.ip : MTPathDirect;
}

static NSString *MTPathAddressKey(MTDatacenterAddress *address) {
    return [NSString stringWithFormat:@"%@|%d|%d", address.ip, (int)address.port, address.websocket ? 1 : 0];
}

static bool MTPathEqual(NSString *a, NSString *b) {
    return (a == nil && b == nil) || (a != nil && b != nil && [a isEqualToString:b]);
}

// The paths of the server as a context has them: the direct one, then the edges in
// their order.
static NSArray<NSString *> *MTPathsOfAddresses(NSArray<MTDatacenterAddress *> *addresses) {
    NSMutableArray<NSString *> *paths = [[NSMutableArray alloc] init];
    for (MTDatacenterAddress *address in addresses) {
        if (!address.websocket && ![paths containsObject:MTPathDirect]) {
            [paths insertObject:MTPathDirect atIndex:0];
        } else if (address.websocket && ![paths containsObject:address.ip]) {
            [paths addObject:address.ip];
        }
    }
    return paths;
}

// A probe the races of all contexts share: one per address at a time.
@interface MTPathSharedProbe : NSObject

@property (nonatomic, strong) NSMutableArray<MTSubscriber *> *subscribers;
@property (nonatomic, strong) id<MTDisposable> disposable;
@property (nonatomic) bool cancelled;

@end

@implementation MTPathSharedProbe

@end

@class MTPathRace;

@interface MTEdgeRoute ()

- (MTSignal *)gateSignalWithContext:(MTContext *)context datacenterId:(NSInteger)datacenterId address:(MTDatacenterAddress *)address;
- (void)race:(MTPathRace *)race finishedWithResults:(NSArray<MTPathProbeResult *> *)results winner:(MTPathProbeResult *)winner;

@end

// One round of the race of a search for an address (the brief's section 3), on the
// queue of MTTcpConnection: the tiers of MTPathRaceTiers, each started after
// race_stagger_ms or when every path of the ones before dropped out; the first address
// that passed is the scheme. Where none passed but one kept receiving to the deadline,
// that one: on a very slow network nothing would pass ever.
@interface MTPathRaceEntry : NSObject

@property (nonatomic, strong) MTDatacenterAddress *address;
@property (nonatomic) NSUInteger tier;
@property (nonatomic) bool started;
@property (nonatomic) bool done;
@property (nonatomic, strong) id<MTDisposable> disposable;

@end

@implementation MTPathRaceEntry

@end

@interface MTPathRace : NSObject

@end

@implementation MTPathRace
{
    MTEdgeRoute *_route;
    MTContext *_context;
    NSInteger _datacenterId;
    bool _media;
    NSArray<MTPathRaceEntry *> *_entries;
    NSUInteger _tiers;
    NSUInteger _startedTiers;
    NSTimeInterval _stagger;
    MTSubscriber *_subscriber;
    MTTimer *_timer;
    NSMutableArray<MTPathProbeResult *> *_results;
    bool _finished;
}

- (instancetype)initWithRoute:(MTEdgeRoute *)route context:(MTContext *)context datacenterId:(NSInteger)datacenterId media:(bool)media entries:(NSArray<MTPathRaceEntry *> *)entries tiers:(NSUInteger)tiers stagger:(NSTimeInterval)stagger subscriber:(MTSubscriber *)subscriber {
    self = [super init];
    if (self != nil) {
        _route = route;
        _context = context;
        _datacenterId = datacenterId;
        _media = media;
        _entries = entries;
        _tiers = tiers;
        _stagger = stagger;
        _subscriber = subscriber;
        _results = [[NSMutableArray alloc] init];
    }
    return self;
}

- (void)start {
    [self startNextTier];
    if (!_finished && _startedTiers < _tiers) {
        __weak MTPathRace *weakSelf = self;
        _timer = [[MTTimer alloc] initWithTimeout:_stagger repeat:false completion:^{
            __strong MTPathRace *strongSelf = weakSelf;
            if (strongSelf != nil && !strongSelf->_finished && strongSelf->_startedTiers == 1) {
                [strongSelf startNextTier];
            }
        } queue:[MTTcpConnection tcpQueue].nativeQueue];
        [_timer start];
    }
}

- (void)startNextTier {
    if (_finished || _startedTiers >= _tiers) {
        return;
    }
    NSUInteger tier = _startedTiers;
    _startedTiers += 1;
    // All of the tier count as running before the first answers: a cached answer comes
    // at once.
    for (MTPathRaceEntry *entry in _entries) {
        if (entry.tier == tier) {
            entry.started = true;
        }
    }
    for (MTPathRaceEntry *entry in _entries) {
        if (entry.tier != tier) {
            continue;
        }
        __weak MTPathRace *weakSelf = self;
        entry.disposable = [[_route gateSignalWithContext:_context datacenterId:_datacenterId address:entry.address] startWithNext:^(MTPathProbeResult *result) {
            [[MTTcpConnection tcpQueue] dispatchOnQueue:^{
                __strong MTPathRace *strongSelf = weakSelf;
                [strongSelf entry:entry result:result];
            }];
        }];
        if (_finished) {
            return;
        }
    }
}

- (void)entry:(MTPathRaceEntry *)entry result:(MTPathProbeResult *)result {
    if (_finished || entry.done) {
        return;
    }
    entry.done = true;
    [_results addObject:result];
    if (result.passed || result.outcome == MTPathOutcomeUnsupported) {
        [self finishWithWinner:result];
        return;
    }
    for (MTPathRaceEntry *other in _entries) {
        if (other.started && !other.done) {
            return;
        }
    }
    if (_startedTiers < _tiers) {
        [self startNextTier];
        return;
    }
    MTPathProbeResult *working = nil;
    for (MTPathProbeResult *other in _results) {
        if (other.works && (working == nil || other.scoreMs < working.scoreMs)) {
            working = other;
        }
    }
    [self finishWithWinner:working];
}

- (void)finishWithWinner:(MTPathProbeResult *)winner {
    if (_finished) {
        return;
    }
    _finished = true;
    [_timer invalidate];
    _timer = nil;
    for (MTPathRaceEntry *entry in _entries) {
        [entry.disposable dispose];
        entry.disposable = nil;
    }
    [_route race:self finishedWithResults:_results winner:winner];
    MTSubscriber *subscriber = _subscriber;
    _subscriber = nil;
    if (winner != nil) {
        [subscriber putNext:[[MTTransportScheme alloc] initWithTransportClass:[MTTcpTransport class] address:winner.address media:_media]];
    }
    [subscriber putCompletion];
}

- (void)cancel {
    if (!_finished) {
        _finished = true;
        _subscriber = nil;
        [_timer invalidate];
        _timer = nil;
        for (MTPathRaceEntry *entry in _entries) {
            [entry.disposable dispose];
            entry.disposable = nil;
        }
    }
}

@end

@implementation MTEdgeRoute
{
    os_unfair_lock _lock;
    dispatch_queue_t _queue;

    // Task 109.
    bool _configuredFirst;
    NSTimeInterval _stickySeconds;
    CFAbsoluteTime _firstUntil;
    CFAbsoluteTime _forgetBefore;
    int _freezes;
    CFAbsoluteTime _lastFreeze;
    NSString *_freezePath;

    // Task 113.
    MTPathSettings *_settings;
    // Until when the probes rest (unsupportedAt:).
    CFAbsoluteTime _unsupportedUntil;
    NSString *_fingerprint;
    bool _constrained;
    NSString *_key;
    NSUInteger _epoch;
    NSString *_current;
    NSString *_inUse;
    MTPathMemory *_memory;
    NSString *_storagePath;
    bool _writable;
    bool _loaded;
    NSHashTable<MTContext *> *_contexts;
    NSMutableDictionary<NSString *, MTPathProbeResult *> *_gatePassed;
    NSMutableDictionary<NSString *, MTPathSharedProbe *> *_gateInFlight;
    NSMutableSet<NSString *> *_epochFailed;
    bool _foreground;
    CFAbsoluteTime _backgroundSince;
    bool _launchPending;
    bool _probing;
    NSString *_pendingRank;
    NSInteger _round;
    NSString *_winPath;
    NSInteger _winRound;
    CFAbsoluteTime _lastSuspect;
    CFAbsoluteTime _lastNetworkRank;
    NSUInteger _periodicGeneration;
    CFAbsoluteTime _bucketStart;
    NSUInteger _bucketBytes;
    CFAbsoluteTime _lastHeavy;
    NSString *_transferCandidate;
    CFAbsoluteTime _transferSince;
}

+ (MTEdgeRoute *)shared {
    static MTEdgeRoute *route = nil;
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        route = [[MTEdgeRoute alloc] init];
    });
    return route;
}

- (instancetype)init {
    self = [super init];
    if (self != nil) {
        _lock = OS_UNFAIR_LOCK_INIT;
        _queue = dispatch_queue_create("org.mtproto.pathRoute", DISPATCH_QUEUE_SERIAL);
        _stickySeconds = MTEdgeDefaultStickySeconds;
        _forgetBefore = CFAbsoluteTimeGetCurrent();
        _settings = [MTPathSettings builtIn];
        _memory = [[MTPathMemory alloc] initWithDictionary:nil];
        _contexts = [NSHashTable weakObjectsHashTable];
        _gatePassed = [[NSMutableDictionary alloc] init];
        _gateInFlight = [[NSMutableDictionary alloc] init];
        _epochFailed = [[NSMutableSet alloc] init];
        _launchPending = true;
    }
    return self;
}

#pragma mark - task 109

- (void)setEdgesFirst:(bool)edgesFirst stickySeconds:(NSTimeInterval)stickySeconds {
    os_unfair_lock_lock(&_lock);
    if (_configuredFirst != edgesFirst) {
        _configuredFirst = edgesFirst;
        _forgetBefore = CFAbsoluteTimeGetCurrent();
    }
    _stickySeconds = stickySeconds;
    os_unfair_lock_unlock(&_lock);
}

// Under the lock: whether the probes rest. A gateway closes the connection right after
// res_pq both when it knows no probe and when its limits refuse one (the server's task 113
// brief, «Контракт пробы»), so the rest lasts until the next app configuration or
// failed_ttl_s, whichever is first, not for good.
- (bool)unsupportedAt:(CFAbsoluteTime)now {
    return now < _unsupportedUntil;
}

// Under the lock.
- (void)markUnsupported {
    _unsupportedUntil = CFAbsoluteTimeGetCurrent() + _settings.failedTtl;
}

// Under the lock. Without probes the stay on the edges ends here: from now on the
// direct path is first again, whatever happened to it before.
- (bool)edgesFirstNow:(CFAbsoluteTime)now {
    if (_configuredFirst) {
        return true;
    }
    if (![self unsupportedAt:now]) {
        return false;
    }
    if (_firstUntil != 0.0) {
        if (now < _firstUntil) {
            return true;
        }
        _forgetBefore = MAX(_forgetBefore, _firstUntil);
        _firstUntil = 0.0;
        if (MTLogEnabled()) {
            MTLog(@"[MTEdgeRoute the direct path is first again]");
        }
    }
    return false;
}

- (bool)edgesFirstForgettingBefore:(int32_t *)forgetBefore {
    os_unfair_lock_lock(&_lock);
    bool result = [self edgesFirstNow:CFAbsoluteTimeGetCurrent()];
    if (forgetBefore != NULL) {
        *forgetBefore = (int32_t)_forgetBefore;
    }
    os_unfair_lock_unlock(&_lock);
    return result;
}

// Under the lock.
- (void)moveToEdgesAt:(CFAbsoluteTime)now {
    _firstUntil = now + _stickySeconds;
    _forgetBefore = now;
    _freezes = 0;
    if (MTLogEnabled()) {
        MTLog(@"[MTEdgeRoute the edges go first for %d s]", (int)_stickySeconds);
    }
}

// Under the lock: the paths excluded in this network.
- (NSSet<NSString *> *)excludedNow:(CFAbsoluteTime)now {
    NSMutableSet<NSString *> *excluded = [[NSMutableSet alloc] initWithSet:_epochFailed];
    if (_key != nil) {
        [excluded unionSet:[_memory excludedForKey:_key now:now]];
    }
    return excluded;
}

- (NSInteger)rankOfAddress:(MTDatacenterAddress *)address edges:(NSArray<MTDatacenterAddress *> *)edges {
    os_unfair_lock_lock(&_lock);
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    bool edgesFirst = [self edgesFirstNow:now];
    NSInteger rank;
    if ([self unsupportedAt:now]) {
        // Without probes: the direct addresses, then the edges in their order, or the
        // edges first.
        rank = address.websocket ? (edgesFirst ? 0 : 16) + (NSInteger)[edges indexOfObject:address] : (edgesFirst ? 16 : 0);
    } else {
        // With probes: the path in use, then the order of pluma_edge, the excluded paths last.
        NSMutableArray<NSString *> *paths = [[NSMutableArray alloc] initWithObjects:MTPathDirect, nil];
        for (MTDatacenterAddress *edge in edges) {
            [paths addObject:edge.ip];
        }
        NSArray<NSString *> *order = MTPathOrder(paths, edgesFirst);
        NSSet<NSString *> *excluded = [self excludedNow:now];
        NSString *path = MTPathOfAddress(address);
        if (_current != nil && [path isEqualToString:_current]) {
            rank = 0;
        } else {
            NSUInteger index = [order indexOfObject:path];
            rank = 1 + (index == NSNotFound ? (NSInteger)order.count : (NSInteger)index) + ([excluded containsObject:path] ? MTPathExcludedRank : 0);
        }
    }
    os_unfair_lock_unlock(&_lock);
    return rank;
}

- (bool)transportClosedWithAddress:(MTDatacenterAddress *)address opened:(bool)opened silent:(bool)silent error:(bool)error {
    if (!error || !opened || !silent) {
        return true;
    }
    os_unfair_lock_lock(&_lock);
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    bool report = true;
    bool away = false;
    bool measure = false;
    NSString *path = MTPathOfAddress(address);
    if ([self unsupportedAt:now]) {
        if (!address.websocket && ![self edgesFirstNow:now]) {
            if (_freezes != 0 && now - _lastFreeze > MTEdgeFreezeWindow) {
                _freezes = 0;
            }
            _freezes += 1;
            _lastFreeze = now;
            if (_freezes >= MTEdgeFreezesToMove) {
                if (MTLogEnabled()) {
                    MTLog(@"[MTEdgeRoute the direct path froze %d times in a row]", _freezes);
                }
                [self moveToEdgesAt:now];
            } else {
                report = false;
                if (MTLogEnabled()) {
                    MTLog(@"[MTEdgeRoute the direct path froze; it is tried again first]");
                }
            }
        }
    } else {
        // The guard of task 109 stays: the first silence of a path measures it, the
        // second within ten minutes moves the client off it.
        if (!MTPathEqual(_freezePath, path) || (_freezes != 0 && now - _lastFreeze > MTEdgeFreezeWindow)) {
            _freezes = 0;
        }
        _freezePath = path;
        _freezes += 1;
        _lastFreeze = now;
        if (_freezes >= MTEdgeFreezesToMove) {
            _freezes = 0;
            away = true;
        } else {
            report = false;
            if (_writable && now - _lastSuspect >= MTPathSilenceInterval) {
                _lastSuspect = now;
                measure = true;
            }
        }
    }
    os_unfair_lock_unlock(&_lock);
    if (away) {
        if (MTLogEnabled()) {
            MTLog(@"[MTEdgeRoute a path froze twice in a row]");
        }
        [self moveAwayFromPath:path];
    } else if (measure) {
        [self requestRank:@"silence"];
    }
    return report;
}

- (void)transportReceivedValidDataWithAddress:(MTDatacenterAddress *)address {
    os_unfair_lock_lock(&_lock);
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    bool launch = false;
    if ([self unsupportedAt:now]) {
        if (address.websocket && ![self edgesFirstNow:now]) {
            [self moveToEdgesAt:now];
        }
    } else {
        _inUse = MTPathOfAddress(address);
        if (_writable && _launchPending && _key != nil) {
            _launchPending = false;
            launch = true;
        }
    }
    os_unfair_lock_unlock(&_lock);
    if (launch) {
        __weak MTEdgeRoute *weakSelf = self;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(MTPathLaunchDelay * NSEC_PER_SEC)), _queue, ^{
            __strong MTEdgeRoute *strongSelf = weakSelf;
            [strongSelf launchCheck];
        });
    }
}

#pragma mark - task 113: the network

- (void)setProbeValues:(NSDictionary<NSString *, NSNumber *> *)values country:(NSString *)country {
    MTPathSettings *settings = [[MTPathSettings alloc] initWithValues:values country:country];
    os_unfair_lock_lock(&_lock);
    bool countryChanged = ![_settings.country isEqualToString:settings.country];
    _settings = settings;
    // A new app configuration is a new chance for the probes.
    _unsupportedUntil = 0.0;
    os_unfair_lock_unlock(&_lock);
    if (countryChanged) {
        [self networkChanged];
    }
}

- (void)setNetworkFingerprint:(NSString *)fingerprint constrained:(bool)constrained {
    os_unfair_lock_lock(&_lock);
    bool changed = !MTPathEqual(_fingerprint, fingerprint);
    _fingerprint = fingerprint;
    _constrained = constrained;
    os_unfair_lock_unlock(&_lock);
    if (changed) {
        [self networkChanged];
    }
}

- (void)setForeground:(bool)foreground {
    os_unfair_lock_lock(&_lock);
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    bool was = _foreground;
    _foreground = foreground;
    NSString *pending = nil;
    bool launch = false;
    if (!foreground) {
        if (was) {
            _backgroundSince = now;
        }
    } else if (!was) {
        launch = _backgroundSince != 0.0 && now - _backgroundSince >= MTPathBackgroundLaunch;
        pending = _pendingRank;
        _pendingRank = nil;
    }
    os_unfair_lock_unlock(&_lock);
    if (pending != nil) {
        [self requestRank:pending];
    }
    if (launch) {
        // A return after long in the background counts as a launch.
        __weak MTEdgeRoute *weakSelf = self;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(MTPathLaunchDelay * NSEC_PER_SEC)), _queue, ^{
            __strong MTEdgeRoute *strongSelf = weakSelf;
            [strongSelf launchCheck];
        });
    }
}

- (void)attachContext:(MTContext *)context storagePath:(NSString *)storagePath readOnly:(bool)readOnly {
    os_unfair_lock_lock(&_lock);
    [_contexts addObject:context];
    if (!readOnly) {
        _writable = true;
    }
    // The app reads the file once; the others again with each context, the app may
    // have written it since.
    bool load = !_loaded || !_writable;
    _storagePath = storagePath;
    os_unfair_lock_unlock(&_lock);
    if (!load) {
        return;
    }
    NSDictionary *dictionary = nil;
    NSError *error = nil;
    NSData *data = [NSData dataWithContentsOfFile:storagePath options:0 error:&error];
    if (data != nil) {
        id object = [NSJSONSerialization JSONObjectWithData:data options:0 error:&error];
        if ([object isKindOfClass:[NSDictionary class]]) {
            dictionary = object;
        } else if (MTLogEnabled()) {
            MTLog(@"[MTEdgeRoute the memory of paths is unreadable (%d); it starts empty]", (int)error.code);
        }
    } else if (!([error.domain isEqualToString:NSCocoaErrorDomain] && error.code == NSFileReadNoSuchFileError) && MTLogEnabled()) {
        MTLog(@"[MTEdgeRoute the memory of paths cannot be read (%d); it starts empty]", (int)error.code);
    }
    os_unfair_lock_lock(&_lock);
    _memory = [[MTPathMemory alloc] initWithDictionary:dictionary];
    _loaded = true;
    // The choice of this network is taken again from what was read.
    _key = nil;
    bool known = _fingerprint != nil;
    os_unfair_lock_unlock(&_lock);
    if (known) {
        [self networkChanged];
    }
}

// The country or the fingerprint changed (or became known): another key of the memory.
- (void)networkChanged {
    os_unfair_lock_lock(&_lock);
    if (_fingerprint == nil || !_loaded) {
        os_unfair_lock_unlock(&_lock);
        return;
    }
    NSString *key = MTPathNetworkKey(_settings.country, _fingerprint);
    if ([key isEqualToString:_key]) {
        os_unfair_lock_unlock(&_lock);
        return;
    }
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    bool first = _key == nil;
    _key = key;
    _epoch += 1;
    [_gatePassed removeAllObjects];
    [_epochFailed removeAllObjects];
    _freezes = 0;
    _winPath = nil;
    _transferCandidate = nil;
    NSString *best = [_memory bestForKey:key now:now];
    if (best != nil && [_memory isExcludedPath:best key:key now:now]) {
        best = nil;
    }
    bool changed = !MTPathEqual(best, _current);
    _current = best;
    if (changed) {
        _forgetBefore = now;
    }
    // The transports move at once to a remembered path; without one, when the race picks.
    bool reset = best != nil && !MTPathEqual(best, _inUse);
    bool active = _writable && ![self unsupportedAt:now];
    bool measure = active && !first && now - _lastNetworkRank >= MTPathNetworkInterval;
    if (measure) {
        _lastNetworkRank = now;
    }
    os_unfair_lock_unlock(&_lock);
    if (MTLogEnabled()) {
        MTLog(@"[MTEdgeRoute network changed: %@]", best != nil ? @"a remembered path" : @"no remembered path");
    }
    if (reset) {
        [self resetTransports];
    }
    if (!active) {
        return;
    }
    // A remembered path is taken at once and checked beside it; without one, the race.
    if (best != nil) {
        [self gatePath:best];
    } else {
        [self raceAll];
    }
    if (measure) {
        // After the check or the race, so that the measurement has the bandwidth alone.
        __weak MTEdgeRoute *weakSelf = self;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(MTPathLaunchDelay * NSEC_PER_SEC)), _queue, ^{
            __strong MTEdgeRoute *strongSelf = weakSelf;
            [strongSelf requestRank:@"network"];
        });
    }
}

#pragma mark - task 113: contexts

// Under the lock: a context to probe through, without a proxy of the user's.
- (MTContext *)probingContext {
    for (MTContext *context in _contexts) {
        if (context.apiEnvironment.socksProxySettings == nil) {
            return context;
        }
    }
    return nil;
}

- (NSArray<MTContext *> *)liveContexts {
    os_unfair_lock_lock(&_lock);
    NSArray<MTContext *> *contexts = _contexts.allObjects;
    os_unfair_lock_unlock(&_lock);
    return contexts;
}

- (void)resetTransports {
    for (MTContext *context in [self liveContexts]) {
        [context resetTransportsOfDatacenterWithId:MTPathDatacenterId];
    }
}

// The search for an address, by the race, in every context.
- (void)raceAll {
    for (MTContext *context in [self liveContexts]) {
        if (context.apiEnvironment.socksProxySettings == nil) {
            [context transportSchemeForDatacenterWithIdRequired:MTPathDatacenterId media:false];
        }
    }
}

// The address of a path: an edge by its URL, the direct path by its first IPv4 address.
- (MTDatacenterAddress *)addressOfPath:(NSString *)path context:(MTContext *)context {
    MTDatacenterAddress *fallback = nil;
    for (MTDatacenterAddress *address in [context addressSetForDatacenterWithId:MTPathDatacenterId].addressList) {
        if (![MTPathOfAddress(address) isEqualToString:path]) {
            continue;
        }
        if (address.websocket || !address.isIpv6) {
            return address;
        }
        if (fallback == nil) {
            fallback = address;
        }
    }
    return fallback;
}

- (void)persistData:(NSData *)data {
    if (data == nil) {
        return;
    }
    os_unfair_lock_lock(&_lock);
    NSString *path = _storagePath;
    os_unfair_lock_unlock(&_lock);
    if (path == nil) {
        return;
    }
    dispatch_async(_queue, ^{
        NSError *error = nil;
        if (![data writeToFile:path options:NSDataWritingAtomic error:&error] && MTLogEnabled()) {
            MTLog(@"[MTEdgeRoute the memory of paths was not written (%d)]", (int)error.code);
        }
    });
}

// Under the lock: the file of the memory, for a process that writes it.
- (NSData *)memoryData {
    if (!_writable) {
        return nil;
    }
    NSError *error = nil;
    NSData *data = [NSJSONSerialization dataWithJSONObject:[_memory dictionary] options:0 error:&error];
    if (data == nil && MTLogEnabled()) {
        MTLog(@"[MTEdgeRoute the memory of paths was not serialized (%d)]", (int)error.code);
    }
    return data;
}

- (void)switchToPath:(NSString *)path {
    os_unfair_lock_lock(&_lock);
    if (MTPathEqual(_current, path)) {
        os_unfair_lock_unlock(&_lock);
        return;
    }
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    _current = path;
    _forgetBefore = now;
    _winPath = nil;
    _transferCandidate = nil;
    NSData *data = nil;
    if (_key != nil && _writable) {
        [_memory setBest:path forKey:_key now:now];
        [_memory setSwitchedForKey:_key now:now];
        data = [self memoryData];
    }
    // The transports already there (the race picked the path they took) stay.
    bool reset = !MTPathEqual(path, _inUse);
    os_unfair_lock_unlock(&_lock);
    if (MTLogEnabled()) {
        MTLog(@"[MTEdgeRoute the path is now %@]", [path isEqualToString:MTPathDirect] ? @"direct" : [NSURL URLWithString:path].host);
    }
    [self persistData:data];
    if (reset) {
        [self resetTransports];
    }
}

// The path in use failed: the best other path that worked in this network, or the race.
- (void)moveAwayFromPath:(NSString *)path {
    os_unfair_lock_lock(&_lock);
    MTContext *context = [self probingContext];
    os_unfair_lock_unlock(&_lock);
    NSArray<NSString *> *paths = context != nil ? MTPathsOfAddresses([context addressSetForDatacenterWithId:MTPathDatacenterId].addressList) : @[];
    os_unfair_lock_lock(&_lock);
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    [_epochFailed addObject:path];
    for (NSString *addressKey in _gatePassed.allKeys) {
        if ([MTPathOfAddress(_gatePassed[addressKey].address) isEqualToString:path]) {
            [_gatePassed removeObjectForKey:addressKey];
        }
    }
    NSMutableDictionary<NSString *, NSNumber *> *scores = [[NSMutableDictionary alloc] init];
    NSSet<NSString *> *excluded = [self excludedNow:now];
    if (_key != nil) {
        for (NSString *other in paths) {
            double score = [_memory scoreOfPath:other key:_key];
            if (![excluded containsObject:other] && [_memory passedPath:other key:_key] && !isnan(score)) {
                scores[other] = @([_memory effectiveScore:score path:other key:_key]);
            }
        }
    }
    NSString *best = MTPathBestOf(scores, MTPathOrder(paths, [self edgesFirstNow:now]));
    if (best == nil && MTPathEqual(_current, path)) {
        _current = nil;
        _forgetBefore = now;
    }
    bool writable = _writable;
    os_unfair_lock_unlock(&_lock);
    if (best != nil) {
        [self switchToPath:best];
        if (writable) {
            [self gatePath:best];
        }
    } else {
        [self resetTransports];
        [self raceAll];
    }
}

#pragma mark - task 113: probes

- (MTSignal *)gateSignalWithContext:(MTContext *)context datacenterId:(NSInteger)datacenterId address:(MTDatacenterAddress *)address {
    __weak MTEdgeRoute *weakSelf = self;
    NSString *addressKey = MTPathAddressKey(address);
    return [[MTSignal alloc] initWithGenerator:^id<MTDisposable>(MTSubscriber *subscriber) {
        __strong MTEdgeRoute *strongSelf = weakSelf;
        if (strongSelf == nil) {
            [subscriber putCompletion];
            return nil;
        }
        os_unfair_lock_lock(&strongSelf->_lock);
        MTPathProbeResult *cached = strongSelf->_gatePassed[addressKey];
        NSUInteger epoch = strongSelf->_epoch;
        MTPathSettings *settings = strongSelf->_settings;
        MTPathSharedProbe *shared = nil;
        bool start = false;
        if (cached == nil) {
            shared = strongSelf->_gateInFlight[addressKey];
            if (shared == nil) {
                shared = [[MTPathSharedProbe alloc] init];
                shared.subscribers = [[NSMutableArray alloc] init];
                strongSelf->_gateInFlight[addressKey] = shared;
                start = true;
            }
            [shared.subscribers addObject:subscriber];
        }
        os_unfair_lock_unlock(&strongSelf->_lock);
        if (cached != nil) {
            [subscriber putNext:cached];
            [subscriber putCompletion];
            return nil;
        }
        if (start) {
            id<MTDisposable> disposable = [[MTPathProbe probeWithContext:context datacenterId:datacenterId address:address down:settings.gateDown up:settings.up stall:settings.stall deadline:settings.deadline] startWithNext:^(MTPathProbeResult *result) {
                __strong MTEdgeRoute *innerSelf = weakSelf;
                if (innerSelf == nil) {
                    return;
                }
                os_unfair_lock_lock(&innerSelf->_lock);
                if (innerSelf->_gateInFlight[addressKey] == shared) {
                    [innerSelf->_gateInFlight removeObjectForKey:addressKey];
                }
                if (result.passed && innerSelf->_epoch == epoch) {
                    innerSelf->_gatePassed[addressKey] = result;
                }
                NSArray<MTSubscriber *> *subscribers = [shared.subscribers copy];
                [shared.subscribers removeAllObjects];
                os_unfair_lock_unlock(&innerSelf->_lock);
                for (MTSubscriber *other in subscribers) {
                    [other putNext:result];
                    [other putCompletion];
                }
            }];
            bool dispose = false;
            os_unfair_lock_lock(&strongSelf->_lock);
            if (shared.cancelled) {
                dispose = true;
            } else {
                shared.disposable = disposable;
            }
            os_unfair_lock_unlock(&strongSelf->_lock);
            if (dispose) {
                [disposable dispose];
            }
        }
        return [[MTBlockDisposable alloc] initWithBlock:^{
            __strong MTEdgeRoute *innerSelf = weakSelf;
            if (innerSelf == nil) {
                return;
            }
            id<MTDisposable> toDispose = nil;
            os_unfair_lock_lock(&innerSelf->_lock);
            [shared.subscribers removeObject:subscriber];
            if (shared.subscribers.count == 0 && innerSelf->_gateInFlight[addressKey] == shared) {
                [innerSelf->_gateInFlight removeObjectForKey:addressKey];
                shared.cancelled = true;
                toDispose = shared.disposable;
                shared.disposable = nil;
            }
            os_unfair_lock_unlock(&innerSelf->_lock);
            [toDispose dispose];
        }];
    }];
}

- (MTSignal *)discoverSchemeWithContext:(MTContext *)context datacenterId:(NSInteger)datacenterId addressList:(NSArray<MTDatacenterAddress *> *)addressList alternatePorts:(NSArray<NSNumber *> *)alternatePorts media:(bool)media {
    if (datacenterId != MTPathDatacenterId || context.apiEnvironment.socksProxySettings != nil || addressList.count == 0) {
        return nil;
    }
    os_unfair_lock_lock(&_lock);
    bool unsupported = [self unsupportedAt:CFAbsoluteTimeGetCurrent()];
    os_unfair_lock_unlock(&_lock);
    if (unsupported) {
        return nil;
    }
    __weak MTEdgeRoute *weakSelf = self;
    MTSignal *roundSignal = [[[MTSignal alloc] initWithGenerator:^id<MTDisposable>(MTSubscriber *subscriber) {
        __strong MTEdgeRoute *strongSelf = weakSelf;
        if (strongSelf == nil) {
            [subscriber putCompletion];
            return nil;
        }
        os_unfair_lock_lock(&strongSelf->_lock);
        CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
        NSString *best = strongSelf->_current;
        if (best == nil && strongSelf->_key != nil) {
            best = [strongSelf->_memory bestForKey:strongSelf->_key now:now];
        }
        NSSet<NSString *> *excluded = [strongSelf excludedNow:now];
        bool edgesFirst = [strongSelf edgesFirstNow:now];
        NSTimeInterval stagger = strongSelf->_settings.raceStagger;
        os_unfair_lock_unlock(&strongSelf->_lock);
        if (best != nil && [excluded containsObject:best]) {
            best = nil;
        }
        NSArray<NSArray<NSString *> *> *tiers = MTPathRaceTiers(MTPathsOfAddresses(addressList), best, edgesFirst, excluded);
        NSMutableArray<MTPathRaceEntry *> *entries = [[NSMutableArray alloc] init];
        NSMutableSet<NSString *> *seen = [[NSMutableSet alloc] init];
        for (MTDatacenterAddress *address in addressList) {
            NSString *path = MTPathOfAddress(address);
            NSUInteger tier = 0;
            while (tier < tiers.count && ![tiers[tier] containsObject:path]) {
                tier += 1;
            }
            MTPathRaceEntry *entry = [[MTPathRaceEntry alloc] init];
            entry.address = address;
            entry.tier = tier;
            [entries addObject:entry];
            [seen addObject:MTPathAddressKey(address)];
        }
        // The other ports of upstream's search, for networks that filter ports, only when
        // everything else dropped out.
        for (MTDatacenterAddress *address in addressList) {
            if (address.websocket || address.isIpv6) {
                continue;
            }
            for (NSNumber *port in alternatePorts) {
                MTDatacenterAddress *portAddress = [[MTDatacenterAddress alloc] initWithIp:address.ip port:(uint16_t)port.intValue preferForMedia:address.preferForMedia restrictToTcp:address.restrictToTcp cdn:address.cdn preferForProxy:address.preferForProxy secret:address.secret];
                if ([seen containsObject:MTPathAddressKey(portAddress)]) {
                    continue;
                }
                [seen addObject:MTPathAddressKey(portAddress)];
                MTPathRaceEntry *entry = [[MTPathRaceEntry alloc] init];
                entry.address = portAddress;
                entry.tier = tiers.count;
                [entries addObject:entry];
            }
        }
        NSUInteger tierCount = tiers.count;
        for (MTPathRaceEntry *entry in entries) {
            tierCount = MAX(tierCount, entry.tier + 1);
        }
        MTPathRace *race = [[MTPathRace alloc] initWithRoute:strongSelf context:context datacenterId:datacenterId media:media entries:entries tiers:tierCount stagger:stagger subscriber:subscriber];
        [race start];
        return [[MTBlockDisposable alloc] initWithBlock:^{
            [[MTTcpConnection tcpQueue] dispatchOnQueue:^{
                [race cancel];
            }];
        }];
    }] startOn:[MTTcpConnection tcpQueue]];
    return [[[MTDiscoverConnectionSignals repeatSignal:roundSignal withBackoffFrom:MTPathRetryFrom upTo:MTPathRetryUpTo onQueue:[MTQueue concurrentDefaultQueue]] take:1] catch:^MTSignal *(__unused id error) {
        return [MTSignal complete];
    }];
}

- (void)race:(MTPathRace *)__unused race finishedWithResults:(NSArray<MTPathProbeResult *> *)results winner:(MTPathProbeResult *)winner {
    if (winner == nil) {
        // Every path dropped out: the network, not the paths; nothing is remembered.
        if (MTLogEnabled()) {
            MTLog(@"[MTEdgeRoute no path passed]");
        }
        return;
    }
    os_unfair_lock_lock(&_lock);
    if (winner.outcome == MTPathOutcomeUnsupported) {
        [self markUnsupported];
        os_unfair_lock_unlock(&_lock);
        if (MTLogEnabled()) {
            MTLog(@"[MTEdgeRoute the server does not answer probes; the order of task 109 until the next app configuration or failed_ttl_s]");
        }
        return;
    }
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    NSMutableSet<NSString *> *working = [[NSMutableSet alloc] init];
    for (MTPathProbeResult *result in results) {
        if (result.works) {
            [working addObject:MTPathOfAddress(result.address)];
        }
    }
    NSMutableSet<NSString *> *recorded = [[NSMutableSet alloc] init];
    for (MTPathProbeResult *result in results) {
        NSString *path = MTPathOfAddress(result.address);
        if (!result.works) {
            if ([working containsObject:path]) {
                continue;
            }
            [_epochFailed addObject:path];
        }
        if (_key != nil && _writable && ![recorded containsObject:path] && (result.works || ![working containsObject:path])) {
            [recorded addObject:path];
            [_memory recordPath:path key:_key outcome:result.outcome scoreMs:result.scoreMs rank:false now:now badTtl:_settings.badTtl failedTtl:_settings.failedTtl];
        }
    }
    NSData *data = [self memoryData];
    os_unfair_lock_unlock(&_lock);
    [self persistData:data];
    [self switchToPath:MTPathOfAddress(winner.address)];
}

// A check of the remembered path beside the connection that already uses it.
- (void)gatePath:(NSString *)path {
    os_unfair_lock_lock(&_lock);
    MTContext *context = [self probingContext];
    NSUInteger epoch = _epoch;
    os_unfair_lock_unlock(&_lock);
    if (context == nil) {
        return;
    }
    MTDatacenterAddress *address = [self addressOfPath:path context:context];
    if (address == nil) {
        return;
    }
    __weak MTEdgeRoute *weakSelf = self;
    [[self gateSignalWithContext:context datacenterId:MTPathDatacenterId address:address] startWithNext:^(MTPathProbeResult *result) {
        __strong MTEdgeRoute *strongSelf = weakSelf;
        [strongSelf gateOfPath:path epoch:epoch result:result];
    }];
}

- (void)gateOfPath:(NSString *)path epoch:(NSUInteger)epoch result:(MTPathProbeResult *)result {
    if (result.passed) {
        return;
    }
    os_unfair_lock_lock(&_lock);
    if (_epoch != epoch) {
        os_unfair_lock_unlock(&_lock);
        return;
    }
    if (result.outcome == MTPathOutcomeUnsupported) {
        [self markUnsupported];
        os_unfair_lock_unlock(&_lock);
        return;
    }
    if (_key != nil && _writable) {
        [_memory recordPath:path key:_key outcome:result.outcome scoreMs:result.scoreMs rank:false now:CFAbsoluteTimeGetCurrent() badTtl:_settings.badTtl failedTtl:_settings.failedTtl];
    }
    NSData *data = [self memoryData];
    bool current = MTPathEqual(_current, path);
    os_unfair_lock_unlock(&_lock);
    [self persistData:data];
    if (current) {
        if (MTLogEnabled()) {
            MTLog(@"[MTEdgeRoute the remembered path did not pass]");
        }
        [self moveAwayFromPath:path];
    }
}

#pragma mark - task 113: measurements

- (void)launchCheck {
    os_unfair_lock_lock(&_lock);
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    double ranked = _key != nil ? [_memory lastRankForKey:_key] : now;
    bool due = _key != nil && now - ranked >= _settings.rankMinInterval;
    // Measured recently: the periodic measurements go on from that one.
    NSTimeInterval next = MAX(ranked + _settings.reprobe - now, MTPathSilenceInterval);
    _periodicGeneration += 1;
    NSUInteger generation = _periodicGeneration;
    os_unfair_lock_unlock(&_lock);
    if (due) {
        [self requestRank:@"launch"];
    } else {
        __weak MTEdgeRoute *weakSelf = self;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(next * NSEC_PER_SEC)), _queue, ^{
            __strong MTEdgeRoute *strongSelf = weakSelf;
            [strongSelf periodicCheck:generation];
        });
    }
}

- (void)requestRank:(NSString *)reason {
    os_unfair_lock_lock(&_lock);
    if (!_writable || [self unsupportedAt:CFAbsoluteTimeGetCurrent()] || _key == nil) {
        os_unfair_lock_unlock(&_lock);
        return;
    }
    if (!_foreground || _probing) {
        // In the app on the screen only, one at a time.
        _pendingRank = reason;
        os_unfair_lock_unlock(&_lock);
        return;
    }
    MTContext *context = [self probingContext];
    if (context == nil) {
        os_unfair_lock_unlock(&_lock);
        return;
    }
    _probing = true;
    _round += 1;
    NSInteger roundId = _round;
    NSString *key = _key;
    NSString *current = _current;
    MTPathSettings *settings = _settings;
    os_unfair_lock_unlock(&_lock);
    if (MTLogEnabled()) {
        MTLog(@"[MTEdgeRoute measuring the paths (%@)]", reason);
    }
    NSArray<NSString *> *paths = MTPathsOfAddresses([context addressSetForDatacenterWithId:MTPathDatacenterId].addressList);
    // The direct path and the one in use first; the other edges after them, if needed.
    NSMutableArray<NSString *> *first = [[NSMutableArray alloc] init];
    for (NSString *path in paths) {
        if ([path isEqualToString:MTPathDirect] || MTPathEqual(path, current)) {
            [first addObject:path];
        }
    }
    NSMutableArray<MTPathProbeResult *> *results = [[NSMutableArray alloc] init];
    __weak MTEdgeRoute *weakSelf = self;
    [self measurePaths:first context:context settings:settings results:results completion:^{
        __strong MTEdgeRoute *strongSelf = weakSelf;
        if (strongSelf == nil) {
            return;
        }
        MTPathProbeResult *direct = nil;
        for (MTPathProbeResult *result in results) {
            if (!result.address.websocket) {
                direct = result;
            }
        }
        os_unfair_lock_lock(&strongSelf->_lock);
        bool edgesFirst = [strongSelf edgesFirstNow:CFAbsoluteTimeGetCurrent()];
        os_unfair_lock_unlock(&strongSelf->_lock);
        NSArray<NSString *> *participants = MTPathRankParticipants(paths, current, edgesFirst, direct != nil && direct.works, direct != nil ? direct.scoreMs : NAN, settings.edgeProbeIfDirectMs);
        NSMutableArray<NSString *> *rest = [[NSMutableArray alloc] init];
        for (NSString *path in participants) {
            if (![first containsObject:path]) {
                [rest addObject:path];
            }
        }
        [strongSelf measurePaths:rest context:context settings:settings results:results completion:^{
            __strong MTEdgeRoute *innerSelf = weakSelf;
            [innerSelf rankFinishedWithResults:results paths:paths key:key roundId:roundId];
        }];
    }];
}

// One after another, so that they do not share the bandwidth they measure.
- (void)measurePaths:(NSArray<NSString *> *)paths context:(MTContext *)context settings:(MTPathSettings *)settings results:(NSMutableArray<MTPathProbeResult *> *)results completion:(void (^)(void))completion {
    if (paths.count == 0) {
        completion();
        return;
    }
    NSArray<NSString *> *rest = [paths subarrayWithRange:NSMakeRange(1, paths.count - 1)];
    MTDatacenterAddress *address = [self addressOfPath:paths[0] context:context];
    if (address == nil) {
        [self measurePaths:rest context:context settings:settings results:results completion:completion];
        return;
    }
    __weak MTEdgeRoute *weakSelf = self;
    [[MTPathProbe probeWithContext:context datacenterId:MTPathDatacenterId address:address down:settings.rankDown up:settings.up stall:settings.stall deadline:settings.deadline] startWithNext:^(MTPathProbeResult *result) {
        [results addObject:result];
        dispatch_async(self->_queue, ^{
            __strong MTEdgeRoute *strongSelf = weakSelf;
            [strongSelf measurePaths:rest context:context settings:settings results:results completion:completion];
        });
    }];
}

- (bool)transferringAt:(CFAbsoluteTime)now {
    return _lastHeavy != 0.0 && now - _lastHeavy < MTPathTransferWindow;
}

- (void)rankFinishedWithResults:(NSArray<MTPathProbeResult *> *)results paths:(NSArray<NSString *> *)paths key:(NSString *)key roundId:(NSInteger)roundId {
    os_unfair_lock_lock(&_lock);
    _probing = false;
    NSString *pending = _pendingRank;
    _pendingRank = nil;
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    bool unsupported = false;
    for (MTPathProbeResult *result in results) {
        if (result.outcome == MTPathOutcomeUnsupported) {
            unsupported = true;
        }
    }
    if (unsupported) {
        [self markUnsupported];
    }
    if (unsupported || ![key isEqualToString:_key]) {
        os_unfair_lock_unlock(&_lock);
        if (pending != nil) {
            [self requestRank:pending];
        }
        return;
    }
    bool anyWorks = false;
    for (MTPathProbeResult *result in results) {
        anyWorks = anyWorks || result.works;
    }
    NSMutableDictionary<NSString *, NSNumber *> *scores = [[NSMutableDictionary alloc] init];
    if (anyWorks) {
        // Where nothing worked, it is the network: nothing is remembered.
        for (MTPathProbeResult *result in results) {
            NSString *path = MTPathOfAddress(result.address);
            [_memory recordPath:path key:key outcome:result.outcome scoreMs:result.scoreMs rank:true now:now badTtl:_settings.badTtl failedTtl:_settings.failedTtl];
            if (result.works) {
                scores[path] = @([_memory effectiveScore:result.scoreMs path:path key:key]);
            }
        }
        [_memory setRankedForKey:key now:now];
    }
    bool edgesFirst = [self edgesFirstNow:now];
    NSString *best = MTPathBestOf(scores, MTPathOrder(paths, edgesFirst));
    NSString *current = _current;
    NSString *target = nil;
    NSTimeInterval again = 0.0;
    if (best != nil && current == nil) {
        target = best;
    } else if (best != nil && ![best isEqualToString:current]) {
        NSNumber *currentScore = scores[current];
        bool previousWin = MTPathEqual(_winPath, best) && _winRound == roundId - 1;
        MTPathSwitch decision = MTPathDecideSwitch(currentScore != nil ? currentScore.doubleValue : INFINITY, currentScore != nil, scores[best].doubleValue, previousWin, now - [_memory lastSwitchForKey:key], [self transferringAt:now], 0.0, _settings);
        switch (decision) {
            case MTPathSwitchNow:
                target = best;
                break;
            case MTPathSwitchConfirm:
                _winPath = best;
                _winRound = roundId;
                again = _settings.confirm;
                break;
            case MTPathSwitchWaitDwell:
                _winPath = best;
                _winRound = roundId;
                again = MAX([_memory lastSwitchForKey:key] + _settings.minDwell - now, 1.0);
                break;
            case MTPathSwitchWaitTransfer:
                _transferCandidate = best;
                _transferSince = now;
                break;
            case MTPathSwitchStay:
                _winPath = nil;
                break;
        }
    } else {
        _winPath = nil;
    }
    NSData *data = [self memoryData];
    _periodicGeneration += 1;
    NSUInteger generation = _periodicGeneration;
    NSTimeInterval reprobe = _settings.reprobe;
    bool transfer = _transferCandidate != nil;
    os_unfair_lock_unlock(&_lock);
    [self persistData:data];
    __weak MTEdgeRoute *weakSelf = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(reprobe * NSEC_PER_SEC)), _queue, ^{
        __strong MTEdgeRoute *strongSelf = weakSelf;
        [strongSelf periodicCheck:generation];
    });
    if (again > 0.0) {
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(again * NSEC_PER_SEC)), _queue, ^{
            __strong MTEdgeRoute *strongSelf = weakSelf;
            [strongSelf requestRank:@"confirm"];
        });
    }
    if (transfer) {
        [self scheduleTransferCheck];
    }
    if (target != nil) {
        [self switchToPath:target];
    }
    if (pending != nil) {
        [self requestRank:pending];
    }
}

- (void)scheduleTransferCheck {
    __weak MTEdgeRoute *weakSelf = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(MTPathTransferCheck * NSEC_PER_SEC)), _queue, ^{
        __strong MTEdgeRoute *strongSelf = weakSelf;
        [strongSelf transferCheck];
    });
}

// A switch waits for a transfer of a file, at most MTPathTransferWait.
- (void)transferCheck {
    os_unfair_lock_lock(&_lock);
    NSString *candidate = _transferCandidate;
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    bool wait = candidate != nil && [self transferringAt:now] && now - _transferSince < MTPathTransferWait;
    if (candidate != nil && !wait) {
        _transferCandidate = nil;
    }
    os_unfair_lock_unlock(&_lock);
    if (candidate == nil) {
        return;
    }
    if (wait) {
        [self scheduleTransferCheck];
    } else {
        [self switchToPath:candidate];
    }
}

- (void)periodicCheck:(NSUInteger)generation {
    os_unfair_lock_lock(&_lock);
    bool current = generation == _periodicGeneration;
    bool lowPower = false;
    if (@available(iOS 9.0, macOS 12.0, *)) {
        lowPower = [NSProcessInfo processInfo].lowPowerModeEnabled;
    }
    // No periodic measurements in the background or in the modes that save data or power.
    bool run = current && _foreground && !_constrained && !lowPower;
    NSTimeInterval reprobe = _settings.reprobe;
    os_unfair_lock_unlock(&_lock);
    if (!current) {
        return;
    }
    if (run) {
        [self requestRank:@"periodic"];
    } else {
        __weak MTEdgeRoute *weakSelf = self;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(reprobe * NSEC_PER_SEC)), _queue, ^{
            __strong MTEdgeRoute *strongSelf = weakSelf;
            [strongSelf periodicCheck:generation];
        });
    }
}

- (NSTimeInterval)silenceSuspectSeconds {
    os_unfair_lock_lock(&_lock);
    NSTimeInterval result = _writable && ![self unsupportedAt:CFAbsoluteTimeGetCurrent()] ? _settings.suspect : 0.0;
    os_unfair_lock_unlock(&_lock);
    return result;
}

- (void)transportSuspectsSilenceWithAddress:(MTDatacenterAddress *)__unused address {
    os_unfair_lock_lock(&_lock);
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    bool measure = _writable && ![self unsupportedAt:now] && now - _lastSuspect >= MTPathSilenceInterval;
    if (measure) {
        _lastSuspect = now;
    }
    os_unfair_lock_unlock(&_lock);
    if (measure) {
        [self requestRank:@"suspect"];
    }
}

- (void)transportMovedBytes:(NSUInteger)length {
    os_unfair_lock_lock(&_lock);
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    if (now - _bucketStart >= MTPathTransferWindow) {
        _bucketStart = now;
        _bucketBytes = 0;
    }
    _bucketBytes += length;
    if (_bucketBytes >= MTPathTransferBytes) {
        _lastHeavy = now;
    }
    os_unfair_lock_unlock(&_lock);
}

@end
'''

EDGE_SWIFT_SOURCE = r'''import Foundation
import MtProtoKit

// pluma: the edges of the Pluma server (task 109, ADR 0072 of the server
// repository): wss://<edge>/apiws through a CDN, the last addresses of
// datacenter 1 unless the server puts them first. The build's list
// (PLUMA_EDGE_WS_URLS) holds until the server's app configuration gives its
// own, the key pluma_edge:
// {"v":1,"ws":["wss://…/apiws"],"order":["direct","edge"],"sticky_s":1800}.
// A value that is not exactly that, or none, is the build's list again.
struct PlumaEdgeConfiguration: Equatable {
    //BUILT-IN EDGES
    static let builtInUrls: [String] = []
    static let maxEdges = 4
    static let defaultStickySeconds: Int32 = 1800

    static let builtIn = PlumaEdgeConfiguration(urls: PlumaEdgeConfiguration.builtInUrls, edgesFirst: false, stickySeconds: PlumaEdgeConfiguration.defaultStickySeconds)

    let urls: [String]
    let edgesFirst: Bool
    let stickySeconds: Int32

    init(urls: [String], edgesFirst: Bool, stickySeconds: Int32) {
        self.urls = urls
        self.edgesFirst = edgesFirst
        self.stickySeconds = stickySeconds
    }

    init?(value: [String: Any]) {
        guard let version = value["v"] as? Double, version == 1.0 else {
            return nil
        }
        guard let ws = value["ws"] as? [Any], ws.count >= 1, ws.count <= PlumaEdgeConfiguration.maxEdges else {
            return nil
        }
        var urls: [String] = []
        for item in ws {
            guard let url = item as? String, plumaEdgeUrlIsValid(url), !urls.contains(url) else {
                return nil
            }
            urls.append(url)
        }
        guard let order = value["order"] as? [Any], order.count == 2, let first = order[0] as? String, let second = order[1] as? String else {
            return nil
        }
        switch (first, second) {
        case ("direct", "edge"):
            self.edgesFirst = false
        case ("edge", "direct"):
            self.edgesFirst = true
        default:
            return nil
        }
        guard let sticky = value["sticky_s"] as? Double, sticky.rounded() == sticky, sticky >= 60.0, sticky <= 86400.0 else {
            return nil
        }
        self.urls = urls
        self.stickySeconds = Int32(sticky)
    }

    static func with(appConfiguration: AppConfiguration) -> PlumaEdgeConfiguration {
        if let data = appConfiguration.data, let value = data["pluma_edge"] as? [String: Any], let configuration = PlumaEdgeConfiguration(value: value) {
            return configuration
        }
        return .builtIn
    }

    var addresses: [MTDatacenterAddress] {
        return self.urls.map { MTDatacenterAddress(webSocketUrl: $0) }
    }

    func apply() {
        MTContext.setEdgesFirst(self.edgesFirst, stickySeconds: Double(self.stickySeconds))
    }
}

// wss://<host>[:port]/<path>: a host name (TLS checks the edge by it), not
// an address; no user, query or fragment.
func plumaEdgeUrlIsValid(_ string: String) -> Bool {
    guard string.count <= 512, let components = URLComponents(string: string), components.scheme == "wss" else {
        return false
    }
    guard let host = components.host, !host.isEmpty, host == host.lowercased() else {
        return false
    }
    if host.contains(":") || host.allSatisfy({ $0.isNumber || $0 == "." }) {
        return false
    }
    if !host.allSatisfy({ ($0 >= "a" && $0 <= "z") || ($0 >= "0" && $0 <= "9") || $0 == "." || $0 == "-" }) {
        return false
    }
    if components.user != nil || components.password != nil || components.query != nil || components.fragment != nil {
        return false
    }
    return components.path.hasPrefix("/")
}

extension Network {
    // The edges of a new app configuration: the connections take them at
    // their next choice of an address. The server is datacenter 1.
    func updatePlumaEdge(_ configuration: PlumaEdgeConfiguration) {
        configuration.apply()
        self.context.replaceEdges(datacenterId: 1, edges: configuration.addresses)
    }
}
'''

EDGE_BUILT_IN = "    //BUILT-IN EDGES\n    static let builtInUrls: [String] = []\n"


def edge_swift_source(urls):
    """PlumaEdge.swift with the build's edges."""
    if EDGE_SWIFT_SOURCE.count(EDGE_BUILT_IN) != 1:
        raise PatchError(f"{EDGE_SWIFT}: the list of the build's edges is not where the patch writes it")
    listed = "".join(f"        {json.dumps(url)},\n" for url in urls)
    return EDGE_SWIFT_SOURCE.replace(
        EDGE_BUILT_IN,
        "    // The build's edges, PLUMA_EDGE_WS_URLS, in the order the app tries them.\n"
        f"    static let builtInUrls: [String] = [\n{listed}    ]\n")


def edge_files(c):
    return ((EDGE_SOCKET_H, EDGE_SOCKET_H_SOURCE), (EDGE_SOCKET_M, EDGE_SOCKET_M_SOURCE),
            (EDGE_ROUTE_H, EDGE_ROUTE_H_SOURCE), (EDGE_ROUTE_M, EDGE_ROUTE_M_SOURCE),
            (EDGE_SWIFT, edge_swift_source(c.edge_urls)))


EDGE_CHOOSE_OLD = src(" " * 8, """
    for (MTTransportScheme *scheme in schemes.reverseObjectEnumerator) {
        if (scheme.address.isIpv6 && !scanIpv6) {
            continue;
        }
        [self _withTransportSchemeStatsForDatacenterId:datacenterId transportScheme:scheme process:^MTTransportSchemeStats *(MTTransportSchemeStats *current) {
            if (schemeWithEarliestFailure == nil) {
                schemeWithEarliestFailure = scheme;
                earliestFailure = current.lastFailureTimestamp;
            } else if (earliestFailure > current.lastFailureTimestamp) {
                earliestFailure = current.lastFailureTimestamp;
                schemeWithEarliestFailure = scheme;
            }
            return current;
        }];
    }
""")

EDGE_CHOOSE_NEW = src(" " * 8, """
    // pluma: the path to the Pluma server (tasks 109 and 113, MTEdgeRoute). Of the
    // addresses that failed as long ago (or never), the route's rank decides: the path in
    // use first, then the direct ones before the edges and the edges in their order,
    // unless the edges go first now; failures before the last change of the path or of
    // that order count as none. No edge with a proxy of the user's.
    int32_t forgetBefore = 0;
    [[MTEdgeRoute shared] edgesFirstForgettingBefore:&forgetBefore];
    bool proxy = _apiEnvironment.socksProxySettings != nil;
    NSMutableArray<MTDatacenterAddress *> *edges = [[NSMutableArray alloc] init];
    for (MTTransportScheme *scheme in schemes) {
        if (scheme.address.websocket && ![edges containsObject:scheme.address]) {
            [edges addObject:scheme.address];
        }
    }
    __block NSInteger bestRank = 0;
    for (MTTransportScheme *scheme in schemes.reverseObjectEnumerator) {
        if (scheme.address.isIpv6 && !scanIpv6) {
            continue;
        }
        if (scheme.address.websocket && proxy) {
            continue;
        }
        NSInteger rank = [[MTEdgeRoute shared] rankOfAddress:scheme.address edges:edges];
        [self _withTransportSchemeStatsForDatacenterId:datacenterId transportScheme:scheme process:^MTTransportSchemeStats *(MTTransportSchemeStats *current) {
            int32_t failure = current.lastFailureTimestamp < forgetBefore ? 0 : current.lastFailureTimestamp;
            if (schemeWithEarliestFailure == nil || failure < earliestFailure || (failure == earliestFailure && rank < bestRank)) {
                schemeWithEarliestFailure = scheme;
                earliestFailure = failure;
                bestRank = rank;
            }
            return current;
        }];
    }
""")

EDGE_SEED_METHOD = src("", """
    - (void)setSeedAddressSetForDatacenterWithId:(NSInteger)datacenterId seedAddressSet:(MTDatacenterAddressSet *)seedAddressSet
    {
        [[MTContext contextQueue] dispatchOnQueue:^
        {
            _datacenterSeedAddressSetById[@(datacenterId)] = seedAddressSet;
        }];
    }
""")

EDGE_CONTEXT_METHODS = src("", """

    // pluma: the edges of the Pluma server (task 109).
    + (void)setEdgesFirst:(bool)edgesFirst stickySeconds:(NSTimeInterval)stickySeconds
    {
        [[MTEdgeRoute shared] setEdgesFirst:edgesFirst stickySeconds:stickySeconds];
    }

    - (void)replaceEdgesOfDatacenterWithId:(NSInteger)datacenterId edges:(NSArray<MTDatacenterAddress *> *)edges
    {
        [[MTContext contextQueue] dispatchOnQueue:^
        {
            MTDatacenterAddressSet *current = _datacenterSeedAddressSetById[@(datacenterId)];
            if (current == nil) {
                return;
            }
            NSMutableArray<MTDatacenterAddress *> *addressList = [[NSMutableArray alloc] init];
            for (MTDatacenterAddress *address in current.addressList) {
                if (!address.websocket) {
                    [addressList addObject:address];
                }
            }
            [addressList addObjectsFromArray:edges];
            if ([current.addressList isEqualToArray:addressList]) {
                return;
            }
            _datacenterSeedAddressSetById[@(datacenterId)] = [[MTDatacenterAddressSet alloc] initWithAddressList:addressList];
            // A transport keeps the schemes it was made with (MTProto resetTransport), so the
            // running ones are reset to take the new edges; it happens only when they change.
            NSArray *changeListeners = [[NSArray alloc] initWithArray:_changeListeners];
            for (MTWeakContextChangeListener *value in changeListeners) {
                id<MTContextChangeListener> listener = value.target;
                if ([listener respondsToSelector:@selector(contextDatacenterTransportSchemesUpdated:datacenterId:shouldReset:)]) {
                    [listener contextDatacenterTransportSchemesUpdated:self datacenterId:datacenterId shouldReset:true];
                }
            }
        }];
    }
""")

EDGE_DISCOVER_PROBE = src(" " * 8, """
    // pluma: an edge of the Pluma server (task 109): a WebSocket in TLS through a CDN,
    // with no other ports. Its handshake takes longer than a TCP one, and it starts
    // after the direct addresses, so that the direct path wins when both answer,
    // unless the edges go first now.
    if (address.websocket) {
        MTSignal *edgeSignal = [[[self tcpConnectionWithContext:context datacenterId:datacenterId address:address] then:[MTSignal single:tcpTransportScheme]] timeout:MTEdgeProbeTimeout onQueue:[MTQueue concurrentDefaultQueue] orSignal:[MTSignal fail:nil]];
        if (![[MTEdgeRoute shared] edgesFirstForgettingBefore:NULL]) {
            edgeSignal = [edgeSignal delay:MTEdgeProbeDelay onQueue:[MTQueue concurrentDefaultQueue]];
        }
        [bestTcp4Signals addObject:[edgeSignal catch:^MTSignal *(__unused id error) {
            return [MTSignal complete];
        }]];
        continue;
    }
""")


def edge_seed_old(c):
    """The seed loop of Network.swift as patch() leaves it."""
    return src(" " * 12, f"""
        for (id, ips) in seedAddressList {{
            context.setSeedAddressSetForDatacenterWithId(id, seedAddressSet: MTDatacenterAddressSet(addressList: ips.map {{ MTDatacenterAddress(ip: $0, port: {c.port}, preferForMedia: false, restrictToTcp: false, cdn: false, preferForProxy: false, secret: nil) }}))
        }}
    """)


def edge_seed_new(c):
    return src(" " * 12, f"""
        // pluma: the edges of the server (task 109, PlumaEdge.swift) are its last
        // addresses, in the order of the server's pluma_edge, or of the build when the
        // server has given none.
        let plumaEdge = PlumaEdgeConfiguration.with(appConfiguration: appConfiguration)
        plumaEdge.apply()
        for (id, ips) in seedAddressList {{
            context.setSeedAddressSetForDatacenterWithId(id, seedAddressSet: MTDatacenterAddressSet(addressList: ips.map {{ MTDatacenterAddress(ip: $0, port: {c.port}, preferForMedia: false, restrictToTcp: false, cdn: false, preferForProxy: false, secret: nil) }} + plumaEdge.addresses))
        }}
    """)


EDGE_ACCOUNT_ANCHOR = ("        if !supplementary {\n"
                       "            self.managedOperationsDisposable.add(managedNetworkTelemetryReports(postbox: postbox, network: network).start())\n"
                       "        }\n")
EDGE_ACCOUNT = src(" " * 8, """
    // pluma: the edges of the server follow pluma_edge of the app configuration (task 109).
    self.managedOperationsDisposable.add((postbox.preferencesView(keys: [PreferencesKeys.appConfiguration])
    |> map { view -> PlumaEdgeConfiguration in
        return PlumaEdgeConfiguration.with(appConfiguration: view.values[PreferencesKeys.appConfiguration]?.get(AppConfiguration.self) ?? .defaultValue)
    }
    |> distinctUntilChanged).start(next: { configuration in
        network.updatePlumaEdge(configuration)
    }))
""")

# (file, old, new): each old occurs once in upstream's file (in Network.swift,
# as patch() leaves it), and new holds old where the edit only adds.
EDGE_EDITS = (
    (EDGE_ADDRESS_H,
     "@property (nonatomic, readonly) NSData * _Nullable secret;\n",
     "@property (nonatomic, readonly) NSData * _Nullable secret;\n"
     "// pluma: an edge of the Pluma server (task 109): ip holds its wss:// URL, and the\n"
     "// connection is a WebSocket in TLS (MTWebSocketConnection), not a socket.\n"
     "@property (nonatomic, readonly) bool websocket;\n"),
    (EDGE_ADDRESS_H,
     "- (BOOL)isEqualToAddress:(MTDatacenterAddress * _Nonnull)other;\n",
     "- (instancetype _Nonnull)initWithWebSocketUrl:(NSString * _Nonnull)url; // pluma: an edge (task 109)\n"
     "\n"
     "- (BOOL)isEqualToAddress:(MTDatacenterAddress * _Nonnull)other;\n"),
    (EDGE_ADDRESS_M,
     "- (instancetype)initWithCoder:(NSCoder *)aDecoder\n",
     src("", """
         // pluma: an edge of the Pluma server (task 109). The URL takes the place of the
         // address, so that address sets, schemes and statistics keep it as any other;
         // the port is wss://'s, for what reads it.
         - (instancetype)initWithWebSocketUrl:(NSString *)url
         {
             self = [super init];
             if (self != nil)
             {
                 _ip = url;
                 _port = 443;
                 _websocket = true;
             }
             return self;
         }

         - (instancetype)initWithCoder:(NSCoder *)aDecoder
     """)),
    (EDGE_ADDRESS_M,
     '        _secret = [aDecoder decodeObjectForKey:@"secret"];\n',
     '        _secret = [aDecoder decodeObjectForKey:@"secret"];\n'
     '        _websocket = [aDecoder decodeBoolForKey:@"websocket"]; // pluma: false in what older builds kept\n'),
    (EDGE_ADDRESS_M,
     '    [aCoder encodeObject:_secret forKey:@"secret"];\n',
     '    [aCoder encodeObject:_secret forKey:@"secret"];\n'
     '    [aCoder encodeBool:_websocket forKey:@"websocket"]; // pluma: the edges (task 109)\n'),
    (EDGE_ADDRESS_M,
     "    if (_preferForProxy != other.preferForProxy) {\n        return false;\n    }\n",
     "    if (_preferForProxy != other.preferForProxy) {\n        return false;\n    }\n"
     "    \n"
     "    // pluma: an edge is not an address of the same text (task 109).\n"
     "    if (_websocket != other.websocket) {\n        return false;\n    }\n"),
    (EDGE_ADDRESS_M,
     '    return [[NSString alloc] initWithFormat:@"%@:%d (media: %@, cdn: %@, static: %@, secret: %@)", '
     '_ip == nil ? _host : _ip, (int)_port, _preferForMedia ? @"yes" : @"no", _cdn ? @"yes" : @"no", '
     '_preferForProxy ? @"yes" : @"no", _secret];\n',
     '    // pluma: and whether it is an edge (task 109).\n'
     '    return [[NSString alloc] initWithFormat:@"%@:%d (media: %@, cdn: %@, static: %@, secret: %@, websocket: %@)", '
     '_ip == nil ? _host : _ip, (int)_port, _preferForMedia ? @"yes" : @"no", _cdn ? @"yes" : @"no", '
     '_preferForProxy ? @"yes" : @"no", _secret, _websocket ? @"yes" : @"no"];\n'),
    (EDGE_CONTEXT_H,
     "- (void)setSeedAddressSetForDatacenterWithId:(NSInteger)datacenterId seedAddressSet:(MTDatacenterAddressSet * _Nonnull)seedAddressSet;\n",
     "- (void)setSeedAddressSetForDatacenterWithId:(NSInteger)datacenterId seedAddressSet:(MTDatacenterAddressSet * _Nonnull)seedAddressSet;\n"
     "// pluma: the edges of the Pluma server (task 109, MTEdgeRoute): whether they go before\n"
     "// the direct addresses, and how long the client keeps to them after moving there; and\n"
     "// the edges among a datacenter's seed addresses, replaced (the direct ones stay) for\n"
     "// the next choice of an address.\n"
     "+ (void)setEdgesFirst:(bool)edgesFirst stickySeconds:(NSTimeInterval)stickySeconds NS_SWIFT_NAME(setEdgesFirst(_:stickySeconds:));\n"
     "- (void)replaceEdgesOfDatacenterWithId:(NSInteger)datacenterId edges:(NSArray<MTDatacenterAddress *> * _Nonnull)edges "
     "NS_SWIFT_NAME(replaceEdges(datacenterId:edges:));\n"),
    (EDGE_CONTEXT_M,
     '#import "MTTransportSchemeStats.h"\n',
     '#import "MTTransportSchemeStats.h"\n#import "MTEdgeRoute.h" // pluma: the edges (task 109)\n'),
    (EDGE_CONTEXT_M, EDGE_SEED_METHOD, EDGE_SEED_METHOD + "\n" + EDGE_CONTEXT_METHODS),
    (EDGE_CONTEXT_M, EDGE_CHOOSE_OLD, EDGE_CHOOSE_NEW),
    (EDGE_CONNECTION_H,
     "@property (nonatomic, strong, readonly) NSString *interface;\n",
     "@property (nonatomic, strong, readonly) NSString *interface;\n"
     "// pluma: the connection closed because no byte answered a request in time\n"
     "// (responseTimeout): the silence the edges count (task 109, MTEdgeRoute).\n"
     "@property (nonatomic, readonly) bool responseTimedOut;\n"),
    (EDGE_CONNECTION_M,
     '#import "MTDNS.h"\n',
     '#import "MTDNS.h"\n#import "MTWebSocketConnection.h" // pluma: the edges (task 109)\n'),
    (EDGE_CONNECTION_M,
     "            id<MTTcpConnectionInterface> injected = nil;\n"
     "            if (_makeTcpConnectionInterface) {\n",
     src(" " * 12, """
         id<MTTcpConnectionInterface> injected = nil;
         // pluma: an edge of the Pluma server (task 109) is a WebSocket in TLS of its own
         // (MTWebSocketConnection below), never the interface of the context, and never
         // through a proxy of the user's: the edges are not offered then (MTContext,
         // MTDiscoverConnectionSignals), and should one come here, it fails.
         bool edge = _scheme.address.websocket;
         if (edge && (_socksIp != nil || _mtpIp != nil || _isWebProxy)) {
             [self closeAndNotifyWithError:true];
             return;
         }
         if (_makeTcpConnectionInterface && !edge) {
     """)),
    (EDGE_CONNECTION_M,
     "                    _socket = [[MTGcdAsyncSocketTcpConnectionInterface alloc] initWithDelegate:self delegateQueue:[[MTTcpConnection tcpQueue] nativeQueue]];\n",
     src(" " * 20, """
         if (!edge) {
             _socket = [[MTGcdAsyncSocketTcpConnectionInterface alloc] initWithDelegate:self delegateQueue:[[MTTcpConnection tcpQueue] nativeQueue]];
         } else if (@available(iOS 13.0, macOS 10.15, *)) {
             _socket = [[MTWebSocketConnection alloc] initWithDelegate:self delegateQueue:[[MTTcpConnection tcpQueue] nativeQueue]];
         } else {
             [self closeAndNotifyWithError:true];
             return;
         }
     """)),
    (EDGE_CONNECTION_M,
     '        MTLog(@"[MTTcpConnection#%" PRIxPTR " response timeout]", (intptr_t)self);\n    }\n    [self closeAndNotifyWithError:true];\n',
     '        MTLog(@"[MTTcpConnection#%" PRIxPTR " response timeout]", (intptr_t)self);\n    }\n'
     '    _responseTimedOut = true; // pluma: the edges count it (task 109)\n'
     '    [self closeAndNotifyWithError:true];\n'),
    (EDGE_TRANSPORT_M,
     '#import "MTTcpConnectionBehaviour.h"\n',
     '#import "MTTcpConnectionBehaviour.h"\n#import "MTEdgeRoute.h" // pluma: the edges (task 109)\n'),
    (EDGE_TRANSPORT_M,
     "        transportContext.connectionConnected = false;\n"
     "        transportContext.connectionIsValid = false;\n"
     "        transportContext.connection.delegate = nil;\n"
     "        transportContext.connection = nil;\n",
     "        // pluma: how the connection ended decides when the edges take over (task 109):\n"
     "        // the first silence of the direct path is no failure of its address.\n"
     "        bool reportFailure = [[MTEdgeRoute shared] transportClosedWithAddress:connection.scheme.address "
     "opened:transportContext.connectionConnected silent:connection.responseTimedOut error:error];\n"
     "        \n"
     "        transportContext.connectionConnected = false;\n"
     "        transportContext.connectionIsValid = false;\n"
     "        transportContext.connection.delegate = nil;\n"
     "        transportContext.connection = nil;\n"),
    (EDGE_TRANSPORT_M,
     "        if (error) {\n            if ([delegate respondsToSelector:@selector(transportConnectionFailed:scheme:)]) {\n",
     "        if (error && reportFailure) { // pluma: see above\n"
     "            if ([delegate respondsToSelector:@selector(transportConnectionFailed:scheme:)]) {\n"),
    (EDGE_TRANSPORT_M,
     "            transportContext.connectionIsValid = true;\n            if (!self.incomingDataIsUnauthenticated) {\n",
     "            // pluma: the first answer on an edge keeps the client there (task 109).\n"
     "            if (!transportContext.connectionIsValid) {\n"
     "                [[MTEdgeRoute shared] transportReceivedValidDataWithAddress:transportContext.connection.scheme.address];\n"
     "            }\n"
     "            transportContext.connectionIsValid = true;\n            if (!self.incomingDataIsUnauthenticated) {\n"),
    (EDGE_DISCOVER_M,
     '#import "MTInternalInterfaces.h"\n',
     '#import "MTInternalInterfaces.h"\n'
     '#import "MTEdgeRoute.h" // pluma: the edges (task 109)\n'
     '\n'
     '// pluma: the probe of an edge (task 109): 3 s after the direct addresses, and 10 s\n'
     '// for TLS, the WebSocket handshake and the answer.\n'
     'static const NSTimeInterval MTEdgeProbeDelay = 3.0;\n'
     'static const NSTimeInterval MTEdgeProbeTimeout = 10.0;\n'),
    (EDGE_DISCOVER_M,
     "    // `isProxy` keeps the existing preferForProxy filter contract and `proxySettings`\n",
     src(" " * 4, """
         // pluma: the edges of the Pluma server (task 109) are never tried through a proxy
         // of the user's.
         if (proxySettings != nil) {
             NSMutableArray *withoutEdges = [[NSMutableArray alloc] init];
             for (MTDatacenterAddress *address in addressList) {
                 if (!address.websocket) {
                     [withoutEdges addObject:address];
                 }
             }
             addressList = withoutEdges;
         }

         // `isProxy` keeps the existing preferForProxy filter contract and `proxySettings`
     """)),
    (EDGE_DISCOVER_M,
     "    for (MTDatacenterAddress *address in bestAddressList) {\n        NSMutableSet *ips = tcpIpsByPort[@(address.port)];\n",
     "    for (MTDatacenterAddress *address in bestAddressList) {\n"
     "        if (address.websocket) { // pluma: an edge has no other ports (task 109)\n"
     "            continue;\n"
     "        }\n"
     "        NSMutableSet *ips = tcpIpsByPort[@(address.port)];\n"),
    (EDGE_DISCOVER_M, "        if ([self isIpv6:address.ip])\n", EDGE_DISCOVER_PROBE + "        if ([self isIpv6:address.ip])\n"),
    (ACCOUNT, EDGE_ACCOUNT_ANCHOR, EDGE_ACCOUNT + EDGE_ACCOUNT_ANCHOR),
)

# What would reach an edge another way, or the direct path through one: the
# WebSocket connection only in MTTcpConnection, the route only where the
# edits ask it (those of the paths, task 113, among them), the marks of the
# edges only where the edits put them.
EDGE_GUARDS = (
    (EDGE_CONNECTION_M, "MTWebSocketConnection alloc]", 1),
    (EDGE_CONNECTION_M, "_scheme.address.websocket", 1),
    (EDGE_CONTEXT_M, "MTEdgeRoute shared]", 7),
    (EDGE_CONTEXT_M, ".websocket", 3),
    (EDGE_TRANSPORT_M, "MTEdgeRoute shared]", 4),
    (EDGE_DISCOVER_M, "MTEdgeRoute shared]", 2),
    (EDGE_DISCOVER_M, ".websocket", 3),
    (EDGE_ADDRESS_M, "_websocket", 5),
    (NETWORK, "plumaEdge", 3),
    (ACCOUNT, "updatePlumaEdge(", 1),
)



# --- paths chosen by probes ---------------------------------------------------
# Task 113 (ADR 0073 of the server repository, the brief's "Контракт пробы"):
# the server's gateway answers an unencrypted pluma.probe with as many bytes
# as asked, and a path from Russia to the server's address passes the first
# ~16 KB of a connection and then goes silent. So a path is taken when it has
# carried 64 KiB in time, not when it answered req_pq: the search for an
# address races the direct path and the edges that way (MTEdgeRoute,
# MTPathProbe), the remembered best path of this network first. The memory of
# paths is a file next to the accounts, keyed by the country of the server's
# pluma_probe and the fingerprint of the network (PlumaPaths.swift); the app
# writes it, extensions read it. Background measurements of 192 KiB move to a
# clearly better path (MTPathLogic: the score, the hysteresis). A gateway that
# closes the connection on pluma.probe turns it all off until the next app
# configuration: the order of task 109. A proxy of the user's turns the
# probes off, as it turns off the edges.
#
# All of it belongs to the edges: a build without PLUMA_EDGE_WS_URLS has one
# path, and none of this.

PATH_LOGIC_H = MT_SOURCES + "MTPathLogic.h"
PATH_LOGIC_M = MT_SOURCES + "MTPathLogic.m"
PATH_PROBE_H = MT_SOURCES + "MTPathProbe.h"
PATH_PROBE_M = MT_SOURCES + "MTPathProbe.m"
PATH_PROBE_SWIFT = "submodules/TelegramCore/Sources/Network/PlumaProbe.swift"
PATH_PATHS_SWIFT = "submodules/TelegramCore/Sources/Network/PlumaPaths.swift"

PATH_LOGIC_H_SOURCE = r'''#import <Foundation/Foundation.h>

// pluma: the rules of the choice of a path to the Pluma server (task 113, ADR 0073 of
// the server repository), without sockets, timers or files, so that they can be
// checked on their own. A path is the direct one (MTPathDirect: every address of the
// server that is not an edge) or an edge, by its wss:// URL.
//
// The probe (the brief's "Контракт пробы"): after res_pq the client sends the
// unencrypted pluma.probe#5c316d30 nonce:int128 down:int pad:bytes, and the gateway
// answers at once with ceil(down / 16384) messages
// pluma.probeData#6ab3780b nonce:int128 seq:int total:int server_ms:long pad:bytes,
// seq 0 to total - 1, 16384 bytes of pad each but the last; down is clamped to
// [16384, 524288] and the pads add up to it.

extern NSString * _Nonnull const MTPathDirect;

typedef NS_ENUM(int32_t, MTPathOutcome) {
    // Everything arrived.
    MTPathOutcomeOk = 0,
    // Not everything by the deadline, but the bytes never stopped.
    MTPathOutcomeSlow = 1,
    // The path gave bytes, then none for the stall time, before everything arrived.
    MTPathOutcomeFrozen = 2,
    // No connection, a close, nothing by the deadline, or a wrong answer.
    MTPathOutcomeFailed = 3,
    // A close right after a valid res_pq with not one byte of the answer: a gateway
    // without probes, or one that refused this one. The path is not judged.
    MTPathOutcomeUnsupported = 4
};

extern const uint32_t MTPathProbeConstructor;
extern const uint32_t MTPathProbeDataConstructor;
extern const int32_t MTPathProbeChunk;
extern const int32_t MTPathProbeMinDown;
extern const int32_t MTPathProbeMaxDown;
extern const int32_t MTPathProbeMaxUp;

int32_t MTPathProbeClampedDown(int32_t down);
int32_t MTPathProbeTotal(int32_t down);

// The unencrypted message pluma.probe: auth_key_id 0, messageId, the length, the object.
NSData * _Nonnull MTPathProbeMessage(const uint8_t * _Nonnull nonce, int32_t down, NSData * _Nonnull pad, int64_t messageId);

// Whether message is the unencrypted res_pq answering the nonce.
bool MTPathIsResPQ(NSData * _Nonnull message, const uint8_t * _Nonnull nonce);

// 1: message is a pluma.probeData of the nonce, with its seq, total and the length of
// its pad; 0: it is not a pluma.probeData; -1: a malformed one, or of another nonce.
int MTPathProbeDataParse(NSData * _Nonnull message, const uint8_t * _Nonnull nonce, int32_t * _Nonnull seq, int32_t * _Nonnull total, int32_t * _Nonnull padLength);

// The values of the server's pluma_probe (the brief's section 7), or the built-in ones;
// times in seconds.
@interface MTPathSettings : NSObject

@property (nonatomic, readonly) int32_t gateDown;
@property (nonatomic, readonly) int32_t rankDown;
@property (nonatomic, readonly) int32_t up;
@property (nonatomic, readonly) double stall;
@property (nonatomic, readonly) double deadline;
@property (nonatomic, readonly) double suspect;
@property (nonatomic, readonly) double reprobe;
@property (nonatomic, readonly) double rankMinInterval;
@property (nonatomic, readonly) double minDwell;
@property (nonatomic, readonly) double switchRatio;
@property (nonatomic, readonly) double switchRatioNow;
@property (nonatomic, readonly) double edgeProbeIfDirectMs;
@property (nonatomic, readonly) double badTtl;
@property (nonatomic, readonly) double failedTtl;
@property (nonatomic, readonly) double raceStagger;
@property (nonatomic, readonly) double confirm;
// The country of the client's address, two letters, or empty until the server says.
@property (nonatomic, strong, readonly) NSString * _Nonnull country;

+ (MTPathSettings * _Nonnull)builtIn;

// values: the numbers of pluma_probe by their JSON names, checked by the caller; a
// missing one is the built-in value.
- (instancetype _Nonnull)initWithValues:(NSDictionary<NSString *, NSNumber *> * _Nonnull)values country:(NSString * _Nonnull)country;

@end

// The course of one probe on one connection: req_pq_multi, res_pq, pluma.probe and the
// answer. Times are seconds on one clock; the caller feeds the events in order.
@interface MTPathProbeTracker : NSObject

@property (nonatomic, readonly) bool finished;
@property (nonatomic, readonly) MTPathOutcome outcome;
// From req_pq_multi to res_pq, in milliseconds; negative before res_pq.
@property (nonatomic, readonly) double rttMs;
// The speed of the answer, in bytes per second; 0 when unknown.
@property (nonatomic, readonly) double bytesPerSecond;
// The bytes of pad that arrived.
@property (nonatomic, readonly) int64_t receivedBytes;
// res_pq arrived and pluma.probe is still to be written.
@property (nonatomic, readonly) bool needsProbe;

// connectLimit: how long res_pq may take from the start.
- (instancetype _Nonnull)initWithNonce:(const uint8_t * _Nonnull)nonce down:(int32_t)down stall:(double)stall deadline:(double)deadline connectLimit:(double)connectLimit startedAt:(double)now;

- (void)requestSentAt:(double)now;
- (void)probeWrittenAt:(double)now;
// Any byte that arrived on the connection.
- (void)bytesAt:(double)now;
// A whole message of the transport; returns whether the probe is over.
- (bool)message:(NSData * _Nonnull)message at:(double)now;
- (void)closedAt:(double)now;
// The timers: returns whether the probe is over.
- (bool)checkAt:(double)now;

// rtt + 256 KiB at the measured speed, in milliseconds (the brief's section 4);
// infinity without a speed.
- (double)scoreMs;

@end

double MTPathScoreMs(double rttMs, double bytesPerSecond);

// The key of a network in the memory: a hash of the country and the platform's
// fingerprint of the network; neither is kept as it is.
NSString * _Nonnull MTPathNetworkKey(NSString * _Nonnull country, NSString * _Nonnull fingerprint);

// paths: the direct path and the edges in the order of the build or the server;
// edgesFirst: pluma_edge puts the edges first. The order of the start and of ties.
NSArray<NSString *> * _Nonnull MTPathOrder(NSArray<NSString *> * _Nonnull paths, bool edgesFirst);

// The groups of a race, each started after the one before it (race_stagger_ms, or at
// once when every path of it dropped out): the remembered best path alone, or without
// one, the first group of the order (the edges or the direct path); then the other
// paths; last, the paths excluded in this network.
NSArray<NSArray<NSString *> *> * _Nonnull MTPathRaceTiers(NSArray<NSString *> * _Nonnull paths, NSString * _Nullable best, bool edgesFirst, NSSet<NSString *> * _Nonnull excluded);

// The paths of a background measurement: the direct one and the current one always;
// the other edges only where the edges go first, or where the direct path did not pass
// or scored worse than edgeIfDirectMs.
NSArray<NSString *> * _Nonnull MTPathRankParticipants(NSArray<NSString *> * _Nonnull paths, NSString * _Nullable current, bool edgesFirst, bool directPassed, double directScoreMs, double edgeIfDirectMs);

// The path of the lowest score; scores within 30% of it are a tie, which the order
// decides.
NSString * _Nullable MTPathBestOf(NSDictionary<NSString *, NSNumber *> * _Nonnull scores, NSArray<NSString *> * _Nonnull order);

typedef NS_ENUM(int32_t, MTPathSwitch) {
    MTPathSwitchStay = 0,
    // A first win by switch_ratio: measure again after confirm_s.
    MTPathSwitchConfirm = 1,
    MTPathSwitchNow = 2,
    // A win, but the last switch was less than min_dwell_s ago.
    MTPathSwitchWaitDwell = 3,
    // A win, but a file is being transferred: up to two minutes.
    MTPathSwitchWaitTransfer = 4
};

extern const double MTPathTransferWait;

// The hysteresis of the brief's section 4 for one candidate against the current path.
// currentPassed: the current path passed the same measurement; previousWin: the
// candidate won by switch_ratio in the measurement just before.
MTPathSwitch MTPathDecideSwitch(double currentScoreMs, bool currentPassed, double candidateScoreMs, bool previousWin, double sinceSwitch, bool transferring, double transferWaited, MTPathSettings * _Nonnull settings);

// The memory of the paths by network (the brief's section 5): up to 16 networks, the
// least recently used goes first; an entry not written for 7 days is not fresh. The
// dictionary is what the file keeps.
@interface MTPathMemory : NSObject

- (instancetype _Nonnull)initWithDictionary:(NSDictionary * _Nullable)dictionary;
- (NSDictionary * _Nonnull)dictionary;

- (NSString * _Nullable)bestForKey:(NSString * _Nonnull)key now:(double)now;
- (void)setBest:(NSString * _Nonnull)path forKey:(NSString * _Nonnull)key now:(double)now;
- (double)lastSwitchForKey:(NSString * _Nonnull)key;
- (void)setSwitchedForKey:(NSString * _Nonnull)key now:(double)now;
- (double)lastRankForKey:(NSString * _Nonnull)key;
- (void)setRankedForKey:(NSString * _Nonnull)key now:(double)now;

// A result of a probe: frozen excludes the path from races for badTtl, failed for
// failedTtl, a pass of a measurement (rank) lifts both.
- (void)recordPath:(NSString * _Nonnull)path key:(NSString * _Nonnull)key outcome:(MTPathOutcome)outcome scoreMs:(double)scoreMs rank:(bool)rank now:(double)now badTtl:(double)badTtl failedTtl:(double)failedTtl;
- (bool)isExcludedPath:(NSString * _Nonnull)path key:(NSString * _Nonnull)key now:(double)now;
- (NSSet<NSString *> * _Nonnull)excludedForKey:(NSString * _Nonnull)key now:(double)now;
// The last score of the path in this network, NAN without one.
- (double)scoreOfPath:(NSString * _Nonnull)path key:(NSString * _Nonnull)key;
- (bool)passedPath:(NSString * _Nonnull)path key:(NSString * _Nonnull)key;
// The score twice as high where 2 of the last 4 probes of the path were not ok.
- (double)effectiveScore:(double)scoreMs path:(NSString * _Nonnull)path key:(NSString * _Nonnull)key;

@end
'''

PATH_LOGIC_M_SOURCE = r'''#import "MTPathLogic.h"

#import <CommonCrypto/CommonDigest.h>
#import <math.h>

NSString *const MTPathDirect = @"direct";

const uint32_t MTPathProbeConstructor = 0x5c316d30;
const uint32_t MTPathProbeDataConstructor = 0x6ab3780b;
const int32_t MTPathProbeChunk = 16384;
const int32_t MTPathProbeMinDown = 16384;
const int32_t MTPathProbeMaxDown = 524288;
const int32_t MTPathProbeMaxUp = 65536;

// res_pq#05162463 in an unencrypted message: auth_key_id, msg_id, length, then the
// constructor and the nonce at 24; with pq, server_nonce and the fingerprints it is
// at least 84 bytes long, as MtProtoKit's search for an address checks it.
static const NSUInteger MTPathResPQMinLength = 84;
// auth_key_id, msg_id, message_data_length.
static const NSUInteger MTPathHeaderLength = 20;
// pluma.probeData before its pad: constructor, nonce, seq, total, server_ms.
static const NSUInteger MTPathProbeDataFixed = 4 + 16 + 4 + 4 + 8;
// The answer of 256 KiB the score is the time of (the brief's section 4).
static const double MTPathScoreBytes = 256.0 * 1024.0;
// Scores within this ratio of the best are a tie.
static const double MTPathTieRatio = 1.3;
static const NSUInteger MTPathMaxNetworks = 16;
static const double MTPathFreshness = 7.0 * 24.0 * 60.0 * 60.0;
static const int MTPathHistoryLength = 4;
const double MTPathTransferWait = 120.0;

int32_t MTPathProbeClampedDown(int32_t down) {
    if (down < MTPathProbeMinDown) {
        return MTPathProbeMinDown;
    }
    if (down > MTPathProbeMaxDown) {
        return MTPathProbeMaxDown;
    }
    return down;
}

int32_t MTPathProbeTotal(int32_t down) {
    int32_t clamped = MTPathProbeClampedDown(down);
    return (clamped + MTPathProbeChunk - 1) / MTPathProbeChunk;
}

static void MTPathAppendInt32(NSMutableData *data, uint32_t value) {
    uint8_t bytes[4] = { (uint8_t)value, (uint8_t)(value >> 8), (uint8_t)(value >> 16), (uint8_t)(value >> 24) };
    [data appendBytes:bytes length:4];
}

static uint32_t MTPathReadInt32(const uint8_t *bytes) {
    return (uint32_t)bytes[0] | ((uint32_t)bytes[1] << 8) | ((uint32_t)bytes[2] << 16) | ((uint32_t)bytes[3] << 24);
}

// The size of a TL bytes value: its length prefix, the data and zeros to a multiple of 4.
static NSUInteger MTPathTLBytesSize(NSUInteger prefix, NSUInteger length) {
    return (prefix + length + 3) & ~(NSUInteger)3;
}

NSData *MTPathProbeMessage(const uint8_t *nonce, int32_t down, NSData *pad, int64_t messageId) {
    NSUInteger prefix = pad.length < 254 ? 1 : 4;
    NSUInteger bodyLength = 4 + 16 + 4 + MTPathTLBytesSize(prefix, pad.length);
    NSMutableData *data = [[NSMutableData alloc] initWithCapacity:MTPathHeaderLength + bodyLength];
    uint8_t zero[8] = { 0, 0, 0, 0, 0, 0, 0, 0 };
    [data appendBytes:zero length:8];
    MTPathAppendInt32(data, (uint32_t)((uint64_t)messageId & 0xffffffffu));
    MTPathAppendInt32(data, (uint32_t)((uint64_t)messageId >> 32));
    MTPathAppendInt32(data, (uint32_t)bodyLength);
    MTPathAppendInt32(data, MTPathProbeConstructor);
    [data appendBytes:nonce length:16];
    MTPathAppendInt32(data, (uint32_t)down);
    if (prefix == 1) {
        uint8_t length = (uint8_t)pad.length;
        [data appendBytes:&length length:1];
    } else {
        uint8_t length[4] = { 254, (uint8_t)pad.length, (uint8_t)(pad.length >> 8), (uint8_t)(pad.length >> 16) };
        [data appendBytes:length length:4];
    }
    [data appendData:pad];
    NSUInteger padding = MTPathTLBytesSize(prefix, pad.length) - prefix - pad.length;
    [data appendBytes:zero length:padding];
    return data;
}

bool MTPathIsResPQ(NSData *message, const uint8_t *nonce) {
    if (message.length < MTPathResPQMinLength) {
        return false;
    }
    const uint8_t *bytes = message.bytes;
    uint8_t zero[8] = { 0, 0, 0, 0, 0, 0, 0, 0 };
    uint8_t resPQ[4] = { 0x63, 0x24, 0x16, 0x05 };
    return memcmp(bytes, zero, 8) == 0 && memcmp(bytes + 20, resPQ, 4) == 0 && memcmp(bytes + 24, nonce, 16) == 0;
}

int MTPathProbeDataParse(NSData *message, const uint8_t *nonce, int32_t *seq, int32_t *total, int32_t *padLength) {
    if (message.length < MTPathHeaderLength + 4) {
        return 0;
    }
    const uint8_t *bytes = message.bytes;
    uint8_t zero[8] = { 0, 0, 0, 0, 0, 0, 0, 0 };
    if (memcmp(bytes, zero, 8) != 0 || MTPathReadInt32(bytes + MTPathHeaderLength) != MTPathProbeDataConstructor) {
        return 0;
    }
    // message_data_length is the object exactly; bytes after it are the transport's.
    NSUInteger length = MTPathReadInt32(bytes + 16);
    if (length > message.length - MTPathHeaderLength || length < MTPathProbeDataFixed + 4) {
        return -1;
    }
    const uint8_t *body = bytes + MTPathHeaderLength;
    if (memcmp(body + 4, nonce, 16) != 0) {
        return -1;
    }
    const uint8_t *pad = body + MTPathProbeDataFixed;
    NSUInteger prefix;
    NSUInteger padBytes;
    if (pad[0] < 254) {
        prefix = 1;
        padBytes = pad[0];
    } else if (pad[0] == 254) {
        prefix = 4;
        padBytes = (NSUInteger)pad[1] | ((NSUInteger)pad[2] << 8) | ((NSUInteger)pad[3] << 16);
    } else {
        return -1;
    }
    if (MTPathProbeDataFixed + MTPathTLBytesSize(prefix, padBytes) != length || padBytes > (NSUInteger)MTPathProbeChunk) {
        return -1;
    }
    *seq = (int32_t)MTPathReadInt32(body + 20);
    *total = (int32_t)MTPathReadInt32(body + 24);
    *padLength = (int32_t)padBytes;
    return 1;
}

@implementation MTPathSettings

+ (MTPathSettings *)builtIn {
    return [[MTPathSettings alloc] initWithValues:@{} country:@""];
}

static double MTPathValue(NSDictionary<NSString *, NSNumber *> *values, NSString *key, double builtIn) {
    NSNumber *value = values[key];
    return value != nil ? value.doubleValue : builtIn;
}

- (instancetype)initWithValues:(NSDictionary<NSString *, NSNumber *> *)values country:(NSString *)country {
    self = [super init];
    if (self != nil) {
        // The defaults of the brief's section 7, the same as the server's.
        _gateDown = (int32_t)MTPathValue(values, @"gate_down", 65536);
        _rankDown = (int32_t)MTPathValue(values, @"rank_down", 196608);
        _up = (int32_t)MTPathValue(values, @"up", 20480);
        _stall = MTPathValue(values, @"stall_ms", 1500) / 1000.0;
        _deadline = MTPathValue(values, @"deadline_ms", 6000) / 1000.0;
        _suspect = MTPathValue(values, @"suspect_ms", 4000) / 1000.0;
        _reprobe = MTPathValue(values, @"reprobe_s", 21600);
        _rankMinInterval = MTPathValue(values, @"rank_min_interval_s", 1800);
        _minDwell = MTPathValue(values, @"min_dwell_s", 600);
        _switchRatio = MTPathValue(values, @"switch_ratio", 0.7);
        _switchRatioNow = MTPathValue(values, @"switch_ratio_now", 0.25);
        _edgeProbeIfDirectMs = MTPathValue(values, @"edge_probe_if_direct_ms", 1500);
        _badTtl = MTPathValue(values, @"bad_ttl_s", 86400);
        _failedTtl = MTPathValue(values, @"failed_ttl_s", 300);
        _raceStagger = MTPathValue(values, @"race_stagger_ms", 800) / 1000.0;
        _confirm = MTPathValue(values, @"confirm_s", 60);
        _country = country;
    }
    return self;
}

@end

@implementation MTPathProbeTracker
{
    uint8_t _nonce[16];
    int32_t _down;
    int32_t _total;
    double _stall;
    double _deadline;
    double _connectLimit;
    double _startedAt;
    double _requestSentAt;
    double _resPQAt;
    double _probeWrittenAt;
    double _lastByteAt;
    double _firstDataAt;
    double _lastDataAt;
    int64_t _bytesAfterFirst;
    int32_t _nextSeq;
    bool _answerStarted;
}

- (instancetype)initWithNonce:(const uint8_t *)nonce down:(int32_t)down stall:(double)stall deadline:(double)deadline connectLimit:(double)connectLimit startedAt:(double)now {
    self = [super init];
    if (self != nil) {
        memcpy(_nonce, nonce, 16);
        _down = MTPathProbeClampedDown(down);
        _total = MTPathProbeTotal(down);
        _stall = stall;
        _deadline = deadline;
        _connectLimit = connectLimit;
        _startedAt = now;
        _requestSentAt = -1.0;
        _resPQAt = -1.0;
        _probeWrittenAt = -1.0;
        _lastByteAt = -1.0;
        _firstDataAt = -1.0;
        _lastDataAt = -1.0;
        _rttMs = -1.0;
        _outcome = MTPathOutcomeFailed;
    }
    return self;
}

- (void)finishWith:(MTPathOutcome)outcome at:(double)now {
    if (_finished) {
        return;
    }
    _finished = true;
    _outcome = outcome;
    _needsProbe = false;
    // The speed of what arrived: the bytes after the first message over the time to
    // the last one; with one message, its bytes over the time after the round trip.
    if (_bytesAfterFirst > 0 && _lastDataAt > _firstDataAt) {
        _bytesPerSecond = (double)_bytesAfterFirst / (_lastDataAt - _firstDataAt);
    } else if (_receivedBytes > 0 && _probeWrittenAt >= 0.0) {
        double elapsed = MAX(_lastDataAt - _probeWrittenAt - MAX(_rttMs, 0.0) / 1000.0, 0.001);
        _bytesPerSecond = (double)_receivedBytes / elapsed;
    }
}

- (void)requestSentAt:(double)now {
    if (_requestSentAt < 0.0) {
        _requestSentAt = now;
    }
}

- (void)probeWrittenAt:(double)now {
    if (_finished || !_needsProbe) {
        return;
    }
    _needsProbe = false;
    _probeWrittenAt = now;
}

- (void)bytesAt:(double)now {
    if (_finished) {
        return;
    }
    _lastByteAt = now;
    if (_probeWrittenAt >= 0.0) {
        _answerStarted = true;
    }
}

- (bool)message:(NSData *)message at:(double)now {
    if (_finished) {
        return true;
    }
    _lastByteAt = now;
    if (_resPQAt < 0.0) {
        if (!MTPathIsResPQ(message, _nonce)) {
            [self finishWith:MTPathOutcomeFailed at:now];
            return true;
        }
        _resPQAt = now;
        _rttMs = (now - (_requestSentAt >= 0.0 ? _requestSentAt : _startedAt)) * 1000.0;
        _needsProbe = true;
        return false;
    }
    if (_probeWrittenAt < 0.0) {
        // Nothing else comes before the probe is written.
        [self finishWith:MTPathOutcomeFailed at:now];
        return true;
    }
    _answerStarted = true;
    int32_t seq = 0;
    int32_t total = 0;
    int32_t padLength = 0;
    if (MTPathProbeDataParse(message, _nonce, &seq, &total, &padLength) != 1 || seq != _nextSeq || total != _total) {
        [self finishWith:MTPathOutcomeFailed at:now];
        return true;
    }
    bool last = seq == _total - 1;
    int32_t expected = last ? _down - MTPathProbeChunk * (_total - 1) : MTPathProbeChunk;
    if (padLength != expected) {
        [self finishWith:MTPathOutcomeFailed at:now];
        return true;
    }
    _nextSeq += 1;
    _receivedBytes += padLength;
    if (_firstDataAt < 0.0) {
        _firstDataAt = now;
    } else {
        _bytesAfterFirst += (int64_t)message.length;
    }
    _lastDataAt = now;
    if (last) {
        [self finishWith:MTPathOutcomeOk at:now];
        return true;
    }
    return false;
}

- (void)closedAt:(double)now {
    if (_finished) {
        return;
    }
    // A close after a valid res_pq with not one byte of the answer: no probe there.
    if (_resPQAt >= 0.0 && !_answerStarted) {
        [self finishWith:MTPathOutcomeUnsupported at:now];
    } else {
        [self finishWith:MTPathOutcomeFailed at:now];
    }
}

- (bool)checkAt:(double)now {
    if (_finished) {
        return true;
    }
    if (_resPQAt < 0.0) {
        if (now - _startedAt >= _connectLimit) {
            [self finishWith:MTPathOutcomeFailed at:now];
        }
        return _finished;
    }
    if (_probeWrittenAt < 0.0) {
        return false;
    }
    // The stall counts from the later of the last byte and the write of the probe plus
    // the round trip: a path that freezes on the upload answers not one byte.
    double since = MAX(_lastByteAt, _probeWrittenAt + MAX(_rttMs, 0.0) / 1000.0);
    if (now - since >= _stall) {
        [self finishWith:MTPathOutcomeFrozen at:now];
    } else if (now - _probeWrittenAt >= _deadline) {
        [self finishWith:MTPathOutcomeSlow at:now];
    }
    return _finished;
}

- (double)scoreMs {
    return MTPathScoreMs(_rttMs, _bytesPerSecond);
}

@end

double MTPathScoreMs(double rttMs, double bytesPerSecond) {
    if (rttMs < 0.0 || bytesPerSecond <= 0.0) {
        return INFINITY;
    }
    return rttMs + MTPathScoreBytes / bytesPerSecond * 1000.0;
}

NSString *MTPathNetworkKey(NSString *country, NSString *fingerprint) {
    NSData *data = [[NSString stringWithFormat:@"%@\n%@", country, fingerprint] dataUsingEncoding:NSUTF8StringEncoding];
    uint8_t digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(data.bytes, (CC_LONG)data.length, digest);
    NSMutableString *key = [[NSMutableString alloc] initWithCapacity:32];
    for (int i = 0; i < 16; i++) {
        [key appendFormat:@"%02x", digest[i]];
    }
    return key;
}

NSArray<NSString *> *MTPathOrder(NSArray<NSString *> *paths, bool edgesFirst) {
    NSMutableArray<NSString *> *direct = [[NSMutableArray alloc] init];
    NSMutableArray<NSString *> *edges = [[NSMutableArray alloc] init];
    for (NSString *path in paths) {
        if ([direct containsObject:path] || [edges containsObject:path]) {
            continue;
        }
        if ([path isEqualToString:MTPathDirect]) {
            [direct addObject:path];
        } else {
            [edges addObject:path];
        }
    }
    NSMutableArray<NSString *> *order = [[NSMutableArray alloc] init];
    [order addObjectsFromArray:edgesFirst ? edges : direct];
    [order addObjectsFromArray:edgesFirst ? direct : edges];
    return order;
}

NSArray<NSArray<NSString *> *> *MTPathRaceTiers(NSArray<NSString *> *paths, NSString *best, bool edgesFirst, NSSet<NSString *> *excluded) {
    NSArray<NSString *> *order = MTPathOrder(paths, edgesFirst);
    if (best != nil && (![order containsObject:best] || [excluded containsObject:best])) {
        best = nil;
    }
    NSMutableArray<NSString *> *first = [[NSMutableArray alloc] init];
    NSMutableArray<NSString *> *rest = [[NSMutableArray alloc] init];
    NSMutableArray<NSString *> *last = [[NSMutableArray alloc] init];
    for (NSString *path in order) {
        if ([excluded containsObject:path]) {
            [last addObject:path];
        } else if (best != nil ? [path isEqualToString:best] : [path isEqualToString:MTPathDirect] != edgesFirst) {
            [first addObject:path];
        } else {
            [rest addObject:path];
        }
    }
    NSMutableArray<NSArray<NSString *> *> *tiers = [[NSMutableArray alloc] init];
    for (NSArray<NSString *> *tier in @[first, rest, last]) {
        if (tier.count != 0) {
            [tiers addObject:tier];
        }
    }
    return tiers;
}

NSArray<NSString *> *MTPathRankParticipants(NSArray<NSString *> *paths, NSString *current, bool edgesFirst, bool directPassed, double directScoreMs, double edgeIfDirectMs) {
    bool allEdges = edgesFirst || !directPassed || !(directScoreMs <= edgeIfDirectMs);
    NSMutableArray<NSString *> *participants = [[NSMutableArray alloc] init];
    for (NSString *path in MTPathOrder(paths, false)) {
        if ([path isEqualToString:MTPathDirect] || (current != nil && [path isEqualToString:current]) || allEdges) {
            [participants addObject:path];
        }
    }
    return participants;
}

NSString *MTPathBestOf(NSDictionary<NSString *, NSNumber *> *scores, NSArray<NSString *> *order) {
    double best = INFINITY;
    for (NSString *path in scores) {
        best = MIN(best, scores[path].doubleValue);
    }
    if (isinf(best)) {
        return nil;
    }
    for (NSString *path in order) {
        NSNumber *score = scores[path];
        if (score != nil && score.doubleValue <= best * MTPathTieRatio) {
            return path;
        }
    }
    for (NSString *path in scores) {
        if (scores[path].doubleValue == best) {
            return path;
        }
    }
    return nil;
}

MTPathSwitch MTPathDecideSwitch(double currentScoreMs, bool currentPassed, double candidateScoreMs, bool previousWin, double sinceSwitch, bool transferring, double transferWaited, MTPathSettings *settings) {
    if (isinf(candidateScoreMs) || isnan(candidateScoreMs)) {
        return MTPathSwitchStay;
    }
    // The current path failed the measurement the candidate passed: at once.
    if (!currentPassed || isinf(currentScoreMs) || isnan(currentScoreMs) || currentScoreMs <= 0.0) {
        return MTPathSwitchNow;
    }
    double ratio = candidateScoreMs / currentScoreMs;
    if (ratio > settings.switchRatio) {
        return MTPathSwitchStay;
    }
    if (ratio > settings.switchRatioNow && !previousWin) {
        return MTPathSwitchConfirm;
    }
    if (sinceSwitch < settings.minDwell) {
        return MTPathSwitchWaitDwell;
    }
    if (transferring && transferWaited < MTPathTransferWait) {
        return MTPathSwitchWaitTransfer;
    }
    return MTPathSwitchNow;
}

@implementation MTPathMemory
{
    NSMutableDictionary<NSString *, NSMutableDictionary *> *_networks;
}

static double MTPathNumber(id value) {
    return [value isKindOfClass:[NSNumber class]] ? [(NSNumber *)value doubleValue] : 0.0;
}

- (instancetype)initWithDictionary:(NSDictionary *)dictionary {
    self = [super init];
    if (self != nil) {
        _networks = [[NSMutableDictionary alloc] init];
        // What a file holds is checked shape by shape; anything else is dropped.
        NSDictionary *networks = [dictionary isKindOfClass:[NSDictionary class]] ? dictionary[@"networks"] : nil;
        if ([networks isKindOfClass:[NSDictionary class]]) {
            for (id key in networks) {
                NSDictionary *network = networks[key];
                if (![key isKindOfClass:[NSString class]] || ![network isKindOfClass:[NSDictionary class]]) {
                    continue;
                }
                NSMutableDictionary *entry = [[NSMutableDictionary alloc] init];
                entry[@"t"] = @(MTPathNumber(network[@"t"]));
                entry[@"switched"] = @(MTPathNumber(network[@"switched"]));
                entry[@"ranked"] = @(MTPathNumber(network[@"ranked"]));
                if ([network[@"best"] isKindOfClass:[NSString class]]) {
                    entry[@"best"] = network[@"best"];
                }
                NSMutableDictionary *paths = [[NSMutableDictionary alloc] init];
                NSDictionary *storedPaths = network[@"paths"];
                if ([storedPaths isKindOfClass:[NSDictionary class]]) {
                    for (id path in storedPaths) {
                        NSDictionary *stats = storedPaths[path];
                        if (![path isKindOfClass:[NSString class]] || ![stats isKindOfClass:[NSDictionary class]]) {
                            continue;
                        }
                        NSMutableDictionary *copy = [[NSMutableDictionary alloc] init];
                        for (NSString *field in @[@"score", @"outcome", @"at", @"history", @"count", @"bad", @"failed"]) {
                            copy[field] = @(MTPathNumber(stats[field]));
                        }
                        paths[path] = copy;
                    }
                }
                entry[@"paths"] = paths;
                _networks[key] = entry;
            }
        }
    }
    return self;
}

- (NSDictionary *)dictionary {
    return @{@"v": @1, @"networks": _networks};
}

- (NSMutableDictionary *)entryForKey:(NSString *)key create:(bool)create now:(double)now {
    NSMutableDictionary *entry = _networks[key];
    if (entry == nil && create) {
        entry = [@{@"t": @(now), @"switched": @0, @"ranked": @0, @"paths": [[NSMutableDictionary alloc] init]} mutableCopy];
        _networks[key] = entry;
        while (_networks.count > MTPathMaxNetworks) {
            NSString *oldest = nil;
            for (NSString *other in _networks) {
                if (oldest == nil || MTPathNumber(_networks[other][@"t"]) < MTPathNumber(_networks[oldest][@"t"])) {
                    oldest = other;
                }
            }
            [_networks removeObjectForKey:oldest];
        }
    }
    if (entry != nil && create) {
        entry[@"t"] = @(now);
    }
    return entry;
}

- (NSMutableDictionary *)statsOfPath:(NSString *)path key:(NSString *)key create:(bool)create now:(double)now {
    NSMutableDictionary *entry = [self entryForKey:key create:create now:now];
    NSMutableDictionary *paths = entry[@"paths"];
    NSMutableDictionary *stats = paths[path];
    if (stats == nil && create) {
        stats = [@{@"score": @0, @"outcome": @(MTPathOutcomeFailed), @"at": @0, @"history": @0, @"count": @0, @"bad": @0, @"failed": @0} mutableCopy];
        paths[path] = stats;
    }
    return stats;
}

- (NSString *)bestForKey:(NSString *)key now:(double)now {
    NSMutableDictionary *entry = _networks[key];
    if (entry == nil || now - MTPathNumber(entry[@"t"]) > MTPathFreshness) {
        return nil;
    }
    return entry[@"best"];
}

- (void)setBest:(NSString *)path forKey:(NSString *)key now:(double)now {
    [self entryForKey:key create:true now:now][@"best"] = path;
}

- (double)lastSwitchForKey:(NSString *)key {
    return MTPathNumber(_networks[key][@"switched"]);
}

- (void)setSwitchedForKey:(NSString *)key now:(double)now {
    [self entryForKey:key create:true now:now][@"switched"] = @(now);
}

- (double)lastRankForKey:(NSString *)key {
    return MTPathNumber(_networks[key][@"ranked"]);
}

- (void)setRankedForKey:(NSString *)key now:(double)now {
    [self entryForKey:key create:true now:now][@"ranked"] = @(now);
}

- (void)recordPath:(NSString *)path key:(NSString *)key outcome:(MTPathOutcome)outcome scoreMs:(double)scoreMs rank:(bool)rank now:(double)now badTtl:(double)badTtl failedTtl:(double)failedTtl {
    if (outcome == MTPathOutcomeUnsupported) {
        return;
    }
    NSMutableDictionary *stats = [self statsOfPath:path key:key create:true now:now];
    bool passed = outcome == MTPathOutcomeOk || outcome == MTPathOutcomeSlow;
    stats[@"outcome"] = @(outcome);
    stats[@"score"] = @(passed && !isinf(scoreMs) ? scoreMs : 0.0);
    stats[@"at"] = @(now);
    // The last four outcomes, a bit each, 1 for one that was not ok.
    int history = (((int)MTPathNumber(stats[@"history"]) << 1) | (outcome == MTPathOutcomeOk ? 0 : 1)) & ((1 << MTPathHistoryLength) - 1);
    stats[@"history"] = @(history);
    stats[@"count"] = @(MIN((int)MTPathNumber(stats[@"count"]) + 1, MTPathHistoryLength));
    if (outcome == MTPathOutcomeFrozen) {
        stats[@"bad"] = @(now + badTtl);
    } else if (outcome == MTPathOutcomeFailed) {
        stats[@"failed"] = @(now + failedTtl);
    } else if (rank) {
        stats[@"bad"] = @0;
        stats[@"failed"] = @0;
    } else {
        stats[@"failed"] = @0;
    }
}

- (bool)isExcludedPath:(NSString *)path key:(NSString *)key now:(double)now {
    NSDictionary *stats = _networks[key][@"paths"][path];
    return stats != nil && (MTPathNumber(stats[@"bad"]) > now || MTPathNumber(stats[@"failed"]) > now);
}

- (NSSet<NSString *> *)excludedForKey:(NSString *)key now:(double)now {
    NSMutableSet<NSString *> *excluded = [[NSMutableSet alloc] init];
    NSDictionary *paths = _networks[key][@"paths"];
    for (NSString *path in paths) {
        if ([self isExcludedPath:path key:key now:now]) {
            [excluded addObject:path];
        }
    }
    return excluded;
}

- (double)scoreOfPath:(NSString *)path key:(NSString *)key {
    NSDictionary *stats = _networks[key][@"paths"][path];
    double score = MTPathNumber(stats[@"score"]);
    return stats != nil && score > 0.0 ? score : NAN;
}

- (bool)passedPath:(NSString *)path key:(NSString *)key {
    NSDictionary *stats = _networks[key][@"paths"][path];
    if (stats == nil) {
        return false;
    }
    int outcome = (int)MTPathNumber(stats[@"outcome"]);
    return outcome == MTPathOutcomeOk || outcome == MTPathOutcomeSlow;
}

- (double)effectiveScore:(double)scoreMs path:(NSString *)path key:(NSString *)key {
    NSDictionary *stats = _networks[key][@"paths"][path];
    int history = (int)MTPathNumber(stats[@"history"]);
    int count = (int)MTPathNumber(stats[@"count"]);
    int notOk = 0;
    for (int i = 0; i < MIN(count, MTPathHistoryLength); i++) {
        notOk += (history >> i) & 1;
    }
    return notOk >= 2 ? scoreMs * 2.0 : scoreMs;
}

@end
'''

PATH_PROBE_H_SOURCE = r'''#import <Foundation/Foundation.h>

#import "MTPathLogic.h"

@class MTContext;
@class MTDatacenterAddress;
@class MTSignal;

// pluma: one probe of a path to the Pluma server (task 113, MTPathLogic.h): a
// connection of its own to the address, as MtProtoKit's search for an address makes
// one (obfuscated TCP, or a WebSocket to an edge), req_pq_multi, res_pq, then
// pluma.probe and its answer. The connection closes after it.
@interface MTPathProbeResult : NSObject

@property (nonatomic, strong, readonly) MTDatacenterAddress * _Nonnull address;
@property (nonatomic, readonly) MTPathOutcome outcome;
@property (nonatomic, readonly) double rttMs;
@property (nonatomic, readonly) double bytesPerSecond;
@property (nonatomic, readonly) int64_t receivedBytes;
@property (nonatomic, readonly) double scoreMs;
// Everything arrived.
@property (nonatomic, readonly) bool passed;
// Everything arrived, or the bytes never stopped: the path works.
@property (nonatomic, readonly) bool works;

- (instancetype _Nonnull)initWithAddress:(MTDatacenterAddress * _Nonnull)address outcome:(MTPathOutcome)outcome rttMs:(double)rttMs bytesPerSecond:(double)bytesPerSecond receivedBytes:(int64_t)receivedBytes;

@end

@interface MTPathProbe : NSObject

// Puts one MTPathProbeResult and completes; never fails. down: the bytes asked for,
// up: the bytes of pad sent; stall and deadline in seconds.
+ (MTSignal * _Nonnull)probeWithContext:(MTContext * _Nonnull)context datacenterId:(NSInteger)datacenterId address:(MTDatacenterAddress * _Nonnull)address down:(int32_t)down up:(int32_t)up stall:(double)stall deadline:(double)deadline;

@end
'''

PATH_PROBE_M_SOURCE = r'''#import "MTPathProbe.h"

#import <MtProtoKit/MTDatacenterAddress.h>
#import <MtProtoKit/MTDisposable.h>
#import <MtProtoKit/MTLogging.h>
#import <MtProtoKit/MTQueue.h>
#import <MtProtoKit/MTSignal.h>
#import <MtProtoKit/MTTcpTransport.h>
#import <MtProtoKit/MTTimer.h>
#import <MtProtoKit/MTTransportScheme.h>
#import "MTDiscoverConnectionSignals.h"
#import "MTTcpConnection.h"

// How long res_pq may take: the time MtProtoKit's search for an address gives an
// address, and an edge (TLS, the WebSocket handshake) as the edges have it (task 109).
static const double MTPathConnectLimit = 5.0;
static const double MTPathEdgeConnectLimit = 10.0;
// How often the stall and the deadline are checked.
static const NSTimeInterval MTPathCheckInterval = 0.1;

@implementation MTPathProbeResult

- (instancetype)initWithAddress:(MTDatacenterAddress *)address outcome:(MTPathOutcome)outcome rttMs:(double)rttMs bytesPerSecond:(double)bytesPerSecond receivedBytes:(int64_t)receivedBytes {
    self = [super init];
    if (self != nil) {
        _address = address;
        _outcome = outcome;
        _rttMs = rttMs;
        _bytesPerSecond = bytesPerSecond;
        _receivedBytes = receivedBytes;
        _scoreMs = MTPathScoreMs(rttMs, bytesPerSecond);
        _passed = outcome == MTPathOutcomeOk;
        _works = outcome == MTPathOutcomeOk || (outcome == MTPathOutcomeSlow && receivedBytes > 0);
    }
    return self;
}

@end

// The probe on its connection; everything happens on the queue of MTTcpConnection.
@interface MTPathProbeRun : NSObject <MTTcpConnectionDelegate>

@end

@implementation MTPathProbeRun
{
    MTContext *_context;
    NSInteger _datacenterId;
    MTDatacenterAddress *_address;
    int32_t _down;
    int32_t _up;
    MTSubscriber *_subscriber;
    MTPathProbeTracker *_tracker;
    MTTcpConnection *_connection;
    MTTimer *_timer;
    MTPayloadData _payload;
    bool _done;
}

- (instancetype)initWithContext:(MTContext *)context datacenterId:(NSInteger)datacenterId address:(MTDatacenterAddress *)address down:(int32_t)down up:(int32_t)up stall:(double)stall deadline:(double)deadline subscriber:(MTSubscriber *)subscriber {
    self = [super init];
    if (self != nil) {
        _context = context;
        _datacenterId = datacenterId;
        _address = address;
        _down = MTPathProbeClampedDown(down);
        _up = MAX(0, MIN(up, MTPathProbeMaxUp));
        _subscriber = subscriber;
        NSData *request = [MTDiscoverConnectionSignals payloadData:&_payload context:context address:address];
        _tracker = [[MTPathProbeTracker alloc] initWithNonce:_payload.nonce down:_down stall:stall deadline:deadline connectLimit:address.websocket ? MTPathEdgeConnectLimit : MTPathConnectLimit startedAt:CFAbsoluteTimeGetCurrent()];
        _connection = [[MTTcpConnection alloc] initWithContext:context datacenterId:datacenterId scheme:[[MTTransportScheme alloc] initWithTransportClass:[MTTcpTransport class] address:address media:false] interface:nil usageCalculationInfo:nil getLogPrefix:nil];
        __weak MTPathProbeRun *weakSelf = self;
        _connection.connectionOpened = ^{
            __strong MTPathProbeRun *strongSelf = weakSelf;
            if (strongSelf != nil && !strongSelf->_done) {
                [strongSelf->_tracker requestSentAt:CFAbsoluteTimeGetCurrent()];
                [strongSelf->_connection sendDatas:@[request] completion:nil requestQuickAck:false expectDataInResponse:true];
            }
        };
        _connection.connectionReceivedData = ^(NSData *data) {
            __strong MTPathProbeRun *strongSelf = weakSelf;
            [strongSelf received:data];
        };
        _connection.connectionClosed = ^{
            __strong MTPathProbeRun *strongSelf = weakSelf;
            [strongSelf closed];
        };
    }
    return self;
}

- (NSString *)pathDescription {
    if (_address.websocket) {
        NSString *host = [NSURL URLWithString:_address.ip].host;
        return [NSString stringWithFormat:@"edge %@", host != nil ? host : @"?"];
    }
    return [NSString stringWithFormat:@"%@:%d", _address.ip, (int)_address.port];
}

- (void)start {
    _connection.delegate = self;
    __weak MTPathProbeRun *weakSelf = self;
    _timer = [[MTTimer alloc] initWithTimeout:MTPathCheckInterval repeat:true completion:^{
        __strong MTPathProbeRun *strongSelf = weakSelf;
        [strongSelf check];
    } queue:[MTTcpConnection tcpQueue].nativeQueue];
    [_timer start];
    if (MTLogEnabled()) {
        MTLog(@"[MTPathProbe %@: %d bytes]", [self pathDescription], (int)_down);
    }
    [_connection start];
}

- (void)received:(NSData *)data {
    if (_done) {
        return;
    }
    if ([_tracker message:data at:CFAbsoluteTimeGetCurrent()]) {
        [self finish];
        return;
    }
    if (_tracker.needsProbe) {
        // pluma.probe right after res_pq, on the same connection; the pad is random, so
        // that nothing on the way can shrink it.
        NSMutableData *pad = [[NSMutableData alloc] initWithLength:(NSUInteger)_up];
        if (_up > 0) {
            arc4random_buf(pad.mutableBytes, (size_t)_up);
        }
        int64_t messageId = ((int64_t)([[NSDate date] timeIntervalSince1970] * 4294967296.0)) & ~(int64_t)3;
        NSData *message = MTPathProbeMessage(_payload.nonce, _down, pad, messageId);
        __weak MTPathProbeRun *weakSelf = self;
        [_connection sendDatas:@[message] completion:^(bool success) {
            __strong MTPathProbeRun *strongSelf = weakSelf;
            if (strongSelf != nil && success) {
                [strongSelf->_tracker probeWrittenAt:CFAbsoluteTimeGetCurrent()];
            }
        } requestQuickAck:false expectDataInResponse:true];
    }
}

- (void)closed {
    if (_done) {
        return;
    }
    [_tracker closedAt:CFAbsoluteTimeGetCurrent()];
    [self finish];
}

- (void)check {
    if (!_done && [_tracker checkAt:CFAbsoluteTimeGetCurrent()]) {
        [self finish];
    }
}

- (void)tcpConnectionDownloadActivityUpdated:(MTTcpConnection *)__unused connection {
    if (!_done) {
        [_tracker bytesAt:CFAbsoluteTimeGetCurrent()];
    }
}

- (void)stopConnection {
    _done = true;
    [_timer invalidate];
    _timer = nil;
    MTTcpConnection *connection = _connection;
    _connection = nil;
    connection.connectionOpened = nil;
    connection.connectionReceivedData = nil;
    connection.connectionClosed = nil;
    connection.delegate = nil;
    [connection stop];
}

- (void)finish {
    if (_done) {
        return;
    }
    [self stopConnection];
    MTPathProbeResult *result = [[MTPathProbeResult alloc] initWithAddress:_address outcome:_tracker.outcome rttMs:_tracker.rttMs bytesPerSecond:_tracker.bytesPerSecond receivedBytes:_tracker.receivedBytes];
    if (MTLogEnabled()) {
        MTLog(@"[MTPathProbe %@: outcome %d, rtt %d ms, %d KiB/s, %d bytes]", [self pathDescription], (int)result.outcome, (int)result.rttMs, (int)(result.bytesPerSecond / 1024.0), (int)result.receivedBytes);
    }
    MTSubscriber *subscriber = _subscriber;
    _subscriber = nil;
    [subscriber putNext:result];
    [subscriber putCompletion];
}

- (void)cancel {
    if (!_done) {
        _subscriber = nil;
        [self stopConnection];
    }
}

@end

@implementation MTPathProbe

+ (MTSignal *)probeWithContext:(MTContext *)context datacenterId:(NSInteger)datacenterId address:(MTDatacenterAddress *)address down:(int32_t)down up:(int32_t)up stall:(double)stall deadline:(double)deadline {
    return [[[MTSignal alloc] initWithGenerator:^id<MTDisposable>(MTSubscriber *subscriber) {
        MTPathProbeRun *run = [[MTPathProbeRun alloc] initWithContext:context datacenterId:datacenterId address:address down:down up:up stall:stall deadline:deadline subscriber:subscriber];
        [run start];
        return [[MTBlockDisposable alloc] initWithBlock:^{
            [[MTTcpConnection tcpQueue] dispatchOnQueue:^{
                [run cancel];
            }];
        }];
    }] startOn:[MTTcpConnection tcpQueue]];
}

@end
'''

PATH_PROBE_SWIFT_SOURCE = r'''import Foundation

// pluma: the settings of the probes of the paths to the server (task 113, ADR 0073 of
// the server repository, the brief's section 7): the key pluma_probe of the server's
// app configuration,
// {"v":1,"country":"RU","gate_down":65536,"rank_down":196608,"up":20480,…},
// with the country of the client's address, which keys the memory of paths. Every
// number must be within the range the server keeps it in; a number that is not, a
// version other than 1 or a country that is not two capital letters, and the whole
// value is the built-in one. A missing number is its built-in value.
struct PlumaProbeConfiguration: Equatable {
    struct Field {
        let key: String
        let builtIn: Double
        let min: Double
        let max: Double
        let ratio: Bool
    }

    // The defaults and the ranges of the server (bff, appconfig/probe.go).
    static let fields: [Field] = [
        Field(key: "gate_down", builtIn: 65536, min: 16384, max: 524288, ratio: false),
        Field(key: "rank_down", builtIn: 196608, min: 16384, max: 524288, ratio: false),
        Field(key: "up", builtIn: 20480, min: 0, max: 65536, ratio: false),
        Field(key: "stall_ms", builtIn: 1500, min: 300, max: 10000, ratio: false),
        Field(key: "deadline_ms", builtIn: 6000, min: 1000, max: 30000, ratio: false),
        Field(key: "suspect_ms", builtIn: 4000, min: 1000, max: 30000, ratio: false),
        Field(key: "reprobe_s", builtIn: 21600, min: 600, max: 604800, ratio: false),
        Field(key: "rank_min_interval_s", builtIn: 1800, min: 60, max: 86400, ratio: false),
        Field(key: "min_dwell_s", builtIn: 600, min: 0, max: 86400, ratio: false),
        Field(key: "switch_ratio", builtIn: 0.7, min: 0.05, max: 0.95, ratio: true),
        Field(key: "switch_ratio_now", builtIn: 0.25, min: 0.05, max: 0.95, ratio: true),
        Field(key: "edge_probe_if_direct_ms", builtIn: 1500, min: 100, max: 60000, ratio: false),
        Field(key: "bad_ttl_s", builtIn: 86400, min: 60, max: 604800, ratio: false),
        Field(key: "failed_ttl_s", builtIn: 300, min: 10, max: 86400, ratio: false),
        Field(key: "race_stagger_ms", builtIn: 800, min: 0, max: 10000, ratio: false),
        Field(key: "confirm_s", builtIn: 60, min: 10, max: 3600, ratio: false)
    ]

    static let builtIn = PlumaProbeConfiguration(country: "", values: Dictionary(uniqueKeysWithValues: PlumaProbeConfiguration.fields.map { ($0.key, $0.builtIn) }))

    let country: String
    let values: [String: Double]

    init(country: String, values: [String: Double]) {
        self.country = country
        self.values = values
    }

    init?(value: [String: Any]) {
        guard let version = value["v"] as? Double, version == 1.0 else {
            return nil
        }
        guard let country = value["country"] as? String, plumaProbeCountryIsValid(country) else {
            return nil
        }
        var values: [String: Double] = [:]
        for field in PlumaProbeConfiguration.fields {
            guard let raw = value[field.key] else {
                values[field.key] = field.builtIn
                continue
            }
            guard let number = raw as? Double, number.isFinite, number >= field.min, number <= field.max else {
                return nil
            }
            if !field.ratio && number.rounded() != number {
                return nil
            }
            values[field.key] = number
        }
        guard let stall = values["stall_ms"], let deadline = values["deadline_ms"], deadline > stall else {
            return nil
        }
        guard let ratio = values["switch_ratio"], let ratioNow = values["switch_ratio_now"], ratioNow < ratio else {
            return nil
        }
        self.country = country
        self.values = values
    }
}

// Two capital letters (ISO 3166-1 alpha-2), or nothing while the server does not know.
func plumaProbeCountryIsValid(_ country: String) -> Bool {
    if country.isEmpty {
        return true
    }
    return country.unicodeScalars.count == 2 && country.unicodeScalars.allSatisfy { $0.value >= 65 && $0.value <= 90 }
}

// The fingerprint of a network: the kind and the name of the interface in use and the
// addresses of its gateways, in one order. It never leaves the device and is kept only
// as a hash with the country (MTPathNetworkKey).
func plumaNetworkFingerprint(kind: String, interface: String, gateways: [String]) -> String {
    return "\(kind)|\(interface)|\(gateways.sorted().joined(separator: ","))"
}
'''

PATH_PATHS_SWIFT_SOURCE = r'''import Foundation
import Network
import MtProtoKit
import SwiftSignalKit
#if os(iOS)
import UIKit
#endif

// pluma: the choice of a path to the server by probes (task 113, ADR 0073 of the server
// repository; MTEdgeRoute in MtProtoKit): the settings of the server's pluma_probe, the
// fingerprint of the network in use, whether the app is on the screen.
extension PlumaProbeConfiguration {
    static func with(appConfiguration: AppConfiguration) -> PlumaProbeConfiguration {
        if let data = appConfiguration.data, let value = data["pluma_probe"] as? [String: Any], let configuration = PlumaProbeConfiguration(value: value) {
            return configuration
        }
        return .builtIn
    }

    func apply() {
        MTContext.setPathProbeValues(self.values.mapValues { NSNumber(value: $0) }, country: self.country)
    }
}

// Its state lives on its own queue.
final class PlumaPaths: @unchecked Sendable {
    static let shared = PlumaPaths()

    // A fresh app configuration (and with it the country) at most this often on changes
    // of network.
    private static let configurationInterval: Double = 2.0 * 60.0

    private let queue = DispatchQueue(label: "org.telegram.PlumaPaths")
    // An NWPathMonitor (macOS 10.14 and later; the macOS app runs from 10.13).
    private var monitor: AnyObject?
    private var observers: [NSObjectProtocol] = []
    private var fingerprint: String?
    private var lastChange: Double = 0.0
    private let changes = ValuePipe<Void>()

    // Each change of the network after the first, at most every two minutes.
    var networkChanges: Signal<Void, NoError> {
        return self.changes.signal()
    }

    // The monitor of the network and the state of the app, once for the process.
    func start() {
        self.queue.async { [weak self] in
            guard let self = self, self.monitor == nil else {
                return
            }
            if #available(iOS 12.0, macOS 10.14, *) {
                let monitor = NWPathMonitor()
                monitor.pathUpdateHandler = { [weak self] path in
                    self?.update(path: path)
                }
                monitor.start(queue: self.queue)
                self.monitor = monitor
            } else {
                // No NWPathMonitor before macOS 10.14: the paths are remembered as of one network.
                let fingerprint = plumaNetworkFingerprint(kind: "other", interface: "", gateways: [])
                MTContext.setPathNetworkFingerprint(fingerprint, constrained: false)
                self.fingerprint = fingerprint
                self.monitor = NSNull()
            }
            #if os(iOS)
            let center = NotificationCenter.default
            self.observers.append(center.addObserver(forName: UIApplication.didBecomeActiveNotification, object: nil, queue: nil, using: { _ in
                MTContext.setPathsForeground(true)
            }))
            self.observers.append(center.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: nil, using: { _ in
                MTContext.setPathsForeground(false)
            }))
            #else
            MTContext.setPathsForeground(true)
            #endif
        }
    }

    @available(iOS 12.0, macOS 10.14, *)
    private func update(path: NWPath) {
        // Without a network the last one stays: it comes back as it was, or as another.
        guard path.status == .satisfied else {
            return
        }
        let kind: String
        if path.usesInterfaceType(.wifi) {
            kind = "wifi"
        } else if path.usesInterfaceType(.cellular) {
            kind = "cellular"
        } else if path.usesInterfaceType(.wiredEthernet) {
            kind = "wired"
        } else {
            kind = "other"
        }
        var gateways: [String] = []
        var constrained = false
        if #available(iOS 13.0, macOS 10.15, *) {
            gateways = path.gateways.map { "\($0)" }
            constrained = path.isConstrained
        }
        let fingerprint = plumaNetworkFingerprint(kind: kind, interface: path.availableInterfaces.first?.name ?? "", gateways: gateways)
        MTContext.setPathNetworkFingerprint(fingerprint, constrained: constrained)
        if let previous = self.fingerprint, previous != fingerprint {
            let now = CFAbsoluteTimeGetCurrent()
            if now - self.lastChange >= PlumaPaths.configurationInterval {
                self.lastChange = now
                self.changes.putNext(Void())
            }
        }
        self.fingerprint = fingerprint
    }
}
'''


def path_files():
    return ((PATH_LOGIC_H, PATH_LOGIC_H_SOURCE), (PATH_LOGIC_M, PATH_LOGIC_M_SOURCE),
            (PATH_PROBE_H, PATH_PROBE_H_SOURCE), (PATH_PROBE_M, PATH_PROBE_M_SOURCE),
            (PATH_PROBE_SWIFT, PATH_PROBE_SWIFT_SOURCE), (PATH_PATHS_SWIFT, PATH_PATHS_SWIFT_SOURCE))


PATH_CONTEXT_H_ANCHOR = ("- (void)updateAddressSetForDatacenterWithId:(NSInteger)datacenterId addressSet:(MTDatacenterAddressSet * _Nonnull)addressSet "
                         "forceUpdateSchemes:(bool)forceUpdateSchemes;\n")
PATH_CONTEXT_H = src("", """
    // pluma: the choice of a path to the Pluma server by probes (task 113, MTEdgeRoute): the
    // values of the server's pluma_probe and its country; the platform's fingerprint of the
    // network in use; whether the app is on the screen; a context of the server the route
    // probes and resets through, with the file of the memory of paths; a reset of the
    // transports of a datacenter, which keep the schemes they were made with.
    + (void)setPathProbeValues:(NSDictionary<NSString *, NSNumber *> * _Nonnull)values country:(NSString * _Nonnull)country NS_SWIFT_NAME(setPathProbeValues(_:country:));
    + (void)setPathNetworkFingerprint:(NSString * _Nonnull)fingerprint constrained:(bool)constrained NS_SWIFT_NAME(setPathNetworkFingerprint(_:constrained:));
    + (void)setPathsForeground:(bool)foreground NS_SWIFT_NAME(setPathsForeground(_:));
    - (void)attachPathSelectionWithStoragePath:(NSString * _Nonnull)storagePath readOnly:(bool)readOnly NS_SWIFT_NAME(attachPathSelection(storagePath:readOnly:));
    - (void)resetTransportsOfDatacenterWithId:(NSInteger)datacenterId;
""")

PATH_CONTEXT_M_ANCHOR = "- (void)scheduleSessionCleanupForAuthKeyId:(int64_t)authKeyId sessionInfo:(MTSessionInfo *)sessionInfo {\n"
PATH_CONTEXT_M = src("", """
    // pluma: the choice of a path to the Pluma server by probes (task 113, MTEdgeRoute).
    + (void)setPathProbeValues:(NSDictionary<NSString *, NSNumber *> *)values country:(NSString *)country
    {
        [[MTEdgeRoute shared] setProbeValues:values country:country];
    }

    + (void)setPathNetworkFingerprint:(NSString *)fingerprint constrained:(bool)constrained
    {
        [[MTEdgeRoute shared] setNetworkFingerprint:fingerprint constrained:constrained];
    }

    + (void)setPathsForeground:(bool)foreground
    {
        [[MTEdgeRoute shared] setForeground:foreground];
    }

    - (void)attachPathSelectionWithStoragePath:(NSString *)storagePath readOnly:(bool)readOnly
    {
        [[MTEdgeRoute shared] attachContext:self storagePath:storagePath readOnly:readOnly];
    }

    - (void)resetTransportsOfDatacenterWithId:(NSInteger)datacenterId
    {
        [[MTContext contextQueue] dispatchOnQueue:^
        {
            NSArray *changeListeners = [[NSArray alloc] initWithArray:_changeListeners];
            for (MTWeakContextChangeListener *value in changeListeners) {
                id<MTContextChangeListener> listener = value.target;
                if ([listener respondsToSelector:@selector(contextDatacenterTransportSchemesUpdated:datacenterId:shouldReset:)]) {
                    [listener contextDatacenterTransportSchemesUpdated:self datacenterId:datacenterId shouldReset:true];
                }
            }
        }];
    }

""")

PATH_DISCOVER_ANCHOR = "    NSArray<NSNumber *> *alternatePorts = [self alternatePortsForProxySettings:proxySettings];\n"
PATH_DISCOVER = src(" " * 4, """
    // pluma: the search for the Pluma server by probes (task 113, MTEdgeRoute): a path is
    // taken when it carried 64 KiB in time, not when it answered req_pq. Without probes,
    // with a proxy of the user's or for another datacenter, upstream's search below.
    MTSignal *pathSignal = [[MTEdgeRoute shared] discoverSchemeWithContext:context datacenterId:datacenterId addressList:bestAddressList alternatePorts:alternatePorts media:media];
    if (pathSignal != nil) {
        return pathSignal;
    }
""")

PATH_SILENCE_TIMER = src(" " * 16, """
    // pluma: a request that waits suspect_ms without a byte has the paths measured
    // (task 113, MTEdgeRoute); on the connections of transports only.
    if (dataToSend.expectDataInResponse && _plumaWatchesSilence && _plumaSilenceTimer == nil) {
        NSTimeInterval suspect = [[MTEdgeRoute shared] silenceSuspectSeconds];
        if (suspect > 0.0) {
            __weak MTTcpConnection *weakSelf = self;
            _plumaSilenceTimer = [[MTTimer alloc] initWithTimeout:suspect repeat:false completion:^{
                __strong MTTcpConnection *strongSelf = weakSelf;
                [strongSelf plumaSilence];
            } queue:[MTTcpConnection tcpQueue].nativeQueue];
            [_plumaSilenceTimer start];
        }
    }
""")

PATH_SILENCE_METHOD = src("", """
    // pluma: a request waited suspect_ms without a byte (task 113).
    - (void)plumaSilence
    {
        [_plumaSilenceTimer invalidate];
        _plumaSilenceTimer = nil;
        if (!_closed) {
            [[MTEdgeRoute shared] transportSuspectsSilenceWithAddress:_scheme.address];
        }
    }

""")

PATH_ACCOUNT = src(" " * 8, """
    // pluma: the settings of the probes of the paths follow pluma_probe of the app
    // configuration, and a change of network fetches a fresh one: its country keys the
    // memory of paths (task 113, PlumaPaths.swift).
    self.managedOperationsDisposable.add((postbox.preferencesView(keys: [PreferencesKeys.appConfiguration])
    |> map { view -> PlumaProbeConfiguration in
        return PlumaProbeConfiguration.with(appConfiguration: view.values[PreferencesKeys.appConfiguration]?.get(AppConfiguration.self) ?? .defaultValue)
    }
    |> distinctUntilChanged).start(next: { configuration in
        configuration.apply()
    }))
    if !supplementary {
        self.managedOperationsDisposable.add((PlumaPaths.shared.networkChanges
        |> mapToSignal { _ -> Signal<Void, NoError> in
            return updateAppConfigurationOnce(postbox: postbox, network: network)
        }).start())
    }
""")

PATH_NETWORK_ANCHOR = ("            context.keychain = keychain\n"
                       "            // pluma: no backup addresses from CloudKit (see below).\n")
PATH_NETWORK = src(" " * 12, """
    // pluma: the choice of a path to the server by probes (task 113, PlumaPaths.swift): the
    // settings of the stored app configuration; the memory of paths in the shared container
    // next to the accounts, which the app writes and extensions only read.
    PlumaProbeConfiguration.with(appConfiguration: appConfiguration).apply()
    context.attachPathSelection(storagePath: (basePath as NSString).deletingLastPathComponent + "/pluma-paths.json", readOnly: supplementary || isAppExtension)
    PlumaPaths.shared.start()
""")

# (file, old, new) on what patch_edges leaves: each old occurs once, and new
# holds old.
PATH_EDITS = (
    (EDGE_CONTEXT_H, PATH_CONTEXT_H_ANCHOR, PATH_CONTEXT_H + PATH_CONTEXT_H_ANCHOR),
    (EDGE_CONTEXT_M, PATH_CONTEXT_M_ANCHOR, PATH_CONTEXT_M + "\n" + PATH_CONTEXT_M_ANCHOR),
    (EDGE_DISCOVER_M, PATH_DISCOVER_ANCHOR, PATH_DISCOVER_ANCHOR + PATH_DISCOVER),
    (EDGE_CONNECTION_H,
     "@property (nonatomic, strong) NSString *(^getLogPrefix)();\n",
     "@property (nonatomic, strong) NSString *(^getLogPrefix)();\n"
     "// pluma: a connection of a transport, whose silence after a request has the paths\n"
     "// measured (task 113, MTEdgeRoute).\n"
     "@property (nonatomic) bool plumaWatchesSilence;\n"),
    (EDGE_CONNECTION_M,
     "#import <MtProtoKit/MTTimer.h>\n",
     '#import <MtProtoKit/MTTimer.h>\n#import "MTEdgeRoute.h" // pluma: the paths (task 113)\n'),
    (EDGE_CONNECTION_M,
     "@property (nonatomic, strong) id packetProgressToken;\n",
     "@property (nonatomic, strong) id packetProgressToken;\n"
     "@property (nonatomic, strong) MTTimer *plumaSilenceTimer; // pluma: the paths (task 113)\n"),
    (EDGE_CONNECTION_M,
     "    MTTimer *responseTimeoutTimer = _responseTimeoutTimer;\n",
     "    MTTimer *responseTimeoutTimer = _responseTimeoutTimer;\n"
     "    MTTimer *plumaSilenceTimer = _plumaSilenceTimer; // pluma: the paths (task 113)\n"),
    (EDGE_CONNECTION_M,
     "        [responseTimeoutTimer invalidate];\n        \n        [socket disconnect];\n",
     "        [responseTimeoutTimer invalidate];\n        [plumaSilenceTimer invalidate];\n        \n        [socket disconnect];\n"),
    (EDGE_CONNECTION_M,
     "                    [_responseTimeoutTimer start];\n                }\n",
     "                    [_responseTimeoutTimer start];\n                }\n" + PATH_SILENCE_TIMER),
    (EDGE_CONNECTION_M,
     "    [_responseTimeoutTimer resetTimeout:MTMinTcpResponseTimeout];\n",
     "    [_responseTimeoutTimer resetTimeout:MTMinTcpResponseTimeout];\n"
     "    [_plumaSilenceTimer invalidate]; // pluma: a byte came (task 113)\n"
     "    _plumaSilenceTimer = nil;\n"),
    (EDGE_CONNECTION_M,
     "    } else if (tag == MTTcpReadTagPacketBody) {\n        [_responseTimeoutTimer invalidate];\n        _responseTimeoutTimer = nil;\n",
     "    } else if (tag == MTTcpReadTagPacketBody) {\n        [_responseTimeoutTimer invalidate];\n        _responseTimeoutTimer = nil;\n"
     "        [_plumaSilenceTimer invalidate]; // pluma: the answer came (task 113)\n"
     "        _plumaSilenceTimer = nil;\n"),
    (EDGE_CONNECTION_M, "- (void)responseTimeout\n{\n", PATH_SILENCE_METHOD + "\n- (void)responseTimeout\n{\n"),
    (EDGE_TRANSPORT_M,
     "                transportContext.connection.delegate = self;\n",
     "                transportContext.connection.delegate = self;\n"
     "                transportContext.connection.plumaWatchesSilence = true; // pluma: the paths (task 113)\n"),
    (EDGE_TRANSPORT_M,
     "        if (transportContext.currentActualizationPingMessageId != 0 && transportContext.actualizationPingResendTimer == nil)\n"
     "            [self startActualizationPingResendTimer];\n",
     "        // pluma: a switch of the path waits for a transfer of a file (task 113).\n"
     "        [[MTEdgeRoute shared] transportMovedBytes:data.length];\n"
     "        \n"
     "        if (transportContext.currentActualizationPingMessageId != 0 && transportContext.actualizationPingResendTimer == nil)\n"
     "            [self startActualizationPingResendTimer];\n"),
    (EDGE_TRANSPORT_M,
     "                                id transactionId = transportContext.connection.internalId;\n",
     "                                id transactionId = transportContext.connection.internalId;\n"
     "                                [[MTEdgeRoute shared] transportMovedBytes:transaction.payload.length]; // pluma: see above\n"),
    (NETWORK, PATH_NETWORK_ANCHOR, PATH_NETWORK_ANCHOR + PATH_NETWORK),
    (ACCOUNT, EDGE_ACCOUNT_ANCHOR, EDGE_ACCOUNT_ANCHOR + PATH_ACCOUNT),
)

# What would reach the route another way or skip it: the race only from the
# search for an address, the probe only from the route, the watch of silence
# only on the connections of transports.
PATH_GUARDS = (
    (EDGE_DISCOVER_M, "discoverSchemeWithContext:context datacenterId:datacenterId addressList:bestAddressList", 1),
    (EDGE_CONNECTION_M, "_plumaSilenceTimer", 10),
    (EDGE_CONNECTION_M, "transportSuspectsSilenceWithAddress:", 1),
    (EDGE_TRANSPORT_M, "plumaWatchesSilence = true", 1),
    (EDGE_TRANSPORT_M, "transportMovedBytes:", 2),
    (EDGE_CONTEXT_M, "resetTransportsOfDatacenterWithId:", 1),
    (EDGE_ROUTE_M, "resetTransportsOfDatacenterWithId:", 1),
    (EDGE_ROUTE_M, "[MTPathProbe probeWithContext:", 2),
    (NETWORK, "attachPathSelection(", 1),
    (ACCOUNT, "updateAppConfigurationOnce(postbox: postbox, network: network)", 1),
)


def patch_paths(tree):
    """The paths chosen by probes (task 113), on top of the edges."""
    for rel, text in path_files():
        tree.add_file(rel, text.encode("utf-8"))
    for rel, old, new in PATH_EDITS:
        tree.replace(rel, old, new)


def verify_paths(tree, c):
    if not c.edge_urls:
        for rel, _ in path_files():
            if tree.sha256(rel) is not None:
                raise PatchError(f"{rel}: a file of the paths in a build without PLUMA_EDGE_WS_URLS")
        for rel, old, new in PATH_EDITS:
            text = tree.read(rel)
            if new in text:
                raise PatchError(f"{rel}: an edit of the paths in a build without PLUMA_EDGE_WS_URLS")
        for rel, mark in ((NETWORK, "PlumaPaths"), (ACCOUNT, "PlumaProbeConfiguration")):
            if mark in tree.read(rel):
                raise PatchError(f"{rel}: the paths in a build without PLUMA_EDGE_WS_URLS")
        return
    for rel, text in path_files():
        if tree.sha256(rel) is None:
            raise PatchError(f"{rel}: missing; no choice of paths")
        if tree.read(rel) != text:
            raise PatchError(f"{rel}: not the file of the patch")
    for rel, old, new in PATH_EDITS:
        if tree.read(rel).count(new) != 1:
            raise PatchError(f"{rel}: an edit of the paths is not there once ({new.strip().splitlines()[-1]!r})")
    for rel, s, count in PATH_GUARDS:
        found = tree.read(rel).count(s)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {s!r}, expected {count}; another way to or around the paths")
    # The probe is the contract's: the constructors, the sizes and the built-in values,
    # the same in MtProtoKit and in TelegramCore.
    logic = tree.read(PATH_LOGIC_M)
    for line in PATH_CONTRACT_LINES:
        if line not in logic:
            raise PatchError(f"{PATH_LOGIC_M}: not the contract of the probe ({line.strip()!r})")
    swift = tree.read(PATH_PROBE_SWIFT)
    for key, value in path_built_in_values(logic).items():
        if f'Field(key: "{key}", builtIn: {value},' not in swift:
            raise PatchError(f"{PATH_PROBE_SWIFT}: the built-in {key} is not {value}, as MtProtoKit has it")
    for rel in tree.network_sources():
        if rel not in (EDGE_ROUTE_M, PATH_PROBE_M, PATH_PROBE_H) and "[MTPathProbe probeWithContext:" in tree.read(rel):
            raise PatchError(f"{rel}: probes a path outside MTEdgeRoute")


# The lines of MTPathLogic.m that are the contract of the probe (the brief's
# "Контракт пробы") and the defaults of pluma_probe (its section 7).
PATH_CONTRACT_LINES = (
    "const uint32_t MTPathProbeConstructor = 0x5c316d30;\n",
    "const uint32_t MTPathProbeDataConstructor = 0x6ab3780b;\n",
    "const int32_t MTPathProbeChunk = 16384;\n",
    "const int32_t MTPathProbeMinDown = 16384;\n",
    "const int32_t MTPathProbeMaxDown = 524288;\n",
    "const int32_t MTPathProbeMaxUp = 65536;\n",
    "static const double MTPathScoreBytes = 256.0 * 1024.0;\n",
    "static const double MTPathTieRatio = 1.3;\n",
    "static const NSUInteger MTPathMaxNetworks = 16;\n",
    "static const double MTPathFreshness = 7.0 * 24.0 * 60.0 * 60.0;\n",
)

PATH_BUILT_IN = re.compile(r'MTPathValue\(values, @"([a-z_]+)", ([0-9.]+)\)')


def path_built_in_values(logic):
    """The built-in values of pluma_probe, read back from MTPathLogic.m."""
    values = {}
    for key, value in PATH_BUILT_IN.findall(logic):
        values[key] = value
    if len(values) != 16:
        raise PatchError(f"{PATH_LOGIC_M}: {len(values)} built-in values of pluma_probe, expected 16")
    return values


def parse_edge_urls(text):
    """PLUMA_EDGE_WS_URLS: from 1 to 4 addresses wss://<host>[:port]/<path>,
    by commas, in the order the app tries them; empty, the build has no
    edges."""
    if not text.strip():
        return ()
    urls = tuple(url.strip() for url in text.split(","))
    if len(urls) > MAX_EDGES:
        raise PatchError(f"PLUMA_EDGE_WS_URLS: {len(urls)} edges, at most {MAX_EDGES}")
    for url in urls:
        m = EDGE_URL.fullmatch(url)
        if not m:
            raise PatchError(f"PLUMA_EDGE_WS_URLS: {url!r} is not wss://<host>/<path>")
        host, port = m.group("host"), m.group("port")
        labels = host.split(".")
        if len(labels) < 2 or not all(EDGE_LABEL.fullmatch(label) for label in labels) or not re.search("[a-z]", labels[-1]):
            raise PatchError(f"PLUMA_EDGE_WS_URLS: {host!r} is not a host name (TLS checks the edge by its name)")
        if EDGE_TELEGRAM_HOST.search(host):
            raise PatchError(f"PLUMA_EDGE_WS_URLS: {host!r} is Telegram's")
        if port is not None and not 0 < int(port) < 65536:
            raise PatchError(f"PLUMA_EDGE_WS_URLS: {url!r}: the port is not a port")
    if len(set(urls)) != len(urls):
        raise PatchError("PLUMA_EDGE_WS_URLS: an edge is there twice")
    return urls


def patch_edges(tree, c):
    """The edges through a CDN (task 109); nothing without PLUMA_EDGE_WS_URLS."""
    if not c.edge_urls:
        return
    for rel, text in edge_files(c):
        tree.add_file(rel, text.encode("utf-8"))
    for rel, old, new in EDGE_EDITS:
        tree.replace(rel, old, new)
    tree.replace(NETWORK, edge_seed_old(c), edge_seed_new(c))
    patch_paths(tree)


def edge_built_in_urls(source):
    """The build's edges, read back from PlumaEdge.swift."""
    m = re.search(r"    static let builtInUrls: \[String\] = \[\n((?:        \"[^\"\n]*\",\n)*)    \]\n", source)
    if not m:
        raise PatchError(f"{EDGE_SWIFT}: no list of the build's edges")
    return tuple(json.loads(line.strip().rstrip(",")) for line in m.group(1).splitlines())


def verify_edges(tree, c):
    if not c.edge_urls:
        # A build without edges has none of them.
        for rel, _ in edge_files(c):
            if tree.sha256(rel) is not None:
                raise PatchError(f"{rel}: an edge file in a build without PLUMA_EDGE_WS_URLS")
        # Every place of the edges is upstream's.
        for rel, old, new in EDGE_EDITS:
            text = tree.read(rel)
            if text.count(old) != 1 or new in text:
                raise PatchError(f"{rel}: an edit of the edges in a build without PLUMA_EDGE_WS_URLS")
        for rel, mark in ((NETWORK, "plumaEdge"), (ACCOUNT, "PlumaEdge")):
            if mark in tree.read(rel):
                raise PatchError(f"{rel}: the edges in a build without PLUMA_EDGE_WS_URLS")
        return
    for rel, text in edge_files(c):
        if tree.sha256(rel) is None:
            raise PatchError(f"{rel}: missing; no edges")
        if tree.read(rel) != text:
            raise PatchError(f"{rel}: not the file of the patch")
    urls = edge_built_in_urls(tree.read(EDGE_SWIFT))
    if urls != tuple(c.edge_urls) or not all(u.startswith("wss://") for u in urls):
        raise PatchError(f"{EDGE_SWIFT}: the build's edges are {list(urls)}, PLUMA_EDGE_WS_URLS says {list(c.edge_urls)}")
    # The direct path first unless the server says otherwise.
    swift = tree.read(EDGE_SWIFT)
    if ("    static let builtIn = PlumaEdgeConfiguration(urls: PlumaEdgeConfiguration.builtInUrls, edgesFirst: false, "
            "stickySeconds: PlumaEdgeConfiguration.defaultStickySeconds)\n" not in swift
            or "    static let defaultStickySeconds: Int32 = 1800\n" not in swift):
        raise PatchError(f"{EDGE_SWIFT}: the build's order is not the direct path first, the edges for 1800 s")
    if ("        NSInteger rank = [[MTEdgeRoute shared] rankOfAddress:scheme.address edges:edges];\n" not in tree.read(EDGE_CONTEXT_M)
            or "        rank = address.websocket ? (edgesFirst ? 0 : 16) + (NSInteger)[edges indexOfObject:address] : (edgesFirst ? 16 : 0);\n"
            not in tree.read(EDGE_ROUTE_M)):
        raise PatchError(f"{EDGE_CONTEXT_M}: the edges do not go after the direct addresses, in their order")
    for rel, old, new in EDGE_EDITS:
        text = tree.read(rel)
        if text.count(new) != 1 or (old not in new and old in text):
            raise PatchError(f"{rel}: an edit of the edges is not there once "
                             f"({new.strip().splitlines()[-1]!r})")
    net = tree.read(NETWORK)
    if net.count(edge_seed_new(c)) != 1:
        raise PatchError(f"{NETWORK}: the edges are not the last seed addresses of the server")
    for rel, s, count in EDGE_GUARDS:
        found = tree.read(rel).count(s)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {s!r}, expected {count}; another path to or around the edges")
    for rel in tree.network_sources():
        if rel != EDGE_CONNECTION_M and "MTWebSocketConnection alloc]" in tree.read(rel):
            raise PatchError(f"{rel}: opens an edge connection outside MTTcpConnection")


# --- "@all" in groups ---------------------------------------------------------
#
# Task 119 of the server repository (ADR 0076 there). "@all" in a basic group or
# a supergroup mentions every member: the server marks the text with a plain
# messageEntityMention and mentions each member as if by name, so the counters,
# the jump to a mention and the notification of a muted group need no edit.
# What the app needs:
#   - the right, in chatBannedRights: mention_all, flag 31 (set: only admins
#     may mention everyone), and the marker mention_all_known, flag 30, which
#     every chatBannedRights the app sends carries: the server takes flag 31
#     from rights with the marker and keeps the stored one otherwise, so an
#     app that does not know the flag does not clear it. TelegramCore keeps
#     the raw flags of the TL object (TelegramChannelBannedRights.swift
#     8-22, flags: Int32), and a "true" flag takes no bytes, so the TL code
#     is as it was: two flags of TelegramChatBannedRightsFlags, the marker
#     dropped from what the server sends (it never sends it) and added in
#     apiBannedRights, the only place rights become TL but one: lifting
#     every restriction of a member sends flags 0 (ChannelBlacklist.swift
#     32-36), with the marker too, or a member's @all restriction would
#     outlive the others;
#   - the first row of the suggestions after "@": "Mention everyone @all"
#     with the group's avatar, in a basic group or a supergroup, not in a
#     channel, a monoforum or the comments of a channel's post (the server
#     mentions no one there); while the query is the start of "all"; for a
#     member the group lets (hasBannedPermission: its creator and admins are
#     never restricted, as on the server); in a supergroup of at most
#     pluma_mention_all_max_members members (app config, 10000 when absent).
#     The suggestions are .mentions([EnginePeer]) (ChatController.swift 1050
#     of AccountContext) and the panel builds its rows from peers only
#     (MentionChatInputContextPanelNode.swift 21-40): the row is the group
#     itself, first; the members of the input query are users
#     (searchPeerMembers, scope .mention), so in the input panel a group is
#     the row of "@all" and nothing else (the search panel adds the group as
#     a sender, scope .memberSuggestion, and is not touched). Choosing it
#     writes "@all ", no mention of a peer;
#   - a tap on "@all" in a message does nothing: upstream resolves the name
#     "all", which no user has, and says it was not found
#     (ChatController.swift 9854-9918); the same in the admin log;
#   - "Mention Everyone (@all)" on the Permissions screen of a group and in a
#     supergroup member's exceptions, after Pin Messages: both are made of
#     allGroupPermissionList (ChannelPermissionsController.swift 609-637,
#     ChannelBannedMemberController.swift 477, 554), as is the count N/M of
#     the group's profile (PeerInfoProfileItems.swift 1666, 1875). The
#     short words of the exceptions' lines ("no pin", compactString...) have
#     none for it, and the line leaves it out;
#   - the error CHAT_SEND_MENTION_ALL_FORBIDDEN (403): upstream takes every
#     CHAT_SEND_*_FORBIDDEN of a send for restricted media and lists what the
#     user cannot send (PendingMessageManager.swift 96-97,
#     ChatControllerLoadDisplayNode.swift 5247-5249), and of an edit for
#     Group.ErrorSendRestrictedMedia (RequestEditMessage.swift 250-251,
#     ChatController.swift 8159-8160); this one says that only admins may
#     mention everyone;
#   - the admin log lists the right among the others a change of the default
#     rights or of a member's restriction added or lifted
#     (ChatRecentActionsHistoryTransition.swift 772-785, 1139-1152), with
#     the right's name, after Pin Messages.
# The texts are keys of the server's language pack (pkg/langpack/own.json
# there, every language); English is bundled.
BANNED_RIGHTS_FLAGS = "submodules/TelegramCore/Sources/SyncCore/SyncCore_TelegramChatBannedRights.swift"
BANNED_RIGHTS_API = "submodules/TelegramCore/Sources/ApiUtils/TelegramChannelBannedRights.swift"
CHANNEL_BLACKLIST = "submodules/TelegramCore/Sources/TelegramEngine/Peers/ChannelBlacklist.swift"
PENDING_MESSAGES = "submodules/TelegramCore/Sources/State/PendingMessageManager.swift"
REQUEST_EDIT = "submodules/TelegramCore/Sources/PendingMessages/RequestEditMessage.swift"
CHAT_LOAD_DISPLAY_NODE = "submodules/TelegramUI/Sources/Chat/ChatControllerLoadDisplayNode.swift"
INPUT_QUERIES = "submodules/TelegramUI/Sources/ChatInterfaceStateContextQueries.swift"
MENTION_PANEL = "submodules/TelegramUI/Sources/MentionChatInputContextPanelNode.swift"
MENTION_ITEM = "submodules/TelegramUI/Sources/MentionChatInputPanelItem.swift"
ADMIN_LOG = _UI_COMPONENTS + "Chat/ChatRecentActionsController/Sources/ChatRecentActionsControllerNode.swift"
ADMIN_LOG_ITEMS = _UI_COMPONENTS + "Chat/ChatRecentActionsController/Sources/ChatRecentActionsHistoryTransition.swift"
GROUP_PERMISSIONS = "submodules/PeerInfoUI/Sources/ChannelPermissionsController.swift"
MEMBERS_SEARCH = "submodules/PeerInfoUI/Sources/ChannelMembersSearchContainerNode.swift"

MENTION_ALL_STRINGS = (
    ("Pluma.MentionAll.Title", "Mention everyone"),
    ("Pluma.MentionAll.Right", "Mention Everyone (@all)"),
    ("Pluma.MentionAll.Forbidden", "Only admins can mention everyone in this group."),
)
MENTION_ALL_STRINGS_HEAD = "\n// pluma: \"@all\" in groups (task 119).\n"

MENTION_ALL_FLAGS_OLD = ("    public static let banManageLinkedPeers = TelegramChatBannedRightsFlags(rawValue: 1 << 28)\n"
                         "}\n")
MENTION_ALL_FLAGS = ("    public static let banManageLinkedPeers = TelegramChatBannedRightsFlags(rawValue: 1 << 28)\n" + src(" " * 4, """
    // pluma: "@all" (task 119, ADR 0076 of the server). mention_all, flag 31: only admins
    // may mention everyone in the group. mention_all_known, flag 30: the marker every
    // chatBannedRights the app sends carries, so that the server takes flag 31 from it
    // (apiBannedRights); the server never sends it.
    public static let banMentionAll = TelegramChatBannedRightsFlags(rawValue: Int32(bitPattern: 1 << 31))
    public static let mentionAllKnown = TelegramChatBannedRightsFlags(rawValue: 1 << 30)
""") + "}\n")
MENTION_ALL_FROM_API_OLD = ("                effectiveFlags.remove(TelegramChatBannedRightsFlags(rawValue: 1 << 1))\n"
                            "                self.init(flags: effectiveFlags, untilDate: untilDate)\n")
MENTION_ALL_FROM_API = ("                effectiveFlags.remove(TelegramChatBannedRightsFlags(rawValue: 1 << 1))\n"
                        "                // pluma: the marker of the rights the app sends is not a right (task 119).\n"
                        "                effectiveFlags.remove(.mentionAllKnown)\n"
                        "                self.init(flags: effectiveFlags, untilDate: untilDate)\n")
MENTION_ALL_TO_API_OLD = "        return .chatBannedRights(.init(flags: effectiveFlags.rawValue, untilDate: self.untilDate))\n"
MENTION_ALL_TO_API = ("        // pluma: the server takes mention_all from rights with the marker (task 119).\n"
                      "        effectiveFlags.insert(.mentionAllKnown)\n"
                      "        return .chatBannedRights(.init(flags: effectiveFlags.rawValue, untilDate: self.untilDate))\n")
MENTION_ALL_UNRESTRICT_OLD = "                    apiRights = .chatBannedRights(.init(flags: 0, untilDate: 0))\n"
MENTION_ALL_UNRESTRICT = (
    "                    // pluma: with the marker, so that no restriction of @all is left either (task 119).\n"
    "                    apiRights = .chatBannedRights(.init(flags: TelegramChatBannedRightsFlags.mentionAllKnown.rawValue, untilDate: 0))\n")
MENTION_ALL_REASON_OLD = "    case starsBalanceTooLow\n}\n"
MENTION_ALL_REASON = ("    case starsBalanceTooLow\n"
                      "    // pluma: only admins may mention everyone in the group (task 119).\n"
                      "    case mentionAllForbidden\n}\n")
MENTION_ALL_SEND_ERROR_OLD = ('    } else if error.hasPrefix("CHAT_SEND_") && error.hasSuffix("_FORBIDDEN") {\n'
                              "        return .mediaRestricted\n")
MENTION_ALL_SEND_ERROR = ('    } else if error.hasPrefix("CHAT_SEND_MENTION_ALL_FORBIDDEN") {\n'
                          "        // pluma: @all the group does not let the user write (task 119), not restricted media.\n"
                          "        return .mentionAllForbidden\n"
                          + MENTION_ALL_SEND_ERROR_OLD)
MENTION_ALL_EDIT_REASON_OLD = "    case invalidGrouping\n}\n"
MENTION_ALL_EDIT_REASON = ("    case invalidGrouping\n"
                           "    // pluma: only admins may mention everyone in the group (task 119).\n"
                           "    case mentionAllForbidden\n}\n")
MENTION_ALL_EDIT_ERROR_OLD = ('                    } else if error.errorDescription.hasPrefix("CHAT_SEND_") '
                              '&& error.errorDescription.hasSuffix("_FORBIDDEN") {\n'
                              "                        return .error(.restricted)\n")
MENTION_ALL_EDIT_ERROR = ('                    } else if error.errorDescription.hasPrefix("CHAT_SEND_MENTION_ALL_FORBIDDEN") {\n'
                          "                        // pluma: @all the group does not let the user write (task 119).\n"
                          "                        return .error(.mentionAllForbidden)\n"
                          + MENTION_ALL_EDIT_ERROR_OLD)
MENTION_ALL_SEND_ALERT_OLD = ("                    case .mediaRestricted:\n"
                              "                        text = strongSelf.restrictedSendingContentsText()\n"
                              "                        moreInfo = false\n")
MENTION_ALL_SEND_ALERT = (MENTION_ALL_SEND_ALERT_OLD
                          + "                    case .mentionAllForbidden:\n"
                            "                        // pluma: task 119.\n"
                            "                        text = strongSelf.presentationData.strings.Pluma_MentionAll_Forbidden\n"
                            "                        moreInfo = false\n")
MENTION_ALL_EDIT_ALERT_OLD = ("                case .restricted:\n"
                              "                    text = strongSelf.presentationData.strings.Group_ErrorSendRestrictedMedia\n")
MENTION_ALL_EDIT_ALERT = (MENTION_ALL_EDIT_ALERT_OLD
                          + "                case .mentionAllForbidden:\n"
                            "                    // pluma: task 119.\n"
                            "                    text = strongSelf.presentationData.strings.Pluma_MentionAll_Forbidden\n")
# A tap on "@all": the text of a mention entity, "@" included (StringWithAppliedEntities.swift 320).
MENTION_ALL_TAP = ('        // pluma: "@all" mentions every member of the group (task 119); there is no one to open.\n'
                   '        if name.lowercased() == "@all" || name.lowercased() == "all" {\n'
                   "            return\n"
                   "        }\n")
MENTION_ALL_OPEN_OLD = ("    func openPeerMention(_ name: String, navigation: ChatControllerInteractionNavigateToPeer = .default, "
                        "sourceMessageId: MessageId? = nil, progress: Promise<Bool>? = nil) {\n")
MENTION_ALL_LOG_OPEN_OLD = "    private func openPeerMention(_ name: String) {\n"
MENTION_ALL_QUERY_OLD = src(" " * 16, """
    participants = combineLatest(
        inlineBots,
        searchPeerMembers(context: context, peerId: peer.id, chatLocation: chatLocation, query: query, scope: .mention)
    )
    |> map { inlineBots, peers -> (ChatPresentationInputQueryResult?) -> ChatPresentationInputQueryResult? in
""")
MENTION_ALL_QUERY = src(" " * 16, """
    participants = combineLatest(
        inlineBots,
        searchPeerMembers(context: context, peerId: peer.id, chatLocation: chatLocation, query: query, scope: .mention),
        plumaMentionAllRow(context: context, peer: peer, chatLocation: chatLocation, query: normalizedQuery)
    )
    |> map { inlineBots, peers, mentionAllRow -> (ChatPresentationInputQueryResult?) -> ChatPresentationInputQueryResult? in
""")
MENTION_ALL_RESULT_OLD = src(" " * 20, """
    sortedPeers = sortedPeers.filter { peer in
        return !peer.displayTitle(strings: strings, displayOrder: .firstLast).isEmpty
    }
    return { _ in return .mentions(sortedPeers) }
""")
MENTION_ALL_RESULT = src(" " * 20, """
    sortedPeers = sortedPeers.filter { peer in
        return !peer.displayTitle(strings: strings, displayOrder: .firstLast).isEmpty
    }
    // pluma: the row of "@all" goes first (task 119).
    if let mentionAllRow {
        sortedPeers.insert(mentionAllRow, at: 0)
    }
    return { _ in return .mentions(sortedPeers) }
""")
MENTION_ALL_ROW_ANCHOR = "private func updatedContextQueryResultStateForQuery(context: AccountContext, peer: EngineRawPeer?, "
MENTION_ALL_ROW = src("", """
    // pluma: the row of "@all" in the suggestions after "@" (task 119, ADR 0076 of the server):
    // the group itself, which MentionChatInputContextPanelNode shows as "Mention everyone".
    // In a basic group or a supergroup, not in a channel, a monoforum or the comments of a
    // channel's post, where the server mentions no one; while the query is the start of
    // "all"; for a member the group lets mention everyone (its creator and admins always,
    // hasBannedPermission); in a supergroup of at most pluma_mention_all_max_members members,
    // over which the server refuses @all.
    private func plumaMentionAllRow(context: AccountContext, peer: EngineRawPeer, chatLocation: ChatLocation, query: String) -> Signal<EnginePeer?, NoError> {
        if !query.isEmpty && !"all".hasPrefix(query) {
            return .single(nil)
        }
        switch chatLocation {
        case .peer:
            break
        case let .replyThread(message):
            if message.isChannelPost {
                return .single(nil)
            }
        case .customChatContents:
            return .single(nil)
        }
        if let group = peer as? TelegramGroup {
            if group.hasBannedPermission(.banMentionAll) {
                return .single(nil)
            }
            return .single(.legacyGroup(group))
        }
        guard let channel = peer as? TelegramChannel, case .group = channel.info, !channel.flags.contains(.isMonoforum), channel.hasBannedPermission(.banMentionAll) == nil else {
            return .single(nil)
        }
        return context.engine.data.get(
            TelegramEngine.EngineData.Item.Configuration.App(),
            TelegramEngine.EngineData.Item.Peer.ParticipantCount(id: channel.id)
        )
        |> map { appConfiguration, participantCount -> EnginePeer? in
            var maxMembers = 10000
            if let data = appConfiguration.data, let value = data["pluma_mention_all_max_members"] as? Double {
                maxMembers = Int(value)
            }
            if let participantCount, participantCount > maxMembers {
                return nil
            }
            return .channel(channel)
        }
    }

""") + "\n" + MENTION_ALL_ROW_ANCHOR
MENTION_ALL_ENTRY_OLD = "    let peer: EnginePeer\n    let revealed: Bool\n"
MENTION_ALL_ENTRY = ("    let peer: EnginePeer\n    let revealed: Bool\n"
                     "    // pluma: the row of \"@all\" (task 119).\n"
                     "    let mentionAll: Bool\n")
MENTION_ALL_EQUAL_OLD = "return lhs.index == rhs.index && lhs.peer == rhs.peer && lhs.revealed == rhs.revealed\n"
MENTION_ALL_EQUAL = ("return lhs.index == rhs.index && lhs.peer == rhs.peer && lhs.revealed == rhs.revealed "
                     "&& lhs.mentionAll == rhs.mentionAll\n")
MENTION_ALL_MAKE_ITEM_OLD = ("inverted: inverted, peer: self.peer, revealed: self.revealed, setPeerIdRevealed: setPeerIdRevealed, "
                             "peerSelected: peerSelected, removeRequested: removeRequested)\n")
MENTION_ALL_MAKE_ITEM = ("inverted: inverted, peer: self.peer, revealed: self.revealed, setPeerIdRevealed: setPeerIdRevealed, "
                         "peerSelected: peerSelected, removeRequested: removeRequested, mentionAll: self.mentionAll)\n")
MENTION_ALL_MAKE_ENTRY_OLD = ("            entries.append(MentionChatInputContextPanelEntry(index: index, peer: peer, "
                              "revealed: self.revealedPeerId == peer.id))\n")
MENTION_ALL_MAKE_ENTRY = ("            entries.append(MentionChatInputContextPanelEntry(index: index, peer: peer, "
                          "revealed: self.revealedPeerId == peer.id, mentionAll: self.mode == .input && plumaIsMentionAllRow(peer)))\n")
MENTION_ALL_CHOOSE_OLD = ("                            if let range = mentionQueryRange {\n"
                          "                                if let addressName = peer.addressName, !addressName.isEmpty {\n")
MENTION_ALL_CHOOSE = ("                            // pluma: the row of \"@all\" writes \"@all \", no mention of a peer (task 119).\n"
                      "                            if let range = mentionQueryRange, plumaIsMentionAllRow(peer) {\n"
                      "                                return (textInputState.replacingFlatRange(range, with: \"all \"), inputMode)\n"
                      "                            }\n"
                      + MENTION_ALL_CHOOSE_OLD)
MENTION_ALL_IS_ROW_ANCHOR = "enum MentionChatInputContextPanelMode {\n"
MENTION_ALL_IS_ROW = src("", """
    // pluma: in the suggestions after "@" the group itself is the row of "@all" (task 119):
    // ChatInterfaceStateContextQueries puts it first, the members it suggests are users.
    private func plumaIsMentionAllRow(_ peer: EnginePeer) -> Bool {
        switch peer {
        case .legacyGroup:
            return true
        case let .channel(channel):
            if case .group = channel.info {
                return true
            }
            return false
        default:
            return false
        }
    }

""") + "\n" + MENTION_ALL_IS_ROW_ANCHOR
MENTION_ALL_ITEM_FIELD_OLD = "    fileprivate let removeRequested: (EnginePeer.Id) -> Void\n"
MENTION_ALL_ITEM_FIELD = ("    fileprivate let removeRequested: (EnginePeer.Id) -> Void\n"
                          "    // pluma: the row of \"@all\" (task 119): the group's avatar, \"Mention everyone @all\".\n"
                          "    fileprivate let mentionAll: Bool\n")
MENTION_ALL_ITEM_INIT_OLD = ("peerSelected: @escaping (EnginePeer) -> Void, removeRequested: @escaping (EnginePeer.Id) -> Void) {\n"
                             "        self.context = context\n")
MENTION_ALL_ITEM_INIT = ("peerSelected: @escaping (EnginePeer) -> Void, removeRequested: @escaping (EnginePeer.Id) -> Void, "
                         "mentionAll: Bool) {\n"
                         "        self.context = context\n"
                         "        self.mentionAll = mentionAll\n")
MENTION_ALL_ITEM_TEXT_OLD = src(" " * 12, """
    let title = item.peer.displayTitle(strings: item.presentationData.strings, displayOrder: item.presentationData.nameDisplayOrder)
    var username: String?
    let string = NSMutableAttributedString()
    string.append(NSAttributedString(string: title, font: primaryFont, textColor: item.presentationData.theme.list.itemPrimaryTextColor))
    if let addressName = item.peer.addressName, !addressName.isEmpty {
""")
MENTION_ALL_ITEM_TEXT = src(" " * 12, """
    // pluma: the row of "@all" reads "Mention everyone @all" (task 119).
    let title = item.mentionAll ? item.presentationData.strings.Pluma_MentionAll_Title : item.peer.displayTitle(strings: item.presentationData.strings, displayOrder: item.presentationData.nameDisplayOrder)
    var username: String?
    let string = NSMutableAttributedString()
    string.append(NSAttributedString(string: title, font: primaryFont, textColor: item.presentationData.theme.list.itemPrimaryTextColor))
    if item.mentionAll {
        string.append(NSAttributedString(string: " @all", font: secondaryFont, textColor: item.presentationData.theme.list.itemSecondaryTextColor))
        username = "@all"
    } else if let addressName = item.peer.addressName, !addressName.isEmpty {
""")
MENTION_ALL_RIGHT_TITLE_OLD = "    } else if right.contains(.banEditRank) {\n        if defaultPermissions {\n"
MENTION_ALL_RIGHT_TITLE = ("    } else if right.contains(.banMentionAll) {\n"
                           "        // pluma: task 119.\n"
                           "        return strings.Pluma_MentionAll_Right\n"
                           + MENTION_ALL_RIGHT_TITLE_OLD)
MENTION_ALL_RIGHT_ROW_OLD = "            (.banPinMessages, .pinMessages),\n"
MENTION_ALL_RIGHT_ROW = ("            (.banPinMessages, .pinMessages),\n"
                         "            // pluma: \"@all\" (task 119), after pinning; members' right, as the right to send.\n"
                         "            (.banMentionAll, .banMembers),\n")
MENTION_ALL_LOG_RIGHT = "(.banPinMessages, self.presentationData.strings.Channel_AdminLog_PinMessages),\n"
MENTION_ALL_LOG_RIGHT_NEW = ("(.banMentionAll, self.presentationData.strings.Pluma_MentionAll_Right), "
                             "// pluma: task 119\n")
MENTION_ALL_EXCEPTION_OLD = "if banInfo.rights.flags.contains(.banSendMedia) && sendMediaRights.contains(rights) {\n"
MENTION_ALL_EXCEPTION = ("if (banInfo.rights.flags.contains(.banSendMedia) && sendMediaRights.contains(rights)) "
                         "|| rights == .banMentionAll { // pluma: no short word for @all (task 119)\n")
# The sheet that deletes a member's messages makes the restriction anew, from
# rights without "@all"; with the marker that would lift the member's own.
MENTION_ALL_SHEET = "submodules/TelegramUI/Components/AdminUserActionsSheet/Sources/AdminUserActionsSheet.swift"
MENTION_ALL_SHEET_OLD = src(" " * 16, """
    let bannedRights = TelegramChatBannedRights(flags: banFlags, untilDate: Int32.max)
    for id in self.optionBanSelectedPeers.sorted() {
        updateBannedRights[id] = bannedRights
    }
""")
MENTION_ALL_SHEET_NEW = src(" " * 16, """
    for id in self.optionBanSelectedPeers.sorted() {
        // pluma: a member restricted from "@all" stays so (task 119).
        var memberFlags = banFlags
        if let participant = self.component?.peers.first(where: { $0.peer.id == id })?.participant, case let .member(_, _, _, banInfo, _, _) = participant, let banInfo, banInfo.rights.flags.contains(.banMentionAll) {
            memberFlags.insert(.banMentionAll)
        }
        updateBannedRights[id] = TelegramChatBannedRights(flags: memberFlags, untilDate: Int32.max)
    }
""")
# (file, upstream's text, the patched one, how many times).
MENTION_ALL_EDITS = (
    (MENTION_ALL_SHEET, MENTION_ALL_SHEET_OLD, MENTION_ALL_SHEET_NEW, 1),
    (BANNED_RIGHTS_FLAGS, MENTION_ALL_FLAGS_OLD, MENTION_ALL_FLAGS, 1),
    (BANNED_RIGHTS_API, MENTION_ALL_FROM_API_OLD, MENTION_ALL_FROM_API, 1),
    (BANNED_RIGHTS_API, MENTION_ALL_TO_API_OLD, MENTION_ALL_TO_API, 1),
    (CHANNEL_BLACKLIST, MENTION_ALL_UNRESTRICT_OLD, MENTION_ALL_UNRESTRICT, 1),
    (PENDING_MESSAGES, MENTION_ALL_REASON_OLD, MENTION_ALL_REASON, 1),
    (PENDING_MESSAGES, MENTION_ALL_SEND_ERROR_OLD, MENTION_ALL_SEND_ERROR, 1),
    (REQUEST_EDIT, MENTION_ALL_EDIT_REASON_OLD, MENTION_ALL_EDIT_REASON, 1),
    (REQUEST_EDIT, MENTION_ALL_EDIT_ERROR_OLD, MENTION_ALL_EDIT_ERROR, 1),
    (CHAT_LOAD_DISPLAY_NODE, MENTION_ALL_SEND_ALERT_OLD, MENTION_ALL_SEND_ALERT, 1),
    (CHAT_CONTROLLER, MENTION_ALL_EDIT_ALERT_OLD, MENTION_ALL_EDIT_ALERT, 1),
    (CHAT_CONTROLLER, MENTION_ALL_OPEN_OLD, MENTION_ALL_OPEN_OLD + MENTION_ALL_TAP, 1),
    (ADMIN_LOG, MENTION_ALL_LOG_OPEN_OLD, MENTION_ALL_LOG_OPEN_OLD + MENTION_ALL_TAP, 1),
    (INPUT_QUERIES, MENTION_ALL_QUERY_OLD, MENTION_ALL_QUERY, 1),
    (INPUT_QUERIES, MENTION_ALL_RESULT_OLD, MENTION_ALL_RESULT, 1),
    (INPUT_QUERIES, MENTION_ALL_ROW_ANCHOR, MENTION_ALL_ROW, 1),
    (MENTION_PANEL, MENTION_ALL_ENTRY_OLD, MENTION_ALL_ENTRY, 1),
    (MENTION_PANEL, MENTION_ALL_EQUAL_OLD, MENTION_ALL_EQUAL, 1),
    (MENTION_PANEL, MENTION_ALL_MAKE_ITEM_OLD, MENTION_ALL_MAKE_ITEM, 1),
    (MENTION_PANEL, MENTION_ALL_MAKE_ENTRY_OLD, MENTION_ALL_MAKE_ENTRY, 1),
    (MENTION_PANEL, MENTION_ALL_CHOOSE_OLD, MENTION_ALL_CHOOSE, 1),
    (MENTION_PANEL, MENTION_ALL_IS_ROW_ANCHOR, MENTION_ALL_IS_ROW, 1),
    (MENTION_ITEM, MENTION_ALL_ITEM_FIELD_OLD, MENTION_ALL_ITEM_FIELD, 1),
    (MENTION_ITEM, MENTION_ALL_ITEM_INIT_OLD, MENTION_ALL_ITEM_INIT, 1),
    (MENTION_ITEM, MENTION_ALL_ITEM_TEXT_OLD, MENTION_ALL_ITEM_TEXT, 1),
    (GROUP_PERMISSIONS, MENTION_ALL_RIGHT_TITLE_OLD, MENTION_ALL_RIGHT_TITLE, 1),
    (GROUP_PERMISSIONS, MENTION_ALL_RIGHT_ROW_OLD, MENTION_ALL_RIGHT_ROW, 2),
    (MEMBERS_SEARCH, MENTION_ALL_EXCEPTION_OLD, MENTION_ALL_EXCEPTION, 2),
    (ADMIN_LOG_ITEMS, "\n" + " " * 28 + MENTION_ALL_LOG_RIGHT, "\n" + " " * 28 + MENTION_ALL_LOG_RIGHT + " " * 28 + MENTION_ALL_LOG_RIGHT_NEW, 1),
    (ADMIN_LOG_ITEMS, "\n" + " " * 16 + MENTION_ALL_LOG_RIGHT, "\n" + " " * 16 + MENTION_ALL_LOG_RIGHT + " " * 16 + MENTION_ALL_LOG_RIGHT_NEW, 1),
)
# What the edits rely on, counted after them: the two flags are Pluma's alone
# (a new flag of Telegram on bit 30 or 31 means a new place for them, ADR 0076
# of the server); rights become TL only in apiBannedRights and the
# unrestriction, and the default rights go through apiBannedRights; one
# CHAT_SEND_*_FORBIDDEN branch in each error mapping, after Pluma's; one input
# query for mentions, whose members are users; one list of a group's rights
# with Pin Messages twice (forum and not) and one list of every right
# (exceptions of the Permissions screen) without "@all", so its lines need no
# word for it.
MENTION_ALL_GUARDS = (
    (BANNED_RIGHTS_FLAGS, "1 << 30)", 1),
    (BANNED_RIGHTS_FLAGS, "1 << 31)", 1),
    (BANNED_RIGHTS_API, ".chatBannedRights(.init(", 1),
    (CHANNEL_BLACKLIST, ".chatBannedRights(.init(", 1),
    (CHANNEL_BLACKLIST, "bannedRights: rights.apiBannedRights))", 1),
    (CHANNEL_BLACKLIST, "apiRights = rights.apiBannedRights\n", 1),
    (PENDING_MESSAGES, 'error.hasPrefix("CHAT_SEND_")', 1),
    (REQUEST_EDIT, 'error.errorDescription.hasPrefix("CHAT_SEND_")', 1),
    (INPUT_QUERIES, "scope: .mention)", 1),
    (GROUP_PERMISSIONS, "(.banPinMessages, .pinMessages),\n", 3),
    (GROUP_PERMISSIONS, "(.banMentionAll, ", 2),
    (GROUP_PERMISSIONS, "for (rights, _) in internal_allPossibleGroupPermissionList {\n", 1),
)
UPSTREAM_PATHS += tuple(sorted({rel for rel, _, _, _ in MENTION_ALL_EDITS} - set(UPSTREAM_PATHS)))


def mention_all_entries():
    """The entries of the English strings, as the file writes them."""
    return [f'"{key}" = "{value}";' for key, value in MENTION_ALL_STRINGS]


def patch_mention_all(tree):
    """The "@all" of groups: the right, the row of the suggestions, the tap, the error."""
    for key, _ in MENTION_ALL_STRINGS:
        tree.expect(STRINGS, f'"{key}" = ', 0)
    text = tree.read(STRINGS)
    tree.write(STRINGS, text + ("" if text.endswith("\n") else "\n") + MENTION_ALL_STRINGS_HEAD
               + "".join(entry + "\n" for entry in mention_all_entries()))
    for rel, old, new, count in MENTION_ALL_EDITS:
        tree.replace(rel, old, new, count=count)


def verify_mention_all(tree):
    strings = tree.read(STRINGS)
    for (key, _), entry in zip(MENTION_ALL_STRINGS, mention_all_entries()):
        if strings.count(f'"{key}" = ') != 1 or entry + "\n" not in strings:
            raise PatchError(f"{STRINGS}: {key} is not there once in English")
    for rel, old, new, count in MENTION_ALL_EDITS:
        text = tree.read(rel)
        if text.count(new) != count or (old not in new and old in text):
            raise PatchError(f"{rel}: an edit of \"@all\" is not there ({new.strip().splitlines()[-1][:80]!r})")
    for rel, s, count in MENTION_ALL_GUARDS:
        found = tree.read(rel).count(s)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {s!r}, expected {count}; "
                             "\"@all\" relies on what upstream changed")


# --- uploads of a video still being recorded ------------------------------------
# A round video goes up while it is recorded, in parts of 128 KB; upstream
# starts it again in parts of 512 KB once it is past 10 MB (checkState), but
# keeps counting the bytes of the small parts, and the message names more parts
# than the file has. The server refuses it (FILE_PARTS_INVALID) and the message
# stays failed. Telegram's round videos hardly reach 10 MB, ours do at their
# bitrate (video quality, above). macOS uploads with the same code (patch_core).
MULTIPART_UPLOAD = "submodules/TelegramCore/Sources/Network/MultipartUpload.swift"
UPLOAD_RESTART_OLD = src(" " * 8, """
    self.bigTotalParts = nil
    self.bigParts = true
    self.committedOffset = 0
}
""")
UPLOAD_RESTART = UPLOAD_RESTART_OLD.replace("            self.committedOffset = 0\n", src(" " * 12, """
    self.committedOffset = 0
    // pluma: the file starts again, its small parts do not count.
    self.state.effectiveSize = 0
"""))
UPSTREAM_PATHS += (MULTIPART_UPLOAD,)


# --- round videos longer than a minute --------------------------------------------
# Owner, 2026-12-26 (task 169): a round video is not cut at 60 seconds. It is
# recorded up to 100 minutes, as a voice message of Telegram Desktop
# (history_view_voice_record_bar.cpp, kAudioVoiceMaxLength), and goes on after
# a pause at any length.
VIDEO_MESSAGE_CAMERA = ("submodules/TelegramUI/Components/VideoMessageCameraScreen/Sources/"
                        "VideoMessageCameraScreen.swift")
CAMERA_SOURCE = "submodules/Camera/Sources/Camera.swift"
CAMERA_LEGACY_OUTPUT = "submodules/Camera/CameraLegacy/Sources/CameraOutput.swift"
CAMERA_NEO = "submodules/Camera/CameraNeo/Sources/CameraNeo.swift"
ROUND_VIDEO_LENGTH_EDITS = (
    (VIDEO_MESSAGE_CAMERA, "                            if duration > 59.5 {\n",
     "                            // pluma: no limit of a minute, the voice messages' of Desktop.\n"
     "                            if duration > 6000.0 {\n"),
    (VIDEO_MESSAGE_CAMERA, "                if component.totalDuration < 59.0 {\n",
     "                if component.totalDuration < 5999.0 {\n"),
    # The living contour (owner, 2026-12-27, task 170) in place of the ring that
    # counted a minute: two soft waves around the circle grow with the voice, a
    # thin ring stays; on a pause the waves lie down. One formula in the five
    # clients, in units of 1/166 of the circle's radius; the waves are lower
    # here, where the circle leaves 12 points to the edge of the screen. Neither
    # camera of upstream tells how loud the sound is (audioLevel), so the sound
    # is measured where it arrives.
    (VIDEO_MESSAGE_CAMERA, "            self.progressView.value = CGFloat(self.cameraState.duration / 60.0)\n",
     "            // pluma: the living contour.\n"
     "            self.progressView.isRecording = self.cameraState.recording != .none\n"),
    (VIDEO_MESSAGE_CAMERA, "            self.progressView = RecordingProgressView(frame: .zero)\n",
     "            self.progressView = RecordingProgressView(frame: .zero)\n"
     "            self.progressView.isDark = self.presentationData.theme.overallDarkAppearance // pluma\n"),
    (VIDEO_MESSAGE_CAMERA, "            self.previewContainerContentView.addSubview(self.progressView)\n",
     "            // pluma: under the circle, which clips what is in it.\n"
     "            self.previewContainerView.insertSubview(self.progressView, belowSubview: self.previewContainerContentView)\n"),
    (VIDEO_MESSAGE_CAMERA, "insertSubview(snapshotView, belowSubview: self.progressView)",
     "insertSubview(snapshotView, belowSubview: self.previewBlurView) // pluma"),
    (CAMERA_SOURCE, "public enum Camera {\n    public typealias Preset = AVCaptureSession.Preset\n",
     """// pluma: how loud the microphone of the camera hears now: 0 at -45 dB and
// below, 1 at -12 dB and above.
public enum CameraVoiceLevel {
    private static let value = Atomic<Float>(value: 0.0)

    public static var current: Float {
        return self.value.with { $0 }
    }

    public static func measure(_ sampleBuffer: CMSampleBuffer) {
        guard let format = CMSampleBufferGetFormatDescription(sampleBuffer), let description = CMAudioFormatDescriptionGetStreamBasicDescription(format)?.pointee, let block = CMSampleBufferGetDataBuffer(sampleBuffer) else {
            return
        }
        let length = CMBlockBufferGetDataLength(block)
        guard length > 0 else {
            return
        }
        var data = Data(count: length)
        let status = data.withUnsafeMutableBytes { CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: length, destination: $0.baseAddress!) }
        guard status == kCMBlockBufferNoErr else {
            return
        }
        var sum: Double = 0.0
        var count = 0
        data.withUnsafeBytes { bytes in
            if description.mFormatFlags & kAudioFormatFlagIsFloat != 0 && description.mBitsPerChannel == 32 {
                for sample in bytes.bindMemory(to: Float32.self) {
                    sum += Double(sample) * Double(sample)
                    count += 1
                }
            } else if description.mBitsPerChannel == 16 {
                for sample in bytes.bindMemory(to: Int16.self) {
                    let normalized = Double(sample) / 32768.0
                    sum += normalized * normalized
                    count += 1
                }
            }
        }
        guard count > 0 else {
            return
        }
        let decibels = 10.0 * log10(max(1e-10, sum / Double(count)))
        let _ = self.value.swap(Float(max(0.0, min(1.0, (decibels + 45.0) / 33.0))))
    }
}

public enum Camera {
    public typealias Preset = AVCaptureSession.Preset
"""),
    (CAMERA_LEGACY_OUTPUT, "            self.processAudioBuffer?(sampleBuffer)\n",
     "            CameraVoiceLevel.measure(sampleBuffer) // pluma\n"
     "            self.processAudioBuffer?(sampleBuffer)\n"),
    (CAMERA_NEO, "            self.recorder?.appendAudioSampleBuffer(sampleBuffer)\n            return\n",
     "            CameraVoiceLevel.measure(sampleBuffer) // pluma\n"
     "            self.recorder?.appendAudioSampleBuffer(sampleBuffer)\n            return\n"),
)
RECORDING_CONTOUR = "submodules/TelegramUI/Components/VideoMessageCameraScreen/Sources/RecordingProgressView.swift"
RECORDING_CONTOUR_UPSTREAM = "9269ecabbe4840d4e5e54a2892ba70527c47a033a7f0c1e2c46c4ca26c3a9725"
RECORDING_CONTOUR_SOURCE = """import Foundation
import UIKit
import Display
import Camera

// pluma: the living contour around the round video being recorded, under the
// circle: two soft waves grow with the voice, a thin ring stays; on a pause the
// waves lie down.
final class RecordingProgressView: UIView {
    private let bigWave = SimpleShapeLayer()
    private let smallWave = SimpleShapeLayer()
    private let ring = SimpleShapeLayer()
    private var animator: ConstantDisplayLinkAnimator?

    private var level: CGFloat = 0.0
    private var live: CGFloat = 0.0
    private var time: CGFloat = 0.0
    private var lastTimestamp: Double?

    var isRecording: Bool = false {
        didSet {
            if self.isRecording != oldValue {
                self.lastTimestamp = nil
                self.animator?.isPaused = false
            }
        }
    }

    var isDark: Bool = false {
        didSet {
            self.updateColors()
        }
    }

    override init(frame: CGRect) {
        super.init(frame: frame)

        self.isUserInteractionEnabled = false

        self.ring.fillColor = UIColor.clear.cgColor
        self.updateColors()
        self.ring.opacity = 0.45
        self.layer.addSublayer(self.bigWave)
        self.layer.addSublayer(self.smallWave)
        self.layer.addSublayer(self.ring)

        self.animator = ConstantDisplayLinkAnimator(update: { [weak self] in
            self?.tick()
        })
    }

    required public init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        self.updateShapes()
    }

    private func updateColors() {
        let waves = UIColor(rgb: self.isDark ? 0x9dbb9f : 0x5b7a5e)
        self.bigWave.fillColor = waves.withAlphaComponent(0.3).cgColor
        self.smallWave.fillColor = waves.withAlphaComponent(0.45).cgColor
        self.ring.strokeColor = UIColor(rgb: self.isDark ? 0xb2ceb4 : 0x6f8f72).cgColor
    }

    private func tick() {
        let timestamp = CACurrentMediaTime()
        let dt = CGFloat(min(0.05, timestamp - (self.lastTimestamp ?? timestamp)))
        self.lastTimestamp = timestamp

        let target: CGFloat = self.isRecording ? CGFloat(CameraVoiceLevel.current) : 0.0
        self.level += (target - self.level) * min(1.0, dt * (target > self.level ? 14.0 : 5.0))
        self.live += ((self.isRecording ? 1.0 : 0.0) - self.live) * min(1.0, dt * 6.0)
        self.time += dt * self.live
        if !self.isRecording && self.live < 0.01 {
            self.live = 0.0
            self.animator?.isPaused = true
        }
        self.updateShapes()
    }

    private func updateShapes() {
        guard self.bounds.width > 0.0 else {
            return
        }
        let unit = self.bounds.width / 332.0
        let radius = self.bounds.width / 2.0 + unit

        CATransaction.begin()
        CATransaction.setDisableActions(true)
        if UIAccessibility.isReduceMotionEnabled || self.live == 0.0 {
            self.bigWave.path = nil
            self.smallWave.path = nil
        } else {
            self.bigWave.path = self.wave(radius: radius, amplitude: (2.5 + 5.0 * sqrt(self.level)) * self.live * unit, phase: self.time * 1.1)
            self.smallWave.path = self.wave(radius: radius, amplitude: (1.6 + 2.9 * sqrt(self.level)) * self.live * unit, phase: 2.0 - self.time * 1.5)
        }
        self.ring.lineWidth = 3.0 * unit
        self.ring.path = CGPath(ellipseIn: self.bounds.insetBy(dx: -unit, dy: -unit), transform: nil)
        self.ring.opacity = Float(0.45 + 0.55 * self.live)
        CATransaction.commit()
    }

    private func wave(radius: CGFloat, amplitude: CGFloat, phase: CGFloat) -> CGPath {
        let points = 120
        let center = CGPoint(x: self.bounds.midX, y: self.bounds.midY)
        let path = CGMutablePath()
        for i in 0 ..< points {
            let angle = CGFloat(i) / CGFloat(points) * CGFloat.pi * 2.0
            var wave = sin(angle * 3.0 + phase)
            wave += 0.7 * sin(angle * 5.0 - phase * 1.3)
            wave += 0.5 * sin(angle * 2.0 + phase * 0.7)
            let r = radius + amplitude * (1.0 + wave * 0.42)
            let point = CGPoint(x: center.x + cos(angle) * r, y: center.y + sin(angle) * r)
            if i == 0 {
                path.move(to: point)
            } else {
                path.addLine(to: point)
            }
        }
        path.closeSubpath()
        return path
    }
}
"""
UPSTREAM_PATHS += (VIDEO_MESSAGE_CAMERA, CAMERA_SOURCE, CAMERA_LEGACY_OUTPUT, CAMERA_NEO, RECORDING_CONTOUR)


def patch_round_video_length(tree):
    tree.replace_file(RECORDING_CONTOUR, RECORDING_CONTOUR_UPSTREAM, RECORDING_CONTOUR_SOURCE.encode())
    for rel, old, new in ROUND_VIDEO_LENGTH_EDITS:
        tree.replace(rel, old, new)


def verify_round_video_length(tree):
    if tree.read(RECORDING_CONTOUR) != RECORDING_CONTOUR_SOURCE:
        raise PatchError(f"{RECORDING_CONTOUR}: not the living contour")
    for rel, old, new in ROUND_VIDEO_LENGTH_EDITS:
        text = tree.read(rel)
        if text.count(new) != 1 or old in text.replace(new, ""):
            raise PatchError(f"{rel}: a round video still ends at a minute ({old.strip()!r})")


def patch_upload_restart(tree):
    tree.replace(MULTIPART_UPLOAD, UPLOAD_RESTART_OLD, UPLOAD_RESTART)


def verify_upload_restart(tree):
    text = tree.read(MULTIPART_UPLOAD)
    if text.count(UPLOAD_RESTART) != 1 or UPLOAD_RESTART_OLD in text:
        raise PatchError(f"{MULTIPART_UPLOAD}: an upload started again still counts its small parts")


# --- Music ---------------------------------------------------------------------
# The Music section (task 128 of the server repository, ADR 0077 section 11).
# Its sources are files of music/ios: each directory there with a BUILD is a
# Bazel module of the target of its name, which goes to MUSIC_DIR as it is and
# becomes a dependency of TelegramUI, beside the modules of News, so that the
# app's build compiles it (a file of the catalog that does not compile fails
# the build-sim job of CI). Its texts are keys of music/strings.json, the table
# of the five clients, which go into the English strings, so that
# PresentationStrings has them; the server's language pack has the other
# languages (pkg/langpack own.json and patchkeys.json, ios). ci/music.py keeps
# any address but Pluma's out of the catalog and the texts.
MUSIC_DIR = "submodules/TelegramUI/Components/PlumaMusic"
TELEGRAM_UI_BUILD = "submodules/TelegramUI/BUILD"
MUSIC_READERS = {".swift": "swift", "BUILD": "starlark"}
MUSIC_BUNDLED = ("en",)
MUSIC_DEPS_ANCHOR = '        "//submodules/TelegramUI/Components/News/NewsFeedSupport",\n'
# A text with a parameter, which the table has no form for; the server's language
# pack has it in every language (pkg/langpack own.json).
MUSIC_PARAMETER_STRINGS = (("Pluma.Music.RadioSource", "Radio data: %@"),)
MUSIC_STRINGS_HEAD = "\n// pluma: the Music section (ADR 0077 of the server).\n"
UPSTREAM_PATHS += (TELEGRAM_UI_BUILD,)


def music_sources():
    """The catalog and the app's strings, checked (ci/music.py)."""
    try:
        entries = music_catalog.strings("ios", MUSIC_BUNDLED)
        return (music_catalog.catalog_files("ios", MUSIC_READERS),
                entries + [(key, {"en": english}) for key, english in MUSIC_PARAMETER_STRINGS])
    except music_catalog.CatalogError as e:
        raise PatchError(str(e)) from None


def music_modules(files):
    """The modules of the catalog: its directories with a BUILD, whose target
    has the directory's name. Every file belongs to one."""
    texts = dict(files)
    modules = sorted(rel.split("/")[0] for rel in texts if rel.count("/") == 1 and rel.endswith("/BUILD"))
    for rel in texts:
        if rel.split("/")[0] not in modules:
            raise PatchError(f"music/ios/{rel}: outside a module (a directory with a BUILD)")
    for name in modules:
        build = texts[f"{name}/BUILD"]
        targets = re.findall(r'^    name = "([^"]*)",$', build, re.MULTILINE)
        if targets.count(name) != 1 or any(t != name and not t.startswith(f"{name}Test") for t in targets):
            raise PatchError(f"music/ios/{name}/BUILD: not one target named {name}, with its tests at most")
    return modules


def music_deps(modules):
    return "".join(f'        "//{MUSIC_DIR}/{name}",\n' for name in modules)


def music_strings_entry(key, english):
    escaped = english.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{key}" = "{escaped}";'


def patch_music(tree):
    files, entries = music_sources()
    modules = music_modules(files)
    base = tree.path(MUSIC_DIR)
    if base.exists() and any(p.is_file() for p in base.rglob("*")):
        raise PatchError(f"{MUSIC_DIR}: already there; upstream has a directory of that name")
    for rel, text in files:
        tree.add_file(f"{MUSIC_DIR}/{rel}", text.encode("utf-8"))
    tree.replace(TELEGRAM_UI_BUILD, MUSIC_DEPS_ANCHOR, MUSIC_DEPS_ANCHOR + music_deps(modules))
    for key, _ in entries:
        tree.expect(STRINGS, f'"{key}" = ', 0)
    if entries:
        text = tree.read(STRINGS)
        tree.write(STRINGS, text + ("" if text.endswith("\n") else "\n") + MUSIC_STRINGS_HEAD
                   + "".join(music_strings_entry(key, value["en"]) + "\n" for key, value in entries))


def verify_music(tree):
    files, entries = music_sources()
    modules = music_modules(files)
    base = tree.path(MUSIC_DIR)
    present = sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()) if base.is_dir() else []
    if present != [rel for rel, _ in files]:
        raise PatchError(f"{MUSIC_DIR}: holds {present}, the catalog {[rel for rel, _ in files]}")
    keys = music_catalog.table_keys()
    for rel, text in files:
        found = tree.read(f"{MUSIC_DIR}/{rel}")
        if found != text:
            raise PatchError(f"{MUSIC_DIR}/{rel}: not the file of music/ios")
        try:
            music_catalog.check_file(f"{MUSIC_DIR}/{rel}", found, music_catalog.reader_of(rel, MUSIC_READERS), keys)
        except music_catalog.CatalogError as e:
            raise PatchError(str(e)) from None
    build = tree.read(TELEGRAM_UI_BUILD)
    if build.count(MUSIC_DEPS_ANCHOR + music_deps(modules)) != 1 or build.count(f'"//{MUSIC_DIR}/') != len(modules):
        raise PatchError(f"{TELEGRAM_UI_BUILD}: TelegramUI does not depend on the modules of the Music section once")
    strings = tree.read(STRINGS)
    for key, value in entries:
        if strings.count(f'"{key}" = ') != 1 or music_strings_entry(key, value["en"]) + "\n" not in strings:
            raise PatchError(f"{STRINGS}: {key} is not there once in English")


# --- Music: the schema and the core ----------------------------------------------
# Tasks 142 and 143 (ADR 0077 of the server, sections 6-9): Pluma's own
# constructors and methods, and what the core shared with the macOS app makes of
# them. music/schema/pluma_own.tl is the server's file (tools/tllayergen/schema)
# byte for byte; its lines go into swift_scheme.tl, of which SwiftTL generates
# the Api files on every build (TelegramApi/BUILD, genrule TelegramApiGenerated;
# generate-swiftpm.sh for the macOS app), so no generated file is edited. The
# files of music/core go to MUSIC_CORE_DIR, part of TelegramCore by its glob
# (TelegramCore/BUILD, Sources/**; Package.swift, path Sources).
#
# The server sends those constructors only to a session that declares
# pluma_music in the params of initConnection. MtProtoKit sends initConnection
# when the environment differs from the one it last sent with the auth key, not
# for each connection (MTRequestMessageService.m 585, 898-903), and the app and
# its extensions share the key: the server holds the params of whichever process
# sent them last. So every process of the app that connects declares the same,
# through BuildConfig.bundleData (MUSIC_PARAMS_SITES).
#
# PLUMA_MUSIC in config/app.env says which builds declare the capability: "dev"
# those for the development server alone, "release" every build.
API_SCHEME = "submodules/TelegramApi/swift_scheme.tl"
MUSIC_CORE_DIR = "submodules/TelegramCore/Sources/PlumaMusic"
# The tests of music/core on upstream's harness, beside upstream's own
# (TelegramCore/BUILD, Tests/**; Make.py test, not a part of the app).
MUSIC_CORE_TESTS_DIR = "submodules/TelegramCore/Tests/PlumaMusic"
MUSIC_CORE_CATALOGS = (("core", MUSIC_CORE_DIR), ("core-tests", MUSIC_CORE_TESTS_DIR))
MUSIC_CORE_READERS = {".swift": "swift"}
POSTBOX_CODING = "submodules/Postbox/Sources/Coding.swift"
POSTBOX = "submodules/Postbox/Sources/Postbox.swift"
MESSAGE_TABLE = "submodules/Postbox/Sources/MessageHistoryTable.swift"
ENCODABLES = "submodules/TelegramCore/Sources/Account/AccountManager.swift"
STORE_MESSAGE = "submodules/TelegramCore/Sources/ApiUtils/StoreMessage_Telegram.swift"
FETCHED_MEDIA = "submodules/TelegramCore/Sources/Network/FetchedMediaResource.swift"
STATE_MANAGER = "submodules/TelegramCore/Sources/State/AccountStateManager.swift"
TASK_MANAGER = "submodules/TelegramCore/Sources/State/AccountTaskManager.swift"
PRIVACY_MODEL = "submodules/TelegramCore/Sources/Settings/PrivacySettings.swift"
PRIVACY_REQUESTS = "submodules/TelegramCore/Sources/TelegramEngine/Privacy/UpdatedAccountPrivacySettings.swift"

MUSIC_CORE_EDITS = (
    # Postbox: the messages that hold a media of one type, by pages of the
    # whole history, with the type read from the stored bytes and no media
    # decoded.
    (POSTBOX_CODING,
     "    public func decodeRootObjectWithHash(hash: Int32) -> PostboxCoding? {\n",
     "    // pluma: the type of the root object (postboxEncodableTypeHash), without decoding it.\n"
     "    func rootObjectTypeHash() -> Int32? {\n"
     "        guard PostboxDecoder.positionOnKey(self.buffer.memory, offset: &self.offset, maxOffset: self.buffer.length, length: self.buffer.length, key: \"_\", valueType: .Object), self.offset + 4 <= self.buffer.length else {\n"
     "            return nil\n"
     "        }\n"
     "        var typeHash: Int32 = 0\n"
     "        memcpy(&typeHash, self.buffer.memory + self.offset, 4)\n"
     "        return typeHash\n"
     "    }\n"
     "\n"
     "    public func decodeRootObjectWithHash(hash: Int32) -> PostboxCoding? {\n"),
    (MESSAGE_TABLE,
     "    func enumerateMedia(lowerBound: MessageIndex?, upperBound: MessageIndex?, limit: Int) -> ([PeerId: Set<MediaId>], [MediaId: Media], MessageIndex?) {\n",
     "    // pluma: the messages after `after`, of the next `limit` ones, that embed a media of the type, and the last message\n"
     "    // looked at (nil: there are no more).\n"
     "    func plumaMessagesWithEmbeddedMedia(typeHash: Int32, after: MessageIndex?, limit: Int) -> (messages: [MessageAndThreadId], end: MessageIndex?) {\n"
     "        var result: [MessageAndThreadId] = []\n"
     "        var lastIndex: MessageIndex?\n"
     "        self.valueBox.range(self.table, start: self.key(after ?? MessageIndex.absoluteLowerBound()), end: self.key(MessageIndex.absoluteUpperBound()), values: { key, value in\n"
     "            let message = self.readIntermediateEntry(key, value: value).message\n"
     "            lastIndex = message.index\n"
     "            \n"
     "            let embeddedMediaData = message.embeddedMediaData.sharedBufferNoCopy()\n"
     "            if embeddedMediaData.length > 4 {\n"
     "                var embeddedMediaCount: Int32 = 0\n"
     "                embeddedMediaData.read(&embeddedMediaCount, offset: 0, length: 4)\n"
     "                for _ in 0 ..< embeddedMediaCount {\n"
     "                    var mediaLength: Int32 = 0\n"
     "                    embeddedMediaData.read(&mediaLength, offset: 0, length: 4)\n"
     "                    let decoder = PostboxDecoder(buffer: MemoryBuffer(memory: embeddedMediaData.memory + embeddedMediaData.offset, capacity: Int(mediaLength), length: Int(mediaLength), freeWhenDone: false))\n"
     "                    if decoder.rootObjectTypeHash() == typeHash {\n"
     "                        result.append(MessageAndThreadId(messageId: message.id, threadId: message.threadId))\n"
     "                        break\n"
     "                    }\n"
     "                    embeddedMediaData.skip(Int(mediaLength))\n"
     "                }\n"
     "            }\n"
     "            return true\n"
     "        }, limit: limit)\n"
     "        return (result, lastIndex)\n"
     "    }\n"
     "    \n"
     "    func enumerateMedia(lowerBound: MessageIndex?, upperBound: MessageIndex?, limit: Int) -> ([PeerId: Set<MediaId>], [MediaId: Media], MessageIndex?) {\n"),
    (POSTBOX,
     "    public func enumerateMedia(lowerBound: MessageIndex?, upperBound: MessageIndex?, limit: Int) -> ([PeerId: Set<MediaId>], [MediaId: Media], MessageIndex?) {\n",
     "    // pluma: see MessageHistoryTable.\n"
     "    public func plumaMessagesWithEmbeddedMedia(typeHash: Int32, after: MessageIndex?, limit: Int) -> (messages: [MessageAndThreadId], end: MessageIndex?) {\n"
     "        assert(!self.disposed)\n"
     "        if let postbox = self.postbox {\n"
     "            return postbox.messageHistoryTable.plumaMessagesWithEmbeddedMedia(typeHash: typeHash, after: after, limit: limit)\n"
     "        } else {\n"
     "            return ([], nil)\n"
     "        }\n"
     "    }\n"
     "    \n"
     "    public func enumerateMedia(lowerBound: MessageIndex?, upperBound: MessageIndex?, limit: Int) -> ([PeerId: Set<MediaId>], [MediaId: Media], MessageIndex?) {\n"),
    # The media of a message.
    (ENCODABLES,
     "    declareEncodable(TelegramMediaUnsupported.self, f: { TelegramMediaUnsupported(decoder: $0) })\n",
     "    declareEncodable(TelegramMediaUnsupported.self, f: { TelegramMediaUnsupported(decoder: $0) })\n"
     "    declarePlumaMusicEncodables() // pluma: the media of the Music section (task 142)\n"),
    (STORE_MESSAGE,
     "        case .messageMediaUnsupported:\n"
     "            return (TelegramMediaUnsupported(), nil, nil, nil, nil, nil)\n",
     "        case .messageMediaUnsupported:\n"
     "            return (TelegramMediaUnsupported(), nil, nil, nil, nil, nil)\n"
     "        // pluma: a track, an album and a playlist of the Music section (task 142).\n"
     "        case let .messageMediaPlumaTrack(data):\n"
     "            return (TelegramMediaPlumaTrack(apiMedia: data), nil, nil, nil, nil, nil)\n"
     "        case let .messageMediaPlumaAlbum(data):\n"
     "            return (TelegramMediaPlumaAlbum(apiMedia: data), nil, nil, nil, nil, nil)\n"
     "        case let .messageMediaPlumaPlaylist(data):\n"
     "            return (TelegramMediaPlumaPlaylist(apiMedia: data), nil, nil, nil, nil, nil)\n"),
    # Their covers are photos of the message: found by their resource, and with
    # a new file reference after the message is asked for again.
    (FETCHED_MEDIA,
     "        if let file = game.file, let result = findMediaResource(media: file, previousMedia: previousMedia, resource: resource) {\n"
     "            return result\n"
     "        }\n",
     "        if let file = game.file, let result = findMediaResource(media: file, previousMedia: previousMedia, resource: resource) {\n"
     "            return result\n"
     "        }\n"
     "    } else if let music = media as? PlumaMusicMedia {\n"
     "        // pluma: the cover of a track, an album or a playlist (task 142).\n"
     "        if let cover = music.cover, let result = findMediaResource(media: cover, previousMedia: previousMedia, resource: resource) {\n"
     "            return result\n"
     "        }\n"),
    (FETCHED_MEDIA,
     "        if let file = game.file, let result = findMediaResourceById(media: file, resourceId: resourceId) {\n"
     "            return result\n"
     "        }\n",
     "        if let file = game.file, let result = findMediaResourceById(media: file, resourceId: resourceId) {\n"
     "            return result\n"
     "        }\n"
     "    } else if let music = media as? PlumaMusicMedia {\n"
     "        // pluma: see findMediaResource.\n"
     "        if let cover = music.cover, let result = findMediaResourceById(media: cover, resourceId: resourceId) {\n"
     "            return result\n"
     "        }\n"),
    # A track's document is in no message: its reference is asked for again by
    # the track (task 144).
    (FETCHED_MEDIA,
     "final class MediaReferenceRevalidationContext {\n",
     "final class MediaReferenceRevalidationContext {\n"
     "    let plumaMusicFiles = PlumaMusicFiles() // pluma: the documents of tracks (task 144).\n"),
    (FETCHED_MEDIA,
     "    var updatedReference = info.reference\n"
     "    if case let .media(media, resource) = updatedReference {\n"
     "        if case let .message(messageReference, mediaValue) = media {\n",
     "    // pluma: a track of the Music section (task 144).\n"
     "    if case let .media(media, _) = info.reference, let result = plumaRevalidatedTrackFile(network: network, files: revalidationContext.plumaMusicFiles, media: media.media, resource: resource) {\n"
     "        return result\n"
     "    }\n"
     "    var updatedReference = info.reference\n"
     "    if case let .media(media, resource) = updatedReference {\n"
     "        if case let .message(messageReference, mediaValue) = media {\n"),
    # The version of the capability, read from the params the app declares.
    (NETWORK,
     "    private let appDataDisposable: Disposable\n",
     "    private let appDataDisposable: Disposable\n"
     "    // pluma: the version of pluma_music in the params of initConnection (task 142); nil before the app gave them.\n"
     "    let plumaMusicVersionPromise = ValuePromise<Int32?>(nil, ignoreRepeated: true)\n"
     "    var plumaMusicVersion: Signal<Int32?, NoError> {\n"
     "        return self.plumaMusicVersionPromise.get()\n"
     "    }\n"),
    (NETWORK,
     "            if let currentAppData = syncValue.swap(Data()) {\n",
     "            let plumaInitialAppData = syncValue.with { $0 } // pluma: see plumaMusicVersion\n"
     "            if let currentAppData = syncValue.swap(Data()) {\n"),
    (NETWORK,
     "            launchTimeline?.mark(.networkCreated)\n",
     "            launchTimeline?.mark(.networkCreated)\n"
     "            if let plumaInitialAppData {\n"
     "                network.plumaMusicVersionPromise.set(plumaDeclaredMusicVersion(appData: plumaInitialAppData))\n"
     "            }\n"),
    (NETWORK,
     "                let buffer = Buffer()\n"
     "                value.serialize(buffer, true)\n"
     "                let systemCode = buffer.makeData()\n",
     "                network?.plumaMusicVersionPromise.set(plumaDeclaredMusicVersion(appData: data)) // pluma: see plumaMusicVersion\n"
     "                let buffer = Buffer()\n"
     "                value.serialize(buffer, true)\n"
     "                let systemCode = buffer.makeData()\n"),
    # The section's updates, taken where a pushed group arrives.
    (STATE_MANAGER,
     "        func addUpdateGroups(_ groups: [UpdateGroup]) {\n"
     "            self.queue.async {\n",
     "        // pluma: the Music section's updates and who listens to what (task 142).\n"
     "        private(set) lazy var plumaMusic = PlumaMusicState(queue: self.queue, currentTime: { [network = self.network] in\n"
     "            return network.getApproximateRemoteTimestamp()\n"
     "        }, request: { [postbox = self.postbox, network = self.network] peerIds in\n"
     "            return plumaRequestListening(postbox: postbox, network: network, peerIds: peerIds)\n"
     "        })\n"
     "        \n"
     "        func addUpdateGroups(_ groups: [UpdateGroup]) {\n"
     "            self.queue.async {\n"
     "                self.plumaMusic.receive(groups.flatMap { $0.updates })\n"),
    (STATE_MANAGER,
     "    public func updatedStarGiftAuctionMyState() -> Signal<[Int64: GiftAuctionContext.State.MyState], NoError> {\n"
     "        return self.impl.signalWith { impl, subscriber in\n",
     "    // pluma: what the person listens to now, nil for nothing, as the server's updates say (task 142).\n"
     "    public func plumaListening(peerId: EnginePeer.Id) -> Signal<PlumaUserListening?, NoError> {\n"
     "        return self.impl.signalWith { impl, subscriber in\n"
     "            return impl.plumaMusic.listening(peerId: peerId).start(next: subscriber.putNext, error: subscriber.putError, completed: subscriber.putCompletion)\n"
     "        }\n"
     "    }\n"
     "    \n"
     "    // pluma: the Music section's updates of tracks and of the account's library (task 142).\n"
     "    public func plumaMusicUpdates() -> Signal<[PlumaMusicUpdate], NoError> {\n"
     "        return self.impl.signalWith { impl, subscriber in\n"
     "            return impl.plumaMusic.updates().start(next: subscriber.putNext, error: subscriber.putError, completed: subscriber.putCompletion)\n"
     "        }\n"
     "    }\n"
     "    \n"
     "    public func updatedStarGiftAuctionMyState() -> Signal<[Int64: GiftAuctionContext.State.MyState], NoError> {\n"
     "        return self.impl.signalWith { impl, subscriber in\n"),
    # Messages stored as unsupported, read again when the version grows.
    (TASK_MANAGER,
     "                    tasks.add(managedNotificationSettingsBehaviors(postbox: self.stateManager.postbox).start())\n",
     "                    tasks.add(managedNotificationSettingsBehaviors(postbox: self.stateManager.postbox).start())\n"
     "                    // pluma: messages kept as unsupported by a build with an older pluma_music (task 143).\n"
     "                    tasks.add(managedPlumaUnsupportedMessages(postbox: self.stateManager.postbox, network: self.stateManager.network, accountPeerId: self.stateManager.accountPeerId).start())\n"),
    # The privacy key "what I listen to". Nil: the app does not declare the
    # capability, or the server did not answer; there is no row to show then.
    (PRIVACY_MODEL,
     "    public var savedMusic: SelectivePrivacySettings\n",
     "    public var savedMusic: SelectivePrivacySettings\n"
     "    public var plumaListening: SelectivePrivacySettings? // pluma: who sees what I listen to (task 142)\n"),
    (PRIVACY_MODEL,
     "savedMusic: SelectivePrivacySettings, globalSettings: GlobalPrivacySettings, ",
     "savedMusic: SelectivePrivacySettings, plumaListening: SelectivePrivacySettings?, globalSettings: GlobalPrivacySettings, "),
    (PRIVACY_MODEL,
     "        self.savedMusic = savedMusic\n",
     "        self.savedMusic = savedMusic\n"
     "        self.plumaListening = plumaListening\n"),
    (PRIVACY_MODEL,
     "        if lhs.savedMusic != rhs.savedMusic {\n"
     "            return false\n"
     "        }\n",
     "        if lhs.savedMusic != rhs.savedMusic {\n"
     "            return false\n"
     "        }\n"
     "        if lhs.plumaListening != rhs.plumaListening {\n"
     "            return false\n"
     "        }\n"),
    (PRIVACY_REQUESTS,
     "func _internal_requestAccountPrivacySettings(account: Account) -> Signal<AccountPrivacySettings, NoError> {\n",
     "// pluma: with the rules of \"what I listen to\", asked for apart (plumaRequestListeningPrivacy, task 142).\n"
     "func _internal_requestAccountPrivacySettings(account: Account) -> Signal<AccountPrivacySettings, NoError> {\n"
     "    return combineLatest(requestTelegramAccountPrivacySettings(account: account), plumaRequestListeningPrivacy(account: account))\n"
     "    |> map { settings, plumaListening -> AccountPrivacySettings in\n"
     "        var settings = settings\n"
     "        settings.plumaListening = plumaListening\n"
     "        return settings\n"
     "    }\n"
     "}\n"
     "\n"
     "private func requestTelegramAccountPrivacySettings(account: Account) -> Signal<AccountPrivacySettings, NoError> {\n"),
    (PRIVACY_REQUESTS,
     "                savedMusic: SelectivePrivacySettings(apiRules: savedMusicRules, peers: peerMap),\n",
     "                savedMusic: SelectivePrivacySettings(apiRules: savedMusicRules, peers: peerMap),\n"
     "                plumaListening: nil,\n"),
    (PRIVACY_REQUESTS,
     "    case savedMusic\n",
     "    case savedMusic\n"
     "    case plumaListening // pluma: who sees what I listen to (task 142)\n"),
    (PRIVACY_REQUESTS,
     "                return .inputPrivacyKeySavedMusic\n",
     "                return .inputPrivacyKeySavedMusic\n"
     "            case .plumaListening:\n"
     "                return .inputPrivacyKeyPlumaListening\n"),
)

# --- Music in the chats --------------------------------------------------------
# Tasks 149 to 155 of the server repository: the messages with music and how they
# play, sending from a moment, the picker under the paperclip, what a person
# listens to, the music on the device. The code is in music/ios and music/core;
# these are the places of upstream it is called from.
UPLOADED_CONTENT = "submodules/TelegramCore/Sources/PendingMessages/PendingMessageUploadedContent.swift"
ENQUEUE_MESSAGE = "submodules/TelegramCore/Sources/PendingMessages/EnqueueMessage.swift"

MUSIC_CHAT_CORE_EDITS = (
    # A message with music is sent by the ids of what it has, a track is music for
    # the lists of a chat, and a forward shows the moment it was given at once
    # (tasks 150 and 152).
    (UPLOADED_CONTENT,
     "    } else if let widget = media as? TelegramMediaWidget, let html = widget.html() {\n",
     "    } else if let music = media as? PlumaMusicMedia, peerId.namespace != Namespaces.Peer.SecretChat, let inputMedia = plumaApiInputMedia(music) {\n"
     "        // pluma: a track, an album or a playlist of the Music section (task 150).\n"
     "        return .single(.content(PendingMessageUploadedContentAndReuploadInfo(content: .media(inputMedia, text), reuploadInfo: nil, cacheReferenceKey: nil)))\n"
     "    } else if let widget = media as? TelegramMediaWidget, let html = widget.html() {\n"),
    (STORE_MESSAGE,
     "        } else if let poll = attachment as? TelegramMediaPoll {\n"
     "            tags.insert(.polls)\n"
     "            let _ = poll\n",
     "        } else if let poll = attachment as? TelegramMediaPoll {\n"
     "            tags.insert(.polls)\n"
     "            let _ = poll\n"
     "        } else if attachment is TelegramMediaPlumaTrack { // pluma: a track is in the chat's music (task 150)\n"
     "            tags.insert(.music)\n"),
    (ENQUEUE_MESSAGE,
     "                            return forwardedMediaForLocalEcho(augmentMediaWithReference(.message(message: MessageReference(sourceMessage), media: media)))\n",
     "                            return plumaForwardedMedia(forwardedMediaForLocalEcho(augmentMediaWithReference(.message(message: MessageReference(sourceMessage), media: media))), attributes: attributes) // pluma\n"),
    # The music kept on the device is the account's (task 153).
    (ACCOUNT,
     "    private(set) var mediaReferenceRevalidationContext: MediaReferenceRevalidationContext!\n",
     "    private(set) var mediaReferenceRevalidationContext: MediaReferenceRevalidationContext!\n"
     "    // pluma: the music kept on the device (task 153). Made when it is first asked for, so only by the app: an extension\n"
     "    // that opens the account must not go on with the downloads.\n"
     "    private let plumaMusicOfflineValue = Atomic<PlumaMusicOfflineStore?>(value: nil)\n"
     "    var plumaMusicOffline: PlumaMusicOfflineStore {\n"
     "        return self.plumaMusicOfflineValue.modify { $0 ?? PlumaMusicOfflineStore(account: self) }!\n"
     "    }\n"
     "    // pluma: where the account stopped listening (task 158).\n"
     "    private let plumaMusicPlaceValue = Atomic<PlumaMusicPlaceStore?>(value: nil)\n"
     "    var plumaMusicPlace: PlumaMusicPlaceStore {\n"
     "        return self.plumaMusicPlaceValue.modify { $0 ?? PlumaMusicPlaceStore(account: self) }!\n"
     "    }\n"),
)
MUSIC_CORE_EDITS += MUSIC_CHAT_CORE_EDITS
UPSTREAM_PATHS += tuple(p for p in (API_SCHEME, POSTBOX_CODING, POSTBOX, MESSAGE_TABLE, UPLOADED_CONTENT, ENQUEUE_MESSAGE, ACCOUNT)
                        if p not in UPSTREAM_PATHS)

# The app's side (not the core's).
SHARE_CONTEXT = "submodules/TelegramUI/Components/ShareExtensionContext/Sources/ShareExtensionContext.swift"
NOTIFICATION_CONTENT_CONTEXT = "submodules/TelegramUI/Sources/NotificationContentContext.swift"
NOTIFICATION_SERVICE = "Telegram/NotificationService/Sources/NotificationService.swift"
NOTIFICATION_CONTENT = "Telegram/NotificationContent/NotificationViewController.swift"
SIRI_HANDLER = "Telegram/SiriIntents/IntentHandler.swift"
SHARE_ROOT = "Telegram/Share/ShareRootController.swift"
PRIVACY_CONTROLLER = "submodules/SettingsUI/Sources/Privacy and Security/PrivacyAndSecurityController.swift"
SETTINGS_CONTROLLER = "submodules/SettingsUI/Sources/SettingsController.swift"
MESSAGE_ITEM = "submodules/TelegramUI/Components/Chat/ChatMessageItemImpl/Sources/ChatMessageItemImpl.swift"
BUBBLE_ITEM = "submodules/TelegramUI/Components/Chat/ChatMessageBubbleItemNode/Sources/ChatMessageBubbleItemNode.swift"

ROOT_CONTROLLER = "submodules/TelegramUI/Sources/TelegramRootController.swift"
APPLICATION_CONTEXT = "submodules/TelegramUI/Sources/ApplicationContext.swift"
PLAYER_PROTOCOLS = "submodules/AccountContext/Sources/SharedMediaPlayer.swift"
MEDIA_PLAYER = "submodules/TelegramUI/Sources/SharedMediaPlayer.swift"
OVERLAY_PLAYER = "submodules/TelegramUI/Sources/OverlayAudioPlayerControllerNode.swift"
PHOTO_RESOURCES = "submodules/PhotoResources/Sources/PhotoResources.swift"
MESSAGES_PLAYLIST = "submodules/TelegramUI/Components/MediaManager/PeerMessagesMediaPlaylist/Sources/PeerMessagesMediaPlaylist.swift"
MESSAGES_PLAYLIST_BUILD = "submodules/TelegramUI/Components/MediaManager/PeerMessagesMediaPlaylist/BUILD"
MEDIA_MANAGER_PROTOCOL = "submodules/AccountContext/Sources/MediaManager.swift"
MEDIA_MANAGER = "submodules/TelegramUI/Sources/MediaManager.swift"
OPEN_CHAT_MESSAGE = "submodules/TelegramUI/Sources/OpenChatMessage.swift"
BUBBLE_ITEM_BUILD = "submodules/TelegramUI/Components/Chat/ChatMessageBubbleItemNode/BUILD"
MESSAGE_KIND = "submodules/TelegramStringFormatting/Sources/MessageContentKind.swift"
CHAT_LIST_STRINGS = "submodules/ChatListUI/Sources/Node/ChatListItemStrings.swift"
CHAT_LIST_ITEM = "submodules/ChatListUI/Sources/Node/ChatListItem.swift"
LIST_MESSAGE_ITEM = "submodules/ListMessageItem/Sources/ListMessageItem.swift"
LIST_MESSAGE_FILE = "submodules/ListMessageItem/Sources/ListMessageFileItemNode.swift"
SHARED_CONTEXT = "submodules/TelegramUI/Sources/SharedAccountContext.swift"
SHARE_SCREEN = "submodules/TelegramUI/Components/ShareScreen/Sources/ShareScreen.swift"
SHARE_SCREEN_BUILD = "submodules/TelegramUI/Components/ShareScreen/BUILD"
SHARE_COORDINATOR = "submodules/TelegramUI/Components/ShareScreen/Sources/ShareScreenSendCoordinator.swift"
SHARE_STATE = "submodules/TelegramUI/Components/ShareScreen/Sources/ShareScreenState.swift"
TITLE_ACTIVITY = "submodules/ChatTitleActivityNode/Sources/ChatTitleActivityNode.swift"
TITLE_ACTIVITY_BUILD = "submodules/ChatTitleActivityNode/BUILD"
CHAT_TITLE = "submodules/TelegramUI/Components/ChatTitleView/Sources/ChatTitleComponent.swift"
CHAT_TITLE_BUILD = "submodules/TelegramUI/Components/ChatTitleView/BUILD"
CHAT_LIST_BUILD = "submodules/ChatListUI/BUILD"
CHAT_LIST_TYPING = "submodules/ChatListUI/Sources/Node/ChatListTypingNode.swift"
PROFILE_HEADER = "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoHeaderNode.swift"
PROFILE_SCREEN = "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/Sources/PeerInfoScreen.swift"
PROFILE_SCREEN_BUILD = "submodules/TelegramUI/Components/PeerInfo/PeerInfoScreen/BUILD"
PRIVACY_KINDS = "submodules/AccountContext/Sources/PeerSelectionController.swift"
PRIVACY_SELECTIVE = "submodules/SettingsUI/Sources/Privacy and Security/SelectivePrivacySettingsController.swift"
SETTINGS_BUILD = "submodules/SettingsUI/BUILD"
ATTACH_MENU = "submodules/TelegramUI/Sources/ChatControllerOpenAttachmentMenu.swift"
ATTACH_PANEL = "submodules/AttachmentUI/Sources/AttachmentPanel.swift"
FORWARD_MESSAGES = "submodules/TelegramUI/Sources/ChatControllerForwardMessages.swift"
SHARE_MENU = "submodules/TelegramUI/Sources/ChatControllerOpenMessageShareMenu.swift"
DATA_CONTROLLER = "submodules/SettingsUI/Sources/Data and Storage/DataAndStorageSettingsController.swift"

# (file, old, new, count)
MUSIC_APP_EDITS = (
    # The section's tab, where upstream has News: calls, music, chats,
    # settings; Contacts leave the bar, as they do beside News, and open as a
    # screen (openContacts). The app opens on the chats (task 145).
    (ROOT_CONTROLLER, "import NewsScreen\n", "import NewsScreen\nimport PlumaMusicUI // pluma\n", 1),
    (ROOT_CONTROLLER,
     "    public var newsController: NewsScreen?\n",
     "    public var newsController: NewsScreen?\n"
     "    // pluma: the Music section (task 145). Whether its tab is there is set before the controllers are added or updated.\n"
     "    private var musicController: ViewController?\n"
     "    var showMusicTab: Bool = false\n", 1),
    (ROOT_CONTROLLER,
     "        let newsController = NewsScreen(context: self.context)\n",
     "        let newsController = NewsScreen(context: self.context)\n"
     "        let musicController = PlumaMusic.makeTabController(context: self.context) // pluma\n"
     "        self.musicController = musicController\n", 1),
    (ROOT_CONTROLLER,
     "        if !showNewsTab {\n            controllers.append(contactsController)\n",
     "        if !showNewsTab && !self.showMusicTab { // pluma\n            controllers.append(contactsController)\n", 1),
    (ROOT_CONTROLLER,
     "        if showNewsTab {\n            controllers.append(newsController)\n",
     "        if self.showMusicTab { // pluma\n            controllers.append(musicController)\n        }\n"
     "        if showNewsTab {\n            controllers.append(newsController)\n", 1),
    (ROOT_CONTROLLER,
     "        if !showNewsTab {\n            controllers.append(self.contactsController!)\n",
     "        if !showNewsTab && !self.showMusicTab { // pluma\n            controllers.append(self.contactsController!)\n", 1),
    (ROOT_CONTROLLER,
     "        if showNewsTab, let newsController = self.newsController {\n",
     "        if self.showMusicTab, let musicController = self.musicController { // pluma\n            controllers.append(musicController)\n        }\n"
     "        if showNewsTab, let newsController = self.newsController {\n", 1),
    (APPLICATION_CONTEXT, "import NewsFeedSupport\n", "import NewsFeedSupport\nimport PlumaMusicUI // pluma\n", 1),
    (APPLICATION_CONTEXT,
     "    private var showNewsTabDisposable: Disposable?\n",
     "    private var showNewsTabDisposable: Disposable?\n"
     "    private var showMusicTabDisposable: Disposable? // pluma\n", 1),
    (APPLICATION_CONTEXT,
     "            self.rootController.addRootControllers(showCallsTab: self.showCallsTab, showNewsTab: self.showNewsTab)\n",
     "            self.rootController.showMusicTab = PlumaMusic.isEnabledAtStart(context: context) // pluma\n"
     "            self.rootController.addRootControllers(showCallsTab: self.showCallsTab, showNewsTab: self.showNewsTab)\n", 1),
    (APPLICATION_CONTEXT,
     "        // `news_feed = premium` follows the account's Premium status too: the tab comes and goes with a subscription.\n",
     "        // pluma: the Music tab comes and goes with the server's app config (task 145).\n"
     "        self.showMusicTabDisposable = (PlumaMusic.isEnabled(context: context)\n"
     "        |> deliverOnMainQueue).startStrict(next: { [weak self] value in\n"
     "            guard let self, self.rootController.showMusicTab != value else {\n"
     "                return\n"
     "            }\n"
     "            self.rootController.showMusicTab = value\n"
     "            self.rootController.updateRootControllers(showCallsTab: self.showCallsTab, showNewsTab: self.showNewsTab)\n"
     "        })\n"
     "\n"
     "        // `news_feed = premium` follows the account's Premium status too: the tab comes and goes with a subscription.\n", 1),
    (APPLICATION_CONTEXT,
     "        self.showNewsTabDisposable?.dispose()\n",
     "        self.showNewsTabDisposable?.dispose()\n"
     "        self.showMusicTabDisposable?.dispose() // pluma\n", 1),
    # The app's player: an item that has everything but its sound yet (task
    # 144). Upstream shows such a wait as nothing at all.
    (PLAYER_PROTOCOLS,
     "public func arePlaylistItemsEqual(",
     "/// pluma: an item whose recording the server is still getting ready (task 144 of the server repository): the player\n"
     "/// shows it as loading, with its names, until the item with the sound comes.\n"
     "public protocol SharedMediaPlaylistWaitingItem: SharedMediaPlaylistItem {\n"
     "    /// In seconds.\n"
     "    var duration: Double { get }\n"
     "}\n"
     "\n"
     "public func arePlaylistItemsEqual(", 1),
    (MEDIA_PLAYER,
     "                    } else {\n"
     "                        if state.item != nil || state.loading {\n",
     "                    } else if state.item is SharedMediaPlaylistWaitingItem { // pluma\n"
     "                        strongSelf.plumaUpdateWaitingState()\n"
     "                    } else {\n"
     "                        if state.item != nil || state.loading {\n", 1),
    (MEDIA_PLAYER,
     "                } else {\n"
     "                    self.scheduledPlaybackAction = action\n"
     "                }\n",
     "                } else {\n"
     "                    // pluma: the button of an item that is waited for says what it does once it is there.\n"
     "                    var action = action\n"
     "                    if self.stateValue?.item is SharedMediaPlaylistWaitingItem, case .togglePlayPause = action {\n"
     "                        action = self.plumaPlaysWhenReady ? .pause : .play\n"
     "                    }\n"
     "                    self.scheduledPlaybackAction = action\n"
     "                    self.plumaUpdateWaitingState()\n"
     "                }\n", 1),
    # The clip of a track plays in its place, with the picture for the section's
    # player, and takes over at the same second (PlumaMusicClipPlayback).
    (MEDIA_PLAYER, "import UniversalMediaPlayer\n", "import UniversalMediaPlayer\nimport PlumaMusicPlayback // pluma\n", 1),
    (MEDIA_PLAYER,
     "                if state.item?.playbackData != strongSelf.stateValue?.item?.playbackData {\n",
     "                if state.item?.playbackData != strongSelf.stateValue?.item?.playbackData {\n"
     "                    // pluma: the clip of a track takes over from its sound, and back, where the other one is.\n"
     "                    if strongSelf.scheduledPlaybackAction == nil, case let .item(playbackState)? = strongSelf._playbackStateValue, let takeOver = plumaMusicTakeOver(from: strongSelf.stateValue?.item, to: state.item, status: playbackState.status) {\n"
     "                        strongSelf.scheduledPlaybackAction = takeOver.isPlaying ? .play : .pause\n"
     "                        strongSelf.scheduledStartTime = takeOver.position\n"
     "                    }\n", 1),
    (MEDIA_PLAYER,
     "streamable: playbackData.type == .music ? .conservative : .none, video: false,",
     "streamable: playbackData.type == .music ? .conservative : .none, video: plumaMusicIsClip(item) /* pluma */,", 1),
    (MEDIA_PLAYER,
     "                            case .audio:\n"
     "                                break\n"
     "                            case let .instantVideo(node):\n"
     "                                strongSelf.overlayMediaManager.controller?.addNode(node, customTransition: false)\n",
     "                            case let .audio(player):\n"
     "                                if strongSelf.type == .music, let item = state.item { // pluma\n"
     "                                    PlumaMusicClipPlayback.shared.started(item, player: player)\n"
     "                                }\n"
     "                            case let .instantVideo(node):\n"
     "                                strongSelf.overlayMediaManager.controller?.addNode(node, customTransition: false)\n", 1),
    (MEDIA_PLAYER,
     "    func stop() {\n"
     "        if let playbackItem = self.playbackItem {\n",
     "    // pluma: the state of an item that is waited for (SharedMediaPlaylistWaitingItem).\n"
     "    private var plumaPlaysWhenReady: Bool {\n"
     "        if case .pause? = self.scheduledPlaybackAction {\n"
     "            return false\n"
     "        }\n"
     "        return self.scheduledPlaybackAction != nil\n"
     "    }\n"
     "    \n"
     "    private func plumaUpdateWaitingState() {\n"
     "        guard let state = self.stateValue, let item = state.item as? SharedMediaPlaylistWaitingItem else {\n"
     "            return\n"
     "        }\n"
     "        let playbackStatus: MediaPlayerPlaybackStatus = self.plumaPlaysWhenReady ? .buffering(initial: true, whilePlaying: true, progress: 0.0, display: true) : .paused\n"
     "        let status = MediaPlayerStatus(generationTimestamp: 0.0, duration: item.duration, dimensions: CGSize(), timestamp: self.scheduledStartTime ?? 0.0, baseRate: 1.0, seekId: 0, status: playbackStatus, soundEnabled: true)\n"
     "        self.playbackStateValue.set(.single(.item(SharedMediaPlayerItemPlaybackState(playlistId: self.playlist.id, playlistLocation: self.playlist.location, item: item, previousItem: state.previousItem, nextItem: state.nextItem, status: status, order: state.order, looping: state.looping, playerIndex: self.playerIndex))))\n"
     "    }\n"
     "    \n"
     "    func stop() {\n"
     "        if let playbackItem = self.playbackItem {\n", 1),
    # The big player's list of a queue of the section: a row plays in that
    # queue, whose documents come one by one; and its tracks are not kept in a
    # profile, which holds documents of the account's own.
    (OVERLAY_PLAYER, "import InstantPageUI\n", "import InstantPageUI\nimport PlumaMusicUI // pluma\n", 1),
    (OVERLAY_PLAYER,
     "        openMessageImpl = { [weak self] id in\n",
     "        openMessageImpl = { [weak self] id in\n"
     "            if let strongSelf = self, PlumaMusic.playQueueTrack(context: strongSelf.context, playlistLocation: strongSelf.playlistLocation, messageId: id) { // pluma\n"
     "                return false\n"
     "            }\n", 1),
    (OVERLAY_PLAYER,
     "    private var isSaved: Bool? {\n",
     "    private var isSaved: Bool? {\n"
     "        if PlumaMusic.isTrack(context: self.context, playlistLocation: self.playlistLocation) { // pluma\n"
     "            return nil\n"
     "        }\n", 1),
    # The cover of a track is a photo of the catalog, large enough for the lock
    # screen: upstream takes the picture of a file for a thumbnail and asks the
    # server for a large one by the names.
    (PHOTO_RESOURCES,
     "    } else if let albumArt = albumArt, !albumArt.thumbnailResource.title.isEmpty && !albumArt.thumbnailResource.performer.isEmpty {\n",
     "    } else if let fileReference = fileReference, let cover = largestImageRepresentation(fileReference.media.previewRepresentations), cover.resource is CloudPhotoSizeMediaResource {\n"
     "        // pluma: a track of the Music section (task 144).\n"
     "        immediateArtworkData = Signal { subscriber in\n"
     "            let fetchedDisposable = fetchedMediaResource(mediaBox: postbox.mediaBox, userLocation: .other, userContentType: .image, reference: fileReference.resourceReference(cover.resource)).start()\n"
     "            let dataDisposable = (postbox.mediaBox.resourceData(cover.resource)\n"
     "            |> filter { $0.complete }\n"
     "            |> take(1)).start(next: { data in\n"
     "                subscriber.putNext(Tuple(nil, try? Data(contentsOf: URL(fileURLWithPath: data.path)), true))\n"
     "            }, completed: subscriber.putCompletion)\n"
     "            return ActionDisposable {\n"
     "                fetchedDisposable.dispose()\n"
     "                dataDisposable.dispose()\n"
     "            }\n"
     "        }\n"
     "    } else if let albumArt = albumArt, !albumArt.thumbnailResource.title.isEmpty && !albumArt.thumbnailResource.performer.isEmpty {\n", 1),
    # Upstream's share extension connects without the params, though it is
    # given them (ShareRootController.swift 53): its initConnection would take
    # pluma_music, and pluma_cdn, from every session of the key.
    (SHARE_CONTEXT,
     "                appData: .single(nil),\n",
     "                // pluma: the params of every process of the app, as the server keeps the last ones for the key (task 143).\n"
     "                appData: .single(initializationData.bundleData),\n", 1),
    # The settings the privacy screens build again after a change keep "what I
    # listen to".
    (PRIVACY_CONTROLLER, "savedMusic: value.savedMusic, ", "savedMusic: value.savedMusic, plumaListening: value.plumaListening, ", 14),
    (PRIVACY_CONTROLLER, "savedMusic: updated, ", "savedMusic: updated, plumaListening: value.plumaListening, ", 1),
    (SETTINGS_CONTROLLER, "savedMusic: value.savedMusic, ", "savedMusic: value.savedMusic, plumaListening: value.plumaListening, ", 2),
)

# The section in the chats, and what of it the rest of the app shows (tasks 150
# to 155).
MUSIC_CHAT_EDITS = (
    # The app's player plays the tracks of a chat's messages: a message with a track
    # has no document, so it is asked for when the player comes to it
    # (PlumaMusicMessageTracks, task 150).
    (PLAYER_PROTOCOLS,
     "public protocol SharedMediaPlaylistItemId {\n",
     "/// pluma: an item that may be a track of the Music section, wherever it plays from.\n"
     "public protocol SharedMediaPlaylistTrackItem: SharedMediaPlaylistItem {\n"
     "    var plumaTrack: PlumaMusicTrack? { get }\n"
     "}\n"
     "\n"
     "public protocol SharedMediaPlaylistItemId {\n", 1),
    (MESSAGES_PLAYLIST,
     "import MusicAlbumArtResources\n",
     "import MusicAlbumArtResources\n"
     "import PlumaMusicPlayback // pluma\n", 1),
    (MESSAGES_PLAYLIST_BUILD,
     "        \"//submodules/MusicAlbumArtResources\",\n",
     "        \"//submodules/MusicAlbumArtResources\",\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicPlayback\",\n", 1),
    (MESSAGES_PLAYLIST,
     "public final class MessageMediaPlaylistItem: SharedMediaPlaylistItem {\n",
     "public final class MessageMediaPlaylistItem: SharedMediaPlaylistItem, SharedMediaPlaylistTrackItem { // pluma\n"
     "    public let plumaTrack: PlumaMusicTrack?\n", 1),
    (MESSAGES_PLAYLIST,
     "    public init(message: EngineRawMessage, isSavedMusic: Bool) {\n",
     "    public init(message: EngineRawMessage, isSavedMusic: Bool, plumaTrack: PlumaMusicTrack? = nil) {\n"
     "        self.plumaTrack = plumaTrack\n", 1),
    (MESSAGES_PLAYLIST,
     "    private func updateState() {\n"
     "        var isSavedMusic = false\n",
     "    // pluma: the tracks of the Music section among the messages (task 150).\n"
     "    private lazy var plumaTracks = PlumaMusicMessageTracks(context: self.context, changed: { [weak self] in\n"
     "        self?.updateState()\n"
     "    }, failed: { [weak self] goesOn in\n"
     "        if goesOn {\n"
     "            self?.control(.next)\n"
     "        } else {\n"
     "            self?.currentItemDisappeared?()\n"
     "        }\n"
     "    })\n"
     "    \n"
     "    private func plumaItem(_ item: MessageMediaPlaylistItem?) -> SharedMediaPlaylistItem? {\n"
     "        guard let item, let track = item.message.plumaTrackMedia?.track else {\n"
     "            return item\n"
     "        }\n"
     "        let result = MessageMediaPlaylistItem(message: self.plumaTracks.message(item.message), isSavedMusic: item.isSavedMusic, plumaTrack: track)\n"
     "        return self.plumaTracks.isWaiting(item.message) ? PlumaMusicWaitingItem(message: item.message, track: track, displayData: result.displayData) : result\n"
     "    }\n"
     "    \n"
     "    private func updateState() {\n"
     "        var isSavedMusic = false\n", 1),
    (MESSAGES_PLAYLIST,
     "        self.stateValue.set(.single(SharedMediaPlaylistState(loading: self.loadingItem, playedToEnd: self.playedToEnd, item: item, nextItem: nextItem, previousItem: previousItem, order: self.order, looping: self.looping)))\n",
     "        // pluma: \"next\" goes to an earlier message, but in the reversed order.\n"
     "        let plumaIsWaiting = self.loadingItem ? false : self.plumaTracks.update(current: item?.message, next: (self.order == .reversed ? nextItem : previousItem)?.message)\n"
     "        self.stateValue.set(.single(SharedMediaPlaylistState(loading: self.loadingItem || plumaIsWaiting, playedToEnd: self.playedToEnd, item: self.plumaItem(item), nextItem: self.plumaItem(nextItem), previousItem: self.plumaItem(previousItem), order: self.order, looping: self.looping)))\n", 1),
    (OPEN_CHAT_MESSAGE,
     "    var story: TelegramMediaStory?\n"
     "    for media in params.message.media {\n",
     "    if PlumaMusic.openMessage(params) { // pluma\n"
     "        return true\n"
     "    }\n"
     "    var story: TelegramMediaStory?\n"
     "    for media in params.message.media {\n", 1),
    (OPEN_CHAT_MESSAGE,
     "import PeerMessagesMediaPlaylist\n",
     "import PeerMessagesMediaPlaylist\n"
     "import PlumaMusicUI // pluma\n", 1),
    (CHAT_CONTROLLER,
     "            for media in message.media {\n"
     "                if media is TelegramMediaMap {\n"
     "                    if !displayVoiceMessageDiscardAlert() {\n"
     "                        return false\n"
     "                    }\n"
     "                    isLocation = true\n"
     "                }\n",
     "            for media in message.media {\n"
     "                if media is TelegramMediaMap {\n"
     "                    if !displayVoiceMessageDiscardAlert() {\n"
     "                        return false\n"
     "                    }\n"
     "                    isLocation = true\n"
     "                }\n"
     "                if media is TelegramMediaPlumaTrack, !displayVoiceMessageDiscardAlert() { // pluma\n"
     "                    return false\n"
     "                }\n", 1),
    # What played before a track was tried for its moment is put back at its place,
    # paused if it was (task 152).
    (MEDIA_MANAGER_PROTOCOL,
     "    func playlistControl(_ control: SharedMediaPlayerControlAction, type: MediaManagerPlayerType?)\n",
     "    func playlistControl(_ control: SharedMediaPlayerControlAction, type: MediaManagerPlayerType?)\n"
     "    \n"
     "    /// pluma: what the music player goes through now, and the same put back later at its place (task 152).\n"
     "    var plumaMusicPlaylist: SharedMediaPlaylist? { get }\n"
     "    func plumaRestoreMusic(_ playlist: (AccountContext, SharedMediaPlaylist), position: Double, isPlaying: Bool)\n", 1),
    (MEDIA_MANAGER,
     "    public func playlistControl(_ control: SharedMediaPlayerControlAction, type: MediaManagerPlayerType?) {\n",
     "    // pluma: see MediaManager. The playlist whose player begins paused.\n"
     "    private weak var plumaPausedPlaylist: SharedMediaPlaylist?\n"
     "    \n"
     "    public var plumaMusicPlaylist: SharedMediaPlaylist? {\n"
     "        return self.musicMediaPlayer?.playlist\n"
     "    }\n"
     "    \n"
     "    public func plumaRestoreMusic(_ playlist: (AccountContext, SharedMediaPlaylist), position: Double, isPlaying: Bool) {\n"
     "        self.plumaPausedPlaylist = isPlaying ? nil : playlist.1\n"
     "        self.setPlaylist(playlist, type: .music, control: .seek(position))\n"
     "        if let current = self.musicMediaPlayer?.playlist, current === playlist.1 {\n"
     "            // It has not been replaced yet: only its place is to be found again.\n"
     "            self.plumaPausedPlaylist = nil\n"
     "            self.playlistControl(.playback(isPlaying ? .play : .pause), type: .music)\n"
     "        }\n"
     "    }\n"
     "    \n"
     "    public func playlistControl(_ control: SharedMediaPlayerControlAction, type: MediaManagerPlayerType?) {\n", 1),
    (MEDIA_MANAGER,
     "                                strongSelf.musicMediaPlayer?.control(control)\n"
     "                                strongSelf.musicMediaPlayer?.control(.playback(.play))\n",
     "                                strongSelf.musicMediaPlayer?.control(control)\n"
     "                                strongSelf.musicMediaPlayer?.control(.playback(strongSelf.plumaPausedPlaylist === playlist ? .pause : .play)) // pluma\n"
     "                                strongSelf.plumaPausedPlaylist = nil\n", 1),
    (MEDIA_PLAYER,
     "                                case .pause:\n"
     "                                    playbackItem.pause()\n"
     "                                case .togglePlayPause:\n"
     "                                    playbackItem.togglePlayPause()\n"
     "                            }\n"
     "                        }\n",
     "                                case .pause:\n"
     "                                    if let scheduledStartTime { // pluma: a paused track keeps the place it is given\n"
     "                                        playbackItem.seek(scheduledStartTime)\n"
     "                                    }\n"
     "                                    playbackItem.pause()\n"
     "                                case .togglePlayPause:\n"
     "                                    playbackItem.togglePlayPause()\n"
     "                            }\n"
     "                        }\n", 1),
    # The bubbles of a track, of an album and of a playlist, and what a message of
    # theirs is called where only its text shows (task 150).
    (BUBBLE_ITEM,
     "import ChatMessageUnsupportedBubbleContentNode\n",
     "import ChatMessageUnsupportedBubbleContentNode\n"
     "import PlumaMusicMessage // pluma\n", 1),
    (BUBBLE_ITEM_BUILD,
     "        \"//submodules/TelegramUI/Components/Chat/ChatMessageUnsupportedBubbleContentNode\",\n",
     "        \"//submodules/TelegramUI/Components/Chat/ChatMessageUnsupportedBubbleContentNode\",\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicMessage\",\n", 1),
    (BUBBLE_ITEM,
     "            } else if let _ = media as? TelegramMediaUnsupported {\n",
     "            } else if media is TelegramMediaPlumaTrack { // pluma\n"
     "                result.append((message, ChatMessagePlumaTrackBubbleContentNode.self, itemAttributes, BubbleItemAttributes(isAttachment: false, neighborType: .text, neighborSpacing: .default)))\n"
     "                needReactions = false\n"
     "            } else if media is PlumaMusicMedia {\n"
     "                result.append((message, ChatMessagePlumaCollectionBubbleContentNode.self, itemAttributes, BubbleItemAttributes(isAttachment: false, neighborType: .text, neighborSpacing: .default)))\n"
     "                needReactions = false\n"
     "            } else if let _ = media as? TelegramMediaUnsupported {\n", 1),
    (MESSAGE_KIND,
     "    case let .webpage(webpage):\n"
     "        if let message, message.text.isEmpty, case let .Loaded(content) = webpage.content {\n",
     "    case let .custom(media) where media is PlumaMusicMedia: // pluma\n"
     "        return .file(plumaMusicMessageText(media, album: strings?.Pluma_Music_Album, playlist: strings?.Pluma_Music_Playlist))\n"
     "    case let .webpage(webpage):\n"
     "        if let message, message.text.isEmpty, case let .Loaded(content) = webpage.content {\n", 1),
    (CHAT_LIST_STRINGS,
     "                    case let todo as TelegramMediaTodo:\n"
     "                        richTextPreview = nil\n"
     "                        messageText = todo.text\n",
     "                    case let music as PlumaMusicMedia: // pluma\n"
     "                        if message.text.isEmpty {\n"
     "                            richTextPreview = nil\n"
     "                            messageText = plumaMusicMessageText(music, album: strings.Pluma_Music_Album, playlist: strings.Pluma_Music_Playlist)\n"
     "                        }\n"
     "                    case let todo as TelegramMediaTodo:\n"
     "                        richTextPreview = nil\n"
     "                        messageText = todo.text\n", 1),
    (CHAT_LIST_ITEM,
     "                                    } else if let _ = media as? TelegramMediaPoll {\n"
     "                                        messageTypeIcon = .poll\n",
     "                                    } else if media is PlumaMusicMedia { // pluma\n"
     "                                        messageTypeIcon = .audio\n"
     "                                    } else if let _ = media as? TelegramMediaPoll {\n"
     "                                        messageTypeIcon = .poll\n", 1),
    # A track stands in the lists of a chat's music as a music file does; it has
    # nothing to download by itself (task 150).
    (LIST_MESSAGE_ITEM,
     "        self.message = message\n"
     "        self.translateToLanguage",
     "        self.message = message?.withPlumaTrackAsFile() // pluma\n"
     "        self.translateToLanguage", 1),
    (LIST_MESSAGE_FILE,
     "                                            return FileMediaResourceStatus(mediaStatus: .fetchStatus(.Local), fetchStatus: status.fetchStatus)\n"
     "                                        }\n"
     "                                    case .playbackStatus:\n"
     "                                        return status\n",
     "                                            return FileMediaResourceStatus(mediaStatus: .fetchStatus(.Local), fetchStatus: file.resource is EmptyMediaResource ? .Local : status.fetchStatus) // pluma\n"
     "                                        }\n"
     "                                    case .playbackStatus:\n"
     "                                        return file.resource is EmptyMediaResource ? FileMediaResourceStatus(mediaStatus: status.mediaStatus, fetchStatus: .Local) : status // pluma\n", 1),
    # The section's full player stands where the app's does (task 149).
    (SHARED_CONTEXT,
     "        return OverlayAudioPlayerControllerImpl(context: context, chatLocation: chatLocation, type: type, initialMessageId: initialMessageId, initialOrder: initialOrder, playlistLocation: playlistLocation, parentNavigationController: parentNavigationController)\n",
     "        if let player = PlumaMusic.makePlayer(context: context, type: type, parentNavigationController: parentNavigationController) { // pluma\n"
     "            return player\n"
     "        }\n"
     "        return OverlayAudioPlayerControllerImpl(context: context, chatLocation: chatLocation, type: type, initialMessageId: initialMessageId, initialOrder: initialOrder, playlistLocation: playlistLocation, parentNavigationController: parentNavigationController)\n", 1),
    (SHARED_CONTEXT,
     "import ProfileScreen\n",
     "import ProfileScreen\n"
     "import PlumaMusicUI // pluma\n", 1),
    # The app's window "Share" sends a track from a moment: the player's line in the
    # place of upstream's "Start at" of a video (PlumaMusicMoment, task 152).
    (SHARE_SCREEN_BUILD,
     "        \"//submodules/TelegramUI/Components/AuthConfirmationScreen\",\n",
     "        \"//submodules/TelegramUI/Components/AuthConfirmationScreen\",\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicUI\",\n", 1),
    (SHARE_SCREEN,
     "import AuthConfirmationScreen\n",
     "import AuthConfirmationScreen\n"
     "import PlumaMusicUI // pluma\n", 1),
    (SHARE_SCREEN,
     "    fileprivate private(set) var startAtTimestampEnabled = false\n",
     "    fileprivate private(set) var startAtTimestampEnabled = false\n"
     "    // pluma: the moment a track is sent with; nil for anything else (task 152).\n"
     "    fileprivate private(set) lazy var plumaMoment: PlumaMusicMoment? = {\n"
     "        switch self.subject {\n"
     "        case let .media(reference):\n"
     "            return (reference.media as? TelegramMediaPlumaTrack).flatMap { PlumaMusicMoment(context: self.context, media: $0) }\n"
     "        case let .messages(messages) where messages.count == 1:\n"
     "            return messages.first?.plumaTrackMedia.flatMap { PlumaMusicMoment(context: self.context, media: $0) }\n"
     "        default:\n"
     "            return nil\n"
     "        }\n"
     "    }()\n", 1),
    (SHARE_SCREEN,
     "        self.sender.mediaStartTimestamp = self.effectiveStartTimestamp\n"
     "    }\n"
     "\n"
     "    private func refreshComponent() {\n",
     "        self.sender.mediaStartTimestamp = self.effectiveStartTimestamp\n"
     "        self.sender.plumaMoment = self.plumaMoment // pluma\n"
     "    }\n"
     "\n"
     "    private func refreshComponent() {\n", 1),
    (SHARE_SCREEN,
     "            if let startAtTitle = hostScreen?.startAtTitle {\n",
     "            if let moment = hostScreen?.plumaMoment { // pluma\n"
     "                bottomAccessory = AnyComponentWithIdentity(id: \"plumaMoment\", component: AnyComponent(PlumaMusicMomentComponent(moment: moment, theme: theme, strings: strings, sizeChanged: { [weak state] in\n"
     "                    state?.updated(transition: .spring(duration: 0.35))\n"
     "                })))\n"
     "            } else if let startAtTitle = hostScreen?.startAtTitle {\n", 1),
    (SHARE_SCREEN,
     "!model.isSearching && hostScreen?.startAtTitle != nil ? 60.0 : 0.0,",
     "!model.isSearching && bottomAccessory != nil ? (hostScreen?.plumaMoment?.isLineShown == true ? 110.0 : 60.0) : 0.0, // pluma", 1),
    (SHARE_SCREEN,
     "            self.didNotifyDismiss = true\n"
     "            self.dismissed?()\n",
     "            self.didNotifyDismiss = true\n"
     "            self.plumaMoment?.finish() // pluma\n"
     "            self.dismissed?()\n", 1),
    (SHARE_COORDINATOR,
     "    var mediaStartTimestamp: Int32?\n",
     "    var mediaStartTimestamp: Int32?\n"
     "    var plumaMoment: PlumaMusicMoment? // pluma: see ShareScreen\n"
     "    \n"
     "    /// pluma: a track goes with the moment chosen in the window. A message whose moment is another one now is forwarded with\n"
     "    /// it, and with zero when it goes without any: a forward that names none keeps the one it has.\n"
     "    private var plumaOutgoing: (subject: ShareScreen.Subject, startTimestamp: Int32?) {\n"
     "        guard let moment = self.plumaMoment else {\n"
     "            return (self.subject, self.mediaStartTimestamp)\n"
     "        }\n"
     "        if case let .messages(messages) = self.subject, let message = messages.first {\n"
     "            if !moment.isChanged {\n"
     "                return (self.subject, nil)\n"
     "            }\n"
     "            return (.media(.message(message: MessageReference(message), media: moment.outgoingMedia)), moment.startTimestamp ?? 0)\n"
     "        }\n"
     "        return (.media(.standalone(media: moment.outgoingMedia)), nil)\n"
     "    }\n", 1),
    (SHARE_COORDINATOR,
     "import AlertComponent\n",
     "import AlertComponent\n"
     "import PlumaMusicUI // pluma\n", 1),
    (SHARE_COORDINATOR,
     "            let messages = Self.outgoingMessages(subject: self.subject, peerId: peer.id, threadId: topics[peer.id], caption: caption, stars: stars[peer.id], silently: self.silently, hidesSenderNames: self.hidesSenderNames, mediaStartTimestamp: self.mediaStartTimestamp, correlationIds: &correlationIds)\n",
     "            let outgoing = self.plumaOutgoing // pluma\n"
     "            let messages = Self.outgoingMessages(subject: outgoing.subject, peerId: peer.id, threadId: topics[peer.id], caption: caption, stars: stars[peer.id], silently: self.silently, hidesSenderNames: self.hidesSenderNames, mediaStartTimestamp: outgoing.startTimestamp, correlationIds: &correlationIds)\n", 1),
    (SHARE_COORDINATOR,
     "            if reference.media is TelegramMediaImage { return banned(.banSendPhotos) }\n",
     "            if reference.media is TelegramMediaImage { return banned(.banSendPhotos) }\n"
     "            if reference.media is PlumaMusicMedia { return peer.id.namespace == Namespaces.Peer.SecretChat || banned(.banSendMusic) } // pluma\n", 1),
    (SHARE_COORDINATOR,
     "                    if media is TelegramMediaImage && banned(.banSendPhotos) { return true }\n",
     "                    if media is TelegramMediaImage && banned(.banSendPhotos) { return true }\n"
     "                    if media is PlumaMusicMedia && (peer.id.namespace == Namespaces.Peer.SecretChat || banned(.banSendMusic)) { return true } // pluma\n", 1),
    (SHARE_STATE,
     "    init(context: AccountContext) {\n"
     "        self.context = context\n"
     "        self.accountPeerDisposable",
     "    /// pluma: music does not go to secret chats (task 152).\n"
     "    private let plumaHidesSecretChats: Bool\n"
     "    \n"
     "    init(context: AccountContext, plumaHidesSecretChats: Bool = false) {\n"
     "        self.plumaHidesSecretChats = plumaHidesSecretChats\n"
     "        self.context = context\n"
     "        self.accountPeerDisposable", 1),
    (SHARE_STATE,
     "            return seen.insert(peer.id).inserted && (isCommunity || canSendMessagesToPeer(peer)) &&",
     "            if self.plumaHidesSecretChats, case .secretChat = peer { return false } // pluma\n"
     "            return seen.insert(peer.id).inserted && (isCommunity || canSendMessagesToPeer(peer)) &&", 1),
    (SHARE_SCREEN,
     "        self.model = ShareScreenState(context: context)\n",
     "        self.model = ShareScreenState(context: context, plumaHidesSecretChats: ShareScreen.plumaIsMusic(subject)) // pluma\n", 1),
    (SHARE_SCREEN,
     "    fileprivate var startAtTitle: String? {\n",
     "    // pluma: a track, an album or a playlist of the Music section, or messages with them.\n"
     "    private static func plumaIsMusic(_ subject: Subject) -> Bool {\n"
     "        switch subject {\n"
     "        case let .media(reference):\n"
     "            return reference.media is PlumaMusicMedia\n"
     "        case let .messages(messages):\n"
     "            return messages.contains(where: { $0.media.contains(where: { $0 is PlumaMusicMedia }) })\n"
     "        default:\n"
     "            return false\n"
     "        }\n"
     "    }\n"
     "    \n"
     "    fileprivate var startAtTitle: String? {\n", 1),
    # What a person listens to (task 154): the line under the name in a chat, in the
    # place of "online"; the mark in the list of chats; the strip of the profile.
    (TITLE_ACTIVITY,
     "    case interactingWithEmoji(NSAttributedString, UIColor)\n"
     "    \n",
     "    case plumaListening(NSAttributedString, UIColor) // pluma: the person listens to music (task 154)\n"
     "    case interactingWithEmoji(NSAttributedString, UIColor)\n"
     "    \n", 1),
    (TITLE_ACTIVITY,
     "            case let .interactingWithEmoji(text, _):\n"
     "                return ChatTitleActivityContentNode(text: text)\n",
     "            case let .plumaListening(text, color):\n"
     "                return PlumaListeningActivityContentNode(text: text, color: color)\n"
     "            case let .interactingWithEmoji(text, _):\n"
     "                return ChatTitleActivityContentNode(text: text)\n", 1),
    (TITLE_ACTIVITY,
     "public class ChatTitleActivityNode: ASDisplayNode {\n",
     "/// pluma: \"listening to …\" after the bars of the music.\n"
     "private final class PlumaListeningActivityContentNode: ChatTitleActivityContentNode {\n"
     "    private let bars: PlumaMusicListeningBars\n"
     "    \n"
     "    init(text: NSAttributedString, color: UIColor) {\n"
     "        self.bars = PlumaMusicListeningBars(frame: CGRect())\n"
     "        self.bars.color = color\n"
     "        super.init(text: text)\n"
     "    }\n"
     "    \n"
     "    override func didLoad() {\n"
     "        super.didLoad()\n"
     "        self.view.addSubview(self.bars)\n"
     "    }\n"
     "    \n"
     "    override func updateLayout(_ constrainedSize: CGSize, offset: CGFloat, alignment: NSTextAlignment) -> CGSize {\n"
     "        let barsSize = PlumaMusicListeningBars.size\n"
     "        let inset = barsSize.width + 4.0\n"
     "        let size = self.textNode.updateLayout(CGSize(width: max(1.0, constrainedSize.width - inset), height: constrainedSize.height))\n"
     "        let width = size.width + inset\n"
     "        let x: CGFloat\n"
     "        if case .center = alignment {\n"
     "            x = floorToScreenPixels(-width / 2.0)\n"
     "        } else {\n"
     "            x = 3.0\n"
     "        }\n"
     "        self.bars.frame = CGRect(origin: CGPoint(x: x, y: floorToScreenPixels((size.height - barsSize.height) / 2.0) + offset), size: barsSize)\n"
     "        self.textNode.frame = CGRect(origin: CGPoint(x: x + inset, y: offset), size: size)\n"
     "        return CGSize(width: width, height: size.height)\n"
     "    }\n"
     "}\n"
     "\n"
     "public class ChatTitleActivityNode: ASDisplayNode {\n", 1),
    (TITLE_ACTIVITY,
     "import Display\n",
     "import Display\n"
     "import PlumaMusicListening // pluma\n", 1),
    (TITLE_ACTIVITY_BUILD,
     "        \"//submodules/LegacyComponents:LegacyComponents\",\n",
     "        \"//submodules/LegacyComponents:LegacyComponents\",\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicListening\",\n", 1),
    (CHAT_TITLE,
     "let .playingGame(_, color), let .choosingSticker(_, color):\n"
     "        return color\n",
     "let .playingGame(_, color), let .choosingSticker(_, color), let .plumaListening(_, color): // pluma\n"
     "        return color\n", 1),
    (CHAT_TITLE,
     "import NewsFeedSupport\n",
     "import NewsFeedSupport\n"
     "import PlumaMusicListening // pluma\n", 1),
    (CHAT_TITLE_BUILD,
     "        \"//submodules/ChatTitleActivityNode\",\n",
     "        \"//submodules/ChatTitleActivityNode\",\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicListening\",\n", 1),
    (CHAT_TITLE,
     "        private let agentSettingsDisposable = MetaDisposable()\n",
     "        private let agentSettingsDisposable = MetaDisposable()\n"
     "        // pluma: what the person listens to (task 154).\n"
     "        private lazy var plumaListener = PlumaMusicListener(changed: { [weak self] in\n"
     "            self?.state?.updated(transition: .spring(duration: 0.4))\n"
     "        })\n", 1),
    (CHAT_TITLE,
     "                                    state = .info(attributedString, activity ? .online : .lastSeenTime)\n",
     "                                    state = .info(attributedString, activity ? .online : .lastSeenTime)\n"
     "                                    // pluma: in the place of \"online\", as \"typing\" is.\n"
     "                                    self.plumaListener.update(engine: component.context.engine, peerId: user.id)\n"
     "                                    if let track = self.plumaListener.track {\n"
     "                                        let color = component.theme.rootController.navigationBar.accentTextColor\n"
     "                                        state = .plumaListening(NSAttributedString(string: plumaMusicListeningText(track, strings: component.strings), font: subtitleFont, textColor: color), color)\n"
     "                                    }\n", 1),
    (CHAT_LIST_ITEM,
     "    var verifiedIconView: ComponentHostView<Empty>?\n",
     "    var verifiedIconView: ComponentHostView<Empty>?\n"
     "    // pluma: the mark of a person who listens to music (task 154).\n"
     "    private lazy var plumaListeningMark = PlumaMusicListeningMark(changed: { [weak self] in\n"
     "        if let strongSelf = self, let layoutParams = strongSelf.layoutParams {\n"
     "            let (_, apply) = strongSelf.asyncLayout()(layoutParams.0, layoutParams.6, layoutParams.1, layoutParams.2, layoutParams.3, layoutParams.4, layoutParams.5)\n"
     "            let _ = apply(false, false)\n"
     "        }\n"
     "    })\n", 1),
    (CHAT_LIST_ITEM,
     "        let makeActionButtonTitleNodeLayout = TextNode.asyncLayout(self.actionButtonTitleNode)\n",
     "        let makeActionButtonTitleNodeLayout = TextNode.asyncLayout(self.actionButtonTitleNode)\n"
     "        let plumaIsListening = self.plumaListeningMark.isListening // pluma\n", 1),
    (CHAT_LIST_ITEM,
     "            var titleLeftOffset: CGFloat = 0.0\n"
     "            if let currentVerifiedIconContent {\n",
     "            if plumaIsListening { // pluma\n"
     "                titleIconsWidth += (titleIconsWidth.isZero ? 4.0 : 0.0) + PlumaMusicListeningMark.width\n"
     "            }\n"
     "            var titleLeftOffset: CGFloat = 0.0\n"
     "            if let currentVerifiedIconContent {\n", 1),
    (CHAT_LIST_ITEM,
     "                    if let currentStatusIconContent {\n"
     "                        let statusIconView: ComponentHostView<Empty>\n",
     "                    // pluma: the person of the row; a row of a group, a channel or one's own chat has no such mark.\n"
     "                    var plumaPeerId: EnginePeer.Id?\n"
     "                    if case let .peer(peerData) = item.content, peerData.customMessageListData == nil, case let .chat(itemPeer) = contentPeer, case let .user(user)? = itemPeer.peer, user.botInfo == nil, user.id != item.context.account.peerId {\n"
     "                        plumaPeerId = user.id\n"
     "                    }\n"
     "                    strongSelf.plumaListeningMark.update(engine: item.context.engine, peerId: plumaPeerId)\n"
     "                    let plumaShowsMark = plumaIsListening && plumaPeerId != nil\n"
     "                    strongSelf.plumaListeningMark.layout(in: strongSelf.mainContentContainerNode.view, isShown: plumaShowsMark, x: nextTitleIconOrigin + 1.0, midY: titleFrame.maxY - lastLineRect.height * 0.5, color: item.presentationData.theme.list.itemAccentColor)\n"
     "                    if plumaShowsMark {\n"
     "                        nextTitleIconOrigin += PlumaMusicListeningMark.width\n"
     "                    }\n"
     "                    if let currentStatusIconContent {\n"
     "                        let statusIconView: ComponentHostView<Empty>\n", 1),
    (CHAT_LIST_ITEM,
     "import GlassBackgroundComponent\n",
     "import GlassBackgroundComponent\n"
     "import PlumaMusicListening // pluma\n", 1),
    (CHAT_LIST_BUILD,
     "        \"//submodules/ChatTitleActivityNode:ChatTitleActivityNode\",\n",
     "        \"//submodules/ChatTitleActivityNode:ChatTitleActivityNode\",\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicListening\",\n", 1),
    (PROFILE_HEADER,
     "            return nil\n"
     "        }\n"
     "        let list = screenData.savedMusicState.map {",
     "            return nil\n"
     "        }\n"
     "        if let track = self.plumaListeningTrack(peer: peer) { // pluma\n"
     "            return track.placeholderFile\n"
     "        }\n"
     "        let list = screenData.savedMusicState.map {", 1),
    (PROFILE_HEADER,
     "    /// The track the music strip shows for `peer` and `screenData` (`peerInfoProfileMusic`): none on Settings and on the\n",
     "    // pluma: what the person listens to now; the strip shows it before the music they keep in the profile (task 154).\n"
     "    private var plumaListeningPeerId: EnginePeer.Id?\n"
     "    private(set) var plumaListeningTrack: PlumaMusicTrack?\n"
     "    private let plumaListeningDisposable = MetaDisposable()\n"
     "    \n"
     "    private func plumaListeningTrack(peer: EnginePeer) -> PlumaMusicTrack? {\n"
     "        if self.plumaListeningPeerId != peer.id, case .user = peer {\n"
     "            self.plumaListeningPeerId = peer.id\n"
     "            self.plumaListeningTrack = nil\n"
     "            self.plumaListeningDisposable.set((PlumaMusic.listening(context: self.context, peerId: peer.id)\n"
     "            |> deliverOnMainQueue).startStrict(next: { [weak self] track in\n"
     "                guard let self, self.plumaListeningTrack != track else {\n"
     "                    return\n"
     "                }\n"
     "                self.plumaListeningTrack = track\n"
     "                Queue.mainQueue().justDispatch { [weak self] in\n"
     "                    self?.requestUpdateLayout?(true)\n"
     "                }\n"
     "            }))\n"
     "        }\n"
     "        return self.plumaListeningTrack\n"
     "    }\n"
     "    \n"
     "    /// The track the music strip shows for `peer` and `screenData` (`peerInfoProfileMusic`): none on Settings and on the\n", 1),
    (PROFILE_HEADER,
     "                                        component: AnyComponent(BundleIconComponent(name: \"Media Editor/SmallAudio\", tintColor: isOverlay ? .white : presentationData.theme.list.itemAccentColor))\n",
     "                                        component: self.plumaListeningTrack != nil ? AnyComponent(PlumaMusicListeningBarsComponent(color: isOverlay ? .white : presentationData.theme.list.itemAccentColor)) : AnyComponent(BundleIconComponent(name: \"Media Editor/SmallAudio\", tintColor: isOverlay ? .white : presentationData.theme.list.itemAccentColor)) // pluma\n", 1),
    (PROFILE_HEADER,
     "                            accessibility: ComponentAccessibility(label: musicString.string.trimmingCharacters(in: .whitespacesAndNewlines),",
     "                            accessibility: ComponentAccessibility(label: self.plumaListeningTrack.flatMap { plumaMusicListeningText($0, strings: presentationData.strings) } ?? musicString.string.trimmingCharacters(in: .whitespacesAndNewlines),", 1),
    (PROFILE_HEADER,
     "import PeerInfoPaneNode\n",
     "import PeerInfoPaneNode\n"
     "import PlumaMusicUI // pluma\n"
     "import PlumaMusicListening\n", 1),
    (PROFILE_SCREEN_BUILD,
     "    deps = [\n",
     "    deps = [\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicUI\",\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicListening\",\n", 1),
    (PROFILE_SCREEN,
     "import PeerInfoPaneNode\n",
     "import PeerInfoPaneNode\n"
     "import PlumaMusicUI // pluma\n", 1),
    (PROFILE_SCREEN,
     "    private func displaySavedMusic() {\n",
     "    private func displaySavedMusic() {\n"
     "        if let track = self.headerNode.plumaListeningTrack { // pluma: what the person listens to plays here too\n"
     "            PlumaMusic.play(context: self.context, track: track)\n"
     "            return\n"
     "        }\n", 1),
    # The privacy of what I listen to, a setting of its own beside the music of the
    # profile (task 154).
    (PRIVACY_KINDS,
     "    case savedMusic\n"
     "    case giftsAutoSave\n",
     "    case savedMusic\n"
     "    case giftsAutoSave\n"
     "    case plumaListening // pluma: what I listen to (task 154)\n", 1),
    (PRIVACY_SELECTIVE,
     "        case .giftsAutoSave:\n"
     "            settingTitle = presentationData.strings.Privacy_Gifts_WhoCanSeeMyBio\n",
     "        case .plumaListening: // pluma\n"
     "            settingTitle = presentationData.strings.Pluma_Music_ListeningPrivacyWho.uppercased()\n"
     "            settingInfoText = presentationData.strings.Pluma_Music_ListeningPrivacyText\n"
     "            disableForText = presentationData.strings.PrivacyLastSeenSettings_NeverShareWith\n"
     "            enableForText = presentationData.strings.PrivacyLastSeenSettings_AlwaysShareWith\n"
     "        case .giftsAutoSave:\n"
     "            settingTitle = presentationData.strings.Privacy_Gifts_WhoCanSeeMyBio\n", 1),
    (PRIVACY_SELECTIVE,
     "                case .giftsAutoSave:\n"
     "                    title = strings.Privacy_Gifts_AlwaysAllow_Title\n",
     "                case .plumaListening: // pluma\n"
     "                    title = strings.PrivacyLastSeenSettings_AlwaysShareWith_Title\n"
     "                case .giftsAutoSave:\n"
     "                    title = strings.Privacy_Gifts_AlwaysAllow_Title\n", 1),
    (PRIVACY_SELECTIVE,
     "                case .giftsAutoSave:\n"
     "                    title = strings.Privacy_Gifts_NeverAllow_Title\n",
     "                case .plumaListening: // pluma\n"
     "                    title = strings.PrivacyLastSeenSettings_NeverShareWith_Title\n"
     "                case .giftsAutoSave:\n"
     "                    title = strings.Privacy_Gifts_NeverAllow_Title\n", 1),
    (PRIVACY_SELECTIVE,
     "        case .giftsAutoSave:\n"
     "            title = presentationData.strings.Privacy_Gifts\n",
     "        case .plumaListening: // pluma\n"
     "            title = presentationData.strings.Pluma_Music_ListeningPrivacy\n"
     "        case .giftsAutoSave:\n"
     "            title = presentationData.strings.Privacy_Gifts\n", 1),
    (PRIVACY_SELECTIVE,
     "            case .giftsAutoSave:\n"
     "                type = .giftsAutoSave\n",
     "            case .plumaListening: // pluma\n"
     "                type = .plumaListening\n"
     "            case .giftsAutoSave:\n"
     "                type = .giftsAutoSave\n", 1),
    (SETTINGS_SEARCH,
     "            case .giftsAutoSave:\n"
     "                current = info.giftsAutoSave\n",
     "            case .plumaListening: // pluma: no answer of the server, no screen\n"
     "                guard let settings = info.plumaListening else {\n"
     "                    return\n"
     "                }\n"
     "                current = settings\n"
     "            case .giftsAutoSave:\n"
     "                current = info.giftsAutoSave\n", 1),
    (PRIVACY_CONTROLLER,
     "    let openGiftsPrivacy: () -> Void\n"
     "    \n",
     "    let openGiftsPrivacy: () -> Void\n"
     "    \n"
     "    var openPlumaListeningPrivacy: () -> Void = {} // pluma\n"
     "    \n", 1),
    (PRIVACY_CONTROLLER,
     "    case savedMusicPrivacy(PresentationTheme, String, String)\n",
     "    case savedMusicPrivacy(PresentationTheme, String, String)\n"
     "    case plumaListeningPrivacy(PresentationTheme, String, String) // pluma: what I listen to (task 154)\n", 1),
    (PRIVACY_CONTROLLER,
     ".birthdayPrivacy, .savedMusicPrivacy, .giftsAutoSavePrivacy, .selectivePrivacyInfo:\n",
     ".birthdayPrivacy, .savedMusicPrivacy, .plumaListeningPrivacy, .giftsAutoSavePrivacy, .selectivePrivacyInfo:\n", 1),
    (PRIVACY_CONTROLLER,
     "            case .savedMusicPrivacy:\n"
     "                return 17\n",
     "            case .savedMusicPrivacy:\n"
     "                return 17\n"
     "            case .plumaListeningPrivacy: // pluma: see plumaOrder\n"
     "                return 1700\n", 1),
    (PRIVACY_CONTROLLER,
     "    static func <(lhs: PrivacyAndSecurityEntry, rhs: PrivacyAndSecurityEntry) -> Bool {\n"
     "        return lhs.stableId < rhs.stableId\n",
     "    // pluma: \"What I listen to\" stands after the music of the profile, whose number is taken by its neighbours.\n"
     "    private var plumaOrder: Double {\n"
     "        if case .plumaListeningPrivacy = self {\n"
     "            return 17.5\n"
     "        }\n"
     "        return Double(self.stableId)\n"
     "    }\n"
     "    \n"
     "    static func <(lhs: PrivacyAndSecurityEntry, rhs: PrivacyAndSecurityEntry) -> Bool {\n"
     "        return lhs.plumaOrder < rhs.plumaOrder\n", 1),
    (PRIVACY_CONTROLLER,
     "            case let .giftsAutoSavePrivacy(lhsTheme, lhsText, lhsValue):\n",
     "            case let .plumaListeningPrivacy(lhsTheme, lhsText, lhsValue): // pluma\n"
     "                if case let .plumaListeningPrivacy(rhsTheme, rhsText, rhsValue) = rhs, lhsTheme === rhsTheme, lhsText == rhsText, lhsValue == rhsValue {\n"
     "                    return true\n"
     "                } else {\n"
     "                    return false\n"
     "                }\n"
     "            case let .giftsAutoSavePrivacy(lhsTheme, lhsText, lhsValue):\n", 1),
    (PRIVACY_CONTROLLER,
     "            case let .giftsAutoSavePrivacy(_, text, value):\n",
     "            case let .plumaListeningPrivacy(_, text, value): // pluma\n"
     "                return ItemListDisclosureItem(presentationData: presentationData, systemStyle: .glass, title: text, label: value, sectionId: self.section, style: .blocks, action: {\n"
     "                    arguments.openPlumaListeningPrivacy()\n"
     "                })\n"
     "            case let .giftsAutoSavePrivacy(_, text, value):\n", 1),
    (PRIVACY_CONTROLLER,
     "        entries.append(.savedMusicPrivacy(presentationData.theme, presentationData.strings.Privacy_SavedMusic, stringForSelectiveSettings(strings: presentationData.strings, settings: privacySettings.savedMusic)))\n",
     "        entries.append(.savedMusicPrivacy(presentationData.theme, presentationData.strings.Privacy_SavedMusic, stringForSelectiveSettings(strings: presentationData.strings, settings: privacySettings.savedMusic)))\n"
     "        if let listening = privacySettings.plumaListening { // pluma\n"
     "            entries.append(.plumaListeningPrivacy(presentationData.theme, presentationData.strings.Pluma_Music_ListeningPrivacy, stringForSelectiveSettings(strings: presentationData.strings, settings: listening)))\n"
     "        }\n", 1),
    # The music on the device has its line in "Data and Storage", apart from the
    # cache (task 153).
    (SETTINGS_BUILD,
     "        \"//submodules/ActivityIndicator:ActivityIndicator\",\n",
     "        \"//submodules/ActivityIndicator:ActivityIndicator\",\n"
     "        \"//submodules/TelegramUI/Components/PlumaMusic/PlumaMusicUI\",\n", 1),
    (DATA_CONTROLLER,
     "import AccountContext\n",
     "import AccountContext\n"
     "import PlumaMusicUI // pluma\n", 1),
    (DATA_CONTROLLER,
     "private final class DataAndStorageControllerArguments {\n",
     "private final class DataAndStorageControllerArguments {\n"
     "    var openPlumaDownloads: () -> Void = {} // pluma\n", 1),
    (DATA_CONTROLLER,
     "    case storageUsage(PresentationTheme, String, String)\n",
     "    case plumaDownloads(PresentationTheme, String, String) // pluma: the music on the device (task 153)\n"
     "    case storageUsage(PresentationTheme, String, String)\n", 1),
    (DATA_CONTROLLER,
     "            case .storageUsage, .networkUsage:\n",
     "            case .storageUsage, .networkUsage, .plumaDownloads: // pluma\n", 1),
    (DATA_CONTROLLER,
     "        return lhs.stableId < rhs.stableId\n",
     "        // pluma: the music on the device stands between the storage and the network.\n"
     "        func order(_ entry: DataAndStorageEntry) -> Double {\n"
     "            if case .plumaDownloads = entry {\n"
     "                return 0.5\n"
     "            }\n"
     "            return Double(entry.stableId)\n"
     "        }\n"
     "        return order(lhs) < order(rhs)\n", 1),
    (DATA_CONTROLLER,
     "            case let .networkUsage(lhsTheme, lhsText, lhsValue):\n",
     "            case let .plumaDownloads(lhsTheme, lhsText, lhsValue): // pluma\n"
     "                if case let .plumaDownloads(rhsTheme, rhsText, rhsValue) = rhs, lhsTheme === rhsTheme, lhsText == rhsText, lhsValue == rhsValue {\n"
     "                    return true\n"
     "                } else {\n"
     "                    return false\n"
     "                }\n"
     "            case let .networkUsage(lhsTheme, lhsText, lhsValue):\n", 1),
    (DATA_CONTROLLER,
     "            case let .networkUsage(_, text, value):\n",
     "            case let .plumaDownloads(_, text, value): // pluma\n"
     "                return ItemListDisclosureItem(presentationData: presentationData, systemStyle: .glass, icon: PlumaMusic.settingsIcon, title: text, label: value, sectionId: self.section, style: .blocks, minimumLabelSpacing: 6.0, action: {\n"
     "                    arguments.openPlumaDownloads()\n"
     "                })\n"
     "            case let .networkUsage(_, text, value):\n", 1),
    (DATA_CONTROLLER,
     "    entries.append(.networkUsage(presentationData.theme,",
     "    if let size = PlumaMusic.downloadedSize(context: context) { // pluma\n"
     "        entries.append(.plumaDownloads(presentationData.theme, presentationData.strings.Pluma_Music_DownloadedMusic, dataSizeString(size, compact: true, formatting: DataSizeStringFormatting(presentationData: presentationData))))\n"
     "    }\n"
     "    entries.append(.networkUsage(presentationData.theme,", 1),
    (DATA_CONTROLLER,
     "        context.sharedContext.presentationData,\n"
     "        statePromise.get(),\n"
     "        dataAndStorageDataPromise.get(),\n",
     "        context.sharedContext.presentationData,\n"
     "        combineLatest(statePromise.get(), PlumaMusic.downloadsChanged(context: context)) |> map { $0.0 }, // pluma\n"
     "        dataAndStorageDataPromise.get(),\n", 1),
    (DATA_CONTROLLER,
     "            case .networkUsage:\n"
     "                return 1\n",
     "            case .plumaDownloads: // pluma\n"
     "                return 1000\n"
     "            case .networkUsage:\n"
     "                return 1\n", 1),
    (DATA_CONTROLLER,
     "    let preferences = context.engine.data.subscribe(TelegramEngine.EngineData.Item.Configuration.ApplicationSpecificPreference(key: ApplicationSpecificPreferencesKeys.mediaAutoSaveSettings))\n",
     "    arguments.openPlumaDownloads = { // pluma\n"
     "        pushControllerImpl?(PlumaMusic.makeDownloadsController(context: context))\n"
     "    }\n"
     "    \n"
     "    let preferences = context.engine.data.subscribe(TelegramEngine.EngineData.Item.Configuration.ApplicationSpecificPreference(key: ApplicationSpecificPreferencesKeys.mediaAutoSaveSettings))\n", 1),
    (PRIVACY_CONTROLLER,
     "    actionsDisposable.add(context.engine.peers.managedUpdatedRecentPeers().start())\n",
     "    arguments.openPlumaListeningPrivacy = { // pluma\n"
     "        currentInfoDisposable.set((privacySettingsPromise.get()\n"
     "        |> take(1)\n"
     "        |> deliverOnMainQueue).start(next: { info in\n"
     "            guard let current = info?.plumaListening else {\n"
     "                return\n"
     "            }\n"
     "            pushControllerImpl?(selectivePrivacySettingsController(context: context, kind: .plumaListening, current: current, updated: { updated, _, _, _ in\n"
     "                let _ = (privacySettingsPromise.get()\n"
     "                |> filter { $0 != nil }\n"
     "                |> take(1)\n"
     "                |> deliverOnMainQueue).startStandalone(next: { value in\n"
     "                    if var value {\n"
     "                        value.plumaListening = updated\n"
     "                        privacySettingsPromise.set(.single(value))\n"
     "                    }\n"
     "                })\n"
     "            }), true)\n"
     "        }))\n"
     "    }\n"
     "    \n"
     "    actionsDisposable.add(context.engine.peers.managedUpdatedRecentPeers().start())\n", 1),
    # The Music tab of the sheet under the paperclip, second after the gallery, in the
    # place of upstream's audio files (task 151). Not in secret chats: a server's
    # track cannot go there.
    (ATTACH_MENU,
     "                if \"\".isEmpty {\n"
     "                    availableButtons.insert(.audio, at: max(0, availableButtons.count - 1))\n"
     "                }\n",
     "                if plumaMusicIsOn(appConfiguration: self.context.currentAppConfiguration.with { $0 }) { // pluma\n"
     "                    if self.chatLocation.peerId?.namespace != Namespaces.Peer.SecretChat, let index = availableButtons.firstIndex(of: .gallery) {\n"
     "                        availableButtons.insert(.audio, at: index + 1)\n"
     "                    }\n"
     "                } else if \"\".isEmpty {\n"
     "                    availableButtons.insert(.audio, at: max(0, availableButtons.count - 1))\n"
     "                }\n", 1),
    (ATTACH_MENU,
     "                let currentAudioController = Atomic<AttachmentFileControllerImpl?>(value: nil)\n",
     "                let currentAudioController = Atomic<AttachmentFileControllerImpl?>(value: nil)\n"
     "                let currentPlumaMusicController = Atomic<AttachmentContainable?>(value: nil) // pluma\n", 1),
    (ATTACH_MENU,
     "                    case .audio:\n"
     "                        strongSelf.controllerNavigationDisposable.set(nil)\n",
     "                    case .audio:\n"
     "                        strongSelf.controllerNavigationDisposable.set(nil)\n"
     "                        if plumaMusicIsOn(appConfiguration: strongSelf.context.currentAppConfiguration.with { $0 }) { // pluma\n"
     "                            if let controller = currentPlumaMusicController.with({ $0 }) {\n"
     "                                completion(controller, controller.mediaPickerContext)\n"
     "                                controller.prepareForReuse()\n"
     "                                return true\n"
     "                            }\n"
     "                            let controller = strongSelf.plumaMakeMusicAttachScreen(selectFiles: { [weak attachmentController] in\n"
     "                                attachmentController?.dismiss(animated: true)\n"
     "                            })\n"
     "                            let _ = currentPlumaMusicController.swap(controller)\n"
     "                            completion(controller, controller.mediaPickerContext)\n"
     "                            return true\n"
     "                        }\n", 1),
    (ATTACH_MENU,
     "import BrowserUI\n",
     "import BrowserUI\n"
     "import PlumaMusicUI // pluma\n", 1),
    (ATTACH_MENU,
     "extension ChatControllerImpl {\n",
     "extension ChatControllerImpl {\n"
     "    /// pluma: the Music tab of the sheet (task 151). Each item is a message of its own: the server keeps no groups of them.\n"
     "    fileprivate func plumaMakeMusicAttachScreen(selectFiles: @escaping () -> Void) -> AttachmentContainable {\n"
     "        var isBanned = false\n"
     "        if let channel = self.presentationInterfaceState.renderedPeer?.peer as? TelegramChannel {\n"
     "            isBanned = channel.hasBannedPermission(.banSendMusic) != nil\n"
     "        } else if let group = self.presentationInterfaceState.renderedPeer?.peer as? TelegramGroup {\n"
     "            isBanned = group.hasBannedPermission(.banSendMusic)\n"
     "        }\n"
     "        return PlumaMusic.makeAttachScreen(context: self.context, isBanned: isBanned, selectFiles: { [weak self] in\n"
     "            selectFiles()\n"
     "            self?.presentICloudFileGallery(documentTypes: [\"public.mp3\", \"public.mpeg-4-audio\", \"public.aac-audio\", \"org.xiph.flac\"])\n"
     "        }, chooseTime: { [weak self] done in\n"
     "            self?.presentMediaScheduleTimePicker(style: .default, presentInOverlay: false, done: done)\n"
     "        }, send: { [weak self] media, caption, time in\n"
     "            guard let self else {\n"
     "                return\n"
     "            }\n"
     "            var attributes: [EngineMessage.Attribute] = []\n"
     "            if let caption {\n"
     "                let entities = generateTextEntities(caption.string, enabledTypes: .all, currentEntities: generateChatInputTextEntities(caption))\n"
     "                if !entities.isEmpty {\n"
     "                    attributes.append(TextEntitiesMessageAttribute(entities: entities))\n"
     "                }\n"
     "            }\n"
     "            let silently: Bool\n"
     "            let scheduleTime: Int32?\n"
     "            switch time {\n"
     "            case let .now(value):\n"
     "                silently = value\n"
     "                scheduleTime = nil\n"
     "            case .whenOnline:\n"
     "                silently = false\n"
     "                scheduleTime = scheduleWhenOnlineTimestamp\n"
     "            case let .at(value, isSilent):\n"
     "                silently = isSilent\n"
     "                scheduleTime = value\n"
     "            }\n"
     "            let replyMessageSubject = self.presentationInterfaceState.interfaceState.replyMessageSubject\n"
     "            // The caption goes with the last one, as with files.\n"
     "            let count = media.count\n"
     "            let messages = media.enumerated().map { index, media -> EnqueueMessage in\n"
     "                let isLast = index == count - 1\n"
     "                return .message(text: isLast ? caption?.string ?? \"\" : \"\", attributes: isLast ? attributes : [], inlineStickers: [:], mediaReference: .standalone(media: media), threadId: self.chatLocation.threadId, replyToMessageId: replyMessageSubject?.subjectModel, replyToStoryId: nil, localGroupingKey: nil, correlationId: nil, bubbleUpEmojiOrStickersets: [])\n"
     "            }\n"
     "            let transformed = self.transformEnqueueMessages(messages, silentPosting: silently, scheduleTime: scheduleTime, repeatPeriod: nil, postpone: false)\n"
     "            self.presentPaidMessageAlertIfNeeded(completion: { [weak self] postpone in\n"
     "                guard let self else {\n"
     "                    return\n"
     "                }\n"
     "                self.chatDisplayNode.setupSendActionOnViewUpdate({ [weak self] in\n"
     "                    guard let self else {\n"
     "                        return\n"
     "                    }\n"
     "                    self.chatDisplayNode.collapseInput()\n"
     "                    self.updateChatPresentationInterfaceState(animated: true, interactive: false, {\n"
     "                        $0.updatedInterfaceState { $0.withUpdatedReplyMessageSubject(nil).withUpdatedSendMessageEffect(nil).withUpdatedPostSuggestionState(nil) }\n"
     "                    })\n"
     "                }, nil)\n"
     "                self.sendMessages(transformed, media: true, postpone: postpone)\n"
     "            })\n"
     "        })\n"
     "    }\n"
     "}\n"
     "\n"
     "extension ChatControllerImpl {\n", 1),
    (ATTACH_PANEL,
     "                name = strings.Attachment_Audio\n",
     "                name = plumaMusicIsOn(appConfiguration: component.context.currentAppConfiguration.with { $0 }) ? strings.Pluma_Music_Title : strings.Attachment_Audio // pluma\n", 1),
    (ATTACH_PANEL,
     "                accessibilityTitle = self.presentationData.strings.Attachment_Audio\n",
     "                accessibilityTitle = plumaMusicIsOn(appConfiguration: self.context.currentAppConfiguration.with { $0 }) ? self.presentationData.strings.Pluma_Music_Title : self.presentationData.strings.Attachment_Audio // pluma\n", 1),
    (ATTACH_PANEL,
     "        guard let currentButtonType = self.currentButtonType, case .audio = currentButtonType else {\n"
     "            return false\n"
     "        }\n",
     "        guard let currentButtonType = self.currentButtonType, case .audio = currentButtonType, !plumaMusicIsOn(appConfiguration: self.context.currentAppConfiguration.with { $0 }) else { // pluma\n"
     "            return false\n"
     "        }\n", 1),
    (CHAT_LIST_TYPING,
     "let .choosingSticker(text, _), let .interactingWithEmoji(text, _):\n"
     "                        strongSelf",
     "let .choosingSticker(text, _), let .interactingWithEmoji(text, _), let .plumaListening(text, _): // pluma\n"
     "                        strongSelf", 1),
    # What the menu of a message does with a track; where a message with music cannot
    # go: secret chats and stories (tasks 150 and 152).
    (CONTEXT_MENUS,
     "        if (loggingSettings.logToFile || loggingSettings.logToConsole) && !downloadableMediaResourceInfos.isEmpty {\n"
     "            actions.append(",
     "        for action in PlumaMusic.messageActions(context: context, message: message, navigationController: { controllerInteraction.navigationController() }) { // pluma\n"
     "            actions.append(.action(ContextMenuActionItem(text: action.title, icon: { theme in\n"
     "                return generateTintedImage(image: action.icon, color: theme.actionSheet.primaryTextColor)\n"
     "            }, action: { _, f in\n"
     "                action.perform()\n"
     "                f(.default)\n"
     "            })))\n"
     "        }\n"
     "        \n"
     "        if (loggingSettings.logToFile || loggingSettings.logToConsole) && !downloadableMediaResourceInfos.isEmpty {\n"
     "            actions.append(", 1),
    (CONTEXT_MENUS,
     "import UndoUI\n",
     "import UndoUI\n"
     "import PlumaMusicUI // pluma\n", 1),
    (FORWARD_MESSAGES,
     "                    } else if let _ = media as? TelegramMediaPaidContent {\n"
     "                        filter.insert(.excludeSecretChats)\n",
     "                    } else if let _ = media as? TelegramMediaPaidContent {\n"
     "                        filter.insert(.excludeSecretChats)\n"
     "                    } else if media is PlumaMusicMedia { // pluma\n"
     "                        filter.insert(.excludeSecretChats)\n", 1),
    (SHARE_MENU,
     "            if media is TelegramMediaContact || media is TelegramMediaPoll || media is TelegramMediaTodo {\n",
     "            if media is TelegramMediaContact || media is TelegramMediaPoll || media is TelegramMediaTodo || media is PlumaMusicMedia { // pluma\n", 1),
    (PROFILE_HEADER,
     "        self.emojiStatusPackDisposable.dispose()\n",
     "        self.emojiStatusPackDisposable.dispose()\n"
     "        self.plumaListeningDisposable.dispose() // pluma\n", 1),
)
MUSIC_APP_EDITS += MUSIC_CHAT_EDITS

# The params of initConnection are made in one place, and every process that
# connects takes them from there: (file, text, count).
MUSIC_PARAMS_SITES = (
    (APP_DELEGATE, "NetworkInitializationArguments(", 1),
    (APP_DELEGATE, "buildConfig.bundleData(withAppToken: token, ", 1),
    (NOTIFICATION_SERVICE, "NetworkInitializationArguments(", 1),
    (NOTIFICATION_SERVICE, "appData: .single(buildConfig.bundleData(withAppToken: nil, ", 1),
    (NOTIFICATION_CONTENT, "bundleData: buildConfig.bundleData(withAppToken: nil, ", 1),
    (NOTIFICATION_CONTENT_CONTEXT, "NetworkInitializationArguments(", 1),
    (NOTIFICATION_CONTENT_CONTEXT, "appData: .single(self.initializationData.bundleData), ", 1),
    (SIRI_HANDLER, "NetworkInitializationArguments(", 1),
    (SIRI_HANDLER, "appData: .single(buildConfig.bundleData(withAppToken: nil, ", 1),
    (SHARE_ROOT, "bundleData: buildConfig.bundleData(withAppToken: nil, ", 1),
    (SHARE_CONTEXT, "NetworkInitializationArguments(", 1),
    (SHARE_CONTEXT, "appData: .single(initializationData.bundleData),\n", 1),
)
# Where a process that connects would be: the app's targets and the module of
# their contexts. No other file there makes network arguments.
MUSIC_PROCESS_DIRS = ("Telegram/NotificationService", "Telegram/NotificationContent", "Telegram/Share", "Telegram/SiriIntents",
                      "Telegram/WidgetKitWidget", "Telegram/BroadcastUpload", "submodules/TelegramUI/Sources",
                      "submodules/TelegramUI/Components/ShareExtensionContext")
MUSIC_PARAM_ANCHOR = '    dataDict[@"pluma_cdn"] = @1;\n'
UPSTREAM_PATHS += tuple(sorted({edit[0] for edit in MUSIC_CHAT_EDITS} - set(UPSTREAM_PATHS)))
UPSTREAM_PATHS += tuple(p for p in ("Telegram/NotificationService", "Telegram/NotificationContent", "Telegram/Share",
                                    "Telegram/SiriIntents", "Telegram/WidgetKitWidget", "Telegram/BroadcastUpload",
                                    SHARE_CONTEXT, NOTIFICATION_CONTENT_CONTEXT, PRIVACY_CONTROLLER, SETTINGS_CONTROLLER,
                                    MESSAGE_ITEM, BUBBLE_ITEM, ROOT_CONTROLLER, APPLICATION_CONTEXT, PLAYER_PROTOCOLS,
                                    MEDIA_PLAYER, OVERLAY_PLAYER, PHOTO_RESOURCES) if p not in UPSTREAM_PATHS)


def music_param(version):
    return ("    // pluma: this build reads the Music section's constructors (task 143, ADR 0077).\n"
            f'    dataDict[@"{music_schema.PARAM}"] = @{version};\n')


def music_core_files():
    """[(directory in the tree, [(path in it, text)])] of music/core and its
    tests."""
    try:
        return [(d, music_catalog.catalog_files(name, MUSIC_CORE_READERS)) for name, d in MUSIC_CORE_CATALOGS]
    except music_catalog.CatalogError as e:
        raise PatchError(str(e)) from None


def patch_music_core(tree):
    """The schema and the core of the Music section, for both apps."""
    try:
        scheme = music_schema.with_own(tree.read(API_SCHEME))
    except music_schema.SchemaError as e:
        raise PatchError(f"{API_SCHEME}: {e}") from None
    tree.write(API_SCHEME, scheme)
    for d, files in music_core_files():
        base = tree.path(d)
        if base.exists() and any(p.is_file() for p in base.rglob("*")):
            raise PatchError(f"{d}: already there; upstream has a directory of that name")
        for rel, text in files:
            tree.add_file(f"{d}/{rel}", text.encode("utf-8"))
    for rel, old, new in MUSIC_CORE_EDITS:
        tree.replace(rel, old, new)


def verify_music_core(tree):
    try:
        missing = music_schema.missing(tree.read(API_SCHEME))
    except music_schema.SchemaError as e:
        raise PatchError(str(e)) from None
    if missing:
        raise PatchError(f"{API_SCHEME}: {len(missing)} of Pluma's own lines are not there once ({missing[0][:80]!r})")
    for d, files in music_core_files():
        base = tree.path(d)
        present = sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()) if base.is_dir() else []
        if present != [rel for rel, _ in files]:
            raise PatchError(f"{d}: holds {present}, the catalog {[rel for rel, _ in files]}")
        for rel, text in files:
            if tree.read(f"{d}/{rel}") != text:
                raise PatchError(f"{d}/{rel}: not the file of music/core")
    for rel, old, new in MUSIC_CORE_EDITS:
        if tree.read(rel).count(new) != 1:
            raise PatchError(f"{rel}: an edit of the Music section is not there once ({new.strip().splitlines()[-1][:80]!r})")


def patch_music_app(tree, c):
    """The capability in the params of initConnection, for every process of
    the app, and what the app shows of the section's messages for now."""
    for rel, old, new, count in MUSIC_APP_EDITS:
        tree.replace(rel, old, new, count=count)
    if c.music_version:
        tree.replace(BUILD_CONFIG, MUSIC_PARAM_ANCHOR, MUSIC_PARAM_ANCHOR + music_param(c.music_version))


def verify_music_app(tree, c):
    for rel, old, new, count in MUSIC_APP_EDITS:
        text = tree.read(rel)
        if text.count(new) != count or (old not in new and old in text):
            raise PatchError(f"{rel}: an edit of the Music section is not there ({new.strip().splitlines()[-1][:80]!r})")
    config = tree.read(BUILD_CONFIG)
    found = config.count(f'"{music_schema.PARAM}"')
    if c.music_version:
        if found != 1 or config.count(MUSIC_PARAM_ANCHOR + music_param(c.music_version)) != 1:
            raise PatchError(f"{BUILD_CONFIG}: {music_schema.PARAM} {c.music_version} is not declared once")
    elif found:
        raise PatchError(f"{BUILD_CONFIG}: a build that cannot show the section's messages declares {music_schema.PARAM}")
    # Every process that connects sends these params: no other place makes
    # network arguments, and none of these leaves the params out.
    counted = {}
    for rel, s, count in MUSIC_PARAMS_SITES:
        found = tree.read(rel).count(s)
        if found != count:
            raise PatchError(f"{rel}: {found} occurrences of {s!r}, expected {count}; a process may connect without the params")
        if s == "NetworkInitializationArguments(":
            counted[rel] = count
    for d in MUSIC_PROCESS_DIRS:
        for p in sorted(tree.path(d).rglob("*.swift")):
            rel = p.relative_to(tree.root).as_posix()
            if rel not in counted and "NetworkInitializationArguments(" in p.read_text(encoding="utf-8"):
                raise PatchError(f"{rel}: another process or place connects; its params are not known to have {music_schema.PARAM}")


def main(argv=None):
    if (argv if argv is not None else sys.argv[1:]) == ["--paths"]:
        print("\n".join(UPSTREAM_PATHS))
        return 0
    if (argv if argv is not None else sys.argv[1:]) == ["--submodules"]:
        for sub, url, paths in SUBMODULES:
            print(" ".join([sub, url] + [p[len(sub) + 1:] for p in paths]))
        return 0
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 epilog="patch.py --paths prints the upstream paths the patch reads; "
                                        "patch.py --submodules, for each submodule it reads, its path, "
                                        "repository and the files in it.")
    ap.add_argument("--source", required=True, help="the Telegram-iOS checkout")
    ap.add_argument("--upstream", required=True, help="upstream.env")
    ap.add_argument("--app", required=True, help="config/app.env")
    ap.add_argument("--server-ipv4", required=True)
    ap.add_argument("--server-port", required=True)
    ap.add_argument("--server-ipv6", default="")
    ap.add_argument("--rsa-public-key", required=True, help="PKCS#1 PEM of the server key")
    ap.add_argument("--team-id", required=True, help="the Apple Team ID that signs the app")
    ap.add_argument("--dev-cdn-http", default="",
                    help="a development build: the address of the development server, to which the HTTPS CDN "
                         "takes plain HTTP as well")
    ap.add_argument("--edge-ws-urls", default="",
                    help="the edges of the server through a CDN (task 109): 1 to 4 wss:// addresses by commas, "
                         "in the order the app tries them; empty, none")
    ap.add_argument("--core", action="store_true",
                    help="only the modules the macOS app shares (CORE_DIRS), without the checks of the whole app")
    ap.add_argument("--tgcalls", help="with --core: the checkout of tgcalls, when it is not the source's submodule")
    a = ap.parse_args(argv)
    try:
        c = Config(load_env(a.upstream), load_env(a.app), a.server_ipv4, a.server_port, a.server_ipv6,
                   pathlib.Path(a.rsa_public_key).read_text(), a.team_id, a.dev_cdn_http, a.edge_ws_urls)
        if a.core:
            patch_core(CoreTree(a.source, a.tgcalls), c)
        else:
            tree = Tree(a.source)
            patch(tree, c)
            verify(tree, c)
    except PatchError as e:
        print(f"patch: {e}", file=sys.stderr)
        return 1
    address = c.ipv4 + (f", {c.ipv6}" if c.ipv6 else "")
    print(f"patch: {c.bundle_id} \"{c.app_name}\", api_id {c.api_id}, team {c.team_id}, layer {c.layer}, "
          f"server {address} port {c.port}, server key {c.fingerprint:#018x} ({c.fingerprint}), "
          f"edges {len(c.edge_urls)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

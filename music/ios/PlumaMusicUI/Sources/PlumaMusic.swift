import Foundation
import UIKit
import Display
import ObjectiveC
import SwiftSignalKit
import TelegramCore
import AccountContext
import AttachmentUI
import TelegramPresentationData
import UndoUI
import PlumaMusicPlayback
import PlumaMusicSupport

/// The Music section (ADR 0077 of the server repository, sections 10 and 11).
public enum PlumaMusic {
    /// Whether this account has the section: the server's app config says so and this build declares that it reads the
    /// section's constructors.
    public static func isEnabled(context: AccountContext) -> Signal<Bool, NoError> {
        return combineLatest(context.engine.data.subscribe(TelegramEngine.EngineData.Item.Configuration.App()), context.engine.plumaMusic.isDeclared)
        |> map { appConfiguration, isDeclared -> Bool in
            return isDeclared && plumaMusicIsOn(appConfiguration: appConfiguration)
        }
        |> distinctUntilChanged
    }

    /// The same as it is known at the start, for the tabs the app opens with. The capability is not known yet then; a
    /// build that does not declare it loses the tab in a moment (`isEnabled`).
    public static func isEnabledAtStart(context: AccountContext) -> Bool {
        return plumaMusicIsOn(appConfiguration: context.currentAppConfiguration.with { $0 })
    }

    /// The section's tab.
    public static func makeTabController(context: AccountContext) -> ViewController {
        return PlumaMusicTabScreen(context: context)
    }

    /// Plays the row of the queue the app's player shows; false when the queue is not the section's.
    public static func playQueueTrack(context: AccountContext, playlistLocation: SharedMediaPlaylistLocation?, messageId: EngineMessage.Id) -> Bool {
        return PlumaMusicContext.get(context).player.playQueueTrack(location: playlistLocation, messageId: messageId)
    }

    /// A tap on a message with music: a track plays, from its moment if it has one, and the chat's music after it; an album
    /// or a playlist opens over the chat. False: the message has none.
    public static func openMessage(_ params: OpenChatMessageParams) -> Bool {
        let context = params.context
        for media in params.message.media {
            switch media {
            case let media as TelegramMediaPlumaTrack:
                var position = media.startTimestamp.flatMap(Double.init)
                if case let .timecode(time) = params.mode {
                    position = time
                }
                let location: PeerMessagesPlaylistLocation
                if let playlistLocation = params.playlistLocation {
                    location = playlistLocation
                } else if params.standalone {
                    location = .recentActions(params.message)
                } else if params.message.tags.contains(.music) {
                    location = .messages(chatLocation: params.chatLocation ?? .peer(id: params.message.id.peerId), tagMask: .music, at: params.message.id)
                } else {
                    location = .singleMessage(params.message.id)
                }
                PlumaMusicContext.get(context).player.play(location: location, chatLocationContextHolder: params.chatLocationContextHolder, position: position)
                return true
            case let media as TelegramMediaPlumaAlbum:
                params.dismissInput()
                params.navigationController?.pushViewController(PlumaMusicPageScreen(context: context, page: .album(media.album)))
                return true
            case let media as TelegramMediaPlumaPlaylist:
                params.dismissInput()
                params.navigationController?.pushViewController(PlumaMusicPageScreen(context: context, page: .playlist(media.playlist, isSaved: nil)))
                return true
            default:
                break
            }
        }
        return false
    }

    /// What a person listens to now. Of the account itself it is what plays on this device: the server tells others of it.
    public static func listening(context: AccountContext, peerId: EnginePeer.Id) -> Signal<PlumaMusicTrack?, NoError> {
        if peerId == context.account.peerId {
            let player = PlumaMusicContext.get(context).player
            return player.state
            |> map { [weak player] state -> PlumaMusicTrack? in
                return state?.phase == .playing ? player?.listening?.track : nil
            }
            |> distinctUntilChanged
        }
        return context.account.stateManager.plumaListening(peerId: peerId)
        |> map { $0?.track }
        |> distinctUntilChanged
    }

    /// Plays one track; the one that plays already is paused or goes on.
    public static func play(context: AccountContext, track: PlumaMusicTrack) {
        PlumaMusicContext.get(context).player.tap(track, in: [track])
    }

    /// The Music tab of the sheet under the paperclip. `isBanned`: the chat takes no music from this person. `send` gets the
    /// items in the order they were chosen.
    public static func makeAttachScreen(context: AccountContext, isBanned: Bool, selectFiles: @escaping () -> Void, chooseTime: @escaping (_ done: @escaping (_ time: Int32, _ silently: Bool) -> Void) -> Void, send: @escaping (_ media: [PlumaMusicMedia], _ caption: NSAttributedString?, _ time: PlumaMusicSendTime) -> Void) -> AttachmentContainable {
        return PlumaMusicAttachScreen(context: context, isBanned: isBanned, selectFiles: selectFiles, chooseTime: chooseTime, send: send)
    }

    // MARK: "Data and Storage"

    /// The bytes of the music on the device; nil when there is no line for it: the section is off and nothing is kept.
    public static func downloadedSize(context: AccountContext) -> Int64? {
        let offline = context.engine.plumaMusicOffline.current
        if offline.tracks.isEmpty && !self.isEnabledAtStart(context: context) {
            return nil
        }
        return offline.size
    }

    public static func downloadsChanged(context: AccountContext) -> Signal<Int64, NoError> {
        return context.engine.plumaMusicOffline.state
        |> map { $0.size }
        |> distinctUntilChanged
    }

    public static func makeDownloadsController(context: AccountContext) -> ViewController {
        return PlumaMusicPageScreen(context: context, page: .downloads)
    }

    public static let settingsIcon: UIImage? = renderSettingsIcon(name: "Media Editor/Audio", backgroundColors: [UIColor(rgb: 0x5B7A5E)])

    /// The section's full player in the place of the app's, when a track of the section is in the player; nil for other music
    /// and for another account's.
    public static func makePlayer(context: AccountContext, type: MediaManagerPlayerType, parentNavigationController: NavigationController?) -> (ViewController & OverlayAudioPlayerController)? {
        guard type == .music, let latest = PlumaMusicContext.get(context).player.latest, latest.account.id == context.account.id, plumaMusicTrack(of: latest.state.item) != nil else {
            return nil
        }
        return PlumaMusicPlayerScreen(context: context, parentNavigationController: parentNavigationController)
    }

    public struct MessageAction {
        public let title: String
        public let icon: UIImage?
        public let perform: () -> Void
    }

    /// What the menu of a message with a track offers besides the app's own actions; empty for any other message.
    public static func messageActions(context: AccountContext, message: EngineRawMessage, navigationController: @escaping () -> NavigationController?) -> [MessageAction] {
        guard let track = message.plumaTrackMedia?.track else {
            return []
        }
        let strings = context.sharedContext.currentPresentationData.with { $0 }.strings
        let library = PlumaMusicContext.get(context).library
        func icon(_ name: String) -> UIImage? {
            return UIImage(systemName: name, withConfiguration: UIImage.SymbolConfiguration(pointSize: 18.0, weight: .regular))
        }
        func open(_ page: PlumaMusicPage) {
            navigationController()?.pushViewController(PlumaMusicPageScreen(context: context, page: page))
        }
        // The notice of what was done, over the chat; its button leads to where it is to be seen.
        func say(_ text: String, page: PlumaMusicPage?) {
            guard let navigationController = navigationController() else {
                return
            }
            PlumaMusicHaptic.success()
            let presentationData = context.sharedContext.currentPresentationData.with { $0 }
            navigationController.presentOverlay(controller: UndoOverlayController(presentationData: presentationData, content: .succeed(text: text, timeout: page != nil ? 4.0 : 3.0, customUndoText: page != nil ? strings.Pluma_Music_Go : nil), elevatedLayout: true, action: { action in
                if case .undo = action, let page {
                    open(page)
                }
                return true
            }))
        }
        library.loadIfNeeded()
        let isSaved = library.current.contains(.track(track.id))
        var result = [MessageAction(title: isSaved ? strings.Pluma_Music_RemoveFromLibrary : strings.Pluma_Music_AddToLibrary, icon: icon(isSaved ? "heart.slash" : "heart"), perform: {
            let _ = (library.set(.track(track.id), value: !isSaved)
            |> deliverOnMainQueue).startStandalone(completed: {
                say(isSaved ? strings.Pluma_Music_RemovedFromLiked : strings.Pluma_Music_AddedToLiked, page: isSaved ? nil : .liked)
            })
        })]
        result.append(MessageAction(title: strings.Pluma_Music_AddToPlaylist, icon: icon("music.note.list"), perform: {
            navigationController()?.pushViewController(PlumaMusicPlaylistPickerScreen(context: context, tracks: [track], added: { playlist in
                say(strings.Pluma_Music_AddedToPlaylist, page: .playlist(playlist, isSaved: true))
            }))
        }))
        if track.albumId != nil {
            result.append(MessageAction(title: strings.Pluma_Music_OpenAlbum, icon: icon("square.stack"), perform: {
                open(.albumOfTrack(track))
            }))
        }
        if let artistId = track.artistId {
            result.append(MessageAction(title: strings.Pluma_Music_OpenArtist, icon: icon("music.mic"), perform: {
                open(.artist(id: artistId, name: track.performer))
            }))
        }
        return result
    }

    /// Whether a message of the app's player is a track of the section, whose document is in no chat and no profile.
    public static func isTrack(context: AccountContext, playlistLocation: SharedMediaPlaylistLocation?) -> Bool {
        return PlumaMusicContext.get(context).player.isOwn(location: playlistLocation)
    }
}

/// What the section keeps for an account while its context lives.
final class PlumaMusicContext {
    private(set) weak var accountContext: AccountContext?
    let requests: PlumaMusicRequests
    let player: PlumaMusicPlayer
    let library: PlumaMusicLibrary
    let covers: PlumaMusicCovers
    let offline: PlumaMusicOfflineStore
    let place: PlumaMusicPlaceStore
    private let reporter: PlumaMusicPlaybackReporter
    private let placeKeeper: PlumaMusicPlaceKeeper
    let home: PlumaMusicHomeModel

    private static var associationKey: UInt8 = 0

    static func get(_ context: AccountContext) -> PlumaMusicContext {
        assert(Queue.mainQueue().isCurrent())
        if let current = objc_getAssociatedObject(context, &self.associationKey) as? PlumaMusicContext {
            return current
        }
        let value = PlumaMusicContext(context: context)
        objc_setAssociatedObject(context, &self.associationKey, value, .OBJC_ASSOCIATION_RETAIN)
        return value
    }

    /// Says over whatever screen is there that a track cannot be played: it may have been the queue that came to it.
    private func showFailure(_ track: PlumaMusicTrack, _ error: PlumaMusicError) {
        guard let context = self.accountContext, let navigationController = context.sharedContext.mainWindow?.viewController as? NavigationController else {
            return
        }
        let presentationData = context.sharedContext.currentPresentationData.with { $0 }
        let strings = presentationData.strings
        let text: String
        switch error {
        case .trackUnavailable, .notFound:
            text = strings.Pluma_Music_TrackUnavailable
        case .preparing:
            text = strings.Pluma_Music_PreparingLong
        case .unavailable, .limitExceeded, .titleInvalid, .aboutTooLong, .transferLinkInvalid, .transferFileInvalid, .transfersTooMany:
            text = strings.Pluma_Music_PlayFailed
        }
        navigationController.presentOverlay(controller: UndoOverlayController(presentationData: presentationData, content: .info(title: track.title, text: text, timeout: 4.0, customUndoText: nil), elevatedLayout: true, action: { _ in
            return true
        }))
    }

    private init(context: AccountContext) {
        self.accountContext = context
        self.requests = context.engine.plumaMusic
        self.library = PlumaMusicLibrary(requests: self.requests, updates: context.account.stateManager.plumaMusicUpdates())
        self.offline = context.engine.plumaMusicOffline
        let player = PlumaMusicPlayer(context: context)
        self.player = player
        self.reporter = PlumaMusicPlaybackReporter(context: context, requests: self.requests, isPreview: { [weak player] playlistId in
            return player?.isPreview(playlistId) ?? false
        })
        self.place = context.engine.plumaMusicPlace
        self.placeKeeper = PlumaMusicPlaceKeeper(context: context, store: self.place, player: player)
        self.covers = PlumaMusicCovers(engine: context.engine)
        self.home = PlumaMusicHomeModel(requests: self.requests)
        self.player.trackFailed = { [weak self] track, error in
            self?.showFailure(track, error)
        }
    }
}

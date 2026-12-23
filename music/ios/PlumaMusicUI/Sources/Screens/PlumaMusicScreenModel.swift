import Foundation
import SwiftUI
import UIKit
import Display
import AsyncDisplayKit
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import PresentationDataUtils
import AccountContext
import AlertUI
import UndoUI
import PlumaMusicSupport

/// A page of the section over its root.
enum PlumaMusicPage {
    case album(PlumaMusicAlbum)
    /// An album known by its id alone, from a track.
    case albumOfTrack(PlumaMusicTrack)
    case artist(id: Int64, name: String)
    /// `isSaved`: whether it is in the library, nil when that is not known.
    case playlist(PlumaMusicPlaylist, isSaved: Bool?)
    case tracks(title: String, [PlumaMusicTrack])
    case albums(title: String, [PlumaMusicAlbum])
    case mix(PlumaMusicHomeLayout.Mix, colors: [UInt32])
    case chart(PlumaMusicChart, kind: String)
    case libraryTracks
    case libraryAlbums
    case libraryArtists
    case libraryPlaylists
    /// Lists moved from other services.
    case transfer
    case downloads
    case history
    /// The tracks with a heart, as a playlist.
    case liked
}

/// What a screen of the section shares with its views: the theme, the texts, the room the app's bars take, what plays and
/// what is saved, and where a tap leads.
final class PlumaMusicScreenModel: ObservableObject {
    struct Insets: Equatable {
        var top: CGFloat = 0.0
        var bottom: CGFloat = 0.0
        var left: CGFloat = 0.0
        var right: CGFloat = 0.0
    }

    let context: AccountContext
    let music: PlumaMusicContext
    weak var controller: ViewController?

    @Published private(set) var theme: PlumaMusicTheme
    private(set) var presentationData: PresentationData
    @Published var insets = Insets()
    @Published var size = CGSize()
    /// Where the screen begins in its window: a card of a modal screen does not begin at the top.
    var origin: CGFloat = 0.0
    /// The views with swipes of their own, in the window: neither the pages nor the app's screens and tabs move there.
    var ownAreas: [String: CGRect] = [:]
    @Published private(set) var playback: PlumaMusicPlayer.State?
    @Published private(set) var saved = PlumaMusicLibrary.Ids()
    /// The music on the device.
    @Published private(set) var offline = PlumaMusicOffline.empty
    /// The device has no network: only what is on it plays.
    @Published private(set) var isOffline = false
    /// The liked tracks are being read, to be downloaded as a whole.
    @Published private(set) var isAskingLiked = false
    private let likedDisposable = MetaDisposable()

    func isOwnArea(_ point: CGPoint) -> Bool {
        return self.ownAreas.values.contains(where: { $0.contains(point) })
    }

    private enum Reach {
        case none
        case connecting
        case server
    }
    /// Changes when the status bar or the tab is tapped.
    @Published private(set) var scrollToTopToken = 0

    private let disposables = DisposableSet()

    var strings: PresentationStrings {
        return self.presentationData.strings
    }

    init(context: AccountContext) {
        self.context = context
        self.music = PlumaMusicContext.get(context)
        let presentationData = context.sharedContext.currentPresentationData.with { $0 }
        self.presentationData = presentationData
        self.theme = PlumaMusicTheme(presentationData)

        self.disposables.add((context.sharedContext.presentationData
        |> deliverOnMainQueue).startStrict(next: { [weak self] presentationData in
            guard let self, self.presentationData.theme !== presentationData.theme || self.presentationData.strings !== presentationData.strings || self.presentationData.listsFontSize != presentationData.listsFontSize else {
                return
            }
            self.presentationData = presentationData
            self.theme = PlumaMusicTheme(presentationData)
        }))
        self.disposables.add((self.music.player.state
        |> deliverOnMainQueue).startStrict(next: { [weak self] state in
            self?.playback = state
        }))
        self.disposables.add((self.music.library.ids
        |> deliverOnMainQueue).startStrict(next: { [weak self] ids in
            self?.saved = ids
        }))
        self.disposables.add((self.music.offline.state
        |> deliverOnMainQueue).startStrict(next: { [weak self] offline in
            self?.offline = offline
        }))
        self.disposables.add((context.account.networkState
        |> map { state -> Reach in
            switch state {
            case .waitingForNetwork:
                return .none
            case .connecting:
                return .connecting
            case .updating, .online:
                return .server
            }
        }
        |> distinctUntilChanged
        |> mapToSignal { reach -> Signal<Bool, NoError> in
            switch reach {
            case .none:
                return .single(true)
            case .connecting:
                // Every start connects for a moment; a network the server is not behind does it without an end.
                return .single(true) |> delay(4.0, queue: .mainQueue())
            case .server:
                return .single(false)
            }
        }
        |> distinctUntilChanged
        |> deliverOnMainQueue).startStrict(next: { [weak self] isOffline in
            self?.isOffline = isOffline
        }))
    }

    deinit {
        self.disposables.dispose()
        self.startDisposable.dispose()
        self.likedDisposable.dispose()
    }

    func appeared() {
        self.music.library.loadIfNeeded()
    }

    func scrollToTop() {
        self.scrollToTopToken += 1
    }

    // MARK: Navigation

    /// A screen that has to go before a page opens (the player) opens it itself.
    var openPage: ((PlumaMusicPage) -> Void)?

    func open(_ page: PlumaMusicPage) {
        if let openPage = self.openPage {
            openPage(page)
            return
        }
        self.push(PlumaMusicPageScreen(context: self.context, page: page))
    }

    func push(_ controller: ViewController) {
        (self.controller?.navigationController as? NavigationController)?.pushViewController(controller)
    }

    /// The account's own profile, over the section.
    func openProfile() {
        let context = self.context
        let _ = (context.engine.data.get(TelegramEngine.EngineData.Item.Peer.Peer(id: context.account.peerId))
        |> deliverOnMainQueue).startStandalone(next: { [weak self] peer in
            guard self != nil, let peer else {
                return
            }
            Task { @MainActor [weak self] in
                context.sharedContext.pushPeerInfoController(context: context, peer: peer, mode: .myProfile, source: self?.controller, push: { [weak self] profile in
                    self?.push(profile)
                })
            }
        })
    }

    // MARK: Messages

    /// `page`: where what was done is to be seen; the notice has a button that leads there.
    func toast(_ text: String, isDone: Bool = true, page: PlumaMusicPage? = nil) {
        let content: UndoOverlayContent = isDone ? .succeed(text: text, timeout: page != nil ? 4.0 : 3.0, customUndoText: page != nil ? self.strings.Pluma_Music_Go : nil) : .info(title: nil, text: text, timeout: 3.0, customUndoText: nil)
        if isDone {
            PlumaMusicHaptic.success()
        } else {
            PlumaMusicHaptic.error()
        }
        self.controller?.present(UndoOverlayController(presentationData: self.presentationData, content: content, elevatedLayout: self.playback != nil, action: { [weak self] action in
            if case .undo = action, let page {
                self?.open(page)
            }
            return true
        }), in: .current)
    }

    /// Why something could not be read.
    func errorText(_ error: PlumaMusicError) -> String {
        switch error {
        case .unavailable:
            return self.strings.Pluma_Music_Unavailable
        case .preparing, .trackUnavailable, .notFound, .limitExceeded, .titleInvalid, .aboutTooLong, .transferLinkInvalid, .transferFileInvalid, .transfersTooMany:
            return self.strings.Pluma_Music_LoadFailed
        }
    }

    func confirm(title: String, text: String, action: String, isDestructive: Bool = true, perform: @escaping () -> Void) {
        self.controller?.present(textAlertController(context: self.context, title: title, text: text, actions: [
            TextAlertAction(type: .genericAction, title: self.strings.Common_Cancel, action: {}),
            TextAlertAction(type: isDestructive ? .destructiveAction : .defaultAction, title: action, action: perform)
        ]), in: .window(.root))
    }

    /// Puts the keyboard away, whatever field has it.
    func endEditing() {
        self.controller?.view.endEditing(true)
    }

    // MARK: Sending

    func share(_ media: PlumaMusicMedia) {
        self.share(subject: .media(.standalone(media: media), nil))
    }

    /// The app's own window "Share", with the moment of a track (PlumaMusicMoment).
    func share(subject: ShareControllerSubject) {
        self.endEditing()
        self.controller?.present(self.context.sharedContext.makeShareScreen(context: self.context, params: ShareControllerParams(subject: subject, externalShare: false, completed: { [weak self] peerIds in
            self?.shared(with: peerIds)
        })), in: .window(.root))
    }

    /// Says where it went, as the app's own player does.
    private func shared(with peerIds: [EnginePeer.Id]) {
        let context = self.context
        let _ = (context.engine.data.get(EngineDataList(peerIds.map(TelegramEngine.EngineData.Item.Peer.Peer.init)))
        |> deliverOnMainQueue).startStandalone(next: { [weak self] peers in
            guard let self else {
                return
            }
            let strings = self.strings
            let names = peers.compactMap { $0 }.map { peer -> String in
                let name = peer.id == context.account.peerId ? strings.DialogList_SavedMessages : peer.displayTitle(strings: strings, displayOrder: self.presentationData.nameDisplayOrder)
                return name.replacingOccurrences(of: "**", with: "")
            }
            let isSavedMessages = peerIds == [context.account.peerId]
            let text: String
            if isSavedMessages {
                text = strings.Conversation_ForwardTooltip_SavedMessages_One
            } else if names.count == 1 {
                text = strings.Conversation_ForwardTooltip_Chat_One(names[0]).string
            } else if names.count == 2 {
                text = strings.Conversation_ForwardTooltip_TwoChats_One(names[0], names[1]).string
            } else if let first = names.first {
                text = strings.Conversation_ForwardTooltip_ManyChats_One(first, "\(names.count - 1)").string
            } else {
                return
            }
            self.controller?.present(UndoOverlayController(presentationData: self.presentationData, content: .forward(savedMessages: isSavedMessages, text: text), elevatedLayout: self.playback != nil, animateInAsReplacement: false, action: { _ in
                return false
            }), in: .current)
        })
    }

    // MARK: The device

    /// An album that is on the device, to be shown before the server answers and without a network.
    func offlineAlbum(id: Int64) -> PlumaMusicAlbumFull? {
        guard let collection = self.offline.collection(id: .album(id)), case let .album(album) = collection.content else {
            return nil
        }
        return PlumaMusicAlbumFull(album: album, tracks: self.offlineTracks(collection.trackIds))
    }

    func offlinePlaylist(id: Int64) -> PlumaMusicPlaylistFull? {
        guard let collection = self.offline.collection(id: .playlist(id)), case let .playlist(playlist) = collection.content else {
            return nil
        }
        let tracks = self.offlineTracks(collection.trackIds)
        return PlumaMusicPlaylistFull(playlist: playlist, count: Int32(tracks.count), tracks: tracks, owner: nil, hash: 0)
    }

    /// The liked tracks that are on the device; none when they were not downloaded as a whole.
    func offlineLiked() -> [PlumaMusicTrack] {
        return self.offline.collection(id: .liked).map { self.offlineTracks($0.trackIds) } ?? []
    }

    private func offlineTracks(_ ids: [Int64]) -> [PlumaMusicTrack] {
        return ids.compactMap { self.music.offline.track(id: $0) }
    }

    /// Downloads a track, gives up its download, tries it again after a failure, or deletes it from the device.
    func toggleDownload(_ track: PlumaMusicTrack) {
        switch self.offline.status(trackId: track.id) {
        case nil, .failed:
            self.music.offline.download([track])
        case .waiting, .loading, .ready:
            self.music.offline.remove(trackIds: [track.id])
        }
    }

    func toggleDownload(_ content: PlumaMusicOfflineContent, tracks: [PlumaMusicTrack]) {
        switch self.offline.status(collection: content.id) {
        case nil, .failed:
            self.music.offline.download(content, tracks: tracks)
        case .waiting, .loading, .ready:
            self.music.offline.remove(collection: content.id)
        }
    }

    /// Downloads the liked tracks, all of them; stops that, keeping what has come; or deletes them from the device. Thousands of
    /// tracks are gigabytes and hours, so how many there are is said before.
    func toggleLikedDownload() {
        let offline = self.music.offline
        switch self.offline.status(collection: .liked) {
        case .waiting, .loading:
            offline.stop(collection: .liked)
        case let .ready(size):
            let count = self.offline.collection(id: .liked)?.trackIds.count ?? 0
            self.confirm(title: self.strings.Pluma_Music_RemoveDownload, text: "\(self.strings.Pluma_Music_Tracks): \(count) · \(self.sizeText(size))", action: self.strings.Common_Delete, perform: {
                offline.remove(collection: .liked)
            })
        case nil, .failed:
            guard !self.isAskingLiked else {
                return
            }
            self.isAskingLiked = true
            self.likedDisposable.set((plumaMusicWholeLiked(requests: self.music.requests)
            |> deliverOnMainQueue).startStrict(next: { [weak self] tracks in
                self?.isAskingLiked = false
                self?.confirmLikedDownload(tracks)
            }, error: { [weak self] _ in
                guard let self else {
                    return
                }
                self.isAskingLiked = false
                self.toast(self.strings.Pluma_Music_LoadFailed, isDone: false)
            }))
        }
    }

    private func confirmLikedDownload(_ tracks: [PlumaMusicTrack]) {
        let missing = tracks.filter { !$0.isUnavailable && !(self.offline.status(trackId: $0.id)?.isReady ?? false) }
        let offline = self.music.offline
        guard !missing.isEmpty else {
            // Each of them is here already.
            offline.download(.liked, tracks: tracks)
            return
        }
        let size = PlumaMusicSize.estimate(seconds: missing.reduce(0, { $0 + Int64($1.duration) }))
        self.confirm(title: self.strings.Pluma_Music_DownloadAll, text: "\(self.strings.Pluma_Music_Tracks): \(missing.count) · ≈ \(self.sizeText(size))\n\n\(self.strings.Pluma_Music_DownloadAllText)", action: self.strings.Pluma_Music_Download, isDestructive: false, perform: {
            offline.download(.liked, tracks: tracks)
        })
    }

    /// Of a kept list what was liked since it was downloaded comes too. `page` is its beginning, where the new ones are.
    func updateLikedDownload(page: [PlumaMusicTrack]) {
        guard let kept = self.offline.collection(id: .liked) else {
            return
        }
        let ids = Set(kept.trackIds)
        guard page.contains(where: { !$0.isUnavailable && !ids.contains($0.id) }) else {
            return
        }
        let offline = self.music.offline
        self.likedDisposable.set(plumaMusicWholeLiked(requests: self.music.requests).startStrict(next: { tracks in
            offline.update(.liked, tracks: tracks)
        }))
    }

    func sizeText(_ bytes: Int64) -> String {
        let size = PlumaMusicSize.rounded(bytes: bytes)
        let value = String(format: "%.\(size.fractionDigits)f", locale: Locale(identifier: self.strings.baseLanguageCode), size.value)
        switch size.unit {
        case .megabytes:
            return self.strings.FileSize_MB(value).string
        case .gigabytes:
            return self.strings.FileSize_GB(value).string
        }
    }

    /// What the button of a download does now.
    func downloadTitle(_ status: PlumaMusicOfflineStatus?) -> String {
        switch status {
        case nil, .failed:
            return self.strings.Pluma_Music_Download
        case .waiting, .loading:
            return self.strings.Common_Cancel
        case .ready:
            return self.strings.Pluma_Music_RemoveDownload
        }
    }

    /// How a download goes; nil for what is not being downloaded.
    func downloadText(_ status: PlumaMusicOfflineStatus?) -> String? {
        switch status {
        case nil, .ready:
            return nil
        case .waiting:
            return self.strings.Pluma_Music_DownloadWaiting
        case let .loading(share):
            return share > 0.0 ? "\(self.strings.Pluma_Music_Downloading) · \(Int(share * 100.0))%" : self.strings.Pluma_Music_Downloading
        case .failed(.generic):
            return self.strings.Pluma_Music_DownloadFailed
        case .failed(.unavailable):
            return self.strings.Pluma_Music_TrackUnavailable
        case .failed(.noSpace):
            return self.strings.Pluma_Music_DownloadNoSpace
        case .failed(.limit):
            return self.strings.Pluma_Music_DownloadLimit
        }
    }

    // MARK: Tracks

    func tap(_ track: PlumaMusicTrack, in tracks: [PlumaMusicTrack], more: Signal<[PlumaMusicTrack], NoError>? = nil) {
        if track.isUnavailable {
            self.toast(self.strings.Pluma_Music_TrackUnavailable, isDone: false)
        } else {
            self.music.player.tap(track, in: PlumaMusicScreenModel.playable(tracks), more: more)
        }
    }

    /// The whole list from its beginning, or shuffled from any of its tracks.
    func play(_ tracks: [PlumaMusicTrack], shuffled: Bool, more: Signal<[PlumaMusicTrack], NoError>? = nil) {
        let tracks = PlumaMusicScreenModel.playable(tracks)
        guard let first = shuffled ? tracks.randomElement() : tracks.first else {
            self.toast(self.strings.Pluma_Music_TrackUnavailable, isDone: false)
            return
        }
        self.music.player.play(first, in: tracks, shuffle: shuffled, more: more)
    }

    /// Plays an album that is known without its tracks.
    func playAlbum(id: Int64) {
        self.startDisposable.set((self.music.requests.album(id: id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] album in
            self?.play(album.tracks, shuffled: false)
        }, error: { [weak self] error in
            if let self {
                self.toast(self.errorText(error), isDone: false)
            }
        }))
        self.startingRadio = nil
    }

    private static func playable(_ tracks: [PlumaMusicTrack]) -> [PlumaMusicTrack] {
        return tracks.filter { !$0.isUnavailable }
    }

    func playNext(_ tracks: [PlumaMusicTrack]) {
        let hasQueue = self.music.player.hasQueue
        self.music.player.playNext(PlumaMusicScreenModel.playable(tracks))
        if hasQueue {
            self.toast(self.strings.Pluma_Music_PlaysNext)
        }
    }

    func addToQueue(_ tracks: [PlumaMusicTrack]) {
        let hasQueue = self.music.player.hasQueue
        self.music.player.addToQueue(PlumaMusicScreenModel.playable(tracks))
        if hasQueue {
            self.toast(self.strings.Pluma_Music_AddedToQueue)
        }
    }

    /// Starts the radio of a track, an artist or a playlist. A radio of a track begins with it; it goes on from its last
    /// track, as the server's method is made for.
    func playRadio(_ seed: PlumaMusicRadioSeed, first: PlumaMusicTrack? = nil) {
        let requests = self.music.requests
        let limit: Int32 = 30
        func next(after track: PlumaMusicTrack?) -> Signal<[PlumaMusicTrack], NoError> {
            guard let track else {
                return .complete()
            }
            return requests.radio(seed: .track(track.id), limit: limit)
            |> `catch` { _ -> Signal<[PlumaMusicTrack], NoError> in
                return .complete()
            }
        }
        if let first {
            self.music.player.play(first, in: [first], shuffle: false, more: next(after: first) |> mapToSignal { tracks in
                return .single(tracks) |> then(next(after: tracks.last))
            })
            return
        }
        self.startDisposable.set((requests.radio(seed: seed, limit: limit)
        |> deliverOnMainQueue).startStrict(next: { [weak self] tracks in
            guard let self else {
                return
            }
            self.startingRadio = nil
            guard let first = tracks.first else {
                self.toast(self.strings.Pluma_Music_RadioEmpty, isDone: false)
                return
            }
            self.music.player.play(first, in: tracks, shuffle: false, more: next(after: tracks.last))
        }, error: { [weak self] error in
            guard let self else {
                return
            }
            self.startingRadio = nil
            self.toast(self.errorText(error), isDone: false)
        }))
        self.startingRadio = seed
    }

    /// The radio that is being made: the server takes a second or two.
    @Published private(set) var startingRadio: PlumaMusicRadioSeed?
    /// What was asked to play and is not known yet; the last wish counts.
    private let startDisposable = MetaDisposable()

    // MARK: The library

    func toggleSaved(_ item: PlumaMusicItem) {
        PlumaMusicHaptic.tap()
        self.setSaved(item, value: !self.saved.contains(item))
    }

    func setSaved(_ item: PlumaMusicItem, value: Bool, completion: ((Bool) -> Void)? = nil) {
        let _ = (self.music.library.set(item, value: value)
        |> deliverOnMainQueue).startStandalone(error: { [weak self] _ in
            completion?(false)
            if let self {
                self.toast(self.strings.Pluma_Music_ActionFailed, isDone: false)
            }
        }, completed: { [weak self] in
            completion?(true)
            if let self {
                if case .track = item {
                    self.toast(value ? self.strings.Pluma_Music_AddedToLiked : self.strings.Pluma_Music_RemovedFromLiked, page: value ? .liked : nil)
                } else {
                    self.toast(value ? self.strings.Pluma_Music_AddedToLibrary : self.strings.Pluma_Music_RemovedFromLibrary)
                }
            }
        })
    }

    func addToPlaylist(_ tracks: [PlumaMusicTrack]) {
        self.push(PlumaMusicPlaylistPickerScreen(context: self.context, tracks: tracks, added: { [weak self] playlist in
            if let self {
                self.toast(self.strings.Pluma_Music_AddedToPlaylist, page: .playlist(playlist, isSaved: true))
            }
        }))
    }

    /// `picture`: the person's own cover; nil for the one that is drawn of the tracks.
    func setCover(_ playlist: PlumaMusicPlaylist, picture: Data?) {
        let _ = (self.music.requests.setPlaylistCover(playlist, picture: picture)
        |> deliverOnMainQueue).startStandalone(next: { [weak self] _ in
            if let self {
                self.music.library.playlistsChanged()
                self.toast(self.strings.Pluma_Music_CoverChanged)
            }
        }, error: { [weak self] _ in
            if let self {
                self.toast(self.strings.Pluma_Music_ActionFailed, isDone: false)
            }
        })
    }

    func createPlaylist() {
        self.push(PlumaMusicPlaylistEditScreen(context: self.context, mode: .create(tracks: []), completion: { [weak self] playlist in
            self?.open(.playlist(playlist, isSaved: true))
        }))
    }
}

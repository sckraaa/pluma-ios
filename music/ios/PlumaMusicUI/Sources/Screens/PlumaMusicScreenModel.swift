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
    case playlist(PlumaMusicPlaylist, isSaved: Bool)
    case mix(PlumaMusicHomeLayout.Mix, colors: [UInt32])
    case chart(PlumaMusicChart, kind: String)
    case libraryTracks
    case libraryAlbums
    case libraryArtists
    case libraryPlaylists
    case history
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
    @Published private(set) var playback: PlumaMusicPlayer.State?
    @Published private(set) var saved = PlumaMusicLibrary.Ids()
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
    }

    deinit {
        self.disposables.dispose()
        self.startDisposable.dispose()
    }

    func appeared() {
        self.music.library.loadIfNeeded()
    }

    func scrollToTop() {
        self.scrollToTopToken += 1
    }

    // MARK: Navigation

    func open(_ page: PlumaMusicPage) {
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

    func toast(_ text: String, isDone: Bool = true) {
        let content: UndoOverlayContent = isDone ? .succeed(text: text, timeout: 3.0, customUndoText: nil) : .info(title: nil, text: text, timeout: 3.0, customUndoText: nil)
        self.controller?.present(UndoOverlayController(presentationData: self.presentationData, content: content, elevatedLayout: self.playback != nil, action: { _ in
            return true
        }), in: .current)
    }

    /// Why something could not be read.
    func errorText(_ error: PlumaMusicError) -> String {
        switch error {
        case .unavailable:
            return self.strings.Pluma_Music_Unavailable
        case .preparing, .trackUnavailable, .notFound, .limitExceeded, .titleInvalid, .aboutTooLong:
            return self.strings.Pluma_Music_LoadFailed
        }
    }

    func confirm(title: String, text: String, action: String, perform: @escaping () -> Void) {
        self.controller?.present(textAlertController(context: self.context, title: title, text: text, actions: [
            TextAlertAction(type: .genericAction, title: self.strings.Common_Cancel, action: {}),
            TextAlertAction(type: .destructiveAction, title: action, action: perform)
        ]), in: .window(.root))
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
                self.toast(value ? self.strings.Pluma_Music_AddedToLibrary : self.strings.Pluma_Music_RemovedFromLibrary)
            }
        })
    }

    func addToPlaylist(_ tracks: [PlumaMusicTrack]) {
        self.push(PlumaMusicPlaylistPickerScreen(context: self.context, tracks: tracks, added: { [weak self] in
            if let self {
                self.toast(self.strings.Pluma_Music_AddedToPlaylist)
            }
        }))
    }

    func createPlaylist() {
        self.push(PlumaMusicPlaylistEditScreen(context: self.context, mode: .create(tracks: []), completion: { [weak self] playlist in
            self?.open(.playlist(playlist, isSaved: true))
        }))
    }
}

import Foundation
import SwiftSignalKit
import TelegramCore
import TelegramUIPreferences
import AccountContext
import UniversalMediaPlayer
import PeerMessagesMediaPlaylist
import PlumaMusicPlayback
import PlumaMusicSupport

/// The section's side of the app's own player: it starts queues and knows what of the section's tracks plays, from the
/// section or from a chat. The sound, the background, the lock screen and the bar over the chats are the app's.
final class PlumaMusicPlayer {
    enum Phase: Equatable {
        /// The server gets the recording ready, or the sound has not come yet.
        case waiting
        case playing
        case paused
    }

    struct State: Equatable {
        let trackId: Int64
        let phase: Phase
    }

    /// What played before a track was tried for its moment (`tryMoment`).
    private struct BeforePreview {
        let playlist: SharedMediaPlaylist
        let context: AccountContext
        let track: PlumaMusicTrack?
        let position: Double
        let isPlaying: Bool
    }

    private struct Preview {
        let playlist: PlumaMusicTrackQueue
        let trackId: Int64
        let before: BeforePreview?
        /// The app's player has it: it takes a new playlist a moment after it is given one.
        var isStarted = false
    }

    private weak var context: AccountContext?
    /// The section's last queue, while the app's player has it.
    private(set) weak var playlist: PlumaMusicTrackQueue?

    private let statePromise = ValuePromise<State?>(nil, ignoreRepeated: true)
    var state: Signal<State?, NoError> {
        return self.statePromise.get()
    }
    private var currentState: State?
    /// The last state of the app's music player, whatever it plays; nil with nothing.
    private(set) var latest: (account: Account, state: SharedMediaPlayerItemPlaybackState)?
    private var stateDisposable: Disposable?
    private var eventsDisposable: Disposable?

    private var preview: Preview?
    private var previewSeekTimer: SwiftSignalKit.Timer?
    private var previewPosition: Double?

    /// A track that cannot be played: the screens say so.
    var trackFailed: ((PlumaMusicTrack, PlumaMusicError) -> Void)?

    init(context: AccountContext) {
        self.context = context
        self.stateDisposable = (context.sharedContext.mediaManager.musicMediaPlayerState
        |> deliverOnMainQueue).startStrict(next: { [weak self] value in
            self?.update(value)
        })
        self.eventsDisposable = (plumaMusicPlaybackEvents(accountId: context.account.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] event in
            switch event {
            case let .failed(track, error):
                self?.trackFailed?(track, error)
            case .needsResume:
                self?.resumeWhereItWas()
            }
        })
    }

    deinit {
        self.stateDisposable?.dispose()
        self.eventsDisposable?.dispose()
        self.previewSeekTimer?.invalidate()
    }

    private func update(_ value: (Account, SharedMediaPlayerItemPlaybackStateOrLoading, MediaManagerPlayerType)?) {
        guard let (account, stateOrLoading, type) = value, type == .music else {
            self.latest = nil
            self.set(nil)
            return
        }
        guard case let .state(state) = stateOrLoading else {
            // A queue is being changed for another one, or a track for the next; what plays is known in a moment.
            return
        }
        if state.item is SharedMediaPlaylistWaitingItem, let latest = self.latest, latest.state.playlistId.isEqual(to: state.playlistId), latest.state.item.id.isEqual(to: state.item.id), !(latest.state.item is SharedMediaPlaylistWaitingItem) {
            // The document of the track is being replaced: its place is that of the sound that has stopped.
            self.resumePosition = (state.item.id, latest.state.status.position())
        }
        self.latest = (account, state)
        if let preview = self.preview, !preview.isStarted, preview.playlist.id.isEqual(to: state.playlistId) {
            self.preview?.isStarted = true
        }
        guard account.id == self.context?.account.id, !self.isPreview(state.playlistId), let track = plumaMusicTrack(of: state.item) else {
            self.set(nil)
            return
        }
        let phase: Phase
        switch state.status.status {
        case .playing:
            phase = .playing
        case .paused:
            phase = .paused
        case let .buffering(_, whilePlaying, _, _):
            phase = whilePlaying ? .waiting : .paused
        }
        self.set(State(trackId: track.id, phase: phase))
    }

    private var resumePosition: (itemId: SharedMediaPlaylistItemId, position: Double)?

    private func set(_ state: State?) {
        self.currentState = state
        self.statePromise.set(state)
    }

    // MARK: Commands

    /// A tap on a track of a list: the list from it on. The track that plays is paused or goes on.
    func tap(_ track: PlumaMusicTrack, in tracks: [PlumaMusicTrack], more: Signal<[PlumaMusicTrack], NoError>? = nil) {
        if let currentState = self.currentState, currentState.trackId == track.id {
            self.toggle()
        } else {
            self.play(track, in: tracks, more: more)
        }
    }

    /// Plays `tracks` from `track` on, that one from `position` seconds. `shuffle` sets the app's order of playback, which
    /// its player shows; nil leaves it as it is. `more` gives the rest of a list that was read in part, page by page.
    func play(_ track: PlumaMusicTrack, in tracks: [PlumaMusicTrack], position: Double? = nil, shuffle: Bool? = nil, more: Signal<[PlumaMusicTrack], NoError>? = nil) {
        guard let context = self.context, let queue = PlumaMusicQueue(tracks: tracks, startingAt: track.id) else {
            return
        }
        self.preview = nil
        let playlist = self.makePlaylist(context: context, queue: queue, isPreview: false)
        playlist.goesOnAlike = PlumaMusicPlayer.goesOnAlike
        if let more {
            playlist.extensionDisposable.set((more
            |> deliverOnMainQueue).startStrict(next: { [weak playlist] tracks in
                playlist?.extend(with: tracks)
            }, completed: { [weak playlist] in
                playlist?.isExtending = false
            }))
            playlist.isExtending = true
        }
        self.playlist = playlist
        self.set(State(trackId: track.id, phase: .waiting))

        // An explicit place is stronger than the one the app remembers of a long recording (MediaManagerImpl.setPlaylist).
        let control: SharedMediaPlayerControlAction = position.flatMap { .seek($0) } ?? .playback(.play)
        let start: () -> Void = { [weak context] in
            guard let context else {
                return
            }
            context.sharedContext.mediaManager.setPlaylist((context, playlist), type: .music, control: control)
        }
        if let shuffle {
            let _ = (updateMusicPlaybackSettingsInteractively(accountManager: context.sharedContext.accountManager, { settings in
                if shuffle {
                    return settings.withUpdatedOrder(.random)
                }
                return settings.withUpdatedOrder(.regular)
            })
            |> deliverOnMainQueue).startStandalone(completed: start)
        } else {
            start()
        }
    }

    private func makePlaylist(context: AccountContext, queue: PlumaMusicQueue, isPreview: Bool) -> PlumaMusicTrackQueue {
        let playlist = PlumaMusicTrackQueue(context: context, requests: context.engine.plumaMusic, queue: queue, isPreview: isPreview)
        playlist.trackFailed = { [weak self] track, error in
            self?.trackFailed?(track, error)
        }
        playlist.needsResume = { [weak self] in
            self?.resumeWhereItWas()
        }
        playlist.restart = { [weak self] in
            self?.context?.sharedContext.mediaManager.playlistControl(.seek(0.0), type: .music)
        }
        return playlist
    }

    func toggle() {
        self.context?.sharedContext.mediaManager.playlistControl(.playback(.togglePlayPause), type: .music)
    }

    /// Goes to the track before this one, wherever this one is: the button "previous" of the app's player goes back to the
    /// beginning first.
    func previousTrack() {
        guard let mediaManager = self.context?.sharedContext.mediaManager, let playlist = mediaManager.plumaMusicPlaylist else {
            return
        }
        playlist.control(.previous)
        mediaManager.playlistControl(.playback(.play), type: .music)
    }

    /// Goes on from where the account stopped listening.
    func resume(_ place: PlumaMusicPlace) {
        guard let track = place.track else {
            return
        }
        self.play(track, in: place.queue, position: PlumaMusicPosition.takeOver(Double(place.position), duration: Double(track.duration)), shuffle: false)
    }

    /// Whether there is a queue of the section to add to.
    var hasQueue: Bool {
        return self.currentState != nil && self.playlist != nil && self.playlist === self.context?.sharedContext.mediaManager.plumaMusicPlaylist
    }

    /// Puts the tracks after the current one; with nothing of the section playing they begin to play.
    func playNext(_ tracks: [PlumaMusicTrack]) {
        if self.hasQueue, let playlist = self.playlist {
            playlist.playNext(tracks)
        } else if let first = tracks.first {
            self.play(first, in: tracks)
        }
    }

    func addToQueue(_ tracks: [PlumaMusicTrack]) {
        if self.hasQueue, let playlist = self.playlist {
            playlist.addToEnd(tracks)
        } else if let first = tracks.first {
            self.play(first, in: tracks)
        }
    }

    /// Whether music like a queue goes on after its end: the person's choice, on this device.
    private static let goesOnAlikeKey = "pluma_music_goes_on_alike"
    private(set) static var goesOnAlike: Bool {
        get {
            return (UserDefaults.standard.object(forKey: self.goesOnAlikeKey) as? Bool) ?? true
        }
        set {
            UserDefaults.standard.set(newValue, forKey: self.goesOnAlikeKey)
        }
    }

    func setGoesOnAlike(_ value: Bool) {
        PlumaMusicPlayer.goesOnAlike = value
        self.playlist?.goesOnAlike = value
    }

    // MARK: A message of a chat

    /// Plays the track of a message, from its moment if it has one, and then the rest of the chat's music, as the app
    /// plays a music file of a chat.
    func play(location: PeerMessagesPlaylistLocation, chatLocationContextHolder: Atomic<ChatLocationContextHolder?>?, position: Double?) {
        guard let context = self.context else {
            return
        }
        self.preview = nil
        let mediaManager = context.sharedContext.mediaManager
        if let current = mediaManager.plumaMusicPlaylist, current.location.isEqual(to: location) {
            // The same chat from the same message: the app would only rewind what it plays now, which may be another
            // message by this time.
            mediaManager.setPlaylist(nil, type: .music, control: .playback(.pause))
        }
        mediaManager.setPlaylist((context, PeerMessagesMediaPlaylist(context: context, location: location, chatLocationContextHolder: chatLocationContextHolder)), type: .music, control: position.flatMap { .seek($0) } ?? .playback(.play))
    }

    // MARK: Trying a moment

    /// The person moves the line of the moment a track is to be sent with: the track is heard from there. The track that
    /// plays is rewound; any other one begins, and what played before it is kept until `endTrying`.
    func tryMoment(of track: PlumaMusicTrack, at position: Double) {
        guard let context = self.context else {
            return
        }
        let mediaManager = context.sharedContext.mediaManager
        if let preview = self.preview, !preview.isStarted || mediaManager.plumaMusicPlaylist == nil || preview.playlist === mediaManager.plumaMusicPlaylist {
            if preview.trackId == track.id && (!preview.isStarted || mediaManager.plumaMusicPlaylist != nil) {
                self.seekPreview(position)
                return
            }
            if let before = preview.before, before.track?.id == track.id {
                // Back to the track that played before: it is rewound itself, and there is nothing to put back.
                self.preview = nil
                mediaManager.plumaRestoreMusic((before.context, before.playlist), position: position, isPlaying: true)
                return
            }
            self.startPreview(of: track, at: position, before: preview.before, context: context)
            return
        }
        self.preview = nil
        if let latest = self.latest, latest.account.id == context.account.id, plumaMusicTrack(of: latest.state.item)?.id == track.id {
            self.seekPreview(position)
            return
        }
        var before: BeforePreview?
        if let latest = self.latest, let playlist = mediaManager.plumaMusicPlaylist, playlist.id.isEqual(to: latest.state.playlistId) {
            let isPlaying: Bool
            switch latest.state.status.status {
            case .playing:
                isPlaying = true
            case .paused:
                isPlaying = false
            case let .buffering(_, whilePlaying, _, _):
                isPlaying = whilePlaying
            }
            let playlistContext = latest.account.id == context.account.id ? context : context.sharedContext.makeTempAccountContext(account: latest.account)
            before = BeforePreview(playlist: playlist, context: playlistContext, track: plumaMusicTrack(of: latest.state.item), position: latest.state.status.position(), isPlaying: isPlaying)
        }
        self.startPreview(of: track, at: position, before: before, context: context)
    }

    private func startPreview(of track: PlumaMusicTrack, at position: Double, before: BeforePreview?, context: AccountContext) {
        guard let queue = PlumaMusicQueue(tracks: [track], startingAt: track.id) else {
            return
        }
        self.previewSeekTimer?.invalidate()
        self.previewSeekTimer = nil
        let playlist = self.makePlaylist(context: context, queue: queue, isPreview: true)
        self.preview = Preview(playlist: playlist, trackId: track.id, before: before)
        context.sharedContext.mediaManager.setPlaylist((context, playlist), type: .music, control: .seek(position))
    }

    /// The line moves with the finger; the sound follows a few times a second, as every jump may read another part of the
    /// file.
    private func seekPreview(_ position: Double) {
        self.previewPosition = position
        if self.previewSeekTimer != nil {
            return
        }
        self.flushPreviewPosition()
        let timer = SwiftSignalKit.Timer(timeout: 0.25, repeat: true, completion: { [weak self] in
            guard let self else {
                return
            }
            if self.previewPosition == nil {
                self.previewSeekTimer?.invalidate()
                self.previewSeekTimer = nil
            } else {
                self.flushPreviewPosition()
            }
        }, queue: .mainQueue())
        self.previewSeekTimer = timer
        timer.start()
    }

    private func flushPreviewPosition() {
        if let preview = self.preview, !preview.isStarted {
            // What plays now is still the other track.
            return
        }
        guard let position = self.previewPosition, let mediaManager = self.context?.sharedContext.mediaManager else {
            return
        }
        self.previewPosition = nil
        mediaManager.playlistControl(.seek(position), type: .music)
        mediaManager.playlistControl(.playback(.play), type: .music)
    }

    /// The track was sent, or the window closed: what played before is back at its place, paused if it was.
    func endTrying() {
        if self.preview == nil {
            self.flushPreviewPosition()
        }
        self.previewPosition = nil
        guard let preview = self.preview, let mediaManager = self.context?.sharedContext.mediaManager else {
            return
        }
        self.preview = nil
        if preview.isStarted, let current = mediaManager.plumaMusicPlaylist, current !== preview.playlist {
            // The person has turned something else on meanwhile.
            return
        }
        if let before = preview.before {
            mediaManager.plumaRestoreMusic((before.context, before.playlist), position: before.position, isPlaying: before.isPlaying)
        } else {
            mediaManager.setPlaylist(nil, type: .music, control: .playback(.pause))
        }
    }

    func isPreview(_ playlistId: SharedMediaPlaylistId) -> Bool {
        return (playlistId as? PlumaMusicTrackQueueId)?.isPreview ?? false
    }

    /// The section's track the person listens to and its place: not one that is being tried.
    var listening: (track: PlumaMusicTrack, position: Double)? {
        if let preview = self.preview {
            return preview.before.flatMap { before in before.track.flatMap { ($0, before.position) } }
        }
        guard let latest = self.latest, latest.account.id == self.context?.account.id, let track = plumaMusicTrack(of: latest.state.item) else {
            return nil
        }
        return (track, latest.state.status.position())
    }

    // MARK: The app's player

    func isOwn(location: SharedMediaPlaylistLocation?) -> Bool {
        guard let playlist = self.playlist, let location = location as? PeerMessagesPlaylistLocation, case let .custom(_, _, messageId, _, _) = location else {
            return false
        }
        return playlist.contains(messageId: messageId)
    }

    func playQueueTrack(location: SharedMediaPlaylistLocation?, messageId: EngineMessage.Id) -> Bool {
        guard self.isOwn(location: location), let playlist = self.playlist, playlist.contains(messageId: messageId) else {
            return false
        }
        self.playQueueTrack(messageId: messageId, playlist: playlist)
        return true
    }

    func playQueueTrack(messageId: EngineMessage.Id, playlist: PlumaMusicTrackQueue) {
        if playlist.isCurrent(messageId: messageId) {
            self.toggle()
        } else {
            playlist.select(messageId: messageId)
            self.context?.sharedContext.mediaManager.playlistControl(.playback(.play), type: .music)
        }
    }

    private func resumeWhereItWas() {
        guard let mediaManager = self.context?.sharedContext.mediaManager, let latest = self.latest else {
            return
        }
        var position = latest.state.status.position()
        if let resumePosition = self.resumePosition, resumePosition.itemId.isEqual(to: latest.state.item.id) {
            position = resumePosition.position
        }
        self.resumePosition = nil
        var isPaused = false
        if case .paused = latest.state.status.status {
            isPaused = true
        }
        // The player has let the old document go by now, so these wait for the new one.
        mediaManager.playlistControl(.seek(position), type: .music)
        if isPaused {
            mediaManager.playlistControl(.playback(.pause), type: .music)
        }
    }
}

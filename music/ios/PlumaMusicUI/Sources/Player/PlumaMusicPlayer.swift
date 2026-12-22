import Foundation
import SwiftSignalKit
import TelegramCore
import TelegramUIPreferences
import AccountContext
import UniversalMediaPlayer
import PlumaMusicSupport

/// The section's side of the app's own player: it starts queues and knows what of them plays. The sound, the background,
/// the lock screen, the bar over the chats and the big player are the app's.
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

    private weak var context: AccountContext?
    private weak var playlist: PlumaMusicTrackQueue?

    private let statePromise = ValuePromise<State?>(nil, ignoreRepeated: true)
    var state: Signal<State?, NoError> {
        return self.statePromise.get()
    }
    private var currentState: State?
    private var position: Double = 0.0
    private var stateDisposable: Disposable?

    /// A track that cannot be played: the screens say so.
    var trackFailed: ((PlumaMusicTrack, PlumaMusicError) -> Void)?

    init(context: AccountContext) {
        self.context = context
        self.stateDisposable = (context.sharedContext.mediaManager.musicMediaPlayerState
        |> deliverOnMainQueue).startStrict(next: { [weak self] value in
            self?.update(value?.1)
        })
    }

    deinit {
        self.stateDisposable?.dispose()
    }

    private func update(_ value: SharedMediaPlayerItemPlaybackStateOrLoading?) {
        guard let playlist = self.playlist, case let .state(state)? = value, state.playlistId.isEqual(to: playlist.id), let trackId = playlist.trackId(item: state.item) else {
            // `loading`: a queue is being changed for another one; what plays is known in a moment.
            if value == nil || self.playlist == nil {
                self.set(nil)
            }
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
        if !(state.item is SharedMediaPlaylistWaitingItem) {
            self.position = state.status.timestamp
        }
        self.set(State(trackId: trackId, phase: phase))
    }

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
        let playlist = PlumaMusicTrackQueue(context: context, requests: context.engine.plumaMusic, queue: queue)
        playlist.trackFailed = { [weak self] track, error in
            self?.trackFailed?(track, error)
        }
        playlist.needsResume = { [weak self] in
            self?.resumeWhereItWas()
        }
        playlist.restart = { [weak self] in
            self?.context?.sharedContext.mediaManager.playlistControl(.seek(0.0), type: .music)
        }
        if let more {
            playlist.extensionDisposable.set((more
            |> deliverOnMainQueue).startStrict(next: { [weak playlist] tracks in
                playlist?.extend(with: tracks)
            }))
        }
        self.playlist = playlist
        self.position = position ?? 0.0
        self.set(State(trackId: track.id, phase: .waiting))
        PlumaMusicPlaybackReporter.start(playlist: playlist, mediaManager: context.sharedContext.mediaManager, requests: context.engine.plumaMusic)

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

    func toggle() {
        self.context?.sharedContext.mediaManager.playlistControl(.playback(.togglePlayPause), type: .music)
    }

    /// Whether there is a queue of the section to add to.
    var hasQueue: Bool {
        return self.currentState != nil && self.playlist != nil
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
        if playlist.isCurrent(messageId: messageId) {
            self.toggle()
        } else {
            playlist.select(messageId: messageId)
            self.context?.sharedContext.mediaManager.playlistControl(.playback(.play), type: .music)
        }
        return true
    }

    private func resumeWhereItWas() {
        guard let mediaManager = self.context?.sharedContext.mediaManager else {
            return
        }
        let isPaused = self.currentState?.phase == .paused
        // The player has let the old document go by now, so these wait for the new one.
        mediaManager.playlistControl(.seek(self.position), type: .music)
        if isPaused {
            mediaManager.playlistControl(.playback(.pause), type: .music)
        }
    }
}

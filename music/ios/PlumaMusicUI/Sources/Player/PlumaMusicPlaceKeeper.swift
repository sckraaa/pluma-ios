import Foundation
import SwiftSignalKit
import TelegramCore
import AccountContext
import UniversalMediaPlayer
import PlumaMusicPlayback
import PlumaMusicSupport

/// Keeps where the person listens (PlumaMusicPlaceStore) as the app's player goes: the queue with every track, the second
/// every few of them and at a pause.
final class PlumaMusicPlaceKeeper {
    private let accountId: AccountRecordId
    private let store: PlumaMusicPlaceStore
    private weak var player: PlumaMusicPlayer?

    private var playing: (track: PlumaMusicTrack, playlistId: SharedMediaPlaylistId, status: MediaPlayerStatus)?
    private var wasPlaying = false
    private var disposable: Disposable?
    private var timer: SwiftSignalKit.Timer?

    init(context: AccountContext, store: PlumaMusicPlaceStore, player: PlumaMusicPlayer) {
        self.accountId = context.account.id
        self.store = store
        self.player = player
        self.disposable = (context.sharedContext.mediaManager.musicMediaPlayerState
        |> deliverOnMainQueue).startStrict(next: { [weak self] value in
            self?.receive(value.flatMap { ($0.0, $0.1) })
        })
    }

    deinit {
        self.disposable?.dispose()
        self.timer?.invalidate()
    }

    private func receive(_ value: (Account, SharedMediaPlayerItemPlaybackStateOrLoading)?) {
        if case .loading? = value?.1 {
            return
        }
        guard let (account, stateOrLoading) = value, account.id == self.accountId, case let .state(state) = stateOrLoading, !(self.player?.isPreview(state.playlistId) ?? false), let track = plumaMusicTrack(of: state.item) else {
            // The player was closed, or plays something that is not of the section: the last second stays.
            if self.playing != nil {
                self.keep(now: true)
            }
            self.playing = nil
            self.setIsPlaying(false)
            return
        }
        if state.item is SharedMediaPlaylistWaitingItem {
            return
        }
        self.playing = (track, state.playlistId, state.status)
        let isPlaying: Bool
        switch state.status.status {
        case .playing:
            isPlaying = true
        case .paused:
            isPlaying = false
        case .buffering:
            return
        }
        let isStopped = self.wasPlaying && !isPlaying
        self.setIsPlaying(isPlaying)
        if isPlaying || isStopped {
            self.keep(now: isStopped)
        }
    }

    private func setIsPlaying(_ value: Bool) {
        if self.wasPlaying == value {
            return
        }
        self.wasPlaying = value
        self.timer?.invalidate()
        self.timer = nil
        if value {
            let timer = SwiftSignalKit.Timer(timeout: 5.0, repeat: true, completion: { [weak self] in
                self?.keep(now: false)
            }, queue: .mainQueue())
            self.timer = timer
            timer.start()
        }
    }

    private func keep(now: Bool) {
        guard let playing = self.playing else {
            return
        }
        var tracks = [playing.track]
        var index = 0
        if let playlist = self.player?.playlist, playlist.id.isEqual(to: playing.playlistId) {
            let order = playlist.playOrder
            if order.entries[order.index].track.id == playing.track.id {
                (tracks, index) = (order.entries.map(\.track), order.index)
            }
        }
        self.store.keep(tracks: tracks, index: index, position: Int32(playing.status.position()), now: now)
    }
}

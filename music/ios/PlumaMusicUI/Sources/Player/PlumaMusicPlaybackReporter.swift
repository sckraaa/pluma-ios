import Foundation
import QuartzCore
import SwiftSignalKit
import TelegramCore
import AccountContext
import UniversalMediaPlayer
import PlumaMusicPlayback
import PlumaMusicSupport

/// Tells the server what the app's player has of the section's tracks (PlumaMusicPlaybackReports), from the section or
/// from a chat, as long as the account's context lives: the stop is sent whoever closed the player.
final class PlumaMusicPlaybackReporter {
    private let accountId: AccountRecordId
    private let requests: PlumaMusicRequests
    /// A track that is only being tried for its moment is not told of (PlumaMusicPreview).
    private let isPreview: (SharedMediaPlaylistId) -> Bool

    private var reports = PlumaMusicPlaybackReports()
    private var status: (trackId: Int64, playerIndex: Int32, status: MediaPlayerStatus)?
    private var wasPlaying = false
    private var stateDisposable: Disposable?
    private var timer: SwiftSignalKit.Timer?

    init(context: AccountContext, requests: PlumaMusicRequests, isPreview: @escaping (SharedMediaPlaylistId) -> Bool) {
        self.accountId = context.account.id
        self.requests = requests
        self.isPreview = isPreview
        self.stateDisposable = (context.sharedContext.mediaManager.musicMediaPlayerState
        |> deliverOnMainQueue).startStrict(next: { [weak self] value in
            self?.receive(value.flatMap { ($0.0, $0.1) })
        })
    }

    deinit {
        self.stateDisposable?.dispose()
        self.timer?.invalidate()
    }

    private func receive(_ value: (Account, SharedMediaPlayerItemPlaybackStateOrLoading)?) {
        if case .loading? = value?.1 {
            // Between two tracks.
            return
        }
        guard let (account, stateOrLoading) = value, account.id == self.accountId, case let .state(state) = stateOrLoading, !self.isPreview(state.playlistId), let trackId = plumaMusicTrack(of: state.item)?.id else {
            if self.status != nil {
                self.status = nil
                self.update()
            }
            return
        }
        if let status = self.status, status.trackId == trackId, status.playerIndex != state.playerIndex {
            // The same track, begun anew.
            self.status = nil
            self.update()
        }
        switch state.status.status {
        case .playing:
            self.wasPlaying = true
        case .paused:
            self.wasPlaying = false
        case .buffering:
            // The sound that stops for the network is still being listened to; a track that has not begun is not.
            if self.status?.trackId != trackId {
                self.wasPlaying = false
            }
        }
        self.status = (trackId, state.playerIndex, state.status)
        self.update()
    }

    private func update() {
        let now = CACurrentMediaTime()
        var playback: PlumaMusicPlaybackReports.Playback?
        if let (trackId, _, status) = self.status {
            playback = PlumaMusicPlaybackReports.Playback(trackId: trackId, position: status.position(at: now), isPlaying: self.wasPlaying)
        }
        for report in self.reports.update(playback, now: now) {
            self.send(report)
        }
        self.schedule(now: now)
    }

    private func schedule(now: Double) {
        self.timer?.invalidate()
        self.timer = nil
        guard let wakeTime = self.reports.wakeTime else {
            return
        }
        let timer = SwiftSignalKit.Timer(timeout: max(0.1, wakeTime - now), repeat: false, completion: { [weak self] in
            self?.update()
        }, queue: .mainQueue())
        self.timer = timer
        timer.start()
    }

    private func send(_ report: PlumaMusicPlaybackReports.Report) {
        let _ = (self.requests.reportPlayback(trackId: report.trackId, position: report.position, state: report.state)
        |> deliverOnMainQueue).startStandalone(error: { [weak self] error in
            // Any other failure is made good by the next report, and the server forgets a state that is not renewed.
            guard let self, case let .limitExceeded(seconds) = error, report.state == .playing else {
                return
            }
            let now = CACurrentMediaTime()
            self.reports.refused(retryAfter: Double(seconds), now: now)
            self.schedule(now: now)
        })
    }
}

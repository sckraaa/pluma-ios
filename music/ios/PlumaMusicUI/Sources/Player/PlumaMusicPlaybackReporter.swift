import Foundation
import QuartzCore
import SwiftSignalKit
import TelegramCore
import AccountContext
import UniversalMediaPlayer
import PlumaMusicSupport

/// Tells the server what plays of one queue (PlumaMusicPlaybackReports). It lives by its own subscription until the
/// queue is over, so that the stop is sent whoever closed the player.
final class PlumaMusicPlaybackReporter {
    private weak var playlist: PlumaMusicTrackQueue?
    private let playlistId: SharedMediaPlaylistId
    private let requests: PlumaMusicRequests

    private var reports = PlumaMusicPlaybackReports()
    private var status: (trackId: Int64, status: MediaPlayerStatus)?
    private var wasPlaying = false
    private var hasStarted = false
    private var stateDisposable: Disposable?
    private var timer: SwiftSignalKit.Timer?

    static func start(playlist: PlumaMusicTrackQueue, mediaManager: MediaManager, requests: PlumaMusicRequests) {
        let reporter = PlumaMusicPlaybackReporter(playlist: playlist, requests: requests)
        reporter.stateDisposable = (mediaManager.musicMediaPlayerState
        |> deliverOnMainQueue).startStrict(next: { value in
            reporter.receive(value?.1)
        })
    }

    private init(playlist: PlumaMusicTrackQueue, requests: PlumaMusicRequests) {
        self.playlist = playlist
        self.playlistId = playlist.id
        self.requests = requests
    }

    private func receive(_ value: SharedMediaPlayerItemPlaybackStateOrLoading?) {
        guard case let .state(state)? = value, state.playlistId.isEqual(to: self.playlistId), let trackId = self.playlist?.trackId(item: state.item) else {
            // Before the queue has come to the player, its state is of what was there; a load is between two states.
            let isLoading: Bool
            if case .loading? = value {
                isLoading = true
            } else {
                isLoading = false
            }
            if self.playlist == nil || (self.hasStarted && !isLoading) {
                self.finish()
            }
            return
        }
        self.hasStarted = true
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
        self.status = (trackId, state.status)
        self.update()
    }

    private func update() {
        let now = CACurrentMediaTime()
        var playback: PlumaMusicPlaybackReports.Playback?
        if let (trackId, status) = self.status {
            var position = status.timestamp
            if case .playing = status.status, status.generationTimestamp > 0.0 {
                position += max(0.0, now - status.generationTimestamp) * status.baseRate
            }
            if status.duration > 0.0 {
                position = min(position, status.duration)
            }
            playback = PlumaMusicPlaybackReports.Playback(trackId: trackId, position: position, isPlaying: self.wasPlaying)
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

    private func finish() {
        self.status = nil
        self.update()
        self.timer?.invalidate()
        self.timer = nil
        self.stateDisposable?.dispose()
        self.stateDisposable = nil
    }
}

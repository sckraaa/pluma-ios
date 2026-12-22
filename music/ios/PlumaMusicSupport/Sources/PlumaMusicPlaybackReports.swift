import Foundation
import TelegramCore

/// What the server is told of the playback (`plumaMusic.reportPlayback`): a track began or went on, every 60 seconds while
/// it plays, was paused, was stopped. The caller gives every state of the player and sends what comes out.
///
/// Between two tracks of a queue there is a moment without playback; the stop of the first is held back for it, so that
/// those who see what the person listens to do not see it go out and come back.
public struct PlumaMusicPlaybackReports {
    public struct Report: Equatable {
        public let trackId: Int64
        /// In seconds.
        public let position: Int32
        public let state: PlumaMusicPlaybackState

        public init(trackId: Int64, position: Int32, state: PlumaMusicPlaybackState) {
            self.trackId = trackId
            self.position = position
            self.state = state
        }
    }

    public struct Playback: Equatable {
        public let trackId: Int64
        public let position: Double
        public let isPlaying: Bool

        public init(trackId: Int64, position: Double, isPlaying: Bool) {
            self.trackId = trackId
            self.position = position
            self.isPlaying = isPlaying
        }
    }

    static let interval: Double = 60.0
    static let stopDelay: Double = 4.0

    private var playback: Playback?
    /// The last report, and when the next one of the same playback is due.
    private var reported: Report?
    private var nextPlayingTime: Double = 0.0
    private var pendingStop: (report: Report, time: Double)?
    /// The server takes no "playing" before this time.
    private var blockedUntil: Double = 0.0

    public init() {
    }

    /// When `update` is to be called again though nothing changed; nil when it need not be.
    public var wakeTime: Double? {
        var result = self.pendingStop?.time
        if let playback = self.playback, playback.isPlaying {
            let next = max(self.nextPlayingTime, self.blockedUntil)
            result = min(result ?? next, next)
        }
        return result
    }

    /// `playback`: what the player has now, nil when it has none of the section's tracks. Again with the same one when
    /// `wakeTime` comes.
    public mutating func update(_ playback: Playback?, now: Double) -> [Report] {
        var result: [Report] = []
        let previous = self.playback
        self.playback = playback

        if let previous, previous.trackId != playback?.trackId, let reported = self.reported, reported.trackId == previous.trackId, reported.state != .stopped {
            let stop = Report(trackId: previous.trackId, position: Int32(max(0.0, previous.position)), state: .stopped)
            self.reported = stop
            if playback == nil {
                // The player was closed: nothing is about to follow.
                self.pendingStop = nil
                result.append(stop)
            } else {
                self.pendingStop = (stop, now + PlumaMusicPlaybackReports.stopDelay)
            }
        }
        if playback == nil, let pendingStop = self.pendingStop {
            self.pendingStop = nil
            result.append(pendingStop.report)
        }

        if let playback {
            let position = Int32(max(0.0, playback.position))
            if playback.isPlaying {
                let isNew = self.reported?.trackId != playback.trackId || self.reported?.state != .playing
                if isNew {
                    self.nextPlayingTime = min(self.nextPlayingTime, now)
                }
                if now >= max(self.nextPlayingTime, self.blockedUntil) {
                    // It says that the other track is over as well.
                    self.pendingStop = nil
                    self.nextPlayingTime = now + PlumaMusicPlaybackReports.interval
                    let report = Report(trackId: playback.trackId, position: position, state: .playing)
                    self.reported = report
                    result.append(report)
                }
            } else if let reported = self.reported, reported.trackId == playback.trackId, reported.state == .playing {
                let report = Report(trackId: playback.trackId, position: position, state: .paused)
                self.reported = report
                result.append(report)
            }
        }

        if let pendingStop = self.pendingStop, now >= pendingStop.time {
            self.pendingStop = nil
            result.append(pendingStop.report)
        }
        return result
    }

    /// The server took no "playing" now: it is sent again after `seconds`, with the position it has then.
    public mutating func refused(retryAfter seconds: Double, now: Double) {
        self.blockedUntil = now + seconds
        self.nextPlayingTime = min(self.nextPlayingTime, self.blockedUntil)
    }
}

import Foundation
import QuartzCore
import UniversalMediaPlayer

public extension MediaPlayerStatus {
    /// Where the sound is now, in seconds: the status has it for the moment it was made.
    func position(at now: Double = CACurrentMediaTime()) -> Double {
        var position = self.timestamp
        if case .playing = self.status, self.generationTimestamp > 0.0 {
            position += max(0.0, now - self.generationTimestamp) * self.baseRate
        }
        if self.duration > 0.0 {
            position = min(position, self.duration)
        }
        return max(0.0, position)
    }

    /// Whether the person hears it, or is about to.
    var isPlayingOrWaiting: Bool {
        switch self.status {
        case .playing:
            return true
        case .paused:
            return false
        case let .buffering(_, whilePlaying, _, _):
            return whilePlaying
        }
    }
}

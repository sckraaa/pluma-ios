import Foundation
import TelegramCore

/// How long to ask for a track's file. The server holds a request for some seconds while it gets a recording and then
/// says it is still preparing: that is usual for a track nobody has played lately, so the same request is sent again. What
/// goes on failing ends, so that a player does not wait for ever.
public struct PlumaMusicWaiting {
    public enum Decision: Equatable {
        case retry(after: Double)
        case fail(PlumaMusicError)
    }

    /// The longest a track is waited for, in seconds.
    static let limit: Double = 180.0
    /// How many times in a row the section may be out of reach before the track is given up.
    static let unavailableAttempts = 3

    private let startTime: Double
    private var preparingCount = 0
    private var unavailableCount = 0

    public init(startTime: Double) {
        self.startTime = startTime
    }

    public mutating func decide(error: PlumaMusicError, now: Double) -> Decision {
        let delay: Double
        switch error {
        case .preparing:
            self.unavailableCount = 0
            self.preparingCount += 1
            // The request itself waits on the server; the pause only keeps an answer that comes at once from being a loop.
            delay = min(5.0, Double(self.preparingCount))
        case let .limitExceeded(seconds):
            delay = Double(seconds)
        case .unavailable:
            self.unavailableCount += 1
            if self.unavailableCount >= PlumaMusicWaiting.unavailableAttempts {
                return .fail(error)
            }
            delay = 2.0 * Double(self.unavailableCount)
        case .trackUnavailable, .notFound, .titleInvalid, .aboutTooLong:
            return .fail(error)
        }
        if now + delay - self.startTime > PlumaMusicWaiting.limit {
            return .fail(error)
        }
        return .retry(after: delay)
    }
}

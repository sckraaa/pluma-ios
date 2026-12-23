import Foundation
import Postbox
import SwiftSignalKit

// pluma: a track of the Music section as the app's own player and lists take one (ADR 0077 of the server repository,
// section 10): a music file in a message. The track's document comes when it is to play (plumaMusic.getTrackFile); until
// then the file has the names and the cover alone, enough to be shown.

public extension PlumaMusicTrack {
    private func audioAttribute(duration: Int?) -> TelegramMediaFileAttribute {
        return .Audio(isVoice: false, duration: duration ?? Int(self.duration), title: self.title, performer: self.performer, waveform: nil)
    }

    /// The track without its sound.
    var placeholderFile: TelegramMediaFile {
        return TelegramMediaFile(fileId: MediaId(namespace: Namespaces.Media.LocalFile, id: self.id), partialReference: nil, resource: EmptyMediaResource(), previewRepresentations: self.cover?.representations ?? [], videoThumbnails: [], immediateThumbnailData: nil, mimeType: "audio/mp4", size: nil, attributes: [self.audioAttribute(duration: nil)], alternativeRepresentations: [])
    }

    /// The document with the catalog's names and cover, whatever is written in the recording itself.
    func playableFile(_ file: TelegramMediaFile) -> TelegramMediaFile {
        let other = file.attributes.filter { attribute in
            if case .Audio = attribute {
                return false
            }
            return true
        }
        return file
        .withUpdatedAttributes(other + [self.audioAttribute(duration: file.duration.flatMap { $0 >= 1.0 ? Int($0) : nil })])
        .withUpdatedPreviewRepresentations(self.cover?.representations ?? [])
    }

    /// The video of the track's clip as a music file of the app's player, which plays the sound of it as it does any
    /// other; the picture is shown by the section's player. An attribute of a video would make it a video of a chat.
    func clipFile(_ clip: TelegramMediaFile) -> TelegramMediaFile {
        var attributes: [TelegramMediaFileAttribute] = [self.audioAttribute(duration: clip.duration.flatMap { $0 >= 1.0 ? Int($0) : nil })]
        if let dimensions = clip.dimensions {
            attributes.append(.ImageSize(size: dimensions))
        }
        return clip
        .withUpdatedAttributes(attributes)
        .withUpdatedPreviewRepresentations(self.cover?.representations ?? [])
    }
}

public extension TelegramMediaFile {
    /// Whether the player's file is the clip of a track (PlumaMusicTrack.clipFile).
    var isPlumaClip: Bool {
        return self.mimeType.hasPrefix("video/")
    }
}

public extension Message {
    /// The track a message of a chat has, and where it starts.
    var plumaTrackMedia: TelegramMediaPlumaTrack? {
        return self.media.first(where: { $0 is TelegramMediaPlumaTrack }) as? TelegramMediaPlumaTrack
    }

    /// The message with its track as a music file: with the sound, when `file` is there.
    func withPlumaTrackAsFile(_ file: TelegramMediaFile? = nil) -> Message {
        guard let media = self.plumaTrackMedia else {
            return self
        }
        return self.withUpdatedMedia([file.flatMap { media.track.playableFile($0) } ?? media.track.placeholderFile])
    }
}

/// The words of a track. A synced text has the time of its lines.
public struct PlumaMusicLyrics: Equatable {
    public struct Line: Equatable {
        /// In seconds; nil in a text that is not synced.
        public let time: Double?
        public let text: String

        public init(time: Double?, text: String) {
            self.time = time
            self.text = text
        }
    }

    public let isSynced: Bool
    public let lines: [Line]

    public init(isSynced: Bool, lines: [Line]) {
        self.isSynced = isSynced
        self.lines = lines
    }

    /// The line sung at `time`: the last one that has begun; nil before the first and in a text without times.
    public func line(at time: Double) -> Int? {
        guard self.isSynced else {
            return nil
        }
        return self.lines.lastIndex(where: { line in
            return line.time.flatMap { $0 <= time } ?? false
        })
    }
}

/// How long to ask for a recording. The server holds a request for some seconds while it gets a recording and then says
/// it is still preparing: that is usual for a track nobody has played lately, so the same request is sent again. What goes
/// on failing ends, so that a player does not wait for ever.
public struct PlumaMusicWaiting {
    public enum Decision: Equatable {
        case retry(after: Double)
        case fail(PlumaMusicError)
    }

    /// The longest a recording is waited for, in seconds.
    static let limit: Double = 180.0
    /// How many times in a row the section may be out of reach before the recording is given up.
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
        case .trackUnavailable, .notFound, .titleInvalid, .aboutTooLong, .transferLinkInvalid, .transferFileInvalid, .transfersTooMany:
            return .fail(error)
        }
        if now + delay - self.startTime > PlumaMusicWaiting.limit {
            return .fail(error)
        }
        return .retry(after: delay)
    }
}

/// `request` sent again until the server has the recording (PlumaMusicWaiting).
func plumaMusicPrepared<T>(_ request: @escaping () -> Signal<T, PlumaMusicError>) -> Signal<T, PlumaMusicError> {
    func attempt(_ waiting: PlumaMusicWaiting) -> Signal<T, PlumaMusicError> {
        return request()
        |> `catch` { error -> Signal<T, PlumaMusicError> in
            var waiting = waiting
            switch waiting.decide(error: error, now: CFAbsoluteTimeGetCurrent()) {
            case let .retry(after):
                return .complete()
                |> delay(after, queue: Queue.concurrentDefaultQueue())
                |> then(attempt(waiting))
            case let .fail(error):
                return .fail(error)
            }
        }
    }
    return Signal { subscriber in
        return attempt(PlumaMusicWaiting(startTime: CFAbsoluteTimeGetCurrent())).start(next: subscriber.putNext, error: subscriber.putError, completed: subscriber.putCompletion)
    }
}

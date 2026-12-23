import Foundation
import SwiftSignalKit
import TelegramCore
import AccountContext

private struct PlumaMusicWaitingItemStableId: Hashable {
    let messageId: EngineMessage.Id
}

/// A track of a playlist while the server gets its recording ready: everything but the sound.
public final class PlumaMusicWaitingItem: SharedMediaPlaylistWaitingItem, SharedMediaPlaylistTrackItem {
    public let id: SharedMediaPlaylistItemId
    public let stableId: AnyHashable
    public let playbackData: SharedMediaPlaybackData? = nil
    public let displayData: SharedMediaPlaybackDisplayData?
    public let plumaTrack: PlumaMusicTrack?

    public init(message: EngineRawMessage, track: PlumaMusicTrack, displayData: SharedMediaPlaybackDisplayData?) {
        self.id = PeerMessagesMediaPlaylistItemId(messageId: message.id, messageIndex: message.index)
        self.stableId = PlumaMusicWaitingItemStableId(messageId: message.id)
        self.displayData = displayData
        self.plumaTrack = track
    }

    public var duration: Double {
        return Double(self.plumaTrack?.duration ?? 0)
    }
}

/// The section's track an item of the app's player is, wherever it plays from: the section or a chat.
public func plumaMusicTrack(of item: SharedMediaPlaylistItem?) -> PlumaMusicTrack? {
    return (item as? SharedMediaPlaylistTrackItem)?.plumaTrack
}

public enum PlumaMusicPlaybackEvent {
    /// A track the player had to give up.
    case failed(PlumaMusicTrack, PlumaMusicError)
    /// The document of the current track is another one: what played has stopped, and goes on where it was once the new one
    /// is there.
    case needsResume
}

private let eventsPipe = ValuePipe<(AccountRecordId, PlumaMusicPlaybackEvent)>()

/// What a chat's playlist has to say of the section's tracks (PlumaMusicMessageTracks).
public func plumaMusicPlaybackEvents(accountId: AccountRecordId) -> Signal<PlumaMusicPlaybackEvent, NoError> {
    return eventsPipe.signal()
    |> filter { $0.0 == accountId }
    |> map { $0.1 }
}

/// The section's tracks among the messages of a chat the player goes through: a message with a track has no document, so
/// it is asked for when the player comes to the message, and that of the message after it while this one plays.
public final class PlumaMusicMessageTracks {
    /// Tracks in a row that cannot be played: after so many the player stops instead of running through the chat.
    private static let maxFailures = 5
    private static let maxReloads = 3

    private let accountId: AccountRecordId
    private let engine: TelegramEngine
    private let changed: () -> Void
    private let failed: (_ goesOn: Bool) -> Void

    private var files: [Int64: TelegramMediaFile] = [:]
    private var currentMessageId: EngineMessage.Id?
    private var currentTrack: PlumaMusicTrack?
    private var nextTrackId: Int64?
    /// The person asked for the first message itself: nothing else plays instead of it.
    private var isFirst = true
    private var failureCount = 0
    private var reloadCount = 0

    private let currentDisposable = MetaDisposable()
    private let nextDisposable = MetaDisposable()
    private var replacedDisposable: Disposable?
    private var clipDisposable: Disposable?

    /// `changed`: a message has its document now. `failed`: the current one has none; `goesOn`, the next one is to play.
    public init(context: AccountContext, changed: @escaping () -> Void, failed: @escaping (_ goesOn: Bool) -> Void) {
        self.accountId = context.account.id
        self.engine = context.engine
        self.changed = changed
        self.failed = failed
        self.replacedDisposable = (context.engine.plumaMusic.replacedTrackFiles()
        |> deliverOnMainQueue).startStrict(next: { [weak self] trackId in
            self?.fileReplaced(trackId: trackId)
        })
        self.clipDisposable = (PlumaMusicClipPlayback.shared.changed
        |> deliverOnMainQueue).startStrict(next: { [weak self] _ in
            if let self, self.currentTrack != nil {
                self.changed()
            }
        })
    }

    deinit {
        self.clipDisposable?.dispose()
        self.currentDisposable.dispose()
        self.nextDisposable.dispose()
        self.replacedDisposable?.dispose()
    }

    /// The message with its track as a music file, with the sound if it has come.
    public func message(_ message: EngineRawMessage) -> EngineRawMessage {
        if message.id == self.currentMessageId, let track = message.plumaTrackMedia?.track, let clip = PlumaMusicClipPlayback.shared.file(of: track.id, accountId: self.accountId) {
            return message.withUpdatedMedia([clip])
        }
        return message.withPlumaTrackAsFile(message.plumaTrackMedia.flatMap { self.files[$0.track.id] })
    }

    public func isWaiting(_ message: EngineRawMessage) -> Bool {
        return message.plumaTrackMedia.flatMap { self.files[$0.track.id] == nil } ?? false
    }

    /// The player has come to `current`, and `next` follows; true while `current` has no document yet.
    public func update(current: EngineRawMessage?, next: EngineRawMessage?) -> Bool {
        assert(Queue.mainQueue().isCurrent())
        PlumaMusicClipPlayback.shared.moved(to: current?.plumaTrackMedia?.track.id, accountId: self.accountId)
        guard let current, let track = current.plumaTrackMedia?.track else {
            if let current {
                self.currentMessageId = current.id
                self.isFirst = false
                self.failureCount = 0
                self.loadNext(next)
            }
            self.currentTrack = nil
            self.currentDisposable.set(nil)
            return false
        }
        if self.currentMessageId != current.id {
            if self.currentMessageId != nil {
                self.isFirst = false
            }
            self.currentMessageId = current.id
            self.reloadCount = 0
        }
        if self.files[track.id] == nil {
            self.files[track.id] = self.engine.plumaMusicOffline.file(trackId: track.id)
        }
        if self.files[track.id] != nil {
            self.currentTrack = track
            self.currentDisposable.set(nil)
            self.loadNext(next)
            return false
        }
        if self.currentTrack?.id != track.id {
            self.currentTrack = track
            self.load(track)
        }
        return true
    }

    private func load(_ track: PlumaMusicTrack) {
        // Nothing is read ahead while the person waits for this one.
        self.nextTrackId = nil
        self.nextDisposable.set(nil)
        self.currentDisposable.set((self.engine.plumaMusic.preparedTrackFile(id: track.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] result in
            guard let self else {
                return
            }
            self.files[track.id] = track.playableFile(result.file)
            self.failureCount = 0
            self.changed()
        }, error: { [weak self] error in
            self?.giveUp(track, error)
        }))
    }

    private func giveUp(_ track: PlumaMusicTrack, _ error: PlumaMusicError) {
        self.currentTrack = nil
        self.failureCount += 1
        eventsPipe.putNext((self.accountId, .failed(track, error)))
        // Only what is wrong with this track alone lets the player go on: when the section is out of reach, so are the rest.
        let isTracksOwn = error == .trackUnavailable || error == .notFound
        self.failed(!self.isFirst && isTracksOwn && self.failureCount < PlumaMusicMessageTracks.maxFailures)
    }

    private func loadNext(_ next: EngineRawMessage?) {
        let track = next?.plumaTrackMedia?.track
        if self.nextTrackId == track?.id {
            return
        }
        self.nextTrackId = track?.id
        guard let track, self.files[track.id] == nil, self.engine.plumaMusicOffline.file(trackId: track.id) == nil else {
            self.nextDisposable.set(nil)
            return
        }
        // A failure here is nobody's yet: the document is asked for again when the player comes to the message.
        self.nextDisposable.set((self.engine.plumaMusic.preparedTrackFile(id: track.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] result in
            guard let self else {
                return
            }
            self.files[track.id] = track.playableFile(result.file)
            self.changed()
        }))
    }

    private func fileReplaced(trackId: Int64) {
        guard self.files.removeValue(forKey: trackId) != nil else {
            return
        }
        if self.nextTrackId == trackId {
            self.nextTrackId = nil
        }
        guard let track = self.currentTrack, track.id == trackId else {
            self.changed()
            return
        }
        self.reloadCount += 1
        if self.reloadCount > PlumaMusicMessageTracks.maxReloads {
            self.isFirst = true
            self.giveUp(track, .unavailable)
            return
        }
        self.currentTrack = nil
        self.changed()
        eventsPipe.putNext((self.accountId, .needsResume))
    }
}

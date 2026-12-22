import Foundation
import SwiftSignalKit
import TelegramCore
import TelegramUIPreferences
import AccountContext
import PeerMessagesMediaPlaylist
import PlumaMusicSupport

/// The identity of a queue of the section: two of them are never the same playlist, whatever they begin with. The app's
/// player shows the queue as it shows a profile's music, so the rows of its list look for that playlist's state.
struct PlumaMusicTrackQueueId: SharedMediaPlaylistId {
    let token: Int
    let accountPeerId: EnginePeer.Id

    private static let nextToken = Atomic<Int>(value: 0)

    init(accountPeerId: EnginePeer.Id) {
        self.token = PlumaMusicTrackQueueId.nextToken.modify { $0 + 1 }
        self.accountPeerId = accountPeerId
    }

    func isEqual(to: SharedMediaPlaylistId) -> Bool {
        if let to = to as? PlumaMusicTrackQueueId {
            return self.token == to.token
        }
        if let to = to as? PeerMessagesMediaPlaylistId {
            return to == .savedMusic(self.accountPeerId)
        }
        return false
    }
}

private struct PlumaMusicWaitingItemStableId: Hashable {
    let messageId: Int32
}

/// The current track while the server gets its recording ready: everything but the sound.
final class PlumaMusicWaitingItem: SharedMediaPlaylistWaitingItem {
    let id: SharedMediaPlaylistItemId
    let stableId: AnyHashable
    let playbackData: SharedMediaPlaybackData? = nil
    let displayData: SharedMediaPlaybackDisplayData?
    let duration: Double
    let cover: TelegramMediaImage?

    init(message: EngineRawMessage, track: PlumaMusicTrack) {
        self.id = PeerMessagesMediaPlaylistItemId(messageId: message.id, messageIndex: message.index)
        self.stableId = PlumaMusicWaitingItemStableId(messageId: message.id.id)
        self.displayData = MessageMediaPlaylistItem(message: message, isSavedMusic: false).displayData
        self.duration = Double(track.duration)
        self.cover = track.cover
    }
}

/// A queue of the section's tracks in the app's own player: the messages around the documents of the tracks, one by one,
/// as each document comes (`plumaMusic.getTrackFile`). The document of the next track is asked for while the current one
/// plays, so that a recording the server has to get first is there in time.
final class PlumaMusicTrackQueue: SharedMediaPlaylist {
    private enum Failure {
        /// The person asked for this very track: nothing else plays instead of it.
        case stop
        /// The queue came to it by itself: it goes on.
        case skip
    }

    let id: SharedMediaPlaylistId
    var currentItemDisappeared: (() -> Void)?

    private let accountPeerId: EnginePeer.Id
    private let engine: TelegramEngine
    private let requests: PlumaMusicRequests

    private var queue: PlumaMusicQueue
    private var files: [Int64: TelegramMediaFile] = [:]
    private var playedToEnd = false
    /// Tracks in a row that could not be played, and the times the current one was read anew.
    private var failedCount = 0
    private var reloadCount = 0

    private let loadDisposable = MetaDisposable()
    private let nextDisposable = MetaDisposable()
    private let nextFetchDisposable = MetaDisposable()
    private var replacedDisposable: Disposable?

    /// The rest of the list the queue was made of, while it is being read.
    let extensionDisposable = MetaDisposable()

    /// A track the player had to give up.
    var trackFailed: ((PlumaMusicTrack, PlumaMusicError) -> Void)?
    /// The document of the current track is another one: what plays now stops, and goes on where it was once the new one
    /// is there. Called with the state already waiting.
    var needsResume: (() -> Void)?
    /// Goes back to the beginning of the current track.
    var restart: (() -> Void)?

    private let stateValue = Promise<SharedMediaPlaylistState>()
    var state: Signal<SharedMediaPlaylistState, NoError> {
        return self.stateValue.get()
    }

    private let messagesPromise = Promise<([EngineRawMessage], Int32, Bool)>()

    init(context: AccountContext, requests: PlumaMusicRequests, queue: PlumaMusicQueue) {
        assert(Queue.mainQueue().isCurrent())
        self.id = PlumaMusicTrackQueueId(accountPeerId: context.account.peerId)
        self.accountPeerId = context.account.peerId
        self.engine = context.engine
        self.requests = requests
        self.queue = queue

        self.replacedDisposable = (requests.replacedTrackFiles()
        |> deliverOnMainQueue).startStrict(next: { [weak self] trackId in
            self?.fileReplaced(trackId: trackId)
        })
        self.updateMessages()
        self.load(failure: .stop)
    }

    deinit {
        self.extensionDisposable.dispose()
        self.loadDisposable.dispose()
        self.nextDisposable.dispose()
        self.nextFetchDisposable.dispose()
        self.replacedDisposable?.dispose()
    }


    /// The app's player opens its list of the queue by this.
    var location: SharedMediaPlaylistLocation {
        return PeerMessagesPlaylistLocation.custom(messages: self.messagesPromise.get(), canReorder: false, at: self.messageId(self.queue.current), loadMore: nil, hidePanel: false)
    }

    var looping: MusicPlaybackSettingsLooping {
        return self.queue.looping
    }

    func setOrder(_ order: MusicPlaybackSettingsOrder) {
        if self.queue.order != order {
            self.queue.setOrder(order)
            self.queueUpdated()
        }
    }

    func setLooping(_ looping: MusicPlaybackSettingsLooping) {
        if self.queue.looping != looping {
            self.queue.looping = looping
            self.queueUpdated()
        }
    }

    func control(_ action: SharedMediaPlaylistControlAction) {
        assert(Queue.mainQueue().isCurrent())
        switch action {
        case .next:
            if self.queue.advance() {
                self.moved(failure: .skip)
            } else {
                self.playedToEnd = true
                self.updateState()
            }
        case .previous:
            if self.queue.goBack() {
                self.moved(failure: .skip)
            } else {
                self.restart?()
            }
        }
    }

    func onItemPlaybackStarted(_ item: SharedMediaPlaylistItem) {
        self.failedCount = 0
    }

    private func entry(messageId: EngineMessage.Id) -> PlumaMusicQueue.Entry? {
        guard messageId.peerId == self.accountPeerId, messageId.namespace == Namespaces.Message.Local else {
            return nil
        }
        return self.queue.entry(messageId: messageId.id)
    }

    /// The track of an item of the app's player.
    func trackId(item: SharedMediaPlaylistItem) -> Int64? {
        return (item.id as? PeerMessagesMediaPlaylistItemId).flatMap { self.entry(messageId: $0.messageId) }?.track.id
    }

    func contains(messageId: EngineMessage.Id) -> Bool {
        return self.entry(messageId: messageId) != nil
    }

    func isCurrent(messageId: EngineMessage.Id) -> Bool {
        return self.entry(messageId: messageId) == self.queue.current
    }

    /// Goes to a track of the queue the person chose.
    func select(messageId: EngineMessage.Id) {
        guard let entry = self.entry(messageId: messageId), entry != self.queue.current, self.queue.select(trackId: entry.track.id) else {
            return
        }
        self.moved(failure: .stop)
    }

    func playNext(_ tracks: [PlumaMusicTrack]) {
        self.queue.playNext(tracks)
        self.updateMessages()
        self.queueUpdated()
    }

    func extend(with tracks: [PlumaMusicTrack]) {
        self.queue.extend(with: tracks)
        self.updateMessages()
        self.queueUpdated()
    }

    func addToEnd(_ tracks: [PlumaMusicTrack]) {
        self.queue.addToEnd(tracks)
        self.updateMessages()
        self.queueUpdated()
    }

    // MARK: Loading

    private func moved(failure: Failure) {
        self.playedToEnd = false
        self.reloadCount = 0
        self.load(failure: failure)
    }

    private func load(failure: Failure) {
        let entry = self.queue.current
        self.updateState()
        if self.files[entry.track.id] != nil {
            self.loadDisposable.set(nil)
            self.loadNext()
            return
        }
        // Nothing is read ahead while the person waits for this one.
        self.nextDisposable.set(nil)
        self.nextFetchDisposable.set(nil)
        self.loadDisposable.set((plumaMusicTrackFile(requests: self.requests, trackId: entry.track.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] file in
            guard let self else {
                return
            }
            self.received(file, track: entry.track)
            self.loadNext()
        }, error: { [weak self] error in
            self?.failed(entry: entry, error: error, failure: failure)
        }))
    }

    private func received(_ file: PlumaMusicTrackFile, track: PlumaMusicTrack) {
        self.files[track.id] = plumaMusicPlayableFile(file.file, track: track)
        self.updateMessages()
        self.updateState()
    }

    private func failed(entry: PlumaMusicQueue.Entry, error: PlumaMusicError, failure: Failure) {
        self.trackFailed?(entry.track, error)
        self.failedCount += 1
        // Only what is wrong with this track alone lets the queue go on: when the section is out of reach, so are the rest.
        let isTracksOwn = error == .trackUnavailable || error == .notFound
        if case .skip = failure, isTracksOwn, self.failedCount < self.queue.entries.count, self.queue.advance() {
            self.moved(failure: .skip)
        } else {
            self.currentItemDisappeared?()
        }
    }

    private func loadNext() {
        guard let next = self.queue.next, next.track.id != self.queue.current.track.id else {
            self.nextDisposable.set(nil)
            self.nextFetchDisposable.set(nil)
            return
        }
        if self.files[next.track.id] != nil {
            self.nextDisposable.set(nil)
            self.fetchNext()
            return
        }
        // A failure here is nobody's yet: the queue asks again when it comes to the track.
        self.nextDisposable.set((plumaMusicTrackFile(requests: self.requests, trackId: next.track.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] file in
            guard let self else {
                return
            }
            self.received(file, track: next.track)
            self.fetchNext()
        }))
    }

    /// Reads the next track's file once the current one is whole. The app's player does it itself in the regular order, for
    /// its `previousItem` (SharedMediaPlayer.updatePrefetchItems).
    private func fetchNext() {
        guard self.queue.order != .regular, let current = self.files[self.queue.current.track.id], let next = self.queue.next, let nextFile = self.files[next.track.id] else {
            self.nextFetchDisposable.set(nil)
            return
        }
        let engine = self.engine
        self.nextFetchDisposable.set((engine.resources.data(resource: EngineMediaResource(current.resource))
        |> filter { $0.isComplete }
        |> take(1)
        |> mapToSignal { _ -> Signal<Never, NoError> in
            return engine.resources.fetch(reference: FileMediaReference.standalone(media: nextFile).resourceReference(nextFile.resource), userLocation: .other, userContentType: .audio)
            |> ignoreValues
            |> `catch` { _ -> Signal<Never, NoError> in
                return .complete()
            }
        }).startStrict())
    }

    private func fileReplaced(trackId: Int64) {
        guard self.files.removeValue(forKey: trackId) != nil else {
            return
        }
        self.updateMessages()
        if self.queue.current.track.id == trackId {
            self.reloadCount += 1
            if self.reloadCount > 3 {
                self.failed(entry: self.queue.current, error: .unavailable, failure: .stop)
                return
            }
            self.load(failure: .stop)
            self.needsResume?()
        } else if self.queue.next?.track.id == trackId {
            self.loadNext()
        }
    }

    // MARK: State

    private func queueUpdated() {
        self.updateState()
        if self.files[self.queue.current.track.id] != nil {
            self.loadNext()
        }
    }

    private func updateState() {
        let current = self.queue.current
        let isReady = self.files[current.track.id] != nil
        // The app's player takes `previousItem` for what "next" goes to: in a chat the next track is an earlier message. Its
        // bar shows it on that side, and reads it ahead.
        self.stateValue.set(.single(SharedMediaPlaylistState(loading: !isReady, playedToEnd: self.playedToEnd, item: self.item(current), nextItem: self.queue.previous.map(self.item), previousItem: self.queue.next.map(self.item), order: self.queue.order, looping: self.queue.looping)))
    }

    private func item(_ entry: PlumaMusicQueue.Entry) -> SharedMediaPlaylistItem {
        let message = self.message(entry)
        if self.files[entry.track.id] != nil {
            return MessageMediaPlaylistItem(message: message, isSavedMusic: false)
        }
        return PlumaMusicWaitingItem(message: message, track: entry.track)
    }

    private func updateMessages() {
        let messages = self.queue.entries.map(self.message)
        self.messagesPromise.set(.single((messages, Int32(messages.count), false)))
    }

    private func messageId(_ entry: PlumaMusicQueue.Entry) -> EngineMessage.Id {
        return EngineMessage.Id(peerId: self.accountPeerId, namespace: Namespaces.Message.Local, id: entry.messageId)
    }

    /// A message around the track, as upstream has one for a profile's music (PeerMessagesPlaylistLocation.savedMusic).
    /// Without the document yet it is only to be shown.
    private func message(_ entry: PlumaMusicQueue.Entry) -> EngineRawMessage {
        let file = self.files[entry.track.id] ?? plumaMusicPlaceholderFile(track: entry.track)
        return EngineRawMessage(stableId: UInt32(entry.messageId), stableVersion: 0, id: self.messageId(entry), globallyUniqueId: nil, groupingKey: nil, groupInfo: nil, threadId: nil, timestamp: 0, flags: [], tags: [.music], globalTags: [], localTags: [], customTags: [], forwardInfo: nil, author: nil, text: "", attributes: [], media: [file], peers: EngineSimpleDictionary(), associatedMessages: EngineSimpleDictionary(), associatedMessageIds: [], associatedMedia: [:], associatedThreadInfo: nil, associatedStories: [:])
    }
}

/// The track's document, asked for until the server has the recording (PlumaMusicWaiting).
func plumaMusicTrackFile(requests: PlumaMusicRequests, trackId: Int64) -> Signal<PlumaMusicTrackFile, PlumaMusicError> {
    func attempt(_ waiting: PlumaMusicWaiting) -> Signal<PlumaMusicTrackFile, PlumaMusicError> {
        return requests.trackFile(id: trackId)
        |> `catch` { error -> Signal<PlumaMusicTrackFile, PlumaMusicError> in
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

private func plumaMusicAttributes(track: PlumaMusicTrack, duration: Int?) -> [TelegramMediaFileAttribute] {
    return [.Audio(isVoice: false, duration: duration ?? Int(track.duration), title: track.title, performer: track.performer, waveform: nil)]
}

/// The document with the catalog's names and cover, whatever is written in the recording itself.
private func plumaMusicPlayableFile(_ file: TelegramMediaFile, track: PlumaMusicTrack) -> TelegramMediaFile {
    let other = file.attributes.filter { attribute in
        if case .Audio = attribute {
            return false
        }
        return true
    }
    return file
    .withUpdatedAttributes(other + plumaMusicAttributes(track: track, duration: file.duration.flatMap { $0 >= 1.0 ? Int($0) : nil }))
    .withUpdatedPreviewRepresentations(track.cover?.representations ?? [])
}

private func plumaMusicPlaceholderFile(track: PlumaMusicTrack) -> TelegramMediaFile {
    return TelegramMediaFile(fileId: EngineMedia.Id(namespace: Namespaces.Media.LocalFile, id: track.id), partialReference: nil, resource: EmptyMediaResource(), previewRepresentations: track.cover?.representations ?? [], videoThumbnails: [], immediateThumbnailData: nil, mimeType: "audio/mp4", size: nil, attributes: plumaMusicAttributes(track: track, duration: nil), alternativeRepresentations: [])
}

import Foundation
import SwiftSignalKit
import TelegramCore
import TelegramUIPreferences
import AccountContext
import PeerMessagesMediaPlaylist
import PlumaMusicPlayback
import PlumaMusicSupport

/// The identity of a queue of the section: two of them are never the same playlist, whatever they begin with. The app's
/// player shows the queue as it shows a profile's music, so the rows of its list look for that playlist's state.
struct PlumaMusicTrackQueueId: SharedMediaPlaylistId {
    let token: Int
    let accountPeerId: EnginePeer.Id
    /// A track that is only being tried for its moment (PlumaMusicPlayer.tryMoment).
    let isPreview: Bool

    private static let nextToken = Atomic<Int>(value: 0)

    init(accountPeerId: EnginePeer.Id, isPreview: Bool) {
        self.token = PlumaMusicTrackQueueId.nextToken.modify { $0 + 1 }
        self.accountPeerId = accountPeerId
        self.isPreview = isPreview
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

    private let accountId: AccountRecordId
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
    private var clipDisposable: Disposable?

    /// The rest of the list the queue was made of, while it is being read.
    let extensionDisposable = MetaDisposable()
    var isExtending = false

    /// When the list is over, music like it goes on (the radio of its last track).
    var goesOnAlike = false {
        didSet {
            if self.goesOnAlike != oldValue {
                self.extendAlikeIfNeeded()
            }
        }
    }
    private var alikeSeed: Int64?
    private let alikeDisposable = MetaDisposable()

    /// The queue as it is now, for the player's own list.
    private let queuePromise = ValuePromise<PlumaMusicQueue?>(nil, ignoreRepeated: true)
    var queueSignal: Signal<PlumaMusicQueue?, NoError> {
        return self.queuePromise.get()
    }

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

    private let isPreview: Bool

    init(context: AccountContext, requests: PlumaMusicRequests, queue: PlumaMusicQueue, isPreview: Bool) {
        assert(Queue.mainQueue().isCurrent())
        self.id = PlumaMusicTrackQueueId(accountPeerId: context.account.peerId, isPreview: isPreview)
        self.isPreview = isPreview
        self.accountId = context.account.id
        self.accountPeerId = context.account.peerId
        self.engine = context.engine
        self.requests = requests
        self.queue = queue

        self.replacedDisposable = (requests.replacedTrackFiles()
        |> deliverOnMainQueue).startStrict(next: { [weak self] trackId in
            self?.fileReplaced(trackId: trackId)
        })
        if !isPreview {
            self.clipDisposable = (PlumaMusicClipPlayback.shared.changed
            |> deliverOnMainQueue).startStrict(next: { [weak self] _ in
                self?.updateMessages()
                self?.updateState()
            })
            PlumaMusicClipPlayback.shared.moved(to: queue.current.track.id, accountId: context.account.id)
        }
        self.updateMessages()
        self.load(failure: .stop)
    }

    deinit {
        self.clipDisposable?.dispose()
        self.extensionDisposable.dispose()
        self.alikeDisposable.dispose()
        self.loadDisposable.dispose()
        self.nextDisposable.dispose()
        self.nextFetchDisposable.dispose()
        self.replacedDisposable?.dispose()
    }


    /// The app's player opens its list of the queue by this.
    var location: SharedMediaPlaylistLocation {
        return PeerMessagesPlaylistLocation.custom(messages: self.messagesPromise.get(), canReorder: false, at: self.messageId(self.queue.current), loadMore: nil, hidePanel: self.isPreview)
    }

    var looping: MusicPlaybackSettingsLooping {
        return self.queue.looping
    }

    /// All the tracks as they play, and the place of the current one.
    var playOrder: (entries: [PlumaMusicQueue.Entry], index: Int) {
        return self.queue.playOrder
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

    func remove(trackId: Int64) {
        self.queue.remove(trackId: trackId)
        self.updateMessages()
        self.queueUpdated()
    }

    /// Moves a track of those still to play, by their places among them.
    func moveUpcoming(from: Int, to: Int) {
        self.queue.moveUpcoming(from: from, to: to)
        self.updateMessages()
        self.queueUpdated()
    }

    func addToEnd(_ tracks: [PlumaMusicTrack]) {
        self.queue.addToEnd(tracks)
        self.updateMessages()
        self.queueUpdated()
    }

    // MARK: Loading

    /// Asks for more of the same kind while the last track plays, so that it comes without a break.
    private func extendAlikeIfNeeded() {
        guard self.goesOnAlike, !self.isPreview, !self.isExtending, self.queue.looping == .none, self.queue.next == nil, let last = self.queue.last else {
            return
        }
        if self.alikeSeed == last.track.id {
            return
        }
        self.alikeSeed = last.track.id
        // No answer, no music to go on with: the queue ends, as it does without this.
        self.alikeDisposable.set((self.requests.radio(seed: .track(last.track.id), limit: 30)
        |> deliverOnMainQueue).startStrict(next: { [weak self] tracks in
            guard let self, self.goesOnAlike else {
                return
            }
            self.extend(with: tracks.filter { !$0.isUnavailable })
        }))
    }

    private func moved(failure: Failure) {
        self.playedToEnd = false
        self.reloadCount = 0
        PlumaMusicClipPlayback.shared.moved(to: self.queue.current.track.id, accountId: self.accountId)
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
        if let file = self.engine.plumaMusicOffline.file(trackId: entry.track.id) {
            self.loadDisposable.set(nil)
            self.received(file, track: entry.track)
            self.loadNext()
            return
        }
        // Nothing is read ahead while the person waits for this one.
        self.nextDisposable.set(nil)
        self.nextFetchDisposable.set(nil)
        self.loadDisposable.set((self.requests.preparedTrackFile(id: entry.track.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] file in
            guard let self else {
                return
            }
            self.received(entry.track.playableFile(file.file), track: entry.track)
            self.loadNext()
        }, error: { [weak self] error in
            self?.failed(entry: entry, error: error, failure: failure)
        }))
    }

    private func received(_ file: TelegramMediaFile, track: PlumaMusicTrack) {
        self.files[track.id] = file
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
        if let file = self.engine.plumaMusicOffline.file(trackId: next.track.id) {
            self.nextDisposable.set(nil)
            self.received(file, track: next.track)
            return
        }
        // A failure here is nobody's yet: the queue asks again when it comes to the track.
        self.nextDisposable.set((self.requests.preparedTrackFile(id: next.track.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] file in
            guard let self else {
                return
            }
            self.received(next.track.playableFile(file.file), track: next.track)
            self.fetchNext()
        }))
    }

    /// Reads the next track's file once the current one is whole. The app's player does it itself in the regular order, for
    /// its `previousItem` (SharedMediaPlayer.updatePrefetchItems).
    private func fetchNext() {
        guard self.queue.order != .regular, let current = self.clip(self.queue.current) ?? self.files[self.queue.current.track.id], let next = self.queue.next, let nextFile = self.files[next.track.id] else {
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
        self.queuePromise.set(self.queue)
        self.extendAlikeIfNeeded()
        let current = self.queue.current
        let isReady = self.files[current.track.id] != nil
        // The app's player takes `previousItem` for what "next" goes to: in a chat the next track is an earlier message. Its
        // bar shows it on that side, and reads it ahead.
        self.stateValue.set(.single(SharedMediaPlaylistState(loading: !isReady, playedToEnd: self.playedToEnd, item: self.item(current), nextItem: self.queue.previous.map(self.item), previousItem: self.queue.next.map(self.item), order: self.queue.order, looping: self.queue.looping)))
    }

    private func item(_ entry: PlumaMusicQueue.Entry) -> SharedMediaPlaylistItem {
        let message = self.message(entry)
        if self.files[entry.track.id] != nil {
            return MessageMediaPlaylistItem(message: message, isSavedMusic: false, plumaTrack: entry.track)
        }
        return PlumaMusicWaitingItem(message: message, track: entry.track, displayData: MessageMediaPlaylistItem(message: message, isSavedMusic: false).displayData)
    }

    private func updateMessages() {
        let messages = self.queue.entries.map(self.message)
        self.messagesPromise.set(.single((messages, Int32(messages.count), false)))
    }

    func messageId(_ entry: PlumaMusicQueue.Entry) -> EngineMessage.Id {
        return EngineMessage.Id(peerId: self.accountPeerId, namespace: Namespaces.Message.Local, id: entry.messageId)
    }

    /// The clip the person watches instead of the sound of the current track.
    private func clip(_ entry: PlumaMusicQueue.Entry) -> TelegramMediaFile? {
        guard !self.isPreview, entry == self.queue.current else {
            return nil
        }
        return PlumaMusicClipPlayback.shared.file(of: entry.track.id, accountId: self.accountId)
    }

    /// A message around the track, as upstream has one for a profile's music (PeerMessagesPlaylistLocation.savedMusic).
    /// Without the document yet it is only to be shown.
    private func message(_ entry: PlumaMusicQueue.Entry) -> EngineRawMessage {
        let file = self.clip(entry) ?? self.files[entry.track.id] ?? entry.track.placeholderFile
        return EngineRawMessage(stableId: UInt32(entry.messageId), stableVersion: 0, id: self.messageId(entry), globallyUniqueId: nil, groupingKey: nil, groupInfo: nil, threadId: nil, timestamp: 0, flags: [], tags: [.music], globalTags: [], localTags: [], customTags: [], forwardInfo: nil, author: nil, text: "", attributes: [], media: [file], peers: EngineSimpleDictionary(), associatedMessages: EngineSimpleDictionary(), associatedMessageIds: [], associatedMedia: [:], associatedThreadInfo: nil, associatedStories: [:])
    }
}

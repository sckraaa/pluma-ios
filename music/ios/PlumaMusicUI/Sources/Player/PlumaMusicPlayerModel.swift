import Foundation
import QuartzCore
import SwiftUI
import SwiftSignalKit
import TelegramCore
import TelegramUIPreferences
import AccountContext
import UniversalMediaPlayer
import PeerMessagesMediaPlaylist
import PlumaMusicPlayback
import PlumaMusicSupport

/// What the full player shows of the app's music player, and what its controls do. A queue of the section and the music of
/// a chat are the same to it; in a chat a track of the section may stand beside a music file of someone's.
final class PlumaMusicPlayerModel: ObservableObject {
    enum Pane {
        case cover
        case lyrics
        case queue
    }

    struct Item {
        let key: String
        /// nil: a music file, not a track of the section.
        let track: PlumaMusicTrack?
        let title: String
        let performer: String
        let playlistItem: SharedMediaPlaylistItem
        /// The message of the chat it plays from.
        let messageId: EngineMessage.Id?
    }

    struct QueueRow: Identifiable, Equatable {
        let id: EngineMessage.Id
        let title: String
        let performer: String
        let cover: TelegramMediaImage?
        let track: PlumaMusicTrack?
    }

    enum Lyrics: Equatable {
        case loading
        case ready(PlumaMusicLyrics)
        case failed
    }

    let context: AccountContext
    let music: PlumaMusicContext

    @Published private(set) var item: Item?
    @Published private(set) var status: MediaPlayerStatus?
    @Published private(set) var isWaiting = false
    @Published private(set) var order: MusicPlaybackSettingsOrder = .regular
    @Published private(set) var looping: MusicPlaybackSettingsLooping = .none
    @Published private(set) var goesOnAlike = PlumaMusicPlayer.goesOnAlike
    @Published private(set) var queue: [QueueRow] = []
    /// Only a queue of the section is the person's to change.
    @Published private(set) var isQueueEditable = false
    @Published private(set) var lyrics: Lyrics = .loading
    @Published private(set) var lyricsLine: Int?
    /// The person asked for the clip of this track; it may be on its way.
    @Published private(set) var wantsClip = false
    @Published private(set) var isPreparingClip = false
    /// The clip plays in the place of the song.
    @Published private(set) var isClipOn = false
    @Published private(set) var clipPicture: PlumaMusicClipPicture?
    /// Its first frame is there.
    @Published private(set) var isClipShown = false
    @Published private(set) var clipAspect: CGFloat = 16.0 / 9.0
    /// The picture is on the whole screen, not in the player.
    @Published var isFullScreen = false
    let travel = PlumaMusicTravel()
    @Published var pane: Pane = .cover {
        didSet {
            self.loadLyricsIfNeeded()
            self.updateLyricsLine()
        }
    }

    /// There is nothing in the player any more.
    var closed: (() -> Void)?
    /// `isNone`: the track has no clip, not only now.
    var clipFailed: ((_ isNone: Bool) -> Void)?

    private var stateDisposable: Disposable?
    private let queueDisposable = MetaDisposable()
    private var queueKey: String?
    private let lyricsDisposable = MetaDisposable()
    private var lyricsTrackId: Int64?
    private let trackDisposable = MetaDisposable()
    private let clipDisposable = MetaDisposable()
    private var pictureDisposable: Disposable?
    private let pictureReadyDisposable = MetaDisposable()
    private var foregroundDisposable: Disposable?
    private var lyricsTimer: SwiftSignalKit.Timer?
    private var chatLocationContextHolder = Atomic<ChatLocationContextHolder?>(value: nil)

    init(context: AccountContext) {
        self.context = context
        self.music = PlumaMusicContext.get(context)
        self.stateDisposable = (context.sharedContext.mediaManager.musicMediaPlayerState
        |> deliverOnMainQueue).startStrict(next: { [weak self] value in
            self?.update(value)
        })
        self.pictureDisposable = (PlumaMusicClipPlayback.shared.picture
        |> deliverOnMainQueue).startStrict(next: { [weak self] picture in
            self?.updatePicture(picture)
        })
        var isFirst = true
        self.foregroundDisposable = (context.sharedContext.applicationBindings.applicationInForeground
        |> distinctUntilChanged
        |> deliverOnMainQueue).startStrict(next: { [weak self] isInForeground in
            if isInForeground && !isFirst {
                self?.cameBack()
            }
            isFirst = false
        })
    }

    deinit {
        self.stateDisposable?.dispose()
        self.queueDisposable.dispose()
        self.lyricsDisposable.dispose()
        self.trackDisposable.dispose()
        self.clipDisposable.dispose()
        self.pictureDisposable?.dispose()
        self.pictureReadyDisposable.dispose()
        self.foregroundDisposable?.dispose()
        self.lyricsTimer?.invalidate()
    }

    private func update(_ value: (Account, SharedMediaPlayerItemPlaybackStateOrLoading, MediaManagerPlayerType)?) {
        guard let (account, stateOrLoading, type) = value, type == .music, account.id == self.context.account.id else {
            if self.item != nil {
                self.item = nil
                self.closed?()
            }
            return
        }
        guard case let .state(state) = stateOrLoading, case let .music(title, performer, _, _, _)? = state.item.displayData else {
            return
        }
        if self.music.player.isPreview(state.playlistId) {
            return
        }
        let itemId = state.item.id as? PeerMessagesMediaPlaylistItemId
        let track = plumaMusicTrack(of: state.item)
        let key = "\(itemId?.messageId.id ?? 0)_\(itemId?.messageId.peerId.toInt64() ?? 0)_\(track?.id ?? 0)"
        let isWaiting = state.item is SharedMediaPlaylistWaitingItem
        if self.item?.key != key || self.isWaiting != isWaiting {
            let isNew = self.item?.key != key
            let known = isNew ? track : (self.item?.track ?? track)
            var messageId = itemId?.messageId
            if messageId?.namespace == Namespaces.Message.Local {
                messageId = nil
            }
            self.item = Item(key: key, track: known, title: title ?? "", performer: performer ?? "", playlistItem: state.item, messageId: messageId)
            self.isWaiting = isWaiting
            if isNew {
                self.wantsClip = false
                self.isPreparingClip = false
                self.clipDisposable.set(nil)
                self.refreshTrack(track)
                self.loadLyricsIfNeeded()
            }
        }
        self.updateClip(state.item)
        self.status = state.status
        if self.order != state.order {
            self.order = state.order
        }
        if self.looping != state.looping {
            self.looping = state.looping
        }
        self.updateQueue(state)
        self.updateLyricsLine()
    }

    /// Whether a track has a clip or words is known once somebody has played it: what the lists said may be older.
    private func refreshTrack(_ track: PlumaMusicTrack?) {
        guard let track else {
            self.trackDisposable.set(nil)
            return
        }
        self.trackDisposable.set((self.music.requests.tracks(ids: [track.id])
        |> deliverOnMainQueue).startStrict(next: { [weak self] tracks in
            guard let self, let item = self.item, item.track?.id == track.id, let updated = tracks.first, updated != item.track else {
                return
            }
            self.item = Item(key: item.key, track: updated, title: item.title, performer: item.performer, playlistItem: item.playlistItem, messageId: item.messageId)
        }))
    }

    // MARK: The queue

    private func updateQueue(_ state: SharedMediaPlayerItemPlaybackState) {
        let itemId = state.item.id as? PeerMessagesMediaPlaylistItemId
        if let playlist = self.music.player.playlist, playlist.id.isEqual(to: state.playlistId) {
            let key = "own_\(ObjectIdentifier(playlist).hashValue)"
            if self.queueKey != key {
                self.queueKey = key
                self.isQueueEditable = true
                self.queueDisposable.set((playlist.queueSignal
                |> deliverOnMainQueue).startStrict(next: { [weak self, weak playlist] queue in
                    guard let self, let queue, let playlist else {
                        return
                    }
                    self.queue = queue.upcoming.map { entry in
                        return QueueRow(id: playlist.messageId(entry), title: entry.track.title, performer: entry.track.performer, cover: entry.track.cover, track: entry.track)
                    }
                }))
            }
            return
        }
        self.isQueueEditable = false
        guard let itemId, let location = state.playlistLocation as? PeerMessagesPlaylistLocation, case let .messages(chatLocation, tagMask, _) = location, state.order != .random else {
            // A shuffled chat has no order to show: the player picks the next message when it comes to it.
            self.queueKey = nil
            self.queueDisposable.set(nil)
            if !self.queue.isEmpty {
                self.queue = []
            }
            return
        }
        let isReversed = state.order == .reversed
        let key = "chat_\(itemId.messageId)_\(isReversed)"
        if self.queueKey == key {
            return
        }
        self.queueKey = key
        let index = itemId.messageIndex
        self.queueDisposable.set((self.context.account.viewTracker.aroundMessageHistoryViewForLocation(self.context.chatLocationInput(for: chatLocation, contextHolder: self.chatLocationContextHolder), index: .message(index), anchorIndex: .message(index), count: 80, fixedCombinedReadStates: nil, tag: .tag(tagMask))
        |> deliverOnMainQueue).startStrict(next: { [weak self] view, _, _ in
            guard let self else {
                return
            }
            // "Next" goes to earlier messages, as the app plays a chat's music.
            let messages = view.entries.map(\.message).filter { isReversed ? $0.index > index : $0.index < index }
            let rows = messages.compactMap { message -> QueueRow? in
                if let track = message.plumaTrackMedia?.track {
                    return QueueRow(id: message.id, title: track.title, performer: track.performer, cover: track.cover, track: track)
                }
                for case let file as TelegramMediaFile in message.media {
                    for case let .Audio(false, _, title, performer, _) in file.attributes {
                        return QueueRow(id: message.id, title: title ?? file.fileName ?? "", performer: performer ?? "", cover: nil, track: nil)
                    }
                }
                return nil
            }
            self.queue = isReversed ? rows : rows.reversed()
        }))
    }

    func play(_ row: QueueRow) {
        if self.isQueueEditable, let playlist = self.music.player.playlist {
            self.music.player.playQueueTrack(messageId: row.id, playlist: playlist)
            return
        }
        guard let latest = self.music.player.latest, let location = latest.state.playlistLocation as? PeerMessagesPlaylistLocation, case let .messages(chatLocation, tagMask, _) = location else {
            return
        }
        self.music.player.play(location: .messages(chatLocation: chatLocation, tagMask: tagMask, at: row.id), chatLocationContextHolder: self.chatLocationContextHolder, position: nil)
    }

    func removeFromQueue(_ row: QueueRow) {
        if self.isQueueEditable, let track = row.track {
            self.music.player.playlist?.remove(trackId: track.id)
        }
    }

    func moveInQueue(from: Int, to: Int) {
        if self.isQueueEditable {
            self.music.player.playlist?.moveUpcoming(from: from, to: to)
        }
    }

    // MARK: The controls

    private func control(_ action: SharedMediaPlayerControlAction) {
        self.context.sharedContext.mediaManager.playlistControl(action, type: .music)
    }

    func toggle() {
        PlumaMusicHaptic.tap()
        self.control(.playback(.togglePlayPause))
    }

    func next() {
        PlumaMusicHaptic.tick()
        self.travel.direction = 1.0
        self.control(.next)
    }

    func previous() {
        PlumaMusicHaptic.tick()
        self.travel.direction = -1.0
        self.control(.previous)
        // The queue goes on by itself from here.
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { [weak self] in
            self?.travel.direction = 1.0
        }
    }

    /// Some seconds on, or back, within the track.
    func jump(by seconds: Double) {
        if let status = self.status {
            self.seek(to: PlumaMusicPosition.jump(from: status.position(), by: seconds, duration: status.duration > 0.0 ? status.duration : Double(self.item?.track?.duration ?? 0)))
        }
    }

    func seek(to position: Double) {
        self.control(.seek(position))
    }

    func toggleShuffle() {
        let order: MusicPlaybackSettingsOrder = self.order == .random ? .regular : .random
        let _ = updateMusicPlaybackSettingsInteractively(accountManager: self.context.sharedContext.accountManager, { $0.withUpdatedOrder(order) }).startStandalone()
        self.control(.setOrder(order))
    }

    func switchLooping() {
        let looping: MusicPlaybackSettingsLooping
        switch self.looping {
        case .none:
            looping = .all
        case .all:
            looping = .item
        case .item:
            looping = .none
        }
        let _ = updateMusicPlaybackSettingsInteractively(accountManager: self.context.sharedContext.accountManager, { $0.withUpdatedLooping(looping) }).startStandalone()
        self.control(.setLooping(looping))
    }

    func toggleGoesOnAlike() {
        self.goesOnAlike = !self.goesOnAlike
        self.music.player.setGoesOnAlike(self.goesOnAlike)
    }

    // MARK: The words

    func loadLyricsIfNeeded(retry: Bool = false) {
        guard self.pane == .lyrics, let track = self.item?.track else {
            return
        }
        if self.lyricsTrackId == track.id && !retry {
            return
        }
        self.lyricsTrackId = track.id
        self.lyricsLine = nil
        // The words that came with a downloaded track are there without the network.
        if let lyrics = self.context.engine.plumaMusicOffline.lyrics(trackId: track.id) {
            self.lyrics = .ready(lyrics)
            self.lyricsDisposable.set(nil)
            return
        }
        self.lyrics = .loading
        self.lyricsDisposable.set((self.music.requests.lyrics(trackId: track.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] lyrics in
            self?.lyrics = .ready(lyrics)
            self?.updateLyricsLine()
        }, error: { [weak self] error in
            self?.lyrics = error == .notFound ? .ready(PlumaMusicLyrics(isSynced: false, lines: [])) : .failed
        }))
    }

    /// Goes to a line of the words, which is the one that is sung at once.
    func sing(from line: Int, at time: Double) {
        PlumaMusicHaptic.tick()
        self.lyricsLine = line
        self.seek(to: time)
    }

    private func updateLyricsLine() {
        self.lyricsTimer?.invalidate()
        self.lyricsTimer = nil
        guard self.pane == .lyrics, case let .ready(lyrics) = self.lyrics, lyrics.isSynced, !self.isClipOn, let status = self.status else {
            // A clip has times of its own.
            if self.isClipOn && self.lyricsLine != nil {
                self.lyricsLine = nil
            }
            return
        }
        let position = status.position()
        let line = lyrics.line(at: position)
        if self.lyricsLine != line {
            self.lyricsLine = line
        }
        guard case .playing = status.status, let next = lyrics.lines[((line ?? -1) + 1)...].first(where: { ($0.time ?? 0.0) > position })?.time else {
            return
        }
        let timer = SwiftSignalKit.Timer(timeout: max(0.05, (next - position) / max(0.1, status.baseRate)), repeat: false, completion: { [weak self] in
            self?.updateLyricsLine()
        }, queue: .mainQueue())
        self.lyricsTimer = timer
        timer.start()
    }

    // MARK: The clip

    /// Asks for the clip of the track in the place of its cover, or for the song again. The server needs some ten seconds
    /// for a clip nobody has watched lately: the song goes on meanwhile.
    func setWantsClip(_ value: Bool) {
        guard self.wantsClip != value, let track = self.item?.track else {
            return
        }
        self.wantsClip = value
        if !value {
            self.isPreparingClip = false
            self.clipDisposable.set(nil)
            PlumaMusicClipPlayback.shared.stop()
            return
        }
        self.isPreparingClip = true
        self.clipDisposable.set((self.music.requests.preparedTrackClip(id: track.id)
        |> deliverOnMainQueue).startStrict(next: { [weak self] file in
            guard let self, self.item?.track?.id == track.id else {
                return
            }
            PlumaMusicClipPlayback.shared.watch(track, file: file, accountId: self.context.account.id)
            self.watchForPicture()
        }, error: { [weak self] error in
            guard let self else {
                return
            }
            self.wantsClip = false
            self.isPreparingClip = false
            self.clipFailed?(error == .notFound)
        }))
    }

    /// A clip whose picture does not come gives its place back to the song.
    private func watchForPicture() {
        self.clipDisposable.set((Signal<Void, NoError>.single(Void())
        |> delay(20.0, queue: .mainQueue())).startStrict(next: { [weak self] _ in
            guard let self, self.isClipOn, !self.isClipShown else {
                return
            }
            self.wantsClip = false
            self.isPreparingClip = false
            PlumaMusicClipPlayback.shared.stop()
            self.clipFailed?(false)
        }))
    }

    private func updateClip(_ item: SharedMediaPlaylistItem) {
        let isOn = plumaMusicIsClip(item)
        if self.isClipOn != isOn {
            self.isClipOn = isOn
        }
        if isOn {
            self.wantsClip = true
            if case let .telegramFile(file, _, _)? = item.playbackData?.source, let dimensions = file.media.dimensions {
                self.clipAspect = CGFloat(PlumaMusicPosition.aspect(width: Double(dimensions.width), height: Double(dimensions.height)))
            }
        }
    }

    private func updatePicture(_ picture: PlumaMusicClipPicture?) {
        self.clipPicture = picture
        self.isClipShown = false
        guard let picture else {
            self.pictureReadyDisposable.set(nil)
            return
        }
        self.pictureReadyDisposable.set((picture.isReady
        |> deliverOnMainQueue).startStrict(next: { [weak self] isReady in
            guard let self, isReady else {
                return
            }
            self.isPreparingClip = false
            self.clipDisposable.set(nil)
            self.isClipShown = true
        }))
    }

    /// The layer of the picture is empty after the app was away: a seek to where the clip is draws it again.
    private func cameBack() {
        if self.isClipShown, let status = self.status {
            self.seek(to: status.position())
        }
    }
}

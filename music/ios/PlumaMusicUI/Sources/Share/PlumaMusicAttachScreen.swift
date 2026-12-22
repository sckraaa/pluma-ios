import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import AccountContext
import AttachmentUI
import PlumaMusicSupport

/// When what is chosen in the sheet goes to the chat.
public enum PlumaMusicSendTime {
    case now(silently: Bool)
    case whenOnline
    case at(Int32, silently: Bool)
}

/// The Music tab of the sheet under the paperclip: short, made for sending and not for browsing. A tap sends at once, a
/// long press starts a choice of several, in the order of the taps.
final class PlumaMusicAttachScreen: PlumaMusicHostScreen, AttachmentContainable {
    typealias Send = (_ media: [PlumaMusicMedia], _ caption: NSAttributedString?, _ time: PlumaMusicSendTime) -> Void
    /// Asks for the time of a delayed message.
    typealias ChooseTime = (_ done: @escaping (_ time: Int32, _ silently: Bool) -> Void) -> Void

    public var requestAttachmentMenuExpansion: () -> Void = {}
    public var updateNavigationStack: (@escaping ([AttachmentContainable]) -> ([AttachmentContainable], AttachmentMediaPickerContext?)) -> Void = { _ in }
    public var parentController: () -> ViewController? = {
        return nil
    }
    public var updateTabBarAlpha: (CGFloat, ContainedViewLayoutTransition) -> Void = { _, _ in }
    public var updateTabBarVisibility: (Bool, ContainedViewLayoutTransition) -> Void = { _, _ in }
    public var cancelPanGesture: () -> Void = {}
    public var isContainerPanning: () -> Bool = {
        return false
    }
    public var isContainerExpanded: () -> Bool = {
        return false
    }
    public var isMinimized: Bool = false

    private let picker: PlumaMusicPickerModel
    private let isBanned: Bool
    private let selectFiles: () -> Void
    private let chooseTime: ChooseTime
    private let send: Send
    private var isPanelShown = true
    fileprivate var caption: NSAttributedString?
    fileprivate let selectionCount = ValuePromise<Int>(0, ignoreRepeated: true)

    /// `isBanned`: the chat takes no music from this person.
    init(context: AccountContext, isBanned: Bool, selectFiles: @escaping () -> Void, chooseTime: @escaping ChooseTime, send: @escaping Send) {
        self.picker = PlumaMusicPickerModel(context: context)
        self.isBanned = isBanned
        self.selectFiles = selectFiles
        self.chooseTime = chooseTime
        self.send = send
        super.init(context: context, hasNavigationBar: false)
        self.picker.selectionChanged = { [weak self] count in
            self?.selectionCount.set(count)
            self?.updatePanel()
        }
        self.picker.searchChanged = { [weak self] isSearching in
            self?.updatePanel()
            if isSearching {
                self?.requestAttachmentMenuExpansion()
            }
        }
        self.picker.expand = { [weak self] in
            self?.requestAttachmentMenuExpansion()
        }
    }

    required init(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func backgroundColor(_ theme: PresentationTheme) -> UIColor {
        return theme.withModalBlocksBackground().list.blocksBackgroundColor
    }

    override func makeContent() -> AnyView {
        return AnyView(PlumaMusicPickerView(picker: self.picker, isBanned: self.isBanned, selectFiles: self.selectFiles, close: { [weak self] in
            self?.close()
        }, send: { [weak self] media in
            self?.finish([media], caption: nil, time: .now(silently: false))
        }))
    }

    /// The search has the whole sheet, until something is chosen in it: what is chosen is sent from the panel.
    private func updatePanel() {
        let isShown = !self.picker.isSearching || self.picker.isSelecting
        if self.isPanelShown != isShown {
            self.isPanelShown = isShown
            self.updateTabBarVisibility(isShown, .animated(duration: 0.4, curve: .spring))
        }
    }

    fileprivate func sendSelected(_ time: PlumaMusicSendTime) {
        self.finish(self.picker.selected.map { self.picker.media($0) }, caption: self.caption, time: time)
    }

    fileprivate func scheduleSelected() {
        self.chooseTime({ [weak self] time, silently in
            self?.sendSelected(.at(time, silently: silently))
        })
    }

    private func finish(_ media: [PlumaMusicMedia], caption: NSAttributedString?, time: PlumaMusicSendTime) {
        if media.isEmpty {
            return
        }
        self.send(media, caption, time)
        self.close()
    }

    private func close() {
        self.picker.finish()
        self.dismiss(animated: true)
    }

    // MARK: The sheet

    /// A swipe closes the sheet without asking the screen.
    override func viewDidDisappear(_ animated: Bool) {
        super.viewDidDisappear(animated)
        self.picker.finish()
    }

    public var mediaPickerContext: AttachmentMediaPickerContext? {
        return PlumaMusicAttachContext(screen: self)
    }

    public func resetForReuse() {
        self.picker.reset()
        self.model.scrollToTop()
    }

    public func requestDismiss(completion: @escaping () -> Void) {
        self.picker.finish()
        completion()
    }
}

private final class PlumaMusicAttachContext: AttachmentMediaPickerContext {
    private weak var screen: PlumaMusicAttachScreen?

    init(screen: PlumaMusicAttachScreen) {
        self.screen = screen
    }

    var selectionCount: Signal<Int, NoError> {
        return self.screen?.selectionCount.get() ?? .single(0)
    }

    func setCaption(_ caption: NSAttributedString) {
        self.screen?.caption = caption
    }

    func send(mode: AttachmentMediaPickerSendMode, attachmentMode: AttachmentMediaPickerAttachmentMode, parameters: ChatSendMessageActionSheetController.SendParameters?) {
        self.screen?.sendSelected(mode == .whenOnline ? .whenOnline : .now(silently: mode == .silently))
    }

    func schedule(parameters: ChatSendMessageActionSheetController.SendParameters?) {
        self.screen?.scheduleSelected()
    }
}

/// What is chosen in the sheet, and the moments of the tracks.
final class PlumaMusicPickerModel: ObservableObject {
    enum Scope {
        case tracks
        case playlists
        case albums
    }

    enum Item: Equatable {
        case track(PlumaMusicTrack)
        case album(PlumaMusicAlbum)
        case playlist(PlumaMusicPlaylist)

        var id: String {
            switch self {
            case let .track(track):
                return "t\(track.id)"
            case let .album(album):
                return "a\(album.id)"
            case let .playlist(playlist):
                return "p\(playlist.id)"
            }
        }
    }

    private let context: AccountContext
    private let requests: PlumaMusicRequests
    let player: PlumaMusicPlayer

    let recent: PlumaMusicList
    let tracks: PlumaMusicList
    let albums: PlumaMusicList
    let playlists: PlumaMusicList
    let nowPlaying: (track: PlumaMusicTrack, moment: PlumaMusicMoment)?

    @Published var scope: Scope = .tracks
    @Published private(set) var isSelecting = false
    @Published private(set) var selected: [Item] = []
    /// The track whose line is open, and the moments chosen in this sheet.
    @Published private(set) var openMoment: Int64?
    private var moments: [Int64: PlumaMusicMoment] = [:]

    @Published private(set) var isSearching = false
    @Published var query = "" {
        didSet {
            if self.query != oldValue {
                self.search()
            }
        }
    }
    @Published private(set) var results: PlumaMusicList?
    private var searchTimer: SwiftSignalKit.Timer?

    var selectionChanged: ((Int) -> Void)?
    var searchChanged: ((Bool) -> Void)?
    var expand: (() -> Void)?

    init(context: AccountContext) {
        self.context = context
        let music = PlumaMusicContext.get(context)
        let requests = music.requests
        self.requests = requests
        self.player = music.player
        func library(_ filter: PlumaMusicFilter) -> PlumaMusicList {
            return PlumaMusicList(changed: music.library.changed, fetch: { offset in
                return requests.library(filter: filter, offset: offset, limit: PlumaMusicList.pageSize, hash: 0)
                |> mapToSignal { items -> Signal<PlumaMusicItems, PlumaMusicError> in
                    return items.flatMap { .single($0) } ?? .fail(.unavailable)
                }
            })
        }
        self.recent = PlumaMusicList(fetch: { offset in
            return requests.history(offset: offset, limit: 20)
        })
        self.tracks = library(.tracks)
        self.albums = library(.albums)
        self.playlists = library(.playlists)
        self.nowPlaying = music.player.listening.flatMap { listening in
            return (listening.track, PlumaMusicMoment(context: context, media: TelegramMediaPlumaTrack(track: listening.track, startTimestamp: nil)))
        }
    }

    deinit {
        self.searchTimer?.invalidate()
    }

    // MARK: The moment

    func moment(of track: PlumaMusicTrack) -> PlumaMusicMoment? {
        return self.moments[track.id]
    }

    func toggleMoment(of track: PlumaMusicTrack) {
        if self.openMoment == track.id {
            self.openMoment = nil
            return
        }
        if self.moments[track.id] == nil {
            self.moments[track.id] = PlumaMusicMoment(context: self.context, media: TelegramMediaPlumaTrack(track: track, startTimestamp: 0))
        }
        self.openMoment = track.id
    }

    func removeMoment(of track: PlumaMusicTrack) {
        self.moments[track.id] = nil
        self.openMoment = nil
    }

    func media(_ item: Item) -> PlumaMusicMedia {
        switch item {
        case let .track(track):
            if let nowPlaying = self.nowPlaying, nowPlaying.track.id == track.id, self.moments[track.id] == nil {
                return nowPlaying.moment.outgoingMedia
            }
            // The very beginning is no moment: the track goes whole.
            let seconds = self.moments[track.id]?.startTimestamp.flatMap { $0 > 0 ? $0 : nil }
            return TelegramMediaPlumaTrack(track: track, startTimestamp: seconds)
        case let .album(album):
            return TelegramMediaPlumaAlbum(album: album)
        case let .playlist(playlist):
            return TelegramMediaPlumaPlaylist(playlist: playlist)
        }
    }

    /// The sheet has closed: what played before a moment was tried comes back.
    func finish() {
        self.player.endTrying()
    }

    // MARK: The choice

    func number(of item: Item) -> Int? {
        return self.selected.firstIndex(where: { $0.id == item.id }).flatMap { $0 + 1 }
    }

    func beginSelecting(_ item: Item) {
        self.isSelecting = true
        if self.number(of: item) == nil {
            self.toggle(item)
        }
    }

    func toggle(_ item: Item) {
        if let index = self.selected.firstIndex(where: { $0.id == item.id }) {
            self.selected.remove(at: index)
            if self.selected.isEmpty {
                self.isSelecting = false
            }
        } else {
            self.selected.append(item)
        }
        self.selectionChanged?(self.selected.count)
    }

    func cancelSelecting() {
        self.isSelecting = false
        self.selected = []
        self.selectionChanged?(0)
    }

    func reset() {
        self.finish()
        self.cancelSelecting()
        self.setSearching(false)
        self.openMoment = nil
        self.moments = [:]
    }

    // MARK: Search

    func setSearching(_ value: Bool) {
        if self.isSearching == value {
            return
        }
        self.isSearching = value
        if !value {
            self.query = ""
        }
        self.searchChanged?(value)
    }

    private func search() {
        self.searchTimer?.invalidate()
        self.searchTimer = nil
        let query = self.query.trimmingCharacters(in: .whitespacesAndNewlines)
        if query.isEmpty {
            self.results = nil
            return
        }
        // The server takes a few searches a second from a person: not every letter is one.
        let timer = SwiftSignalKit.Timer(timeout: 0.35, repeat: false, completion: { [weak self] in
            guard let self else {
                return
            }
            let requests = self.requests
            self.results = PlumaMusicList(fetch: { offset in
                return requests.search(query: query, filter: .all, offset: offset, limit: 40)
            })
        }, queue: .mainQueue())
        self.searchTimer = timer
        timer.start()
    }
}

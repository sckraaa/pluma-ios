import Foundation
import SwiftUI
import SwiftSignalKit
import TelegramCore
import PlumaMusicSupport

enum PlumaMusicLoad<Value: Equatable>: Equatable {
    case loading
    case ready(Value)
    case failed(PlumaMusicError)

    var value: Value? {
        if case let .ready(value) = self {
            return value
        }
        return nil
    }
}

/// The home screen. It is kept while the account is open, so the section opens on what it showed, and asks the server
/// whether that is still so.
final class PlumaMusicHomeModel: ObservableObject {
    @Published private(set) var state: PlumaMusicLoad<PlumaMusicHomeLayout> = .loading

    private let requests: PlumaMusicRequests
    private var hash: Int64 = 0
    private var loadTime: Double?
    private let disposable = MetaDisposable()

    /// The server renews its lists once a day and "recently played" with every track.
    private static let refreshInterval: Double = 60.0

    init(requests: PlumaMusicRequests) {
        self.requests = requests
    }

    deinit {
        self.disposable.dispose()
    }

    func refreshIfNeeded() {
        if let loadTime = self.loadTime, CFAbsoluteTimeGetCurrent() - loadTime < PlumaMusicHomeModel.refreshInterval {
            return
        }
        self.refresh()
    }

    func refresh(completion: (() -> Void)? = nil) {
        if self.state.value == nil {
            self.state = .loading
        }
        self.disposable.set((self.requests.home(hash: self.hash)
        |> deliverOnMainQueue).startStrict(next: { [weak self] home in
            guard let self else {
                return
            }
            self.loadTime = CFAbsoluteTimeGetCurrent()
            if let home {
                self.hash = home.hash
                self.state = .ready(PlumaMusicHomeLayout(sections: home.sections))
            }
        }, error: { [weak self] error in
            // What is on the screen stays when only the refresh has failed.
            if let self, self.state.value == nil {
                self.state = .failed(error)
            }
            completion?()
        }, completed: {
            completion?()
        }))
    }
}

/// A list that is read by pages: a part of the library, a chart, the history, one kind of a search.
final class PlumaMusicList: ObservableObject {
    struct Items: Equatable {
        var count: Int32 = 0
        var tracks: [PlumaMusicTrack] = []
        var albums: [PlumaMusicAlbum] = []
        var artists: [PlumaMusicArtist] = []
        var playlists: [PlumaMusicPlaylist] = []

        var isEmpty: Bool {
            return self.tracks.isEmpty && self.albums.isEmpty && self.artists.isEmpty && self.playlists.isEmpty
        }

        /// A list that changed between two pages gives an item twice; it is shown once.
        mutating func append(_ page: PlumaMusicItems) {
            func add<T>(_ list: inout [T], _ new: [T], _ id: (T) -> Int64) {
                var seen = Set(list.map(id))
                list.append(contentsOf: new.filter { seen.insert(id($0)).inserted })
            }
            self.count = page.count
            add(&self.tracks, page.tracks, { $0.id })
            add(&self.albums, page.albums, { $0.id })
            add(&self.artists, page.artists, { $0.id })
            add(&self.playlists, page.playlists, { $0.id })
        }

        /// The artists and the albums that had no picture take the ones of a later answer.
        mutating func takePictures(of page: PlumaMusicItems) {
            self.artists = self.artists.map { artist in
                return artist.photo != nil ? artist : page.artists.first(where: { $0.id == artist.id && $0.photo != nil }) ?? artist
            }
            self.albums = self.albums.map { album in
                return album.cover != nil ? album : page.albums.first(where: { $0.id == album.id && $0.cover != nil }) ?? album
            }
        }
    }

    typealias Fetch = (_ offset: String) -> Signal<PlumaMusicItems, PlumaMusicError>

    static let pageSize: Int32 = 100

    @Published private(set) var state: PlumaMusicLoad<Items> = .loading
    @Published private(set) var isLoadingMore = false

    private let fetch: Fetch
    /// Whether the first page is read again until the pictures of its artists and albums are there.
    private let awaitsPictures: Bool
    private let picturesDisposable = MetaDisposable()
    private var nextOffset: String?
    private let disposable = MetaDisposable()
    private let moreDisposable = MetaDisposable()
    private var changedDisposable: Disposable?

    /// `initial`: what is on the device, shown until the server answers and without a network. `changed`: when it comes, the list
    /// is read again.
    init(initial: [PlumaMusicTrack] = [], changed: Signal<Void, NoError>? = nil, awaitsPictures: Bool = false, fetch: @escaping Fetch) {
        self.fetch = fetch
        self.awaitsPictures = awaitsPictures
        if !initial.isEmpty {
            var items = Items()
            items.tracks = initial
            self.state = .ready(items)
        }
        self.reload()
        if let changed {
            self.changedDisposable = (changed
            |> deliverOnMainQueue).startStrict(next: { [weak self] _ in
                self?.reload()
            })
        }
    }

    deinit {
        self.disposable.dispose()
        self.moreDisposable.dispose()
        self.picturesDisposable.dispose()
        self.changedDisposable?.dispose()
    }

    func reload() {
        if self.state.value == nil {
            self.state = .loading
        }
        self.disposable.set((self.fetch("")
        |> deliverOnMainQueue).startStrict(next: { [weak self] page in
            guard let self else {
                return
            }
            self.moreDisposable.set(nil)
            self.isLoadingMore = false
            var items = Items()
            items.append(page)
            self.nextOffset = page.nextOffset
            self.state = .ready(items)
            if self.awaitsPictures {
                self.awaitPictures(attempt: 0)
            }
        }, error: { [weak self] error in
            if let self, self.state.value == nil {
                self.state = .failed(error)
            }
        }))
    }

    /// The server finds the pictures of what it has just met after it has answered.
    private static let pictureDelays: [Double] = [1.5, 3.0, 6.0, 12.0]

    private func awaitPictures(attempt: Int) {
        guard attempt < PlumaMusicList.pictureDelays.count, let items = self.state.value, items.artists.contains(where: { $0.photo == nil }) || items.albums.contains(where: { $0.cover == nil }) else {
            self.picturesDisposable.set(nil)
            return
        }
        let later: Signal<PlumaMusicItems, PlumaMusicError> = .complete()
        |> delay(PlumaMusicList.pictureDelays[attempt], queue: .mainQueue())
        self.picturesDisposable.set((later
        |> then(self.fetch(""))
        |> map(Optional.init)
        |> `catch` { _ -> Signal<PlumaMusicItems?, NoError> in
            return .single(nil)
        }
        |> deliverOnMainQueue).startStrict(next: { [weak self] page in
            guard let self else {
                return
            }
            if let page, case var .ready(items) = self.state {
                items.takePictures(of: page)
                self.state = .ready(items)
            }
            self.awaitPictures(attempt: attempt + 1)
        }))
    }

    /// The next page, once the end of the list is near.
    func loadMore() {
        guard !self.isLoadingMore, let nextOffset = self.nextOffset, case .ready = self.state else {
            return
        }
        self.isLoadingMore = true
        self.moreDisposable.set((self.fetch(nextOffset)
        |> deliverOnMainQueue).startStrict(next: { [weak self] page in
            guard let self, case var .ready(items) = self.state else {
                return
            }
            items.append(page)
            self.nextOffset = page.nextOffset
            self.isLoadingMore = false
            self.state = .ready(items)
        }, error: { [weak self] _ in
            // The end of the list is reached again by scrolling, which asks again.
            self?.isLoadingMore = false
        }))
    }

    /// The tracks of the pages that are not read yet, for a queue.
    var restOfTracks: Signal<[PlumaMusicTrack], NoError>? {
        return self.nextOffset.map { plumaMusicPages(offset: $0, fetch: self.fetch) |> map { $0.tracks } }
    }
}

/// Every page from `offset` on. A page that fails ends them: a queue has what was read.
func plumaMusicPages(offset: String, fetch: @escaping PlumaMusicList.Fetch) -> Signal<PlumaMusicItems, NoError> {
    return fetch(offset)
    |> map(Optional.init)
    |> `catch` { _ -> Signal<PlumaMusicItems?, NoError> in
        return .single(nil)
    }
    |> mapToSignal { page -> Signal<PlumaMusicItems, NoError> in
        guard let page else {
            return .complete()
        }
        guard let next = page.nextOffset, next != offset else {
            return .single(page)
        }
        return .single(page) |> then(plumaMusicPages(offset: next, fetch: fetch))
    }
}

/// Every liked track. A page that fails fails them all: a list that is downloaded as a whole has to be whole.
func plumaMusicWholeLiked(requests: PlumaMusicRequests) -> Signal<[PlumaMusicTrack], PlumaMusicError> {
    func page(offset: String, loaded: [PlumaMusicTrack]) -> Signal<[PlumaMusicTrack], PlumaMusicError> {
        return requests.library(filter: .tracks, offset: offset, limit: PlumaMusicList.pageSize, hash: 0)
        |> mapToSignal { items -> Signal<[PlumaMusicTrack], PlumaMusicError> in
            guard let items else {
                return .fail(.unavailable)
            }
            let tracks = loaded + items.tracks
            guard let next = items.nextOffset, !next.isEmpty, next != offset else {
                return .single(tracks)
            }
            return page(offset: next, loaded: tracks)
        }
    }
    return page(offset: "", loaded: [])
}

/// Every track of a playlist, for the screens that show, order and play the whole of it.
func plumaMusicWholePlaylist(requests: PlumaMusicRequests, id: Int64, accessHash: Int64) -> Signal<PlumaMusicPlaylistFull, PlumaMusicError> {
    func page(_ loaded: PlumaMusicPlaylistFull?) -> Signal<PlumaMusicPlaylistFull, PlumaMusicError> {
        return requests.playlist(id: id, accessHash: accessHash, offset: Int32(loaded?.tracks.count ?? 0), limit: PlumaMusicList.pageSize, hash: 0)
        |> mapToSignal { result -> Signal<PlumaMusicPlaylistFull, PlumaMusicError> in
            guard let result else {
                return .fail(.unavailable)
            }
            let tracks = (loaded?.tracks ?? []) + result.tracks
            let full = PlumaMusicPlaylistFull(playlist: result.playlist, count: result.count, tracks: tracks, owner: result.owner, hash: result.hash)
            if result.tracks.isEmpty || tracks.count >= Int(result.count) {
                return .single(full)
            }
            return page(full)
        }
    }
    return page(nil)
}

/// One answer: an album, an artist, a playlist.
final class PlumaMusicValue<Value: Equatable>: ObservableObject {
    @Published private(set) var state: PlumaMusicLoad<Value> = .loading

    private let fetch: () -> Signal<Value, PlumaMusicError>
    private let disposable = MetaDisposable()
    private var changedDisposable: Disposable?

    /// `initial`: what the device has, shown until the server answers.
    init(initial: Value? = nil, changed: Signal<Void, NoError>? = nil, fetch: @escaping () -> Signal<Value, PlumaMusicError>) {
        self.fetch = fetch
        if let initial {
            self._state = Published(initialValue: .ready(initial))
        }
        self.reload()
        if let changed {
            self.changedDisposable = (changed
            |> deliverOnMainQueue).startStrict(next: { [weak self] _ in
                self?.reload()
            })
        }
    }

    deinit {
        self.disposable.dispose()
        self.changedDisposable?.dispose()
    }

    func reload() {
        if self.state.value == nil {
            self.state = .loading
        }
        self.disposable.set((self.fetch()
        |> deliverOnMainQueue).startStrict(next: { [weak self] value in
            self?.state = .ready(value)
        }, error: { [weak self] error in
            // A playlist deleted on another device is gone from this screen too; any other failure keeps what is shown.
            if let self, self.state.value == nil || error == .notFound {
                self.state = .failed(error)
            }
        }))
    }
}

import Foundation
import SwiftSignalKit
import TelegramCore

/// What the account has saved, for the hearts of every list, and the news that the library changed, here or on another
/// device. A heart answers at once; when the server refuses, it goes back.
final class PlumaMusicLibrary {
    struct Ids: Equatable {
        var tracks = Set<Int64>()
        var albums = Set<Int64>()
        var artists = Set<Int64>()

        func contains(_ item: PlumaMusicItem) -> Bool {
            switch item {
            case let .track(id):
                return self.tracks.contains(id)
            case let .album(id):
                return self.albums.contains(id)
            case let .artist(id):
                return self.artists.contains(id)
            case .playlist:
                // The server lists no playlists among the ids (plumaMusic.libraryIds).
                return false
            }
        }

        mutating func set(_ item: PlumaMusicItem, _ value: Bool) {
            func change(_ ids: inout Set<Int64>, _ id: Int64) {
                if value {
                    ids.insert(id)
                } else {
                    ids.remove(id)
                }
            }
            switch item {
            case let .track(id):
                change(&self.tracks, id)
            case let .album(id):
                change(&self.albums, id)
            case let .artist(id):
                change(&self.artists, id)
            case .playlist:
                break
            }
        }
    }

    private struct Pending {
        let token: Int
        let item: PlumaMusicItem
        let value: Bool
    }

    private let requests: PlumaMusicRequests
    private var hash: Int64 = 0
    private var stored = Ids()
    private var pending: [Pending] = []
    private var nextToken = 0
    private var isLoaded = false

    private let idsPromise = ValuePromise<Ids>(Ids(), ignoreRepeated: true)
    private let changedPipe = ValuePipe<Void>()
    private let loadDisposable = MetaDisposable()
    private var updatesDisposable: Disposable?

    init(requests: PlumaMusicRequests, updates: Signal<[PlumaMusicUpdate], NoError>) {
        self.requests = requests
        self.updatesDisposable = (updates
        |> filter { $0.contains(.library) }
        |> deliverOnMainQueue).startStrict(next: { [weak self] _ in
            self?.reload()
            self?.changedPipe.putNext(Void())
        })
    }

    deinit {
        self.loadDisposable.dispose()
        self.updatesDisposable?.dispose()
    }

    var ids: Signal<Ids, NoError> {
        return self.idsPromise.get()
    }

    /// The lists of the library are to be read again.
    var changed: Signal<Void, NoError> {
        return self.changedPipe.signal()
    }

    /// This device changed a playlist: its lists are read again without waiting for the server's word.
    func playlistsChanged() {
        self.changedPipe.putNext(Void())
    }

    /// Reads the ids unless they have been read; every screen of the section asks when it appears.
    func loadIfNeeded() {
        if !self.isLoaded {
            self.reload()
        }
    }

    private func reload() {
        self.loadDisposable.set((self.requests.libraryIds(hash: self.hash)
        |> deliverOnMainQueue).startStrict(next: { [weak self] ids in
            guard let self else {
                return
            }
            self.isLoaded = true
            if let ids {
                self.hash = ids.hash
                self.stored = Ids(tracks: Set(ids.tracks), albums: Set(ids.albums), artists: Set(ids.artists))
                self.publish()
            }
        }))
    }

    /// What is saved, with the changes the server has not taken yet.
    var current: Ids {
        var ids = self.stored
        for change in self.pending {
            ids.set(change.item, change.value)
        }
        return ids
    }

    private func publish() {
        self.idsPromise.set(self.current)
    }

    func set(_ item: PlumaMusicItem, value: Bool) -> Signal<Never, PlumaMusicError> {
        let change = Pending(token: self.nextToken, item: item, value: value)
        self.nextToken += 1
        self.pending.append(change)
        self.publish()

        let result = Promise<Bool>()
        // The change is the account's, not the screen's: it goes on when the screen is closed.
        let _ = (self.requests.setIsInLibrary(item, value: value)
        |> deliverOnMainQueue).startStandalone(error: { [weak self] _ in
            self?.finish(change, isDone: false)
            result.set(.single(false))
        }, completed: { [weak self] in
            self?.finish(change, isDone: true)
            result.set(.single(true))
        })
        return result.get()
        |> take(1)
        |> castError(PlumaMusicError.self)
        |> mapToSignal { isDone -> Signal<Never, PlumaMusicError> in
            return isDone ? .complete() : .fail(.unavailable)
        }
    }

    private func finish(_ change: Pending, isDone: Bool) {
        self.pending.removeAll(where: { $0.token == change.token })
        if isDone {
            self.stored.set(change.item, change.value)
            // The stored ids are no longer those of the hash.
            self.hash = 0
            self.changedPipe.putNext(Void())
        }
        self.publish()
    }
}

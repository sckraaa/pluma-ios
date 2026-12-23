import Foundation
import XCTest
import SwiftSignalKit
import Postbox
@testable import TelegramApi
@testable import TelegramCore

// pluma: how the Music section's tracks play, are sent and are kept on the device (tasks 150 to 154 of the server
// repository, ADR 0077).

private let cover = TelegramMediaImage(imageId: MediaId(namespace: Namespaces.Media.CloudImage, id: 41), representations: [TelegramMediaImageRepresentation(dimensions: PixelDimensions(width: 320, height: 320), resource: EmptyMediaResource(), progressiveSizes: [], immediateThumbnailData: nil)], immediateThumbnailData: nil, reference: nil, partialReference: nil, flags: [])

private func track(_ id: Int64, cover: TelegramMediaImage? = nil) -> PlumaMusicTrack {
    return PlumaMusicTrack(id: id, title: "Title \(id)", performer: "Performer", duration: 200, albumId: 21, album: "Album", artistId: 31, cover: cover, isExplicit: false, hasClip: false, hasLyrics: false, isUnavailable: false)
}

private func album(_ id: Int64) -> PlumaMusicAlbum {
    return PlumaMusicAlbum(id: id, title: "Album", performer: "Performer", artistId: 31, year: 1999, cover: nil, tracksCount: 3, duration: 600)
}

final class PlumaMusicWaitingTests: XCTestCase {
    func testPreparingIsAskedAgain() {
        var waiting = PlumaMusicWaiting(startTime: 100.0)
        XCTAssertEqual(waiting.decide(error: .preparing, now: 108.0), .retry(after: 1.0))
        XCTAssertEqual(waiting.decide(error: .preparing, now: 117.0), .retry(after: 2.0))
        XCTAssertEqual(waiting.decide(error: .limitExceeded(7), now: 118.0), .retry(after: 7.0))
        // Not for ever.
        XCTAssertEqual(waiting.decide(error: .preparing, now: 279.0), .fail(.preparing))
    }

    func testAGoneTrackIsNotAskedAgain() {
        var waiting = PlumaMusicWaiting(startTime: 0.0)
        XCTAssertEqual(waiting.decide(error: .trackUnavailable, now: 1.0), .fail(.trackUnavailable))
        XCTAssertEqual(waiting.decide(error: .notFound, now: 1.0), .fail(.notFound))
    }

    func testAnUnreachableSectionIsGivenUpSoon() {
        var waiting = PlumaMusicWaiting(startTime: 0.0)
        XCTAssertEqual(waiting.decide(error: .unavailable, now: 1.0), .retry(after: 2.0))
        XCTAssertEqual(waiting.decide(error: .unavailable, now: 3.0), .retry(after: 4.0))
        XCTAssertEqual(waiting.decide(error: .preparing, now: 8.0), .retry(after: 1.0))
        XCTAssertEqual(waiting.decide(error: .unavailable, now: 9.0), .retry(after: 2.0))
        XCTAssertEqual(waiting.decide(error: .unavailable, now: 12.0), .retry(after: 4.0))
        XCTAssertEqual(waiting.decide(error: .unavailable, now: 17.0), .fail(.unavailable))
    }
}

final class PlumaMusicSendingTests: XCTestCase {
    func testInputMedia() throws {
        guard case let .inputMediaPlumaTrack(sent)? = plumaApiInputMedia(TelegramMediaPlumaTrack(track: track(11), startTimestamp: 72)) else {
            return XCTFail("no track")
        }
        XCTAssertEqual(sent.id, 11)
        XCTAssertEqual(sent.flags, 1)
        XCTAssertEqual(sent.startTs, 72)
        guard case let .inputMediaPlumaTrack(whole)? = plumaApiInputMedia(TelegramMediaPlumaTrack(track: track(11), startTimestamp: nil)) else {
            return XCTFail("no track")
        }
        XCTAssertEqual(whole.flags, 0)
        XCTAssertNil(whole.startTs)
        guard case let .inputMediaPlumaAlbum(albumMedia)? = plumaApiInputMedia(TelegramMediaPlumaAlbum(album: album(21))) else {
            return XCTFail("no album")
        }
        XCTAssertEqual(albumMedia.id, 21)
        let playlist = PlumaMusicPlaylist(id: 51, accessHash: 52, ownerId: PeerId(1), isCreator: true, title: "Playlist", about: nil, cover: nil, tracksCount: 1, duration: 200, date: 1)
        guard case let .inputMediaPlumaPlaylist(playlistMedia)? = plumaApiInputMedia(TelegramMediaPlumaPlaylist(playlist: playlist)), case let .inputPlumaMusicPlaylist(input) = playlistMedia.playlist else {
            return XCTFail("no playlist")
        }
        XCTAssertEqual(input.id, 51)
        XCTAssertEqual(input.accessHash, 52)
    }

    // A track is in the chat's music; an album and a playlist are not, as on the server.
    func testTags() {
        func tags(_ media: Media) -> MessageTags {
            return tagsForStoreMessage(incoming: true, attributes: [], media: [media], textEntities: nil, isPinned: false).0
        }
        XCTAssertEqual(tags(TelegramMediaPlumaTrack(track: track(1), startTimestamp: nil)), .music)
        XCTAssertEqual(tags(TelegramMediaPlumaAlbum(album: album(1))), [])
    }

    func testAForwardShowsItsOwnMoment() {
        let media = TelegramMediaPlumaTrack(track: track(1), startTimestamp: 10)
        XCTAssertTrue(plumaForwardedMedia(media, attributes: []) === media)
        XCTAssertEqual((plumaForwardedMedia(media, attributes: [ForwardVideoTimestampAttribute(timestamp: 72)]) as? TelegramMediaPlumaTrack)?.startTimestamp, 72)
    }

    func testATrackAsAFile() throws {
        let file = track(7, cover: cover).placeholderFile
        XCTAssertTrue(file.isMusic)
        XCTAssertTrue(file.resource is EmptyMediaResource)
        XCTAssertEqual(file.previewRepresentations.count, 1)
        // The names of the catalog, not those written in the recording.
        let document = TelegramMediaFile(fileId: MediaId(namespace: Namespaces.Media.CloudFile, id: 1), partialReference: nil, resource: EmptyMediaResource(), previewRepresentations: [], videoThumbnails: [], immediateThumbnailData: nil, mimeType: "audio/mp4", size: 5, attributes: [.FileName(fileName: "x.m4a"), .Audio(isVoice: false, duration: 201, title: "wrong", performer: nil, waveform: nil)], alternativeRepresentations: [])
        let playable = track(7).playableFile(document)
        XCTAssertEqual(playable.fileId, document.fileId)
        XCTAssertEqual(playable.fileName, "x.m4a")
        let audio = playable.attributes.compactMap { attribute -> (Int, String?, String?)? in
            if case let .Audio(_, duration, title, performer, _) = attribute {
                return (duration, title, performer)
            }
            return nil
        }
        XCTAssertEqual(audio.count, 1)
        XCTAssertEqual(audio.first?.0, 201)
        XCTAssertEqual(audio.first?.1, "Title 7")
        XCTAssertEqual(audio.first?.2, "Performer")
    }
}

/// What people listen to before this device was there is asked for, together and not too often.
final class PlumaMusicListeningRequestTests: XCTestCase {
    private func peer(_ id: Int64) -> PeerId {
        return PeerId(namespace: Namespaces.Peer.CloudUser, id: PeerId.Id._internalFromInt64Value(id))
    }

    func testThePeopleOfAScreenAreAskedAboutAtOnce() throws {
        let queue = Queue()
        let asked = Atomic<[[PeerId]]>(value: [])
        let first = self.peer(1)
        var created: PlumaMusicState?
        queue.sync {
            created = PlumaMusicState(queue: queue, currentTime: { 100 }, request: { peerIds in
                let _ = asked.modify { $0 + [peerIds] }
                return .single(peerIds.map { PlumaListeningState(peerId: $0, listening: $0 == first ? PlumaUserListening(peerId: $0, track: track(5), expires: 200) : nil) })
            })
        }
        let state = try XCTUnwrap(created)
        let answered = self.expectation(description: "listening")
        let disposables = DisposableSet()
        disposables.add(state.listening(peerId: first).start(next: { value in
            if value?.track.id == 5 {
                answered.fulfill()
            }
        }))
        disposables.add(state.listening(peerId: self.peer(2)).start())
        // A group listens to nothing.
        disposables.add(state.listening(peerId: PeerId(namespace: Namespaces.Peer.CloudChannel, id: PeerId.Id._internalFromInt64Value(3))).start())
        self.wait(for: [answered], timeout: 5.0)
        // Come back to a moment later: the answer is still good.
        disposables.add(state.listening(peerId: first).start())
        Thread.sleep(forTimeInterval: 0.6)
        XCTAssertEqual(asked.with { $0 }.map(Set.init), [Set([first, self.peer(2)])])
        disposables.dispose()
    }
}

final class PlumaMusicOfflineTests: XCTestCase {
    private static let logger: Logger = {
        let path = NSTemporaryDirectory() + "pluma-music-logs"
        let logger = Logger(rootPath: path, basePath: path)
        logger.logToFile = false
        logger.logToConsole = false
        return logger
    }()

    private var directory = ""
    /// What the server answers a track with: nothing, until the test says.
    private let failures = Atomic<[Int64: PlumaMusicError]>(value: [:])
    private let interrupted = Atomic<[Int64: Int]>(value: [:])
    private let held = Atomic<Set<Int64>>(value: [])
    private let requested = Atomic<[Int64]>(value: [])
    private let freeSpace = Atomic<Int64>(value: Int64.max)

    override func setUp() {
        super.setUp()
        initializeAccountManagement()
        // An index that is not written is logged: a store may still write as its test's directory goes.
        Logger.setSharedLogger(PlumaMusicOfflineTests.logger)
        self.directory = NSTemporaryDirectory() + "pluma-music-\(UUID().uuidString)"
    }

    override func tearDown() {
        let _ = try? FileManager.default.removeItem(atPath: self.directory)
        super.tearDown()
    }

    private func store() -> PlumaMusicOfflineStore {
        let (failures, interrupted, held, requested, freeSpace) = (self.failures, self.interrupted, self.held, self.requested, self.freeSpace)
        return PlumaMusicOfflineStore(directory: self.directory, source: PlumaMusicOfflineSource(trackFile: { trackId in
            return Signal { subscriber in
                let _ = requested.modify { $0 + [trackId] }
                if held.with({ $0.contains(trackId) }) {
                    return EmptyDisposable
                }
                if let error = failures.with({ $0[trackId] }) {
                    subscriber.putError(error)
                    return EmptyDisposable
                }
                let file = TelegramMediaFile(fileId: MediaId(namespace: Namespaces.Media.CloudFile, id: trackId), partialReference: nil, resource: EmptyMediaResource(), previewRepresentations: [], videoThumbnails: [], immediateThumbnailData: nil, mimeType: "audio/mp4", size: 1000, attributes: [], alternativeRepresentations: [])
                subscriber.putNext(PlumaMusicTrackFile(track: track(trackId, cover: cover), file: file))
                subscriber.putCompletion()
                return EmptyDisposable
            }
        }, load: { file in
            let left = interrupted.with { $0[file.fileId.id] } ?? 0
            if left > 0 {
                let _ = interrupted.modify { current in
                    var current = current
                    current[file.fileId.id] = left - 1
                    return current
                }
                return .complete()
            }
            let id = file.fileId.id
            return .single(.progress(0.5)) |> then(.single(.done(copy: { path in
                return FileManager.default.createFile(atPath: path, contents: Data(repeating: UInt8(id), count: 1000))
            })))
        }, loadCover: { _ in
            return .single({ path in
                return FileManager.default.createFile(atPath: path, contents: Data(repeating: 1, count: 10))
            })
        }, freeSpace: {
            return freeSpace.with { $0 }
        }))
    }

    private func wait(_ store: PlumaMusicOfflineStore, _ condition: @escaping (PlumaMusicOffline) -> Bool, file: StaticString = #filePath, line: UInt = #line) {
        let expectation = self.expectation(description: "state")
        expectation.assertForOverFulfill = false
        let disposable = store.state.start(next: { state in
            if condition(state) {
                expectation.fulfill()
            }
        })
        if XCTWaiter.wait(for: [expectation], timeout: 5.0) != .completed {
            XCTFail("the state is \(store.current)", file: file, line: line)
        }
        disposable.dispose()
    }

    private var files: [String] {
        // Not the index, nor what is written on the way to it.
        return ((try? FileManager.default.contentsOfDirectory(atPath: self.directory)) ?? []).filter { $0.hasSuffix(".m4a") || $0.hasSuffix(".jpg") }
    }

    // The point of it all: the file is found by the track, after a restart and without the server.
    func testADownloadedTrackIsFoundAfterARestart() throws {
        let store = self.store()
        store.download([track(1)])
        self.wait(store) { $0.status(trackId: 1) == .ready(1010) }

        self.requested.swap([])
        let restarted = self.store()
        XCTAssertEqual(restarted.current.status(trackId: 1), .ready(1010))
        XCTAssertEqual(restarted.current.size, 1010)
        let file = try XCTUnwrap(restarted.file(trackId: 1))
        let resource = try XCTUnwrap(file.resource as? LocalFileReferenceMediaResource)
        XCTAssertEqual(try Data(contentsOf: URL(fileURLWithPath: resource.localFilePath)), Data(repeating: 1, count: 1000))
        XCTAssertTrue(file.isMusic)
        // Its picture is on the device too.
        XCTAssertTrue(file.previewRepresentations.first?.resource is LocalFileReferenceMediaResource)
        XCTAssertTrue(restarted.track(id: 1)?.cover?.representations.first?.resource is LocalFileReferenceMediaResource)
        XCTAssertNil(restarted.file(trackId: 2))
        XCTAssertEqual(self.requested.with { $0 }, [])
    }

    func testAnInterruptedDownloadGoesOnAfterARestart() {
        let _ = self.held.swap([1])
        let store = self.store()
        store.download([track(1)])
        self.wait(store) { $0.status(trackId: 1) == .loading(0.0) }
        let _ = self.held.swap([])
        let restarted = self.store()
        self.wait(restarted) { $0.status(trackId: 1)?.isReady ?? false }
    }

    func testNoMoreThanTwoAtATime() {
        let _ = self.held.swap([1, 2, 3])
        let store = self.store()
        store.download([track(1), track(2), track(3)])
        self.wait(store) { $0.status(trackId: 2) == .loading(0.0) }
        XCTAssertEqual(store.current.status(trackId: 3), .waiting)
        XCTAssertEqual(self.requested.with { $0 }, [1, 2])
        // Given up: the next one takes its place.
        store.remove(trackIds: [1])
        self.wait(store) { $0.status(trackId: 3) == .loading(0.0) }
        XCTAssertNil(store.current.status(trackId: 1))
    }

    func testFailures() {
        let _ = self.failures.swap([1: .trackUnavailable, 2: .unavailable])
        let _ = self.interrupted.swap([3: 2, 4: 99])
        let store = self.store()
        store.download([track(1), track(2), track(3), track(4)])
        self.wait(store) { state in
            return state.status(trackId: 1) == .failed(.unavailable) && state.status(trackId: 2) == .failed(.generic) && state.status(trackId: 3) == .ready(1010) && state.status(trackId: 4) == .failed(.generic)
        }
        XCTAssertEqual(self.files.count, 2)
        let _ = self.failures.swap([:])
        store.download([track(2)])
        self.wait(store) { $0.status(trackId: 2) == .ready(1010) }
    }

    func testADirectoryThatCannotBeWritten() {
        XCTAssertTrue(FileManager.default.createFile(atPath: self.directory, contents: Data()))
        let store = self.store()
        store.download([track(1)])
        self.wait(store) { $0.status(trackId: 1) == .failed(.generic) }
    }

    func testAFullDevice() {
        let _ = self.freeSpace.swap(1000)
        let store = self.store()
        store.download([track(1)])
        self.wait(store) { $0.status(trackId: 1) == .failed(.noSpace) }
        XCTAssertEqual(self.files, [])
    }

    func testALimitStopsTheRestAndIsKept() {
        let store = self.store()
        store.setLimit(2500)
        store.download([track(1), track(2), track(3), track(4)])
        self.wait(store) { state in
            return [Int64(1), 2, 3, 4].allSatisfy { state.status(trackId: $0)?.isReady == true || state.status(trackId: $0) == .failed(.limit) }
        }
        XCTAssertEqual(store.current.size, 2020)
        store.removeAll()
        self.wait(store) { $0.tracks.isEmpty }
        XCTAssertEqual(self.store().current.limit, 2500)
        // Asked for again under a greater one, they come.
        store.setLimit(0)
        store.download([track(1), track(2), track(3), track(4)])
        self.wait(store) { $0.size == 4040 }
    }

    func testAnAlbumIsKeptAndDeletedAsAWhole() {
        let _ = self.failures.swap([3: .trackUnavailable])
        let store = self.store()
        store.download([track(1)])
        store.download(.album(album(21)), tracks: [track(1), track(2), track(3)])
        // A track nobody can have does not leave the album unfinished.
        self.wait(store) { $0.status(collection: .album(21)) == .ready(2020) }
        XCTAssertEqual(store.current.collection(id: .album(21))?.trackIds, [1, 2, 3])
        store.remove(collection: .album(21))
        // The first was asked for by itself as well.
        self.wait(store) { $0.tracks.map(\.track.id) == [1] && $0.collections.isEmpty }
        XCTAssertEqual(self.files.count, 2)
        store.removeAll()
        self.wait(store) { $0.tracks.isEmpty }
        XCTAssertEqual(self.files, [])
    }

    func testTheLikedTracksAreKeptAsAWhole() {
        let store = self.store()
        let all = (1 ... 120).map { track(Int64($0)) }
        // The end of the list goes two at a time.
        let _ = self.held.swap([111, 112])
        store.download(.liked, tracks: all)
        self.wait(store) { $0.status(trackId: 111) == .loading(0.0) }
        // Stopped: what has come stays, the rest is not waited for.
        store.stop(collection: .liked)
        self.wait(store) { $0.collections.isEmpty && $0.tracks.count == 110 }
        XCTAssertEqual(store.current.size, 111100)
        // The index has all of it, though it is not written after every track of a long list.
        XCTAssertEqual(self.store().current.tracks.count, 110)

        let _ = self.held.swap([])
        self.requested.swap([])
        store.download(.liked, tracks: all)
        self.wait(store) { $0.status(collection: .liked) == .ready(121200) }
        XCTAssertEqual(self.requested.with { $0 }, Array(111 ... 120))
        // One liked since then comes with the page.
        store.update(.liked, tracks: [track(121)] + all)
        self.wait(store) { $0.status(trackId: 121)?.isReady ?? false }
        XCTAssertEqual(self.store().current.collection(id: .liked)?.trackIds.count, 121)
        store.remove(collection: .liked)
        self.wait(store) { $0.tracks.isEmpty }
        XCTAssertEqual(self.files, [])
    }

    func testALongListSparesTheSource() {
        XCTAssertEqual(PlumaMusicOfflineStore.gap(waiting: 12, answerTime: 5.0), 0.0)
        XCTAssertEqual(PlumaMusicOfflineStore.gap(waiting: 2000, answerTime: 5.0), 10.0)
        // What the server keeps costs the source nothing.
        XCTAssertEqual(PlumaMusicOfflineStore.gap(waiting: 2000, answerTime: 0.3), 0.0)
    }

    func testAPlaylistFollowsItsChanges() {
        let playlist = PlumaMusicPlaylist(id: 51, accessHash: 52, ownerId: PeerId(1), isCreator: true, title: "Playlist", about: nil, cover: nil, tracksCount: 2, duration: 200, date: 1)
        let store = self.store()
        store.update(.playlist(playlist), tracks: [track(9)])
        store.download(.playlist(playlist), tracks: [track(1), track(2)])
        self.wait(store) { $0.status(collection: .playlist(51)) == .ready(2020) }
        // One that is not kept is not begun by looking at it.
        XCTAssertNil(store.current.status(trackId: 9))
        store.update(.playlist(playlist), tracks: [track(2), track(3)])
        self.wait(store) { $0.status(trackId: 3)?.isReady ?? false }
        XCTAssertEqual(Set(store.current.tracks.map(\.track.id)), [2, 3])
        // One track deleted by hand: the playlist is no longer whole, and does not get it back; the rest stay.
        store.remove(trackIds: [2])
        self.wait(store) { $0.tracks.map(\.track.id) == [3] }
        XCTAssertTrue(store.current.collections.isEmpty)
    }

    func testADeletedFileIsGotAgain() throws {
        let store = self.store()
        store.download([track(1)])
        self.wait(store) { $0.status(trackId: 1)?.isReady ?? false }
        for name in self.files {
            try FileManager.default.removeItem(atPath: self.directory + "/" + name)
        }
        XCTAssertNil(store.file(trackId: 1))
        let again = self.expectation(description: "downloaded again")
        again.assertForOverFulfill = false
        let disposable = store.state.start(next: { _ in
            if store.file(trackId: 1) != nil {
                again.fulfill()
            }
        })
        self.wait(for: [again], timeout: 5.0)
        disposable.dispose()
    }

    func testADamagedIndexIsAnEmptyOne() throws {
        try FileManager.default.createDirectory(atPath: self.directory, withIntermediateDirectories: true)
        try Data([1, 2, 3, 4, 5]).write(to: URL(fileURLWithPath: self.directory + "/index"))
        try Data([1]).write(to: URL(fileURLWithPath: self.directory + "/lost.m4a"))
        let store = self.store()
        XCTAssertTrue(store.current.tracks.isEmpty)
        store.download([track(1)])
        self.wait(store) { $0.status(trackId: 1)?.isReady ?? false }
        // What no index knows of does not stay on the device.
        XCTAssertFalse(self.files.contains("lost.m4a"))
    }
}

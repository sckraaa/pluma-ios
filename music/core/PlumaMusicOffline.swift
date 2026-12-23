import Foundation
import Postbox
import SwiftSignalKit

// pluma: the music kept on the device (ADR 0077 of the server repository, section 10). The files lie in the account's own
// directory, beside its database and not in the cache: neither the cache's cleaner nor its limits see them, and they go
// with the account when it is logged out (removeUnusedAccountDirectories). They are found by the track, not by the
// document: the server drops its copies, and the one on the device plays all the same, without a network too.

/// An album, a playlist or the liked tracks kept as a whole.
public enum PlumaMusicOfflineContent: Equatable {
    public enum Id: Hashable {
        case album(Int64)
        case playlist(Int64)
        case liked
    }

    case album(PlumaMusicAlbum)
    case playlist(PlumaMusicPlaylist)
    /// The liked tracks: a list of the library, no object of the server's.
    case liked

    public var id: Id {
        switch self {
        case let .album(album):
            return .album(album.id)
        case let .playlist(playlist):
            return .playlist(playlist.id)
        case .liked:
            return .liked
        }
    }
}

public enum PlumaMusicOfflineFailure: Int32, Equatable {
    case generic = 0
    /// The source no longer has the recording.
    case unavailable = 1
    /// There is no room on the device.
    case noSpace = 2
    /// The person's own limit for the downloads is reached.
    case limit = 3
}

public enum PlumaMusicOfflineStatus: Equatable {
    case waiting
    /// The share that has come; 0 while the server gets the recording.
    case loading(Float)
    /// The size of its files, in bytes.
    case ready(Int64)
    case failed(PlumaMusicOfflineFailure)

    public var isReady: Bool {
        if case .ready = self {
            return true
        }
        return false
    }
}

public struct PlumaMusicOfflineTrack: Equatable {
    public let track: PlumaMusicTrack
    public let status: PlumaMusicOfflineStatus
    /// When it was asked for.
    public let date: Int32

    public init(track: PlumaMusicTrack, status: PlumaMusicOfflineStatus, date: Int32) {
        self.track = track
        self.status = status
        self.date = date
    }
}

public struct PlumaMusicOfflineCollection: Equatable {
    public let content: PlumaMusicOfflineContent
    /// In the order of the album or the playlist.
    public let trackIds: [Int64]
    public let date: Int32

    public init(content: PlumaMusicOfflineContent, trackIds: [Int64], date: Int32) {
        self.content = content
        self.trackIds = trackIds
        self.date = date
    }
}

/// What the device keeps, and what is on its way there.
public struct PlumaMusicOffline: Equatable {
    /// The last asked for first.
    public let tracks: [PlumaMusicOfflineTrack]
    public let collections: [PlumaMusicOfflineCollection]
    /// How much may be kept, in bytes; 0 for as much as there is room for.
    public let limit: Int64
    private let statuses: [Int64: PlumaMusicOfflineStatus]

    public static let empty = PlumaMusicOffline(tracks: [], collections: [])

    public init(tracks: [PlumaMusicOfflineTrack], collections: [PlumaMusicOfflineCollection], limit: Int64 = 0) {
        self.tracks = tracks
        self.collections = collections
        self.limit = limit
        self.statuses = Dictionary(tracks.map { ($0.track.id, $0.status) }, uniquingKeysWith: { first, _ in first })
    }

    /// nil: the track is not kept.
    public func status(trackId: Int64) -> PlumaMusicOfflineStatus? {
        return self.statuses[trackId]
    }

    public func collection(id: PlumaMusicOfflineContent.Id) -> PlumaMusicOfflineCollection? {
        return self.collections.first(where: { $0.content.id == id })
    }

    /// The whole of an album or a playlist: ready when all of its tracks that can be had are; nil when it is not kept.
    public func status(collection id: PlumaMusicOfflineContent.Id) -> PlumaMusicOfflineStatus? {
        guard let collection = self.collection(id: id) else {
            return nil
        }
        var size: Int64 = 0
        var share: Float = 0.0
        var isLoading = false
        var failure: PlumaMusicOfflineFailure?
        for trackId in collection.trackIds {
            switch self.statuses[trackId] {
            case let .ready(value):
                size += value
                share += 1.0
            case let .loading(value):
                isLoading = true
                share += value
            case .waiting:
                isLoading = true
            case let .failed(value):
                if value != .unavailable {
                    failure = value
                }
            case nil:
                break
            }
        }
        if isLoading {
            return .loading(share / Float(max(1, collection.trackIds.count)))
        }
        return failure.flatMap { .failed($0) } ?? .ready(size)
    }

    /// The bytes on the device.
    public var size: Int64 {
        return self.tracks.reduce(0, { result, track in
            if case let .ready(size) = track.status {
                return result + size
            }
            return result
        })
    }

    public func track(id: Int64) -> PlumaMusicTrack? {
        return self.tracks.first(where: { $0.track.id == id })?.track
    }
}

private struct PlumaMusicStoredLyrics: PostboxCoding {
    let lyrics: PlumaMusicLyrics

    init(_ lyrics: PlumaMusicLyrics) {
        self.lyrics = lyrics
    }

    init(decoder: PostboxDecoder) {
        let isSynced = decoder.decodeBoolForKey("s", orElse: false)
        let texts = decoder.decodeStringArrayForKey("t")
        // In milliseconds, as the server gives them.
        let times = decoder.decodeInt32ArrayForKey("m")
        self.lyrics = PlumaMusicLyrics(isSynced: isSynced, lines: texts.enumerated().map { index, text in
            return PlumaMusicLyrics.Line(time: isSynced && times.indices.contains(index) && times[index] >= 0 ? Double(times[index]) / 1000.0 : nil, text: text)
        })
    }

    func encode(_ encoder: PostboxEncoder) {
        encoder.encodeBool(self.lyrics.isSynced, forKey: "s")
        encoder.encodeStringArray(self.lyrics.lines.map(\.text), forKey: "t")
        encoder.encodeInt32Array(self.lyrics.lines.map { $0.time.flatMap { Int32($0 * 1000.0) } ?? -1 }, forKey: "m")
    }
}

/// What the index keeps of a track. Every field decodes to a default, as in the messages (PlumaMusicModels.swift).
struct PlumaMusicOfflineRecord: Equatable, PostboxCoding {
    var track: PlumaMusicTrack
    let date: Int32
    /// Asked for by itself, not only as a part of an album or a playlist.
    var isSingle: Bool
    /// The files' names in the store's directory; nil until the sound is there.
    var fileName: String?
    var coverName: String?
    var mimeType: String
    var size: Int64
    /// The id of the file as the app's player reads it: another one for every download, as the player keeps what it has
    /// read under it.
    var resourceId: Int64
    var failure: PlumaMusicOfflineFailure?
    /// The words, for the player without a network; nil until they are there.
    var lyrics: PlumaMusicLyrics?

    init(track: PlumaMusicTrack, date: Int32, isSingle: Bool) {
        self.track = track
        self.date = date
        self.isSingle = isSingle
        self.fileName = nil
        self.coverName = nil
        self.mimeType = "audio/mp4"
        self.size = 0
        self.resourceId = 0
        self.failure = nil
        self.lyrics = nil
    }

    init(decoder: PostboxDecoder) {
        self.track = PlumaMusicTrack(decoder: decoder)
        self.date = decoder.decodeInt32ForKey("od", orElse: 0)
        self.isSingle = decoder.decodeBoolForKey("os", orElse: true)
        self.fileName = decoder.decodeOptionalStringForKey("of")
        self.coverName = decoder.decodeOptionalStringForKey("oc")
        self.mimeType = decoder.decodeStringForKey("om", orElse: "audio/mp4")
        self.size = decoder.decodeInt64ForKey("oz", orElse: 0)
        self.resourceId = decoder.decodeInt64ForKey("or", orElse: 0)
        self.failure = decoder.decodeOptionalInt32ForKey("ox").flatMap(PlumaMusicOfflineFailure.init(rawValue:))
        self.lyrics = (decoder.decodeObjectForKey("ol", decoder: { PlumaMusicStoredLyrics(decoder: $0) }) as? PlumaMusicStoredLyrics)?.lyrics
    }

    func encode(_ encoder: PostboxEncoder) {
        self.track.encode(encoder)
        encoder.encodeInt32(self.date, forKey: "od")
        encoder.encodeBool(self.isSingle, forKey: "os")
        encoder.encodePlumaOptional(self.fileName, forKey: "of")
        encoder.encodePlumaOptional(self.coverName, forKey: "oc")
        encoder.encodeString(self.mimeType, forKey: "om")
        encoder.encodeInt64(self.size, forKey: "oz")
        encoder.encodeInt64(self.resourceId, forKey: "or")
        encoder.encodePlumaOptional(self.failure?.rawValue, forKey: "ox")
        encoder.encodePlumaOptional(self.lyrics.flatMap(PlumaMusicStoredLyrics.init), forKey: "ol")
    }
}

extension PlumaMusicOfflineCollection: PostboxCoding {
    public init(decoder: PostboxDecoder) {
        if decoder.decodeBoolForKey("lk", orElse: false) {
            self.content = .liked
        } else if decoder.decodeBoolForKey("al", orElse: false) {
            self.content = .album(PlumaMusicAlbum(decoder: decoder))
        } else {
            self.content = .playlist(PlumaMusicPlaylist(decoder: decoder))
        }
        self.trackIds = decoder.decodeInt64ArrayForKey("ct")
        self.date = decoder.decodeInt32ForKey("cd", orElse: 0)
    }

    public func encode(_ encoder: PostboxEncoder) {
        switch self.content {
        case let .album(album):
            album.encode(encoder)
            encoder.encodeBool(true, forKey: "al")
        case let .playlist(playlist):
            playlist.encode(encoder)
            encoder.encodeBool(false, forKey: "al")
        case .liked:
            encoder.encodeBool(true, forKey: "lk")
        }
        encoder.encodeInt64Array(self.trackIds, forKey: "ct")
        encoder.encodeInt32(self.date, forKey: "cd")
    }
}

struct PlumaMusicOfflineIndex: Equatable, PostboxCoding {
    var records: [PlumaMusicOfflineRecord] = []
    var collections: [PlumaMusicOfflineCollection] = []
    var limit: Int64 = 0

    init() {
    }

    init(decoder: PostboxDecoder) {
        self.records = decoder.decodeObjectArrayWithDecoderForKey("r")
        self.collections = decoder.decodeObjectArrayWithDecoderForKey("c")
        self.limit = decoder.decodeInt64ForKey("l", orElse: 0)
    }

    func encode(_ encoder: PostboxEncoder) {
        encoder.encodeObjectArray(self.records, forKey: "r")
        encoder.encodeObjectArray(self.collections, forKey: "c")
        encoder.encodeInt64(self.limit, forKey: "l")
    }

    /// Whether a file of this size is within the limit.
    func fits(_ size: Int64) -> Bool {
        return self.limit == 0 || self.records.reduce(size, { $1.fileName == nil ? $0 : $0 + $1.size }) <= self.limit
    }

    func index(_ trackId: Int64) -> Int? {
        return self.records.firstIndex(where: { $0.track.id == trackId })
    }

    /// Takes out the tracks nobody keeps any more: not asked for by themselves and of no kept list.
    mutating func removeOrphans() {
        let kept = Set(self.collections.flatMap { $0.trackIds })
        self.records.removeAll(where: { !$0.isSingle && !kept.contains($0.track.id) })
    }
}

enum PlumaMusicOfflineLoad {
    case progress(Float)
    /// The whole file is there; the closure puts a copy of it at a path, false when it cannot.
    case done(copy: (String) -> Bool)
}

/// Where the store gets its files from.
struct PlumaMusicOfflineSource {
    let trackFile: (_ trackId: Int64) -> Signal<PlumaMusicTrackFile, PlumaMusicError>
    let load: (_ file: TelegramMediaFile) -> Signal<PlumaMusicOfflineLoad, NoError>
    /// Ends without a copy when there is no picture to be had.
    let loadCover: (_ cover: TelegramMediaImage) -> Signal<(String) -> Bool, NoError>
    /// Ends without the words when nobody has them.
    var lyrics: (_ trackId: Int64) -> Signal<PlumaMusicLyrics, NoError> = { _ in .complete() }
    let freeSpace: () -> Int64
}

public final class PlumaMusicOfflineStore {
    /// The server gets the recordings one by one for everybody: a list takes no more than this at a time (ADR 0077).
    static let maxActive = 2
    /// What is left free on the device whatever is downloaded.
    static let reservedSpace: Int64 = 200 * 1024 * 1024
    /// A list longer than this is downloaded at a walk, one track in `longListGap` seconds: every one of them is asked of the
    /// server's source, which shuts out an address that asks for too much, and the music stops for everybody.
    static let longList = 50
    static let longListGap: Double = 10.0
    /// An answer as quick as this came from what the server keeps, and cost its source nothing.
    static let keptAnswer: Double = 1.0
    /// The least time between the starts of two downloads, while `waiting` are still to come.
    static func gap(waiting: Int, answerTime: Double) -> Double {
        return waiting <= longList || answerTime < keptAnswer ? 0.0 : longListGap
    }

    /// The index of a long list is a few megabytes: it is written once in this time, not after every track.
    static let longIndex = 100
    static let indexInterval: Double = 30.0
    /// How many times a file that broke off is begun again.
    static let maxAttempts = 3
    /// How long a track waits for its picture, in seconds.
    static let coverTimeout: Double = 30.0

    /// What a person can choose from; 0 is no limit.
    public static let limits: [Int64] = [0, 1, 5, 10, 50].map { $0 * 1024 * 1024 * 1024 }

    private let queue = Queue(name: "PlumaMusicOffline")
    private let directory: String
    private let source: PlumaMusicOfflineSource
    private let indexValue: Atomic<PlumaMusicOfflineIndex>
    private let statePromise: ValuePromise<PlumaMusicOffline>

    // Of the queue.
    private var active: [Int64: Disposable] = [:]
    private var progress: [Int64: Float] = [:]
    private var attempts: [Int64: Int] = [:]
    /// When the last download began, and how long the server took to give its file.
    private var startedAt: Double?
    private var answerTime: Double = 0.0
    private var isStarting = false
    private var isStartNeeded = false
    private var nextTimer: SwiftSignalKit.Timer?
    private var writeTimer: SwiftSignalKit.Timer?
    /// The words of the downloaded tracks, one after the other: those that were asked for since the start.
    private var askedLyrics = Set<Int64>()
    private var isAskingLyrics = false
    private let lyricsDisposable = MetaDisposable()

    public var state: Signal<PlumaMusicOffline, NoError> {
        return self.statePromise.get()
    }

    /// The state as it is at this moment, but for how far the downloads are.
    public var current: PlumaMusicOffline {
        return PlumaMusicOfflineStore.state(self.indexValue.with { $0 }, progress: [:])
    }

    init(directory: String, source: PlumaMusicOfflineSource) {
        self.directory = directory
        self.source = source
        var index = PlumaMusicOfflineIndex()
        if let data = try? Data(contentsOf: URL(fileURLWithPath: PlumaMusicOfflineStore.indexPath(directory))) {
            index = PlumaMusicOfflineIndex(decoder: PostboxDecoder(buffer: MemoryBuffer(data: data)))
        }
        self.indexValue = Atomic(value: index)
        self.statePromise = ValuePromise(PlumaMusicOfflineStore.state(index, progress: [:]), ignoreRepeated: true)
        self.queue.async { [weak self] in
            self?.removeUnknownFiles()
            self?.startNext()
        }
    }

    deinit {
        for disposable in self.active.values {
            disposable.dispose()
        }
        self.lyricsDisposable.dispose()
        self.nextTimer?.invalidate()
        self.writeTimer?.invalidate()
    }

    private static func indexPath(_ directory: String) -> String {
        return directory + "/index"
    }

    private static func state(_ index: PlumaMusicOfflineIndex, progress: [Int64: Float]) -> PlumaMusicOffline {
        let tracks = index.records.map { record -> PlumaMusicOfflineTrack in
            let status: PlumaMusicOfflineStatus
            if record.fileName != nil {
                status = .ready(record.size)
            } else if let failure = record.failure {
                status = .failed(failure)
            } else if let share = progress[record.track.id] {
                status = .loading(share)
            } else {
                status = .waiting
            }
            return PlumaMusicOfflineTrack(track: record.track, status: status, date: record.date)
        }
        // A stable order for what was asked for in one second: the list's own.
        let sorted = tracks.enumerated().sorted(by: { ($1.element.date, $0.offset) < ($0.element.date, $1.offset) }).map { $0.element }
        return PlumaMusicOffline(tracks: sorted, collections: index.collections.sorted(by: { $0.date > $1.date }), limit: index.limit)
    }

    // MARK: What plays

    /// The file of a track that is on the device, with its cover there; nil when it is not.
    public func file(trackId: Int64) -> TelegramMediaFile? {
        guard let record = self.indexValue.with({ index in index.index(trackId).flatMap { index.records[$0] } }), let fileName = record.fileName else {
            return nil
        }
        let path = self.directory + "/" + fileName
        guard FileManager.default.fileExists(atPath: path) else {
            // The file is gone from under the index: it is got again, and plays from the server until then.
            self.queue.async { [weak self] in
                self?.lost(trackId: trackId)
            }
            return nil
        }
        var track = record.track
        if let cover = self.cover(record) {
            track = track.withCover(cover)
        }
        let file = TelegramMediaFile(fileId: MediaId(namespace: Namespaces.Media.LocalFile, id: record.resourceId), partialReference: nil, resource: LocalFileReferenceMediaResource(localFilePath: path, randomId: record.resourceId, size: record.size), previewRepresentations: [], videoThumbnails: [], immediateThumbnailData: nil, mimeType: record.mimeType, size: record.size, attributes: [], alternativeRepresentations: [])
        return track.playableFile(file)
    }

    private func cover(_ record: PlumaMusicOfflineRecord) -> TelegramMediaImage? {
        guard let coverName = record.coverName, let size = record.track.cover.flatMap({ largestImageRepresentation($0.representations) })?.dimensions else {
            return nil
        }
        let resource = LocalFileReferenceMediaResource(localFilePath: self.directory + "/" + coverName, randomId: record.resourceId &+ 1)
        return TelegramMediaImage(imageId: MediaId(namespace: Namespaces.Media.LocalImage, id: record.resourceId), representations: [TelegramMediaImageRepresentation(dimensions: size, resource: resource, progressiveSizes: [], immediateThumbnailData: nil)], immediateThumbnailData: nil, reference: nil, partialReference: nil, flags: [])
    }

    /// The track with the cover the device has: for the screens that show without a network.
    public func track(id: Int64) -> PlumaMusicTrack? {
        guard let record = self.indexValue.with({ index in index.index(id).flatMap { index.records[$0] } }) else {
            return nil
        }
        return self.cover(record).flatMap { record.track.withCover($0) } ?? record.track
    }

    /// The words that are kept with a track.
    public func lyrics(trackId: Int64) -> PlumaMusicLyrics? {
        return self.indexValue.with { index in index.index(trackId).flatMap { index.records[$0].lyrics } }
    }

    // MARK: Changes

    public func download(_ tracks: [PlumaMusicTrack]) {
        self.queue.async {
            self.add(tracks, isSingle: true)
            self.changed()
        }
    }

    public func download(_ content: PlumaMusicOfflineContent, tracks: [PlumaMusicTrack]) {
        self.queue.async {
            self.keep(content, tracks: tracks)
        }
    }

    /// An album or a playlist as the server has it now: when it is kept, what was added to it is downloaded, and what was
    /// taken out of it is deleted.
    public func update(_ content: PlumaMusicOfflineContent, tracks: [PlumaMusicTrack]) {
        self.queue.async {
            guard let current = self.indexValue.with({ index in index.collections.first(where: { $0.content.id == content.id }) }) else {
                return
            }
            if current.content != content || current.trackIds != tracks.map(\.id) {
                self.keep(content, tracks: tracks)
            }
        }
    }

    public func remove(trackIds: [Int64]) {
        self.queue.async {
            let removed = Set(trackIds)
            self.modify { index in
                index.records.removeAll(where: { removed.contains($0.track.id) })
                // An album without one of its tracks is no longer kept as a whole; the rest of them stay.
                for collection in index.collections where !removed.isDisjoint(with: collection.trackIds) {
                    for trackId in collection.trackIds {
                        if let i = index.index(trackId) {
                            index.records[i].isSingle = true
                        }
                    }
                }
                index.collections.removeAll(where: { !removed.isDisjoint(with: $0.trackIds) })
            }
        }
    }

    public func remove(collection id: PlumaMusicOfflineContent.Id) {
        self.queue.async {
            self.modify { index in
                if id == .liked, let collection = index.collections.first(where: { $0.content.id == id }) {
                    // Those of a list that was stopped before are kept one by one since then, and go with it now.
                    let ids = Set(collection.trackIds)
                    for i in index.records.indices where ids.contains(index.records[i].track.id) {
                        index.records[i].isSingle = false
                    }
                }
                index.collections.removeAll(where: { $0.content.id == id })
                index.removeOrphans()
            }
        }
    }

    /// The rest of a list is not downloaded; what has come stays, for it may have taken hours.
    public func stop(collection id: PlumaMusicOfflineContent.Id) {
        self.queue.async {
            self.modify { index in
                guard let collection = index.collections.first(where: { $0.content.id == id }) else {
                    return
                }
                let ids = Set(collection.trackIds)
                for i in index.records.indices where index.records[i].fileName != nil && ids.contains(index.records[i].track.id) {
                    index.records[i].isSingle = true
                }
                index.collections.removeAll(where: { $0.content.id == id })
                index.removeOrphans()
            }
        }
    }

    public func removeAll() {
        self.queue.async {
            self.modify { index in
                index.records = []
                index.collections = []
            }
        }
    }

    /// What is kept already stays, over a smaller limit too.
    public func setLimit(_ limit: Int64) {
        self.queue.async {
            self.modify { index in
                index.limit = limit
            }
        }
    }

    // MARK: Of the queue

    private func add(_ tracks: [PlumaMusicTrack], isSingle: Bool) {
        let date = Int32(Date().timeIntervalSince1970)
        for track in tracks {
            self.attempts[track.id] = nil
        }
        let _ = self.indexValue.modify { index in
            var index = index
            var places = Dictionary(index.records.enumerated().map { ($0.element.track.id, $0.offset) }, uniquingKeysWith: { first, _ in first })
            for track in tracks {
                if let i = places[track.id] {
                    index.records[i].isSingle = index.records[i].isSingle || isSingle
                    index.records[i].failure = nil
                } else if !track.isUnavailable {
                    places[track.id] = index.records.count
                    index.records.append(PlumaMusicOfflineRecord(track: track, date: date, isSingle: isSingle))
                }
            }
            return index
        }
    }

    private func keep(_ content: PlumaMusicOfflineContent, tracks: [PlumaMusicTrack]) {
        self.add(tracks, isSingle: false)
        self.modify { index in
            let collection = PlumaMusicOfflineCollection(content: content, trackIds: tracks.map(\.id), date: index.collections.first(where: { $0.content.id == content.id })?.date ?? Int32(Date().timeIntervalSince1970))
            index.collections.removeAll(where: { $0.content.id == content.id })
            index.collections.append(collection)
            index.removeOrphans()
        }
    }

    /// `isArrival`: something came by itself, which a long list writes down with what comes after it. An app that is ended
    /// before that gets it again.
    private func modify(isArrival: Bool = false, _ f: (inout PlumaMusicOfflineIndex) -> Void) {
        let _ = self.indexValue.modify { index in
            var index = index
            f(&index)
            return index
        }
        self.changed(isArrival: isArrival)
    }

    /// Writes the index, lets the files and the downloads go that it no longer has, and goes on with what is to be got.
    private func changed(isArrival: Bool = false) {
        let index = self.indexValue.with { $0 }
        let ids = Set(index.records.map(\.track.id))
        for (trackId, disposable) in self.active where !ids.contains(trackId) {
            disposable.dispose()
            self.active.removeValue(forKey: trackId)
            self.progress.removeValue(forKey: trackId)
        }
        if isArrival && index.records.count > PlumaMusicOfflineStore.longIndex {
            self.writeSoon()
        } else {
            self.write(index)
            self.removeUnknownFiles()
        }
        self.startNext()
        self.publish()
    }

    private func publish() {
        self.statePromise.set(PlumaMusicOfflineStore.state(self.indexValue.with { $0 }, progress: self.progress))
    }

    private func writeSoon() {
        guard self.writeTimer == nil else {
            return
        }
        let timer = SwiftSignalKit.Timer(timeout: PlumaMusicOfflineStore.indexInterval, repeat: false, completion: { [weak self] in
            guard let self else {
                return
            }
            self.write(self.indexValue.with { $0 })
        }, queue: self.queue)
        self.writeTimer = timer
        timer.start()
    }

    private func write(_ index: PlumaMusicOfflineIndex) {
        self.writeTimer?.invalidate()
        self.writeTimer = nil
        let encoder = PostboxEncoder()
        index.encode(encoder)
        do {
            try self.createDirectory()
            try encoder.makeData().write(to: URL(fileURLWithPath: PlumaMusicOfflineStore.indexPath(self.directory)), options: [.atomic])
        } catch {
            // The next change writes the whole of it again; until then a restart shows what was written before.
            Logger.shared.log("PlumaMusicOffline", "the index is not written: \((error as NSError).domain) \((error as NSError).code)")
        }
    }

    private func removeUnknownFiles() {
        guard let names = try? FileManager.default.contentsOfDirectory(atPath: self.directory) else {
            return
        }
        var known: Set<String> = ["index"]
        self.indexValue.with { index in
            for record in index.records {
                if let fileName = record.fileName {
                    known.insert(fileName)
                }
                if let coverName = record.coverName {
                    known.insert(coverName)
                }
            }
        }
        for name in names where !known.contains(name) {
            let _ = try? FileManager.default.removeItem(atPath: self.directory + "/" + name)
        }
    }

    private func lost(trackId: Int64) {
        self.modify { index in
            if let i = index.index(trackId) {
                index.records[i].fileName = nil
                index.records[i].coverName = nil
            }
        }
    }

    /// A track whose file is at hand is done before its `start` returns, and what comes after it is begun here, not inside
    /// of it: the calls of a long list would not fit on the stack.
    private func startNext() {
        self.isStartNeeded = true
        if self.isStarting {
            return
        }
        self.isStarting = true
        while self.isStartNeeded {
            self.isStartNeeded = false
            self.startWaiting()
        }
        self.isStarting = false
        self.askLyrics()
    }

    private func startWaiting() {
        self.nextTimer?.invalidate()
        self.nextTimer = nil
        let records = self.indexValue.with { $0.records }
        let waiting = records.reduce(0, { $1.fileName == nil && $1.failure == nil && self.active[$1.track.id] == nil ? $0 + 1 : $0 })
        let isLong = waiting > PlumaMusicOfflineStore.longList
        for record in records {
            if self.active.count >= (isLong ? 1 : PlumaMusicOfflineStore.maxActive) {
                break
            }
            let gap = PlumaMusicOfflineStore.gap(waiting: waiting, answerTime: self.answerTime)
            if gap > 0.0, let startedAt = self.startedAt {
                let left = startedAt + gap - CFAbsoluteTimeGetCurrent()
                if left > 0.0 {
                    let timer = SwiftSignalKit.Timer(timeout: min(left, gap), repeat: false, completion: { [weak self] in
                        self?.startNext()
                        self?.publish()
                    }, queue: self.queue)
                    self.nextTimer = timer
                    timer.start()
                    break
                }
            }
            if record.fileName == nil, record.failure == nil, self.active[record.track.id] == nil {
                self.start(record.track)
                if self.isStartNeeded {
                    // The list is another one by now.
                    break
                }
            }
        }
    }

    /// Gets the words of what is on the device and has none yet: of the tracks downloaded just now, and by an older build.
    private func askLyrics() {
        guard !self.isAskingLyrics, self.active.isEmpty, let record = self.indexValue.with({ $0.records }).first(where: { $0.fileName != nil && $0.lyrics == nil && !self.askedLyrics.contains($0.track.id) }) else {
            return
        }
        let trackId = record.track.id
        self.askedLyrics.insert(trackId)
        self.isAskingLyrics = true
        self.lyricsDisposable.set((self.source.lyrics(trackId)
        |> take(1)
        |> deliverOn(self.queue)).start(next: { [weak self] lyrics in
            self?.modify(isArrival: true) { index in
                if let i = index.index(trackId), !lyrics.lines.isEmpty {
                    index.records[i].lyrics = lyrics
                }
            }
        }, completed: { [weak self] in
            // Not from inside of this answer: those of a long list would not fit on the stack.
            self?.queue.justDispatch {
                self?.isAskingLyrics = false
                self?.askLyrics()
            }
        }))
    }

    /// Where the files are put; it is made before the first of them.
    private func createDirectory() throws {
        if FileManager.default.fileExists(atPath: self.directory) {
            return
        }
        try FileManager.default.createDirectory(atPath: self.directory, withIntermediateDirectories: true)
        // What can be downloaded again has no place in the device's backup.
        var url = URL(fileURLWithPath: self.directory, isDirectory: true)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try url.setResourceValues(values)
    }

    private enum Step {
        case progress(Float)
        case done(track: PlumaMusicTrack, mimeType: String, fileName: String, coverName: String?, size: Int64, resourceId: Int64)
        case failed(PlumaMusicOfflineFailure)
        /// The file broke off: the server may have replaced its copy.
        case interrupted
    }

    private func start(_ track: PlumaMusicTrack) {
        let trackId = track.id
        let source = self.source
        let directory = self.directory
        let queue = self.queue
        let index = self.indexValue
        self.progress[trackId] = 0.0
        let startedAt = CFAbsoluteTimeGetCurrent()
        self.startedAt = startedAt
        // Until the server answers: the source is being asked.
        self.answerTime = .greatestFiniteMagnitude
        let signal: Signal<Step, NoError> = (source.trackFile(trackId)
        |> deliverOn(queue)
        |> afterNext { [weak self] _ in
            self?.answerTime = CFAbsoluteTimeGetCurrent() - startedAt
        })
        |> map(Optional.init)
        |> mapToSignal { result -> Signal<Step, PlumaMusicError> in
            guard let result else {
                return .complete()
            }
            if source.freeSpace() - (result.file.size ?? 0) < PlumaMusicOfflineStore.reservedSpace {
                return .single(.failed(.noSpace))
            }
            if !index.with({ $0.fits(result.file.size ?? 0) }) {
                return .single(.failed(.limit))
            }
            let resourceId = Int64.random(in: 1 ..< Int64.max - 1)
            // Copies where the file lies as soon as it is whole: the cache may drop it at any time after.
            let sound = source.load(result.file)
            |> deliverOn(queue)
            |> mapToSignal { load -> Signal<Step, NoError> in
                switch load {
                case let .progress(value):
                    return .single(.progress(value))
                case let .done(copy):
                    let fileName = "\(resourceId).\(plumaMusicFileExtension(mimeType: result.file.mimeType))"
                    guard let size = plumaCopyFile(copy, to: directory + "/" + fileName) else {
                        return .single(source.freeSpace() < PlumaMusicOfflineStore.reservedSpace ? .failed(.noSpace) : .interrupted)
                    }
                    let cover: Signal<((String) -> Bool)?, NoError>
                    if let image = result.track.cover {
                        cover = source.loadCover(image)
                        |> map(Optional.init)
                        |> then(.single(nil))
                        |> take(1)
                        |> timeout(PlumaMusicOfflineStore.coverTimeout, queue: queue, alternate: .single(nil))
                    } else {
                        cover = .single(nil)
                    }
                    return cover
                    |> deliverOn(queue)
                    |> map { copyCover -> Step in
                        var coverName: String?
                        var total = size
                        if let copyCover, let coverSize = plumaCopyFile(copyCover, to: directory + "/\(resourceId).jpg") {
                            coverName = "\(resourceId).jpg"
                            total += coverSize
                        }
                        return .done(track: result.track, mimeType: result.file.mimeType, fileName: fileName, coverName: coverName, size: total, resourceId: resourceId)
                    }
                }
            }
            // The load that ends without the whole file broke off.
            return (sound |> then(.single(.interrupted))) |> castError(PlumaMusicError.self)
        }
        |> `catch` { error -> Signal<Step, NoError> in
            return .single(.failed(error == .trackUnavailable || error == .notFound ? .unavailable : .generic))
        }
        let disposable = MetaDisposable()
        self.active[trackId] = disposable
        disposable.set((signal
        |> deliverOn(queue)).start(next: { [weak self] step in
            self?.advance(trackId, step)
        }))
    }

    private func advance(_ trackId: Int64, _ step: Step) {
        guard let disposable = self.active[trackId] else {
            return
        }
        switch step {
        case let .progress(value):
            // By whole percents: every change redraws the lists.
            let value = floor(value * 100.0) / 100.0
            if self.progress[trackId] != value {
                self.progress[trackId] = value
                self.publish()
            }
            return
        case let .done(track, mimeType, fileName, coverName, size, resourceId):
            self.finish(trackId, disposable)
            self.modify(isArrival: true) { index in
                if let i = index.index(trackId) {
                    index.records[i].track = track
                    index.records[i].mimeType = mimeType
                    index.records[i].fileName = fileName
                    index.records[i].coverName = coverName
                    index.records[i].size = size
                    index.records[i].resourceId = resourceId
                }
            }
        case let .failed(failure) where failure == .limit || failure == .noSpace:
            // Nothing more fits: the rest would only say the same.
            for (trackId, disposable) in self.active {
                self.finish(trackId, disposable)
            }
            self.modify { index in
                for i in index.records.indices where index.records[i].fileName == nil && index.records[i].failure == nil {
                    index.records[i].failure = failure
                }
            }
        case let .failed(failure):
            self.finish(trackId, disposable)
            self.modify(isArrival: true) { index in
                if let i = index.index(trackId) {
                    index.records[i].failure = failure
                }
            }
        case .interrupted:
            self.finish(trackId, disposable)
            let attempts = (self.attempts[trackId] ?? 0) + 1
            self.attempts[trackId] = attempts
            if attempts >= PlumaMusicOfflineStore.maxAttempts {
                self.modify { index in
                    if let i = index.index(trackId) {
                        index.records[i].failure = .generic
                    }
                }
            } else {
                self.startNext()
                self.publish()
            }
        }
    }

    private func finish(_ trackId: Int64, _ disposable: Disposable) {
        self.active.removeValue(forKey: trackId)
        self.progress.removeValue(forKey: trackId)
        disposable.dispose()
    }
}

extension PlumaMusicTrack {
    func withCover(_ cover: TelegramMediaImage?) -> PlumaMusicTrack {
        return PlumaMusicTrack(id: self.id, title: self.title, performer: self.performer, duration: self.duration, albumId: self.albumId, album: self.album, artistId: self.artistId, cover: cover, isExplicit: self.isExplicit, hasClip: self.hasClip, hasLyrics: self.hasLyrics, isUnavailable: self.isUnavailable)
    }
}

/// The system's players tell the kind of a file by its name.
private func plumaMusicFileExtension(mimeType: String) -> String {
    switch mimeType {
    case "audio/mpeg", "audio/mp3":
        return "mp3"
    case "audio/ogg", "audio/opus":
        return "ogg"
    case "audio/webm":
        return "webm"
    case "audio/flac", "audio/x-flac":
        return "flac"
    default:
        return "m4a"
    }
}

/// The size of the copy, nil when there is none.
private func plumaCopyFile(_ copy: (String) -> Bool, to path: String) -> Int64? {
    let _ = try? FileManager.default.removeItem(atPath: path)
    guard copy(path), let size = (try? FileManager.default.attributesOfItem(atPath: path))?[.size] as? NSNumber, size.int64Value > 0 else {
        let _ = try? FileManager.default.removeItem(atPath: path)
        return nil
    }
    return size.int64Value
}

private func plumaLoadResource(mediaBox: MediaBox, reference: MediaResourceReference, contentType: MediaResourceUserContentType) -> Signal<PlumaMusicOfflineLoad, NoError> {
    let resource = reference.resource
    return Signal { subscriber in
        let disposables = DisposableSet()
        disposables.add((mediaBox.resourceStatus(resource)
        |> filter { status in
            if case .Fetching = status {
                return true
            }
            return false
        }).start(next: { status in
            if case let .Fetching(_, progress) = status {
                subscriber.putNext(.progress(progress))
            }
        }))
        disposables.add((mediaBox.resourceData(resource)
        |> filter { $0.complete }
        |> take(1)).start(next: { data in
            subscriber.putNext(.done(copy: { data.export(to: $0) }))
            subscriber.putCompletion()
        }))
        disposables.add(fetchedMediaResource(mediaBox: mediaBox, userLocation: .other, userContentType: contentType, reference: reference, continueInBackground: true).start(error: { _ in
            subscriber.putCompletion()
        }))
        return disposables
    }
}

extension PlumaMusicOfflineStore {
    convenience init(account: Account) {
        let mediaBox = account.postbox.mediaBox
        let postbox = account.postbox
        let network = account.network
        let accountPeerId = account.peerId
        let files = account.mediaReferenceRevalidationContext.plumaMusicFiles
        let basePath = account.basePath
        let directory = basePath + "/pluma-music"
        self.init(directory: directory, source: PlumaMusicOfflineSource(trackFile: { trackId in
            return plumaMusicPrepared {
                return plumaRequestTrackFile(network: network, files: files, trackId: trackId)
            }
        }, load: { file in
            return plumaLoadResource(mediaBox: mediaBox, reference: FileMediaReference.standalone(media: file).resourceReference(file.resource), contentType: .audio)
        }, loadCover: { cover in
            guard let representation = largestImageRepresentation(cover.representations) else {
                return .complete()
            }
            return plumaLoadResource(mediaBox: mediaBox, reference: ImageMediaReference.standalone(media: cover).resourceReference(representation.resource), contentType: .image)
            |> mapToSignal { load -> Signal<(String) -> Bool, NoError> in
                if case let .done(copy) = load {
                    return .single(copy)
                }
                return .complete()
            }
        }, lyrics: { trackId in
            return PlumaMusicRequests(postbox: postbox, network: network, accountPeerId: accountPeerId, files: files).lyrics(trackId: trackId)
            |> `catch` { _ -> Signal<PlumaMusicLyrics, NoError> in
                return .complete()
            }
        }, freeSpace: {
            let values = try? URL(fileURLWithPath: basePath).resourceValues(forKeys: [.volumeAvailableCapacityKey])
            return values?.volumeAvailableCapacity.flatMap(Int64.init) ?? Int64.max
        }))
    }
}

public extension TelegramEngine {
    /// The music kept on the device.
    var plumaMusicOffline: PlumaMusicOfflineStore {
        return self.account.plumaMusicOffline
    }
}

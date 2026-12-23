import Foundation
import Postbox
import SwiftSignalKit
internal import TelegramApi
import MtProtoKit

// pluma: the requests of the Music section (ADR 0077 of the server repository, section 6), as TelegramEngine has them for
// the rest of the app: `engine.plumaMusic`. A method that takes a hash gives nil when the server says that nothing has
// changed. Lists that pages are read of have the offset of the next page, nil at their end.

public struct PlumaMusicArtist: Equatable {
    public let id: Int64
    public let name: String
    public let photo: TelegramMediaImage?

    public init(id: Int64, name: String, photo: TelegramMediaImage?) {
        self.id = id
        self.name = name
        self.photo = photo
    }
}

/// A part of the home screen. `kind` is the server's stable name of it; the app titles it by its own strings.
public struct PlumaMusicSection: Equatable {
    public let kind: String
    /// A text of a person's (the name of a playlist), when the section has one.
    public let title: String?
    public let tracks: [PlumaMusicTrack]
    public let albums: [PlumaMusicAlbum]
    public let artists: [PlumaMusicArtist]
    public let playlists: [PlumaMusicPlaylist]

    public init(kind: String, title: String?, tracks: [PlumaMusicTrack], albums: [PlumaMusicAlbum], artists: [PlumaMusicArtist], playlists: [PlumaMusicPlaylist]) {
        self.kind = kind
        self.title = title
        self.tracks = tracks
        self.albums = albums
        self.artists = artists
        self.playlists = playlists
    }
}

public struct PlumaMusicHome: Equatable {
    public let hash: Int64
    public let sections: [PlumaMusicSection]

    public init(hash: Int64, sections: [PlumaMusicSection]) {
        self.hash = hash
        self.sections = sections
    }
}

/// A page of a list: of a search, of the library, of a chart, of the history, or the tracks of a radio.
public struct PlumaMusicItems: Equatable {
    /// How many items the whole list has.
    public let count: Int32
    public let tracks: [PlumaMusicTrack]
    public let albums: [PlumaMusicAlbum]
    public let artists: [PlumaMusicArtist]
    public let playlists: [PlumaMusicPlaylist]
    public let nextOffset: String?
    public let hash: Int64

    public init(count: Int32, tracks: [PlumaMusicTrack], albums: [PlumaMusicAlbum], artists: [PlumaMusicArtist], playlists: [PlumaMusicPlaylist], nextOffset: String?, hash: Int64) {
        self.count = count
        self.tracks = tracks
        self.albums = albums
        self.artists = artists
        self.playlists = playlists
        self.nextOffset = nextOffset
        self.hash = hash
    }

    public var isEmpty: Bool {
        return self.tracks.isEmpty && self.albums.isEmpty && self.artists.isEmpty && self.playlists.isEmpty
    }
}

public struct PlumaMusicAlbumFull: Equatable {
    public let album: PlumaMusicAlbum
    public let tracks: [PlumaMusicTrack]

    public init(album: PlumaMusicAlbum, tracks: [PlumaMusicTrack]) {
        self.album = album
        self.tracks = tracks
    }
}

public struct PlumaMusicArtistFull: Equatable {
    public let artist: PlumaMusicArtist
    public let topTracks: [PlumaMusicTrack]
    public let albums: [PlumaMusicAlbum]

    public init(artist: PlumaMusicArtist, topTracks: [PlumaMusicTrack], albums: [PlumaMusicAlbum]) {
        self.artist = artist
        self.topTracks = topTracks
        self.albums = albums
    }
}

/// A page of a playlist, from the offset it was asked for.
public struct PlumaMusicPlaylistFull: Equatable {
    public let playlist: PlumaMusicPlaylist
    public let count: Int32
    public let tracks: [PlumaMusicTrack]
    public let owner: EnginePeer?
    public let hash: Int64

    public init(playlist: PlumaMusicPlaylist, count: Int32, tracks: [PlumaMusicTrack], owner: EnginePeer?, hash: Int64) {
        self.playlist = playlist
        self.count = count
        self.tracks = tracks
        self.owner = owner
        self.hash = hash
    }
}

/// What the account has saved, by ids alone: the hearts of every list.
public struct PlumaMusicLibraryIds: Equatable {
    public let hash: Int64
    public let tracks: [Int64]
    public let albums: [Int64]
    public let artists: [Int64]

    public init(hash: Int64, tracks: [Int64], albums: [Int64], artists: [Int64]) {
        self.hash = hash
        self.tracks = tracks
        self.albums = albums
        self.artists = artists
    }
}

/// The document a track plays from. The server gives its reference to this account alone, for some hours.
public struct PlumaMusicTrackFile: Equatable {
    public let track: PlumaMusicTrack
    public let file: TelegramMediaFile

    public init(track: PlumaMusicTrack, file: TelegramMediaFile) {
        self.track = track
        self.file = file
    }
}

/// Where the account stopped listening, on any of its devices: the part of the queue around the track, and the second.
public struct PlumaMusicPlace: Equatable {
    public let queue: [PlumaMusicTrack]
    public let index: Int
    public let position: Int32
    public let date: Int32

    public init(queue: [PlumaMusicTrack], index: Int, position: Int32, date: Int32) {
        self.queue = queue
        self.index = index
        self.position = position
        self.date = date
    }

    /// The track to go on with; nil when there is none.
    public var track: PlumaMusicTrack? {
        return self.queue.isEmpty ? nil : self.queue[max(0, min(self.index, self.queue.count - 1))]
    }
}

public enum PlumaMusicFilter: Equatable {
    case all
    case tracks
    case albums
    case artists
    case playlists
}

public enum PlumaMusicChart: Equatable {
    case cis
    case world
    case pluma
}

public enum PlumaMusicPlaybackState: Equatable {
    case playing
    case paused
    case stopped
}

/// What a radio starts from. The method has one number for the three of them (radioSeed of the server's
/// plumaMusic.getRadio).
public enum PlumaMusicRadioSeed: Equatable {
    case track(Int64)
    case artist(Int64)
    case playlist(Int64)

    var number: Int64 {
        switch self {
        case let .track(id):
            return id
        case let .artist(id):
            return -id
        case let .playlist(id):
            return -(1_000_000_000_000 + id)
        }
    }
}

public enum PlumaMusicItem: Equatable {
    case track(Int64)
    case album(Int64)
    case artist(Int64)
    case playlist(id: Int64, accessHash: Int64)
}

public enum PlumaMusicError: Equatable {
    /// `MUSIC_TRACK_PREPARING`: the server is still getting the recording; the same request is to be sent again.
    case preparing
    /// `MUSIC_TRACK_UNAVAILABLE`: the source no longer has the recording.
    case trackUnavailable
    /// `MUSIC_UNAVAILABLE`, or no answer at all: the section does not work now, the rest of the app does.
    case unavailable
    /// The item is not there: a deleted playlist, a track the catalog does not have.
    case notFound
    /// `FLOOD_WAIT_X`, in seconds.
    case limitExceeded(Int32)
    /// The texts of a playlist the server does not take.
    case titleInvalid
    case aboutTooLong
    /// What a list is moved from another service by: the link, the file, or how many are on their way.
    case transferLinkInvalid
    case transferFileInvalid
    case transfersTooMany

    init(_ error: MTRpcError) {
        let text = error.errorDescription ?? ""
        switch text {
        case "MUSIC_TRACK_PREPARING":
            self = .preparing
        case "MUSIC_TRACK_UNAVAILABLE":
            self = .trackUnavailable
        case "MUSIC_TRACK_INVALID", "MUSIC_ALBUM_INVALID", "MUSIC_ARTIST_INVALID", "MUSIC_PLAYLIST_INVALID", "MUSIC_SIGN_IN_INVALID":
            self = .notFound
        case "TITLE_INVALID":
            self = .titleInvalid
        case "ABOUT_TOO_LONG":
            self = .aboutTooLong
        case "MUSIC_LINK_INVALID":
            self = .transferLinkInvalid
        case "MUSIC_FILE_INVALID":
            self = .transferFileInvalid
        case "MUSIC_TRANSFERS_TOO_MUCH":
            self = .transfersTooMany
        default:
            if text.hasPrefix("FLOOD_WAIT_") {
                self = .limitExceeded(max(1, Int32(text.dropFirst("FLOOD_WAIT_".count)) ?? 1))
            } else {
                self = .unavailable
            }
        }
    }
}

/// A list on its way from another service (task 157 of the server repository). The server moves it, so it goes on without
/// the app.
/// A sign-in to another music service: begun, then the server reads the library, then its lists are transfers.
public struct PlumaMusicSignIn: Equatable {
    /// Why the library did not come, or came in part.
    public enum Failure: String {
        case empty = "EMPTY"
        case refused = "REFUSED"
        case limited = "LIMITED"
        case partial = "PARTIAL"
        case tooMuch = "TOO_MUCH"
        case failed = "FAILED"
    }

    public let id: String
    public let isDone: Bool
    /// Of a done one; nil when everything came.
    public let failure: Failure?

    init(apiSignIn: Api.PlumaMusicSignIn) {
        switch apiSignIn {
        case let .plumaMusicSignIn(data):
            self.id = data.id
            self.isDone = (data.flags & (1 << 1)) != 0
            self.failure = data.error.map { Failure(rawValue: $0) ?? .failed }
        }
    }
}

public struct PlumaMusicTransfer: Equatable {
    public let id: Int64
    public let title: String
    /// The playlist it became; nil for the tracks with a heart.
    public let playlist: PlumaMusicPlaylist?
    /// How many tracks the service says the list has, and how many of them it gave.
    public let listed: Int32
    public let total: Int32
    public let moved: Int32
    /// How many the catalog does not have.
    public let missing: Int32
    public let isDone: Bool

    init(apiTransfer: Api.PlumaMusicTransfer) {
        switch apiTransfer {
        case let .plumaMusicTransfer(data):
            self.id = data.id
            self.title = data.title
            self.playlist = data.playlist.flatMap(PlumaMusicPlaylist.init(apiPlaylist:))
            self.listed = data.listed
            self.total = data.total
            self.moved = data.moved
            self.missing = data.missing
            self.isDone = (data.flags & (1 << 0)) != 0
        }
    }
}

/// The key of the app config that shows the section. The server's constructors reach only a build that declares
/// `pluma_music` (PlumaCapabilities.swift), so the section needs both.
public let plumaMusicAppConfigurationKey = "pluma_music"

public func plumaMusicIsOn(appConfiguration: AppConfiguration) -> Bool {
    return (appConfiguration.data?[plumaMusicAppConfigurationKey] as? Bool) ?? false
}

/// The documents of tracks this process was given, by their ids: what a reference of theirs is asked for again by. A
/// track's document is in no message, so upstream's ways of refreshing a reference do not know it.
final class PlumaMusicFiles {
    private let trackIds = Atomic<[Int64: Int64]>(value: [:])
    private let clipTrackIds = Atomic<[Int64: Int64]>(value: [:])
    private let replacedPipe = ValuePipe<Int64>()

    func register(file: TelegramMediaFile, trackId: Int64) {
        let _ = self.trackIds.modify { current in
            var current = current
            current[file.fileId.id] = trackId
            return current
        }
    }

    /// The video of a track's clip.
    func register(clip: TelegramMediaFile, trackId: Int64) {
        let _ = self.clipTrackIds.modify { current in
            var current = current
            current[clip.fileId.id] = trackId
            return current
        }
    }

    func clipTrackId(fileId: MediaId) -> Int64? {
        return self.clipTrackIds.with { $0[fileId.id] }
    }

    func trackId(fileId: MediaId) -> Int64? {
        return self.trackIds.with { $0[fileId.id] }
    }

    /// The document cannot be read to its end any more: the server dropped its file, and the track has another one, now or
    /// in a while.
    func replaced(trackId: Int64) {
        self.replacedPipe.putNext(trackId)
    }

    func replacedTracks() -> Signal<Int64, NoError> {
        return self.replacedPipe.signal()
    }
}

/// The reference of a track's document, asked for again, or nil when `media` is none of ours.
func plumaRevalidatedTrackFile(network: Network, files: PlumaMusicFiles, media: Media, resource: MediaResource) -> Signal<RevalidatedMediaResource, RevalidateMediaReferenceError>? {
    guard let file = media as? TelegramMediaFile else {
        return nil
    }
    if let trackId = files.clipTrackId(fileId: file.fileId) {
        return plumaRequestTrackClip(network: network, files: files, trackId: trackId)
        |> mapError { _ -> RevalidateMediaReferenceError in
            return .generic
        }
        |> mapToSignal { clip -> Signal<RevalidatedMediaResource, RevalidateMediaReferenceError> in
            // The server drops videos too; another copy is another document, which the viewer opens anew.
            guard let updated = findMediaResourceById(media: clip, resourceId: resource.id) else {
                return .fail(.generic)
            }
            return .single(RevalidatedMediaResource(updatedResource: updated, updatedReference: nil))
        }
    }
    guard let trackId = files.trackId(fileId: file.fileId) else {
        return nil
    }
    let isFile = file.resource.id == resource.id
    return plumaRequestTrackFile(network: network, files: files, trackId: trackId)
    |> mapError { _ -> RevalidateMediaReferenceError in
        // The server gets the recording again, or no longer can: the player asks for the track anew and says which.
        if isFile {
            files.replaced(trackId: trackId)
        }
        return .generic
    }
    |> mapToSignal { result -> Signal<RevalidatedMediaResource, RevalidateMediaReferenceError> in
        if let updated = findMediaResourceById(media: result.file, resourceId: resource.id) {
            return .single(RevalidatedMediaResource(updatedResource: updated, updatedReference: nil))
        }
        // The player gives the document the catalog's cover.
        if let cover = result.track.cover, let updated = findMediaResourceById(media: cover, resourceId: resource.id) {
            return .single(RevalidatedMediaResource(updatedResource: updated, updatedReference: nil))
        }
        if isFile {
            files.replaced(trackId: trackId)
        }
        return .fail(.generic)
    }
}

private func plumaRequestTrackClip(network: Network, files: PlumaMusicFiles, trackId: Int64) -> Signal<TelegramMediaFile, PlumaMusicError> {
    return network.request(Api.functions.plumaMusic.getTrackClip(id: trackId), automaticFloodWait: false)
    |> mapError(PlumaMusicError.init)
    |> mapToSignal { result -> Signal<TelegramMediaFile, PlumaMusicError> in
        guard let file = telegramMediaFileFromApiDocument(result, altDocuments: nil) else {
            return .fail(.unavailable)
        }
        files.register(clip: file, trackId: trackId)
        return .single(file)
    }
}

func plumaRequestTrackFile(network: Network, files: PlumaMusicFiles, trackId: Int64) -> Signal<PlumaMusicTrackFile, PlumaMusicError> {
    // One quality for now: every client asks for "high" (section 6 of the ADR, the reserve of the schema).
    return network.request(Api.functions.plumaMusic.getTrackFile(id: trackId, quality: .plumaMusicQualityHigh), automaticFloodWait: false)
    |> mapError(PlumaMusicError.init)
    |> mapToSignal { result -> Signal<PlumaMusicTrackFile, PlumaMusicError> in
        switch result {
        case let .trackFile(data):
            guard let file = telegramMediaFileFromApiDocument(data.document, altDocuments: nil) else {
                return .fail(.unavailable)
            }
            files.register(file: file, trackId: trackId)
            return .single(PlumaMusicTrackFile(track: PlumaMusicTrack(apiTrack: data.track), file: file))
        }
    }
}

public extension TelegramEngine {
    /// The Music section's requests.
    var plumaMusic: PlumaMusicRequests {
        return PlumaMusicRequests(postbox: self.account.postbox, network: self.account.network, accountPeerId: self.account.peerId, files: self.account.mediaReferenceRevalidationContext.plumaMusicFiles)
    }
}

public final class PlumaMusicRequests {
    private let postbox: Postbox
    private let network: Network
    private let accountPeerId: PeerId
    private let files: PlumaMusicFiles

    init(postbox: Postbox, network: Network, accountPeerId: PeerId, files: PlumaMusicFiles) {
        self.postbox = postbox
        self.network = network
        self.accountPeerId = accountPeerId
        self.files = files
    }

    /// Whether this build declared the capability to the server. It comes once the app has given its params.
    public var isDeclared: Signal<Bool, NoError> {
        return self.network.plumaMusicVersion
        |> mapToSignal { version -> Signal<Bool, NoError> in
            return version.flatMap { .single($0 >= 1) } ?? .never()
        }
        |> distinctUntilChanged
    }

    /// The methods of the second version of the section: hints with pictures, the place of listening, covers of playlists.
    private var hasSecondVersion: Signal<Bool, PlumaMusicError> {
        return self.network.plumaMusicVersion
        |> mapToSignal { version -> Signal<Bool, NoError> in
            return version.flatMap { .single($0 >= 2) } ?? .never()
        }
        |> take(1)
        |> castError(PlumaMusicError.self)
    }

    /// The tracks whose document was replaced while it was being read: a player reads the new one.
    public func replacedTrackFiles() -> Signal<Int64, NoError> {
        return self.files.replacedTracks()
    }

    public func home(hash: Int64) -> Signal<PlumaMusicHome?, PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getHome(hash: hash))
        |> mapError(PlumaMusicError.init)
        |> map { result -> PlumaMusicHome? in
            switch result {
            case let .home(data):
                return PlumaMusicHome(hash: data.hash, sections: data.sections.map(PlumaMusicSection.init(apiSection:)))
            case .homeNotModified:
                return nil
            }
        }
    }

    public func chart(_ chart: PlumaMusicChart, offset: String, limit: Int32, hash: Int64) -> Signal<PlumaMusicItems?, PlumaMusicError> {
        let apiChart: Api.PlumaMusicChart
        switch chart {
        case .cis:
            apiChart = .plumaMusicChartCis
        case .world:
            apiChart = .plumaMusicChartWorld
        case .pluma:
            apiChart = .plumaMusicChartPluma
        }
        return self.network.request(Api.functions.plumaMusic.getChart(chart: apiChart, offset: offset, limit: limit, hash: hash))
        |> mapError(PlumaMusicError.init)
        |> map(PlumaMusicItems.init(apiItems:))
    }

    public func search(query: String, filter: PlumaMusicFilter, offset: String, limit: Int32) -> Signal<PlumaMusicItems, PlumaMusicError> {
        return self.items(self.network.request(Api.functions.plumaMusic.search(q: query, filter: filter.apiFilter, offset: offset, limit: limit)))
    }

    public func suggestions(query: String) -> Signal<[String], PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getSuggestions(q: query))
        |> mapError(PlumaMusicError.init)
    }

    /// What a person may mean by the beginning of a word: tracks, artists and albums themselves, a few of each.
    public func hints(query: String) -> Signal<PlumaMusicItems, PlumaMusicError> {
        return self.items(self.network.request(Api.functions.plumaMusic.getHints(q: query)))
    }

    public func tracks(ids: [Int64]) -> Signal<[PlumaMusicTrack], PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getTracks(id: ids))
        |> mapError(PlumaMusicError.init)
        |> map { $0.map(PlumaMusicTrack.init(apiTrack:)) }
    }

    public func album(id: Int64) -> Signal<PlumaMusicAlbumFull, PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getAlbum(id: id))
        |> mapError(PlumaMusicError.init)
        |> map { result -> PlumaMusicAlbumFull in
            switch result {
            case let .albumFull(data):
                return PlumaMusicAlbumFull(album: PlumaMusicAlbum(apiAlbum: data.album), tracks: data.tracks.map(PlumaMusicTrack.init(apiTrack:)))
            }
        }
    }

    public func artist(id: Int64) -> Signal<PlumaMusicArtistFull, PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getArtist(id: id))
        |> mapError(PlumaMusicError.init)
        |> map { result -> PlumaMusicArtistFull in
            switch result {
            case let .artistFull(data):
                return PlumaMusicArtistFull(artist: PlumaMusicArtist(apiArtist: data.artist), topTracks: data.topTracks.map(PlumaMusicTrack.init(apiTrack:)), albums: data.albums.map(PlumaMusicAlbum.init(apiAlbum:)))
            }
        }
    }

    public func radio(seed: PlumaMusicRadioSeed, limit: Int32) -> Signal<[PlumaMusicTrack], PlumaMusicError> {
        return self.items(self.network.request(Api.functions.plumaMusic.getRadio(trackId: seed.number, limit: limit)))
        |> map { $0.tracks }
    }

    // MARK: The library

    public func library(filter: PlumaMusicFilter, offset: String, limit: Int32, hash: Int64) -> Signal<PlumaMusicItems?, PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getLibrary(filter: filter.apiFilter, offset: offset, limit: limit, hash: hash))
        |> mapError(PlumaMusicError.init)
        |> map(PlumaMusicItems.init(apiItems:))
    }

    public func libraryIds(hash: Int64) -> Signal<PlumaMusicLibraryIds?, PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getLibraryIds(hash: hash))
        |> mapError(PlumaMusicError.init)
        |> map { result -> PlumaMusicLibraryIds? in
            switch result {
            case let .libraryIds(data):
                return PlumaMusicLibraryIds(hash: data.hash, tracks: data.tracks, albums: data.albums, artists: data.artists)
            case .libraryIdsNotModified:
                return nil
            }
        }
    }

    public func setIsInLibrary(_ item: PlumaMusicItem, value: Bool) -> Signal<Never, PlumaMusicError> {
        return self.confirmation(self.network.request(Api.functions.plumaMusic.saveToLibrary(flags: value ? 0 : (1 << 0), item: item.apiItem)))
    }

    public func createPlaylist(title: String, about: String?, tracks: [Int64]) -> Signal<PlumaMusicPlaylist, PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.createPlaylist(flags: about != nil ? (1 << 0) : 0, title: title, about: about, tracks: tracks))
        |> mapError(PlumaMusicError.init)
        |> map(PlumaMusicPlaylist.init(apiPlaylist:))
    }

    /// Changes what is not nil. The server applies `remove`, `add` and `order` in this turn; `order` is the whole list.
    public func editPlaylist(_ playlist: PlumaMusicPlaylist, title: String? = nil, about: String? = nil, add: [Int64]? = nil, remove: [Int64]? = nil, order: [Int64]? = nil) -> Signal<PlumaMusicPlaylist, PlumaMusicError> {
        var flags: Int32 = 0
        if title != nil {
            flags |= 1 << 0
        }
        if about != nil {
            flags |= 1 << 1
        }
        if add != nil {
            flags |= 1 << 2
        }
        if remove != nil {
            flags |= 1 << 3
        }
        if order != nil {
            flags |= 1 << 4
        }
        return self.network.request(Api.functions.plumaMusic.editPlaylist(flags: flags, playlist: playlist.apiInput, title: title, about: about, add: add, remove: remove, order: order))
        |> mapError(PlumaMusicError.init)
        |> map(PlumaMusicPlaylist.init(apiPlaylist:))
    }

    /// Gives a playlist the person's own picture (JPEG); nil brings back the one the server draws of its tracks.
    public func setPlaylistCover(_ playlist: PlumaMusicPlaylist, picture: Data?) -> Signal<PlumaMusicPlaylist, PlumaMusicError> {
        let network = self.network
        func set(_ file: Api.InputFile?) -> Signal<PlumaMusicPlaylist, PlumaMusicError> {
            return network.request(Api.functions.plumaMusic.setPlaylistCover(flags: file != nil ? (1 << 0) : 0, playlist: playlist.apiInput, file: file))
            |> mapError(PlumaMusicError.init)
            |> map(PlumaMusicPlaylist.init(apiPlaylist:))
        }
        guard let picture else {
            return set(nil)
        }
        return multipartUpload(network: network, postbox: self.postbox, source: .data(picture), encrypt: false, tag: TelegramMediaResourceFetchTag(statsCategory: .image, userContentType: .image), hintFileSize: nil, hintFileIsLarge: false, forceNoBigParts: false)
        |> mapError { _ -> PlumaMusicError in
            return .unavailable
        }
        |> mapToSignal { result -> Signal<PlumaMusicPlaylist, PlumaMusicError> in
            switch result {
            case let .inputFile(file):
                return set(file)
            case .progress:
                return .complete()
            default:
                return .fail(.unavailable)
            }
        }
    }

    /// Moves a playlist or an album by its link; the answer has every list of the account.
    public func startTransfer(link: String) -> Signal<[PlumaMusicTransfer], PlumaMusicError> {
        return self.transfers(Api.functions.plumaMusic.startTransfer(flags: 1 << 0, link: link, file: nil))
    }

    /// Moves the lists of a file another service or an exporter gave (CSV, JSON or ZIP).
    public func startTransfer(file: Data, name: String) -> Signal<[PlumaMusicTransfer], PlumaMusicError> {
        return multipartUpload(network: self.network, postbox: self.postbox, source: .data(file), encrypt: false, tag: TelegramMediaResourceFetchTag(statsCategory: .file, userContentType: .file), hintFileSize: nil, hintFileIsLarge: false, forceNoBigParts: false)
        |> mapError { _ -> PlumaMusicError in
            return .unavailable
        }
        |> mapToSignal { result -> Signal<[PlumaMusicTransfer], PlumaMusicError> in
            switch result {
            case let .inputFile(file):
                // The upload names every file "file.jpg"; a list without a title of its own is named by its file.
                var named = file
                switch file {
                case let .inputFile(data):
                    named = .inputFile(.init(id: data.id, parts: data.parts, name: name, md5Checksum: data.md5Checksum))
                case let .inputFileBig(data):
                    named = .inputFileBig(.init(id: data.id, parts: data.parts, name: name))
                default:
                    break
                }
                return self.transfers(Api.functions.plumaMusic.startTransfer(flags: 1 << 1, link: nil, file: named))
            case .progress:
                return .complete()
            default:
                return .fail(.unavailable)
            }
        }
    }

    public func transfers() -> Signal<[PlumaMusicTransfer], PlumaMusicError> {
        return self.transfers(Api.functions.plumaMusic.getTransfers())
    }

    private func transfers(_ request: (FunctionDescription, Buffer, DeserializeFunctionResponse<[Api.PlumaMusicTransfer]>)) -> Signal<[PlumaMusicTransfer], PlumaMusicError> {
        return self.network.request(request)
        |> mapError(PlumaMusicError.init)
        |> map { list in
            return list.map(PlumaMusicTransfer.init(apiTransfer:))
        }
    }

    /// The services the server has a sign-in to, "youtube" and "spotify".
    public func signInServices() -> Signal<[String], PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getSignInServices())
        |> mapError(PlumaMusicError.init)
    }

    /// Begins a sign-in; its page opens in the browser of the system by the id.
    public func startSignIn(service: String) -> Signal<PlumaMusicSignIn, PlumaMusicError> {
        return self.signIn(Api.functions.plumaMusic.startSignIn(service: service))
    }

    /// Lets the server read the library, by the ticket the browser came back with.
    public func finishSignIn(id: String, ticket: String) -> Signal<PlumaMusicSignIn, PlumaMusicError> {
        return self.signIn(Api.functions.plumaMusic.finishSignIn(id: id, ticket: ticket))
    }

    public func signIn(id: String) -> Signal<PlumaMusicSignIn, PlumaMusicError> {
        return self.signIn(Api.functions.plumaMusic.getSignIn(id: id))
    }

    private func signIn(_ request: (FunctionDescription, Buffer, DeserializeFunctionResponse<Api.PlumaMusicSignIn>)) -> Signal<PlumaMusicSignIn, PlumaMusicError> {
        return self.network.request(request)
        |> mapError(PlumaMusicError.init)
        |> map(PlumaMusicSignIn.init(apiSignIn:))
    }

    /// The tracks of a list the catalog does not have, "Artist — Title".
    public func transferMissing(id: Int64) -> Signal<[String], PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getTransferMissing(id: id))
        |> mapError(PlumaMusicError.init)
    }

    /// Stops a list on its way, or takes a finished one off the list; what was moved stays.
    public func deleteTransfer(id: Int64) -> Signal<Never, PlumaMusicError> {
        return self.confirmation(self.network.request(Api.functions.plumaMusic.deleteTransfer(id: id)))
    }

    public func deletePlaylist(_ playlist: PlumaMusicPlaylist) -> Signal<Never, PlumaMusicError> {
        return self.confirmation(self.network.request(Api.functions.plumaMusic.deletePlaylist(playlist: playlist.apiInput)))
    }

    public func playlist(id: Int64, accessHash: Int64, offset: Int32, limit: Int32, hash: Int64) -> Signal<PlumaMusicPlaylistFull?, PlumaMusicError> {
        let (postbox, accountPeerId) = (self.postbox, self.accountPeerId)
        return self.network.request(Api.functions.plumaMusic.getPlaylist(playlist: .inputPlumaMusicPlaylist(.init(id: id, accessHash: accessHash)), offset: offset, limit: limit, hash: hash))
        |> mapError(PlumaMusicError.init)
        |> mapToSignal { result -> Signal<PlumaMusicPlaylistFull?, PlumaMusicError> in
            switch result {
            case let .playlistFull(data):
                let playlist = PlumaMusicPlaylist(apiPlaylist: data.playlist)
                return postbox.transaction { transaction -> PlumaMusicPlaylistFull? in
                    updatePeers(transaction: transaction, accountPeerId: accountPeerId, peers: AccumulatedPeers(transaction: transaction, chats: [], users: data.users))
                    return PlumaMusicPlaylistFull(playlist: playlist, count: data.count, tracks: data.tracks.map(PlumaMusicTrack.init(apiTrack:)), owner: transaction.getPeer(playlist.ownerId).flatMap(EnginePeer.init), hash: data.hash)
                }
                |> castError(PlumaMusicError.self)
            case .playlistFullNotModified:
                return .single(nil)
            }
        }
    }

    public func history(offset: String, limit: Int32) -> Signal<PlumaMusicItems, PlumaMusicError> {
        return self.items(self.network.request(Api.functions.plumaMusic.getHistory(offset: offset, limit: limit)))
    }

    public func clearHistory() -> Signal<Never, PlumaMusicError> {
        return self.confirmation(self.network.request(Api.functions.plumaMusic.clearHistory()))
    }

    // MARK: Playback

    /// The document a track plays from. The server waits some seconds for a recording it does not have yet and then
    /// answers `.preparing`; the caller asks again.
    public func trackFile(id: Int64) -> Signal<PlumaMusicTrackFile, PlumaMusicError> {
        return plumaRequestTrackFile(network: self.network, files: self.files, trackId: id)
    }

    /// The document of a track, asked for until the server has the recording (PlumaMusicWaiting).
    public func preparedTrackFile(id: Int64) -> Signal<PlumaMusicTrackFile, PlumaMusicError> {
        let (network, files) = (self.network, self.files)
        return plumaMusicPrepared {
            return plumaRequestTrackFile(network: network, files: files, trackId: id)
        }
    }

    /// The video of a track's clip, asked for until the server has the whole of it: some ten or fifteen seconds for one
    /// nobody has watched lately.
    public func preparedTrackClip(id: Int64) -> Signal<TelegramMediaFile, PlumaMusicError> {
        let (network, files) = (self.network, self.files)
        return plumaMusicPrepared {
            return plumaRequestTrackClip(network: network, files: files, trackId: id)
        }
    }

    /// The words of a track; without lines when nobody has them.
    public func lyrics(trackId: Int64) -> Signal<PlumaMusicLyrics, PlumaMusicError> {
        return self.network.request(Api.functions.plumaMusic.getLyrics(trackId: trackId))
        |> mapError(PlumaMusicError.init)
        |> map { result -> PlumaMusicLyrics in
            switch result {
            case let .lyrics(data):
                let isSynced = (data.flags & (1 << 0)) != 0
                return PlumaMusicLyrics(isSynced: isSynced, lines: data.lines.map { line -> PlumaMusicLyrics.Line in
                    switch line {
                    case let .plumaMusicLyricsLine(line):
                        return PlumaMusicLyrics.Line(time: isSynced ? line.timeMs.flatMap { Double($0) / 1000.0 } : nil, text: line.text)
                    }
                })
            }
        }
    }

    /// Tells the server what plays, for the history and for "what I listen to". A report that waits out a limit would say
    /// what is no longer so, so the limit is the caller's to handle.
    public func reportPlayback(trackId: Int64, position: Int32, state: PlumaMusicPlaybackState) -> Signal<Never, PlumaMusicError> {
        let apiState: Api.PlumaMusicPlaybackState
        switch state {
        case .playing:
            apiState = .plumaMusicPlaybackPlaying
        case .paused:
            apiState = .plumaMusicPlaybackPaused
        case .stopped:
            apiState = .plumaMusicPlaybackStopped
        }
        return self.confirmation(self.network.request(Api.functions.plumaMusic.reportPlayback(id: trackId, position: position, state: apiState), automaticFloodWait: false))
    }

    /// Where the account stopped listening on whichever of its devices was the last.
    public func place() -> Signal<PlumaMusicPlace, PlumaMusicError> {
        let network = self.network
        return self.hasSecondVersion
        |> mapToSignal { value -> Signal<PlumaMusicPlace, PlumaMusicError> in
            guard value else {
                return .fail(.unavailable)
            }
            return network.request(Api.functions.plumaMusic.getPlayer())
            |> mapError(PlumaMusicError.init)
            |> map { result -> PlumaMusicPlace in
                switch result {
                case let .player(data):
                    return PlumaMusicPlace(queue: data.queue.map(PlumaMusicTrack.init(apiTrack:)), index: Int(data.index), position: data.position, date: data.date)
                }
            }
        }
    }

    public func savePlace(queue: [Int64], index: Int32, position: Int32) -> Signal<Never, PlumaMusicError> {
        return self.confirmation(self.network.request(Api.functions.plumaMusic.savePlayer(queue: queue, index: index, position: position), automaticFloodWait: false))
    }

    // MARK: -

    /// The answer of a method without a hash, which the server has no "not modified" for.
    private func items(_ request: Signal<Api.plumaMusic.Items, MTRpcError>) -> Signal<PlumaMusicItems, PlumaMusicError> {
        return request
        |> mapError(PlumaMusicError.init)
        |> mapToSignal { result -> Signal<PlumaMusicItems, PlumaMusicError> in
            guard let items = PlumaMusicItems(apiItems: result) else {
                return .fail(.unavailable)
            }
            return .single(items)
        }
    }

    private func confirmation(_ request: Signal<Api.Bool, MTRpcError>) -> Signal<Never, PlumaMusicError> {
        return request
        |> mapError(PlumaMusicError.init)
        |> mapToSignal { result -> Signal<Never, PlumaMusicError> in
            switch result {
            case .boolTrue:
                return .complete()
            case .boolFalse:
                return .fail(.unavailable)
            }
        }
    }
}

extension PlumaMusicArtist {
    init(apiArtist: Api.PlumaMusicArtist) {
        switch apiArtist {
        case let .plumaMusicArtist(data):
            self.init(id: data.id, name: data.name, photo: data.photo.flatMap { telegramMediaImageFromApiPhoto($0) })
        }
    }
}

extension PlumaMusicSection {
    init(apiSection: Api.PlumaMusicSection) {
        switch apiSection {
        case let .plumaMusicSection(data):
            self.init(
                kind: data.kind,
                title: data.title,
                tracks: (data.tracks ?? []).map(PlumaMusicTrack.init(apiTrack:)),
                albums: (data.albums ?? []).map(PlumaMusicAlbum.init(apiAlbum:)),
                artists: (data.artists ?? []).map(PlumaMusicArtist.init(apiArtist:)),
                playlists: (data.playlists ?? []).map(PlumaMusicPlaylist.init(apiPlaylist:))
            )
        }
    }
}

extension PlumaMusicItems {
    /// nil: `plumaMusic.itemsNotModified`.
    init?(apiItems: Api.plumaMusic.Items) {
        switch apiItems {
        case let .items(data):
            self.init(
                count: data.count,
                tracks: data.tracks.map(PlumaMusicTrack.init(apiTrack:)),
                albums: data.albums.map(PlumaMusicAlbum.init(apiAlbum:)),
                artists: data.artists.map(PlumaMusicArtist.init(apiArtist:)),
                playlists: data.playlists.map(PlumaMusicPlaylist.init(apiPlaylist:)),
                nextOffset: data.nextOffset,
                hash: data.hash
            )
        case .itemsNotModified:
            return nil
        }
    }
}

extension PlumaMusicFilter {
    var apiFilter: Api.PlumaMusicFilter {
        switch self {
        case .all:
            return .plumaMusicFilterAll
        case .tracks:
            return .plumaMusicFilterTracks
        case .albums:
            return .plumaMusicFilterAlbums
        case .artists:
            return .plumaMusicFilterArtists
        case .playlists:
            return .plumaMusicFilterPlaylists
        }
    }
}

extension PlumaMusicItem {
    var apiItem: Api.InputPlumaMusicItem {
        switch self {
        case let .track(id):
            return .inputPlumaMusicTrack(.init(id: id))
        case let .album(id):
            return .inputPlumaMusicAlbum(.init(id: id))
        case let .artist(id):
            return .inputPlumaMusicArtist(.init(id: id))
        case let .playlist(id, accessHash):
            return .inputPlumaMusicItemPlaylist(.init(playlist: .inputPlumaMusicPlaylist(.init(id: id, accessHash: accessHash))))
        }
    }
}

extension PlumaMusicPlaylist {
    var apiInput: Api.InputPlumaMusicPlaylist {
        return .inputPlumaMusicPlaylist(.init(id: self.id, accessHash: self.accessHash))
    }
}

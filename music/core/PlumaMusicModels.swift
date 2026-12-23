import Foundation
import Postbox
internal import TelegramApi

// pluma: what the Music section knows of a track, an album and a playlist (ADR 0077 of the server repository,
// section 6): the constructors plumaMusicTrack, plumaMusicAlbum and plumaMusicPlaylist, as the app keeps them. They are
// stored inside messages, so every field decodes to a default when a database does not have it: a database written
// before a field was added reads, and so does a damaged record.

extension PostboxEncoder {
    func encodePlumaOptional(_ value: Int32?, forKey key: String) {
        if let value {
            self.encodeInt32(value, forKey: key)
        } else {
            self.encodeNil(forKey: key)
        }
    }

    func encodePlumaOptional(_ value: Int64?, forKey key: String) {
        if let value {
            self.encodeInt64(value, forKey: key)
        } else {
            self.encodeNil(forKey: key)
        }
    }

    func encodePlumaOptional(_ value: String?, forKey key: String) {
        if let value {
            self.encodeString(value, forKey: key)
        } else {
            self.encodeNil(forKey: key)
        }
    }

    func encodePlumaOptional(_ value: PostboxCoding?, forKey key: String) {
        if let value {
            self.encodeObject(value, forKey: key)
        } else {
            self.encodeNil(forKey: key)
        }
    }
}

public struct PlumaMusicTrack: Equatable, PostboxCoding {
    public let id: Int64
    public let title: String
    public let performer: String
    /// In seconds.
    public let duration: Int32
    public let albumId: Int64?
    public let album: String?
    public let artistId: Int64?
    public let cover: TelegramMediaImage?
    public let isExplicit: Bool
    public let hasClip: Bool
    public let hasLyrics: Bool
    /// The source no longer has the recording.
    public let isUnavailable: Bool

    public init(id: Int64, title: String, performer: String, duration: Int32, albumId: Int64?, album: String?, artistId: Int64?, cover: TelegramMediaImage?, isExplicit: Bool, hasClip: Bool, hasLyrics: Bool, isUnavailable: Bool) {
        self.id = id
        self.title = title
        self.performer = performer
        self.duration = duration
        self.albumId = albumId
        self.album = album
        self.artistId = artistId
        self.cover = cover
        self.isExplicit = isExplicit
        self.hasClip = hasClip
        self.hasLyrics = hasLyrics
        self.isUnavailable = isUnavailable
    }

    public init(decoder: PostboxDecoder) {
        self.id = decoder.decodeInt64ForKey("i", orElse: 0)
        self.title = decoder.decodeStringForKey("t", orElse: "")
        self.performer = decoder.decodeStringForKey("p", orElse: "")
        self.duration = decoder.decodeInt32ForKey("d", orElse: 0)
        self.albumId = decoder.decodeOptionalInt64ForKey("ai")
        self.album = decoder.decodeOptionalStringForKey("a")
        self.artistId = decoder.decodeOptionalInt64ForKey("pi")
        self.cover = decoder.decodeObjectForKey("c") as? TelegramMediaImage
        self.isExplicit = decoder.decodeBoolForKey("e", orElse: false)
        self.hasClip = decoder.decodeBoolForKey("hc", orElse: false)
        self.hasLyrics = decoder.decodeBoolForKey("hl", orElse: false)
        self.isUnavailable = decoder.decodeBoolForKey("u", orElse: false)
    }

    public func encode(_ encoder: PostboxEncoder) {
        encoder.encodeInt64(self.id, forKey: "i")
        encoder.encodeString(self.title, forKey: "t")
        encoder.encodeString(self.performer, forKey: "p")
        encoder.encodeInt32(self.duration, forKey: "d")
        encoder.encodePlumaOptional(self.albumId, forKey: "ai")
        encoder.encodePlumaOptional(self.album, forKey: "a")
        encoder.encodePlumaOptional(self.artistId, forKey: "pi")
        encoder.encodePlumaOptional(self.cover, forKey: "c")
        encoder.encodeBool(self.isExplicit, forKey: "e")
        encoder.encodeBool(self.hasClip, forKey: "hc")
        encoder.encodeBool(self.hasLyrics, forKey: "hl")
        encoder.encodeBool(self.isUnavailable, forKey: "u")
    }
}

public struct PlumaMusicAlbum: Equatable, PostboxCoding {
    public let id: Int64
    public let title: String
    public let performer: String
    public let artistId: Int64?
    public let year: Int32?
    public let cover: TelegramMediaImage?
    public let tracksCount: Int32
    /// In seconds.
    public let duration: Int32

    public init(id: Int64, title: String, performer: String, artistId: Int64?, year: Int32?, cover: TelegramMediaImage?, tracksCount: Int32, duration: Int32) {
        self.id = id
        self.title = title
        self.performer = performer
        self.artistId = artistId
        self.year = year
        self.cover = cover
        self.tracksCount = tracksCount
        self.duration = duration
    }

    public init(decoder: PostboxDecoder) {
        self.id = decoder.decodeInt64ForKey("i", orElse: 0)
        self.title = decoder.decodeStringForKey("t", orElse: "")
        self.performer = decoder.decodeStringForKey("p", orElse: "")
        self.artistId = decoder.decodeOptionalInt64ForKey("pi")
        self.year = decoder.decodeOptionalInt32ForKey("y")
        self.cover = decoder.decodeObjectForKey("c") as? TelegramMediaImage
        self.tracksCount = decoder.decodeInt32ForKey("n", orElse: 0)
        self.duration = decoder.decodeInt32ForKey("d", orElse: 0)
    }

    public func encode(_ encoder: PostboxEncoder) {
        encoder.encodeInt64(self.id, forKey: "i")
        encoder.encodeString(self.title, forKey: "t")
        encoder.encodeString(self.performer, forKey: "p")
        encoder.encodePlumaOptional(self.artistId, forKey: "pi")
        encoder.encodePlumaOptional(self.year, forKey: "y")
        encoder.encodePlumaOptional(self.cover, forKey: "c")
        encoder.encodeInt32(self.tracksCount, forKey: "n")
        encoder.encodeInt32(self.duration, forKey: "d")
    }
}

public struct PlumaMusicPlaylist: Equatable, PostboxCoding {
    public let id: Int64
    public let accessHash: Int64
    public let ownerId: EnginePeer.Id
    /// Whether the playlist is this account's. The server leaves it out of messages, which many people read.
    public let isCreator: Bool
    /// The cover is a picture its owner chose; without it the app draws one from the covers of the tracks.
    public let hasOwnCover: Bool
    public let title: String
    public let about: String?
    public let cover: TelegramMediaImage?
    public let tracksCount: Int32
    /// In seconds.
    public let duration: Int32
    public let date: Int32

    public init(id: Int64, accessHash: Int64, ownerId: EnginePeer.Id, isCreator: Bool, hasOwnCover: Bool = false, title: String, about: String?, cover: TelegramMediaImage?, tracksCount: Int32, duration: Int32, date: Int32) {
        self.id = id
        self.accessHash = accessHash
        self.ownerId = ownerId
        self.isCreator = isCreator
        self.hasOwnCover = hasOwnCover
        self.title = title
        self.about = about
        self.cover = cover
        self.tracksCount = tracksCount
        self.duration = duration
        self.date = date
    }

    public init(decoder: PostboxDecoder) {
        self.id = decoder.decodeInt64ForKey("i", orElse: 0)
        self.accessHash = decoder.decodeInt64ForKey("h", orElse: 0)
        self.ownerId = PeerId(decoder.decodeInt64ForKey("o", orElse: 0))
        self.isCreator = decoder.decodeBoolForKey("m", orElse: false)
        self.hasOwnCover = decoder.decodeBoolForKey("oc", orElse: false)
        self.title = decoder.decodeStringForKey("t", orElse: "")
        self.about = decoder.decodeOptionalStringForKey("a")
        self.cover = decoder.decodeObjectForKey("c") as? TelegramMediaImage
        self.tracksCount = decoder.decodeInt32ForKey("n", orElse: 0)
        self.duration = decoder.decodeInt32ForKey("d", orElse: 0)
        self.date = decoder.decodeInt32ForKey("dt", orElse: 0)
    }

    public func encode(_ encoder: PostboxEncoder) {
        encoder.encodeInt64(self.id, forKey: "i")
        encoder.encodeInt64(self.accessHash, forKey: "h")
        encoder.encodeInt64(self.ownerId.toInt64(), forKey: "o")
        encoder.encodeBool(self.isCreator, forKey: "m")
        encoder.encodeBool(self.hasOwnCover, forKey: "oc")
        encoder.encodeString(self.title, forKey: "t")
        encoder.encodePlumaOptional(self.about, forKey: "a")
        encoder.encodePlumaOptional(self.cover, forKey: "c")
        encoder.encodeInt32(self.tracksCount, forKey: "n")
        encoder.encodeInt32(self.duration, forKey: "d")
        encoder.encodeInt32(self.date, forKey: "dt")
    }
}

extension PlumaMusicTrack {
    init(apiTrack: Api.PlumaMusicTrack) {
        switch apiTrack {
        case let .plumaMusicTrack(data):
            self.init(
                id: data.id,
                title: data.title,
                performer: data.performer,
                duration: data.duration,
                albumId: data.albumId,
                album: data.album,
                artistId: data.artistId,
                cover: data.cover.flatMap { telegramMediaImageFromApiPhoto($0) },
                isExplicit: (data.flags & (1 << 0)) != 0,
                hasClip: (data.flags & (1 << 1)) != 0,
                hasLyrics: (data.flags & (1 << 2)) != 0,
                isUnavailable: (data.flags & (1 << 6)) != 0
            )
        }
    }
}

extension PlumaMusicAlbum {
    init(apiAlbum: Api.PlumaMusicAlbum) {
        switch apiAlbum {
        case let .plumaMusicAlbum(data):
            self.init(
                id: data.id,
                title: data.title,
                performer: data.performer,
                artistId: data.artistId,
                year: data.year,
                cover: data.cover.flatMap { telegramMediaImageFromApiPhoto($0) },
                tracksCount: data.tracksCount,
                duration: data.duration
            )
        }
    }
}

extension PlumaMusicPlaylist {
    init(apiPlaylist: Api.PlumaMusicPlaylist) {
        switch apiPlaylist {
        case let .plumaMusicPlaylist(data):
            self.init(
                id: data.id,
                accessHash: data.accessHash,
                ownerId: PeerId(namespace: Namespaces.Peer.CloudUser, id: PeerId.Id._internalFromInt64Value(data.ownerId)),
                isCreator: (data.flags & (1 << 0)) != 0,
                hasOwnCover: (data.flags & (1 << 3)) != 0,
                title: data.title,
                about: data.about,
                cover: data.cover.flatMap { telegramMediaImageFromApiPhoto($0) },
                tracksCount: data.tracksCount,
                duration: data.duration,
                date: data.date
            )
        }
    }
}

import Foundation
import Postbox
internal import TelegramApi

// pluma: a message with music (ADR 0077 of the server repository, section 7): messageMediaPlumaTrack,
// messageMediaPlumaAlbum and messageMediaPlumaPlaylist. The server puts a snapshot of the catalog into the message, so
// the message shows with no request; the track's file is asked for when it plays. They have no media id, as a to-do list
// has none: the snapshot is stored in its message and not shared between messages.

/// The media of the Music section. `EngineCustomMedia`: `EngineMedia` carries it as `.custom`, so no list of the media
/// Telegram has needs one more case.
public protocol PlumaMusicMedia: EngineCustomMedia {
    var cover: TelegramMediaImage? { get }
}

public final class TelegramMediaPlumaTrack: PlumaMusicMedia, Equatable {
    public let id: MediaId? = nil
    public let peerIds: [PeerId] = []

    public let track: PlumaMusicTrack
    /// Where the track starts, in seconds, when its sender chose a moment.
    public let startTimestamp: Int32?

    public init(track: PlumaMusicTrack, startTimestamp: Int32?) {
        self.track = track
        self.startTimestamp = startTimestamp
    }

    public init(decoder: PostboxDecoder) {
        self.track = PlumaMusicTrack(decoder: decoder)
        self.startTimestamp = decoder.decodeOptionalInt32ForKey("st")
    }

    public func encode(_ encoder: PostboxEncoder) {
        self.track.encode(encoder)
        encoder.encodePlumaOptional(self.startTimestamp, forKey: "st")
    }

    public var cover: TelegramMediaImage? {
        return self.track.cover
    }

    public var indexableText: String? {
        return plumaMusicIndexableText([self.track.performer, self.track.title])
    }

    public static func ==(lhs: TelegramMediaPlumaTrack, rhs: TelegramMediaPlumaTrack) -> Bool {
        return lhs.track == rhs.track && lhs.startTimestamp == rhs.startTimestamp
    }

    public func isEqual(to other: Media) -> Bool {
        guard let other = other as? TelegramMediaPlumaTrack else {
            return false
        }
        return self == other
    }

    public func isSemanticallyEqual(to other: Media) -> Bool {
        return self.isEqual(to: other)
    }
}

public final class TelegramMediaPlumaAlbum: PlumaMusicMedia, Equatable {
    public let id: MediaId? = nil
    public let peerIds: [PeerId] = []

    public let album: PlumaMusicAlbum

    public init(album: PlumaMusicAlbum) {
        self.album = album
    }

    public init(decoder: PostboxDecoder) {
        self.album = PlumaMusicAlbum(decoder: decoder)
    }

    public func encode(_ encoder: PostboxEncoder) {
        self.album.encode(encoder)
    }

    public var cover: TelegramMediaImage? {
        return self.album.cover
    }

    public var indexableText: String? {
        return plumaMusicIndexableText([self.album.performer, self.album.title])
    }

    public static func ==(lhs: TelegramMediaPlumaAlbum, rhs: TelegramMediaPlumaAlbum) -> Bool {
        return lhs.album == rhs.album
    }

    public func isEqual(to other: Media) -> Bool {
        guard let other = other as? TelegramMediaPlumaAlbum else {
            return false
        }
        return self == other
    }

    public func isSemanticallyEqual(to other: Media) -> Bool {
        return self.isEqual(to: other)
    }
}

public final class TelegramMediaPlumaPlaylist: PlumaMusicMedia, Equatable {
    public let id: MediaId? = nil
    public let peerIds: [PeerId] = []

    public let playlist: PlumaMusicPlaylist

    public init(playlist: PlumaMusicPlaylist) {
        self.playlist = playlist
    }

    public init(decoder: PostboxDecoder) {
        self.playlist = PlumaMusicPlaylist(decoder: decoder)
    }

    public func encode(_ encoder: PostboxEncoder) {
        self.playlist.encode(encoder)
    }

    public var cover: TelegramMediaImage? {
        return self.playlist.cover
    }

    public var indexableText: String? {
        return plumaMusicIndexableText([self.playlist.title])
    }

    public static func ==(lhs: TelegramMediaPlumaPlaylist, rhs: TelegramMediaPlumaPlaylist) -> Bool {
        return lhs.playlist == rhs.playlist
    }

    public func isEqual(to other: Media) -> Bool {
        guard let other = other as? TelegramMediaPlumaPlaylist else {
            return false
        }
        return self == other
    }

    public func isSemanticallyEqual(to other: Media) -> Bool {
        return self.isEqual(to: other)
    }
}

/// The text a message is found by, as the server finds it: the performer and the title.
private func plumaMusicIndexableText(_ parts: [String]) -> String? {
    let result = parts.filter { !$0.isEmpty }.joined(separator: " ")
    return result.isEmpty ? nil : result
}

func declarePlumaMusicEncodables() {
    declareEncodable(TelegramMediaPlumaTrack.self, f: { TelegramMediaPlumaTrack(decoder: $0) })
    declareEncodable(TelegramMediaPlumaAlbum.self, f: { TelegramMediaPlumaAlbum(decoder: $0) })
    declareEncodable(TelegramMediaPlumaPlaylist.self, f: { TelegramMediaPlumaPlaylist(decoder: $0) })
}

extension TelegramMediaPlumaTrack {
    convenience init(apiMedia: Api.MessageMedia.Cons_messageMediaPlumaTrack) {
        self.init(track: PlumaMusicTrack(apiTrack: apiMedia.track), startTimestamp: apiMedia.startTs)
    }
}

extension TelegramMediaPlumaAlbum {
    convenience init(apiMedia: Api.MessageMedia.Cons_messageMediaPlumaAlbum) {
        self.init(album: PlumaMusicAlbum(apiAlbum: apiMedia.album))
    }
}

extension TelegramMediaPlumaPlaylist {
    convenience init(apiMedia: Api.MessageMedia.Cons_messageMediaPlumaPlaylist) {
        self.init(playlist: PlumaMusicPlaylist(apiPlaylist: apiMedia.playlist))
    }
}

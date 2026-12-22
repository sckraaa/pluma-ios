import Foundation
import XCTest
import SwiftSignalKit
import Postbox
@testable import TelegramApi
@testable import TelegramCore

// pluma: the Music section's part of the core (tasks 142 and 143 of the server repository, ADR 0077), on upstream's own
// harness: the real AccountStateManager and Postbox, a scripted server.

/// A media of a build this one knows nothing of: stored, but its type is never declared.
private final class UndeclaredMedia: Media {
    let id: MediaId? = nil
    let peerIds: [PeerId] = []

    init() {
    }

    init(decoder: PostboxDecoder) {
    }

    func encode(_ encoder: PostboxEncoder) {
        encoder.encodeInt32(1, forKey: "x")
    }

    func isEqual(to other: Media) -> Bool {
        return other is UndeclaredMedia
    }

    func isSemanticallyEqual(to other: Media) -> Bool {
        return self.isEqual(to: other)
    }
}

enum MusicApi {
    static func photo(id: Int64) -> Api.Photo {
        return .photo(.init(flags: 0, id: id, accessHash: 7, fileReference: Buffer(data: Data([1, 2])), date: 1, sizes: [
            .photoSize(.init(type: "m", w: 320, h: 320, size: 1000))
        ], videoSizes: nil, dcId: 1))
    }

    static func track(id: Int64 = 11, title: String = "Title", full: Bool = true) -> Api.PlumaMusicTrack {
        if full {
            return .plumaMusicTrack(.init(flags: (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4) | (1 << 5) | (1 << 6), id: id, title: title, performer: "Performer", duration: 200, albumId: 21, album: "Album", artistId: 31, cover: self.photo(id: 41)))
        }
        return .plumaMusicTrack(.init(flags: 0, id: id, title: title, performer: "Performer", duration: 200, albumId: nil, album: nil, artistId: nil, cover: nil))
    }

    static func trackMedia(startTs: Int32? = 47, full: Bool = true) -> Api.MessageMedia {
        return .messageMediaPlumaTrack(.init(flags: startTs != nil ? 1 << 0 : 0, track: self.track(full: full), startTs: startTs))
    }

    static func albumMedia() -> Api.MessageMedia {
        return .messageMediaPlumaAlbum(.init(album: .plumaMusicAlbum(.init(flags: (1 << 0) | (1 << 1) | (1 << 2), id: 21, title: "Album", performer: "Performer", artistId: 31, year: 1999, cover: self.photo(id: 42), tracksCount: 9, duration: 2400))))
    }

    static func playlistMedia() -> Api.MessageMedia {
        return .messageMediaPlumaPlaylist(.init(playlist: .plumaMusicPlaylist(.init(flags: (1 << 1) | (1 << 2), id: 51, accessHash: 52, ownerId: 1001, title: "Playlist", about: "About", cover: self.photo(id: 43), tracksCount: 3, duration: 600, date: 1_700_000_000))))
    }

    static func listening(userId: Int64, track: Api.PlumaMusicTrack?, expires: Int32) -> Api.Update {
        return .updatePlumaUserListening(.init(listening: .plumaUserListening(.init(flags: track != nil ? 1 << 0 : 0, userId: userId, track: track, expires: expires))))
    }
}

private func roundTrip(_ media: Media) -> Media? {
    let encoder = PostboxEncoder()
    encoder.encodeRootObject(media)
    return PostboxDecoder(buffer: MemoryBuffer(data: encoder.makeData())).decodeRootObject() as? Media
}

/// The media as the wire gives it: serialized, its id first, and parsed back.
private func overTheWire(_ media: Api.MessageMedia) -> (id: UInt32, media: Api.MessageMedia?) {
    let buffer = Buffer()
    media.serialize(buffer, true)
    let data = buffer.makeData()
    let id = data.prefix(4).enumerated().reduce(UInt32(0)) { $0 | UInt32($1.element) << (8 * UInt32($1.offset)) }
    return (id, Api.parse(Buffer(data: data)) as? Api.MessageMedia)
}

private func storedMedia(_ media: Api.MessageMedia) -> Media? {
    return textMediaAndExpirationTimerFromApiMedia(media, StateSyncFixture.userPeerId(1)).media
}

final class PlumaMusicMediaTests: XCTestCase {
    override func setUp() {
        super.setUp()
        initializeAccountManagement()
    }

    func testMediaFromTheWire() throws {
        let track = overTheWire(MusicApi.trackMedia())
        XCTAssertEqual(track.id, 0x4febfc20)
        let trackMedia = try XCTUnwrap(track.media.flatMap(storedMedia) as? TelegramMediaPlumaTrack)
        XCTAssertEqual(trackMedia.startTimestamp, 47)
        XCTAssertEqual(trackMedia.track.id, 11)
        XCTAssertEqual(trackMedia.track.title, "Title")
        XCTAssertEqual(trackMedia.track.performer, "Performer")
        XCTAssertEqual(trackMedia.track.duration, 200)
        XCTAssertEqual(trackMedia.track.albumId, 21)
        XCTAssertEqual(trackMedia.track.album, "Album")
        XCTAssertEqual(trackMedia.track.artistId, 31)
        XCTAssertEqual(trackMedia.track.cover?.imageId.id, 41)
        XCTAssertTrue(trackMedia.track.isExplicit && trackMedia.track.hasClip && trackMedia.track.hasLyrics && trackMedia.track.isUnavailable)

        let plain = try XCTUnwrap(overTheWire(MusicApi.trackMedia(startTs: nil, full: false)).media.flatMap(storedMedia) as? TelegramMediaPlumaTrack)
        XCTAssertNil(plain.startTimestamp)
        XCTAssertNil(plain.track.albumId)
        XCTAssertNil(plain.track.album)
        XCTAssertNil(plain.track.artistId)
        XCTAssertNil(plain.track.cover)
        XCTAssertFalse(plain.track.isExplicit || plain.track.hasClip || plain.track.hasLyrics || plain.track.isUnavailable)

        let album = overTheWire(MusicApi.albumMedia())
        XCTAssertEqual(album.id, 0x91b95484)
        let albumMedia = try XCTUnwrap(album.media.flatMap(storedMedia) as? TelegramMediaPlumaAlbum)
        XCTAssertEqual(albumMedia.album.id, 21)
        XCTAssertEqual(albumMedia.album.year, 1999)
        XCTAssertEqual(albumMedia.album.tracksCount, 9)
        XCTAssertEqual(albumMedia.album.duration, 2400)
        XCTAssertEqual(albumMedia.cover?.imageId.id, 42)

        let playlist = overTheWire(MusicApi.playlistMedia())
        XCTAssertEqual(playlist.id, 0xc7ebede0)
        let playlistMedia = try XCTUnwrap(playlist.media.flatMap(storedMedia) as? TelegramMediaPlumaPlaylist)
        XCTAssertEqual(playlistMedia.playlist.id, 51)
        XCTAssertEqual(playlistMedia.playlist.accessHash, 52)
        XCTAssertEqual(playlistMedia.playlist.ownerId, StateSyncFixture.userPeerId(1001))
        XCTAssertFalse(playlistMedia.playlist.isCreator)
        XCTAssertEqual(playlistMedia.playlist.about, "About")
        XCTAssertEqual(playlistMedia.playlist.date, 1_700_000_000)
    }

    func testStoredMediaReadsBack() throws {
        for api in [MusicApi.trackMedia(), MusicApi.trackMedia(startTs: nil, full: false), MusicApi.albumMedia(), MusicApi.playlistMedia()] {
            let media = try XCTUnwrap(storedMedia(api))
            let read = try XCTUnwrap(roundTrip(media))
            XCTAssertTrue(read.isEqual(to: media), "\(media)")
            XCTAssertTrue(read is PlumaMusicMedia)
        }
    }

    // A database of a build that did not store a field yet, or a damaged record: defaults, no crash.
    func testMediaWithoutItsFieldsReads() {
        let empty = PostboxDecoder(buffer: MemoryBuffer())
        XCTAssertEqual(TelegramMediaPlumaTrack(decoder: empty).track.title, "")
        XCTAssertNil(TelegramMediaPlumaTrack(decoder: empty).startTimestamp)
        XCTAssertEqual(TelegramMediaPlumaAlbum(decoder: empty).album.id, 0)
        XCTAssertEqual(TelegramMediaPlumaPlaylist(decoder: empty).playlist.tracksCount, 0)
        let encoder = PostboxEncoder()
        encoder.encodeString("Only a title", forKey: "t")
        XCTAssertEqual(TelegramMediaPlumaTrack(decoder: PostboxDecoder(buffer: MemoryBuffer(data: encoder.makeData()))).track.title, "Only a title")
    }

    // The code that takes any media of a message: EngineMedia knows it, the search finds it by its names, its cover is
    // found by the resource.
    func testMediaInTheCommonCode() throws {
        let track = try XCTUnwrap(storedMedia(MusicApi.trackMedia()) as? TelegramMediaPlumaTrack)
        guard case let .custom(custom) = EngineMedia(track) else {
            return XCTFail("not a custom media")
        }
        XCTAssertTrue(custom === track)
        XCTAssertTrue(EngineMedia(track)._asMedia() === track)
        XCTAssertEqual(track.indexableText, "Performer Title")
        XCTAssertNil(TelegramMediaPlumaTrack(decoder: PostboxDecoder(buffer: MemoryBuffer())).indexableText)
        let resource = try XCTUnwrap(track.cover?.representations.first?.resource)
        XCTAssertEqual(findMediaResourceById(media: track, resourceId: resource.id)?.id, resource.id)
    }

    func testDeclaredVersion() {
        XCTAssertEqual(plumaDeclaredMusicVersion(appData: Data("{\"pluma_cdn\":1,\"pluma_music\":1}".utf8)), 1)
        XCTAssertEqual(plumaDeclaredMusicVersion(appData: Data("{\"pluma_cdn\":1}".utf8)), 0)
        XCTAssertEqual(plumaDeclaredMusicVersion(appData: Data("{\"pluma_music\":\"1\"}".utf8)), 0)
        XCTAssertEqual(plumaDeclaredMusicVersion(appData: Data()), 0)
    }

    func testPrivacyKey() {
        guard case .inputPrivacyKeyPlumaListening = UpdateSelectiveAccountPrivacySettingsType.plumaListening.apiKey else {
            return XCTFail("another key")
        }
    }
}

final class PlumaMusicStateTests: StateSyncTestCase {
    private func push(_ updates: [Api.Update]) {
        for update in updates {
            self.server.push(StateSyncApi.updateShort(update, date: self.baseDate + 2))
        }
        self.drainOperationQueue()
    }

    func testMessageWithATrackIsStored() throws {
        let peerId = self.seedUserChat(1001)
        self.launchIdle()
        self.server.push(StateSyncApi.updates([
            StateSyncApi.updateNewMessage(StateSyncApi.privateMessage(id: 5, peerUserId: 1001, date: self.baseDate + 2, text: "caption", media: MusicApi.trackMedia()), pts: 101)
        ], date: self.baseDate + 2, seq: 0))
        self.fixture.eventually {
            return self.fixture.transaction { $0.getMessage(self.messageId(peerId, 5)) != nil } == true
        }
        let media = self.fixture.transaction { $0.getMessage(self.messageId(peerId, 5))?.media } ?? nil
        let track = try XCTUnwrap(media?.first as? TelegramMediaPlumaTrack)
        XCTAssertEqual(track.track.title, "Title")
        XCTAssertEqual(track.startTimestamp, 47)
    }

    func testAMediaThisBuildDoesNotKnowIsLeftOut() {
        let peerId = self.seedUserChat(1001)
        self.fixture.storeMessage(peerId: peerId, id: 5, timestamp: self.baseDate, authorId: nil, text: "caption", media: [UndeclaredMedia()])
        let message = self.fixture.transaction { $0.getMessage(self.messageId(peerId, 5)) } ?? nil
        XCTAssertEqual(message?.text, "caption")
        XCTAssertEqual(message?.media.count, 0)
    }

    func testListeningFollowsTheUpdates() {
        let peerId = self.seedUserChat(1001)
        let otherPeerId = self.seedUserChat(1002)
        self.launchIdle()
        let now = self.network.getApproximateRemoteTimestamp()
        let listening = self.fixture.observe(self.stateManager.plumaListening(peerId: peerId))
        let other = self.fixture.observe(self.stateManager.plumaListening(peerId: otherPeerId))
        listening.wait { $0.count == 1 }
        XCTAssertNil(listening.values[0])

        self.push([MusicApi.listening(userId: 1001, track: MusicApi.track(id: 11), expires: now + 100)])
        listening.wait { $0.last??.track.id == 11 }
        self.push([MusicApi.listening(userId: 1001, track: MusicApi.track(id: 12), expires: now + 100)])
        listening.wait { $0.last??.track.id == 12 }
        // A subscriber that comes later starts with the state there is.
        XCTAssertEqual((self.fixture.wait(self.stateManager.plumaListening(peerId: peerId)) ?? nil)?.track.id, 12)
        // The server's empty state: stopped, hidden, blocked.
        self.push([MusicApi.listening(userId: 1001, track: nil, expires: 0)])
        listening.wait { $0.count == 4 && $0.last! == nil }
        // Already over by its own time.
        self.push([MusicApi.listening(userId: 1001, track: MusicApi.track(id: 13), expires: now - 1)])
        self.drainOperationQueue()
        XCTAssertEqual(listening.values.count, 4)
        XCTAssertEqual(other.values.count, 1)
    }

    func testListeningExpires() {
        let peerId = self.seedUserChat(1001)
        self.launchIdle()
        let listening = self.fixture.observe(self.stateManager.plumaListening(peerId: peerId))
        let now = self.network.getApproximateRemoteTimestamp()
        self.push([MusicApi.listening(userId: 1001, track: MusicApi.track(), expires: now + 2)])
        listening.wait { $0.last??.track.id == 11 }
        listening.wait(timeout: 6.0) { $0.count == 3 && $0.last! == nil }
    }

    func testMusicUpdates() {
        self.launchIdle()
        let updates = self.fixture.observe(self.stateManager.plumaMusicUpdates())
        self.drainOperationQueue()
        self.push([.updatePlumaMusicLibrary, .updatePlumaMusicTrack(.init(trackId: 11))])
        updates.wait { $0.flatMap({ $0 }) == [.library, .track(id: 11)] }
    }
}

final class PlumaUnsupportedMessagesTests: StateSyncTestCase {
    private var disposable: Disposable?

    override func tearDown() {
        self.disposable?.dispose()
        self.disposable = nil
        super.tearDown()
    }

    private func start() {
        self.disposable?.dispose()
        self.disposable = managedPlumaUnsupportedMessages(postbox: self.fixture.postbox, network: self.network, accountPeerId: StateSyncFixture.accountPeerId).start()
    }

    private var storedState: PlumaUnsupportedMessagesState? {
        return self.fixture.transaction { $0.getPreferencesEntry(key: plumaUnsupportedMessagesPreferencesKey)?.get(PlumaUnsupportedMessagesState.self) } ?? nil
    }

    private func media(_ peerId: PeerId, _ id: Int32) -> Media? {
        return self.media(self.messageId(peerId, id))
    }

    private func media(_ id: MessageId) -> Media? {
        return self.fixture.transaction { $0.getMessage(id)?.media.first } ?? nil
    }

    private func messages(_ messages: [Api.Message]) -> ScriptedAnswer {
        return .result(Api.messages.Messages.messages(.init(messages: messages, topics: [], chats: [], users: [StateSyncApi.user(id: 1001)])))
    }

    private func count(_ name: String) -> Int {
        return self.server.requests.filter { $0.name == name }.count
    }

    func testStoredMessagesAreReadAgainOnce() {
        let peerId = self.seedUserChat(1001)
        let channelId = self.seedChannel(2001, pts: 10, storedMessageId: nil)
        self.fixture.storeMessage(peerId: peerId, id: 4, timestamp: self.baseDate, authorId: peerId, text: "text")
        self.fixture.storeMessage(peerId: peerId, id: 5, timestamp: self.baseDate + 1, authorId: peerId, text: "", media: [TelegramMediaUnsupported()])
        self.fixture.storeMessage(peerId: peerId, id: 6, timestamp: self.baseDate + 2, authorId: peerId, text: "", media: [TelegramMediaUnsupported()])
        self.fixture.storeMessage(peerId: channelId, id: 7, timestamp: self.baseDate + 3, authorId: channelId, text: "", media: [TelegramMediaUnsupported()])
        self.server.on(Name.messagesGetMessages, { request in
            // Both messages of the chat in one request, the plain one not in it.
            XCTAssertEqual(request.payload, Api.functions.messages.getMessages(id: [.inputMessageID(.init(id: 5)), .inputMessageID(.init(id: 6))]).1.makeData())
            return self.messages([
                StateSyncApi.privateMessage(id: 5, peerUserId: 1001, date: self.baseDate + 1, text: "", media: MusicApi.trackMedia()),
                // Still unsupported: another media this build does not know.
                StateSyncApi.privateMessage(id: 6, peerUserId: 1001, date: self.baseDate + 2, text: "", media: .messageMediaUnsupported)
            ])
        })
        self.server.on(Name.channelsGetMessages, self.messages([
            StateSyncApi.channelPost(id: 7, channelId: 2001, date: self.baseDate + 3)
        ]))

        // Nothing before the app's params are known.
        self.start()
        self.fixture.transaction { _ in }
        XCTAssertEqual(self.server.requests.count, 0)

        self.network.plumaMusicVersionPromise.set(1)
        self.fixture.eventually { self.storedState == PlumaUnsupportedMessagesState(version: 1) }
        XCTAssertTrue(self.media(peerId, 5) is TelegramMediaPlumaTrack)
        XCTAssertTrue(self.media(peerId, 6) is TelegramMediaUnsupported)
        XCTAssertNil(self.media(channelId, 7))
        XCTAssertEqual(self.count(Name.messagesGetMessages), 1)
        XCTAssertEqual(self.count(Name.channelsGetMessages), 1)

        // The next launch of the same version asks for nothing.
        self.start()
        Thread.sleep(forTimeInterval: 0.3)
        XCTAssertEqual(self.server.requests.count, 2)
    }

    func testARefusalIsAnAnswerAndAFailureIsNot() {
        let peerId = self.seedUserChat(1001)
        let channelId = self.seedChannel(2001, pts: 10, storedMessageId: nil)
        self.fixture.storeMessage(peerId: channelId, id: 7, timestamp: self.baseDate, authorId: channelId, text: "", media: [TelegramMediaUnsupported()])
        self.fixture.storeMessage(peerId: peerId, id: 5, timestamp: self.baseDate + 1, authorId: peerId, text: "", media: [TelegramMediaUnsupported()])
        self.server.on(Name.channelsGetMessages, .error(code: 400, text: "CHANNEL_PRIVATE"))
        self.server.on(Name.messagesGetMessages, .error(code: 500, text: "INTERNAL"))
        self.network.plumaMusicVersionPromise.set(1)
        self.start()
        XCTAssertTrue(self.server.waitForRequest(Name.messagesGetMessages))
        Thread.sleep(forTimeInterval: 0.3)
        // The page is not done: a later launch asks again and ends the pass.
        XCTAssertEqual(self.storedState, PlumaUnsupportedMessagesState(version: 0, pendingVersion: 1, position: nil))
        XCTAssertTrue(self.media(peerId, 5) is TelegramMediaUnsupported)

        self.server.on(Name.channelsGetMessages, .error(code: 400, text: "CHANNEL_PRIVATE"))
        self.server.on(Name.messagesGetMessages, self.messages([
            StateSyncApi.privateMessage(id: 5, peerUserId: 1001, date: self.baseDate + 1, text: "", media: MusicApi.albumMedia())
        ]))
        self.start()
        self.fixture.eventually { self.storedState == PlumaUnsupportedMessagesState(version: 1) }
        XCTAssertTrue(self.media(peerId, 5) is TelegramMediaPlumaAlbum)
    }

    // The message changed while its answer was on the way: what came with the update is newer.
    func testAMessageEditedMeanwhileStays() {
        let peerId = self.seedUserChat(1001)
        self.fixture.storeMessage(peerId: peerId, id: 5, timestamp: self.baseDate, authorId: peerId, text: "", media: [TelegramMediaUnsupported()])
        self.server.on(Name.messagesGetMessages, .hold)
        self.network.plumaMusicVersionPromise.set(1)
        self.start()
        XCTAssertTrue(self.server.waitForRequest(Name.messagesGetMessages))
        self.fixture.transaction { transaction -> Void in
            let edited = StoreMessage(apiMessage: StateSyncApi.privateMessage(id: 5, peerUserId: 1001, date: self.baseDate, text: "edited", media: MusicApi.albumMedia()), accountPeerId: StateSyncFixture.accountPeerId, peerIsForum: false)
            transaction.updateMessage(self.messageId(peerId, 5), update: { _ in
                return edited.flatMap { .update($0) } ?? .skip
            })
        }
        XCTAssertTrue(self.server.release(Name.messagesGetMessages, with: self.messages([
            StateSyncApi.privateMessage(id: 5, peerUserId: 1001, date: self.baseDate, text: "", media: MusicApi.trackMedia())
        ])))
        self.fixture.eventually { self.storedState == PlumaUnsupportedMessagesState(version: 1) }
        XCTAssertTrue(self.media(peerId, 5) is TelegramMediaPlumaAlbum)
    }

    // The answer does not say that its message is scheduled, and a message of the history has the same number.
    func testAScheduledMessageIsReadInItsNamespace() throws {
        let peerId = self.seedUserChat(1001)
        let scheduledId = MessageId(peerId: peerId, namespace: Namespaces.Message.ScheduledCloud, id: 5)
        let getScheduledMessages = "messages.getScheduledMessages"
        self.fixture.storeMessage(peerId: peerId, id: 5, timestamp: self.baseDate, authorId: peerId, text: "", media: [TelegramMediaUnsupported()])
        let scheduled = try XCTUnwrap(StoreMessage(apiMessage: StateSyncApi.privateMessage(id: 5, peerUserId: 1001, date: self.baseDate + 1000, text: "", outgoing: true, media: .messageMediaUnsupported), accountPeerId: StateSyncFixture.accountPeerId, peerIsForum: false, namespace: Namespaces.Message.ScheduledCloud))
        self.fixture.transaction { transaction -> Void in
            let _ = transaction.addMessages([scheduled], location: .Random)
        }
        XCTAssertTrue(self.media(scheduledId) is TelegramMediaUnsupported)
        self.server.on(Name.messagesGetMessages, self.messages([
            StateSyncApi.privateMessage(id: 5, peerUserId: 1001, date: self.baseDate, text: "", media: .messageMediaUnsupported)
        ]))
        self.server.on(getScheduledMessages, self.messages([
            StateSyncApi.privateMessage(id: 5, peerUserId: 1001, date: self.baseDate + 1000, text: "", outgoing: true, media: MusicApi.trackMedia())
        ]))
        self.network.plumaMusicVersionPromise.set(1)
        self.start()
        self.fixture.eventually { self.storedState == PlumaUnsupportedMessagesState(version: 1) }
        XCTAssertEqual(self.count(getScheduledMessages), 1)
        XCTAssertTrue(self.media(scheduledId) is TelegramMediaPlumaTrack)
        XCTAssertTrue(self.media(peerId, 5) is TelegramMediaUnsupported)
    }

    func testPagesGoOnWhereTheyStopped() {
        let peerId = self.seedUserChat(1001)
        for id in 1 ... 5 as ClosedRange<Int32> {
            self.fixture.storeMessage(peerId: peerId, id: id, timestamp: self.baseDate + id, authorId: peerId, text: "", media: id == 3 ? [] : [TelegramMediaUnsupported()])
        }
        let hash = postboxEncodableTypeHash(TelegramMediaUnsupported.self)
        var found: [Int32] = []
        var end: MessageIndex?
        var pages = 0
        repeat {
            let after = end
            let page = self.fixture.transaction { $0.plumaMessagesWithEmbeddedMedia(typeHash: hash, after: after, limit: 2) }
            found += page?.messages.map { $0.messageId.id } ?? []
            end = page?.end
            // The place survives its storing.
            XCTAssertEqual(end.map { PlumaUnsupportedMessagesState.Position($0).index }, end)
            pages += 1
        } while end != nil && pages < 10
        XCTAssertEqual(found, [1, 2, 4, 5])
        XCTAssertEqual(pages, 4)
    }

    func testStateOfThePass() {
        let done = PlumaUnsupportedMessagesState(version: 1)
        XCTAssertNil(done.declaring(1).pendingVersion)
        XCTAssertEqual(PlumaUnsupportedMessagesState().declaring(1).pendingVersion, 1)
        XCTAssertEqual(done.declaring(2), PlumaUnsupportedMessagesState(version: 1, pendingVersion: 2, position: nil))
        let position = PlumaUnsupportedMessagesState.Position(MessageIndex(id: self.messageId(StateSyncFixture.userPeerId(1), 5), timestamp: 9))
        let running = PlumaUnsupportedMessagesState(version: 0, pendingVersion: 1, position: position)
        XCTAssertEqual(running.declaring(1), running)
        // A newer version than the one in progress starts from the beginning.
        XCTAssertEqual(running.declaring(2), PlumaUnsupportedMessagesState(version: 0, pendingVersion: 2, position: nil))
        // A build without the capability in between: what it stored is read again later.
        XCTAssertEqual(done.declaring(0), PlumaUnsupportedMessagesState())
        XCTAssertEqual(done.declaring(0).declaring(1).pendingVersion, 1)
    }

    func testRequests() {
        func message(_ peerId: PeerId, _ namespace: MessageId.Namespace, _ id: Int32, thread: Int64? = nil) -> MessageAndThreadId {
            return MessageAndThreadId(messageId: MessageId(peerId: peerId, namespace: namespace, id: id), threadId: thread)
        }
        let user = StateSyncFixture.userPeerId(1)
        let channel = StateSyncFixture.channelPeerId(2)
        let secret = PeerId(namespace: Namespaces.Peer.SecretChat, id: PeerId.Id._internalFromInt64Value(3))
        let requests = plumaUnsupportedMessagesRequests([
            message(user, Namespaces.Message.Cloud, 1),
            message(user, Namespaces.Message.Local, 2),
            message(secret, Namespaces.Message.SecretIncoming, 3),
            message(user, Namespaces.Message.Cloud, 4),
            message(user, Namespaces.Message.Cloud, 5),
            message(user, Namespaces.Message.ScheduledCloud, 6),
            message(user, Namespaces.Message.QuickReplyCloud, 7, thread: 70),
            message(user, Namespaces.Message.QuickReplyCloud, 8, thread: 80),
            message(user, Namespaces.Message.QuickReplyCloud, 9),
            message(channel, Namespaces.Message.Cloud, 10, thread: 1),
        ], limit: 2)
        XCTAssertEqual(requests, [
            PlumaUnsupportedMessagesRequest(peerId: user, namespace: Namespaces.Message.Cloud, threadId: nil, ids: [1, 4]),
            PlumaUnsupportedMessagesRequest(peerId: user, namespace: Namespaces.Message.Cloud, threadId: nil, ids: [5]),
            PlumaUnsupportedMessagesRequest(peerId: user, namespace: Namespaces.Message.ScheduledCloud, threadId: nil, ids: [6]),
            PlumaUnsupportedMessagesRequest(peerId: user, namespace: Namespaces.Message.QuickReplyCloud, threadId: 70, ids: [7]),
            PlumaUnsupportedMessagesRequest(peerId: user, namespace: Namespaces.Message.QuickReplyCloud, threadId: 80, ids: [8]),
            PlumaUnsupportedMessagesRequest(peerId: channel, namespace: Namespaces.Message.Cloud, threadId: nil, ids: [10])
        ])
        // What an answer may store: the messages asked for, and no other.
        XCTAssertTrue(requests[2].contains(MessageId(peerId: user, namespace: Namespaces.Message.ScheduledCloud, id: 6)))
        XCTAssertFalse(requests[2].contains(MessageId(peerId: user, namespace: Namespaces.Message.Cloud, id: 6)))
        XCTAssertFalse(requests[2].contains(MessageId(peerId: user, namespace: Namespaces.Message.ScheduledCloud, id: 7)))
        XCTAssertFalse(requests[2].contains(MessageId(peerId: channel, namespace: Namespaces.Message.ScheduledCloud, id: 6)))
    }
}

final class PlumaMusicRequestsTests: StateSyncTestCase {
    private static let getTrackFile = "plumaMusic.getTrackFile"

    private let revalidationContext = MediaReferenceRevalidationContext()

    private var requests: PlumaMusicRequests {
        return PlumaMusicRequests(postbox: self.fixture.postbox, network: self.network, accountPeerId: StateSyncFixture.accountPeerId, files: self.revalidationContext.plumaMusicFiles)
    }

    private func answer<T, E>(_ signal: Signal<T, E>) -> Result<T?, FailureOf<E>> {
        var result: Result<T?, FailureOf<E>>?
        var last: T?
        let expectation = self.expectation(description: "answer")
        let disposable = (signal |> deliverOnMainQueue).start(next: { last = $0 }, error: { error in
            result = .failure(FailureOf(value: error))
            expectation.fulfill()
        }, completed: {
            result = .success(last)
            expectation.fulfill()
        })
        self.wait(for: [expectation], timeout: 10.0)
        disposable.dispose()
        return result ?? .success(nil)
    }

    private struct FailureOf<E>: Error {
        let value: E
    }

    private static func trackFile(documentId: Int64, reference: UInt8) -> ScriptedAnswer {
        let document: Api.Document = .document(.init(flags: 0, id: documentId, accessHash: 9, fileReference: Buffer(data: Data([reference])), date: 1, mimeType: "audio/mp4", size: 5000, thumbs: nil, videoThumbs: nil, dcId: 1, attributes: [
            .documentAttributeAudio(.init(flags: 0, duration: 200, title: nil, performer: nil, waveform: nil))
        ]))
        return .result(Api.plumaMusic.TrackFile.trackFile(.init(flags: 0, track: MusicApi.track(), document: document, quality: .plumaMusicQualityHigh)))
    }

    private func file(documentId: Int64) throws -> TelegramMediaFile {
        self.server.on(PlumaMusicRequestsTests.getTrackFile, PlumaMusicRequestsTests.trackFile(documentId: documentId, reference: 1))
        return try XCTUnwrap(self.answer(self.requests.trackFile(id: 11)).get()).file
    }

    func testErrorsOfATrackFile() throws {
        let cases: [(String, PlumaMusicError)] = [
            ("MUSIC_TRACK_PREPARING", .preparing), ("MUSIC_TRACK_UNAVAILABLE", .trackUnavailable), ("MUSIC_UNAVAILABLE", .unavailable),
            ("MUSIC_TRACK_INVALID", .notFound), ("ERR_ENTERPRISE_IS_BLOCKED", .unavailable), ("FLOOD_WAIT_7", .limitExceeded(7))
        ]
        for (text, error) in cases {
            self.server.on(PlumaMusicRequestsTests.getTrackFile, .error(code: text.hasPrefix("FLOOD") ? 420 : 400, text: text))
            guard case let .failure(failure) = self.answer(self.requests.trackFile(id: 11)) else {
                XCTFail("\(text) is no error")
                continue
            }
            XCTAssertEqual(failure.value, error, text)
        }
    }

    // The reference of a track's document expires: the track is asked for again, not a message.
    func testAReferenceIsAskedForAgainByTheTrack() throws {
        let file = try self.file(documentId: 71)
        XCTAssertEqual((file.resource as? CloudDocumentMediaResource)?.fileReference, Data([1]))
        self.server.on(PlumaMusicRequestsTests.getTrackFile, PlumaMusicRequestsTests.trackFile(documentId: 71, reference: 2))
        let updated = try XCTUnwrap(self.answer(self.revalidate(file, resource: file.resource)).get())
        XCTAssertEqual((updated.updatedResource as? CloudDocumentMediaResource)?.fileReference, Data([2]))
    }

    // The server dropped the file and got the recording again: another document, which the player has to begin anew.
    func testAReplacedDocumentIsSaid() throws {
        let file = try self.file(documentId: 71)
        let replaced = SignalRecorder<Int64>()
        let disposable = self.requests.replacedTrackFiles().start(next: { replaced.record($0) })
        defer {
            disposable.dispose()
        }
        self.server.on(PlumaMusicRequestsTests.getTrackFile, PlumaMusicRequestsTests.trackFile(documentId: 72, reference: 1))
        guard case .failure = self.answer(self.revalidate(file, resource: file.resource)) else {
            return XCTFail("the old document goes on")
        }
        replaced.wait { $0 == [11] }
        self.server.on(PlumaMusicRequestsTests.getTrackFile, .error(code: 400, text: "MUSIC_TRACK_PREPARING"))
        guard case .failure = self.answer(self.revalidate(file, resource: file.resource)) else {
            return XCTFail("the old document goes on")
        }
        replaced.wait { $0 == [11, 11] }
    }

    // The player shows the document with the catalog's cover, whose reference comes with the track.
    func testTheCoverOfTheDocument() throws {
        let document = try self.file(documentId: 71)
        let cover = try XCTUnwrap(PlumaMusicTrack(apiTrack: MusicApi.track()).cover)
        let file = document.withUpdatedPreviewRepresentations(cover.representations)
        let resource = try XCTUnwrap(cover.representations.first?.resource)
        self.server.on(PlumaMusicRequestsTests.getTrackFile, PlumaMusicRequestsTests.trackFile(documentId: 71, reference: 1))
        XCTAssertEqual(try XCTUnwrap(self.answer(self.revalidate(file, resource: resource)).get()).updatedResource.id, resource.id)
    }

    private func revalidate(_ file: TelegramMediaFile, resource: TelegramMediaResource) -> Signal<RevalidatedMediaResource, RevalidateMediaReferenceError> {
        return revalidateMediaResourceReference(accountPeerId: StateSyncFixture.accountPeerId, postbox: self.fixture.postbox, network: self.network, revalidationContext: self.revalidationContext, info: TelegramCloudMediaResourceFetchInfo(reference: FileMediaReference.standalone(media: file).resourceReference(resource), preferBackgroundReferenceRevalidation: false, continueInBackground: false), resource: resource)
    }

    func testPagesAndNotModified() throws {
        self.server.on("plumaMusic.getLibrary", .result(Api.plumaMusic.Items.items(.init(flags: 1, count: 3, tracks: [MusicApi.track()], albums: [], artists: [.plumaMusicArtist(.init(flags: 0, id: 31, name: "Artist", photo: nil))], playlists: [], nextOffset: "17", hash: 5))))
        let page = try XCTUnwrap(self.answer(self.requests.library(filter: .all, offset: "", limit: 100, hash: 0)).get() ?? nil)
        XCTAssertEqual(page.count, 3)
        XCTAssertEqual(page.tracks.map(\.id), [11])
        XCTAssertEqual(page.artists.map(\.name), ["Artist"])
        XCTAssertEqual(page.nextOffset, "17")
        self.server.on("plumaMusic.getLibrary", .result(Api.plumaMusic.Items.itemsNotModified))
        XCTAssertNil(try self.answer(self.requests.library(filter: .all, offset: "", limit: 100, hash: 5)).get() ?? nil)
        // A method without a hash has no such answer.
        self.server.on("plumaMusic.search", .result(Api.plumaMusic.Items.itemsNotModified))
        guard case .failure = self.answer(self.requests.search(query: "q", filter: .tracks, offset: "", limit: 20)) else {
            return XCTFail("an empty search")
        }
    }

    func testAPlaylistComesWithItsOwner() throws {
        guard case let .messageMediaPlumaPlaylist(media) = MusicApi.playlistMedia() else {
            return XCTFail("no playlist")
        }
        self.server.on("plumaMusic.getPlaylist", .result(Api.plumaMusic.PlaylistFull.playlistFull(.init(playlist: media.playlist, count: 1, tracks: [MusicApi.track()], users: [StateSyncApi.user(id: 1001)], hash: 6))))
        let full = try XCTUnwrap(self.answer(self.requests.playlist(id: 51, accessHash: 52, offset: 0, limit: 100, hash: 0)).get() ?? nil)
        XCTAssertEqual(full.owner?.id, StateSyncFixture.userPeerId(1001))
        XCTAssertEqual(full.tracks.count, 1)
    }

    func testARefusalOfTheLibraryIsAnError() {
        self.server.on("plumaMusic.saveToLibrary", .result(Api.Bool.boolTrue))
        guard case .success = self.answer(self.requests.setIsInLibrary(.track(11), value: true)) else {
            return XCTFail("not saved")
        }
        self.server.on("plumaMusic.saveToLibrary", .result(Api.Bool.boolFalse))
        guard case .failure = self.answer(self.requests.setIsInLibrary(.track(11), value: false)) else {
            return XCTFail("a refusal taken for a success")
        }
    }

    func testRadioSeeds() {
        XCTAssertEqual(PlumaMusicRadioSeed.track(5).number, 5)
        XCTAssertEqual(PlumaMusicRadioSeed.artist(5).number, -5)
        XCTAssertEqual(PlumaMusicRadioSeed.playlist(5).number, -1_000_000_000_005)
    }

    func testLyrics() throws {
        self.server.on("plumaMusic.getLyrics", .result(Api.plumaMusic.Lyrics.lyrics(.init(flags: 1, lines: [
            .plumaMusicLyricsLine(.init(flags: 1, timeMs: 1500, text: "One")),
            .plumaMusicLyricsLine(.init(flags: 1, timeMs: 4000, text: "Two"))
        ]))))
        let lyrics = try XCTUnwrap(self.answer(self.requests.lyrics(trackId: 11)).get())
        XCTAssertEqual(lyrics, PlumaMusicLyrics(isSynced: true, lines: [.init(time: 1.5, text: "One"), .init(time: 4.0, text: "Two")]))
        XCTAssertNil(lyrics.line(at: 1.4))
        XCTAssertEqual(lyrics.line(at: 1.5), 0)
        XCTAssertEqual(lyrics.line(at: 3.9), 0)
        XCTAssertEqual(lyrics.line(at: 100.0), 1)
        // A text without times is sung nowhere, whatever stands in its lines.
        self.server.on("plumaMusic.getLyrics", .result(Api.plumaMusic.Lyrics.lyrics(.init(flags: 0, lines: [.plumaMusicLyricsLine(.init(flags: 1, timeMs: 1500, text: "One"))]))))
        let plain = try XCTUnwrap(self.answer(self.requests.lyrics(trackId: 11)).get())
        XCTAssertFalse(plain.isSynced)
        XCTAssertNil(plain.line(at: 10.0))
    }

    // A clip is the track's too, by another method: its reference is asked for again there.
    func testAClipIsAskedForAgainByTheTrack() throws {
        func document(id: Int64, reference: UInt8) -> ScriptedAnswer {
            return .result(Api.Document.document(.init(flags: 0, id: id, accessHash: 9, fileReference: Buffer(data: Data([reference])), date: 1, mimeType: "video/mp4", size: 5000, thumbs: nil, videoThumbs: nil, dcId: 1, attributes: [])))
        }
        self.server.on("plumaMusic.getTrackClip", document(id: 81, reference: 1))
        let clip = try XCTUnwrap(self.answer(self.requests.preparedTrackClip(id: 11)).get())
        self.server.on("plumaMusic.getTrackClip", document(id: 81, reference: 2))
        let updated = try XCTUnwrap(self.answer(self.revalidate(clip, resource: clip.resource)).get())
        XCTAssertEqual((updated.updatedResource as? CloudDocumentMediaResource)?.fileReference, Data([2]))
        self.server.on("plumaMusic.getTrackClip", document(id: 82, reference: 1))
        guard case .failure = self.answer(self.revalidate(clip, resource: clip.resource)) else {
            return XCTFail("another video goes on in the place of this one")
        }
    }
}

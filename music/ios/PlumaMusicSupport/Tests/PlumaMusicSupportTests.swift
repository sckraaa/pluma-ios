import XCTest
import TelegramCore
import TelegramUIPreferences
@testable import PlumaMusicSupport

private func track(_ id: Int64) -> PlumaMusicTrack {
    return PlumaMusicTrack(id: id, title: "Track \(id)", performer: "Performer", duration: 200, albumId: nil, album: nil, artistId: nil, cover: nil, isExplicit: false, hasClip: false, hasLyrics: false, isUnavailable: false)
}

private func album(_ id: Int64) -> PlumaMusicAlbum {
    return PlumaMusicAlbum(id: id, title: "Album \(id)", performer: "Performer", artistId: nil, year: nil, cover: nil, tracksCount: 1, duration: 200)
}

private func section(_ kind: String, tracks: [Int64] = [], albums: [Int64] = [], artists: [Int64] = []) -> PlumaMusicSection {
    return PlumaMusicSection(kind: kind, title: nil, tracks: tracks.map(track), albums: albums.map(album), artists: artists.map { PlumaMusicArtist(id: $0, name: "Artist \($0)", photo: nil) }, playlists: [])
}

final class PlumaMusicQueueTests: XCTestCase {
    private func queue(_ ids: [Int64], at id: Int64) throws -> PlumaMusicQueue {
        return try XCTUnwrap(PlumaMusicQueue(tracks: ids.map(track), startingAt: id))
    }

    /// The tracks from the current one on, as they play.
    private func rest(_ queue: PlumaMusicQueue) -> [Int64] {
        var queue = queue
        var result = [queue.current.track.id]
        while result.count <= queue.entries.count, queue.advance() {
            result.append(queue.current.track.id)
        }
        return result
    }

    func testGoesDownTheListAndEnds() throws {
        var queue = try self.queue([1, 2, 3], at: 2)
        XCTAssertEqual(queue.next?.track.id, 3)
        XCTAssertEqual(queue.previous?.track.id, 1)
        XCTAssertTrue(queue.advance())
        XCTAssertNil(queue.next)
        XCTAssertFalse(queue.advance())
        XCTAssertEqual(queue.current.track.id, 3)
        XCTAssertTrue(queue.goBack())
        XCTAssertTrue(queue.goBack())
        XCTAssertFalse(queue.goBack())
        XCTAssertEqual(queue.current.track.id, 1)
    }

    func testNoTrackToBeginWith() {
        XCTAssertNil(PlumaMusicQueue(tracks: [], startingAt: 1))
        XCTAssertNil(PlumaMusicQueue(tracks: [track(1)], startingAt: 2))
    }

    func testATrackIsThereOnce() throws {
        let queue = try self.queue([1, 2, 1, 3], at: 1)
        XCTAssertEqual(queue.entries.map(\.track.id), [1, 2, 3])
    }

    func testTheWholeOfItAsItPlays() throws {
        var queue = try self.queue([1, 2, 3], at: 2)
        XCTAssertEqual(queue.playOrder.entries.map(\.track.id), [1, 2, 3])
        XCTAssertEqual(queue.playOrder.index, 1)
        queue.setOrder(.reversed)
        XCTAssertEqual(queue.playOrder.entries[queue.playOrder.index].track.id, 2)
        XCTAssertEqual(queue.playOrder.entries.dropFirst(queue.playOrder.index).map(\.track.id), [2, 1])
    }

    func testReversedAndRepeated() throws {
        var queue = try self.queue([1, 2, 3], at: 2)
        queue.setOrder(.reversed)
        XCTAssertEqual(self.rest(queue), [2, 1])
        queue.looping = .all
        XCTAssertTrue(queue.advance())
        XCTAssertTrue(queue.advance())
        XCTAssertEqual(queue.current.track.id, 3)
        XCTAssertTrue(queue.goBack())
        XCTAssertEqual(queue.current.track.id, 1)
    }

    func testShuffleHasEveryTrackOnceAndGoesBackToWhatWasHeard() throws {
        let ids = (1 ... 50).map(Int64.init)
        var queue = try self.queue(ids, at: 7)
        queue.setOrder(.random)
        XCTAssertEqual(queue.current.track.id, 7)
        let played = self.rest(queue)
        XCTAssertEqual(played.count, 50)
        XCTAssertEqual(Set(played), Set(ids))
        XCTAssertTrue(queue.advance())
        XCTAssertTrue(queue.advance())
        XCTAssertTrue(queue.goBack())
        XCTAssertEqual(queue.current.track.id, played[1])
        // The same order set again shuffles nothing anew.
        queue.setOrder(.random)
        XCTAssertEqual(self.rest(queue), Array(played[1...]))
    }

    func testPlayNextInEveryOrder() throws {
        for order in [MusicPlaybackSettingsOrder.regular, .reversed, .random] {
            var queue = try self.queue([1, 2, 3, 4], at: 2)
            queue.setOrder(order)
            let before = self.rest(queue)
            queue.playNext([track(9), track(4)])
            XCTAssertEqual(queue.current.track.id, 2)
            XCTAssertEqual(self.rest(queue), [2, 9, 4] + before.dropFirst().filter { $0 != 4 }, "\(order)")
            queue.addToEnd([track(9), track(10)])
            XCTAssertEqual(self.rest(queue), [2, 4] + before.dropFirst().filter { $0 != 4 } + [9, 10], "\(order)")
            XCTAssertEqual(Set(queue.entries.map(\.messageId)).count, queue.entries.count)
        }
    }

    func testMoreOfTheList() throws {
        for order in [MusicPlaybackSettingsOrder.regular, .reversed, .random] {
            var queue = try self.queue([1, 2, 3], at: 2)
            queue.setOrder(order)
            XCTAssertTrue(order == .regular || queue.advance())
            let current = queue.current
            let heard = queue.previous
            queue.extend(with: [track(3), track(4), track(5)])
            XCTAssertEqual(queue.entries.map(\.track.id), [1, 2, 3, 4, 5])
            XCTAssertEqual(queue.current, current)
            XCTAssertEqual(queue.previous, heard, "\(order)")
            XCTAssertEqual(Set(self.rest(queue)).isSuperset(of: [4, 5]), order != .reversed, "\(order)")
        }
    }

    func testTheCurrentTrackDoesNotMove() throws {
        var queue = try self.queue([1, 2], at: 1)
        queue.playNext([track(1)])
        XCTAssertEqual(queue, try self.queue([1, 2], at: 1))
    }

    func testMessageIds() throws {
        // The same track has the same id in any queue: a long recording goes on where it was left by it.
        XCTAssertEqual(try self.queue([5, 77], at: 77).current.messageId, try self.queue([77], at: 77).current.messageId)
        // Two tracks whose ids fold to one number have two ids in one queue.
        let twin = (Int64(5) << 32)
        XCTAssertEqual(PlumaMusicQueue.messageId(trackId: 5), PlumaMusicQueue.messageId(trackId: twin))
        let queue = try self.queue([5, twin, 6], at: 5)
        XCTAssertEqual(Set(queue.entries.map(\.messageId)).count, 3)
        for id in [Int64.min, -1, 0, 1, Int64.max] {
            XCTAssertGreaterThan(PlumaMusicQueue.messageId(trackId: id), 0)
        }
    }
}

final class PlumaMusicUpcomingTests: XCTestCase {
    private func queue(_ ids: [Int64], at id: Int64) throws -> PlumaMusicQueue {
        return try XCTUnwrap(PlumaMusicQueue(tracks: ids.map { track($0) }, startingAt: id))
    }

    private func ids(_ entries: [PlumaMusicQueue.Entry]) -> [Int64] {
        return entries.map(\.track.id)
    }

    func testUpcomingGoesInTheOrderOfPlayback() throws {
        var queue = try self.queue([1, 2, 3, 4], at: 2)
        XCTAssertEqual(self.ids(queue.upcoming), [3, 4])
        XCTAssertEqual(queue.last?.track.id, 4)
        queue.setOrder(.reversed)
        XCTAssertEqual(self.ids(queue.upcoming), [1])
        queue.setOrder(.random)
        XCTAssertEqual(Set(self.ids(queue.upcoming)), [1, 3, 4])
        XCTAssertEqual(self.ids(queue.upcoming).first, queue.next?.track.id)
    }

    func testATrackIsMovedAndTakenOut() throws {
        for order in [MusicPlaybackSettingsOrder.regular, .reversed, .random] {
            var queue = try self.queue([1, 2, 3, 4, 5], at: 3)
            queue.setOrder(order)
            let current = queue.current
            var expected = self.ids(queue.upcoming)
            // As SwiftUI gives a move: both places before it.
            queue.moveUpcoming(from: 0, to: expected.count)
            expected.append(expected.removeFirst())
            XCTAssertEqual(self.ids(queue.upcoming), expected)
            queue.moveUpcoming(from: expected.count - 1, to: 0)
            expected.insert(expected.removeLast(), at: 0)
            XCTAssertEqual(self.ids(queue.upcoming), expected)
            queue.moveUpcoming(from: 99, to: 0)
            XCTAssertEqual(self.ids(queue.upcoming), expected)

            queue.remove(trackId: expected[0])
            XCTAssertEqual(self.ids(queue.upcoming), Array(expected.dropFirst()))
            // What plays is not taken out from under the player.
            queue.remove(trackId: current.track.id)
            XCTAssertEqual(queue.current, current)
        }
    }
}

final class PlumaMusicPlaybackReportsTests: XCTestCase {
    private typealias Report = PlumaMusicPlaybackReports.Report
    private typealias Playback = PlumaMusicPlaybackReports.Playback

    func testStartPauseGoOnAndClose() {
        var reports = PlumaMusicPlaybackReports()
        XCTAssertEqual(reports.update(nil, now: 0.0), [])
        XCTAssertNil(reports.wakeTime)
        // Still being prepared.
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 0.0, isPlaying: false), now: 1.0), [])
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 0.5, isPlaying: true), now: 2.0), [Report(trackId: 1, position: 0, state: .playing)])
        XCTAssertEqual(reports.wakeTime, 62.0)
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 30.0, isPlaying: true), now: 32.0), [])
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 60.4, isPlaying: true), now: 62.0), [Report(trackId: 1, position: 60, state: .playing)])
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 70.0, isPlaying: false), now: 72.0), [Report(trackId: 1, position: 70, state: .paused)])
        XCTAssertNil(reports.wakeTime)
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 70.0, isPlaying: false), now: 90.0), [])
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 70.0, isPlaying: true), now: 91.0), [Report(trackId: 1, position: 70, state: .playing)])
        XCTAssertEqual(reports.update(nil, now: 95.0), [Report(trackId: 1, position: 70, state: .stopped)])
        XCTAssertEqual(reports.update(nil, now: 96.0), [])
    }

    func testTheNextTrackTakesThePlaceOfTheStop() {
        var reports = PlumaMusicPlaybackReports()
        _ = reports.update(Playback(trackId: 1, position: 0.0, isPlaying: true), now: 0.0)
        XCTAssertEqual(reports.update(Playback(trackId: 2, position: 0.0, isPlaying: false), now: 50.0), [])
        XCTAssertEqual(reports.wakeTime, 54.0)
        XCTAssertEqual(reports.update(Playback(trackId: 2, position: 0.0, isPlaying: true), now: 51.0), [Report(trackId: 2, position: 0, state: .playing)])
        XCTAssertEqual(reports.wakeTime, 111.0)
    }

    func testATrackThatIsLongInComingLetsTheOneBeforeStop() {
        var reports = PlumaMusicPlaybackReports()
        _ = reports.update(Playback(trackId: 1, position: 0.0, isPlaying: true), now: 0.0)
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 49.0, isPlaying: true), now: 49.0), [])
        XCTAssertEqual(reports.update(Playback(trackId: 2, position: 0.0, isPlaying: false), now: 50.0), [])
        XCTAssertEqual(reports.update(Playback(trackId: 2, position: 0.0, isPlaying: false), now: 54.0), [Report(trackId: 1, position: 49, state: .stopped)])
        // Closed while it was waited for: it never played, and the first has stopped already.
        XCTAssertEqual(reports.update(nil, now: 60.0), [])
    }

    func testARefusedReportIsSentAgainWithTheNewPosition() {
        var reports = PlumaMusicPlaybackReports()
        _ = reports.update(Playback(trackId: 1, position: 0.0, isPlaying: true), now: 0.0)
        reports.refused(retryAfter: 5.0, now: 0.0)
        XCTAssertEqual(reports.wakeTime, 5.0)
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 4.0, isPlaying: true), now: 4.0), [])
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 5.0, isPlaying: true), now: 5.0), [Report(trackId: 1, position: 5, state: .playing)])
        // A pause is always taken.
        reports.refused(retryAfter: 5.0, now: 5.0)
        XCTAssertEqual(reports.update(Playback(trackId: 1, position: 6.0, isPlaying: false), now: 6.0), [Report(trackId: 1, position: 6, state: .paused)])
    }
}

final class PlumaMusicHomeLayoutTests: XCTestCase {
    func testANewListenerHasTheCharts() {
        let layout = PlumaMusicHomeLayout(sections: [section("chart_cis", tracks: [1, 2]), section("chart_world", tracks: [3])])
        XCTAssertEqual(layout.charts.map(\.chart), [.cis, .world])
        XCTAssertTrue(layout.picks.isEmpty)
        XCTAssertFalse(layout.isEmpty)
    }

    func testPicksGoInTurn() {
        let layout = PlumaMusicHomeLayout(sections: [
            section("mix_deeper", tracks: [1]), section("mix_recall", tracks: [2]), section("mix_new", tracks: [3]),
            section("recent", tracks: [4], albums: [10, 11, 12]),
            section("mix_genre_rock", tracks: [5]),
            section("stations", artists: [20]),
            section("new_albums", albums: [10, 13, 14]),
            section("artists", artists: [21])
        ])
        XCTAssertEqual(layout.picks.map(\.id), ["mix_deeper", "new_13", "recent_10", "mix_recall", "new_14", "recent_11"])
        XCTAssertEqual(layout.genreMixes.map(\.kind), ["mix_genre_rock"])
        XCTAssertEqual(layout.recentTracks.map(\.id), [4])
        XCTAssertEqual(layout.recentAlbums.map(\.id), [10, 11, 12])
        XCTAssertEqual(layout.newAlbums.map(\.id), [10, 13, 14])
        XCTAssertEqual(layout.stations.map(\.id), [20])
        XCTAssertEqual(layout.artists.map(\.id), [21])
    }

    func testAnUnknownKindAndEmptySectionsAreLeftOut() {
        XCTAssertTrue(PlumaMusicHomeLayout(sections: [section("of_a_newer_server", tracks: [1]), section("mix_deeper"), section("chart_cis")]).isEmpty)
    }

    func testNeighboursNeverShareAColour() {
        for start in -3 ..< 20 {
            for place in 0 ..< 40 {
                let colors = PlumaMusicPalette.colors(place: place, start: start)
                XCTAssertNotEqual(colors, PlumaMusicPalette.colors(place: place + 1, start: start))
                // The card under it in a grid of two columns.
                XCTAssertNotEqual(colors, PlumaMusicPalette.colors(place: place + 2, start: start))
            }
        }
    }
}

final class PlumaMusicTextTests: XCTestCase {
    func testDuration() {
        XCTAssertEqual(plumaMusicDurationText(0), "0:00")
        XCTAssertEqual(plumaMusicDurationText(187), "3:07")
        XCTAssertEqual(plumaMusicDurationText(3765), "1:02:45")
        XCTAssertEqual(plumaMusicDurationText(-5), "0:00")
    }

    func testRecentSearches() {
        XCTAssertEqual(PlumaMusicRecentSearches.adding("  ", to: ["a"]), ["a"])
        XCTAssertEqual(PlumaMusicRecentSearches.adding(" B ", to: ["a", "b"]), ["B", "a"])
        XCTAssertEqual(PlumaMusicRecentSearches.adding("x", to: (0 ..< 30).map(String.init)).count, 20)
    }

    func testTheSwitch() {
        var configuration = AppConfiguration.defaultValue
        XCTAssertFalse(plumaMusicIsOn(appConfiguration: configuration))
        configuration.data = .dictionary(["pluma_music": .bool(true)])
        XCTAssertTrue(plumaMusicIsOn(appConfiguration: configuration))
        configuration.data = .dictionary(["pluma_music": .bool(false)])
        XCTAssertFalse(plumaMusicIsOn(appConfiguration: configuration))
    }
}

final class PlumaMusicPositionTests: XCTestCase {
    func testAClipTakesOverWhereTheSongIs() {
        XCTAssertEqual(PlumaMusicPosition.takeOver(83.0, duration: 200.0), 83.0)
        // A clip that is shorter than the song begins anew, and so does a track that was all but over.
        XCTAssertEqual(PlumaMusicPosition.takeOver(183.0, duration: 180.0), 0.0)
        XCTAssertEqual(PlumaMusicPosition.takeOver(199.0, duration: 200.0), 0.0)
        XCTAssertEqual(PlumaMusicPosition.takeOver(40.0, duration: 0.0), 40.0)
    }

    func testAJumpStaysInTheTrack() {
        XCTAssertEqual(PlumaMusicPosition.jump(from: 60.0, by: 5.0, duration: 200.0), 65.0)
        XCTAssertEqual(PlumaMusicPosition.jump(from: 3.0, by: -5.0, duration: 200.0), 0.0)
        XCTAssertEqual(PlumaMusicPosition.jump(from: 198.0, by: 5.0, duration: 200.0), 199.0)
    }

    func testAPictureHasAShape() {
        XCTAssertEqual(PlumaMusicPosition.aspect(width: 1920.0, height: 1080.0), 16.0 / 9.0, accuracy: 0.001)
        XCTAssertEqual(PlumaMusicPosition.aspect(width: 0.0, height: 0.0), 16.0 / 9.0, accuracy: 0.001)
        XCTAssertEqual(PlumaMusicPosition.aspect(width: 100.0, height: 1000.0), 0.5)
    }

    func testASizeHasThreeDigitsAtMost() {
        let megabyte: Int64 = 1024 * 1024
        func text(_ bytes: Int64) -> String {
            let size = PlumaMusicSize.rounded(bytes: bytes)
            return String(format: "%.\(size.fractionDigits)f", size.value) + (size.unit == .megabytes ? " MB" : " GB")
        }
        XCTAssertEqual(text(0), "0 MB")
        XCTAssertEqual(PlumaMusicSize.estimate(seconds: 200 * 60), 328_500_000)
        XCTAssertEqual(text(1000), "1 MB")
        XCTAssertEqual(text(99 * megabyte), "99 MB")
        XCTAssertEqual(text(100 * megabyte), "0.1 GB")
        XCTAssertEqual(text(1536 * megabyte), "1.5 GB")
        XCTAssertEqual(text(20 * 1024 * megabyte), "20 GB")
    }

    func testSongTable() {
        func song(_ title: String, _ artist: String, _ seconds: Double, _ added: Double) -> PlumaMusicSongTable.Song {
            return PlumaMusicSongTable.Song(title: title, artist: artist, seconds: seconds, added: Date(timeIntervalSince1970: added))
        }
        let data = PlumaMusicSongTable.data([
            song("Old", "Band", 61.5, 1.0),
            song("Say \"Hi\", again", "A, B", 0.0, 3.0),
            song(" ", "Nobody", 10.0, 4.0),
            song("Same day", "Band", .nan, 1.0),
        ], playlists: [
            PlumaMusicSongTable.Playlist(id: "7", title: "The \"one\" road", songs: [song("B", "Band", 2.0, 1.0), song("", "Nobody", 1.0, 1.0), song("A", "Band", 1.0, 2.0)]),
            PlumaMusicSongTable.Playlist(id: "8", title: "Nothing", songs: []),
        ])
        XCTAssertEqual(data.flatMap { String(data: $0, encoding: .utf8) }, """
        Track name,Artist name,Duration (ms),Type,Playlist name,Playlist id
        "Say ""Hi"", again","A, B",0,Favorite,"","apple-library"
        "Old","Band",61500,Favorite,"","apple-library"
        "Same day","Band",0,Favorite,"","apple-library"
        "B","Band",2000,Playlist,"The ""one"" road","apple-library:7"
        "A","Band",1000,Playlist,"The ""one"" road","apple-library:7"

        """)
        XCTAssertNil(PlumaMusicSongTable.data([]))
    }
}

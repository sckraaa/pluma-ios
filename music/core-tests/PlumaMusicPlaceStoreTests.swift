import XCTest
@testable import TelegramCore

final class PlumaMusicPlaceStoreTests: XCTestCase {
    private func tracks(_ count: Int) -> [PlumaMusicTrack] {
        return (0 ..< count).map { index in
            return PlumaMusicTrack(id: Int64(index), title: "Track \(index)", performer: "Performer", duration: 200, albumId: nil, album: nil, artistId: nil, cover: nil, isExplicit: false, hasClip: false, hasLyrics: false, isUnavailable: false)
        }
    }

    // The server keeps two hundred tracks of a queue: the one that plays is among them, with some of those before it.
    func testThePartOfAQueueHasItsTrack() {
        for (count, index) in [(1, 0), (200, 199), (1000, 0), (1000, 49), (1000, 500), (1000, 999)] {
            let part = PlumaMusicPlaceStore.part(of: self.tracks(count), index: index)
            XCTAssertEqual(part.tracks.count, min(count, PlumaMusicPlaceStore.maxTracks))
            XCTAssertEqual(part.tracks[part.index].id, Int64(index), "\(index) of \(count)")
            XCTAssertLessThanOrEqual(part.index, max(PlumaMusicPlaceStore.maxBefore, PlumaMusicPlaceStore.maxTracks - 1))
        }
        XCTAssertEqual(PlumaMusicPlaceStore.part(of: self.tracks(1000), index: 500).index, PlumaMusicPlaceStore.maxBefore)
    }
}

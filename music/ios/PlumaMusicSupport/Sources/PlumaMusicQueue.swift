import Foundation
import TelegramCore
import TelegramUIPreferences

/// The tracks that play one after the other, and the place in them. A track is in a queue once: added again, it moves.
///
/// The order is the app's own playback setting: `regular` goes down the list, `reversed` up, `random` through a shuffle
/// of it that stays the same until the order or the tracks change, so that "previous" goes back to what was heard.
public struct PlumaMusicQueue: Equatable {
    public struct Entry: Equatable {
        /// The id of the track's message for the app's player: made of the track's id, so that it is the same in every
        /// queue, and unique in this one.
        public let messageId: Int32
        public let track: PlumaMusicTrack
    }

    public private(set) var entries: [Entry]
    public private(set) var currentIndex: Int
    public private(set) var order: MusicPlaybackSettingsOrder = .regular
    public var looping: MusicPlaybackSettingsLooping = .none
    /// The indices of `entries` in the order of `random`.
    private var shuffled: [Int] = []

    /// nil without a track to begin with.
    public init?(tracks: [PlumaMusicTrack], startingAt trackId: Int64) {
        self.entries = []
        self.currentIndex = 0
        var seen = Set<Int64>()
        self.append(contentsOf: tracks.filter { seen.insert($0.id).inserted })
        guard let index = self.entries.firstIndex(where: { $0.track.id == trackId }) else {
            return nil
        }
        self.currentIndex = index
    }

    public var current: Entry {
        return self.entries[self.currentIndex]
    }

    /// What plays after the current track by itself, or on "next"; nil at the end.
    public var next: Entry? {
        return self.index(after: self.currentIndex, by: 1).map { self.entries[$0] }
    }

    /// What "previous" goes to; nil at the beginning.
    public var previous: Entry? {
        return self.index(after: self.currentIndex, by: -1).map { self.entries[$0] }
    }

    /// The last one in the order they play.
    public var last: Entry? {
        return self.sequence.last.map { self.entries[$0] }
    }

    /// What is still to play, in its order.
    public var upcoming: [Entry] {
        let sequence = self.sequence
        guard let position = sequence.firstIndex(of: self.currentIndex) else {
            return []
        }
        return sequence[(position + 1)...].map { self.entries[$0] }
    }

    /// The whole of it in the order it plays, and the place of the current track there.
    public var playOrder: (entries: [Entry], index: Int) {
        let sequence = self.sequence
        return (sequence.map { self.entries[$0] }, sequence.firstIndex(of: self.currentIndex) ?? 0)
    }

    /// Takes a track out; the current one stays.
    public mutating func remove(trackId: Int64) {
        guard trackId != self.current.track.id else {
            return
        }
        self.rearrange { $0.filter { $0.track.id != trackId } }
    }

    /// Moves a track of `upcoming` from one place to another, both places before the move.
    public mutating func moveUpcoming(from: Int, to: Int) {
        let upcoming = self.upcoming
        guard upcoming.indices.contains(from), to >= 0, to <= upcoming.count else {
            return
        }
        self.rearrange { entries in
            let start = entries.count - upcoming.count
            var entries = entries
            let entry = entries.remove(at: start + from)
            entries.insert(entry, at: start + (to > from ? to - 1 : to))
            return entries
        }
    }

    /// Changes the list in the order it plays, whatever the order is; the current track stays the current one.
    private mutating func rearrange(_ f: ([Entry]) -> [Entry]) {
        let current = self.current
        let play = f(self.sequence.map { self.entries[$0] })
        self.entries = self.order == .reversed ? play.reversed() : play
        self.currentIndex = self.entries.firstIndex(of: current) ?? 0
        self.shuffled = self.order == .random ? Array(self.entries.indices) : []
    }

    public func entry(messageId: Int32) -> Entry? {
        return self.entries.first(where: { $0.messageId == messageId })
    }

    /// Goes to the next track; false at the end.
    public mutating func advance() -> Bool {
        return self.move(by: 1)
    }

    /// Goes to the previous track; false at the beginning.
    public mutating func goBack() -> Bool {
        return self.move(by: -1)
    }

    public mutating func select(trackId: Int64) -> Bool {
        guard let index = self.entries.firstIndex(where: { $0.track.id == trackId }) else {
            return false
        }
        self.currentIndex = index
        return true
    }

    public mutating func setOrder(_ order: MusicPlaybackSettingsOrder) {
        if self.order == order {
            return
        }
        self.order = order
        self.reshuffle()
    }

    /// Puts the tracks right after the current one, in their order; those that were in the queue move there.
    public mutating func playNext(_ tracks: [PlumaMusicTrack]) {
        self.insert(tracks, atEnd: false)
    }

    /// Puts the tracks at the end of the queue; those that were in it move there.
    public mutating func addToEnd(_ tracks: [PlumaMusicTrack]) {
        self.insert(tracks, atEnd: true)
    }

    /// More of the list the queue was made of, in its order: a long list is read by pages while its first ones play.
    /// Tracks that are in the queue already stay where they are.
    public mutating func extend(with tracks: [PlumaMusicTrack]) {
        var seen = Set(self.entries.map(\.track.id))
        let first = self.entries.count
        self.append(contentsOf: tracks.filter { seen.insert($0.id).inserted })
        if self.order == .random {
            let heard = (self.shuffled.firstIndex(of: self.currentIndex) ?? 0) + 1
            for index in first ..< self.entries.count {
                self.shuffled.insert(index, at: Int.random(in: heard ... self.shuffled.count))
            }
        }
    }

    private mutating func insert(_ tracks: [PlumaMusicTrack], atEnd: Bool) {
        let current = self.current
        var seen: Set<Int64> = [current.track.id]
        let added = tracks.filter { seen.insert($0.id).inserted }
        if added.isEmpty {
            return
        }
        // What is still to play, in the order it would have been in: "next" is after the current one in any order.
        let sequence = self.sequence
        let position = sequence.firstIndex(of: self.currentIndex) ?? 0
        let addedIds = Set(added.map(\.id))
        let head = sequence[..<position].map { self.entries[$0] }.filter { !addedIds.contains($0.track.id) }
        let tail = sequence[(position + 1)...].map { self.entries[$0] }.filter { !addedIds.contains($0.track.id) }

        self.entries = head + [current] + tail
        self.append(contentsOf: added)
        let new = Array(self.entries[(head.count + 1 + tail.count)...])
        let play = atEnd ? head + [current] + tail + new : head + [current] + new + tail
        // The list is kept as the order goes through it, whatever the order is.
        self.entries = self.order == .reversed ? play.reversed() : play
        self.currentIndex = self.entries.firstIndex(of: current) ?? 0
        self.shuffled = self.order == .random ? Array(self.entries.indices) : []
    }

    private mutating func append(contentsOf tracks: [PlumaMusicTrack]) {
        var used = Set(self.entries.map(\.messageId))
        for track in tracks {
            var messageId = PlumaMusicQueue.messageId(trackId: track.id)
            while !used.insert(messageId).inserted {
                messageId = messageId == Int32.max ? 1 : messageId + 1
            }
            self.entries.append(Entry(messageId: messageId, track: track))
        }
    }

    /// A positive number of the track's id, the same for the same track.
    static func messageId(trackId: Int64) -> Int32 {
        let bits = UInt64(bitPattern: trackId)
        let folded = UInt32(truncatingIfNeeded: bits) ^ UInt32(truncatingIfNeeded: bits >> 32)
        return max(1, Int32(folded & 0x7fffffff))
    }

    private mutating func reshuffle() {
        guard self.order == .random else {
            self.shuffled = []
            return
        }
        let current = self.currentIndex
        self.shuffled = [current] + self.entries.indices.filter { $0 != current }.shuffled()
    }

    /// The indices of `entries` in the order they play.
    private var sequence: [Int] {
        switch self.order {
        case .regular:
            return Array(self.entries.indices)
        case .reversed:
            return self.entries.indices.reversed()
        case .random:
            return self.shuffled
        }
    }

    private func index(after index: Int, by step: Int) -> Int? {
        let sequence = self.sequence
        guard let position = sequence.firstIndex(of: index) else {
            return nil
        }
        let target = position + step
        if sequence.indices.contains(target) {
            return sequence[target]
        }
        guard self.looping == .all else {
            return nil
        }
        return step > 0 ? sequence.first : sequence.last
    }

    private mutating func move(by step: Int) -> Bool {
        guard let index = self.index(after: self.currentIndex, by: step) else {
            return false
        }
        self.currentIndex = index
        return true
    }
}

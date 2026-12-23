import Foundation
import Postbox
import SwiftSignalKit

// pluma: where the account stopped listening (task 158 of the server repository): the queue, the track and the second. The
// device keeps it as the music plays, for the next start of the app, and the server for the account's other devices
// (plumaMusic.savePlayer); the later of the two is offered when nothing plays.

/// How it is written on the device. A field that is missing has its default, as in the messages (PlumaMusicModels.swift).
private struct PlumaMusicStoredPlace: PostboxCoding {
    let place: PlumaMusicPlace

    init(place: PlumaMusicPlace) {
        self.place = place
    }

    init(decoder: PostboxDecoder) {
        let queue: [PlumaMusicTrack] = decoder.decodeObjectArrayWithDecoderForKey("q")
        self.place = PlumaMusicPlace(queue: queue, index: Int(decoder.decodeInt32ForKey("i", orElse: 0)), position: decoder.decodeInt32ForKey("p", orElse: 0), date: decoder.decodeInt32ForKey("d", orElse: 0))
    }

    func encode(_ encoder: PostboxEncoder) {
        encoder.encodeObjectArray(self.place.queue, forKey: "q")
        encoder.encodeInt32(Int32(clamping: self.place.index), forKey: "i")
        encoder.encodeInt32(self.place.position, forKey: "p")
        encoder.encodeInt32(self.place.date, forKey: "d")
    }
}

public final class PlumaMusicPlaceStore {
    /// What the server keeps of a queue, and how much of that is before the track.
    static let maxTracks = 200
    static let maxBefore = 50
    /// How often the second is written while the music plays.
    static let interval: Double = 5.0

    private let queue = Queue(name: "PlumaMusicPlace")
    private let path: String
    private let requests: PlumaMusicRequests
    private let promise: ValuePromise<PlumaMusicPlace?>
    private let value: Atomic<PlumaMusicPlace?>
    private var isAsked = false
    private var writtenTime: Double = 0.0
    private let askDisposable = MetaDisposable()
    private let saveDisposable = MetaDisposable()

    public var state: Signal<PlumaMusicPlace?, NoError> {
        return self.promise.get()
    }

    public var current: PlumaMusicPlace? {
        return self.value.with { $0 }
    }

    init(path: String, requests: PlumaMusicRequests) {
        self.path = path
        self.requests = requests
        var place: PlumaMusicPlace?
        if let data = try? Data(contentsOf: URL(fileURLWithPath: path)) {
            let stored = PlumaMusicStoredPlace(decoder: PostboxDecoder(buffer: MemoryBuffer(data: data))).place
            place = stored.track == nil ? nil : stored
            // The second is written more often than the queue.
            let second = ((try? String(contentsOfFile: PlumaMusicPlaceStore.secondPath(path), encoding: .utf8)) ?? "").split(separator: " ").compactMap { Int32($0) }
            if let known = place, second.count == 2, second[1] > known.date {
                place = PlumaMusicPlace(queue: known.queue, index: known.index, position: second[0], date: second[1])
            }
        }
        self.value = Atomic(value: place)
        self.promise = ValuePromise(place, ignoreRepeated: true)
    }

    deinit {
        self.askDisposable.dispose()
        self.saveDisposable.dispose()
    }

    private static func secondPath(_ path: String) -> String {
        return path + "-second"
    }

    /// The part of a queue that is kept, with the track's place in it.
    static func part(of tracks: [PlumaMusicTrack], index: Int) -> (tracks: [PlumaMusicTrack], index: Int) {
        let first = max(0, min(index - PlumaMusicPlaceStore.maxBefore, tracks.count - PlumaMusicPlaceStore.maxTracks))
        return (Array(tracks[first...].prefix(PlumaMusicPlaceStore.maxTracks)), index - first)
    }

    private func set(_ place: PlumaMusicPlace) {
        let _ = self.value.swap(place)
        self.promise.set(place)
    }

    /// Asks the server once: another device may have been the last. `isFree`: nothing plays here, so its answer may be
    /// taken.
    public func ask(isFree: @escaping () -> Bool) {
        assert(Queue.mainQueue().isCurrent())
        if self.isAsked {
            return
        }
        self.isAsked = true
        self.askDisposable.set((self.requests.place()
        |> deliverOnMainQueue).start(next: { [weak self] place in
            guard let self, place.track != nil, place.date > (self.current?.date ?? 0), isFree() else {
                return
            }
            self.set(place)
        }, error: { [weak self] _ in
            // Asked again when the section is opened the next time.
            self?.isAsked = false
        }))
    }

    /// The track at `index` of what plays is at this second. The queue is kept, and the server told, when the track is
    /// another one and at a stop (`now`); the second alone every few of them.
    public func keep(tracks: [PlumaMusicTrack], index: Int, position: Int32, now: Bool) {
        assert(Queue.mainQueue().isCurrent())
        guard tracks.indices.contains(index) else {
            return
        }
        let time = CFAbsoluteTimeGetCurrent()
        let isAnother = self.current?.track?.id != tracks[index].id
        if !isAnother && !now && abs(time - self.writtenTime) < PlumaMusicPlaceStore.interval {
            return
        }
        self.writtenTime = time
        let (part, partIndex) = PlumaMusicPlaceStore.part(of: tracks, index: index)
        let place = PlumaMusicPlace(queue: part, index: partIndex, position: max(0, position), date: Int32(Date().timeIntervalSince1970))
        self.set(place)
        let path = self.path
        self.queue.async {
            do {
                if isAnother || now {
                    let encoder = PostboxEncoder()
                    PlumaMusicStoredPlace(place: place).encode(encoder)
                    try encoder.makeData().write(to: URL(fileURLWithPath: path), options: [.atomic])
                } else {
                    // The queue is the same: a few bytes instead of the whole of it.
                    try "\(place.position) \(place.date)".write(toFile: PlumaMusicPlaceStore.secondPath(path), atomically: true, encoding: .utf8)
                }
            } catch {
                // Written again in a few seconds.
                Logger.shared.log("PlumaMusicPlace", "not written: \((error as NSError).domain) \((error as NSError).code)")
            }
        }
        if isAnother || now {
            // A failure is made good by the next change; the device has the place anyway.
            self.saveDisposable.set(self.requests.savePlace(queue: part.map(\.id), index: Int32(partIndex), position: place.position).start())
        }
    }
}

extension PlumaMusicPlaceStore {
    /// With the account's data on the device, so that it goes with the account.
    convenience init(account: Account) {
        self.init(path: account.basePath + "/pluma-music-place", requests: PlumaMusicRequests(postbox: account.postbox, network: account.network, accountPeerId: account.peerId, files: account.mediaReferenceRevalidationContext.plumaMusicFiles))
    }
}

public extension TelegramEngine {
    /// Where the account stopped listening.
    var plumaMusicPlace: PlumaMusicPlaceStore {
        return self.account.plumaMusicPlace
    }
}

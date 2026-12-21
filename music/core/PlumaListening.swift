import Foundation
import Postbox
import SwiftSignalKit
internal import TelegramApi

// pluma: "what the person listens to" and the other updates of the Music section (ADR 0077 of the server repository,
// sections 6 and 9). They carry no pts and the server does not repeat them, so they are taken where a pushed group of
// updates arrives (AccountStateManager.addUpdateGroups), before the account's state waits for a gap, on both paths of
// the state.

/// What a person listens to now.
public struct PlumaUserListening: Equatable {
    public let peerId: EnginePeer.Id
    public let track: PlumaMusicTrack
    /// The server's time, in seconds, after which this is no longer so without a newer update.
    public let expires: Int32

    public init(peerId: EnginePeer.Id, track: PlumaMusicTrack, expires: Int32) {
        self.peerId = peerId
        self.track = track
        self.expires = expires
    }
}

public enum PlumaMusicUpdate: Equatable {
    /// The track's record changed: its file, its clip, whether the source has it.
    case track(id: Int64)
    /// The account's library or playlists changed, on this or another device.
    case library
}

/// One person's state as the server sends it: nil, the person listens to nothing (or shows it to nobody).
struct PlumaListeningState: Equatable {
    let peerId: PeerId
    let listening: PlumaUserListening?

    init(peerId: PeerId, listening: PlumaUserListening?) {
        self.peerId = peerId
        self.listening = listening
    }

    init(apiListening: Api.PlumaUserListening) {
        switch apiListening {
        case let .plumaUserListening(data):
            let peerId = PeerId(namespace: Namespaces.Peer.CloudUser, id: PeerId.Id._internalFromInt64Value(data.userId))
            self.init(peerId: peerId, listening: data.track.flatMap { track in
                return PlumaUserListening(peerId: peerId, track: PlumaMusicTrack(apiTrack: track), expires: data.expires)
            })
        }
    }
}

/// The Music section's updates among `updates`, in their order.
func plumaMusicUpdates(_ updates: [Api.Update]) -> (events: [PlumaMusicUpdate], listening: [PlumaListeningState]) {
    var events: [PlumaMusicUpdate] = []
    var listening: [PlumaListeningState] = []
    for update in updates {
        switch update {
        case let .updatePlumaMusicTrack(data):
            events.append(.track(id: data.trackId))
        case .updatePlumaMusicLibrary:
            events.append(.library)
        case let .updatePlumaUserListening(data):
            listening.append(PlumaListeningState(apiListening: data.listening))
        default:
            break
        }
    }
    return (events, listening)
}

/// The Music section's part of the account's state: kept in memory only, as typing is; a launch starts with none.
final class PlumaMusicState {
    private let queue: Queue
    private let currentTime: () -> Int32

    private var listening: [PeerId: PlumaUserListening] = [:]
    private var listeningSubscribers: [PeerId: Bag<(PlumaUserListening?) -> Void>] = [:]
    private var expirationTimer: SwiftSignalKit.Timer?
    private let updatesPipe = ValuePipe<[PlumaMusicUpdate]>()

    /// `currentTime`: the server's time, which `expires` is in.
    init(queue: Queue, currentTime: @escaping () -> Int32) {
        self.queue = queue
        self.currentTime = currentTime
    }

    deinit {
        self.expirationTimer?.invalidate()
    }

    func receive(_ updates: [Api.Update]) {
        assert(self.queue.isCurrent())
        let (events, listening) = plumaMusicUpdates(updates)
        self.updateListening(listening)
        if !events.isEmpty {
            self.updatesPipe.putNext(events)
        }
    }

    func updateListening(_ states: [PlumaListeningState]) {
        assert(self.queue.isCurrent())
        if states.isEmpty {
            return
        }
        let now = self.currentTime()
        for state in states {
            self.set(state.listening.flatMap { $0.expires > now ? $0 : nil }, peerId: state.peerId)
        }
        self.scheduleExpiration(now: now)
    }

    private func set(_ value: PlumaUserListening?, peerId: PeerId) {
        if self.listening[peerId] == value {
            return
        }
        self.listening[peerId] = value
        if let subscribers = self.listeningSubscribers[peerId] {
            for subscriber in subscribers.copyItems() {
                subscriber(value)
            }
        }
    }

    private func scheduleExpiration(now: Int32) {
        self.expirationTimer?.invalidate()
        self.expirationTimer = nil
        guard let next = self.listening.values.map({ $0.expires }).min() else {
            return
        }
        let timer = SwiftSignalKit.Timer(timeout: Double(max(1, next - now)), repeat: false, completion: { [weak self] in
            self?.expire()
        }, queue: self.queue)
        self.expirationTimer = timer
        timer.start()
    }

    private func expire() {
        let now = self.currentTime()
        for (peerId, value) in self.listening where value.expires <= now {
            self.set(nil, peerId: peerId)
        }
        self.scheduleExpiration(now: now)
    }

    func listening(peerId: PeerId) -> Signal<PlumaUserListening?, NoError> {
        let queue = self.queue
        return Signal { [weak self] subscriber in
            let disposable = MetaDisposable()
            queue.async {
                guard let self else {
                    return
                }
                subscriber.putNext(self.listening[peerId])
                let subscribers: Bag<(PlumaUserListening?) -> Void>
                if let current = self.listeningSubscribers[peerId] {
                    subscribers = current
                } else {
                    subscribers = Bag()
                    self.listeningSubscribers[peerId] = subscribers
                }
                let index = subscribers.add({ value in
                    subscriber.putNext(value)
                })
                disposable.set(ActionDisposable { [weak self] in
                    queue.async {
                        guard let self, let subscribers = self.listeningSubscribers[peerId] else {
                            return
                        }
                        subscribers.remove(index)
                        if subscribers.isEmpty {
                            self.listeningSubscribers.removeValue(forKey: peerId)
                        }
                    }
                })
            }
            return disposable
        }
        |> distinctUntilChanged
    }

    func updates() -> Signal<[PlumaMusicUpdate], NoError> {
        return self.updatesPipe.signal()
    }
}

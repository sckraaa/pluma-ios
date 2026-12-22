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

/// What these people listen to now, as the server has it: what was pushed before this device was there. nil: no answer.
func plumaRequestListening(postbox: Postbox, network: Network, peerIds: [PeerId]) -> Signal<[PlumaListeningState]?, NoError> {
    return network.plumaMusicVersion
    |> take(1)
    |> mapToSignal { version -> Signal<[PlumaListeningState]?, NoError> in
        guard let version, version >= 1 else {
            return .single([])
        }
        return postbox.transaction { transaction -> [Api.InputUser] in
            return peerIds.compactMap { transaction.getPeer($0).flatMap(apiInputUser) }
        }
        |> mapToSignal { users -> Signal<[PlumaListeningState]?, NoError> in
            if users.isEmpty {
                return .single([])
            }
            return network.request(Api.functions.plumaMusic.getListening(id: users), automaticFloodWait: false)
            |> map { $0.map(PlumaListeningState.init(apiListening:)) }
            |> `catch` { _ -> Signal<[PlumaListeningState]?, NoError> in
                return .single(nil)
            }
        }
    }
}

/// The Music section's part of the account's state: kept in memory only, as typing is; a launch starts with none.
final class PlumaMusicState {
    /// The people the server is asked about at a time, and how often (plumaMusic.getListening).
    static let maxAsked = 100
    static let askInterval: Double = 2.0
    /// A person is asked about again when they come back to a screen after this many seconds: a state that lasts is pushed.
    static let askedLifetime: Double = 60.0

    private let queue: Queue
    private let currentTime: () -> Int32
    private let request: ([PeerId]) -> Signal<[PlumaListeningState]?, NoError>

    private var askedTimes: [PeerId: Double] = [:]
    private var peersToAsk: [PeerId] = []
    private var lastAskTime: Double?
    private var askTimer: SwiftSignalKit.Timer?
    private let askDisposable = MetaDisposable()

    private var listening: [PeerId: PlumaUserListening] = [:]
    private var listeningSubscribers: [PeerId: Bag<(PlumaUserListening?) -> Void>] = [:]
    private var expirationTimer: SwiftSignalKit.Timer?
    private let updatesPipe = ValuePipe<[PlumaMusicUpdate]>()

    /// `currentTime`: the server's time, which `expires` is in. `request`: plumaRequestListening.
    init(queue: Queue, currentTime: @escaping () -> Int32, request: @escaping ([PeerId]) -> Signal<[PlumaListeningState]?, NoError>) {
        self.queue = queue
        self.currentTime = currentTime
        self.request = request
    }

    deinit {
        self.expirationTimer?.invalidate()
        self.askTimer?.invalidate()
        self.askDisposable.dispose()
    }

    /// Asks about a person who has come to a screen, together with the others who come at the same moment.
    private func ask(peerId: PeerId) {
        let now = CFAbsoluteTimeGetCurrent()
        guard peerId.namespace == Namespaces.Peer.CloudUser, !self.peersToAsk.contains(peerId) else {
            return
        }
        if let time = self.askedTimes[peerId], now - time < PlumaMusicState.askedLifetime {
            return
        }
        self.peersToAsk.append(peerId)
        self.scheduleAsking(now: now)
    }

    private func scheduleAsking(now: Double) {
        guard self.askTimer == nil, !self.peersToAsk.isEmpty else {
            return
        }
        let delay = max(0.3, self.lastAskTime.flatMap { $0 + PlumaMusicState.askInterval - now } ?? 0.0)
        let timer = SwiftSignalKit.Timer(timeout: delay, repeat: false, completion: { [weak self] in
            self?.sendAsking()
        }, queue: self.queue)
        self.askTimer = timer
        timer.start()
    }

    private func sendAsking() {
        // The last to come are the ones on the screen now.
        let peerIds = Array(self.peersToAsk.suffix(PlumaMusicState.maxAsked))
        self.peersToAsk.removeLast(peerIds.count)
        let now = CFAbsoluteTimeGetCurrent()
        self.lastAskTime = now
        for peerId in peerIds {
            self.askedTimes[peerId] = now
        }
        self.askDisposable.set((self.request(peerIds)
        |> deliverOn(self.queue)).start(next: { [weak self] states in
            guard let self else {
                return
            }
            self.askTimer = nil
            if let states {
                self.updateListening(states)
            } else {
                for peerId in peerIds {
                    self.askedTimes.removeValue(forKey: peerId)
                }
            }
            self.scheduleAsking(now: CFAbsoluteTimeGetCurrent())
        }))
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
                self.ask(peerId: peerId)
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

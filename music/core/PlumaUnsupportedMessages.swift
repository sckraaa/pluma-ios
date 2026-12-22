import Foundation
import Postbox
import SwiftSignalKit
import MtProtoKit
internal import TelegramApi

// pluma: messages stored as unsupported are read again once when the app starts to declare a newer version of
// pluma_music (ADR 0077 of the server repository, section 8). The server sends messageMediaUnsupported to a session
// that has not declared the capability; the layer does not change, and the app reads such a message again only when it is
// on the screen (AccountViewTracker.updateUnsupportedMediaForMessageIds), so the chat list, the search and the shared
// media would keep it. The pass walks the whole history in pages, asks for what it found and keeps its place, so a
// launch goes on where the last one stopped.

struct PlumaUnsupportedMessagesState: Codable, Equatable {
    struct Position: Codable, Equatable {
        var peerId: Int64
        var namespace: Int32
        var timestamp: Int32
        var id: Int32

        init(_ index: MessageIndex) {
            self.peerId = index.id.peerId.toInt64()
            self.namespace = index.id.namespace
            self.timestamp = index.timestamp
            self.id = index.id.id
        }

        var index: MessageIndex {
            return MessageIndex(id: MessageId(peerId: PeerId(self.peerId), namespace: self.namespace, id: self.id), timestamp: self.timestamp)
        }
    }

    /// The version of the capability every stored message was read with.
    var version: Int32 = 0
    /// The version the pass in progress reads them with, and the last message it is done with.
    var pendingVersion: Int32?
    var position: Position?

    /// The state for an app that declares `declared`; `pendingVersion` is then the pass to run, nil for none. A lower
    /// version than before (a build without the capability) makes the next higher one read again what came meanwhile.
    func declaring(_ declared: Int32) -> PlumaUnsupportedMessagesState {
        if declared <= self.version {
            return PlumaUnsupportedMessagesState(version: declared)
        }
        if self.pendingVersion == declared {
            return self
        }
        return PlumaUnsupportedMessagesState(version: self.version, pendingVersion: declared, position: nil)
    }
}

/// Not a key of `PreferencesKeyValues`, which upstream numbers.
let plumaUnsupportedMessagesPreferencesKey: ValueBoxKey = {
    let key = ValueBoxKey(length: 4)
    key.setInt32(0, value: 0x504c0001)
    return key
}()

private let plumaUnsupportedMessagesPageSize = 1000
private let plumaUnsupportedMessagesRequestSize = 100
private let plumaUnsupportedMessagesPageDelay = 0.05
private let plumaUnsupportedMessagesRetryDelay = 60.0

/// The ids of one request: a chat's, in one namespace, a quick reply's in its thread.
struct PlumaUnsupportedMessagesRequest: Equatable {
    let peerId: PeerId
    let namespace: MessageId.Namespace
    let threadId: Int64?
    let ids: [Int32]

    func contains(_ id: MessageId) -> Bool {
        return id.peerId == self.peerId && id.namespace == self.namespace && self.ids.contains(id.id)
    }
}

/// What the server can be asked for among `messages`, by request. Not secret chats and the namespaces of messages the
/// server does not have.
func plumaUnsupportedMessagesRequests(_ messages: [MessageAndThreadId], limit: Int = plumaUnsupportedMessagesRequestSize) -> [PlumaUnsupportedMessagesRequest] {
    struct Key: Hashable {
        let peerId: PeerId
        let namespace: MessageId.Namespace
        let threadId: Int64?
    }
    var order: [Key] = []
    var ids: [Key: [Int32]] = [:]
    for message in messages {
        let id = message.messageId
        guard id.peerId.namespace == Namespaces.Peer.CloudUser || id.peerId.namespace == Namespaces.Peer.CloudGroup || id.peerId.namespace == Namespaces.Peer.CloudChannel else {
            continue
        }
        let threadId: Int64?
        switch id.namespace {
        case Namespaces.Message.Cloud, Namespaces.Message.ScheduledCloud:
            threadId = nil
        case Namespaces.Message.QuickReplyCloud:
            guard let shortcutId = message.threadId else {
                continue
            }
            threadId = shortcutId
        default:
            continue
        }
        let key = Key(peerId: id.peerId, namespace: id.namespace, threadId: threadId)
        if ids[key] == nil {
            order.append(key)
        }
        ids[key, default: []].append(id.id)
    }
    return order.flatMap { key -> [PlumaUnsupportedMessagesRequest] in
        let all = ids[key] ?? []
        return stride(from: 0, to: all.count, by: limit).map { start in
            return PlumaUnsupportedMessagesRequest(peerId: key.peerId, namespace: key.namespace, threadId: key.threadId, ids: Array(all[start ..< min(start + limit, all.count)]))
        }
    }
}

/// Asks for the messages of `request` and stores those that are still unsupported here. False: the request did not reach
/// the server or the server could not answer now, and it is worth asking again; a refusal (a chat the account has left)
/// is an answer.
private func plumaReadUnsupportedMessages(postbox: Postbox, network: Network, accountPeerId: PeerId, request: PlumaUnsupportedMessagesRequest) -> Signal<Bool, NoError> {
    return postbox.transaction { transaction -> Peer? in
        return transaction.getPeer(request.peerId)
    }
    |> mapToSignal { peer -> Signal<Bool, NoError> in
        guard let peer else {
            return .single(true)
        }
        let answer: Signal<Api.messages.Messages, MTRpcError>
        if request.namespace == Namespaces.Message.ScheduledCloud {
            guard let inputPeer = apiInputPeer(peer) else {
                return .single(true)
            }
            answer = network.request(Api.functions.messages.getScheduledMessages(peer: inputPeer, id: request.ids))
        } else if request.namespace == Namespaces.Message.QuickReplyCloud, let threadId = request.threadId {
            answer = network.request(Api.functions.messages.getQuickReplyMessages(flags: 1 << 0, shortcutId: Int32(clamping: threadId), id: request.ids, hash: 0))
        } else if request.peerId.namespace == Namespaces.Peer.CloudChannel {
            guard let inputChannel = apiInputChannel(peer) else {
                return .single(true)
            }
            answer = network.request(Api.functions.channels.getMessages(channel: inputChannel, id: request.ids.map { Api.InputMessage.inputMessageID(.init(id: $0)) }))
        } else {
            answer = network.request(Api.functions.messages.getMessages(id: request.ids.map { Api.InputMessage.inputMessageID(.init(id: $0)) }))
        }
        return refreshAnswer(answer)
        |> mapToSignal { answer -> Signal<Bool, NoError> in
            let messages: [Api.Message]
            let chats: [Api.Chat]
            let users: [Api.User]
            switch answer {
            case let .error(error):
                return .single(refreshOutcome(failure: error) == .refused)
            case .value(.messagesNotModified):
                return .single(true)
            case let .value(.messages(data)):
                (messages, chats, users) = (data.messages, data.chats, data.users)
            case let .value(.messagesSlice(data)):
                (messages, chats, users) = (data.messages, data.chats, data.users)
            case let .value(.channelMessages(data)):
                (messages, chats, users) = (data.messages, data.chats, data.users)
            }
            return postbox.transaction { transaction -> Bool in
                updatePeers(transaction: transaction, accountPeerId: accountPeerId, peers: AccumulatedPeers(transaction: transaction, chats: chats, users: users))
                for message in messages {
                    // A message of the API does not say that it is scheduled, and its number can be that of a message of
                    // the history: the namespace is the request's.
                    guard let storeMessage = StoreMessage(apiMessage: message, accountPeerId: accountPeerId, peerIsForum: peer.isForumOrMonoForum, namespace: request.namespace), case let .Id(id) = storeMessage.id, request.contains(id) else {
                        continue
                    }
                    transaction.updateMessage(id, update: { current in
                        // Edited or read again since: what is stored is newer.
                        if !current.media.contains(where: { $0 is TelegramMediaUnsupported }) {
                            return .skip
                        }
                        return .update(storeMessage)
                    })
                }
                return true
            }
        }
    }
}

/// One page of the pass; true when the pass is over.
private func plumaUnsupportedMessagesPage(postbox: Postbox, network: Network, accountPeerId: PeerId, version: Int32) -> Signal<Bool, NoError> {
    return postbox.transaction { transaction -> (requests: [PlumaUnsupportedMessagesRequest], end: MessageIndex?)? in
        let current = transaction.getPreferencesEntry(key: plumaUnsupportedMessagesPreferencesKey)?.get(PlumaUnsupportedMessagesState.self) ?? PlumaUnsupportedMessagesState()
        let state = current.declaring(version)
        if state != current {
            transaction.setPreferencesEntry(key: plumaUnsupportedMessagesPreferencesKey, value: PreferencesEntry(state))
        }
        if state.pendingVersion == nil {
            return nil
        }
        let page = transaction.plumaMessagesWithEmbeddedMedia(typeHash: postboxEncodableTypeHash(TelegramMediaUnsupported.self), after: state.position?.index, limit: plumaUnsupportedMessagesPageSize)
        return (plumaUnsupportedMessagesRequests(page.messages), page.end)
    }
    |> mapToSignal { page -> Signal<Bool, NoError> in
        guard let page else {
            return .single(true)
        }
        var read: Signal<Bool, NoError> = .single(true)
        for request in page.requests {
            read = read
            |> mapToSignal { success -> Signal<Bool, NoError> in
                if !success {
                    return .single(false)
                }
                return plumaReadUnsupportedMessages(postbox: postbox, network: network, accountPeerId: accountPeerId, request: request)
            }
        }
        return read
        |> mapToSignal { success -> Signal<Bool, NoError> in
            if !success {
                return .single(false)
                |> delay(plumaUnsupportedMessagesRetryDelay, queue: .concurrentDefaultQueue())
            }
            return postbox.transaction { transaction -> Bool in
                let state: PlumaUnsupportedMessagesState
                if let end = page.end {
                    let previous = transaction.getPreferencesEntry(key: plumaUnsupportedMessagesPreferencesKey)?.get(PlumaUnsupportedMessagesState.self) ?? PlumaUnsupportedMessagesState()
                    state = PlumaUnsupportedMessagesState(version: previous.version, pendingVersion: version, position: PlumaUnsupportedMessagesState.Position(end))
                } else {
                    state = PlumaUnsupportedMessagesState(version: version)
                }
                transaction.setPreferencesEntry(key: plumaUnsupportedMessagesPreferencesKey, value: PreferencesEntry(state))
                return page.end == nil
            }
        }
    }
}

/// Runs the pass when the app declares a newer `pluma_music` than the stored messages were read with. Started by
/// `AccountTaskManager` in the main app after the first difference: by then the server has this app's params.
func managedPlumaUnsupportedMessages(postbox: Postbox, network: Network, accountPeerId: PeerId) -> Signal<Never, NoError> {
    return network.plumaMusicVersion
    |> mapToSignal { version -> Signal<Int32, NoError> in
        guard let version else {
            return .complete()
        }
        return .single(version)
    }
    |> distinctUntilChanged
    |> map { version -> Signal<Never, NoError> in
        return (plumaUnsupportedMessagesPage(postbox: postbox, network: network, accountPeerId: accountPeerId, version: version)
        |> then(.complete() |> delay(plumaUnsupportedMessagesPageDelay, queue: .concurrentDefaultQueue())))
        |> restart
        |> take(until: { finished in
            return SignalTakeAction(passthrough: false, complete: finished)
        })
        |> ignoreValues
    }
    |> switchToLatest
}

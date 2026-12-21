import Foundation
import Postbox
import SwiftSignalKit
internal import TelegramApi

// pluma: the capabilities of a session (ADR 0077 of the server repository, section 6). An app says in
// initConnection.params which of Pluma's own constructors it reads (pluma_music); the params are the app's
// (NetworkInitializationArguments.appData). The core reads the version from the same params the server gets, so what it
// does never differs from what the app declared: a build that does not declare the capability asks for nothing of the
// section.

/// The version of the Music capability in the params of `initConnection`; 0 when they do not declare it.
func plumaDeclaredMusicVersion(appData: Data) -> Int32 {
    guard let params = (try? JSONSerialization.jsonObject(with: appData, options: [])) as? [String: Any], let version = params["pluma_music"] as? NSNumber else {
        return 0
    }
    return version.int32Value
}

/// The rules of "what I listen to" (`inputPrivacyKeyPlumaListening`), or nil: the server has no such key for a session
/// without the capability, and an error here must not take the other privacy settings with it.
func plumaRequestListeningPrivacy(account: Account) -> Signal<SelectivePrivacySettings?, NoError> {
    return account.network.plumaMusicVersion
    |> take(1)
    |> mapToSignal { version -> Signal<SelectivePrivacySettings?, NoError> in
        guard let version, version >= 1 else {
            return .single(nil)
        }
        return account.network.request(Api.functions.account.getPrivacy(key: .inputPrivacyKeyPlumaListening))
        |> map(Optional.init)
        |> `catch` { _ -> Signal<Api.account.PrivacyRules?, NoError> in
            return .single(nil)
        }
        |> mapToSignal { result -> Signal<SelectivePrivacySettings?, NoError> in
            guard case let .privacyRules(data)? = result else {
                return .single(nil)
            }
            let accountPeerId = account.peerId
            return account.postbox.transaction { transaction -> SelectivePrivacySettings? in
                updatePeers(transaction: transaction, accountPeerId: accountPeerId, peers: AccumulatedPeers(transaction: transaction, chats: data.chats, users: data.users))
                var peers: [PeerId: SelectivePrivacyPeer] = [:]
                for user in data.users {
                    let peer = TelegramUser(user: user)
                    peers[peer.id] = SelectivePrivacyPeer(peer: peer, participantCount: nil)
                }
                for chat in data.chats {
                    guard let peer = parseTelegramGroupOrChannel(chat: chat) else {
                        continue
                    }
                    var participantCount: Int32?
                    if case let .channel(channelData) = chat {
                        participantCount = channelData.participantsCount
                    }
                    peers[peer.id] = SelectivePrivacyPeer(peer: peer, participantCount: participantCount)
                }
                return SelectivePrivacySettings(apiRules: data.rules, peers: peers)
            }
        }
    }
}

import Foundation
import UIKit
import Display
import TelegramCore
import TelegramPresentationData
import AccountContext
import ChatControllerInteraction
import ChatMessageDateAndStatusNode
import ChatMessageBubbleContentNode
import ChatMessageItemCommon

func plumaMusicIsIncoming(_ item: ChatMessageBubbleContentItem) -> Bool {
    if let subject = item.associatedData.subject, case let .messageOptions(_, _, info) = subject, case .forward = info {
        return false
    }
    return item.message.effectivelyIncoming(item.context.account.peerId)
}

/// The date, the marks and the reactions of a message, as the other contents of a bubble have them
/// (ChatMessageContactBubbleContentNode); nil when another part of the bubble carries them.
func plumaMusicStatus(item: ChatMessageBubbleContentItem, position: ChatMessageBubbleContentPosition, incoming: Bool, contentWidth: CGFloat, constrainedWidth: CGFloat, layout: (ChatMessageDateAndStatusNode.Arguments) -> (CGFloat, (CGFloat) -> (CGSize, (ListViewItemUpdateAnimation) -> Void))) -> (CGFloat, (CGFloat) -> (CGSize, (ListViewItemUpdateAnimation) -> Void))? {
    if case .customChatContents = item.associatedData.subject {
        return nil
    }
    if item.message.timestamp == 0 {
        return nil
    }
    let type: ChatMessageDateAndStatusType
    switch position {
    case .linear(_, .None), .linear(_, .Neighbour(true, _, _)):
        if incoming {
            if item.bubbleStyle.hidesIncomingStatus {
                return nil
            }
            type = .BubbleIncoming
        } else if item.message.flags.contains(.Failed) {
            type = .BubbleOutgoing(.Failed)
        } else if (item.message.flags.isSending && !item.message.isSentOrAcknowledged) || item.attributes.updatingMedia != nil {
            type = .BubbleOutgoing(.Sending)
        } else {
            type = .BubbleOutgoing(.Sent(read: item.read))
        }
    default:
        return nil
    }

    var edited = item.attributes.updatingMedia != nil
    var viewCount: Int?
    var replyCount = 0
    var starsCount: Int64?
    for attribute in item.message.attributes {
        if let attribute = attribute as? EditedMessageAttribute {
            edited = !attribute.isHidden
        } else if let attribute = attribute as? ViewCountMessageAttribute {
            viewCount = attribute.count
        } else if let attribute = attribute as? ReplyThreadMessageAttribute, case .peer = item.chatLocation {
            replyCount = chatMessageDateReplyCount(message: item.message, attribute: attribute)
        } else if let attribute = attribute as? PaidStarsMessageAttribute, item.message.id.peerId.namespace == Namespaces.Peer.CloudChannel {
            starsCount = attribute.stars.value
        }
    }
    var reactionsAndPeers = mergedMessageReactionsAndPeers(accountPeerId: item.context.account.peerId, accountPeer: item.associatedData.accountPeer, message: item.message)
    if item.message.isRestricted(platform: "ios", contentSettings: item.context.currentContentSettings.with { $0 }) {
        reactionsAndPeers = ([], [])
    }
    var isReplyThread = false
    if case .replyThread = item.chatLocation {
        isReplyThread = true
    }
    let inlineReactions = shouldDisplayInlineDateReactions(message: EngineMessage(item.message), isPremium: item.associatedData.isPremium, forceInline: item.associatedData.forceInlineReactions)

    return layout(ChatMessageDateAndStatusNode.Arguments(
        context: item.context,
        presentationData: item.presentationData,
        edited: edited,
        impressionCount: viewCount,
        dateText: stringForMessageTimestampStatus(context: item.context, message: EngineMessage(item.message), dateTimeFormat: item.presentationData.dateTimeFormat, nameDisplayOrder: item.presentationData.nameDisplayOrder, strings: item.presentationData.strings, associatedData: item.associatedData),
        type: type,
        layoutInput: .trailingContent(contentWidth: contentWidth, reactionSettings: ChatMessageDateAndStatusNode.TrailingReactionSettings(displayInline: inlineReactions, preferAdditionalInset: false)),
        constrainedSize: CGSize(width: constrainedWidth, height: .greatestFiniteMagnitude),
        availableReactions: item.associatedData.availableReactions,
        savedMessageTags: item.associatedData.savedMessageTags,
        reactions: reactionsAndPeers.reactions,
        reactionPeers: reactionsAndPeers.peers,
        displayAllReactionPeers: item.message.id.peerId.namespace == Namespaces.Peer.CloudUser,
        areReactionsTags: item.topMessage.areReactionsTags(accountPeerId: item.context.account.peerId),
        areStarReactionsEnabled: item.associatedData.areStarReactionsEnabled,
        messageEffect: item.message.messageEffect(availableMessageEffects: item.associatedData.availableMessageEffects),
        replyCount: replyCount,
        starsCount: starsCount,
        isPinned: item.message.tags.contains(.pinned) && !item.associatedData.isInPinnedListMode && isReplyThread,
        hasAutoremove: item.message.isSelfExpiring,
        canViewReactionList: canViewMessageReactionList(message: EngineMessage(item.topMessage)),
        animationCache: item.controllerInteraction.presentationContext.animationCache,
        animationRenderer: item.controllerInteraction.presentationContext.animationRenderer
    ))
}

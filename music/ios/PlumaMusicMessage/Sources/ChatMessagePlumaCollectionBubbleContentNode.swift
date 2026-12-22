import Foundation
import UIKit
import AsyncDisplayKit
import Display
import TelegramCore
import TelegramPresentationData
import AccountContext
import ChatControllerInteraction
import ChatMessageBubbleContentNode
import ChatMessageItemCommon
import ChatMessageAttachedContentNode

/// An album or a playlist of the Music section in a message: the app's card of a link, with the button that opens it in
/// the section.
public final class ChatMessagePlumaCollectionBubbleContentNode: ChatMessageBubbleContentNode {
    private let contentNode: ChatMessageAttachedContentNode

    override public var visibility: ListViewItemNodeVisibility {
        didSet {
            self.contentNode.visibility = self.visibility
        }
    }

    required public init() {
        self.contentNode = ChatMessageAttachedContentNode()
        super.init()
        self.addSubnode(self.contentNode)
        self.contentNode.openMedia = { [weak self] _ in
            self?.open()
        }
        self.contentNode.activateAction = { [weak self] in
            self?.open()
        }
    }

    required public init?(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    private func open() {
        if let item = self.item {
            let _ = item.controllerInteraction.openMessage(item.message, OpenMessageParams(mode: .default))
        }
    }

    override public func accessibilityActivate() -> Bool {
        self.open()
        return true
    }

    override public func asyncLayoutContent() -> (_ item: ChatMessageBubbleContentItem, _ layoutConstants: ChatMessageItemLayoutConstants, _ preparePosition: ChatMessageBubblePreparePosition, _ messageSelection: Bool?, _ constrainedSize: CGSize, _ avatarInset: CGFloat) -> (ChatMessageBubbleContentProperties, CGSize?, CGFloat, (CGSize, ChatMessageBubbleContentPosition) -> (CGFloat, (CGFloat) -> (CGSize, (ListViewItemUpdateAnimation, Bool, ListViewItemApply?) -> Void))) {
        let contentLayout = self.contentNode.asyncLayout()

        return { [weak self] item, layoutConstants, preparePosition, _, constrainedSize, _ in
            let strings = item.presentationData.strings
            var kind = ""
            var title = ""
            var text = ""
            var cover: TelegramMediaImage?
            for media in item.message.media {
                if let media = media as? TelegramMediaPlumaAlbum {
                    kind = strings.Pluma_Music_Album
                    title = media.album.title
                    text = [media.album.performer, media.album.year.flatMap { $0 > 0 ? "\($0)" : nil } ?? ""].filter { !$0.isEmpty }.joined(separator: " · ")
                    cover = media.cover
                } else if let media = media as? TelegramMediaPlumaPlaylist {
                    kind = strings.Pluma_Music_Playlist
                    title = media.playlist.title
                    text = "\(strings.Pluma_Music_Tracks): \(media.playlist.tracksCount)"
                    cover = media.cover
                }
            }
            let media: ([EngineRawMedia], ChatMessageAttachedContentNodeMediaFlags)? = cover.flatMap { ([$0], [.preferMediaInline]) }

            let (initialWidth, continueLayout) = contentLayout(item.presentationData, item.controllerInteraction.automaticMediaDownloadSettings, item.associatedData, item.attributes, item.context, item.controllerInteraction, item.message, item.read, item.chatLocation, kind, nil, NSAttributedString(string: title), text, nil, media, nil, nil, strings.Pluma_Music_Open.uppercased(), true, layoutConstants, preparePosition, constrainedSize, item.controllerInteraction.presentationContext.animationCache, item.controllerInteraction.presentationContext.animationRenderer)

            let properties = ChatMessageBubbleContentProperties(hidesSimpleAuthorHeader: false, headerSpacing: 8.0, hidesBackground: .never, forceFullCorners: false, forceAlignment: .none)
            return (properties, nil, initialWidth, { constrainedSize, position in
                let (refinedWidth, finalizeLayout) = continueLayout(constrainedSize, position)
                return (refinedWidth, { boundingWidth in
                    let (size, apply) = finalizeLayout(boundingWidth)
                    return (size, { [weak self] animation, synchronousLoads, applyInfo in
                        guard let self else {
                            return
                        }
                        self.item = item
                        apply(animation, synchronousLoads, applyInfo)
                        self.contentNode.frame = CGRect(origin: CGPoint(), size: size)
                    })
                })
            })
        }
    }

    override public func animateInsertion(_ currentTimestamp: Double, duration: Double) {
        self.layer.animateAlpha(from: 0.0, to: 1.0, duration: 0.25)
    }

    override public func animateAdded(_ currentTimestamp: Double, duration: Double) {
        self.layer.animateAlpha(from: 0.0, to: 1.0, duration: 0.25)
    }

    override public func animateRemoved(_ currentTimestamp: Double, duration: Double) {
        self.layer.animateAlpha(from: 1.0, to: 0.0, duration: 0.25, removeOnCompletion: false)
    }

    override public func tapActionAtPoint(_ point: CGPoint, gesture: TapLongTapOrDoubleTapGesture, isEstimating: Bool) -> ChatMessageBubbleContentTapAction {
        if let statusNode = self.contentNode.statusNode, statusNode.supernode != nil, statusNode.hitTest(self.view.convert(point, to: statusNode.view), with: nil) != nil {
            return ChatMessageBubbleContentTapAction(content: .ignore)
        }
        if let block = self.contentNode.inlineBlockFrame, self.contentNode.view.convert(block, to: self.view).contains(point) {
            return ChatMessageBubbleContentTapAction(content: .custom({ [weak self] in
                self?.open()
            }), hasLongTapAction: false)
        }
        return super.tapActionAtPoint(point, gesture: gesture, isEstimating: isEstimating)
    }

    override public func reactionTargetView(value: MessageReaction.Reaction) -> UIView? {
        if let statusNode = self.contentNode.statusNode, !statusNode.isHidden {
            return statusNode.reactionView(value: value)
        }
        return nil
    }

    override public func messageEffectTargetView() -> UIView? {
        if let statusNode = self.contentNode.statusNode, !statusNode.isHidden {
            return statusNode.messageEffectTargetView()
        }
        return nil
    }
}

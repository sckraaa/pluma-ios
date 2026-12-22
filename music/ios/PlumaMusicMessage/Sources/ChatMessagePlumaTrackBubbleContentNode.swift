import Foundation
import UIKit
import AsyncDisplayKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import AccountContext
import PhotoResources
import SemanticStatusNode
import UniversalMediaPlayer
import ChatControllerInteraction
import ChatMessageDateAndStatusNode
import ChatMessageBubbleContentNode
import ChatMessageItemCommon
import PlumaMusicPlayback
import PlumaMusicSupport

private enum Metrics {
    static let insets = UIEdgeInsets(top: 10.0, left: 9.0, bottom: 8.0, right: 12.0)
    static let coverSide: CGFloat = 44.0
    static let textSpacing: CGFloat = 8.0
    static let lineTop: CGFloat = 9.0
    static let captionTop: CGFloat = 5.0
    /// The bubble keeps its width when the line comes and goes.
    static let minWidth: CGFloat = 230.0
}

/// A track of the Music section in a message. The cover is the play button. With a moment the line is there at once and
/// stands at it, and the button plays from it; without one the line shows only while the track plays. Closing the bar of
/// the player puts the line back.
public final class ChatMessagePlumaTrackBubbleContentNode: ChatMessageBubbleContentNode {
    private let titleNode: TextNode
    private let performerNode: TextNode
    private let captionNode: ImmediateTextNode
    private let statusNode: ChatMessageDateAndStatusNode
    private var coverNode: SemanticStatusNode?
    private let line: PlumaMusicProgressLine

    private var media: TelegramMediaPlumaTrack?
    private var coverId: EngineMedia.Id?
    private var captionColor: UIColor = .clear

    private var stateDisposable: Disposable?
    private var observedMessageId: EngineMessage.Id?
    /// The track of this very message is in the player.
    private var playback: MediaPlayerStatus?
    private var isWaiting = false
    private var captionTimer: SwiftSignalKit.Timer?

    required public init() {
        self.titleNode = TextNode()
        self.performerNode = TextNode()
        self.captionNode = ImmediateTextNode()
        self.statusNode = ChatMessageDateAndStatusNode()
        self.line = PlumaMusicProgressLine(frame: CGRect())
        super.init()

        for node in [self.titleNode, self.performerNode] {
            node.isUserInteractionEnabled = false
            node.displaysAsynchronously = false
            self.addSubnode(node)
        }
        self.captionNode.isUserInteractionEnabled = false
        self.captionNode.displaysAsynchronously = false

        self.statusNode.reactionSelected = { [weak self] _, value, sourceView in
            guard let self, let item = self.item else {
                return
            }
            item.controllerInteraction.updateMessageReaction(item.topMessage, .reaction(value), false, sourceView)
        }
        self.statusNode.openReactionPreview = { [weak self] gesture, sourceNode, value in
            guard let self, let item = self.item else {
                gesture?.cancel()
                return
            }
            item.controllerInteraction.openMessageReactionContextMenu(item.topMessage, sourceNode, gesture, value)
        }
        self.isAccessibilityElement = true
        self.accessibilityTraits = .button
    }

    required public init?(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        self.stateDisposable?.dispose()
        self.captionTimer?.invalidate()
    }

    override public func didLoad() {
        super.didLoad()
        self.view.addSubview(self.line)
        self.addSubnode(self.captionNode)
    }

    override public func accessibilityActivate() -> Bool {
        self.pressed()
        return true
    }

    // MARK: Layout

    override public func asyncLayoutContent() -> (_ item: ChatMessageBubbleContentItem, _ layoutConstants: ChatMessageItemLayoutConstants, _ preparePosition: ChatMessageBubblePreparePosition, _ messageSelection: Bool?, _ constrainedSize: CGSize, _ avatarInset: CGFloat) -> (ChatMessageBubbleContentProperties, CGSize?, CGFloat, (CGSize, ChatMessageBubbleContentPosition) -> (CGFloat, (CGFloat) -> (CGSize, (ListViewItemUpdateAnimation, Bool, ListViewItemApply?) -> Void))) {
        let makeTitleLayout = TextNode.asyncLayout(self.titleNode)
        let makePerformerLayout = TextNode.asyncLayout(self.performerNode)
        let makeStatusLayout = self.statusNode.asyncLayout()
        let observedMessageId = self.observedMessageId
        let isInPlayer = self.playback != nil

        return { [weak self] item, layoutConstants, _, _, constrainedSize, _ in
            let media = item.message.plumaTrackMedia
            let incoming = plumaMusicIsIncoming(item)
            let theme = item.presentationData.theme.theme
            let messageTheme = incoming ? theme.chat.message.incoming : theme.chat.message.outgoing
            let hasLine = media?.startTimestamp != nil || (isInPlayer && observedMessageId == item.message.id)

            let baseSize = item.presentationData.fontSize.baseDisplaySize
            let titleFont = Font.regular(floor(baseSize * 16.0 / 17.0))
            let performerFont = Font.regular(floor(baseSize * 13.0 / 17.0))
            let captionFont = Font.with(size: 11.0, weight: .medium, traits: .monospacedNumbers)

            // Without bubbles the message stands on the page: only its own room above and below is left.
            var insets = Metrics.insets
            if item.bubbleStyle.isBubbleless {
                insets = UIEdgeInsets(top: chatMessageBubblelessBlockGap * 0.5, left: 0.0, bottom: chatMessageBubblelessBlockGap * 0.5, right: 0.0)
            }
            let textX = insets.left + Metrics.coverSide + Metrics.textSpacing
            let properties = ChatMessageBubbleContentProperties(hidesSimpleAuthorHeader: false, headerSpacing: 0.0, hidesBackground: .never, forceFullCorners: false, forceAlignment: .none)

            return (properties, nil, CGFloat.greatestFiniteMagnitude, { constrainedSize, position in
                let maxTextWidth = max(1.0, constrainedSize.width - textX - insets.right)
                func arguments(_ text: String, _ font: UIFont, _ color: UIColor) -> TextNodeLayoutArguments {
                    return TextNodeLayoutArguments(attributedString: NSAttributedString(string: text, font: font, textColor: color), backgroundColor: nil, maximumNumberOfLines: 1, truncationType: .end, constrainedSize: CGSize(width: maxTextWidth, height: CGFloat.greatestFiniteMagnitude), alignment: .natural, cutout: nil, insets: UIEdgeInsets())
                }
                let (titleLayout, titleApply) = makeTitleLayout(arguments(media?.track.title ?? "", titleFont, messageTheme.fileTitleColor))
                let (performerLayout, performerApply) = makePerformerLayout(arguments(media?.track.performer ?? "", performerFont, messageTheme.fileDescriptionColor))

                // Under the names, or under the line at the right of its time.
                let captionWidth: CGFloat = hasLine ? 52.0 : 0.0
                let status = plumaMusicStatus(item: item, position: position, incoming: incoming, contentWidth: captionWidth, constrainedWidth: maxTextWidth, layout: makeStatusLayout)

                var width = max(Metrics.minWidth, textX + max(titleLayout.size.width, performerLayout.size.width) + insets.right)
                if let status {
                    width = max(width, textX + status.0 + insets.right)
                }
                width = min(width, constrainedSize.width)

                return (width, { boundingWidth in
                    let statusSizeAndApply = status?.1(boundingWidth - textX - insets.right)
                    let coverFrame = CGRect(x: insets.left, y: insets.top, width: Metrics.coverSide, height: Metrics.coverSide)
                    let textHeight = titleLayout.size.height + performerLayout.size.height - 1.0
                    let titleOrigin = CGPoint(x: textX, y: coverFrame.minY + floorToScreenPixels((coverFrame.height - textHeight) * 0.5))
                    let performerOrigin = CGPoint(x: textX, y: titleOrigin.y + titleLayout.size.height - 1.0)
                    let lineFrame = CGRect(x: textX, y: coverFrame.maxY + Metrics.lineTop, width: max(1.0, boundingWidth - textX - insets.right), height: PlumaMusicProgressLine.thickness)
                    let captionOrigin = CGPoint(x: textX, y: lineFrame.maxY + Metrics.captionTop)
                    let captionHeight = ceil(captionFont.lineHeight)

                    // Where the last line of the content ends: the date stands at its right.
                    var bottom = hasLine ? captionOrigin.y + captionHeight : coverFrame.maxY + (statusSizeAndApply != nil ? 5.0 : 0.0)
                    let statusOrigin = CGPoint(x: textX, y: bottom)
                    if let statusSizeAndApply {
                        bottom += statusSizeAndApply.0.height
                    }
                    let size = CGSize(width: boundingWidth, height: bottom + insets.bottom)

                    return (size, { [weak self] animation, synchronousLoads, _ in
                        guard let self else {
                            return
                        }
                        self.item = item
                        self.media = media

                        let _ = titleApply()
                        let _ = performerApply()
                        self.titleNode.frame = CGRect(origin: titleOrigin, size: titleLayout.size)
                        self.performerNode.frame = CGRect(origin: performerOrigin, size: performerLayout.size)
                        self.updateCover(item: item, media: media, frame: coverFrame, theme: messageTheme, synchronousLoads: synchronousLoads)

                        self.captionColor = messageTheme.accentTextColor
                        self.line.update(color: messageTheme.accentControlColor)
                        self.line.frame = lineFrame
                        self.captionNode.frame = CGRect(origin: captionOrigin, size: CGSize(width: 60.0, height: captionHeight))
                        let wasHidden = self.line.isHidden
                        self.line.isHidden = !hasLine
                        self.captionNode.isHidden = !hasLine
                        if hasLine && wasHidden && animation.isAnimated {
                            self.line.layer.animateAlpha(from: 0.0, to: 1.0, duration: 0.2)
                            self.captionNode.layer.animateAlpha(from: 0.0, to: 1.0, duration: 0.2)
                        }

                        if let statusSizeAndApply {
                            self.statusNode.frame = CGRect(origin: statusOrigin, size: statusSizeAndApply.0)
                            if self.statusNode.supernode == nil {
                                self.addSubnode(self.statusNode)
                                statusSizeAndApply.1(.None)
                            } else {
                                statusSizeAndApply.1(animation)
                            }
                        } else if self.statusNode.supernode != nil {
                            self.statusNode.removeFromSupernode()
                        }

                        self.observe(item: item)
                        self.updatePlayback(animated: animation.isAnimated)
                    })
                })
            })
        }
    }

    private func updateCover(item: ChatMessageBubbleContentItem, media: TelegramMediaPlumaTrack?, frame: CGRect, theme: PresentationThemePartedColors, synchronousLoads: Bool) {
        let cover = media?.cover
        let overlay = item.presentationData.theme.theme.chat.message.mediaOverlayControlColors
        let coverNode: SemanticStatusNode
        if let current = self.coverNode, self.coverId == cover?.imageId {
            coverNode = current
        } else {
            self.coverNode?.removeFromSupernode()
            let image = cover.flatMap { cover in
                return mediaGridMessagePhoto(account: item.context.account, userLocation: .peer(item.message.id.peerId), photoReference: .message(message: MessageReference(item.message), media: cover), fullRepresentationSize: CGSize(width: 160.0, height: 160.0), synchronousLoad: synchronousLoads)
                |> map { transform -> (TransformImageArguments) -> DrawingContext? in
                    return { arguments in
                        let context = transform(arguments)
                        // Darker, as the app draws an album's art under the button: a cover can be white.
                        context?.withContext { context in
                            context.setBlendMode(.sourceAtop)
                            context.setFillColor(UIColor(white: 0.0, alpha: 0.3).cgColor)
                            context.fill(CGRect(origin: CGPoint(), size: arguments.drawingSize))
                        }
                        return context
                    }
                }
            }
            coverNode = SemanticStatusNode(backgroundNodeColor: theme.mediaActiveControlColor, foregroundNodeColor: theme.mediaControlInnerBackgroundColor, image: image, overlayForegroundNodeColor: overlay.foregroundColor)
            coverNode.isUserInteractionEnabled = false
            coverNode.displaysAsynchronously = !item.presentationData.isPreview
            self.coverNode = coverNode
            self.coverId = cover?.imageId
            self.addSubnode(coverNode)
        }
        coverNode.frame = frame
    }

    // MARK: Playback

    private func observe(item: ChatMessageBubbleContentItem) {
        let messageId = item.message.id
        if self.observedMessageId == messageId {
            return
        }
        self.observedMessageId = messageId
        self.playback = nil
        self.stateDisposable?.dispose()
        self.stateDisposable = nil
        guard !item.presentationData.isPreview, messageId.namespace != Namespaces.Message.Local else {
            return
        }
        self.stateDisposable = (item.context.sharedContext.mediaManager.filteredPlaylistState(accountId: item.context.account.id, playlistId: item.associatedData.isRecentActions ? PeerMessagesMediaPlaylistId.recentActions(messageId.peerId) : PeerMessagesMediaPlaylistId.peer(messageId.peerId), itemId: PeerMessagesMediaPlaylistItemId(messageId: messageId, messageIndex: item.message.index), type: .music)
        |> deliverOnMainQueue).startStrict(next: { [weak self] state in
            guard let self, self.observedMessageId == messageId else {
                return
            }
            let wasInPlayer = self.playback != nil
            self.playback = state?.status
            self.isWaiting = state?.item is SharedMediaPlaylistWaitingItem
            self.updatePlayback(animated: true)
            if wasInPlayer != (state != nil), self.media?.startTimestamp == nil, let item = self.item {
                // The line comes, or goes.
                let _ = item.controllerInteraction.requestMessageUpdate(item.message.id, false, nil)
            }
        })
    }

    private var isPlaying: Bool {
        switch self.playback?.status {
        case .playing:
            return true
        case let .buffering(_, whilePlaying, _, _):
            return whilePlaying
        case .paused, nil:
            return false
        }
    }

    private func updatePlayback(animated: Bool) {
        guard let media = self.media else {
            return
        }
        let duration = Double(max(1, media.track.duration))
        if let playback = self.playback {
            let length = playback.duration > 0.0 ? playback.duration : duration
            let position = playback.position()
            if case .playing = playback.status {
                self.line.update(.moving(from: position / length, remaining: max(0.0, length - position) / max(0.1, playback.baseRate)))
            } else {
                self.line.update(.still(position / length))
            }
        } else {
            self.line.update(.still(Double(media.startTimestamp ?? 0) / duration))
        }

        let state: SemanticStatusNodeState
        if self.isPlaying, self.isWaiting {
            state = .progress(value: nil, cancelEnabled: false, appearance: nil, animateRotation: true)
        } else {
            state = self.isPlaying ? .pause : .play
        }
        self.coverNode?.transitionToState(state, animated: animated)

        self.captionTimer?.invalidate()
        self.captionTimer = nil
        if case .playing? = self.playback?.status {
            let timer = SwiftSignalKit.Timer(timeout: 0.25, repeat: true, completion: { [weak self] in
                self?.updateCaption()
            }, queue: .mainQueue())
            self.captionTimer = timer
            timer.start()
        }
        self.updateCaption()
    }

    /// The time alone: of the sound while the track is in the player, else of the moment it was sent with.
    private func updateCaption() {
        let seconds: Int32
        if let playback = self.playback {
            seconds = Int32(playback.position())
        } else {
            seconds = self.media?.startTimestamp ?? 0
        }
        let text = plumaMusicDurationText(seconds)
        if self.captionNode.attributedText?.string != text || self.captionNode.attributedText?.attribute(.foregroundColor, at: 0, effectiveRange: nil) as? UIColor != self.captionColor {
            self.captionNode.attributedText = NSAttributedString(string: text, font: Font.with(size: 11.0, weight: .medium, traits: .monospacedNumbers), textColor: self.captionColor)
            let _ = self.captionNode.updateLayout(CGSize(width: 60.0, height: 100.0))
        }
        self.accessibilityLabel = [self.media?.track.title, self.media?.track.performer].compactMap { $0 }.joined(separator: ", ")
        self.accessibilityValue = self.line.isHidden ? nil : text
    }

    private func pressed() {
        guard let item = self.item else {
            return
        }
        if self.playback != nil {
            item.context.sharedContext.mediaManager.playlistControl(.playback(.togglePlayPause), type: .music)
        } else {
            let _ = item.controllerInteraction.openMessage(item.message, OpenMessageParams(mode: .default))
        }
    }

    // MARK: Touches

    override public func tapActionAtPoint(_ point: CGPoint, gesture: TapLongTapOrDoubleTapGesture, isEstimating: Bool) -> ChatMessageBubbleContentTapAction {
        if self.statusNode.supernode != nil, self.statusNode.hitTest(self.view.convert(point, to: self.statusNode.view), with: nil) != nil {
            return ChatMessageBubbleContentTapAction(content: .ignore)
        }
        if let coverNode = self.coverNode, CGRect(x: 0.0, y: 0.0, width: self.bounds.width, height: coverNode.frame.maxY + 4.0).contains(point) {
            return ChatMessageBubbleContentTapAction(content: .custom({ [weak self] in
                self?.pressed()
            }), hasLongTapAction: false)
        }
        if !self.line.isHidden, self.line.frame.insetBy(dx: -4.0, dy: -8.0).contains(point) {
            // The line is not for touching, and not a part of the button either.
            return ChatMessageBubbleContentTapAction(content: .ignore, hasLongTapAction: false)
        }
        return super.tapActionAtPoint(point, gesture: gesture, isEstimating: isEstimating)
    }

    override public func hitTest(_ point: CGPoint, with event: UIEvent?) -> UIView? {
        if self.statusNode.supernode != nil, let result = self.statusNode.hitTest(self.view.convert(point, to: self.statusNode.view), with: event) {
            return result
        }
        return super.hitTest(point, with: event)
    }

    override public func animateInsertion(_ currentTimestamp: Double, duration: Double) {
        self.layer.animateAlpha(from: 0.0, to: 1.0, duration: 0.2)
    }

    override public func animateAdded(_ currentTimestamp: Double, duration: Double) {
        self.layer.animateAlpha(from: 0.0, to: 1.0, duration: 0.2)
    }

    override public func animateRemoved(_ currentTimestamp: Double, duration: Double) {
        self.layer.animateAlpha(from: 1.0, to: 0.0, duration: 0.2, removeOnCompletion: false)
    }

    override public func reactionTargetView(value: MessageReaction.Reaction) -> UIView? {
        return self.statusNode.supernode != nil ? self.statusNode.reactionView(value: value) : nil
    }

    override public func messageEffectTargetView() -> UIView? {
        return self.statusNode.supernode != nil ? self.statusNode.messageEffectTargetView() : nil
    }
}

import Foundation
import SwiftUI
import UIKit
import Display
import ComponentFlow
import GlassBackgroundComponent
import AsyncDisplayKit
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import AccountContext
import AvatarNode
import PhotoResources

/// The app's glass behind a bar or a button of the section: a capsule of the view's own size.
struct PlumaMusicGlass: UIViewRepresentable {
    let isDark: Bool

    final class Container: UIView {
        private let glassView = GlassBackgroundView(frame: CGRect())
        var isDark = false {
            didSet {
                if self.isDark != oldValue {
                    self.setNeedsLayout()
                }
            }
        }

        override init(frame: CGRect) {
            super.init(frame: frame)
            self.isUserInteractionEnabled = false
            self.addSubview(self.glassView)
        }

        required init?(coder: NSCoder) {
            fatalError("init(coder:) has not been implemented")
        }

        override func layoutSubviews() {
            super.layoutSubviews()
            if self.bounds.isEmpty {
                return
            }
            self.glassView.frame = self.bounds
            self.glassView.update(size: self.bounds.size, cornerRadius: min(self.bounds.width, self.bounds.height) / 2.0, isDark: self.isDark, tintColor: GlassBackgroundView.TintColor(kind: .panel), transition: .immediate)
        }
    }

    func makeUIView(context: Context) -> Container {
        let view = Container(frame: CGRect())
        view.isDark = self.isDark
        return view
    }

    func updateUIView(_ view: Container, context: Context) {
        view.isDark = self.isDark
    }
}

/// The account's picture, drawn by the app's own avatar.
struct PlumaMusicAvatar: UIViewRepresentable {
    let model: PlumaMusicScreenModel
    let side: CGFloat

    final class Container: UIView {
        private let node: AvatarNode
        private var disposable: Disposable?

        init(context: AccountContext, side: CGFloat) {
            self.node = AvatarNode(font: avatarPlaceholderFont(size: floor(side * 0.42)))
            super.init(frame: CGRect(origin: CGPoint(), size: CGSize(width: side, height: side)))
            self.isUserInteractionEnabled = false
            self.node.frame = self.bounds
            self.addSubview(self.node.view)
            self.disposable = combineLatest(queue: .mainQueue(),
                context.engine.data.subscribe(TelegramEngine.EngineData.Item.Peer.Peer(id: context.account.peerId)),
                context.sharedContext.presentationData
            ).startStrict(next: { [weak self] peer, presentationData in
                self?.node.setPeer(context: context, theme: presentationData.theme, peer: peer, displayDimensions: CGSize(width: side, height: side))
            })
        }

        required init?(coder: NSCoder) {
            fatalError("init(coder:) has not been implemented")
        }

        deinit {
            self.disposable?.dispose()
        }
    }

    func makeUIView(context: Context) -> Container {
        return Container(context: self.model.context, side: self.side)
    }

    func updateUIView(_ view: Container, context: Context) {
    }
}

/// The cover of what the app's player has when it is not a track of the section: found the way the app's own player does.
struct PlumaMusicPlayerArt: UIViewRepresentable {
    let model: PlumaMusicScreenModel
    let item: SharedMediaPlaylistItem
    let side: CGFloat
    let radius: CGFloat

    final class Container: UIView {
        private let node = TransformImageNode()
        private var item: SharedMediaPlaylistItem?

        override init(frame: CGRect) {
            super.init(frame: frame)
            self.isUserInteractionEnabled = false
            self.addSubview(self.node.view)
        }

        required init?(coder: NSCoder) {
            fatalError("init(coder:) has not been implemented")
        }

        func update(item: SharedMediaPlaylistItem, engine: TelegramEngine, side: CGFloat, radius: CGFloat) {
            if arePlaylistItemsEqual(self.item, item) {
                return
            }
            self.item = item
            let size = CGSize(width: side, height: side)
            self.node.frame = CGRect(origin: CGPoint(), size: size)
            var file: FileMediaReference?
            if let playbackData = item.playbackData, case let .telegramFile(reference, _, _) = playbackData.source {
                file = reference
            }
            var art: SharedMediaPlaybackAlbumArt?
            if case let .music(_, _, albumArt, _, _)? = item.displayData {
                art = albumArt
            }
            self.node.setSignal(playerAlbumArt(engine: engine, fileReference: file, albumArt: art, thumbnail: true))
            self.node.asyncLayout()(TransformImageArguments(corners: ImageCorners(radius: radius), imageSize: size, boundingSize: size, intrinsicInsets: UIEdgeInsets()))()
        }
    }

    func makeUIView(context: Context) -> Container {
        return Container(frame: CGRect(origin: CGPoint(), size: CGSize(width: self.side, height: self.side)))
    }

    func updateUIView(_ view: Container, context: Context) {
        view.update(item: self.item, engine: self.model.context.engine, side: self.side, radius: self.radius)
    }
}

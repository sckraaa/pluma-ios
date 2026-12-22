import Foundation
import UIKit
import Display
import SwiftSignalKit
import ComponentFlow
import TelegramCore
import TelegramPresentationData

/// "listening to Kino — Blood Type".
public func plumaMusicListeningText(_ track: PlumaMusicTrack, strings: PresentationStrings) -> String {
    let name = [track.performer, track.title].filter { !$0.isEmpty }.joined(separator: " — ")
    return "\(strings.Pluma_Music_ListeningTo) \(name)"
}

/// Three bars that move while music plays.
public final class PlumaMusicListeningBars: UIView {
    public static let size = CGSize(width: 9.0, height: 10.0)

    private static let durations: [Double] = [0.62, 0.48, 0.74]
    private static let levels: [CGFloat] = [0.55, 1.0, 0.7]

    private let bars: [SimpleLayer]

    public var color: UIColor = .clear {
        didSet {
            if self.color != oldValue {
                for bar in self.bars {
                    bar.backgroundColor = self.color.cgColor
                }
            }
        }
    }

    override public init(frame: CGRect) {
        self.bars = (0 ..< 3).map { _ in SimpleLayer() }
        super.init(frame: frame)
        self.isUserInteractionEnabled = false
        self.isAccessibilityElement = false
        for (index, bar) in self.bars.enumerated() {
            let size = PlumaMusicListeningBars.size
            let height = size.height * PlumaMusicListeningBars.levels[index]
            bar.cornerRadius = 1.0
            // They stand on one line and grow up from it.
            bar.anchorPoint = CGPoint(x: 0.5, y: 1.0)
            bar.bounds = CGRect(x: 0.0, y: 0.0, width: 2.0, height: height)
            bar.position = CGPoint(x: 1.0 + CGFloat(index) * 3.5, y: size.height)
            self.layer.addSublayer(bar)
        }
    }

    required public init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    /// An animation goes when the view leaves the screen.
    override public func didMoveToWindow() {
        super.didMoveToWindow()
        for (index, bar) in self.bars.enumerated() {
            bar.removeAnimation(forKey: "level")
            if self.window == nil || UIAccessibility.isReduceMotionEnabled {
                continue
            }
            let animation = CABasicAnimation(keyPath: "transform.scale.y")
            animation.fromValue = 0.35
            animation.toValue = 1.0
            animation.duration = PlumaMusicListeningBars.durations[index]
            animation.autoreverses = true
            animation.repeatCount = .infinity
            animation.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
            bar.add(animation, forKey: "level")
        }
    }
}

public final class PlumaMusicListeningBarsComponent: Component {
    private let color: UIColor

    public init(color: UIColor) {
        self.color = color
    }

    public static func ==(lhs: PlumaMusicListeningBarsComponent, rhs: PlumaMusicListeningBarsComponent) -> Bool {
        return lhs.color == rhs.color
    }

    public func makeView() -> PlumaMusicListeningBars {
        return PlumaMusicListeningBars(frame: CGRect())
    }

    public func update(view: PlumaMusicListeningBars, availableSize: CGSize, state: EmptyComponentState, environment: Environment<Empty>, transition: ComponentTransition) -> CGSize {
        view.color = self.color
        return PlumaMusicListeningBars.size
    }
}

/// What one person listens to, for a view that shows different people in turn (a row of a list, the title of a chat).
public final class PlumaMusicListener {
    public private(set) var peerId: EnginePeer.Id?
    public private(set) var track: PlumaMusicTrack?
    private let changed: () -> Void
    private let disposable = MetaDisposable()

    public init(changed: @escaping () -> Void) {
        self.changed = changed
    }

    deinit {
        self.disposable.dispose()
    }

    /// `peerId`: nil for a view of anything but a person. A person's state comes later than this returns, by `changed`.
    public func update(engine: TelegramEngine, peerId: EnginePeer.Id?) {
        assert(Queue.mainQueue().isCurrent())
        if self.peerId == peerId {
            return
        }
        self.peerId = peerId
        self.track = nil
        guard let peerId, peerId.namespace == Namespaces.Peer.CloudUser else {
            self.disposable.set(nil)
            return
        }
        self.disposable.set((engine.account.stateManager.plumaListening(peerId: peerId)
        |> map { $0?.track }
        |> distinctUntilChanged
        |> deliverOnMainQueue).startStrict(next: { [weak self] track in
            guard let self, self.peerId == peerId, self.track != track else {
                return
            }
            self.track = track
            self.changed()
        }))
    }
}

/// The mark of a person who listens to music, beside their name in the list of chats.
public final class PlumaMusicListeningMark {
    public static let width: CGFloat = PlumaMusicListeningBars.size.width + 4.0

    private let changed: () -> Void
    private var wasListening = false
    private var bars: PlumaMusicListeningBars?
    private lazy var listener = PlumaMusicListener(changed: { [weak self] in
        self?.trackChanged()
    })

    /// `changed`: the mark comes or goes, and the name has another width.
    public init(changed: @escaping () -> Void) {
        self.changed = changed
    }

    private func trackChanged() {
        if self.isListening != self.wasListening {
            self.wasListening = self.isListening
            self.changed()
        }
    }

    public var isListening: Bool {
        return self.listener.track != nil
    }

    public func update(engine: TelegramEngine, peerId: EnginePeer.Id?) {
        self.listener.update(engine: engine, peerId: peerId)
        self.wasListening = self.isListening
    }

    /// Puts the mark into the row, its bottom on the line the name stands on; `isShown`: the row was laid out with room for
    /// it.
    public func layout(in view: UIView, isShown: Bool, x: CGFloat, midY: CGFloat, color: UIColor) {
        if isShown {
            let bars: PlumaMusicListeningBars
            if let current = self.bars {
                bars = current
            } else {
                bars = PlumaMusicListeningBars(frame: CGRect())
                self.bars = bars
                view.addSubview(bars)
            }
            bars.color = color
            bars.frame = CGRect(origin: CGPoint(x: x, y: floorToScreenPixels(midY - PlumaMusicListeningBars.size.height * 0.5)), size: PlumaMusicListeningBars.size)
        } else if let bars = self.bars {
            self.bars = nil
            bars.removeFromSuperview()
        }
    }
}

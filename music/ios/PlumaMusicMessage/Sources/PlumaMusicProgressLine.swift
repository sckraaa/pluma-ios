import Foundation
import UIKit
import Display

/// The line of a track in a message. It only shows where the track is: nobody moves it, neither the sender nor the
/// receiver.
final class PlumaMusicProgressLine: UIView {
    static let thickness: CGFloat = 4.0

    enum Position: Equatable {
        /// A share of the track.
        case still(Double)
        /// Goes on from the share to the end in so many seconds.
        case moving(from: Double, remaining: Double)
    }

    private let track = SimpleLayer()
    private let fill = SimpleLayer()
    private var position = Position.still(0.0)

    override init(frame: CGRect) {
        super.init(frame: frame)
        self.isUserInteractionEnabled = false
        self.clipsToBounds = true
        self.layer.cornerRadius = PlumaMusicProgressLine.thickness * 0.5
        self.fill.anchorPoint = CGPoint(x: 0.0, y: 0.0)
        self.layer.addSublayer(self.track)
        self.layer.addSublayer(self.fill)
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    func update(color: UIColor) {
        self.track.backgroundColor = color.withMultipliedAlpha(0.25).cgColor
        self.fill.backgroundColor = color.cgColor
    }

    func update(_ position: Position) {
        self.position = position
        self.apply()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        self.apply()
    }

    /// An animation goes when the view leaves the screen.
    override func didMoveToWindow() {
        super.didMoveToWindow()
        if self.window != nil {
            self.apply()
        }
    }

    private func apply() {
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        self.track.frame = self.bounds
        self.fill.removeAnimation(forKey: "progress")
        func width(_ share: Double) -> CGFloat {
            return self.bounds.width * CGFloat(max(0.0, min(1.0, share)))
        }
        switch self.position {
        case let .still(share):
            self.fill.frame = CGRect(x: 0.0, y: 0.0, width: width(share), height: self.bounds.height)
        case let .moving(share, remaining):
            self.fill.frame = CGRect(x: 0.0, y: 0.0, width: self.bounds.width, height: self.bounds.height)
            if remaining > 0.0 {
                let animation = CABasicAnimation(keyPath: "bounds.size.width")
                animation.fromValue = width(share)
                animation.toValue = self.bounds.width
                animation.duration = remaining
                animation.timingFunction = CAMediaTimingFunction(name: .linear)
                animation.fillMode = .forwards
                animation.isRemovedOnCompletion = false
                self.fill.add(animation, forKey: "progress")
            }
        }
        CATransaction.commit()
    }
}

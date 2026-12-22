import Foundation
import SwiftUI
import UIKit
import Display
import ComponentFlow
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import AccountContext
import PlumaMusicSupport

/// The moment a track is sent with, while the person chooses it: nil, the track goes whole. Moving the line is heard
/// (PlumaMusicPlayer.tryMoment).
public final class PlumaMusicMoment: ObservableObject {
    let media: TelegramMediaPlumaTrack
    /// The moment the message being forwarded has already.
    private let initial: Int32?
    private let player: PlumaMusicPlayer

    @Published private(set) var seconds: Int32?
    @Published var isOpen = false {
        didSet {
            if self.isOpen != oldValue {
                self.sizeChanged?()
            }
        }
    }
    /// Where the line stands before it is moved: the place that is playing, or the beginning.
    private var suggested: Int32
    private var last: Int32?
    /// The line takes room when it opens.
    var sizeChanged: (() -> Void)?

    public init(context: AccountContext, media: TelegramMediaPlumaTrack) {
        self.media = media
        self.initial = media.startTimestamp
        self.player = PlumaMusicContext.get(context).player
        self.seconds = media.startTimestamp
        if let listening = self.player.listening, listening.track.id == media.track.id {
            self.suggested = Int32(listening.position)
        } else {
            self.suggested = 0
        }
    }

    var track: PlumaMusicTrack {
        return self.media.track
    }

    /// The last second a moment may have: the server takes no moment past the end.
    var maximum: Int32 {
        return max(1, self.track.duration - 1)
    }

    var shown: Int32 {
        return min(self.maximum, self.seconds ?? self.last ?? self.suggested)
    }

    func toggle() {
        if let seconds = self.seconds {
            self.last = seconds
            self.seconds = nil
            self.isOpen = false
        } else {
            self.seconds = self.shown
        }
    }

    func open() {
        if self.seconds == nil {
            self.seconds = self.shown
        }
        self.isOpen = !self.isOpen
    }

    func remove() {
        self.last = nil
        self.seconds = nil
        self.isOpen = false
    }

    func move(to seconds: Int32) {
        let seconds = max(0, min(self.maximum, seconds))
        if self.seconds != seconds {
            self.seconds = seconds
            self.player.tryMoment(of: self.track, at: Double(seconds))
        }
    }

    /// The window leaves room for the line.
    public var isLineShown: Bool {
        return self.isOpen
    }

    // MARK: What is sent

    /// Whether the person chose another moment than the message has.
    public var isChanged: Bool {
        return self.seconds != self.initial
    }

    public var startTimestamp: Int32? {
        return self.seconds
    }

    public var outgoingMedia: TelegramMediaPlumaTrack {
        return TelegramMediaPlumaTrack(track: self.track, startTimestamp: self.seconds)
    }

    /// The window has closed, or the track is sent: what played before comes back.
    public func finish() {
        self.player.endTrying()
    }
}

/// The line itself: the chosen moment under its left end, the length of the track under the right one.
struct PlumaMusicMomentLine: View {
    @ObservedObject var moment: PlumaMusicMoment
    let theme: PlumaMusicTheme
    let strings: PresentationStrings

    var body: some View {
        let last = Double(self.moment.maximum)
        VStack(spacing: 0.0) {
            PlumaMusicSlider(value: Double(self.moment.shown) / last, ink: self.theme.accent, changed: { value, _ in
                self.moment.move(to: Int32((value * last).rounded()))
            }, accessibilityLabel: self.strings.Pluma_Music_StartAt, accessibilityValue: plumaMusicDurationText(self.moment.shown), accessibilityStep: 5.0 / max(5.0, last))
            HStack {
                Text(plumaMusicDurationText(self.moment.shown)).foregroundColor(self.theme.accent)
                Spacer()
                Text(plumaMusicDurationText(self.moment.track.duration)).foregroundColor(self.theme.secondary)
            }
            .font(.system(size: 12.0, weight: .semibold).monospacedDigit())
            .padding(.top, -3.0)
            .accessibilityHidden(true)
        }
    }
}

/// The app's round check of a list.
struct PlumaMusicCheck: View {
    let theme: PlumaMusicTheme
    let isOn: Bool
    var number: Int?
    var side: CGFloat = 22.0

    var body: some View {
        ZStack {
            if self.isOn {
                Circle().fill(self.theme.accent)
                if let number = self.number {
                    Text("\(number)").font(.system(size: self.side * 0.55, weight: .medium, design: .rounded)).foregroundColor(self.theme.onAccent).lineLimit(1).minimumScaleFactor(0.5)
                } else {
                    Image(systemName: "checkmark").font(.system(size: self.side * 0.5, weight: .bold)).foregroundColor(self.theme.onAccent)
                }
            } else {
                Circle().strokeBorder(self.theme.checkBorder, lineWidth: 1.5)
            }
        }
        .frame(width: self.side, height: self.side)
        .accessibilityHidden(true)
    }
}

/// "Start at 0:47", as the app has it for a video: a round check with grey text, off until it is asked for. The time opens
/// the line, so that any moment of any track can be chosen.
struct PlumaMusicMomentOption: View {
    static let rowHeight: CGFloat = 36.0
    static let lineHeight: CGFloat = 52.0

    @ObservedObject var moment: PlumaMusicMoment
    let theme: PlumaMusicTheme
    let strings: PresentationStrings
    var isCentered = true

    var body: some View {
        VStack(spacing: 0.0) {
            HStack(spacing: 8.0) {
                Button {
                    withAnimation(.easeInOut(duration: 0.2)) {
                        self.moment.toggle()
                    }
                } label: {
                    HStack(spacing: 8.0) {
                        PlumaMusicCheck(theme: self.theme, isOn: self.moment.seconds != nil, side: 18.0)
                        Text(self.strings.Pluma_Music_StartAt).font(.system(size: 13.0)).foregroundColor(self.theme.secondary).lineLimit(1)
                    }
                    .frame(height: PlumaMusicMomentOption.rowHeight)
                    .contentShape(Rectangle())
                }
                .accessibilityAddTraits(self.moment.seconds != nil ? [.isButton, .isSelected] : .isButton)
                Button {
                    withAnimation(.easeInOut(duration: 0.25)) {
                        self.moment.open()
                    }
                } label: {
                    HStack(spacing: 3.0) {
                        Text(plumaMusicDurationText(self.moment.shown)).font(.system(size: 13.0, weight: .medium).monospacedDigit())
                        Image(systemName: "chevron.down").font(.system(size: 8.0, weight: .bold)).rotationEffect(.degrees(self.moment.isOpen ? 180.0 : 0.0))
                    }
                    .foregroundColor(self.theme.accent)
                    .padding(.horizontal, 8.0)
                    .frame(height: 24.0)
                    .background(self.theme.accent.opacity(0.14), in: Capsule())
                    .frame(height: PlumaMusicMomentOption.rowHeight)
                    .contentShape(Rectangle())
                }
                .accessibilityLabel(Text(self.strings.Pluma_Music_SendFromMoment))
                .accessibilityValue(Text(plumaMusicDurationText(self.moment.shown)))
                if !self.isCentered {
                    Spacer(minLength: 0.0)
                }
            }
            if self.moment.isOpen {
                PlumaMusicMomentLine(moment: self.moment, theme: self.theme, strings: self.strings)
                .frame(height: PlumaMusicMomentOption.lineHeight, alignment: .top)
                .transition(.opacity)
            }
        }
        .buttonStyle(.plain)
    }
}

/// The option in the app's window "Share" (ShareScreen), in the place of upstream's "Start at" of a video.
public final class PlumaMusicMomentComponent: Component {
    let moment: PlumaMusicMoment
    let theme: PresentationTheme
    let strings: PresentationStrings
    let isOpen: Bool

    public init(moment: PlumaMusicMoment, theme: PresentationTheme, strings: PresentationStrings, sizeChanged: @escaping () -> Void) {
        self.moment = moment
        self.theme = theme
        self.strings = strings
        self.isOpen = moment.isOpen
        moment.sizeChanged = sizeChanged
    }

    public static func ==(lhs: PlumaMusicMomentComponent, rhs: PlumaMusicMomentComponent) -> Bool {
        return lhs.moment === rhs.moment && lhs.theme === rhs.theme && lhs.strings === rhs.strings && lhs.isOpen == rhs.isOpen
    }

    public final class View: UIView {
        private var hostingController: UIHostingController<PlumaMusicMomentOption>?

        func update(component: PlumaMusicMomentComponent, availableSize: CGSize) -> CGSize {
            let option = PlumaMusicMomentOption(moment: component.moment, theme: PlumaMusicTheme(component.theme), strings: component.strings)
            let hostingController: UIHostingController<PlumaMusicMomentOption>
            if let current = self.hostingController {
                hostingController = current
                hostingController.rootView = option
            } else {
                hostingController = UIHostingController(rootView: option)
                hostingController.view.backgroundColor = .clear
                self.hostingController = hostingController
                self.addSubview(hostingController.view)
            }
            let size = CGSize(width: availableSize.width, height: PlumaMusicMomentOption.rowHeight + (component.moment.isOpen ? PlumaMusicMomentOption.lineHeight : 0.0))
            hostingController.view.frame = CGRect(origin: CGPoint(), size: size)
            return size
        }
    }

    public func makeView() -> View {
        return View(frame: CGRect())
    }

    public func update(view: View, availableSize: CGSize, state: EmptyComponentState, environment: ComponentFlow.Environment<Empty>, transition: ComponentTransition) -> CGSize {
        return view.update(component: self, availableSize: availableSize)
    }
}

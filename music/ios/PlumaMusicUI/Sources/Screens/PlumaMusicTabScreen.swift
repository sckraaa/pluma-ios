import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import AccountContext
import PlumaMusicSupport

/// The Music tab: home and the library beside each other, the search over them. The pages are changed by a swipe and by
/// the bar at the side of the screen.
final class PlumaMusicTabScreen: PlumaMusicHostScreen, UIGestureRecognizerDelegate {
    private let search: PlumaMusicSearchModel
    private let pager = PlumaMusicPager()
    private let player: PlumaMusicNowPlaying
    private var pan: UIPanGestureRecognizer?

    public init(context: AccountContext) {
        self.search = PlumaMusicSearchModel(context: context)
        self.player = PlumaMusicNowPlaying(context: context)
        super.init(context: context, hasNavigationBar: false)
        let icon = UIImage(systemName: "music.note", withConfiguration: UIImage.SymbolConfiguration(pointSize: 21.0, weight: .medium))?.withRenderingMode(.alwaysTemplate)
        self.tabBarItem.image = icon
        self.tabBarItem.selectedImage = icon
    }

    required init(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override func presentationDataUpdated(_ presentationData: PresentationData) {
        self.title = presentationData.strings.Pluma_Music_Title
        self.tabBarItem.title = presentationData.strings.Pluma_Music_Title
    }

    override func makeContent() -> AnyView {
        return AnyView(PlumaMusicRoot(model: self.model, search: self.search, home: self.model.music.home, pager: self.pager, player: self.player))
    }

    override func displayNodeDidLoad() {
        super.displayNodeDidLoad()
        let pan = UIPanGestureRecognizer(target: self, action: #selector(self.panned(_:)))
        pan.delegate = self
        pan.maximumNumberOfTouches = 1
        self.displayNode.view.addGestureRecognizer(pan)
        self.pan = pan
    }

    override public func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        self.model.music.home.refreshIfNeeded()
    }

    // MARK: The swipe between the pages

    private var direction: CGFloat {
        return self.displayNode.view.effectiveUserInterfaceLayoutDirection == .rightToLeft ? 1.0 : -1.0
    }

    @objc private func panned(_ recognizer: UIPanGestureRecognizer) {
        let width = max(1.0, self.displayNode.view.bounds.width)
        let way = recognizer.translation(in: self.displayNode.view).x * self.direction / width
        switch recognizer.state {
        case .began, .changed:
            self.pager.drag(by: way)
        case .ended:
            self.pager.endDrag(velocity: recognizer.velocity(in: self.displayNode.view).x * self.direction / width)
        case .cancelled, .failed:
            self.pager.endDrag(velocity: 0.0)
        default:
            break
        }
    }

    /// The swipe between the tabs of the app goes on where the pages end: from the home to the tab before, from the library
    /// to the one after.
    override public func tabBarSwipeAllowedDirections(at point: CGPoint) -> InteractiveTransitionGestureRecognizerDirections {
        if self.pager.isSearching {
            return []
        }
        let isMirrored = self.direction > 0.0
        return (self.pager.page == .home) != isMirrored ? [.rightCenter] : [.leftCenter]
    }

    func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer, shouldReceive touch: UITouch) -> Bool {
        if self.pager.isSearching {
            return false
        }
        return !self.model.isOwnArea(touch.location(in: nil))
    }

    func gestureRecognizerShouldBegin(_ gestureRecognizer: UIGestureRecognizer) -> Bool {
        guard let pan = self.pan, gestureRecognizer === pan else {
            return true
        }
        let velocity = pan.velocity(in: self.displayNode.view)
        guard abs(velocity.x) > abs(velocity.y) * 1.2 else {
            return false
        }
        // There is nothing beyond the first page and the last one.
        let way = velocity.x * self.direction
        if self.pager.page == .home && way < 0.0 || self.pager.page == .library && way > 0.0 {
            return false
        }
        guard let view = self.displayNode.view.hitTest(pan.location(in: self.displayNode.view), with: nil) else {
            return true
        }
        return !plumaMusicScrollsSideways(view, inside: self.displayNode.view)
    }

    func gestureRecognizer(_ gestureRecognizer: UIGestureRecognizer, shouldBeRequiredToFailBy otherGestureRecognizer: UIGestureRecognizer) -> Bool {
        // The list waits for a moment to know where the finger goes; a shelf does not.
        guard gestureRecognizer === self.pan, let scrollView = otherGestureRecognizer.view as? UIScrollView else {
            return false
        }
        return scrollView.contentSize.width <= scrollView.bounds.width + 1.0
    }
}

/// Which page of the tab is shown, and how far it is on the way to the other one.
final class PlumaMusicPager: ObservableObject {
    enum Page: CGFloat {
        case home = 0.0
        case library = 1.0
    }

    static let animation = Animation.spring(response: 0.38, dampingFraction: 0.9)

    /// 0 is the home, 1 the library.
    @Published private(set) var progress: CGFloat = 0.0
    @Published private(set) var page: Page = .home
    @Published private(set) var isSearching = false
    /// The library is made when it is first looked at.
    @Published private(set) var isLibraryNeeded = false
    @Published private(set) var isScrolling = false

    private var scrollTimer: SwiftSignalKit.Timer?

    deinit {
        self.scrollTimer?.invalidate()
    }

    func drag(by way: CGFloat) {
        self.isLibraryNeeded = true
        self.progress = max(0.0, min(1.0, self.page.rawValue + way))
    }

    func endDrag(velocity: CGFloat) {
        var target: Page = self.progress > 0.5 ? .library : .home
        if abs(velocity) > 0.9 {
            target = velocity > 0.0 ? .library : .home
        }
        if target != self.page {
            PlumaMusicHaptic.tick()
        }
        self.select(target)
    }

    func select(_ page: Page) {
        self.isLibraryNeeded = true
        withAnimation(PlumaMusicPager.animation) {
            self.page = page
            self.progress = page.rawValue
        }
    }

    func setIsSearching(_ value: Bool) {
        if self.isSearching != value {
            withAnimation(.easeInOut(duration: 0.24)) {
                self.isSearching = value
            }
        }
    }

    /// A list moves under the finger: the bar at the side steps back for a while.
    func scrolled() {
        if !self.isScrolling {
            self.isScrolling = true
        }
        self.scrollTimer?.invalidate()
        let timer = SwiftSignalKit.Timer(timeout: 0.7, repeat: false, completion: { [weak self] in
            self?.isScrolling = false
        }, queue: .mainQueue())
        self.scrollTimer = timer
        timer.start()
    }
}

private struct PlumaMusicRoot: View {
    private static let barHeight: CGFloat = 60.0

    @Environment(\.layoutDirection) private var layoutDirection
    @ObservedObject var model: PlumaMusicScreenModel
    @ObservedObject var search: PlumaMusicSearchModel
    @ObservedObject var home: PlumaMusicHomeModel
    @ObservedObject var pager: PlumaMusicPager
    @ObservedObject var player: PlumaMusicNowPlaying
    @FocusState private var isFieldFocused: Bool

    /// One in the place of the other: nothing in the header moves up or down.
    private var header: some View {
        ZStack {
            HStack(spacing: 8.0) {
                ZStack(alignment: .leading) {
                    self.title(self.model.strings.Pluma_Music_Main, share: self.pager.progress, way: -1.0)
                    self.title(self.model.strings.Pluma_Music_Library, share: 1.0 - self.pager.progress, way: 1.0)
                }
                Spacer(minLength: 0.0)
                Button {
                    PlumaMusicHaptic.tap()
                    self.model.openProfile()
                } label: {
                    PlumaMusicAvatar(model: self.model, side: 44.0).frame(width: 44.0, height: 44.0).contentShape(Circle())
                }
                .buttonStyle(PlumaMusicPressStyle(scale: 0.92))
                .accessibilityLabel(Text(self.model.strings.Pluma_Music_MyProfile))
            }
            .opacity(self.pager.isSearching ? 0.0 : 1.0)
            .allowsHitTesting(!self.pager.isSearching)
            .accessibilityHidden(self.pager.isSearching)
            if self.pager.isSearching {
                PlumaMusicSearchField(search: self.search, isFocused: self.$isFieldFocused, close: {
                    self.isFieldFocused = false
                    self.search.setText("")
                    self.pager.setIsSearching(false)
                })
                .transition(.opacity)
                .onAppear {
                    self.isFieldFocused = true
                }
            }
        }
        .frame(height: 44.0)
        .padding(.leading, self.model.insets.left + PlumaMusicTheme.margin)
        .padding(.trailing, self.model.insets.right + PlumaMusicTheme.margin)
        .padding(.top, self.model.insets.top + 6.0)
        .padding(.bottom, 10.0)
        .background {
            // What scrolls under the header dissolves into the screen's colour a little below it.
            LinearGradient(stops: [
                .init(color: self.model.theme.background, location: 0.0),
                .init(color: self.model.theme.background.opacity(0.92), location: 0.7),
                .init(color: self.model.theme.background.opacity(0.0), location: 1.0)
            ], startPoint: .top, endPoint: .bottom)
            .padding(.bottom, -14.0)
            .allowsHitTesting(false)
        }
    }

    /// `share`: how far the page is gone.
    private func title(_ text: String, share: CGFloat, way: CGFloat) -> some View {
        Button {
            self.model.scrollToTop()
        } label: {
            Text(text).font(.system(size: 28.0, weight: .bold)).foregroundColor(self.model.theme.primary).lineLimit(1).minimumScaleFactor(0.7)
            .frame(height: 44.0)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .opacity(Double(max(0.0, 1.0 - share * 1.6)))
        .offset(x: 40.0 * share * way * (self.layoutDirection == .rightToLeft ? -1.0 : 1.0))
        .allowsHitTesting(share < 0.5)
        .accessibilityHidden(share >= 0.5)
        .accessibilityAddTraits(.isHeader)
    }

    private func pages(_ width: CGFloat) -> some View {
        HStack(spacing: 0.0) {
            // The first shelf's title has room over it already.
            PlumaMusicScroll(model: self.model, extraTop: PlumaMusicRoot.barHeight - 14.0, player: self.player, scrolled: self.pager.scrolled) {
                PlumaMusicHomeView(home: self.home)
            }
            .frame(width: width)
            .accessibilityHidden(self.pager.page != .home)
            Group {
                if self.pager.isLibraryNeeded {
                    PlumaMusicScroll(model: self.model, extraTop: PlumaMusicRoot.barHeight, player: self.player, scrolled: self.pager.scrolled) {
                        PlumaMusicLibraryView(model: self.model)
                    }
                } else {
                    Color.clear
                }
            }
            .frame(width: width)
            .accessibilityHidden(self.pager.page != .library)
        }
        .offset(x: width * self.pager.progress * (self.layoutDirection == .rightToLeft ? 1.0 : -1.0))
        .frame(width: width, alignment: .leading)
        .clipped()
    }

    var body: some View {
        ZStack(alignment: .top) {
            self.model.theme.background
            if self.model.size.width > 0.0 {
                self.pages(self.model.size.width)
                .opacity(self.pager.isSearching ? 0.0 : 1.0)
                .allowsHitTesting(!self.pager.isSearching)
                .accessibilityHidden(self.pager.isSearching)
            }
            if self.pager.isSearching {
                PlumaMusicScroll(model: self.model, extraTop: PlumaMusicRoot.barHeight, player: self.player) {
                    PlumaMusicSearchView(search: self.search, home: self.home, isFocused: self.$isFieldFocused)
                }
                .transition(.opacity)
            }
            self.header
            PlumaMusicSideBar(pager: self.pager, repeated: {
                self.model.scrollToTop()
            })
            .padding(.trailing, self.model.insets.right + 8.0)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .trailing)
            PlumaMusicMiniPlayer(player: self.player)
            .frame(maxHeight: .infinity, alignment: .bottom)
        }
    }
}

/// The signs of the two pages, drawn with a line as those of the Android app: a house, and records on a shelf of which the
/// last one leans on the others.
private struct PlumaMusicPageSign: Shape {
    let page: PlumaMusicPager.Page

    func path(in rect: CGRect) -> Path {
        func points(_ list: [(CGFloat, CGFloat)]) -> [CGPoint] {
            return list.map { CGPoint(x: rect.minX + rect.width * $0.0, y: rect.minY + rect.height * $0.1) }
        }
        var path = Path()
        switch self.page {
        case .home:
            path.addLines(points([(0.17, 0.44), (0.5, 0.15), (0.83, 0.44), (0.83, 0.83), (0.61, 0.83), (0.61, 0.58), (0.39, 0.58), (0.39, 0.83), (0.17, 0.83)]))
            path.closeSubpath()
        case .library:
            path.addLines(points([(0.2, 0.17), (0.2, 0.83)]))
            path.addLines(points([(0.41, 0.17), (0.41, 0.83)]))
            path.addLines(points([(0.61, 0.2), (0.84, 0.81)]))
        }
        return path
    }
}

/// The bar at the side of the screen, in the middle of it: the pages in a capsule and the search under it. A finger that
/// goes along it changes the pages as it goes; the search opens when it is let go there.
private struct PlumaMusicSideBar: View {
    private enum Place: Equatable {
        case page(PlumaMusicPager.Page)
        case search
    }

    private static let side: CGFloat = 48.0
    private static let inside: CGFloat = 4.0
    private static let gap: CGFloat = 10.0
    private static let cell: CGFloat = 40.0

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var pager: PlumaMusicPager
    let repeated: () -> Void

    @State private var place: Place?
    @State private var first: Place?

    private static var capsuleHeight: CGFloat {
        return PlumaMusicSideBar.cell * 2.0 + PlumaMusicSideBar.inside * 3.0
    }

    private func place(at y: CGFloat) -> Place {
        if y > PlumaMusicSideBar.capsuleHeight + PlumaMusicSideBar.gap * 0.5 {
            return .search
        }
        return .page(y < PlumaMusicSideBar.capsuleHeight * 0.5 ? .home : .library)
    }

    private func moved(to place: Place) {
        if self.place == place {
            return
        }
        let isFirst = self.place == nil
        withAnimation(.spring(response: 0.26, dampingFraction: 0.8)) {
            self.place = place
        }
        if isFirst {
            self.first = place
        }
        switch place {
        case let .page(page):
            if self.pager.page != page {
                PlumaMusicHaptic.tick()
                self.pager.select(page)
                // It is no second tap on the same page.
                self.first = nil
            } else if !isFirst {
                PlumaMusicHaptic.tick()
            }
        case .search:
            PlumaMusicHaptic.tick()
        }
    }

    private func ended() {
        let place = self.place
        let isRepeated = place == self.first
        withAnimation(.spring(response: 0.32, dampingFraction: 0.75)) {
            self.place = nil
        }
        self.first = nil
        if place == .search {
            self.pager.setIsSearching(true)
        } else if isRepeated {
            self.repeated()
        }
    }

    private func sign(_ page: PlumaMusicPager.Page, share: CGFloat) -> some View {
        PlumaMusicPageSign(page: page).stroke(style: StrokeStyle(lineWidth: 2.0, lineCap: .round, lineJoin: .round))
        .frame(width: 24.0, height: 24.0)
        .foregroundColor(share > 0.5 ? self.model.theme.accent : self.model.theme.primary)
        .frame(width: PlumaMusicSideBar.cell, height: PlumaMusicSideBar.cell)
    }

    private var capsule: some View {
        let progress = self.pager.progress
        let middle = 1.0 - abs(progress - 0.5) * 2.0
        return VStack(spacing: PlumaMusicSideBar.inside) {
            self.sign(.home, share: 1.0 - progress)
            self.sign(.library, share: progress)
        }
        .background(alignment: .top) {
            // The mark stretches on its way from one page to the other.
            Capsule().fill(self.model.theme.accent.opacity(0.16))
            .frame(width: PlumaMusicSideBar.cell, height: PlumaMusicSideBar.cell)
            .scaleEffect(x: 1.0 - 0.1 * middle, y: 1.0 + 0.22 * middle)
            .offset(y: progress * (PlumaMusicSideBar.cell + PlumaMusicSideBar.inside))
        }
        .padding(PlumaMusicSideBar.inside)
        .background(PlumaMusicGlass(isDark: self.model.theme.isDark))
    }

    var body: some View {
        let isSearchLit = self.place == .search
        VStack(spacing: PlumaMusicSideBar.gap) {
            self.capsule
            Image(systemName: "magnifyingglass").font(.system(size: 18.0, weight: .semibold))
            .foregroundColor(isSearchLit ? self.model.theme.accent : self.model.theme.primary)
            .frame(width: PlumaMusicSideBar.side, height: PlumaMusicSideBar.side)
            .background(PlumaMusicGlass(isDark: self.model.theme.isDark))
            .scaleEffect(isSearchLit ? 1.12 : 1.0)
        }
        .contentShape(Rectangle())
        .gesture(DragGesture(minimumDistance: 0.0, coordinateSpace: .local).onChanged { value in
            self.moved(to: self.place(at: value.location.y))
        }.onEnded { _ in
            self.ended()
        })
        .background {
            PlumaMusicOwnArea(name: "bar")
        }
        .scaleEffect(self.place != nil ? 1.08 : 1.0, anchor: .trailing)
        .opacity(self.pager.isSearching ? 0.0 : (self.pager.isScrolling && self.place == nil ? 0.55 : 1.0))
        .offset(x: self.pager.isSearching ? PlumaMusicSideBar.side + 20.0 : 0.0)
        .animation(.easeInOut(duration: 0.2), value: self.pager.isScrolling)
        .allowsHitTesting(!self.pager.isSearching)
        .accessibilityHidden(self.pager.isSearching)
        .accessibilityRepresentation {
            VStack {
                Button(self.model.strings.Pluma_Music_Main) {
                    self.pager.select(.home)
                }
                .accessibilityAddTraits(self.pager.page == .home ? .isSelected : [])
                Button(self.model.strings.Pluma_Music_Library) {
                    self.pager.select(.library)
                }
                .accessibilityAddTraits(self.pager.page == .library ? .isSelected : [])
                Button(self.model.strings.Common_Search) {
                    self.pager.setIsSearching(true)
                }
            }
        }
    }
}

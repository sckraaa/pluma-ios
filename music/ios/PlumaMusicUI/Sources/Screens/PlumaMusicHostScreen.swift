import Foundation
import SwiftUI
import UIKit
import Display
import AsyncDisplayKit
import SwiftSignalKit
import TelegramPresentationData
import AccountContext

/// Tells the screen where a view with swipes of its own is.
struct PlumaMusicOwnArea: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let name: String

    var body: some View {
        GeometryReader { geometry in
            let frame = geometry.frame(in: .global)
            Color.clear
            .onAppear {
                self.model.ownAreas[self.name] = frame
            }
            .onChange(of: frame) { frame in
                self.model.ownAreas[self.name] = frame
            }
            .onDisappear {
                self.model.ownAreas[self.name] = nil
            }
        }
        .allowsHitTesting(false)
    }
}

/// A screen of the app with a view of the section in it. The app's bars are the app's; the view gets the room they take
/// (PlumaMusicScreenModel.insets) and leaves it itself, so its content scrolls under them.
class PlumaMusicHostScreen: ViewController {
    let context: AccountContext
    let model: PlumaMusicScreenModel

    private let hostingController = UIHostingController<AnyView>(rootView: AnyView(EmptyView()))
    private var presentationDataDisposable: Disposable?

    init(context: AccountContext, hasNavigationBar: Bool) {
        self.context = context
        self.model = PlumaMusicScreenModel(context: context)
        let presentationData = context.sharedContext.currentPresentationData.with { $0 }
        super.init(navigationBarPresentationData: hasNavigationBar ? NavigationBarPresentationData(presentationData: presentationData) : nil)

        self.model.controller = self
        self.statusBar.statusBarStyle = presentationData.theme.rootController.statusBarStyle.style
        self.scrollToTop = { [weak self] in
            self?.model.scrollToTop()
        }
        self.presentationDataUpdated(presentationData)
        self.presentationDataDisposable = (context.sharedContext.presentationData
        |> deliverOnMainQueue).startStrict(next: { [weak self] presentationData in
            guard let self else {
                return
            }
            self.statusBar.statusBarStyle = presentationData.theme.rootController.statusBarStyle.style
            if hasNavigationBar {
                self.navigationBar?.updatePresentationData(NavigationBarPresentationData(presentationData: presentationData), transition: .immediate)
            }
            if self.isNodeLoaded {
                self.displayNode.backgroundColor = self.backgroundColor(presentationData.theme)
                self.updateInterfaceStyle(presentationData)
            }
            self.presentationDataUpdated(presentationData)
        })
    }

    required init(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        self.presentationDataDisposable?.dispose()
    }

    /// The view; its environment has the model.
    func makeContent() -> AnyView {
        return AnyView(EmptyView())
    }

    /// The texts of the bars.
    func presentationDataUpdated(_ presentationData: PresentationData) {
    }

    func backgroundColor(_ theme: PresentationTheme) -> UIColor {
        return theme.list.plainBackgroundColor
    }

    private func updateInterfaceStyle(_ presentationData: PresentationData) {
        // The menus and the keyboard of the section follow the app's theme, not the system's.
        self.hostingController.overrideUserInterfaceStyle = presentationData.theme.overallDarkAppearance ? .dark : .light
    }

    override func loadDisplayNode() {
        let presentationData = self.context.sharedContext.currentPresentationData.with { $0 }
        self.displayNode = ASDisplayNode()
        self.displayNode.backgroundColor = self.backgroundColor(presentationData.theme)

        self.updateInterfaceStyle(presentationData)
        self.hostingController.rootView = AnyView(PlumaMusicHostRoot(content: self.makeContent()).environmentObject(self.model).ignoresSafeArea())
        self.hostingController.view.backgroundColor = .clear
        self.addChild(self.hostingController)
        self.displayNode.view.addSubview(self.hostingController.view)
        self.hostingController.didMove(toParent: self)

        // A drag along a shelf is the shelf's; one from the screen's edge still goes back.
        self.displayNode.view.interactiveTransitionGestureRecognizerTest = { [weak self] point in
            guard let self else {
                return false
            }
            if self.model.isOwnArea(self.displayNode.view.convert(point, to: nil)) {
                return true
            }
            guard let view = self.displayNode.view.hitTest(point, with: nil) else {
                return false
            }
            return plumaMusicScrollsSideways(view, inside: self.displayNode.view)
        }
        self.displayNodeDidLoad()
    }

    override func containerLayoutUpdated(_ layout: ContainerViewLayout, transition: ContainedViewLayoutTransition) {
        super.containerLayoutUpdated(layout, transition: transition)

        let insets = layout.insets(options: [.statusBar, .input])
        var updated = PlumaMusicScreenModel.Insets()
        updated.top = self.navigationBar != nil ? self.navigationLayout(layout: layout).navigationFrame.maxY : insets.top
        updated.bottom = insets.bottom
        updated.left = layout.safeInsets.left
        updated.right = layout.safeInsets.right
        if self.model.insets != updated {
            self.model.insets = updated
        }
        if self.model.size != layout.size {
            self.model.size = layout.size
        }
        self.model.origin = self.displayNode.view.convert(CGPoint(), to: nil).y
        transition.updateFrame(view: self.hostingController.view, frame: CGRect(origin: CGPoint(), size: layout.size))
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        self.model.appeared()
    }
}

private struct PlumaMusicHostRoot: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let content: AnyView

    var body: some View {
        // The cursor, the selection and the controls of the system in the app's accent.
        self.content.tint(self.model.theme.accent)
    }
}

func plumaMusicScrollsSideways(_ view: UIView, inside root: UIView) -> Bool {
    var current: UIView? = view
    while let view = current, view !== root {
        if let scrollView = view as? UIScrollView, scrollView.isScrollEnabled, scrollView.contentSize.width > scrollView.bounds.width + 1.0 {
            return true
        }
        current = view.superview
    }
    return false
}

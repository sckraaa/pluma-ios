import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import AccountContext
import PlumaMusicSupport

/// The Music tab: home, the library and the search of the section, under a switch of its own.
final class PlumaMusicTabScreen: PlumaMusicHostScreen {
    private let search: PlumaMusicSearchModel

    public init(context: AccountContext) {
        self.search = PlumaMusicSearchModel(context: context)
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
        return AnyView(PlumaMusicRoot(model: self.model, search: self.search, home: self.model.music.home))
    }

    override public func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        self.model.music.home.refreshIfNeeded()
    }
}

private enum PlumaMusicPart {
    case home
    case library
    case search
}

private struct PlumaMusicRoot: View {
    private static let barHeight: CGFloat = 56.0

    @ObservedObject var model: PlumaMusicScreenModel
    @ObservedObject var search: PlumaMusicSearchModel
    @ObservedObject var home: PlumaMusicHomeModel
    @State private var part: PlumaMusicPart = .home

    private func pill(_ title: String, _ part: PlumaMusicPart) -> some View {
        let isSelected = self.part == part
        return Button {
            if isSelected {
                self.model.scrollToTop()
            } else {
                self.part = part
            }
        } label: {
            Text(title).font(.system(size: 15.0, weight: .semibold)).foregroundColor(isSelected ? self.model.theme.accent : self.model.theme.primary).lineLimit(1)
            .padding(.horizontal, 16.0)
            .frame(height: 36.0)
            .background {
                if isSelected {
                    Capsule().fill(self.model.theme.fill)
                }
            }
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? [.isButton, .isSelected] : .isButton)
    }

    private var bar: some View {
        HStack(spacing: 8.0) {
            HStack(spacing: 0.0) {
                self.pill(self.model.strings.Pluma_Music_Main, .home)
                self.pill(self.model.strings.Pluma_Music_Library, .library)
            }
            .padding(4.0)
            .background(PlumaMusicGlass(isDark: self.model.theme.isDark))
            Spacer(minLength: 0.0)
            Button {
                self.part = self.part == .search ? .home : .search
            } label: {
                Image(systemName: "magnifyingglass").font(.system(size: 17.0, weight: .semibold)).foregroundColor(self.part == .search ? self.model.theme.accent : self.model.theme.primary)
                .frame(width: 44.0, height: 44.0)
                .background(PlumaMusicGlass(isDark: self.model.theme.isDark))
                .contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text(self.model.strings.Common_Search))
            .accessibilityAddTraits(self.part == .search ? [.isButton, .isSelected] : .isButton)
            Button {
                self.model.openProfile()
            } label: {
                PlumaMusicAvatar(model: self.model, side: 44.0).frame(width: 44.0, height: 44.0).contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text(self.model.strings.Pluma_Music_MyProfile))
        }
        .padding(.leading, self.model.insets.left + PlumaMusicTheme.margin)
        .padding(.trailing, self.model.insets.right + PlumaMusicTheme.margin)
        .padding(.top, self.model.insets.top + 4.0)
        .padding(.bottom, 8.0)
        .background {
            // What scrolls under the bar dissolves into the screen's colour a little below it.
            LinearGradient(stops: [
                .init(color: self.model.theme.background, location: 0.0),
                .init(color: self.model.theme.background.opacity(0.92), location: 0.7),
                .init(color: self.model.theme.background.opacity(0.0), location: 1.0)
            ], startPoint: .top, endPoint: .bottom)
            .padding(.bottom, -18.0)
            .allowsHitTesting(false)
        }
    }

    var body: some View {
        ZStack(alignment: .top) {
            switch self.part {
            case .home:
                // The first shelf's title has room over it already.
                PlumaMusicScroll(model: self.model, extraTop: PlumaMusicRoot.barHeight - 14.0) {
                    PlumaMusicHomeView(home: self.home)
                }
            case .library:
                PlumaMusicScroll(model: self.model, extraTop: PlumaMusicRoot.barHeight) {
                    PlumaMusicLibraryView(model: self.model)
                }
            case .search:
                PlumaMusicScroll(model: self.model, extraTop: PlumaMusicRoot.barHeight) {
                    PlumaMusicSearchView(search: self.search, home: self.home)
                }
            }
            self.bar
        }
    }
}

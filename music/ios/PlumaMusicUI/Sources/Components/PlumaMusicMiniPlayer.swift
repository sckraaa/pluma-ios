import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramUIPreferences
import AccountContext
import UniversalMediaPlayer
import PeerMessagesMediaPlaylist
import PlumaMusicPlayback
import PlumaMusicSupport

/// What the app's music player has now, of the section or not: the section's bar over the tabs shows it, as the chat
/// list's panel does.
final class PlumaMusicNowPlaying: ObservableObject {
    struct Item {
        let state: SharedMediaPlayerItemPlaybackState
        let account: Account
        let title: String
        let performer: String
        /// The track of the section it is, with the catalog's cover.
        let track: PlumaMusicTrack?
        let isWaiting: Bool
        let isPlaying: Bool
    }

    @Published private(set) var item: Item?
    /// Where the account stopped listening: offered while nothing plays.
    @Published private(set) var place: PlumaMusicPlace?
    private let context: AccountContext
    private let music: PlumaMusicContext
    private var disposable: Disposable?
    private var placeDisposable: Disposable?

    init(context: AccountContext) {
        self.context = context
        self.music = PlumaMusicContext.get(context)
        self.disposable = (context.sharedContext.mediaManager.musicMediaPlayerState
        |> mapToSignal { value -> Signal<Item?, NoError> in
            guard let (account, stateOrLoading, type) = value, type == .music else {
                return .single(nil)
            }
            guard case let .state(state) = stateOrLoading else {
                // Between two tracks: what was there stays unless nothing comes.
                return .single(nil) |> delay(0.3, queue: .mainQueue())
            }
            guard case let .music(title, performer, _, _, _)? = state.item.displayData else {
                return .single(nil)
            }
            let isWaiting: Bool
            let isPlaying: Bool
            switch state.status.status {
            case .playing:
                (isWaiting, isPlaying) = (false, true)
            case .paused:
                (isWaiting, isPlaying) = (false, false)
            case let .buffering(_, whilePlaying, _, _):
                (isWaiting, isPlaying) = (whilePlaying, whilePlaying)
            }
            return .single(Item(state: state, account: account, title: title ?? "", performer: performer ?? "", track: plumaMusicTrack(of: state.item), isWaiting: isWaiting, isPlaying: isPlaying))
        }
        |> distinctUntilChanged(isEqual: { lhs, rhs in
            guard let lhs, let rhs else {
                return lhs == nil && rhs == nil
            }
            // Not the time, which changes all along.
            return arePlaylistItemsEqual(lhs.state.item, rhs.state.item) && lhs.state.playlistId.isEqual(to: rhs.state.playlistId) && lhs.isWaiting == rhs.isWaiting && lhs.isPlaying == rhs.isPlaying && lhs.state.order == rhs.state.order
        })
        |> deliverOnMainQueue).startStrict(next: { [weak self] item in
            self?.item = item
        })
        self.placeDisposable = (self.music.place.state
        |> distinctUntilChanged(isEqual: { lhs, rhs in
            // Not the second, which changes as the music plays.
            return lhs?.track == rhs?.track
        })
        |> deliverOnMainQueue).startStrict(next: { [weak self] place in
            self?.place = place?.track == nil ? nil : place
        })
        self.music.place.ask(isFree: { [weak self] in
            return self?.item == nil
        })
    }

    deinit {
        self.disposable?.dispose()
        self.placeDisposable?.dispose()
    }

    /// Whether the bar is there.
    var isShown: Bool {
        return self.item != nil || self.place != nil
    }

    func resume() {
        if let place = self.music.place.current {
            self.music.player.resume(place)
        }
    }

    func previous() {
        self.music.player.previousTrack()
    }

    func toggle() {
        self.context.sharedContext.mediaManager.playlistControl(.playback(.togglePlayPause), type: .music)
    }

    func next() {
        self.context.sharedContext.mediaManager.playlistControl(.next, type: .music)
    }

    /// The full player, as the panel over the chat list opens it (MediaPlaybackHeaderPanelComponent): the section's own for
    /// its tracks (PlumaMusic.makePlayer), the app's for any other music.
    func openPlayer(from controller: ViewController?) {
        guard let item = self.item, let controller, let id = item.state.item.id as? PeerMessagesMediaPlaylistItemId, let location = item.state.playlistLocation as? PeerMessagesPlaylistLocation else {
            return
        }
        let context = item.account.id == self.context.account.id ? self.context : self.context.sharedContext.makeTempAccountContext(account: item.account)
        var chatLocation: ChatLocation = .peer(id: id.messageId.peerId)
        if case let .messages(value, _, _) = location {
            chatLocation = value
        }
        let player = self.context.sharedContext.makeOverlayAudioPlayerController(context: context, chatLocation: chatLocation, type: .music, initialMessageId: id.messageId, initialOrder: item.state.order, playlistLocation: location, parentNavigationController: controller.navigationController as? NavigationController)
        player.navigationPresentation = .flatModal
        controller.view.window?.endEditing(true)
        controller.push(player)
    }
}

/// The bar of the player over the tabs. A swipe along it changes the track: to the right the one before, to the left the
/// next one. With nothing in the player it offers to go on where the person stopped.
struct PlumaMusicMiniPlayer: View {
    static let height: CGFloat = 56.0

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var player: PlumaMusicNowPlaying

    @State private var drag: CGFloat = 0.0
    @State private var isTurning = false
    @State private var width: CGFloat = 1.0

    /// The cover and the names of what is shown.
    @ViewBuilder private func label(title: String, performer: String, track: PlumaMusicTrack?, item: PlumaMusicNowPlaying.Item?) -> some View {
        let theme = self.model.theme
        HStack(spacing: 10.0) {
            if let track {
                PlumaMusicCover(track: track, side: 36.0, radius: PlumaMusicTheme.pictureRadius)
            } else if let item {
                PlumaMusicPlayerArt(model: self.model, item: item.state.item, side: 36.0, radius: PlumaMusicTheme.pictureRadius).frame(width: 36.0, height: 36.0)
            }
            VStack(alignment: .leading, spacing: 1.0) {
                PlumaMusicLine(text: title, font: theme.font(15.0, .semibold), color: theme.primary)
                Text(performer).font(theme.font(13.0)).foregroundColor(theme.secondary).lineLimit(1)
            }
            Spacer(minLength: 0.0)
        }
        .padding(.leading, 12.0)
        .frame(maxHeight: .infinity)
        .offset(x: self.drag)
        .opacity(1.0 - min(1.0, Double(abs(self.drag)) / Double(max(120.0, self.width * 0.5))))
        .contentShape(Rectangle())
    }

    private func button(_ symbol: String, size: CGFloat, _ title: String, action: @escaping () -> Void) -> some View {
        Button {
            PlumaMusicHaptic.tap()
            action()
        } label: {
            Image(systemName: symbol).font(.system(size: size)).foregroundColor(self.model.theme.primary)
            .frame(width: 44.0, height: PlumaMusicMiniPlayer.height)
            .contentShape(Rectangle())
        }
        .buttonStyle(PlumaMusicPressStyle())
        .accessibilityLabel(Text(title))
    }

    private var swipe: some Gesture {
        DragGesture(minimumDistance: 12.0)
        .onChanged { value in
            if self.isTurning || abs(value.translation.width) < abs(value.translation.height) && self.drag == 0.0 {
                return
            }
            self.drag = value.translation.width
        }
        .onEnded { value in
            if self.isTurning {
                return
            }
            let isFar = abs(self.drag) > self.width * 0.25
            let isFast = abs(value.predictedEndTranslation.width) > self.width * 0.6 && abs(self.drag) > 20.0
            guard isFar || isFast else {
                withAnimation(.spring(response: 0.35, dampingFraction: 0.85)) {
                    self.drag = 0.0
                }
                return
            }
            self.turn(isBack: self.drag > 0.0)
        }
    }

    private func turn(isBack: Bool) {
        let way = max(120.0, self.width * 0.5) * (isBack ? 1.0 : -1.0)
        self.isTurning = true
        PlumaMusicHaptic.tap()
        withAnimation(.easeIn(duration: 0.13)) {
            self.drag = way
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.13) {
            if isBack {
                self.player.previous()
            } else {
                self.player.next()
            }
            self.drag = -way
            DispatchQueue.main.async {
                withAnimation(.spring(response: 0.38, dampingFraction: 0.86)) {
                    self.drag = 0.0
                }
                self.isTurning = false
            }
        }
    }

    @ViewBuilder private func content(_ item: PlumaMusicNowPlaying.Item) -> some View {
        let strings = self.model.strings
        HStack(spacing: 0.0) {
            // Not a button: that would take the end of a swipe for a tap.
            self.label(title: item.title, performer: item.performer, track: item.track, item: item)
            .onTapGesture {
                self.player.openPlayer(from: self.model.controller)
            }
            .gesture(self.swipe)
            .clipped()
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Text("\(item.title), \(item.performer)"))
            .accessibilityAddTraits(.isButton)
            .accessibilityAction {
                self.player.openPlayer(from: self.model.controller)
            }
            .accessibilityAction(named: Text(strings.VoiceOver_Media_PreviousTrack)) {
                self.player.previous()
            }

            ZStack {
                if item.isWaiting {
                    Button {
                        self.player.toggle()
                    } label: {
                        ProgressView().progressViewStyle(.circular).frame(width: 44.0, height: PlumaMusicMiniPlayer.height).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text(strings.VoiceOver_Media_PlaybackPause))
                } else {
                    self.button(item.isPlaying ? "pause.fill" : "play.fill", size: 20.0, item.isPlaying ? strings.VoiceOver_Media_PlaybackPause : strings.VoiceOver_Media_PlaybackPlay) {
                        self.player.toggle()
                    }
                }
            }
            self.button("forward.fill", size: 18.0, strings.VoiceOver_Media_NextTrack) {
                self.player.next()
            }
            .padding(.trailing, 8.0)
        }
    }

    @ViewBuilder private func offer(_ track: PlumaMusicTrack) -> some View {
        HStack(spacing: 0.0) {
            Button {
                PlumaMusicHaptic.tap()
                self.player.resume()
            } label: {
                self.label(title: track.title, performer: track.performer, track: track, item: nil)
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Text("\(track.title), \(track.performer)"))
            .accessibilityAddTraits(.isButton)
            self.button("play.fill", size: 20.0, self.model.strings.VoiceOver_Media_PlaybackPlay) {
                self.player.resume()
            }
            .padding(.trailing, 8.0)
        }
    }

    var body: some View {
        ZStack {
            if self.player.isShown {
                ZStack {
                    if let item = self.player.item {
                        self.content(item)
                    } else if let track = self.player.place?.track {
                        self.offer(track)
                    }
                }
                .frame(height: PlumaMusicMiniPlayer.height)
                .frame(maxWidth: 500.0)
                .background {
                    GeometryReader { geometry in
                        PlumaMusicGlass(isDark: self.model.theme.isDark)
                        .onAppear {
                            self.width = geometry.size.width
                        }
                        .onChange(of: geometry.size.width) { value in
                            self.width = value
                        }
                    }
                }
                .clipShape(Capsule())
                .background {
                    PlumaMusicOwnArea(name: "player")
                }
                .padding(.leading, self.model.insets.left + PlumaMusicTheme.margin)
                .padding(.trailing, self.model.insets.right + PlumaMusicTheme.margin)
                .padding(.bottom, max(8.0, self.model.insets.bottom + 8.0))
                .transition(.move(edge: .bottom).combined(with: .opacity))
            }
        }
        .animation(.spring(response: 0.4, dampingFraction: 0.86), value: self.player.isShown)
    }
}

/// A button that gives under the finger.
struct PlumaMusicPressStyle: ButtonStyle {
    var scale: CGFloat = 0.86

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
        .scaleEffect(configuration.isPressed ? self.scale : 1.0)
        .animation(.spring(response: 0.25, dampingFraction: 0.75), value: configuration.isPressed)
    }
}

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
    private let context: AccountContext
    private var disposable: Disposable?

    init(context: AccountContext) {
        self.context = context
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
    }

    deinit {
        self.disposable?.dispose()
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

/// The bar of the player over the tabs.
struct PlumaMusicMiniPlayer: View {
    static let height: CGFloat = 56.0

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var player: PlumaMusicNowPlaying

    var body: some View {
        if let item = self.player.item {
            let strings = self.model.strings
            HStack(spacing: 0.0) {
                Button {
                    self.player.openPlayer(from: self.model.controller)
                } label: {
                    HStack(spacing: 10.0) {
                        if let track = item.track {
                            PlumaMusicCover(image: track.cover, kind: .track, side: 36.0, radius: PlumaMusicTheme.pictureRadius)
                        } else {
                            PlumaMusicPlayerArt(model: self.model, item: item.state.item, side: 36.0, radius: PlumaMusicTheme.pictureRadius).frame(width: 36.0, height: 36.0)
                        }
                        VStack(alignment: .leading, spacing: 1.0) {
                            Text(item.title).font(self.model.theme.font(15.0, .semibold)).foregroundColor(self.model.theme.primary).lineLimit(1)
                            Text(item.isWaiting ? strings.Pluma_Music_Preparing : item.performer).font(self.model.theme.font(13.0)).foregroundColor(self.model.theme.secondary).lineLimit(1)
                        }
                        Spacer(minLength: 0.0)
                    }
                    .padding(.leading, 12.0)
                    .frame(maxHeight: .infinity)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(Text("\(item.title), \(item.performer)"))
                .accessibilityValue(Text(item.isWaiting ? strings.Pluma_Music_Preparing : ""))
                .accessibilityAddTraits(.isButton)

                Button {
                    self.player.toggle()
                } label: {
                    ZStack {
                        if item.isWaiting {
                            ProgressView().progressViewStyle(.circular)
                        } else {
                            Image(systemName: item.isPlaying ? "pause.fill" : "play.fill").font(.system(size: 20.0)).foregroundColor(self.model.theme.primary)
                        }
                    }
                    .frame(width: 44.0, height: PlumaMusicMiniPlayer.height)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text(item.isPlaying ? strings.VoiceOver_Media_PlaybackPause : strings.VoiceOver_Media_PlaybackPlay))

                Button {
                    self.player.next()
                } label: {
                    Image(systemName: "forward.fill").font(.system(size: 18.0)).foregroundColor(self.model.theme.primary)
                    .frame(width: 44.0, height: PlumaMusicMiniPlayer.height)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .padding(.trailing, 8.0)
                .accessibilityLabel(Text(strings.VoiceOver_Media_NextTrack))
            }
            .frame(height: PlumaMusicMiniPlayer.height)
            .frame(maxWidth: 500.0)
            .background(PlumaMusicGlass(isDark: self.model.theme.isDark))
            .padding(.leading, self.model.insets.left + PlumaMusicTheme.margin)
            .padding(.trailing, self.model.insets.right + PlumaMusicTheme.margin)
            .padding(.bottom, max(8.0, self.model.insets.bottom + 8.0))
        }
    }
}

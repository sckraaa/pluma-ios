import Foundation
import SwiftUI
import UIKit
import AVKit
import MediaPlayer
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import TelegramUIPreferences
import AccountContext
import UniversalMediaPlayer
import PlumaMusicPlayback
import PlumaMusicSupport

/// The full player over the app's own music player: the cover, the words sung with the music, the queue, the clip. It
/// stands where the app's big player does, for the tracks of the section.
final class PlumaMusicPlayerScreen: PlumaMusicHostScreen, OverlayAudioPlayerController {
    private let playerModel: PlumaMusicPlayerModel
    private weak var parentNavigationController: NavigationController?

    init(context: AccountContext, parentNavigationController: NavigationController?) {
        self.playerModel = PlumaMusicPlayerModel(context: context)
        self.parentNavigationController = parentNavigationController
        super.init(context: context, hasNavigationBar: false)
        self.model.openPage = { [weak self] page in
            guard let self else {
                return
            }
            let navigationController = self.parentNavigationController ?? self.navigationController as? NavigationController
            let context = self.context
            self.dismiss(completion: {
                navigationController?.pushViewController(PlumaMusicPageScreen(context: context, page: page))
            })
        }
        self.playerModel.closed = { [weak self] in
            self?.dismiss()
        }
        self.playerModel.clipFailed = { [weak self] in
            if let self {
                self.model.toast(self.model.strings.Pluma_Music_ClipUnavailable, isDone: false)
            }
        }
    }

    required init(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    /// A card that is pulled down; those who open the app's big player ask for a flat screen, which that one animates
    /// itself.
    override var navigationPresentation: ViewControllerNavigationPresentation {
        get {
            return .modal
        }
        set {
        }
    }

    override func makeContent() -> AnyView {
        return AnyView(PlumaMusicPlayerView(player: self.playerModel, openClip: { [weak self] file in
            self?.openClip(file)
        }, share: { [weak self] in
            self?.share()
        }))
    }

    private func share() {
        guard let item = self.playerModel.item else {
            return
        }
        if let track = item.track {
            self.model.share(TelegramMediaPlumaTrack(track: track, startTimestamp: nil))
        } else if let messageId = item.messageId {
            let _ = (self.context.engine.data.get(TelegramEngine.EngineData.Item.Messages.Message(id: messageId))
            |> deliverOnMainQueue).startStandalone(next: { [weak self] message in
                if let message {
                    self?.model.share(subject: .messages([message._asMessage()]))
                }
            })
        }
    }

    /// The clip is a video of Pluma's own, seen in the app's viewer of videos.
    private func openClip(_ file: TelegramMediaFile) {
        let messageId = EngineMessage.Id(peerId: self.context.account.peerId, namespace: Namespaces.Message.Local, id: Int32.max - 1)
        let message = EngineRawMessage(stableId: 0, stableVersion: 0, id: messageId, globallyUniqueId: nil, groupingKey: nil, groupInfo: nil, threadId: nil, timestamp: 0, flags: [], tags: [], globalTags: [], localTags: [], customTags: [], forwardInfo: nil, author: nil, text: "", attributes: [], media: [file], peers: EngineSimpleDictionary(), associatedMessages: EngineSimpleDictionary(), associatedMessageIds: [], associatedMedia: [:], associatedThreadInfo: nil, associatedStories: [:])
        let _ = self.context.sharedContext.openChatMessage(OpenChatMessageParams(context: self.context, chatLocation: nil, chatFilterTag: nil, chatLocationContextHolder: nil, message: message, standalone: true, copyProtected: true, reverseMessageGalleryOrder: false, navigationController: self.navigationController as? NavigationController, dismissInput: {
        }, present: { [weak self] controller, arguments, _ in
            self?.present(controller, in: .window(.root), with: arguments)
        }, transitionNode: { _, _, _ in
            return nil
        }, addToTransitionSurface: { _ in
        }, openUrl: { _ in
        }, openPeer: { _, _ in
        }, callPeer: { _, _ in
        }, openConferenceCall: { _ in
        }, enqueueMessage: { _ in
        }, sendSticker: nil, sendEmoji: nil, setupTemporaryHiddenMedia: { _, _, _ in
        }, chatAvatarHiddenMedia: { _, _ in
        }))
    }
}

private struct PlumaMusicPlayerView: View {
    private static let side: CGFloat = 28.0
    private static let spring = Animation.spring(response: 0.45, dampingFraction: 0.86)

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var player: PlumaMusicPlayerModel
    let openClip: (TelegramMediaFile) -> Void
    let share: () -> Void

    @State private var dragged: Double?
    @Namespace private var art

    private var ink: Color {
        return self.model.theme.isDark ? .white : .black
    }

    private var inverse: Color {
        return self.model.theme.isDark ? .black : .white
    }

    private var isPlaying: Bool {
        return self.player.status?.isPlayingOrWaiting ?? false
    }

    var body: some View {
        ZStack(alignment: .top) {
            if let item = self.player.item {
                PlumaMusicPlayerBackdrop(item: item)
                self.content(item)
                Capsule().fill(self.ink.opacity(0.25)).frame(width: 36.0, height: 5.0).padding(.top, 6.0).accessibilityHidden(true)
                self.forwardButton
            } else {
                self.model.theme.background
            }
        }
        .environment(\.colorScheme, self.model.theme.isDark ? .dark : .light)
    }

    private func content(_ item: PlumaMusicPlayerModel.Item) -> some View {
        let isCover = self.player.pane == .cover
        // A low screen (a small phone, a split view) keeps what it is for: the cover and the buttons.
        let isLow = self.model.size.height < 640.0
        return VStack(spacing: 0.0) {
            if isCover {
                self.cover(item)
                self.titleRow(item, isCompact: false).padding(.top, 4.0)
            } else {
                self.titleRow(item, isCompact: true)
                Group {
                    if self.player.pane == .lyrics {
                        PlumaMusicLyricsView(player: self.player, ink: self.ink)
                    } else {
                        PlumaMusicQueueView(player: self.player, ink: self.ink, inverse: self.inverse)
                    }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .transition(.opacity)
            }
            self.scrubber(item).padding(.top, isCover ? 14.0 : 6.0)
            self.transport.padding(.top, isCover && !isLow ? 12.0 : 4.0)
            if isCover && !isLow {
                HStack(spacing: 12.0) {
                    Image(systemName: "speaker.fill").font(.system(size: 12.0))
                    PlumaMusicVolume(color: UIColor(self.ink.opacity(0.8))).frame(height: 30.0)
                    Image(systemName: "speaker.wave.3.fill").font(.system(size: 12.0))
                }
                .foregroundColor(self.ink.opacity(0.55))
                .padding(.horizontal, PlumaMusicPlayerView.side)
                .padding(.top, 14.0)
                .transition(.opacity)
            }
            self.bottomRow(item).padding(.top, isLow ? 4.0 : 14.0)
        }
        .frame(maxWidth: 560.0)
        .padding(.top, 50.0)
        .padding(.bottom, max(12.0, self.model.insets.bottom))
        .padding(.leading, self.model.insets.left)
        .padding(.trailing, self.model.insets.right)
        .frame(maxWidth: .infinity)
    }

    private var forwardButton: some View {
        HStack {
            Spacer()
            Button(action: self.share) {
                Image(systemName: "arrowshape.turn.up.right.fill").font(.system(size: 16.0, weight: .semibold)).foregroundColor(self.ink)
                .frame(width: 40.0, height: 40.0)
                .background(self.ink.opacity(0.16), in: Circle())
                .contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text(self.model.strings.Conversation_ContextMenuForward))
        }
        .padding(.top, 14.0)
        .padding(.trailing, self.model.insets.right + 20.0)
    }

    // MARK: The cover and the names

    @ViewBuilder private func picture(_ item: PlumaMusicPlayerModel.Item, side: CGFloat, radius: CGFloat) -> some View {
        if let track = item.track {
            PlumaMusicCover(image: track.cover, kind: .track, side: side, radius: radius)
        } else {
            PlumaMusicPlayerArt(model: self.model, item: item.playlistItem, side: side, radius: radius).frame(width: side, height: side).id(item.key)
        }
    }

    private func cover(_ item: PlumaMusicPlayerModel.Item) -> some View {
        GeometryReader { geometry in
            let side = max(1.0, floor(min(geometry.size.width - PlumaMusicPlayerView.side * 2.0, geometry.size.height - 24.0)))
            self.picture(item, side: side, radius: PlumaMusicTheme.cardRadius)
            .shadow(color: .black.opacity(0.35), radius: 28.0, y: 16.0)
            .scaleEffect(self.isPlaying ? 1.0 : 0.8)
            .animation(.spring(response: 0.5, dampingFraction: 0.7), value: self.isPlaying)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    private func titleRow(_ item: PlumaMusicPlayerModel.Item, isCompact: Bool) -> some View {
        let strings = self.model.strings
        return HStack(spacing: 12.0) {
            if isCompact {
                Button {
                    withAnimation(PlumaMusicPlayerView.spring) {
                        self.player.pane = .cover
                    }
                } label: {
                    self.picture(item, side: 60.0, radius: PlumaMusicTheme.pictureRadius).shadow(color: .black.opacity(0.25), radius: 8.0, y: 4.0)
                }
                .accessibilityLabel(Text(strings.Common_Back))
            }
            VStack(alignment: .leading, spacing: isCompact ? 1.0 : 2.0) {
                HStack(spacing: 6.0) {
                    Text(item.title).font(.system(size: isCompact ? 16.0 : 21.0, weight: .semibold)).foregroundColor(self.ink).lineLimit(1)
                    if item.track?.isExplicit ?? false {
                        Image(systemName: "e.square.fill").font(.system(size: 13.0)).foregroundColor(self.ink.opacity(0.6)).accessibilityLabel(Text(strings.Pluma_Music_Explicit))
                    }
                }
                Text(self.player.isWaiting ? strings.Pluma_Music_Preparing : item.performer).font(.system(size: isCompact ? 15.0 : 20.0)).foregroundColor(self.ink.opacity(0.7)).lineLimit(1)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8.0)
            if let track = item.track {
                let isSaved = self.model.saved.contains(.track(track.id))
                Button {
                    self.model.toggleSaved(.track(track.id))
                } label: {
                    self.roundSymbol(isSaved ? "heart.fill" : "heart")
                }
                .accessibilityLabel(Text(isSaved ? strings.Pluma_Music_RemoveFromLibrary : strings.Pluma_Music_AddToLibrary))
                Menu {
                    PlumaMusicTrackMenu(track: track)
                } label: {
                    self.roundSymbol("ellipsis")
                }
                .accessibilityLabel(Text(strings.Common_More))
            }
        }
        .buttonStyle(.plain)
        .padding(.leading, PlumaMusicPlayerView.side)
        .padding(.trailing, PlumaMusicPlayerView.side)
        .frame(height: isCompact ? 64.0 : 56.0)
    }

    private func roundSymbol(_ name: String) -> some View {
        Image(systemName: name).font(.system(size: 15.0, weight: .bold)).foregroundColor(self.ink)
        .frame(width: 32.0, height: 32.0)
        .background(self.ink.opacity(0.16), in: Circle())
        .contentShape(Circle())
    }

    // MARK: The line and the buttons

    private func scrubber(_ item: PlumaMusicPlayerModel.Item) -> some View {
        TimelineView(.periodic(from: Date(), by: 0.25)) { _ in
            let status = self.player.status
            let duration = max(1.0, (status?.duration).flatMap { $0 > 0.0 ? $0 : nil } ?? Double(item.track?.duration ?? 1))
            let position = self.dragged.flatMap { $0 * duration } ?? status?.position() ?? 0.0
            VStack(spacing: 0.0) {
                PlumaMusicSlider(value: position / duration, ink: self.ink, changed: { value, isFinal in
                    if isFinal {
                        self.player.seek(to: value * duration)
                        // The player says where it is a moment later; the line does not jump back meanwhile.
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                            self.dragged = nil
                        }
                    }
                    self.dragged = value
                }, accessibilityLabel: self.model.strings.VoiceOver_Media_PlaybackPlay, accessibilityValue: plumaMusicDurationText(Int32(position)))
                HStack {
                    Text(plumaMusicDurationText(Int32(position)))
                    Spacer()
                    Text("-" + plumaMusicDurationText(Int32(max(0.0, duration - position))))
                }
                .font(.system(size: 12.0, weight: .semibold).monospacedDigit())
                .foregroundColor(self.ink.opacity(self.dragged != nil ? 0.95 : 0.5))
                .environment(\.layoutDirection, .leftToRight)
                .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, PlumaMusicPlayerView.side)
    }

    private var transport: some View {
        let strings = self.model.strings
        return HStack(spacing: 0.0) {
            Spacer()
            Button {
                self.player.previous()
            } label: {
                Image(systemName: "backward.fill").font(.system(size: 30.0)).frame(width: 64.0, height: 64.0)
            }
            .accessibilityLabel(Text(strings.VoiceOver_Media_PreviousTrack))
            Spacer()
            Button {
                self.player.toggle()
            } label: {
                ZStack {
                    if self.player.isWaiting && self.isPlaying {
                        ProgressView().progressViewStyle(CircularProgressViewStyle(tint: self.ink)).scaleEffect(1.6)
                    } else {
                        Image(systemName: self.isPlaying ? "pause.fill" : "play.fill").font(.system(size: 46.0))
                    }
                }
                .frame(width: 72.0, height: 64.0)
            }
            .accessibilityLabel(Text(self.isPlaying ? strings.VoiceOver_Media_PlaybackPause : strings.VoiceOver_Media_PlaybackPlay))
            Spacer()
            Button {
                self.player.next()
            } label: {
                Image(systemName: "forward.fill").font(.system(size: 30.0)).frame(width: 64.0, height: 64.0)
            }
            .accessibilityLabel(Text(strings.VoiceOver_Media_NextTrack))
            Spacer()
        }
        .foregroundColor(self.ink)
        .buttonStyle(PlumaMusicTransportStyle(ink: self.ink))
        .environment(\.layoutDirection, .leftToRight)
    }

    private func bottomRow(_ item: PlumaMusicPlayerModel.Item) -> some View {
        let strings = self.model.strings
        return HStack(spacing: 0.0) {
            if item.track != nil {
                self.paneButton(.lyrics, "quote.bubble", strings.Pluma_Music_Lyrics)
                Spacer(minLength: 0.0)
            }
            if item.track?.hasClip ?? false {
                Button {
                    self.player.openClip(self.openClip)
                } label: {
                    ZStack {
                        if self.player.isPreparingClip {
                            ProgressView().progressViewStyle(CircularProgressViewStyle(tint: self.ink))
                        } else {
                            self.bottomSymbol("play.rectangle")
                        }
                    }
                    .frame(width: 46.0, height: 36.0)
                    .contentShape(Rectangle())
                }
                .accessibilityLabel(Text(self.player.isPreparingClip ? strings.Pluma_Music_ClipPreparing : strings.Pluma_Music_Clip))
                Spacer(minLength: 0.0)
            }
            PlumaMusicRoutePicker(color: UIColor(self.ink.opacity(0.65))).frame(width: 46.0, height: 36.0)
            Spacer(minLength: 0.0)
            if let track = item.track {
                PlumaMusicDownloadButton(status: self.model.offline.status(trackId: track.id), color: self.ink.opacity(0.65), readyColor: self.ink, action: {
                    self.model.toggleDownload(track)
                })
                Spacer(minLength: 0.0)
            }
            self.paneButton(.queue, "list.bullet", strings.Pluma_Music_UpNext)
        }
        .buttonStyle(.plain)
        .padding(.horizontal, PlumaMusicPlayerView.side + 4.0)
        .overlay(alignment: .top) {
            if self.player.isPreparingClip {
                Text(strings.Pluma_Music_ClipPreparing).font(.system(size: 13.0, weight: .medium)).foregroundColor(self.ink)
                .padding(.horizontal, 12.0)
                .frame(height: 28.0)
                .background(.ultraThinMaterial, in: Capsule())
                .offset(y: -34.0)
                .transition(.opacity)
                .accessibilityHidden(true)
            }
        }
    }

    private func bottomSymbol(_ name: String) -> some View {
        Image(systemName: name).font(.system(size: 19.0, weight: .semibold)).foregroundColor(self.ink.opacity(0.65)).frame(width: 46.0, height: 36.0).contentShape(Rectangle())
    }

    private func paneButton(_ pane: PlumaMusicPlayerModel.Pane, _ symbol: String, _ title: String) -> some View {
        let isOn = self.player.pane == pane
        return Button {
            withAnimation(PlumaMusicPlayerView.spring) {
                self.player.pane = isOn ? .cover : pane
            }
        } label: {
            Image(systemName: symbol).font(.system(size: 19.0, weight: .semibold))
            .foregroundColor(isOn ? self.inverse.opacity(0.85) : self.ink.opacity(0.65))
            .frame(width: 46.0, height: 36.0)
            .background(isOn ? self.ink.opacity(0.9) : Color.clear, in: RoundedRectangle(cornerRadius: 9.0, style: .continuous))
            .contentShape(Rectangle())
        }
        .accessibilityLabel(Text(title))
        .accessibilityAddTraits(isOn ? [.isButton, .isSelected] : .isButton)
    }
}

/// The press of a transport button: it shrinks and a soft circle shows behind it.
private struct PlumaMusicTransportStyle: ButtonStyle {
    let ink: Color

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
        .background(Circle().fill(self.ink.opacity(configuration.isPressed ? 0.14 : 0.0)))
        .scaleEffect(configuration.isPressed ? 0.86 : 1.0)
        .animation(.spring(response: 0.25, dampingFraction: 0.8), value: configuration.isPressed)
        .contentShape(Rectangle())
    }
}

/// The colours of the cover behind the player: dimmed for white text in the dark theme, washed out for black text in the
/// light one.
private struct PlumaMusicPlayerBackdrop: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let item: PlumaMusicPlayerModel.Item

    var body: some View {
        GeometryReader { geometry in
            let side = max(geometry.size.width, geometry.size.height) * 1.2
            ZStack {
                (self.model.theme.isDark ? Color(rgb: 0x1C1C1D) : Color.white)
                if let cover = self.item.track?.cover {
                    // A small picture is enough for a blur.
                    PlumaMusicCover(image: cover, kind: .track, side: 96.0, radius: 0.0, isPlain: true)
                    .scaleEffect(side / 96.0)
                    .blur(radius: 60.0, opaque: true)
                }
                (self.model.theme.isDark ? Color.black.opacity(0.5) : Color.white.opacity(0.62))
            }
            .frame(width: geometry.size.width, height: geometry.size.height)
            .clipped()
        }
        .animation(.easeInOut(duration: 0.6), value: self.item.track?.cover?.imageId)
        .ignoresSafeArea()
        .accessibilityHidden(true)
    }
}

/// The words, sung with the music when they have times: the line that is sung is bright and stands at the third of the
/// screen, a tap on a line goes to it.
private struct PlumaMusicLyricsView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var player: PlumaMusicPlayerModel
    let ink: Color
    /// The person scrolls the words: they are left alone for a while.
    @State private var scrolledTime: Double = 0.0

    var body: some View {
        switch self.player.lyrics {
        case .loading:
            ProgressView().progressViewStyle(CircularProgressViewStyle(tint: self.ink)).frame(maxWidth: .infinity, maxHeight: .infinity)
        case .failed:
            VStack(spacing: 12.0) {
                self.notice(self.model.strings.Pluma_Music_LoadFailed)
                Button {
                    self.player.loadLyricsIfNeeded(retry: true)
                } label: {
                    Text(self.model.strings.Pluma_Music_Retry).font(.system(size: 17.0, weight: .semibold)).foregroundColor(self.ink).padding(.horizontal, 20.0).frame(height: 40.0).background(self.ink.opacity(0.16), in: Capsule())
                }
                .buttonStyle(.plain)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        case let .ready(lyrics):
            if lyrics.lines.isEmpty {
                VStack(spacing: 12.0) {
                    Image(systemName: "quote.bubble").font(.system(size: 36.0)).foregroundColor(self.ink.opacity(0.5)).accessibilityHidden(true)
                    self.notice(self.model.strings.Pluma_Music_NoLyrics)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                self.text(lyrics)
            }
        }
    }

    private func notice(_ text: String) -> some View {
        Text(text).font(.system(size: 17.0)).foregroundColor(self.ink.opacity(0.7)).multilineTextAlignment(.center).padding(.horizontal, 40.0)
    }

    private func text(_ lyrics: PlumaMusicLyrics) -> some View {
        let focus = UnitPoint(x: 0.0, y: 0.3)
        let current = self.player.lyricsLine
        return ScrollViewReader { proxy in
            ScrollView(showsIndicators: false) {
                VStack(alignment: .leading, spacing: lyrics.isSynced ? 18.0 : 8.0) {
                    ForEach(Array(lyrics.lines.enumerated()), id: \.offset) { index, line in
                        if lyrics.isSynced {
                            Button {
                                if let time = line.time {
                                    self.scrolledTime = 0.0
                                    self.player.seek(to: time)
                                }
                            } label: {
                                Text(line.text.isEmpty ? "♪" : line.text)
                                .font(.system(size: 28.0, weight: .bold))
                                .foregroundColor(self.ink.opacity(index == current ? 1.0 : 0.35))
                                .multilineTextAlignment(.leading)
                                .scaleEffect(index == current ? 1.0 : 0.97, anchor: .leading)
                                .frame(maxWidth: .infinity, alignment: .leading)
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                            .accessibilityAddTraits(index == current ? .isSelected : [])
                            .id(index)
                        } else {
                            Text(line.text).font(.system(size: 20.0, weight: .semibold)).foregroundColor(self.ink.opacity(0.9)).frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }
                }
                .padding(.horizontal, 28.0)
                .padding(.top, 28.0)
                .padding(.bottom, 80.0)
                .animation(.easeInOut(duration: 0.35), value: current)
            }
            .simultaneousGesture(DragGesture(minimumDistance: 8.0).onChanged { _ in
                self.scrolledTime = CACurrentMediaTime()
            })
            .onChange(of: current) { line in
                if let line, CACurrentMediaTime() - self.scrolledTime > 4.0 {
                    withAnimation(.easeInOut(duration: 0.5)) {
                        proxy.scrollTo(line, anchor: focus)
                    }
                }
            }
            .onAppear {
                if let current {
                    proxy.scrollTo(current, anchor: focus)
                }
            }
        }
        .mask(PlumaMusicEdgeFade())
    }
}

/// Fades the top and the bottom of a scrolling pane into the backdrop.
private struct PlumaMusicEdgeFade: View {
    var body: some View {
        LinearGradient(stops: [
            .init(color: .clear, location: 0.0),
            .init(color: .black, location: 0.05),
            .init(color: .black, location: 0.93),
            .init(color: .clear, location: 1.0)
        ], startPoint: .top, endPoint: .bottom)
    }
}

/// What plays next. The section's own queue can be changed; a chat's music goes as its messages do.
private struct PlumaMusicQueueView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var player: PlumaMusicPlayerModel
    let ink: Color
    let inverse: Color

    private func toggle(_ symbol: String, isOn: Bool, _ title: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol).font(.system(size: 15.0, weight: .bold))
            .foregroundColor(isOn ? self.inverse.opacity(0.85) : self.ink.opacity(0.8))
            .frame(width: 46.0, height: 32.0)
            .background(isOn ? self.ink.opacity(0.9) : self.ink.opacity(0.16), in: RoundedRectangle(cornerRadius: 9.0, style: .continuous))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(title))
        .accessibilityAddTraits(isOn ? [.isButton, .isSelected] : .isButton)
    }

    private var footer: String? {
        let strings = self.model.strings
        if !self.player.isQueueEditable {
            return self.player.queue.isEmpty && self.player.order != .random ? strings.Pluma_Music_QueueEmpty : nil
        }
        if self.player.looping != .none {
            return nil
        }
        return self.player.goesOnAlike ? strings.Pluma_Music_AutoplayText : strings.Pluma_Music_QueueStops
    }

    var body: some View {
        let strings = self.model.strings
        VStack(spacing: 0.0) {
            HStack(spacing: 8.0) {
                Text(strings.Pluma_Music_UpNext).font(.system(size: 20.0, weight: .bold)).foregroundColor(self.ink).lineLimit(1).minimumScaleFactor(0.7).accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8.0)
                self.toggle("shuffle", isOn: self.player.order == .random, strings.Pluma_Music_Shuffle) {
                    self.player.toggleShuffle()
                }
                self.toggle(self.player.looping == .item ? "repeat.1" : "repeat", isOn: self.player.looping != .none, strings.Pluma_Music_Repeat) {
                    self.player.switchLooping()
                }
                if self.player.isQueueEditable {
                    self.toggle("infinity", isOn: self.player.goesOnAlike, strings.Pluma_Music_Autoplay) {
                        self.player.toggleGoesOnAlike()
                    }
                }
            }
            .padding(.horizontal, 28.0)
            .padding(.top, 14.0)
            .padding(.bottom, 8.0)
            List {
                ForEach(self.player.queue) { row in
                    self.row(row)
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets(top: 0.0, leading: 28.0, bottom: 0.0, trailing: 16.0))
                    .moveDisabled(!self.player.isQueueEditable)
                }
                .onMove { source, destination in
                    if let from = source.first {
                        self.player.moveInQueue(from: from, to: destination)
                    }
                }
                if let footer = self.footer {
                    Text(footer).font(.system(size: 13.0)).foregroundColor(self.ink.opacity(0.6))
                    .padding(.vertical, 14.0)
                    .listRowBackground(Color.clear)
                    .listRowSeparatorHidden()
                    .listRowInsets(EdgeInsets(top: 0.0, leading: 28.0, bottom: 24.0, trailing: 12.0))
                }
            }
            .listStyle(.plain)
            .plumaClearListBackground()
            .environment(\.editMode, .constant(self.player.isQueueEditable ? .active : .inactive))
            // The list puts the handles at its very edge; the player's own margin is wider.
            .padding(.trailing, 16.0)
            .mask(PlumaMusicEdgeFade())
        }
    }

    private func row(_ row: PlumaMusicPlayerModel.QueueRow) -> some View {
        HStack(spacing: 12.0) {
            PlumaMusicCover(image: row.cover, kind: .track, side: 44.0, radius: PlumaMusicTheme.pictureRadius)
            VStack(alignment: .leading, spacing: 1.0) {
                Text(row.title).font(.system(size: 16.0)).foregroundColor(self.ink).lineLimit(1)
                Text(row.performer).font(.system(size: 14.0)).foregroundColor(self.ink.opacity(0.6)).lineLimit(1)
            }
            Spacer(minLength: 0.0)
        }
        .frame(height: 56.0)
        .contentShape(Rectangle())
        .onTapGesture {
            self.player.play(row)
        }
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isButton)
        .contextMenu {
            if self.player.isQueueEditable {
                Button(role: .destructive) {
                    withAnimation {
                        self.player.removeFromQueue(row)
                    }
                } label: {
                    Label(self.model.strings.Pluma_Music_RemoveFromQueue, systemImage: "minus.circle")
                }
            }
            if let track = row.track {
                PlumaMusicTrackMenu(track: track)
            }
        }
    }
}

private extension View {
    @ViewBuilder func plumaClearListBackground() -> some View {
        if #available(iOS 16.0, *) {
            self.scrollContentBackground(.hidden)
        } else {
            self
        }
    }

    func listRowSeparatorHidden() -> some View {
        return self.listRowSeparator(.hidden)
    }
}

/// The device's own volume.
private struct PlumaMusicVolume: UIViewRepresentable {
    let color: UIColor

    func makeUIView(context: Context) -> MPVolumeView {
        let view = MPVolumeView(frame: CGRect())
        // The route has a button of its own in the row below.
        view.setValue(false, forKey: "showsRouteButton")
        view.setVolumeThumbImage(UIImage(), for: .normal)
        return view
    }

    func updateUIView(_ view: MPVolumeView, context: Context) {
        view.tintColor = self.color
    }
}

/// The system's list of speakers and headphones.
private struct PlumaMusicRoutePicker: UIViewRepresentable {
    let color: UIColor

    func makeUIView(context: Context) -> AVRoutePickerView {
        let view = AVRoutePickerView(frame: CGRect())
        view.prioritizesVideoDevices = false
        return view
    }

    func updateUIView(_ view: AVRoutePickerView, context: Context) {
        view.tintColor = self.color
        view.activeTintColor = self.color
    }
}

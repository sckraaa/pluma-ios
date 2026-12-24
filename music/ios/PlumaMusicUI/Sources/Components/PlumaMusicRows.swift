import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import PlumaMusicSupport

/// A screen's content that scrolls under the app's bars, with the player's bar over it.
struct PlumaMusicScroll<Content: View>: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var player: PlumaMusicNowPlaying
    private let extraTop: CGFloat
    private let hasBar: Bool
    private let scrolled: (() -> Void)?
    private let content: Content

    /// `player`: the screen has one bar of the player for several of these, and shows it itself.
    init(model: PlumaMusicScreenModel, extraTop: CGFloat = 0.0, player: PlumaMusicNowPlaying? = nil, scrolled: (() -> Void)? = nil, @ViewBuilder content: () -> Content) {
        self._player = StateObject(wrappedValue: player ?? PlumaMusicNowPlaying(context: model.context))
        self.extraTop = extraTop
        self.hasBar = player == nil
        self.scrolled = scrolled
        self.content = content()
    }

    private static var top: String {
        return "top"
    }

    var body: some View {
        ZStack(alignment: .bottom) {
            ScrollViewReader { proxy in
                ScrollView {
                    VStack(alignment: .leading, spacing: 0.0) {
                        Color.clear.frame(height: self.model.insets.top + self.extraTop).id(PlumaMusicScroll.top)
                        self.content
                        Color.clear.frame(height: self.model.insets.bottom + 24.0 + (self.player.isShown ? PlumaMusicMiniPlayer.height + 8.0 : 0.0))
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.leading, self.model.insets.left)
                    .padding(.trailing, self.model.insets.right)
                    .background {
                        if let scrolled = self.scrolled {
                            GeometryReader { geometry in
                                Color.clear.onChange(of: geometry.frame(in: .global).minY) { _ in
                                    scrolled()
                                }
                            }
                        }
                    }
                }
                .onChange(of: self.model.scrollToTopToken) { _ in
                    withAnimation {
                        proxy.scrollTo(PlumaMusicScroll.top, anchor: .top)
                    }
                }
            }
            if self.hasBar {
                PlumaMusicMiniPlayer(player: self.player)
            }
        }
        .background(self.model.theme.background)
    }
}

/// The title of a shelf. With an action the whole of it opens the rest.
struct PlumaMusicShelfHeader: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let title: String
    var action: (() -> Void)?

    private var label: some View {
        HStack(alignment: .firstTextBaseline, spacing: 5.0) {
            Text(self.title).font(self.model.theme.font(22.0, .bold)).foregroundColor(self.model.theme.primary).lineLimit(1).minimumScaleFactor(0.7)
            if self.action != nil {
                Image(systemName: "chevron.right").font(.system(size: 15.0, weight: .bold)).foregroundColor(self.model.theme.secondary)
            }
            Spacer(minLength: 0.0)
        }
        .contentShape(Rectangle())
    }

    var body: some View {
        Group {
            if let action = self.action {
                Button(action: action) {
                    self.label
                }
                .buttonStyle(.plain)
            } else {
                self.label
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isHeader)
        .padding(.horizontal, PlumaMusicTheme.margin)
        .padding(.top, 28.0)
        .padding(.bottom, 10.0)
    }
}

/// A row of cards that scrolls sideways from edge to edge.
struct PlumaMusicShelf<Content: View>: View {
    var spacing: CGFloat = PlumaMusicTheme.shelfSpacing
    @ViewBuilder let content: () -> Content

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            LazyHStack(alignment: .top, spacing: self.spacing, content: self.content)
            .padding(.horizontal, PlumaMusicTheme.margin)
        }
        // The page takes height from its shelves when a lazy one turns out higher than it was thought to be: the last
        // row of a chart was cut.
        .fixedSize(horizontal: false, vertical: true)
    }
}

/// A picture with a title and a line under it, in a shelf or a grid.
struct PlumaMusicCard<Picture: View>: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let title: String
    let subtitle: String
    var width: CGFloat = PlumaMusicTheme.card
    var isCentered = false
    let action: () -> Void
    @ViewBuilder let picture: () -> Picture

    var body: some View {
        Button(action: self.action) {
            VStack(alignment: self.isCentered ? .center : .leading, spacing: 1.0) {
                self.picture()
                Text(self.title).font(self.model.theme.font(15.0)).foregroundColor(self.model.theme.primary).lineLimit(1).padding(.top, 5.0)
                if !self.subtitle.isEmpty {
                    Text(self.subtitle).font(self.model.theme.font(15.0)).foregroundColor(self.model.theme.secondary).lineLimit(1)
                }
            }
            .frame(width: self.width, alignment: self.isCentered ? .center : .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
    }
}

extension PlumaMusicCard where Picture == PlumaMusicCover {
    init(album: PlumaMusicAlbum, subtitle: String? = nil, width: CGFloat = PlumaMusicTheme.card, model: PlumaMusicScreenModel) {
        self.init(title: album.title, subtitle: subtitle ?? album.performer, width: width, action: { [weak model] in
            model?.open(.album(album))
        }, picture: {
            PlumaMusicCover(image: album.cover, kind: .album, side: width)
        })
    }

    init(playlist: PlumaMusicPlaylist, width: CGFloat = PlumaMusicTheme.card, model: PlumaMusicScreenModel) {
        self.init(title: playlist.title, subtitle: model.strings.Pluma_Music_Playlist, width: width, action: { [weak model] in
            model?.open(.playlist(playlist, isSaved: true))
        }, picture: {
            PlumaMusicCover(image: playlist.cover, kind: .playlist, side: width)
        })
    }

    init(artist: PlumaMusicArtist, width: CGFloat = 130.0, model: PlumaMusicScreenModel) {
        self.init(title: artist.name, subtitle: "", width: width, isCentered: true, action: { [weak model] in
            model?.open(.artist(id: artist.id, name: artist.name))
        }, picture: {
            PlumaMusicCover(image: artist.photo, kind: .artist, side: width)
        })
    }
}

/// The actions of a track.
struct PlumaMusicTrackMenu: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let track: PlumaMusicTrack
    /// Takes the track out of the list it is shown in, when that is the person's own playlist.
    var remove: (() -> Void)?

    var body: some View {
        let strings = self.model.strings
        let model = self.model
        let track = self.track
        let isSaved = model.saved.contains(.track(track.id))
        if !track.isUnavailable {
            Button {
                model.playNext([track])
            } label: {
                Label(strings.Pluma_Music_PlayNext, systemImage: "text.insert")
            }
            Button {
                model.addToQueue([track])
            } label: {
                Label(strings.Pluma_Music_AddToQueue, systemImage: "text.append")
            }
        }
        Button {
            model.toggleSaved(.track(track.id))
        } label: {
            Label(isSaved ? strings.Pluma_Music_RemoveFromLibrary : strings.Pluma_Music_AddToLibrary, systemImage: isSaved ? "heart.slash" : "heart")
        }
        Button {
            model.addToPlaylist([track])
        } label: {
            Label(strings.Pluma_Music_AddToPlaylist, systemImage: "music.note.list")
        }
        let download = model.offline.status(trackId: track.id)
        if !track.isUnavailable || download != nil {
            Button {
                model.toggleDownload(track)
            } label: {
                Label(model.downloadTitle(download), systemImage: download.flatMap { $0.isReady ? "trash" : ($0.isFailed ? nil : "xmark") } ?? "arrow.down.circle")
            }
        }
        Button {
            model.share(TelegramMediaPlumaTrack(track: track, startTimestamp: nil))
        } label: {
            Label(strings.Pluma_Music_SendToChat, systemImage: "arrowshape.turn.up.right")
        }
        if let remove = self.remove {
            Button(role: .destructive, action: remove) {
                Label(strings.Pluma_Music_RemoveFromPlaylist, systemImage: "minus.circle")
            }
        }
        Divider()
        if !track.isUnavailable {
            Button {
                model.playRadio(.track(track.id), first: track)
            } label: {
                Label(strings.Pluma_Music_StartRadio, systemImage: "dot.radiowaves.left.and.right")
            }
        }
        if track.albumId != nil {
            Button {
                model.open(.albumOfTrack(track))
            } label: {
                Label(strings.Pluma_Music_OpenAlbum, systemImage: "square.stack")
            }
        }
        if let artistId = track.artistId {
            Button {
                model.open(.artist(id: artistId, name: track.performer))
            } label: {
                Label(strings.Pluma_Music_OpenArtist, systemImage: "music.mic")
            }
        }
    }
}

/// A row of a track: a tap plays the list from it, the menu has the rest.
struct PlumaMusicTrackRow: View {
    enum Lead {
        case cover
        /// The number alone, on the page of an album.
        case number(Int)
        /// The cover and the place in a chart.
        case place(Int)
    }

    @EnvironmentObject private var model: PlumaMusicScreenModel
    let track: PlumaMusicTrack
    var lead: Lead = .cover
    var isLast = false
    var margin: CGFloat = PlumaMusicTheme.margin
    var remove: (() -> Void)?
    let action: () -> Void

    private var phase: PlumaMusicPlayer.Phase? {
        guard let playback = self.model.playback, playback.trackId == self.track.id else {
            return nil
        }
        return playback.phase
    }

    private var textLeading: CGFloat {
        switch self.lead {
        case .cover:
            return self.margin + 60.0
        case .number:
            return self.margin + 36.0
        case .place:
            return self.margin + 92.0
        }
    }

    private var isNumbered: Bool {
        if case .number = self.lead {
            return true
        }
        return false
    }

    @ViewBuilder private func indicator(_ phase: PlumaMusicPlayer.Phase, color: Color) -> some View {
        switch phase {
        case .waiting:
            ProgressView().progressViewStyle(CircularProgressViewStyle(tint: color))
        case .playing:
            Image(systemName: "speaker.wave.2.fill").font(.system(size: 15.0, weight: .semibold)).foregroundColor(color)
        case .paused:
            Image(systemName: "pause.fill").font(.system(size: 15.0, weight: .semibold)).foregroundColor(color)
        }
    }

    @ViewBuilder private var leadView: some View {
        let theme = self.model.theme
        switch self.lead {
        case let .number(number):
            ZStack {
                if let phase = self.phase {
                    self.indicator(phase, color: theme.accent)
                } else {
                    Text("\(number)").font(theme.font(17.0)).monospacedDigit().foregroundColor(theme.secondary).lineLimit(1).minimumScaleFactor(0.6)
                }
            }
            .frame(width: 26.0)
            .padding(.trailing, 10.0)
        case .cover, .place:
            ZStack {
                PlumaMusicCover(track: self.track, side: 48.0, radius: PlumaMusicTheme.pictureRadius)
                if let phase = self.phase {
                    RoundedRectangle(cornerRadius: PlumaMusicTheme.pictureRadius, style: .continuous).fill(Color.black.opacity(0.55)).frame(width: 48.0, height: 48.0)
                    self.indicator(phase, color: .white)
                }
            }
            .padding(.trailing, 12.0)
            if case let .place(place) = self.lead {
                Text("\(place)").font(theme.font(17.0, .semibold)).monospacedDigit().foregroundColor(theme.primary).lineLimit(1).minimumScaleFactor(0.6).frame(width: 26.0, alignment: .leading).padding(.trailing, 6.0)
            }
        }
    }

    private var accessibilityText: String {
        let strings = self.model.strings
        var parts: [String] = []
        switch self.lead {
        case .cover:
            break
        case let .number(number), let .place(number):
            parts.append("\(number)")
        }
        parts.append(self.track.title)
        parts.append(self.track.performer)
        if self.track.isExplicit {
            parts.append(strings.Pluma_Music_Explicit)
        }
        if self.track.isUnavailable {
            parts.append(strings.Pluma_Music_TrackUnavailable)
        }
        if self.model.saved.contains(.track(self.track.id)) {
            parts.append(strings.Pluma_Music_AddedToLibrary)
        }
        return parts.joined(separator: ", ")
    }

    var body: some View {
        let theme = self.model.theme
        HStack(spacing: 0.0) {
            Button(action: self.action) {
                HStack(spacing: 0.0) {
                    self.leadView
                    VStack(alignment: .leading, spacing: 1.0) {
                        HStack(spacing: 5.0) {
                            PlumaMusicLine(text: self.track.title, font: theme.font(17.0), color: self.phase != nil ? theme.accent : theme.primary, isGliding: self.phase != nil)
                            if self.track.isExplicit {
                                Image(systemName: "e.square.fill").font(.system(size: 13.0)).foregroundColor(theme.secondary)
                            }
                        }
                        if !self.isNumbered {
                            Text(self.track.performer).font(theme.font(15.0)).foregroundColor(theme.secondary).lineLimit(1)
                        }
                    }
                    Spacer(minLength: 8.0)
                    if let download = self.model.offline.status(trackId: self.track.id) {
                        PlumaMusicDownloadSymbol(status: download, color: theme.secondary, readyColor: theme.secondary, size: 13.0).padding(.trailing, 4.0)
                    }
                    if self.model.saved.contains(.track(self.track.id)) {
                        Image(systemName: "heart.fill").font(.system(size: 12.0)).foregroundColor(theme.accent)
                    }
                    if self.isNumbered, self.track.duration > 0 {
                        Text(plumaMusicDurationText(self.track.duration)).font(theme.font(15.0)).monospacedDigit().foregroundColor(theme.secondary).padding(.leading, 8.0)
                    }
                }
                .padding(.leading, self.margin)
                .frame(minHeight: theme.height(self.isNumbered ? 50.0 : 60.0))
                .contentShape(Rectangle())
                .opacity(self.track.isUnavailable ? 0.4 : 1.0)
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Text(self.accessibilityText))
            .accessibilityAddTraits(self.phase != nil ? [.isButton, .isSelected] : .isButton)
            Menu {
                PlumaMusicTrackMenu(track: self.track, remove: self.remove)
            } label: {
                Image(systemName: "ellipsis").font(.system(size: 17.0, weight: .semibold)).foregroundColor(theme.primary).frame(width: 40.0, height: 44.0).contentShape(Rectangle())
            }
            .accessibilityLabel(Text(self.model.strings.Common_More))
            .padding(.trailing, max(0.0, self.margin - 11.0))
        }
        .overlay(alignment: .bottom) {
            if !self.isLast {
                PlumaMusicHairline().padding(.leading, self.textLeading)
            }
        }
        .contextMenu {
            PlumaMusicTrackMenu(track: self.track, remove: self.remove)
        }
    }
}

/// A row of an album, an artist or a playlist.
struct PlumaMusicEntityRow: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let title: String
    let subtitle: String
    let image: TelegramMediaImage?
    let kind: PlumaMusicCoverKind
    var isLast = false
    let action: () -> Void

    var body: some View {
        Button(action: self.action) {
            HStack(spacing: 12.0) {
                PlumaMusicCover(image: self.image, kind: self.kind, side: 48.0, radius: PlumaMusicTheme.pictureRadius)
                VStack(alignment: .leading, spacing: 1.0) {
                    Text(self.title).font(self.model.theme.font(17.0)).foregroundColor(self.model.theme.primary).lineLimit(1)
                    if !self.subtitle.isEmpty {
                        Text(self.subtitle).font(self.model.theme.font(15.0)).foregroundColor(self.model.theme.secondary).lineLimit(1)
                    }
                }
                Spacer(minLength: 8.0)
                Image(systemName: "chevron.right").font(.system(size: 14.0, weight: .semibold)).foregroundColor(self.model.theme.tertiary)
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
            .frame(minHeight: self.model.theme.height(64.0))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .overlay(alignment: .bottom) {
            if !self.isLast {
                PlumaMusicHairline().padding(.leading, PlumaMusicTheme.margin + 60.0)
            }
        }
    }
}

/// "Play" and "Shuffle" over a list of tracks.
struct PlumaMusicPlayButtons: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let play: (_ shuffled: Bool) -> Void

    private func button(_ title: String, _ symbol: String, shuffled: Bool) -> some View {
        Button {
            self.play(shuffled)
        } label: {
            Label(title, systemImage: symbol)
            .font(self.model.theme.font(17.0, .semibold))
            .lineLimit(1)
            .minimumScaleFactor(0.7)
            .foregroundColor(self.model.theme.accent)
            .frame(maxWidth: .infinity)
            .frame(height: 50.0)
            .background(self.model.theme.fill, in: RoundedRectangle(cornerRadius: 12.0, style: .continuous))
        }
        .buttonStyle(.plain)
    }

    var body: some View {
        HStack(spacing: 16.0) {
            self.button(self.model.strings.Pluma_Music_Listen, "play.fill", shuffled: false)
            self.button(self.model.strings.Pluma_Music_Shuffle, "shuffle", shuffled: true)
        }
        .padding(.horizontal, PlumaMusicTheme.margin)
    }
}

/// Nothing to show, and why.
struct PlumaMusicNotice: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let symbol: String
    let title: String
    var text: String = ""
    var action: (title: String, perform: () -> Void)?

    var body: some View {
        VStack(spacing: 8.0) {
            Image(systemName: self.symbol).font(.system(size: 40.0)).foregroundColor(self.model.theme.secondary).accessibilityHidden(true)
            Text(self.title).font(self.model.theme.font(20.0, .semibold)).foregroundColor(self.model.theme.primary).multilineTextAlignment(.center)
            if !self.text.isEmpty {
                Text(self.text).font(self.model.theme.font(15.0)).foregroundColor(self.model.theme.secondary).multilineTextAlignment(.center)
            }
            if let action = self.action {
                Button(action: action.perform) {
                    Text(action.title).font(self.model.theme.font(17.0, .semibold)).foregroundColor(self.model.theme.onAccent).padding(.horizontal, 22.0).frame(height: 44.0).background(self.model.theme.accent, in: Capsule())
                }
                .buttonStyle(.plain)
                .padding(.top, 10.0)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.top, 80.0)
        .padding(.horizontal, 40.0)
    }
}

extension PlumaMusicNotice {
    /// The section does not answer.
    init(error: PlumaMusicError, model: PlumaMusicScreenModel, retry: @escaping () -> Void) {
        self.init(symbol: "wifi.exclamationmark", title: model.errorText(error), action: (model.strings.Pluma_Music_Retry, retry))
    }
}

/// What is shown while an answer is awaited, when it failed, and when it is there.
struct PlumaMusicLoading<Value: Equatable, Content: View>: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let state: PlumaMusicLoad<Value>
    var skeleton: PlumaMusicSkeleton.Kind = .rows
    let retry: () -> Void
    @ViewBuilder let content: (Value) -> Content

    var body: some View {
        ZStack(alignment: .top) {
            self.current
        }
        .animation(.easeOut(duration: 0.25), value: self.stage)
    }

    private var stage: Int {
        switch self.state {
        case .loading:
            return 0
        case .failed:
            return 1
        case .ready:
            return 2
        }
    }

    @ViewBuilder private var current: some View {
        switch self.state {
        case .loading:
            if self.model.isOffline {
                // The answer comes when there is a network again; what is on the device plays without it.
                let strings = self.model.strings
                PlumaMusicNotice(symbol: "wifi.slash", title: strings.Pluma_Music_OfflineTitle, text: strings.Pluma_Music_OfflineText, action: self.model.offline.tracks.isEmpty ? nil : (strings.Pluma_Music_Downloaded, {
                    self.model.open(.downloads)
                }))
            } else {
                PlumaMusicSkeleton(kind: self.skeleton)
            }
        case let .failed(error):
            PlumaMusicNotice(error: error, model: self.model, retry: self.retry)
        case let .ready(value):
            VStack(alignment: .leading, spacing: 0.0) {
                self.content(value)
            }
            .transition(.opacity)
        }
    }
}

/// The end of a list that is read by pages: it asks for the next one when it comes near the screen.
struct PlumaMusicListEnd: View {
    @ObservedObject var list: PlumaMusicList
    /// Changes with every page, so that a page that ends still on the screen asks again.
    let loaded: Int

    var body: some View {
        ZStack {
            if self.list.isLoadingMore {
                ProgressView().progressViewStyle(.circular)
            }
        }
        .frame(maxWidth: .infinity)
        .frame(height: 44.0)
        .id(self.loaded)
        .onAppear {
            self.list.loadMore()
        }
    }
}

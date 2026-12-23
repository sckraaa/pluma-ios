import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import TelegramStringFormatting
import AccountContext
import PlumaMusicSupport

/// A page of the section over its root, under the app's own navigation bar.
final class PlumaMusicPageScreen: PlumaMusicHostScreen {
    private let page: PlumaMusicPage
    private var history: PlumaMusicList?
    private let actionDisposable = MetaDisposable()

    init(context: AccountContext, page: PlumaMusicPage) {
        self.page = page
        super.init(context: context, hasNavigationBar: true)
        if case .history = page {
            let requests = context.engine.plumaMusic
            self.history = PlumaMusicList(fetch: { offset in
                return requests.history(offset: offset, limit: PlumaMusicList.pageSize)
            })
            self.navigationItem.rightBarButtonItem = UIBarButtonItem(title: self.model.strings.WebSearch_RecentSectionClear, style: .plain, target: self, action: #selector(self.clearHistoryPressed))
            self.navigationItem.rightBarButtonItem?.accessibilityLabel = self.model.strings.Pluma_Music_ClearHistory
        }
    }

    required init(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        self.actionDisposable.dispose()
    }

    override func presentationDataUpdated(_ presentationData: PresentationData) {
        let strings = presentationData.strings
        switch self.page {
        case .album, .albumOfTrack, .artist, .playlist, .mix, .downloads, .history, .liked:
            // The name stands large on the page, and comes to the bar when it has scrolled away (PlumaMusicBarTitle).
            break
        case let .tracks(title, _), let .albums(title, _):
            self.title = title
        case let .chart(_, kind):
            self.title = plumaMusicKindTitle(kind, strings: strings)
        case .libraryTracks:
            self.title = strings.Pluma_Music_Tracks
        case .libraryAlbums:
            self.title = strings.Pluma_Music_Albums
        case .libraryArtists:
            self.title = strings.Pluma_Music_Artists
        case .libraryPlaylists:
            self.title = strings.Pluma_Music_Playlists
        case .transfer:
            self.title = strings.Pluma_Music_Transfer
        }
    }

    override func makeContent() -> AnyView {
        let model = self.model
        switch self.page {
        case let .album(album):
            return self.scroll(PlumaMusicAlbumView(model: model, id: album.id, known: album))
        case let .albumOfTrack(track):
            return self.scroll(PlumaMusicAlbumView(model: model, id: track.albumId ?? 0, known: nil))
        case let .artist(id, name):
            return self.scroll(PlumaMusicArtistView(model: model, id: id, name: name))
        case let .playlist(playlist, isSaved):
            return self.scroll(PlumaMusicPlaylistView(model: model, playlist: playlist, isSaved: isSaved))
        case let .tracks(_, tracks):
            return self.scroll(PlumaMusicTracksView(tracks: tracks))
        case let .albums(_, albums):
            return self.scroll(PlumaMusicGrid { width in
                ForEach(albums, id: \.id) { album in
                    PlumaMusicCard(album: album, subtitle: album.year.flatMap { $0 > 0 ? "\($0)" : nil } ?? "", width: width, model: model)
                }
            }
            .padding(.top, 8.0))
        case .downloads:
            return self.scroll(PlumaMusicDownloadsView())
        case let .mix(mix, colors):
            return self.scroll(PlumaMusicMixView(mix: mix, colors: colors))
        case let .chart(chart, _):
            return self.scroll(PlumaMusicChartView(model: model, chart: chart))
        case .libraryTracks:
            return self.scroll(PlumaMusicLibraryPart(model: model, filter: .tracks))
        case .libraryAlbums:
            return self.scroll(PlumaMusicLibraryPart(model: model, filter: .albums))
        case .libraryArtists:
            return self.scroll(PlumaMusicLibraryPart(model: model, filter: .artists))
        case .libraryPlaylists:
            return self.scroll(PlumaMusicLibraryPart(model: model, filter: .playlists))
        case .transfer:
            return self.scroll(PlumaMusicTransferView(model: model))
        case .history:
            return self.history.flatMap { self.scroll(PlumaMusicOwnTracksView(playlist: .recent, list: $0)) } ?? AnyView(EmptyView())
        case .liked:
            return self.scroll(PlumaMusicOwnTracksView(playlist: .liked, list: model.libraryList(.tracks, initial: model.offlineLiked())))
        }
    }

    private func scroll<Content: View>(_ content: Content) -> AnyView {
        return AnyView(PlumaMusicScroll(model: self.model) {
            content
        })
    }

    @objc private func clearHistoryPressed() {
        let strings = self.model.strings
        self.model.confirm(title: strings.Pluma_Music_ClearHistory, text: strings.Pluma_Music_ClearHistoryText, action: strings.WebSearch_RecentSectionClear, perform: { [weak self] in
            guard let self else {
                return
            }
            self.actionDisposable.set((self.model.music.requests.clearHistory()
            |> deliverOnMainQueue).startStrict(error: { [weak self] _ in
                if let self {
                    self.model.toast(self.model.strings.Pluma_Music_ActionFailed, isDone: false)
                }
            }, completed: { [weak self] in
                self?.history?.reload()
                // "Recently played" is of the history too.
                self?.model.music.home.refresh()
            }))
        })
    }
}

/// The head of an album, a playlist or a mix: the picture, the names, the buttons.
struct PlumaMusicCollectionHeader<Picture: View, Extra: View>: View {
    static var side: CGFloat {
        return 260.0
    }

    @EnvironmentObject private var model: PlumaMusicScreenModel
    let title: String
    let subtitle: String
    var subtitleAction: (() -> Void)?
    let detail: String
    let hasTracks: Bool
    let play: (_ shuffled: Bool) -> Void
    @ViewBuilder let picture: () -> Picture
    @ViewBuilder let extra: () -> Extra
    var status: () -> PlumaMusicCollectionDownloadText?

    var body: some View {
        let theme = self.model.theme
        VStack(spacing: 0.0) {
            self.picture()
            .shadow(color: .black.opacity(0.22), radius: 22.0, y: 12.0)
            .padding(.top, 14.0)
            Text(self.title).font(theme.font(20.0, .semibold)).foregroundColor(theme.primary).multilineTextAlignment(.center).lineLimit(3).padding(.top, 22.0).accessibilityAddTraits(.isHeader)
            .background(PlumaMusicBarTitle(title: self.title))
            if !self.subtitle.isEmpty {
                if let subtitleAction = self.subtitleAction {
                    Button(action: subtitleAction) {
                        Text(self.subtitle).font(theme.font(20.0)).foregroundColor(theme.accent).lineLimit(1)
                    }
                    .buttonStyle(.plain)
                    .padding(.top, 1.0)
                } else {
                    Text(self.subtitle).font(theme.font(17.0)).foregroundColor(theme.secondary).multilineTextAlignment(.center).lineLimit(4).padding(.top, 2.0)
                }
            }
            if !self.detail.isEmpty {
                Text(self.detail).font(theme.font(13.0)).foregroundColor(theme.secondary).lineLimit(2).multilineTextAlignment(.center).padding(.top, 5.0)
            }
        }
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 28.0)
        HStack(spacing: 22.0) {
            self.extra()
        }
        .frame(maxWidth: .infinity)
        .padding(.top, 14.0)
        self.status()
        if self.hasTracks {
            PlumaMusicPlayButtons(play: self.play).padding(.top, 14.0).padding(.bottom, 18.0)
        }
    }
}

/// A round button under the names of a page: the heart, the menu.
struct PlumaMusicPageSymbol: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let name: String

    var body: some View {
        Image(systemName: self.name).font(.system(size: 20.0, weight: .medium)).foregroundColor(self.model.theme.accent).frame(width: 44.0, height: 44.0).background(self.model.theme.fill, in: Circle()).contentShape(Circle())
    }
}

/// "Songs: 12 · 48 minutes"
func plumaMusicDetail(model: PlumaMusicScreenModel, tracksCount: Int32, duration: Int32, first: [String] = []) -> String {
    var parts = first
    parts.append("\(model.strings.Pluma_Music_Tracks): \(tracksCount)")
    if duration >= 60 {
        parts.append(timeIntervalString(strings: model.strings, value: duration))
    }
    return parts.filter { !$0.isEmpty }.joined(separator: " · ")
}

func plumaMusicDuration(_ tracks: [PlumaMusicTrack]) -> Int32 {
    return tracks.reduce(0, { $0 &+ $1.duration })
}

/// The actions of a whole list.
struct PlumaMusicListMenu: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let tracks: [PlumaMusicTrack]

    var body: some View {
        let strings = self.model.strings
        if self.tracks.contains(where: { !$0.isUnavailable }) {
            Button {
                self.model.playNext(self.tracks)
            } label: {
                Label(strings.Pluma_Music_PlayNext, systemImage: "text.insert")
            }
            Button {
                self.model.addToQueue(self.tracks)
            } label: {
                Label(strings.Pluma_Music_AddToQueue, systemImage: "text.append")
            }
            Button {
                self.model.addToPlaylist(self.tracks)
            } label: {
                Label(strings.Pluma_Music_AddToPlaylist, systemImage: "music.note.list")
            }
        }
    }
}

/// The heart, the download, the forward button and the menu under the names of an album or a playlist.
private struct PlumaMusicCollectionActions: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let content: PlumaMusicOfflineContent
    let tracks: [PlumaMusicTrack]
    let media: PlumaMusicMedia

    var body: some View {
        let status = self.model.offline.status(collection: self.content.id)
        let theme = self.model.theme
        Button {
            self.model.toggleDownload(self.content, tracks: self.tracks)
        } label: {
            PlumaMusicDownloadSymbol(status: status, color: theme.accent, readyColor: theme.accent, size: 20.0).frame(width: 44.0, height: 44.0).background(theme.fill, in: Circle()).contentShape(Circle())
        }
        .buttonStyle(.plain)
        .disabled(self.tracks.isEmpty && status == nil)
        .accessibilityLabel(Text(self.model.downloadTitle(status)))
        .accessibilityValue(Text(self.model.downloadText(status) ?? ""))
        Button {
            self.model.share(self.media)
        } label: {
            PlumaMusicPageSymbol(name: "arrowshape.turn.up.right")
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(self.model.strings.Pluma_Music_SendToChat))
    }
}

/// Downloads the liked tracks as a whole.
private struct PlumaMusicLikedDownloadButton: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel

    var body: some View {
        let status: PlumaMusicOfflineStatus? = self.model.isAskingLiked ? .waiting : self.model.offline.status(collection: .liked)
        let theme = self.model.theme
        Button {
            self.model.toggleLikedDownload()
        } label: {
            PlumaMusicDownloadSymbol(status: status, color: theme.accent, readyColor: theme.accent, size: 20.0).frame(width: 44.0, height: 44.0).background(theme.fill, in: Circle()).contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(self.model.downloadTitle(status)))
        .accessibilityValue(Text(self.model.downloadText(status) ?? ""))
    }
}

/// How the download of an album, a playlist or the liked tracks goes, under its buttons; nothing when there is nothing to say.
struct PlumaMusicCollectionDownloadText: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let id: PlumaMusicOfflineContent.Id

    var body: some View {
        if let text = self.model.downloadText(self.model.offline.status(collection: self.id)) {
            Text(text).font(self.model.theme.font(13.0).monospacedDigit()).foregroundColor(self.model.theme.secondary).frame(maxWidth: .infinity).padding(.top, 8.0).padding(.horizontal, 28.0)
        }
    }
}

/// An album: its cover and names, its tracks by their numbers, and what else the artist has.
private struct PlumaMusicAlbumView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var value: PlumaMusicValue<PlumaMusicAlbumFull>
    let id: Int64
    let known: PlumaMusicAlbum?

    init(model: PlumaMusicScreenModel, id: Int64, known: PlumaMusicAlbum?) {
        self.id = id
        self.known = known
        let (requests, offline) = (model.music.requests, model.music.offline)
        self._value = StateObject(wrappedValue: PlumaMusicValue(initial: model.offlineAlbum(id: id), fetch: {
            return requests.album(id: id)
            |> afterNext { full in
                offline.update(.album(full.album), tracks: full.tracks)
            }
        }))
    }

    private var album: PlumaMusicAlbum? {
        return self.value.state.value?.album ?? self.known
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0.0) {
            if let album = self.album {
                self.header(album, tracks: self.value.state.value?.tracks ?? [])
            }
            PlumaMusicLoading(state: self.value.state, retry: { self.value.reload() }) { full in
                LazyVStack(spacing: 0.0) {
                    PlumaMusicHairline().padding(.leading, PlumaMusicTheme.margin + 36.0)
                    ForEach(Array(full.tracks.enumerated()), id: \.element.id) { index, track in
                        PlumaMusicTrackRow(track: track, lead: .number(index + 1), isLast: index == full.tracks.count - 1, action: {
                            self.model.tap(track, in: full.tracks)
                        })
                    }
                }
                if let artistId = full.album.artistId {
                    PlumaMusicMoreByArtist(model: self.model, artistId: artistId, name: full.album.performer, except: full.album.id)
                }
            }
        }
    }

    private func header(_ album: PlumaMusicAlbum, tracks: [PlumaMusicTrack]) -> some View {
        let strings = self.model.strings
        let isSaved = self.model.saved.contains(.album(album.id))
        let count = tracks.isEmpty ? album.tracksCount : Int32(tracks.count)
        let duration = tracks.isEmpty ? album.duration : plumaMusicDuration(tracks)
        return VStack(spacing: 0.0) {
            PlumaMusicCollectionHeader(title: album.title, subtitle: album.performer, subtitleAction: album.artistId.flatMap { artistId in
                return {
                    self.model.open(.artist(id: artistId, name: album.performer))
                }
            }, detail: plumaMusicDetail(model: self.model, tracksCount: count, duration: duration, first: [album.year.flatMap { $0 > 0 ? "\($0)" : nil } ?? ""]), hasTracks: !tracks.isEmpty, play: { shuffled in
                self.model.play(tracks, shuffled: shuffled)
            }, picture: {
                PlumaMusicCover(image: album.cover, kind: .album, side: PlumaMusicCollectionHeader<EmptyView, EmptyView>.side)
            }, extra: {
                Button {
                    self.model.toggleSaved(.album(album.id))
                } label: {
                    PlumaMusicPageSymbol(name: isSaved ? "heart.fill" : "heart")
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text(isSaved ? strings.Pluma_Music_RemoveFromLibrary : strings.Pluma_Music_AddToLibrary))
                PlumaMusicCollectionActions(content: .album(album), tracks: tracks, media: TelegramMediaPlumaAlbum(album: album))
                Menu {
                    PlumaMusicListMenu(tracks: tracks)
                } label: {
                    PlumaMusicPageSymbol(name: "ellipsis")
                }
                .disabled(tracks.isEmpty)
                .accessibilityLabel(Text(strings.Common_More))
            }, status: {
                PlumaMusicCollectionDownloadText(id: .album(album.id))
            })
        }
    }
}

/// The other albums of an album's artist, once they are known; a failure leaves them out.
private struct PlumaMusicMoreByArtist: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var value: PlumaMusicValue<PlumaMusicArtistFull>
    let artistId: Int64
    let name: String
    let except: Int64

    init(model: PlumaMusicScreenModel, artistId: Int64, name: String, except: Int64) {
        self.artistId = artistId
        self.name = name
        self.except = except
        let requests = model.music.requests
        self._value = StateObject(wrappedValue: PlumaMusicValue(fetch: {
            return requests.artist(id: artistId)
        }))
    }

    var body: some View {
        let albums = (self.value.state.value?.albums ?? []).filter { $0.id != self.except }
        if !albums.isEmpty {
            PlumaMusicShelfHeader(title: self.model.strings.Pluma_Music_MoreByArtist, action: {
                self.model.open(.artist(id: self.artistId, name: self.name))
            })
            PlumaMusicShelf {
                ForEach(albums, id: \.id) { album in
                    PlumaMusicCard(album: album, subtitle: album.year.flatMap { $0 > 0 ? "\($0)" : nil } ?? "", model: self.model)
                }
            }
        }
    }
}

/// An artist: the photo across the screen with the name and the play button on it, the latest release, what is listened to
/// most, the albums.
private struct PlumaMusicArtistView: View {
    private static let maxTracks = 5

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var value: PlumaMusicValue<PlumaMusicArtistFull>
    let id: Int64
    let name: String

    init(model: PlumaMusicScreenModel, id: Int64, name: String) {
        self.id = id
        self.name = name
        let requests = model.music.requests
        self._value = StateObject(wrappedValue: PlumaMusicValue(fetch: {
            return requests.artist(id: id)
        }))
    }

    private var title: String {
        return self.value.state.value?.artist.name ?? self.name
    }

    private var hero: some View {
        let theme = self.model.theme
        let width = max(1.0, self.model.size.width)
        let height = min(width, max(240.0, self.model.size.height * 0.48))
        let photo = self.value.state.value?.artist.photo
        let colors = PlumaMusicPalette.colors(place: Int(truncatingIfNeeded: self.id & 0xffff))
        let tracks = self.value.state.value?.topTracks ?? []
        return ZStack {
            if let photo {
                PlumaMusicCover(image: photo, kind: .album, side: width, radius: 0.0, isPlain: true).frame(width: width, height: height)
            } else {
                PlumaMusicPaintedBackground(colors: colors, side: width)
                Image(systemName: "music.mic").font(.system(size: height * 0.3, weight: .semibold)).foregroundColor(.white.opacity(0.55)).accessibilityHidden(true)
            }
            LinearGradient(stops: [
                .init(color: .black.opacity(0.28), location: 0.0),
                .init(color: .clear, location: 0.3),
                .init(color: .clear, location: 0.5),
                .init(color: .black.opacity(0.65), location: 1.0)
            ], startPoint: .top, endPoint: .bottom)
        }
        .frame(width: width, height: height)
        .clipped()
        .overlay(alignment: .bottom) {
            HStack(spacing: 12.0) {
                Text(self.title).font(.system(size: 34.0, weight: .bold)).foregroundColor(.white).lineLimit(2).minimumScaleFactor(0.6).shadow(color: .black.opacity(0.3), radius: 6.0, y: 1.0).accessibilityAddTraits(.isHeader)
                .background(PlumaMusicBarTitle(title: self.title))
                Spacer(minLength: 8.0)
                if !tracks.isEmpty {
                    Button {
                        self.model.play(tracks, shuffled: false)
                    } label: {
                        Image(systemName: "play.fill").font(.system(size: 20.0, weight: .semibold)).foregroundColor(theme.onAccent).frame(width: 48.0, height: 48.0).background(theme.accent, in: Circle()).contentShape(Circle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text(self.model.strings.Pluma_Music_Listen))
                }
            }
            .padding(.leading, self.model.insets.left + PlumaMusicTheme.margin)
            .padding(.trailing, self.model.insets.right + PlumaMusicTheme.margin)
            .padding(.bottom, 16.0)
        }
        // Up to the edges of the screen, under the bar.
        .padding(.top, -self.model.insets.top)
        .padding(.leading, -self.model.insets.left)
    }

    private var actions: some View {
        let strings = self.model.strings
        let isSaved = self.model.saved.contains(.artist(self.id))
        let tracks = self.value.state.value?.topTracks ?? []
        return HStack(spacing: 22.0) {
            Button {
                self.model.toggleSaved(.artist(self.id))
            } label: {
                PlumaMusicPageSymbol(name: isSaved ? "heart.fill" : "heart")
            }
            .accessibilityLabel(Text(isSaved ? strings.Pluma_Music_RemoveFromLibrary : strings.Pluma_Music_AddToLibrary))
            Button {
                self.model.play(tracks, shuffled: true)
            } label: {
                PlumaMusicPageSymbol(name: "shuffle")
            }
            .disabled(tracks.isEmpty)
            .accessibilityLabel(Text(strings.Pluma_Music_Shuffle))
            Button {
                self.model.playRadio(.artist(self.id))
            } label: {
                ZStack {
                    if self.model.startingRadio == .artist(self.id) {
                        ProgressView().progressViewStyle(.circular).frame(width: 44.0, height: 44.0)
                    } else {
                        PlumaMusicPageSymbol(name: "dot.radiowaves.left.and.right")
                    }
                }
            }
            .accessibilityLabel(Text(strings.Pluma_Music_StartRadio))
        }
        .buttonStyle(.plain)
        .frame(maxWidth: .infinity)
        .padding(.top, 16.0)
    }

    private func latest(_ album: PlumaMusicAlbum) -> some View {
        let theme = self.model.theme
        let strings = self.model.strings
        return Button {
            self.model.open(.album(album))
        } label: {
            HStack(spacing: 14.0) {
                PlumaMusicCover(image: album.cover, kind: .album, side: 110.0)
                VStack(alignment: .leading, spacing: 3.0) {
                    Text([strings.Pluma_Music_LatestRelease, album.year.flatMap { "\($0)" } ?? ""].filter { !$0.isEmpty }.joined(separator: " · ").uppercased()).font(theme.font(11.0, .semibold)).foregroundColor(theme.secondary).lineLimit(1).minimumScaleFactor(0.8)
                    Text(album.title).font(theme.font(17.0)).foregroundColor(theme.primary).lineLimit(2).multilineTextAlignment(.leading)
                    if album.tracksCount > 0 {
                        Text("\(strings.Pluma_Music_Tracks): \(album.tracksCount)").font(theme.font(15.0)).foregroundColor(theme.secondary).lineLimit(1)
                    }
                }
                Spacer(minLength: 8.0)
                Image(systemName: "chevron.right").font(.system(size: 14.0, weight: .semibold)).foregroundColor(theme.tertiary)
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
            .padding(.top, 22.0)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
    }

    var body: some View {
        let strings = self.model.strings
        VStack(alignment: .leading, spacing: 0.0) {
            self.hero
            self.actions
            PlumaMusicLoading(state: self.value.state, retry: { self.value.reload() }) { full in
                VStack(alignment: .leading, spacing: 0.0) {
                    if let latest = full.albums.filter({ ($0.year ?? 0) > 0 }).max(by: { ($0.year ?? 0) < ($1.year ?? 0) }), full.albums.count > 1 {
                        self.latest(latest)
                    }
                    if !full.topTracks.isEmpty {
                        let shown = Array(full.topTracks.prefix(PlumaMusicArtistView.maxTracks))
                        PlumaMusicShelfHeader(title: strings.Pluma_Music_Popular, action: full.topTracks.count > shown.count ? {
                            self.model.open(.tracks(title: full.artist.name, full.topTracks))
                        } : nil)
                        ForEach(shown, id: \.id) { track in
                            PlumaMusicTrackRow(track: track, isLast: track.id == shown.last?.id, action: {
                                self.model.tap(track, in: full.topTracks)
                            })
                        }
                    }
                    if !full.albums.isEmpty {
                        PlumaMusicShelfHeader(title: strings.Pluma_Music_Albums, action: full.albums.count > 2 ? {
                            self.model.open(.albums(title: full.artist.name, full.albums))
                        } : nil)
                        PlumaMusicShelf {
                            ForEach(full.albums, id: \.id) { album in
                                PlumaMusicCard(album: album, subtitle: album.year.flatMap { $0 > 0 ? "\($0)" : nil } ?? "", model: self.model)
                            }
                        }
                    }
                }
            }
        }
    }
}

/// A list of tracks that is known whole.
private struct PlumaMusicTracksView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let tracks: [PlumaMusicTrack]

    var body: some View {
        LazyVStack(spacing: 0.0) {
            PlumaMusicPlayButtons(play: { shuffled in
                self.model.play(self.tracks, shuffled: shuffled)
            })
            .padding(.top, 8.0)
            .padding(.bottom, 12.0)
            ForEach(self.tracks, id: \.id) { track in
                PlumaMusicTrackRow(track: track, isLast: track.id == self.tracks.last?.id, action: {
                    self.model.tap(track, in: self.tracks)
                })
            }
        }
    }
}

/// A playlist, one's own or of someone else.
private struct PlumaMusicPlaylistView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var value: PlumaMusicValue<PlumaMusicPlaylistFull>
    @StateObject private var library: PlumaMusicPlaylistSearch
    @StateObject private var pictures = PlumaMusicPictureChooser()
    @State private var isSaved: Bool
    let known: PlumaMusicPlaylist
    /// A playlist of a message may be in the library or not: the library is asked.
    private let isSavedKnown: Bool

    init(model: PlumaMusicScreenModel, playlist: PlumaMusicPlaylist, isSaved: Bool?) {
        self.known = playlist
        self._isSaved = State(initialValue: isSaved ?? false)
        self.isSavedKnown = isSaved != nil
        let (requests, offline) = (model.music.requests, model.music.offline)
        self._value = StateObject(wrappedValue: PlumaMusicValue(initial: model.offlinePlaylist(id: playlist.id), changed: model.music.library.changed, fetch: {
            return plumaMusicWholePlaylist(requests: requests, id: playlist.id, accessHash: playlist.accessHash)
            |> afterNext { full in
                offline.update(.playlist(full.playlist), tracks: full.tracks)
            }
        }))
        self._library = StateObject(wrappedValue: PlumaMusicPlaylistSearch(requests: requests))
    }

    private var playlist: PlumaMusicPlaylist {
        return self.value.state.value?.playlist ?? self.known
    }

    var body: some View {
        let strings = self.model.strings
        if case .failed(.notFound) = self.value.state {
            PlumaMusicNotice(symbol: "music.note.list", title: strings.Pluma_Music_Empty)
        } else {
            VStack(spacing: 0.0) {
                self.header(self.playlist, tracks: self.value.state.value?.tracks ?? [])
                PlumaMusicLoading(state: self.value.state, retry: { self.value.reload() }) { full in
                    if full.tracks.isEmpty {
                        PlumaMusicNotice(symbol: "music.note", title: strings.Pluma_Music_Empty, text: strings.Pluma_Music_EmptyPlaylistText)
                    } else {
                        LazyVStack(spacing: 0.0) {
                            ForEach(full.tracks, id: \.id) { track in
                                PlumaMusicTrackRow(track: track, isLast: track.id == full.tracks.last?.id, remove: full.playlist.isCreator ? {
                                    self.remove(track, from: full.playlist)
                                } : nil, action: {
                                    self.model.tap(track, in: full.tracks)
                                })
                            }
                        }
                    }
                }
            }
            .onAppear {
                if !self.isSavedKnown && !self.known.isCreator {
                    self.library.find(id: self.known.id, found: {
                        self.isSaved = true
                    })
                }
            }
        }
    }

    private func remove(_ track: PlumaMusicTrack, from playlist: PlumaMusicPlaylist) {
        self.perform(self.model.music.requests.editPlaylist(playlist, remove: [track.id]) |> ignoreValues, completion: {
            self.value.reload()
        })
    }

    private func delete(_ playlist: PlumaMusicPlaylist) {
        let strings = self.model.strings
        self.model.confirm(title: strings.Pluma_Music_DeletePlaylist, text: strings.Pluma_Music_DeletePlaylistText, action: strings.Common_Delete, perform: {
            self.perform(self.model.music.requests.deletePlaylist(playlist), completion: {
                self.model.music.library.playlistsChanged()
                let _ = (self.model.controller?.navigationController as? NavigationController)?.popViewController(animated: true)
            })
        })
    }

    private func perform(_ signal: Signal<Never, PlumaMusicError>, completion: @escaping () -> Void) {
        let model = self.model
        let _ = (signal
        |> deliverOnMainQueue).startStandalone(error: { error in
            model.toast(model.strings.Pluma_Music_ActionFailed, isDone: false)
        }, completed: completion)
    }

    private func edit(_ full: PlumaMusicPlaylistFull) {
        self.model.push(PlumaMusicPlaylistEditScreen(context: self.model.context, mode: .edit(full), completion: { [weak value = self.value] _ in
            value?.reload()
        }))
    }

    private func header(_ playlist: PlumaMusicPlaylist, tracks: [PlumaMusicTrack]) -> some View {
        let strings = self.model.strings
        let full = self.value.state.value
        let owner = playlist.isCreator ? "" : (full?.owner?.displayTitle(strings: strings, displayOrder: self.model.presentationData.nameDisplayOrder) ?? "")
        return PlumaMusicCollectionHeader(title: playlist.title, subtitle: playlist.about ?? "", detail: plumaMusicDetail(model: self.model, tracksCount: full?.count ?? playlist.tracksCount, duration: tracks.isEmpty ? playlist.duration : plumaMusicDuration(tracks), first: [owner]), hasTracks: !tracks.isEmpty, play: { shuffled in
            self.model.play(tracks, shuffled: shuffled)
        }, picture: {
            PlumaMusicCover(image: playlist.cover, kind: .playlist, side: PlumaMusicCollectionHeader<EmptyView, EmptyView>.side)
        }, extra: {
            if !playlist.isCreator {
                Button {
                    let value = !self.isSaved
                    self.isSaved = value
                    self.model.setSaved(.playlist(id: playlist.id, accessHash: playlist.accessHash), value: value, completion: { isDone in
                        if !isDone {
                            self.isSaved = !value
                        }
                    })
                } label: {
                    PlumaMusicPageSymbol(name: self.isSaved ? "heart.fill" : "heart")
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text(self.isSaved ? strings.Pluma_Music_RemoveFromLibrary : strings.Pluma_Music_AddToLibrary))
            } else if let full {
                Button {
                    self.edit(full)
                } label: {
                    PlumaMusicPageSymbol(name: "pencil")
                }
                .buttonStyle(.plain)
                .accessibilityLabel(Text(strings.Pluma_Music_EditPlaylist))
            }
            PlumaMusicCollectionActions(content: .playlist(playlist), tracks: tracks, media: TelegramMediaPlumaPlaylist(playlist: playlist))
            Menu {
                PlumaMusicListMenu(tracks: tracks)
                if playlist.isCreator {
                    Divider()
                    Button {
                        self.pictures.choose(from: self.model.context.sharedContext.mainWindow, chosen: { picture in
                            self.model.setCover(playlist, picture: picture)
                        })
                    } label: {
                        Label(strings.Pluma_Music_ChooseCover, systemImage: "photo")
                    }
                    if playlist.hasOwnCover {
                        Button {
                            self.model.setCover(playlist, picture: nil)
                        } label: {
                            Label(strings.Pluma_Music_AutomaticCover, systemImage: "arrow.counterclockwise")
                        }
                    }
                    Button(role: .destructive) {
                        self.delete(playlist)
                    } label: {
                        Label(strings.Pluma_Music_DeletePlaylist, systemImage: "trash")
                    }
                }
            } label: {
                PlumaMusicPageSymbol(name: "ellipsis")
            }
            .accessibilityLabel(Text(strings.Common_More))
        }, status: {
            PlumaMusicCollectionDownloadText(id: .playlist(playlist.id))
        })
    }
}

/// Looks for a playlist in the library, page by page: the list of what is saved has no playlists (plumaMusic.libraryIds).
private final class PlumaMusicPlaylistSearch: ObservableObject {
    private let requests: PlumaMusicRequests
    private let disposable = MetaDisposable()

    init(requests: PlumaMusicRequests) {
        self.requests = requests
    }

    deinit {
        self.disposable.dispose()
    }

    func find(id: Int64, found: @escaping () -> Void) {
        let requests = self.requests
        self.disposable.set((plumaMusicPages(offset: "", fetch: { offset in
            return requests.library(filter: .playlists, offset: offset, limit: PlumaMusicList.pageSize, hash: 0)
            |> mapToSignal { items -> Signal<PlumaMusicItems, PlumaMusicError> in
                return items.flatMap { .single($0) } ?? .fail(.unavailable)
            }
        })
        |> filter { $0.playlists.contains(where: { $0.id == id }) }
        |> take(1)
        |> deliverOnMainQueue).startStrict(next: { _ in
            found()
        }))
    }
}

/// The liked tracks or the ones listened to lately, as a playlist.
private struct PlumaMusicOwnTracksView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let playlist: PlumaMusicOwnPlaylist
    @StateObject private var list: PlumaMusicList

    init(playlist: PlumaMusicOwnPlaylist, list: @autoclosure @escaping () -> PlumaMusicList) {
        self.playlist = playlist
        self._list = StateObject(wrappedValue: list())
    }

    private var more: Signal<[PlumaMusicTrack], NoError>? {
        return self.list.restOfTracks
    }

    /// The list is read from its model: what onChange captures is of the drawing before the change.
    private func updateDownload() {
        if self.playlist == .liked, let tracks = self.list.state.value?.tracks {
            self.model.updateLikedDownload(page: tracks)
        }
    }

    var body: some View {
        let strings = self.model.strings
        let tracks = self.list.state.value?.tracks ?? []
        let count = max(self.list.state.value?.count ?? 0, Int32(tracks.count))
        VStack(spacing: 0.0) {
            PlumaMusicCollectionHeader(title: self.playlist.title(strings), subtitle: self.playlist == .liked ? strings.Pluma_Music_LikedText : "", detail: tracks.isEmpty ? "" : "\(strings.Pluma_Music_Tracks): \(count)", hasTracks: !tracks.isEmpty, play: { shuffled in
                self.model.play(tracks, shuffled: shuffled, more: self.more)
            }, picture: {
                PlumaMusicOwnCover(playlist: self.playlist, side: PlumaMusicCollectionHeader<EmptyView, EmptyView>.side)
            }, extra: {
                if self.playlist == .liked && !tracks.isEmpty {
                    PlumaMusicLikedDownloadButton()
                }
            }, status: {
                self.playlist == .liked ? PlumaMusicCollectionDownloadText(id: .liked) : nil
            })
            .onChange(of: tracks.first?.id) { _ in
                self.updateDownload()
            }
            .onAppear {
                self.updateDownload()
            }
            PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }) { items in
                if items.tracks.isEmpty {
                    PlumaMusicNotice(symbol: self.playlist == .liked ? "heart" : "clock", title: strings.Pluma_Music_Empty, text: self.playlist == .liked ? strings.Pluma_Music_EmptyLibraryText : strings.Pluma_Music_EmptyHistoryText)
                } else {
                    LazyVStack(alignment: .leading, spacing: 0.0) {
                        ForEach(items.tracks, id: \.id) { track in
                            PlumaMusicTrackRow(track: track, isLast: track.id == items.tracks.last?.id, action: {
                                self.model.tap(track, in: items.tracks, more: self.playlist == .liked ? self.more : nil)
                            })
                        }
                        PlumaMusicListEnd(list: self.list, loaded: items.tracks.count)
                    }
                }
            }
        }
    }
}

/// A mix of the home screen: its tracks came with it.
private struct PlumaMusicMixView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let mix: PlumaMusicHomeLayout.Mix
    let colors: [UInt32]

    var body: some View {
        let title = plumaMusicKindTitle(self.mix.kind, strings: self.model.strings)
        VStack(spacing: 0.0) {
            PlumaMusicCollectionHeader(title: title, subtitle: plumaMusicPerformers(self.mix.tracks), detail: plumaMusicDetail(model: self.model, tracksCount: Int32(self.mix.tracks.count), duration: plumaMusicDuration(self.mix.tracks)), hasTracks: true, play: { shuffled in
                self.model.play(self.mix.tracks, shuffled: shuffled)
            }, picture: {
                PlumaMusicPaintedCover(colors: self.colors, title: title, side: PlumaMusicCollectionHeader<EmptyView, EmptyView>.side)
            }, extra: {
                Menu {
                    PlumaMusicListMenu(tracks: self.mix.tracks)
                } label: {
                    PlumaMusicPageSymbol(name: "ellipsis")
                }
                .accessibilityLabel(Text(self.model.strings.Common_More))
            }, status: {
                nil
            })
            LazyVStack(spacing: 0.0) {
                ForEach(self.mix.tracks, id: \.id) { track in
                    PlumaMusicTrackRow(track: track, isLast: track.id == self.mix.tracks.last?.id, action: {
                        self.model.tap(track, in: self.mix.tracks)
                    })
                }
            }
        }
    }
}

/// The whole of a chart.
private struct PlumaMusicChartView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var list: PlumaMusicList

    init(model: PlumaMusicScreenModel, chart: PlumaMusicChart) {
        let requests = model.music.requests
        self._list = StateObject(wrappedValue: PlumaMusicList(fetch: { offset in
            return requests.chart(chart, offset: offset, limit: PlumaMusicList.pageSize, hash: 0)
            |> mapToSignal { items -> Signal<PlumaMusicItems, PlumaMusicError> in
                return items.flatMap { .single($0) } ?? .fail(.unavailable)
            }
        }))
    }

    var body: some View {
        PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }) { items in
            if items.isEmpty {
                PlumaMusicNotice(symbol: "chart.bar", title: self.model.strings.Pluma_Music_Empty)
            } else {
                LazyVStack(spacing: 0.0) {
                    PlumaMusicPlayButtons(play: { shuffled in
                        self.model.play(items.tracks, shuffled: shuffled, more: self.list.restOfTracks)
                    })
                    .padding(.top, 8.0)
                    .padding(.bottom, 12.0)
                    ForEach(Array(items.tracks.enumerated()), id: \.element.id) { index, track in
                        PlumaMusicTrackRow(track: track, lead: .place(index + 1), isLast: index == items.tracks.count - 1, action: {
                            self.model.tap(track, in: items.tracks, more: self.list.restOfTracks)
                        })
                    }
                    PlumaMusicListEnd(list: self.list, loaded: items.tracks.count)
                }
            }
        }
    }
}

/// Puts the name of a page into the bar once it has scrolled under it.
private struct PlumaMusicBarTitle: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let title: String

    private func update(_ bottom: CGFloat) {
        let title = bottom < self.model.insets.top ? self.title : ""
        if self.model.controller?.title != title {
            self.model.controller?.title = title
        }
    }

    var body: some View {
        GeometryReader { geometry in
            let bottom = geometry.frame(in: .global).maxY - self.model.origin
            Color.clear
            .onAppear {
                self.update(bottom)
            }
            .onChange(of: bottom) { bottom in
                self.update(bottom)
            }
        }
    }
}

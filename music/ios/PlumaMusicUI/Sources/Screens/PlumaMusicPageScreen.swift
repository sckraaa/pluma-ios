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
        case .album, .albumOfTrack:
            self.title = strings.Pluma_Music_Album
        case .artist:
            self.title = strings.Pluma_Music_Artist
        case .playlist:
            self.title = strings.Pluma_Music_Playlist
        case let .mix(mix, _):
            self.title = plumaMusicKindTitle(mix.kind, strings: strings)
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
        case .history:
            self.title = strings.Pluma_Music_History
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
        case .history:
            return self.history.flatMap { self.scroll(PlumaMusicHistoryView(list: $0)) } ?? AnyView(EmptyView())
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
private struct PlumaMusicCollectionHeader<Picture: View, Extra: View>: View {
    static var side: CGFloat {
        return 240.0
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

    var body: some View {
        let theme = self.model.theme
        VStack(spacing: 0.0) {
            self.picture()
            .shadow(color: .black.opacity(0.22), radius: 22.0, y: 12.0)
            .padding(.top, 14.0)
            Text(self.title).font(theme.font(20.0, .semibold)).foregroundColor(theme.primary).multilineTextAlignment(.center).lineLimit(3).padding(.top, 22.0).accessibilityAddTraits(.isHeader)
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
        HStack(spacing: 30.0) {
            self.extra()
        }
        .frame(maxWidth: .infinity)
        .padding(.top, 14.0)
        if self.hasTracks {
            PlumaMusicPlayButtons(play: self.play).padding(.top, 14.0).padding(.bottom, 18.0)
        }
    }
}

/// A round button under the names of a page: the heart, the menu.
private struct PlumaMusicPageSymbol: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let name: String

    var body: some View {
        Image(systemName: self.name).font(.system(size: 20.0, weight: .medium)).foregroundColor(self.model.theme.accent).frame(width: 44.0, height: 44.0).background(self.model.theme.fill, in: Circle()).contentShape(Circle())
    }
}

/// "Songs: 12 · 48 minutes"
private func plumaMusicDetail(model: PlumaMusicScreenModel, tracksCount: Int32, duration: Int32, first: [String] = []) -> String {
    var parts = first
    parts.append("\(model.strings.Pluma_Music_Tracks): \(tracksCount)")
    if duration >= 60 {
        parts.append(timeIntervalString(strings: model.strings, value: duration))
    }
    return parts.filter { !$0.isEmpty }.joined(separator: " · ")
}

private func plumaMusicDuration(_ tracks: [PlumaMusicTrack]) -> Int32 {
    return tracks.reduce(0, { $0 &+ $1.duration })
}

/// The actions of a whole list.
private struct PlumaMusicListMenu: View {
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

/// An album: its simple form; the full page is task 149.
private struct PlumaMusicAlbumView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var value: PlumaMusicValue<PlumaMusicAlbumFull>
    let id: Int64
    let known: PlumaMusicAlbum?

    init(model: PlumaMusicScreenModel, id: Int64, known: PlumaMusicAlbum?) {
        self.id = id
        self.known = known
        let requests = model.music.requests
        self._value = StateObject(wrappedValue: PlumaMusicValue(fetch: {
            return requests.album(id: id)
        }))
    }

    private var album: PlumaMusicAlbum? {
        return self.value.state.value?.album ?? self.known
    }

    var body: some View {
        VStack(spacing: 0.0) {
            if let album = self.album {
                self.header(album, tracks: self.value.state.value?.tracks ?? [])
            }
            PlumaMusicLoading(state: self.value.state, retry: { self.value.reload() }) { full in
                LazyVStack(spacing: 0.0) {
                    ForEach(Array(full.tracks.enumerated()), id: \.element.id) { index, track in
                        PlumaMusicTrackRow(track: track, lead: .number(index + 1), isLast: index == full.tracks.count - 1, action: {
                            self.model.tap(track, in: full.tracks)
                        })
                    }
                }
            }
        }
    }

    private func header(_ album: PlumaMusicAlbum, tracks: [PlumaMusicTrack]) -> some View {
        let strings = self.model.strings
        let isSaved = self.model.saved.contains(.album(album.id))
        let count = tracks.isEmpty ? album.tracksCount : Int32(tracks.count)
        let duration = tracks.isEmpty ? album.duration : plumaMusicDuration(tracks)
        return PlumaMusicCollectionHeader(title: album.title, subtitle: album.performer, subtitleAction: album.artistId.flatMap { artistId in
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
            Menu {
                PlumaMusicListMenu(tracks: tracks)
            } label: {
                PlumaMusicPageSymbol(name: "ellipsis")
            }
            .disabled(tracks.isEmpty)
            .accessibilityLabel(Text(strings.Common_More))
        })
    }
}

/// An artist: the simple form of the page; the full one is task 149.
private struct PlumaMusicArtistView: View {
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

    var body: some View {
        let strings = self.model.strings
        let theme = self.model.theme
        let isSaved = self.model.saved.contains(.artist(self.id))
        VStack(spacing: 0.0) {
            PlumaMusicCover(image: self.value.state.value?.artist.photo, kind: .artist, side: 180.0).padding(.top, 14.0)
            Text(self.value.state.value?.artist.name ?? self.name).font(theme.font(28.0, .bold)).foregroundColor(theme.primary).multilineTextAlignment(.center).lineLimit(3).padding(.top, 16.0).padding(.horizontal, 28.0).accessibilityAddTraits(.isHeader)
            HStack(spacing: 30.0) {
                Button {
                    self.model.toggleSaved(.artist(self.id))
                } label: {
                    PlumaMusicPageSymbol(name: isSaved ? "heart.fill" : "heart")
                }
                .accessibilityLabel(Text(isSaved ? strings.Pluma_Music_RemoveFromLibrary : strings.Pluma_Music_AddToLibrary))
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
            .padding(.top, 14.0)
            PlumaMusicLoading(state: self.value.state, retry: { self.value.reload() }) { full in
                VStack(alignment: .leading, spacing: 0.0) {
                    if !full.topTracks.isEmpty {
                        PlumaMusicPlayButtons(play: { shuffled in
                            self.model.play(full.topTracks, shuffled: shuffled)
                        })
                        .padding(.top, 14.0)
                        PlumaMusicShelfHeader(title: strings.Pluma_Music_Popular)
                        ForEach(full.topTracks, id: \.id) { track in
                            PlumaMusicTrackRow(track: track, isLast: track.id == full.topTracks.last?.id, action: {
                                self.model.tap(track, in: full.topTracks)
                            })
                        }
                    }
                    if !full.albums.isEmpty {
                        PlumaMusicShelfHeader(title: strings.Pluma_Music_Albums)
                        PlumaMusicShelf {
                            ForEach(full.albums, id: \.id) { album in
                                PlumaMusicCard(album: album, subtitle: album.year.flatMap { $0 > 0 ? "\($0)" : nil } ?? "", model: self.model)
                            }
                        }
                    }
                }
            }
        }
        .frame(maxWidth: .infinity)
    }
}

/// A playlist, one's own or of someone else: the simple form of the page.
private struct PlumaMusicPlaylistView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var value: PlumaMusicValue<PlumaMusicPlaylistFull>
    @State private var isSaved: Bool
    let known: PlumaMusicPlaylist

    init(model: PlumaMusicScreenModel, playlist: PlumaMusicPlaylist, isSaved: Bool) {
        self.known = playlist
        self._isSaved = State(initialValue: isSaved)
        let requests = model.music.requests
        self._value = StateObject(wrappedValue: PlumaMusicValue(changed: model.music.library.changed, fetch: {
            return plumaMusicWholePlaylist(requests: requests, id: playlist.id, accessHash: playlist.accessHash)
        }))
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
            Menu {
                PlumaMusicListMenu(tracks: tracks)
                if playlist.isCreator {
                    Divider()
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
        })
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

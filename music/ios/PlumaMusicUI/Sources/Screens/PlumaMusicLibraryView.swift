import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import PlumaMusicSupport

extension PlumaMusicScreenModel {
    /// A part of the library, read again when the library changes.
    func libraryList(_ filter: PlumaMusicFilter) -> PlumaMusicList {
        let requests = self.music.requests
        return PlumaMusicList(changed: self.music.library.changed, fetch: { offset in
            return requests.library(filter: filter, offset: offset, limit: PlumaMusicList.pageSize, hash: 0)
            |> mapToSignal { items -> Signal<PlumaMusicItems, PlumaMusicError> in
                return items.flatMap { .single($0) } ?? .fail(.unavailable)
            }
        })
    }
}

/// The library: its parts, then what was added last.
struct PlumaMusicLibraryView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var list: PlumaMusicList

    init(model: PlumaMusicScreenModel) {
        self._list = StateObject(wrappedValue: model.libraryList(.all))
    }

    private func row(_ title: String, symbol: String, isLast: Bool = false, _ page: PlumaMusicPage) -> some View {
        let theme = self.model.theme
        return Button {
            self.model.open(page)
        } label: {
            HStack(spacing: 12.0) {
                Image(systemName: symbol).font(.system(size: 20.0)).foregroundColor(theme.accent).frame(width: 30.0)
                Text(title).font(theme.font(20.0)).foregroundColor(theme.primary).lineLimit(1)
                Spacer(minLength: 8.0)
                Image(systemName: "chevron.right").font(.system(size: 14.0, weight: .semibold)).foregroundColor(theme.tertiary)
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
            .frame(minHeight: theme.height(50.0))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .overlay(alignment: .bottom) {
            if !isLast {
                PlumaMusicHairline().padding(.leading, PlumaMusicTheme.margin + 42.0)
            }
        }
    }

    var body: some View {
        let strings = self.model.strings
        VStack(alignment: .leading, spacing: 0.0) {
            self.row(strings.Pluma_Music_Playlists, symbol: "music.note.list", .libraryPlaylists)
            self.row(strings.Pluma_Music_Artists, symbol: "music.mic", .libraryArtists)
            self.row(strings.Pluma_Music_Albums, symbol: "square.stack", .libraryAlbums)
            self.row(strings.Pluma_Music_Tracks, symbol: "music.note", .libraryTracks)
            self.row(strings.Pluma_Music_Downloaded, symbol: "arrow.down.circle", .downloads)
            self.row(strings.Pluma_Music_History, symbol: "clock", isLast: true, .history)
            PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }) { items in
                if items.isEmpty {
                    PlumaMusicNotice(symbol: "music.note.house", title: strings.Pluma_Music_Empty, text: strings.Pluma_Music_EmptyLibraryText)
                } else if !items.albums.isEmpty || !items.playlists.isEmpty {
                    PlumaMusicShelfHeader(title: strings.Pluma_Music_RecentlyAdded)
                    PlumaMusicGrid { width in
                        ForEach(items.playlists, id: \.id) { playlist in
                            PlumaMusicCard(playlist: playlist, width: width, model: self.model)
                        }
                        ForEach(items.albums, id: \.id) { album in
                            PlumaMusicCard(album: album, width: width, model: self.model)
                        }
                    }
                }
            }
        }
        .padding(.top, 6.0)
    }
}

extension PlumaMusicScreenModel {
    var contentWidth: CGFloat {
        return max(0.0, self.size.width - self.insets.left - self.insets.right)
    }
}

/// A grid of square cards: two in a row on a phone, more where there is room.
struct PlumaMusicGrid<Content: View>: View {
    private static var spacing: CGFloat {
        return 16.0
    }

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ViewBuilder let content: (_ cardWidth: CGFloat) -> Content

    var body: some View {
        let available = max(1.0, self.model.contentWidth - PlumaMusicTheme.margin * 2.0)
        let count = max(2, Int(available / 190.0))
        let cardWidth = max(1.0, floor((available - PlumaMusicGrid.spacing * CGFloat(count - 1)) / CGFloat(count)))
        LazyVGrid(columns: Array(repeating: GridItem(.fixed(cardWidth), spacing: PlumaMusicGrid.spacing, alignment: .top), count: count), alignment: .leading, spacing: 20.0) {
            self.content(cardWidth)
        }
        .padding(.horizontal, PlumaMusicTheme.margin)
    }
}

/// A part of the library as a page of its own.
struct PlumaMusicLibraryPart: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var list: PlumaMusicList
    private let filter: PlumaMusicFilter

    init(model: PlumaMusicScreenModel, filter: PlumaMusicFilter) {
        self.filter = filter
        self._list = StateObject(wrappedValue: model.libraryList(filter))
    }

    var body: some View {
        let strings = self.model.strings
        VStack(alignment: .leading, spacing: 0.0) {
            if self.filter == .playlists {
                self.newPlaylist
            }
            PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }) { items in
                if items.isEmpty {
                    if self.filter != .playlists {
                        PlumaMusicNotice(symbol: "music.note.house", title: strings.Pluma_Music_Empty, text: strings.Pluma_Music_EmptyLibraryText)
                    }
                } else {
                    self.content(items)
                }
            }
        }
    }

    private var newPlaylist: some View {
        let theme = self.model.theme
        return Button {
            self.model.createPlaylist()
        } label: {
            HStack(spacing: 12.0) {
                Image(systemName: "plus").font(.system(size: 20.0, weight: .medium)).foregroundColor(theme.accent)
                .frame(width: 48.0, height: 48.0)
                .background(theme.fill, in: RoundedRectangle(cornerRadius: PlumaMusicTheme.pictureRadius, style: .continuous))
                Text(self.model.strings.Pluma_Music_NewPlaylist).font(theme.font(17.0)).foregroundColor(theme.accent)
                Spacer(minLength: 8.0)
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
            .frame(minHeight: theme.height(64.0))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .overlay(alignment: .bottom) {
            PlumaMusicHairline().padding(.leading, PlumaMusicTheme.margin + 60.0)
        }
    }

    @ViewBuilder private func content(_ items: PlumaMusicList.Items) -> some View {
        let strings = self.model.strings
        LazyVStack(alignment: .leading, spacing: 0.0) {
            switch self.filter {
            case .tracks, .all:
                PlumaMusicPlayButtons(play: { shuffled in
                    self.model.play(items.tracks, shuffled: shuffled, more: self.list.restOfTracks)
                })
                .padding(.top, 8.0)
                .padding(.bottom, 12.0)
                ForEach(items.tracks, id: \.id) { track in
                    PlumaMusicTrackRow(track: track, isLast: track.id == items.tracks.last?.id, action: {
                        self.model.tap(track, in: items.tracks, more: self.list.restOfTracks)
                    })
                }
            case .albums:
                PlumaMusicGrid { width in
                    ForEach(items.albums, id: \.id) { album in
                        PlumaMusicCard(album: album, width: width, model: self.model)
                    }
                }
                .padding(.top, 8.0)
            case .artists:
                ForEach(items.artists, id: \.id) { artist in
                    PlumaMusicEntityRow(title: artist.name, subtitle: "", image: artist.photo, kind: .artist, isLast: artist.id == items.artists.last?.id, action: {
                        self.model.open(.artist(id: artist.id, name: artist.name))
                    })
                }
            case .playlists:
                ForEach(items.playlists, id: \.id) { playlist in
                    PlumaMusicEntityRow(title: playlist.title, subtitle: "\(strings.Pluma_Music_Tracks): \(playlist.tracksCount)", image: playlist.cover, kind: .playlist, isLast: playlist.id == items.playlists.last?.id, action: {
                        self.model.open(.playlist(playlist, isSaved: true))
                    })
                }
            }
            PlumaMusicListEnd(list: self.list, loaded: items.tracks.count + items.albums.count + items.artists.count + items.playlists.count)
        }
    }
}

/// What was listened to, the last first.
struct PlumaMusicHistoryView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var list: PlumaMusicList

    var body: some View {
        let strings = self.model.strings
        PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }) { items in
            if items.isEmpty {
                PlumaMusicNotice(symbol: "clock", title: strings.Pluma_Music_Empty, text: strings.Pluma_Music_EmptyHistoryText)
            } else {
                LazyVStack(alignment: .leading, spacing: 0.0) {
                    ForEach(items.tracks, id: \.id) { track in
                        PlumaMusicTrackRow(track: track, isLast: track.id == items.tracks.last?.id, action: {
                            self.model.tap(track, in: items.tracks)
                        })
                    }
                    PlumaMusicListEnd(list: self.list, loaded: items.tracks.count)
                }
            }
        }
    }
}

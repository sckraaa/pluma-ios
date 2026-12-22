import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import AccountContext
import PlumaMusicSupport

private struct PlumaMusicStoredSearches: Codable {
    let queries: [String]
}

/// The search: suggestions and results while the person types, a tab for each kind of what is found, the queries searched
/// for lately.
final class PlumaMusicSearchModel: ObservableObject {
    static let filters: [PlumaMusicFilter] = [.all, .tracks, .albums, .artists, .playlists]
    private static let recentCollectionId = applicationSpecificItemCacheCollectionId(60)

    @Published private(set) var text = ""
    @Published private(set) var filter: PlumaMusicFilter = .all
    @Published private(set) var suggestions: [String] = []
    /// The results of `query`, by the tab; nil before a query.
    @Published private(set) var results: PlumaMusicList?
    @Published private(set) var recent: [String] = []

    private let context: AccountContext
    private let requests: PlumaMusicRequests
    private var query = ""
    private let suggestionsDisposable = MetaDisposable()
    private let typingDisposable = MetaDisposable()
    private var recentDisposable: Disposable?

    init(context: AccountContext) {
        self.context = context
        self.requests = context.engine.plumaMusic
        self.recentDisposable = (context.engine.data.get(TelegramEngine.EngineData.Item.ItemCache.Item(collectionId: PlumaMusicSearchModel.recentCollectionId, id: PlumaMusicSearchModel.recentId))
        |> deliverOnMainQueue).startStrict(next: { [weak self] entry in
            if let self, self.recent.isEmpty {
                self.recent = entry?.get(PlumaMusicStoredSearches.self)?.queries ?? []
            }
        })
    }

    deinit {
        self.suggestionsDisposable.dispose()
        self.typingDisposable.dispose()
        self.recentDisposable?.dispose()
    }

    private static var recentId: EngineDataBuffer {
        let key = EngineDataBuffer(length: 8)
        key.setInt64(0, value: 0)
        return key
    }

    private static func normalized(_ text: String) -> String {
        return text.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    /// The text of the field, as it is typed.
    func setText(_ text: String) {
        if self.text == text {
            return
        }
        self.text = text
        let query = PlumaMusicSearchModel.normalized(text)
        if query.isEmpty {
            self.suggestionsDisposable.set(nil)
            self.typingDisposable.set(nil)
            self.suggestions = []
            self.results = nil
            self.query = ""
            self.filter = .all
            return
        }
        // The suggestions come from what the server knows already; the search asks more of it and waits for a pause.
        let suggestions: Signal<[String], PlumaMusicError> = .complete()
        |> delay(0.12, queue: .mainQueue())
        |> then(self.requests.suggestions(query: query))
        self.suggestionsDisposable.set((suggestions
        |> deliverOnMainQueue).startStrict(next: { [weak self] list in
            self?.suggestions = list.filter { $0.compare(query, options: .caseInsensitive) != .orderedSame }
        }, error: { [weak self] _ in
            // The search itself says when the section does not answer.
            self?.suggestions = []
        }))
        let pause: Signal<Never, NoError> = .complete()
        |> delay(0.45, queue: .mainQueue())
        self.typingDisposable.set(pause.startStrict(completed: { [weak self] in
            self?.search(query)
        }))
    }

    /// The person chose this query: a suggestion, a recent one, the key of the keyboard.
    func submit(_ text: String) {
        let query = PlumaMusicSearchModel.normalized(text)
        if query.isEmpty {
            return
        }
        self.text = text
        self.suggestionsDisposable.set(nil)
        self.typingDisposable.set(nil)
        self.suggestions = []
        self.remember(query)
        self.search(query)
    }

    func select(_ filter: PlumaMusicFilter) {
        if self.filter != filter {
            self.filter = filter
            self.results = self.makeResults()
        }
    }

    private func search(_ query: String) {
        if self.query == query, self.results != nil {
            return
        }
        self.query = query
        self.results = self.makeResults()
    }

    private func makeResults() -> PlumaMusicList? {
        if self.query.isEmpty {
            return nil
        }
        let (requests, query, filter) = (self.requests, self.query, self.filter)
        // "All" shows the head of every kind; the tabs show each to its end.
        let limit: Int32 = filter == .all ? 20 : 50
        return PlumaMusicList(fetch: { offset in
            return requests.search(query: query, filter: filter, offset: offset, limit: limit)
        })
    }

    /// Something found was opened: the query was worth keeping.
    func used() {
        self.remember(self.query)
    }

    private func remember(_ query: String) {
        self.setRecent(PlumaMusicRecentSearches.adding(query, to: self.recent))
    }

    func clearRecent() {
        self.setRecent([])
    }

    private func setRecent(_ list: [String]) {
        if self.recent == list {
            return
        }
        self.recent = list
        // With the account's data on the device, so that they go with the account.
        let _ = self.context.engine.itemCache.put(collectionId: PlumaMusicSearchModel.recentCollectionId, id: PlumaMusicSearchModel.recentId, item: PlumaMusicStoredSearches(queries: list)).startStandalone()
    }
}

struct PlumaMusicSearchView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var search: PlumaMusicSearchModel
    @ObservedObject var home: PlumaMusicHomeModel
    @FocusState private var isFocused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0.0) {
            self.field
            if let results = self.search.results {
                self.tabs
                self.suggestions
                PlumaMusicSearchResults(search: self.search, list: results)
            } else if !self.search.text.isEmpty {
                self.suggestions
            } else if self.isFocused && !self.search.recent.isEmpty {
                self.recent
            } else {
                PlumaMusicCategories(home: self.home)
            }
        }
        .onAppear {
            self.home.refreshIfNeeded()
        }
    }

    private func submit(_ text: String) {
        self.search.submit(text)
        self.isFocused = false
    }

    private var field: some View {
        let theme = self.model.theme
        return HStack(spacing: 12.0) {
            HStack(spacing: 6.0) {
                Image(systemName: "magnifyingglass").font(.system(size: 16.0)).foregroundColor(theme.secondary).accessibilityHidden(true)
                TextField(self.model.strings.Pluma_Music_SearchHint, text: Binding(get: { self.search.text }, set: { self.search.setText($0) }))
                .font(theme.font(17.0))
                .foregroundColor(theme.primary)
                .focused(self.$isFocused)
                .disableAutocorrection(true)
                .textInputAutocapitalization(.never)
                .submitLabel(.search)
                .onSubmit {
                    self.submit(self.search.text)
                }
                if !self.search.text.isEmpty {
                    Button {
                        self.search.setText("")
                        self.isFocused = true
                    } label: {
                        Image(systemName: "xmark.circle.fill").font(.system(size: 16.0)).foregroundColor(theme.secondary).frame(width: 30.0, height: 40.0).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text(self.model.strings.WebSearch_RecentSectionClear))
                }
            }
            .padding(.leading, 12.0)
            .padding(.trailing, 6.0)
            .frame(height: 40.0)
            .background(theme.fill, in: Capsule())
            if self.isFocused || !self.search.text.isEmpty {
                Button(self.model.strings.Common_Cancel) {
                    self.search.setText("")
                    self.isFocused = false
                }
                .font(theme.font(17.0))
                .foregroundColor(theme.accent)
                .buttonStyle(.plain)
            }
        }
        .padding(.horizontal, PlumaMusicTheme.margin)
        .padding(.top, 2.0)
        .animation(.easeInOut(duration: 0.2), value: self.isFocused)
    }

    private func title(_ filter: PlumaMusicFilter) -> String {
        let strings = self.model.strings
        switch filter {
        case .all:
            return strings.Pluma_Music_All
        case .tracks:
            return strings.Pluma_Music_Tracks
        case .albums:
            return strings.Pluma_Music_Albums
        case .artists:
            return strings.Pluma_Music_Artists
        case .playlists:
            return strings.Pluma_Music_Playlists
        }
    }

    private var tabs: some View {
        let theme = self.model.theme
        return ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8.0) {
                ForEach(Array(PlumaMusicSearchModel.filters.enumerated()), id: \.offset) { _, filter in
                    let isSelected = self.search.filter == filter
                    Button {
                        self.search.select(filter)
                        self.isFocused = false
                    } label: {
                        Text(self.title(filter)).font(theme.font(15.0, .medium)).foregroundColor(isSelected ? theme.onAccent : theme.primary)
                        .padding(.horizontal, 14.0)
                        .frame(height: 32.0)
                        .background(isSelected ? theme.accent : theme.fill, in: Capsule())
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(isSelected ? [.isButton, .isSelected] : .isButton)
                }
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
        }
        .padding(.top, 12.0)
    }

    private func queryRow(_ text: String, symbol: String, isLast: Bool) -> some View {
        let theme = self.model.theme
        return Button {
            self.submit(text)
        } label: {
            HStack(spacing: 12.0) {
                Image(systemName: symbol).font(.system(size: 17.0)).foregroundColor(theme.secondary).frame(width: 24.0).accessibilityHidden(true)
                Text(text).font(theme.font(17.0)).foregroundColor(theme.primary).lineLimit(1)
                Spacer(minLength: 8.0)
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
            .frame(minHeight: theme.height(48.0))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .overlay(alignment: .bottom) {
            if !isLast {
                PlumaMusicHairline().padding(.leading, PlumaMusicTheme.margin + 36.0)
            }
        }
    }

    @ViewBuilder private var suggestions: some View {
        let list = Array(self.search.suggestions.prefix(5))
        if self.isFocused && !list.isEmpty {
            VStack(spacing: 0.0) {
                ForEach(list, id: \.self) { item in
                    self.queryRow(item, symbol: "magnifyingglass", isLast: item == list.last)
                }
            }
            .padding(.top, 8.0)
        }
    }

    private var recent: some View {
        VStack(alignment: .leading, spacing: 0.0) {
            HStack(alignment: .firstTextBaseline, spacing: 0.0) {
                PlumaMusicShelfHeader(title: self.model.strings.Pluma_Music_RecentSearches)
                Button(self.model.strings.WebSearch_RecentSectionClear) {
                    self.search.clearRecent()
                }
                .font(self.model.theme.font(17.0))
                .foregroundColor(self.model.theme.accent)
                .buttonStyle(.plain)
                .padding(.trailing, PlumaMusicTheme.margin)
            }
            ForEach(self.search.recent, id: \.self) { item in
                self.queryRow(item, symbol: "clock", isLast: item == self.search.recent.last)
            }
        }
    }
}

private struct PlumaMusicSearchResults: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var search: PlumaMusicSearchModel
    @ObservedObject var list: PlumaMusicList

    var body: some View {
        PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }) { items in
            if items.isEmpty {
                PlumaMusicNotice(symbol: "magnifyingglass", title: self.model.strings.Pluma_Music_NothingFound, text: self.model.strings.Pluma_Music_NothingFoundText)
            } else {
                self.content(items)
            }
        }
    }

    private func header(_ title: String, _ filter: PlumaMusicFilter, count: Int, shown: Int) -> some View {
        PlumaMusicShelfHeader(title: title, action: count > shown ? { self.search.select(filter) } : nil)
    }

    @ViewBuilder private func content(_ items: PlumaMusicList.Items) -> some View {
        let strings = self.model.strings
        let isAll = self.search.filter == .all
        let tracks = isAll ? Array(items.tracks.prefix(6)) : items.tracks
        let artists = isAll ? Array(items.artists.prefix(3)) : items.artists
        let playlists = isAll ? Array(items.playlists.prefix(3)) : items.playlists
        LazyVStack(alignment: .leading, spacing: 0.0) {
            if !artists.isEmpty {
                self.header(strings.Pluma_Music_Artists, .artists, count: items.artists.count, shown: artists.count)
                ForEach(artists, id: \.id) { artist in
                    PlumaMusicEntityRow(title: artist.name, subtitle: isAll ? strings.Pluma_Music_Artist : "", image: artist.photo, kind: .artist, isLast: artist.id == artists.last?.id, action: {
                        self.search.used()
                        self.model.open(.artist(id: artist.id, name: artist.name))
                    })
                }
            }
            if !tracks.isEmpty {
                self.header(strings.Pluma_Music_Tracks, .tracks, count: items.tracks.count, shown: tracks.count)
                ForEach(tracks, id: \.id) { track in
                    PlumaMusicTrackRow(track: track, isLast: track.id == tracks.last?.id, action: {
                        self.search.used()
                        self.model.tap(track, in: items.tracks)
                    })
                }
            }
            if !items.albums.isEmpty {
                self.header(strings.Pluma_Music_Albums, .albums, count: items.albums.count, shown: isAll ? 6 : items.albums.count)
                if isAll {
                    PlumaMusicShelf {
                        ForEach(items.albums, id: \.id) { album in
                            PlumaMusicCard(album: album, model: self.model)
                        }
                    }
                } else {
                    ForEach(items.albums, id: \.id) { album in
                        PlumaMusicEntityRow(title: album.title, subtitle: plumaMusicAlbumLine(album), image: album.cover, kind: .album, isLast: album.id == items.albums.last?.id, action: {
                            self.search.used()
                            self.model.open(.album(album))
                        })
                    }
                }
            }
            if !playlists.isEmpty {
                self.header(strings.Pluma_Music_Playlists, .playlists, count: items.playlists.count, shown: playlists.count)
                ForEach(playlists, id: \.id) { playlist in
                    PlumaMusicEntityRow(title: playlist.title, subtitle: strings.Pluma_Music_Playlist, image: playlist.cover, kind: .playlist, isLast: playlist.id == playlists.last?.id, action: {
                        self.search.used()
                        self.model.open(.playlist(playlist, isSaved: true))
                    })
                }
            }
            if !isAll {
                PlumaMusicListEnd(list: self.list, loaded: items.tracks.count + items.albums.count + items.artists.count + items.playlists.count)
            }
        }
    }
}

/// "Kino · 1988"
func plumaMusicAlbumLine(_ album: PlumaMusicAlbum) -> String {
    return [album.performer, album.year.flatMap { $0 > 0 ? "\($0)" : nil } ?? ""].filter { !$0.isEmpty }.joined(separator: " · ")
}

/// Under an empty field: the charts and the mixes the home screen has, as tiles.
private struct PlumaMusicCategories: View {
    private struct Tile: Identifiable {
        let id: String
        let symbol: String
        let page: ([UInt32]) -> PlumaMusicPage
    }

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var home: PlumaMusicHomeModel

    private func tiles(_ layout: PlumaMusicHomeLayout) -> [Tile] {
        var result: [Tile] = layout.charts.map { chart in
            return Tile(id: chart.kind, symbol: "chart.bar.fill", page: { _ in .chart(chart.chart, kind: chart.kind) })
        }
        for pick in layout.picks {
            if case let .mix(mix) = pick {
                result.append(Tile(id: mix.kind, symbol: "sparkles", page: { .mix(mix, colors: $0) }))
            }
        }
        for mix in layout.namedGenreMixes(strings: self.model.strings) {
            result.append(Tile(id: mix.kind, symbol: "music.quarternote.3", page: { .mix(mix, colors: $0) }))
        }
        return result
    }

    var body: some View {
        if let layout = self.home.state.value {
            let tiles = self.tiles(layout)
            if !tiles.isEmpty {
                PlumaMusicShelfHeader(title: self.model.strings.Pluma_Music_Categories)
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 12.0), GridItem(.flexible())], spacing: 12.0) {
                    ForEach(Array(tiles.enumerated()), id: \.element.id) { index, tile in
                        // By its place in the grid: neither the tile beside it nor the one under it has its colours.
                        let colors = PlumaMusicPalette.colors(place: index)
                        Button {
                            self.model.open(tile.page(colors))
                        } label: {
                            ZStack(alignment: .bottomLeading) {
                                LinearGradient(colors: [Color(rgb: colors[0]), Color(rgb: colors[1])], startPoint: .topLeading, endPoint: .bottomTrailing)
                                Image(systemName: tile.symbol).font(.system(size: 46.0, weight: .bold)).foregroundColor(.white.opacity(0.85)).rotationEffect(.degrees(-14.0))
                                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topTrailing)
                                .offset(x: 6.0, y: 8.0)
                                LinearGradient(colors: [.black.opacity(0.0), .black.opacity(0.22)], startPoint: .center, endPoint: .bottom)
                                Text(plumaMusicKindTitle(tile.id, strings: self.model.strings)).font(self.model.theme.font(17.0, .bold)).foregroundColor(.white).lineLimit(2).multilineTextAlignment(.leading).padding(12.0)
                            }
                            .frame(maxWidth: .infinity)
                            .frame(height: 104.0)
                            .clipShape(RoundedRectangle(cornerRadius: PlumaMusicTheme.cardRadius, style: .continuous))
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityElement(children: .combine)
                    }
                }
                .padding(.horizontal, PlumaMusicTheme.margin)
            }
        } else {
            PlumaMusicLoading(state: self.home.state, retry: { self.home.refresh() }) { _ in
                EmptyView()
            }
        }
    }
}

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

/// What the beginning of a word may mean: whole queries, and the artists and the tracks known by such a name.
private struct PlumaMusicHints: Equatable {
    var queries: [String] = []
    var artists: [PlumaMusicArtist] = []
    var tracks: [PlumaMusicTrack] = []

    var isEmpty: Bool {
        return self.queries.isEmpty && self.artists.isEmpty && self.tracks.isEmpty
    }
}

/// What was found not long ago, by its key: it is shown at once again.
private struct PlumaMusicFound<Value> {
    private static var limit: Int {
        return 60
    }

    private static var lifetime: TimeInterval {
        return 15.0 * 60.0
    }

    private var values: [String: (value: Value, time: TimeInterval)] = [:]

    subscript(_ key: String) -> Value? {
        get {
            return self.values[key].flatMap { CACurrentMediaTime() - $0.time < PlumaMusicFound.lifetime ? $0.value : nil }
        }
        set {
            self.values[key] = newValue.map { ($0, CACurrentMediaTime()) }
            if self.values.count > PlumaMusicFound.limit, let oldest = self.values.min(by: { $0.value.time < $1.value.time }) {
                self.values[oldest.key] = nil
            }
        }
    }
}

/// The search: suggestions and results while the person types, a tab for each kind of what is found, the queries searched
/// for lately.
final class PlumaMusicSearchModel: ObservableObject {
    static let filters: [PlumaMusicFilter] = [.all, .tracks, .albums, .artists, .playlists]
    private static let recentCollectionId = applicationSpecificItemCacheCollectionId(60)

    @Published private(set) var text = ""
    @Published private(set) var filter: PlumaMusicFilter = .all
    @Published fileprivate private(set) var hints = PlumaMusicHints()
    /// The results of `query`, by the tab; nil before a query.
    @Published private(set) var results: PlumaMusicList?
    @Published private(set) var recent: [String] = []

    private let context: AccountContext
    private let requests: PlumaMusicRequests
    private var query = ""
    private var knownHints = PlumaMusicFound<PlumaMusicHints>()
    private var knownResults = PlumaMusicFound<PlumaMusicList>()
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
            self.hints = PlumaMusicHints()
            self.results = nil
            self.query = ""
            self.filter = .all
            return
        }
        // The hints come from what the server knows already; the search asks more of it and waits for a pause.
        if let hints = self.knownHints[query.lowercased()] {
            self.suggestionsDisposable.set(nil)
            self.hints = hints
        } else {
            self.loadHints(query)
        }
        let pause: Signal<Never, NoError> = .complete()
        |> delay(0.5, queue: .mainQueue())
        self.typingDisposable.set(pause.startStrict(completed: { [weak self] in
            self?.search(query)
        }))
    }

    /// The search itself says when the section does not answer: hints that do not come are not there.
    private func loadHints(_ query: String) {
        let queries = self.requests.suggestions(query: query)
        |> `catch` { _ -> Signal<[String], NoError> in
            return .single([])
        }
        let items = self.requests.hints(query: query)
        |> map(Optional.init)
        |> `catch` { _ -> Signal<PlumaMusicItems?, NoError> in
            return .single(nil)
        }
        let wait: Signal<PlumaMusicHints, NoError> = .complete()
        |> delay(0.15, queue: .mainQueue())
        // A server without the hints answers with the queries alone.
        self.suggestionsDisposable.set((wait
        |> then(combineLatest(queries, .single(nil) |> then(items))
        |> map { queries, items -> PlumaMusicHints in
            return PlumaMusicHints(queries: queries, artists: items?.artists ?? [], tracks: items?.tracks ?? [])
        })
        |> deliverOnMainQueue).startStrict(next: { [weak self] hints in
            guard let self else {
                return
            }
            self.hints = hints
            if !hints.artists.isEmpty || !hints.tracks.isEmpty {
                self.knownHints[query.lowercased()] = hints
            }
        }))
    }

    /// Whether the results are of what is typed now.
    var isSearching: Bool {
        return self.results != nil && self.query == PlumaMusicSearchModel.normalized(self.text)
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
        let key = "\(PlumaMusicSearchModel.filters.firstIndex(of: filter) ?? 0) \(query.lowercased())"
        if let known = self.knownResults[key], known.state.value != nil {
            return known
        }
        let list = PlumaMusicList(awaitsPictures: true, fetch: { offset in
            return requests.search(query: query, filter: filter, offset: offset, limit: limit)
        })
        self.knownResults[key] = list
        return list
    }

    /// A hint was taken: what was typed is worth keeping.
    func keep() {
        let query = PlumaMusicSearchModel.normalized(self.text)
        if !query.isEmpty {
            self.remember(query)
        }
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

/// The field of the search in the header, with the way back.
struct PlumaMusicSearchField: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var search: PlumaMusicSearchModel
    let isFocused: FocusState<Bool>.Binding
    let close: () -> Void

    var body: some View {
        let theme = self.model.theme
        HStack(spacing: 12.0) {
            HStack(spacing: 6.0) {
                Image(systemName: "magnifyingglass").font(.system(size: 16.0)).foregroundColor(theme.secondary).accessibilityHidden(true)
                TextField(self.model.strings.Pluma_Music_SearchHint, text: Binding(get: { self.search.text }, set: { self.search.setText($0) }))
                .font(theme.font(17.0))
                .foregroundColor(theme.primary)
                .focused(self.isFocused)
                .disableAutocorrection(true)
                .textInputAutocapitalization(.never)
                .submitLabel(.search)
                .onSubmit {
                    self.search.submit(self.search.text)
                    self.isFocused.wrappedValue = false
                }
                if !self.search.text.isEmpty {
                    Button {
                        self.search.setText("")
                        self.isFocused.wrappedValue = true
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
            Button(self.model.strings.Common_Cancel) {
                PlumaMusicHaptic.tick()
                self.close()
            }
            .font(theme.font(17.0))
            .foregroundColor(theme.accent)
            .buttonStyle(.plain)
        }
    }
}

struct PlumaMusicSearchView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var search: PlumaMusicSearchModel
    @ObservedObject var home: PlumaMusicHomeModel
    let isFocused: FocusState<Bool>.Binding

    var body: some View {
        VStack(alignment: .leading, spacing: 0.0) {
            if let results = self.search.results, self.search.isSearching {
                self.tabs
                PlumaMusicSearchResults(search: self.search, list: results, hints: self.hints)
            } else if !self.search.text.isEmpty {
                self.hints
            } else {
                if !self.search.recent.isEmpty {
                    self.recent
                }
                PlumaMusicCategories(home: self.home)
            }
        }
        .onAppear {
            self.home.refreshIfNeeded()
        }
    }

    private func submit(_ text: String) {
        PlumaMusicHaptic.tick()
        self.search.submit(text)
        self.isFocused.wrappedValue = false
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
                        PlumaMusicHaptic.tick()
                        self.search.select(filter)
                        self.isFocused.wrappedValue = false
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

    /// A name with what was typed in it in the colour of the app.
    private func marked(_ text: String) -> Text {
        let theme = self.model.theme
        let typed = self.search.text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !typed.isEmpty, let range = text.range(of: typed, options: [.caseInsensitive, .diacriticInsensitive]) else {
            return Text(text).foregroundColor(theme.primary)
        }
        return Text(text[..<range.lowerBound]).foregroundColor(theme.primary) + Text(text[range]).foregroundColor(theme.accent) + Text(text[range.upperBound...]).foregroundColor(theme.primary)
    }

    private func queryRow(_ text: String, symbol: String, isLast: Bool) -> some View {
        let theme = self.model.theme
        return Button {
            self.submit(text)
        } label: {
            HStack(spacing: 12.0) {
                Image(systemName: symbol).font(.system(size: 17.0)).foregroundColor(theme.secondary).frame(width: 24.0).accessibilityHidden(true)
                self.marked(text).font(theme.font(17.0)).lineLimit(1)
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

    private func hintRow<Cover: View>(_ title: String, _ subtitle: String, isLast: Bool, action: @escaping () -> Void, @ViewBuilder cover: () -> Cover) -> some View {
        let theme = self.model.theme
        return Button {
            PlumaMusicHaptic.tick()
            self.search.keep()
            self.isFocused.wrappedValue = false
            action()
        } label: {
            HStack(spacing: 12.0) {
                cover()
                VStack(alignment: .leading, spacing: 1.0) {
                    self.marked(title).font(theme.font(17.0)).lineLimit(1)
                    Text(subtitle).font(theme.font(15.0)).foregroundColor(theme.secondary).lineLimit(1)
                }
                Spacer(minLength: 8.0)
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
            .frame(minHeight: theme.height(60.0))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine)
        .overlay(alignment: .bottom) {
            if !isLast {
                PlumaMusicHairline().padding(.leading, PlumaMusicTheme.margin + 60.0)
            }
        }
    }

    /// A few whole queries, then the artists and the tracks themselves, with their pictures.
    private var hints: some View {
        let strings = self.model.strings
        let hints = self.search.hints
        let hasItems = !hints.artists.isEmpty || !hints.tracks.isEmpty
        let queries = Array(hints.queries.prefix(hasItems ? 4 : 8))
        return VStack(spacing: 0.0) {
            ForEach(queries, id: \.self) { item in
                self.queryRow(item, symbol: "magnifyingglass", isLast: item == queries.last)
            }
            ForEach(hints.artists, id: \.id) { artist in
                self.hintRow(artist.name, strings.Pluma_Music_Artist, isLast: hints.tracks.isEmpty && artist.id == hints.artists.last?.id, action: {
                    self.model.open(.artist(id: artist.id, name: artist.name))
                }, cover: {
                    PlumaMusicCover(image: artist.photo, kind: .artist, side: 48.0, radius: PlumaMusicTheme.pictureRadius)
                })
            }
            ForEach(hints.tracks, id: \.id) { track in
                self.hintRow(track.title, "\(strings.Pluma_Music_Song) · \(track.performer)", isLast: track.id == hints.tracks.last?.id, action: {
                    self.model.tap(track, in: hints.tracks)
                }, cover: {
                    PlumaMusicCover(track: track, side: 48.0, radius: PlumaMusicTheme.pictureRadius)
                })
            }
            if !hasItems {
                PlumaMusicSkeleton(kind: .rows)
            }
        }
        .padding(.top, 8.0)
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

private struct PlumaMusicSearchResults<Hints: View>: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var search: PlumaMusicSearchModel
    @ObservedObject var list: PlumaMusicList
    /// What stays on the screen until the answer is there.
    let hints: Hints

    var body: some View {
        if case .loading = self.list.state, !self.model.isOffline {
            self.hints
        } else {
            PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }) { items in
                if items.isEmpty {
                    PlumaMusicNotice(symbol: "magnifyingglass", title: self.model.strings.Pluma_Music_NothingFound, text: self.model.strings.Pluma_Music_NothingFoundText)
                } else {
                    self.content(items)
                }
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
            PlumaMusicLoading(state: self.home.state, skeleton: .grid, retry: { self.home.refresh() }) { _ in
                EmptyView()
            }
        }
    }
}

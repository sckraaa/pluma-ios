import Foundation
import TelegramCore

/// The home screen as the app shows it, made of the server's sections (`plumaMusicSection.kind`, the names of
/// home.Kinds of the server). A kind the app does not know is left out: the server may be newer.
public struct PlumaMusicHomeLayout: Equatable {
    /// A mix: tracks to play in a row, with a title by its kind.
    public struct Mix: Equatable, Identifiable {
        public let kind: String
        public let tracks: [PlumaMusicTrack]

        public var id: String {
            return self.kind
        }

        public init(kind: String, tracks: [PlumaMusicTrack]) {
            self.kind = kind
            self.tracks = tracks
        }
    }

    /// A wide coloured card at the top.
    public enum Pick: Equatable, Identifiable {
        case mix(Mix)
        case newAlbum(PlumaMusicAlbum)
        case recentAlbum(PlumaMusicAlbum)

        public var id: String {
            switch self {
            case let .mix(mix):
                return mix.kind
            case let .newAlbum(album):
                return "new_\(album.id)"
            case let .recentAlbum(album):
                return "recent_\(album.id)"
            }
        }
    }

    public struct Chart: Equatable, Identifiable {
        public let kind: String
        public let chart: PlumaMusicChart
        public let tracks: [PlumaMusicTrack]

        public var id: String {
            return self.kind
        }
    }

    public var picks: [Pick] = []
    public var recentAlbums: [PlumaMusicAlbum] = []
    /// The tracks listened to that are of no album.
    public var recentTracks: [PlumaMusicTrack] = []
    public var genreMixes: [Mix] = []
    public var stations: [PlumaMusicArtist] = []
    public var newAlbums: [PlumaMusicAlbum] = []
    public var artists: [PlumaMusicArtist] = []
    public var charts: [Chart] = []

    static let genrePrefix = "mix_genre_"
    static let maxPicks = 6

    public static func isGenreMix(kind: String) -> Bool {
        return kind.hasPrefix(self.genrePrefix)
    }

    public init(sections: [PlumaMusicSection]) {
        var mixes: [Mix] = []
        for section in sections {
            switch section.kind {
            case "mix_deeper", "mix_recall", "mix_new":
                if !section.tracks.isEmpty {
                    mixes.append(Mix(kind: section.kind, tracks: section.tracks))
                }
            case "recent":
                self.recentAlbums = section.albums
                self.recentTracks = section.tracks
            case "stations":
                self.stations = section.artists
            case "new_albums":
                self.newAlbums = section.albums
            case "artists":
                self.artists = section.artists
            case "chart_cis":
                self.addChart(.cis, section)
            case "chart_world":
                self.addChart(.world, section)
            case "chart_pluma":
                self.addChart(.pluma, section)
            default:
                if PlumaMusicHomeLayout.isGenreMix(kind: section.kind), !section.tracks.isEmpty {
                    self.genreMixes.append(Mix(kind: section.kind, tracks: section.tracks))
                }
            }
        }

        // A mix, a new album, a recent one, and so on: what there is, in turn.
        let recent = Array(self.recentAlbums.prefix(2))
        let new = self.newAlbums.filter { album in !recent.contains(where: { $0.id == album.id }) }.prefix(2)
        let columns: [[Pick]] = [mixes.map { .mix($0) }, new.map { .newAlbum($0) }, recent.map { .recentAlbum($0) }]
        for row in 0 ..< (columns.map(\.count).max() ?? 0) {
            for column in columns where column.indices.contains(row) {
                self.picks.append(column[row])
            }
        }
        self.picks = Array(self.picks.prefix(PlumaMusicHomeLayout.maxPicks))
    }

    private mutating func addChart(_ chart: PlumaMusicChart, _ section: PlumaMusicSection) {
        if !section.tracks.isEmpty {
            self.charts.append(Chart(kind: section.kind, chart: chart, tracks: section.tracks))
        }
    }

    public var isEmpty: Bool {
        return self.picks.isEmpty && self.recentAlbums.isEmpty && self.recentTracks.isEmpty && self.genreMixes.isEmpty && self.stations.isEmpty && self.newAlbums.isEmpty && self.artists.isEmpty && self.charts.isEmpty
    }
}

/// Eight families of colour for the cards the section paints itself, each a gradient's start and end and a highlight, in
/// an order where neighbours are far apart in hue: red, green, indigo, amber, teal, pink, lime, blue. A card takes its
/// colours by its place, so that two cards side by side, or one under the other, never share them.
public enum PlumaMusicPalette {
    public static let families: [[UInt32]] = [
        [0xFF453A, 0xFF7A59, 0xFFB199],
        [0x1FB86A, 0x6BD66B, 0xC6F432],
        [0x4B5BFF, 0x6E8BFF, 0xA7B8FF],
        [0xFF9F0A, 0xFFC53D, 0xFFE58A],
        [0x00B8B0, 0x2ED3C6, 0x9AF0E6],
        [0xFF3D9A, 0xFF6FB5, 0xFFB3D9],
        [0xA4D420, 0xC9F04D, 0xEAFB9A],
        [0x0A84FF, 0x46A6FF, 0x9DD0FF]
    ]

    /// The colours of the card at `place`; `start` sets where a row begins, so that two rows do not begin alike.
    public static func colors(place: Int, start: Int = 0) -> [UInt32] {
        let count = self.families.count
        return self.families[(((place + start) % count) + count) % count]
    }
}

/// The queries searched for lately, the last first; the app keeps them on the device, with the account.
public enum PlumaMusicRecentSearches {
    static let limit = 20

    public static func adding(_ query: String, to list: [String]) -> [String] {
        let query = query.trimmingCharacters(in: .whitespacesAndNewlines)
        if query.isEmpty {
            return list
        }
        let rest = list.filter { $0.compare(query, options: .caseInsensitive) != .orderedSame }
        return Array(([query] + rest).prefix(self.limit))
    }
}

/// "3:07", "1:02:45".
public func plumaMusicDurationText(_ seconds: Int32) -> String {
    let seconds = max(0, Int(seconds))
    let (hours, minutes, rest) = (seconds / 3600, seconds / 60 % 60, seconds % 60)
    if hours > 0 {
        return String(format: "%d:%02d:%02d", hours, minutes, rest)
    }
    return String(format: "%d:%02d", minutes, rest)
}

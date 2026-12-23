import Foundation

/// The library of another service on this device, as the table the server
/// reads (plumaMusic.startTransfer of the server repository): its songs are
/// the liked tracks, its playlists stay playlists.
public struct PlumaMusicSongTable {
    public struct Song {
        public let title: String
        public let artist: String
        public let seconds: Double
        public let added: Date

        public init(title: String, artist: String, seconds: Double, added: Date) {
            self.title = title
            self.artist = artist
            self.seconds = seconds
            self.added = added
        }
    }

    public struct Playlist {
        /// What the library calls it, the same each time it is read.
        public let id: String
        public let title: String
        public let songs: [Song]

        public init(id: String, title: String, songs: [Song]) {
            self.id = id
            self.title = title
            self.songs = songs
        }
    }

    public static let name = "library.csv"

    /// The last added song is the first, as the liked tracks are listed; the
    /// playlists keep their order. Nil without a song.
    public static func data(_ songs: [Song], playlists: [Playlist] = []) -> Data? {
        // Songs added together keep the order the library has them in.
        let sorted = songs.enumerated().sorted { lhs, rhs in
            lhs.element.added != rhs.element.added ? lhs.element.added > rhs.element.added : lhs.offset < rhs.offset
        }
        var rows = sorted.compactMap { self.row($0.element, type: "Favorite", playlist: "", id: "apple-library") }
        for playlist in playlists {
            rows += playlist.songs.compactMap { self.row($0, type: "Playlist", playlist: playlist.title, id: "apple-library:" + playlist.id) }
        }
        guard !rows.isEmpty else {
            return nil
        }
        return Data(("Track name,Artist name,Duration (ms),Type,Playlist name,Playlist id\n" + rows.joined()).utf8)
    }

    private static func row(_ song: Song, type: String, playlist: String, id: String) -> String? {
        guard !song.title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return nil
        }
        let ms = song.seconds.isFinite && song.seconds > 0.0 ? Int(min(song.seconds, 86400.0) * 1000.0) : 0
        return "\(self.cell(song.title)),\(self.cell(song.artist)),\(ms),\(type),\(self.cell(playlist)),\(self.cell(id))\n"
    }

    private static func cell(_ text: String) -> String {
        let line = text.components(separatedBy: .newlines).joined(separator: " ")
        return "\"" + line.replacingOccurrences(of: "\"", with: "\"\"") + "\""
    }
}

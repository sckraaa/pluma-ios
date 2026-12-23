import Foundation

/// The songs of a library on this device, as the table of liked tracks the
/// server reads (plumaMusic.startTransfer of the server repository).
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

    public static let name = "library.csv"

    /// The last added is the first, as the liked tracks are listed; nil
    /// without a song.
    public static func data(_ songs: [Song]) -> Data? {
        let songs = songs.filter { !$0.title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
        guard !songs.isEmpty else {
            return nil
        }
        // Songs added together keep the order the library has them in.
        let sorted = songs.enumerated().sorted { lhs, rhs in
            lhs.element.added != rhs.element.added ? lhs.element.added > rhs.element.added : lhs.offset < rhs.offset
        }
        var text = "Track name,Artist name,Duration (ms),Type\n"
        for (_, song) in sorted {
            let ms = song.seconds.isFinite && song.seconds > 0.0 ? Int(min(song.seconds, 86400.0) * 1000.0) : 0
            text += "\(self.cell(song.title)),\(self.cell(song.artist)),\(ms),Favorite\n"
        }
        return Data(text.utf8)
    }

    private static func cell(_ text: String) -> String {
        let line = text.components(separatedBy: .newlines).joined(separator: " ")
        return "\"" + line.replacingOccurrences(of: "\"", with: "\"\"") + "\""
    }
}

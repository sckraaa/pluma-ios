import Foundation
import MediaPlayer
import PlumaMusicSupport

/// The library of Apple Music on this iPhone: the songs the person added there
/// and their playlists,
/// read with the system's permission and without their account.
enum PlumaMusicDeviceLibrary {
    enum Failure {
        /// The person has just said no.
        case refused
        /// The answer was no before: the system does not ask again.
        case denied
        case empty
    }

    /// The table of all of it, on the main queue.
    static func table(completion: @escaping (Data?, Failure?) -> Void) {
        let asked = MPMediaLibrary.authorizationStatus() == .notDetermined
        MPMediaLibrary.requestAuthorization { status in
            // A library of thousands takes a while to go through.
            DispatchQueue.global(qos: .userInitiated).async {
                guard status == .authorized else {
                    DispatchQueue.main.async {
                        completion(nil, asked ? .refused : .denied)
                    }
                    return
                }
                let songs = (MPMediaQuery.songs().items ?? []).map(self.song)
                let playlists = (MPMediaQuery.playlists().collections ?? []).compactMap { collection -> PlumaMusicSongTable.Playlist? in
                    // A mix Genius made up is not a list of the person.
                    guard let playlist = collection as? MPMediaPlaylist, !playlist.playlistAttributes.contains(.genius) else {
                        return nil
                    }
                    return PlumaMusicSongTable.Playlist(id: String(playlist.persistentID), title: playlist.name ?? "", songs: playlist.items.map(self.song))
                }
                let data = PlumaMusicSongTable.data(songs, playlists: playlists)
                DispatchQueue.main.async {
                    completion(data, data == nil ? .empty : nil)
                }
            }
        }
    }

    private static func song(_ item: MPMediaItem) -> PlumaMusicSongTable.Song {
        return PlumaMusicSongTable.Song(title: item.title ?? "", artist: item.artist ?? item.albumArtist ?? "", seconds: item.playbackDuration, added: item.dateAdded)
    }
}

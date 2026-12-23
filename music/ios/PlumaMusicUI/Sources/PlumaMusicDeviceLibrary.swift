import Foundation
import MediaPlayer
import PlumaMusicSupport

/// The library of Apple Music on this iPhone: what the person added there,
/// read with the system's permission and without their account.
enum PlumaMusicDeviceLibrary {
    enum Failure {
        /// The person has just said no.
        case refused
        /// The answer was no before: the system does not ask again.
        case denied
        case empty
    }

    /// The table of its songs, on the main queue.
    static func songs(completion: @escaping (Data?, Failure?) -> Void) {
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
                let songs = (MPMediaQuery.songs().items ?? []).map { item in
                    PlumaMusicSongTable.Song(title: item.title ?? "", artist: item.artist ?? item.albumArtist ?? "", seconds: item.playbackDuration, added: item.dateAdded)
                }
                let data = PlumaMusicSongTable.data(songs)
                DispatchQueue.main.async {
                    completion(data, data == nil ? .empty : nil)
                }
            }
        }
    }
}

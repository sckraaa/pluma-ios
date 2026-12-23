import Foundation
import SwiftSignalKit
import TelegramCore
import AccountContext
import UniversalMediaPlayer
import PlumaMusicSupport

/// The picture of the clip that plays, for whoever shows it: one place at a time.
public final class PlumaMusicClipPicture: Equatable {
    public static func ==(lhs: PlumaMusicClipPicture, rhs: PlumaMusicClipPicture) -> Bool {
        return lhs === rhs
    }

    public let node: MediaPlayerNode
    private let readyPromise = ValuePromise<Bool>(false, ignoreRepeated: true)

    /// Whether the first frame is there.
    public var isReady: Signal<Bool, NoError> {
        return self.readyPromise.get()
    }

    fileprivate init(player: MediaPlayer) {
        self.node = MediaPlayerNode()
        // The sound of a clip goes on when nobody looks at it.
        self.node.setCanPlaybackWithoutHierarchy(true)
        self.node.hasSentFramesToDisplay = { [weak self] in
            self?.readyPromise.set(true)
        }
        player.attachPlayerNode(self.node)
    }
}

/// The clip that plays instead of the sound of the current track, in the app's own player: the queue of the section and
/// the playlist of a chat give its file for the track's (`file(of:accountId:)`), and the player shows its picture. It is of
/// one track: the next one plays its sound again.
public final class PlumaMusicClipPlayback {
    public static let shared = PlumaMusicClipPlayback()

    private struct Clip {
        let accountId: AccountRecordId
        let trackId: Int64
        let file: TelegramMediaFile
    }

    private var clip: Clip?
    private let changedPipe = ValuePipe<Void>()
    private let picturePromise = ValuePromise<PlumaMusicClipPicture?>(nil)

    /// The clip came, or went away.
    public var changed: Signal<Void, NoError> {
        return self.changedPipe.signal()
    }

    public var picture: Signal<PlumaMusicClipPicture?, NoError> {
        return self.picturePromise.get()
    }

    private init() {
    }

    public func file(of trackId: Int64, accountId: AccountRecordId) -> TelegramMediaFile? {
        assert(Queue.mainQueue().isCurrent())
        guard let clip = self.clip, clip.trackId == trackId, clip.accountId == accountId else {
            return nil
        }
        return clip.file
    }

    /// `file`: the video as the server gave it.
    public func watch(_ track: PlumaMusicTrack, file: TelegramMediaFile, accountId: AccountRecordId) {
        assert(Queue.mainQueue().isCurrent())
        self.clip = Clip(accountId: accountId, trackId: track.id, file: track.clipFile(file))
        self.changedPipe.putNext(Void())
    }

    /// Back to the sound of the track.
    public func stop() {
        assert(Queue.mainQueue().isCurrent())
        if self.clip != nil {
            self.clip = nil
            self.changedPipe.putNext(Void())
        }
    }

    /// The player has come to a track; a playlist tells it before it shows its state.
    public func moved(to trackId: Int64?, accountId: AccountRecordId) {
        if let clip = self.clip, clip.accountId == accountId, clip.trackId != trackId {
            self.clip = nil
        }
    }

    /// The app's player plays `item` by `player` from now on (SharedMediaPlayer).
    public func started(_ item: SharedMediaPlaylistItem, player: MediaPlayer) {
        self.picturePromise.set(plumaMusicIsClip(item) ? PlumaMusicClipPicture(player: player) : nil)
    }
}

/// Whether an item of the app's player is the clip of a track.
public func plumaMusicIsClip(_ item: SharedMediaPlaylistItem) -> Bool {
    guard (item as? SharedMediaPlaylistTrackItem)?.plumaTrack != nil, case let .telegramFile(file, _, _)? = item.playbackData?.source else {
        return false
    }
    return file.media.isPlumaClip
}

/// Where the clip of a track takes over from its sound, or the sound from the clip: at the same second. nil for two items
/// that are not these.
public func plumaMusicTakeOver(from previous: SharedMediaPlaylistItem?, to item: SharedMediaPlaylistItem?, status: MediaPlayerStatus?) -> (position: Double, isPlaying: Bool)? {
    guard let previous, let item, let status, previous.playbackData != nil, let playbackData = item.playbackData, let track = plumaMusicTrack(of: item), plumaMusicTrack(of: previous)?.id == track.id, previous.id.isEqual(to: item.id), plumaMusicIsClip(previous) != plumaMusicIsClip(item) else {
        return nil
    }
    var duration = Double(track.duration)
    if case let .telegramFile(file, _, _) = playbackData.source, let fileDuration = file.media.duration {
        duration = fileDuration
    }
    return (PlumaMusicPosition.takeOver(status.position(), duration: duration), status.isPlayingOrWaiting)
}

import Foundation

/// The rules of the places in a track.
public enum PlumaMusicPosition {
    /// Where a clip starts that takes over at this second of the song, or the song from its clip, or a track that is gone
    /// on with: at the same second, or at the beginning where there is no such second.
    public static func takeOver(_ position: Double, duration: Double) -> Double {
        return duration > 0.0 && position >= duration - 2.0 ? 0.0 : max(0.0, position)
    }

    /// Where a jump of some seconds leads, within the track; one over the end stops just before it.
    public static func jump(from position: Double, by seconds: Double, duration: Double) -> Double {
        let target = position + seconds
        return max(0.0, duration > 0.0 ? min(target, max(0.0, duration - 1.0)) : target)
    }

    /// The shape of a clip's picture, within what a player has room for.
    public static func aspect(width: Double, height: Double) -> Double {
        guard width > 0.0, height > 0.0 else {
            return 16.0 / 9.0
        }
        return max(0.5, min(2.4, width / height))
    }
}

/// A size in no more than three digits: megabytes to 99, gigabytes from a hundred of them.
public enum PlumaMusicSize {
    public enum Unit {
        case megabytes
        case gigabytes
    }

    /// About how many bytes so many seconds take: the average of the server's files (219 kbit/s).
    public static func estimate(seconds: Int64) -> Int64 {
        return max(0, seconds) * 219_000 / 8
    }

    public static func rounded(bytes: Int64) -> (value: Double, fractionDigits: Int, unit: Unit) {
        let megabytes = Double(max(0, bytes)) / (1024.0 * 1024.0)
        if megabytes.rounded() < 100.0 {
            return (bytes > 0 ? max(1.0, megabytes.rounded()) : 0.0, 0, .megabytes)
        }
        let gigabytes = megabytes / 1024.0
        if gigabytes < 10.0 {
            return (gigabytes, 1, .gigabytes)
        }
        return (gigabytes.rounded(), 0, .gigabytes)
    }
}

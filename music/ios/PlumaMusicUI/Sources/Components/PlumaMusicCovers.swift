import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore

/// The pictures of the section: photos of the server, read as every photo of the app is, decoded at the size they are
/// shown at.
final class PlumaMusicCovers {
    /// When a picture whose loading broke off is asked for again, in seconds.
    private static let retryDelays: [Double] = [1.0, 3.0, 8.0, 20.0]

    private let engine: TelegramEngine
    private let cache = NSCache<NSString, UIImage>()
    /// The sizes a picture has been decoded at: any of them is better than an empty place.
    private let sides = Atomic<[Int64: [Int]]>(value: [:])
    private let late: PlumaMusicLateCovers

    init(engine: TelegramEngine) {
        self.engine = engine
        self.cache.totalCostLimit = 64 * 1024 * 1024
        self.late = PlumaMusicLateCovers(requests: engine.plumaMusic)
    }

    private func representation(_ image: TelegramMediaImage, pixelSide: CGFloat) -> TelegramMediaImageRepresentation? {
        let size = PixelDimensions(width: Int32(pixelSide), height: Int32(pixelSide))
        return imageRepresentationLargerThan(image.representations, size: size) ?? largestImageRepresentation(image.representations)
    }

    private static func key(_ id: Int64, side: Int) -> NSString {
        return "\(id)_\(side)" as NSString
    }

    /// A picture that is decoded already: of this size, or of the nearest one while this is being read.
    func cached(_ image: TelegramMediaImage, pixelSide: CGFloat) -> (image: UIImage, isExact: Bool)? {
        let id = image.imageId.id
        let side = Int(pixelSide)
        if let exact = self.cache.object(forKey: PlumaMusicCovers.key(id, side: side)) {
            return (exact, true)
        }
        let known = self.sides.with { $0[id] ?? [] }.sorted(by: { abs($0 - side) < abs($1 - side) })
        for other in known {
            if let picture = self.cache.object(forKey: PlumaMusicCovers.key(id, side: other)) {
                return (picture, false)
            }
        }
        return nil
    }

    /// Ends without a picture when it cannot be read.
    func load(_ image: TelegramMediaImage, pixelSide: CGFloat) -> Signal<UIImage, NoError> {
        guard let representation = self.representation(image, pixelSide: pixelSide) else {
            return .complete()
        }
        let engine = self.engine
        let cache = self.cache
        let sides = self.sides
        let id = image.imageId.id
        let side = Int(pixelSide)
        let reference = ImageMediaReference.standalone(media: image).resourceReference(representation.resource)
        func decode(_ bytes: Data?) -> UIImage? {
            guard let bytes, let decoded = decodeUntrustedImage(bytes, fillingPixelSize: CGSize(width: pixelSide, height: pixelSide)) else {
                return nil
            }
            let result = UIImage(cgImage: decoded)
            cache.setObject(result, forKey: PlumaMusicCovers.key(id, side: side), cost: decoded.bytesPerRow * decoded.height)
            let _ = sides.modify { current in
                var current = current
                if !(current[id]?.contains(side) ?? false) {
                    current[id, default: []].append(side)
                }
                return current
            }
            return result
        }
        // The value and the end of it come from one block: a queue that runs several at once may turn them round.
        func decoded(_ read: @escaping () -> Data?) -> Signal<UIImage, NoError> {
            return (Signal { subscriber in
                if let result = decode(read()) {
                    subscriber.putNext(result)
                }
                subscriber.putCompletion()
                return EmptyDisposable
            }) |> runOn(Queue.concurrentDefaultQueue())
        }
        if let local = representation.resource as? LocalFileReferenceMediaResource {
            // The picture of a downloaded track: the media cache needs no copy of it.
            return decoded {
                return try? Data(contentsOf: URL(fileURLWithPath: local.localFilePath))
            }
        }
        func fetch(_ attempt: Int) -> Signal<Never, NoError> {
            return engine.resources.fetch(reference: reference, userLocation: .other, userContentType: .image)
            |> ignoreValues
            |> `catch` { _ -> Signal<Never, NoError> in
                guard attempt < PlumaMusicCovers.retryDelays.count else {
                    return .complete()
                }
                return .complete()
                |> delay(PlumaMusicCovers.retryDelays[attempt], queue: Queue.concurrentDefaultQueue())
                |> then(fetch(attempt + 1))
            }
        }
        return Signal { subscriber in
            // The data is waited for before the fetch begins: one that ends at once would be missed.
            let data = (engine.resources.data(resource: EngineMediaResource(representation.resource))
            |> filter { $0.isComplete }
            |> take(1)
            |> mapToSignal { data in
                return decoded {
                    return data.read()
                }
            }).startStrict(next: { result in
                subscriber.putNext(result)
            }, completed: {
                subscriber.putCompletion()
            })
            let fetchDisposable = fetch(0).startStrict()
            return ActionDisposable {
                data.dispose()
                fetchDisposable.dispose()
            }
        }
    }

    /// The cover of a track that had none in the answer it came with; it ends when nobody finds one.
    func lateCover(trackId: Int64) -> Signal<TelegramMediaImage, NoError> {
        return self.late.cover(trackId: trackId)
    }

    func knownCover(of track: PlumaMusicTrack) -> TelegramMediaImage? {
        return track.cover ?? self.late.found(trackId: track.id)
    }

    /// Reads the small pictures of tracks that will be shown in a moment (the queue of the player).
    func prefetch(_ tracks: [PlumaMusicTrack], side: CGFloat) -> Signal<Never, NoError> {
        let pixelSide = ceil(side * UIScreenScale)
        return combineLatest(tracks.map { track -> Signal<Void, NoError> in
            let cover: Signal<TelegramMediaImage, NoError> = track.cover.flatMap { .single($0) } ?? self.lateCover(trackId: track.id)
            return cover
            |> deliverOnMainQueue
            |> mapToSignal { [weak self] image -> Signal<Void, NoError> in
                guard let self, self.cached(image, pixelSide: pixelSide)?.isExact != true else {
                    return .complete()
                }
                return self.load(image, pixelSide: pixelSide) |> map { _ in Void() }
            }
        })
        |> ignoreValues
    }
}

/// The covers that were not there yet when a track was shown: the server looks for the picture of what it has just met
/// beside the answer. The tracks on the screen that have none are asked for again, all in one request, until the picture is
/// found or the tries are over.
private final class PlumaMusicLateCovers {
    private static let delays: [Double] = [0.6, 1.5, 3.0, 6.0, 12.0, 25.0]
    private static let maxKept = 1000
    private static let maxAsked = 100

    private final class Wanted {
        let subscribers = Bag<(TelegramMediaImage?) -> Void>()
        var tries = 0
    }

    private let requests: PlumaMusicRequests
    private var wanted: [Int64: Wanted] = [:]
    private var known: [Int64: TelegramMediaImage] = [:]
    private var order: [Int64] = []
    private var timer: SwiftSignalKit.Timer?
    private let disposable = MetaDisposable()

    init(requests: PlumaMusicRequests) {
        self.requests = requests
    }

    deinit {
        self.timer?.invalidate()
        self.disposable.dispose()
    }

    func found(trackId: Int64) -> TelegramMediaImage? {
        return self.known[trackId]
    }

    func cover(trackId: Int64) -> Signal<TelegramMediaImage, NoError> {
        return Signal { [weak self] subscriber in
            assert(Queue.mainQueue().isCurrent())
            guard let self else {
                subscriber.putCompletion()
                return EmptyDisposable
            }
            if let image = self.known[trackId] {
                subscriber.putNext(image)
                subscriber.putCompletion()
                return EmptyDisposable
            }
            let item = self.wanted[trackId] ?? Wanted()
            self.wanted[trackId] = item
            let index = item.subscribers.add { image in
                if let image {
                    subscriber.putNext(image)
                }
                subscriber.putCompletion()
            }
            self.plan()
            return ActionDisposable { [weak self] in
                Queue.mainQueue().async {
                    item.subscribers.remove(index)
                    if item.subscribers.isEmpty, let self, self.wanted[trackId] === item {
                        self.wanted.removeValue(forKey: trackId)
                    }
                }
            }
        }
        |> runOn(Queue.mainQueue())
    }

    private func plan() {
        guard self.timer == nil, let tries = self.wanted.values.map(\.tries).min() else {
            return
        }
        let timer = SwiftSignalKit.Timer(timeout: PlumaMusicLateCovers.delays[min(tries, PlumaMusicLateCovers.delays.count - 1)], repeat: false, completion: { [weak self] in
            self?.ask()
        }, queue: .mainQueue())
        self.timer = timer
        timer.start()
    }

    private func ask() {
        // Those that have waited least go first: the rest have been asked for already.
        let ids = Array(self.wanted.sorted(by: { ($0.value.tries, $0.key) < ($1.value.tries, $1.key) }).map(\.key).prefix(PlumaMusicLateCovers.maxAsked))
        if ids.isEmpty {
            self.timer = nil
            return
        }
        self.disposable.set((self.requests.tracks(ids: ids)
        |> `catch` { _ -> Signal<[PlumaMusicTrack], NoError> in
            return .single([])
        }
        |> deliverOnMainQueue).startStrict(next: { [weak self] tracks in
            self?.answered(ids: ids, tracks: tracks)
        }))
    }

    private func answered(ids: [Int64], tracks: [PlumaMusicTrack]) {
        let covers = Dictionary(tracks.compactMap { track in track.cover.flatMap { (track.id, $0) } }, uniquingKeysWith: { first, _ in first })
        for id in ids {
            if let cover = covers[id] {
                self.keep(cover, trackId: id)
            }
            guard let item = self.wanted[id] else {
                continue
            }
            item.tries += 1
            let cover = covers[id]
            if cover != nil || item.tries >= PlumaMusicLateCovers.delays.count {
                self.wanted.removeValue(forKey: id)
                for subscriber in item.subscribers.copyItems() {
                    subscriber(cover)
                }
            }
        }
        self.timer = nil
        self.plan()
    }

    private func keep(_ cover: TelegramMediaImage, trackId: Int64) {
        if self.known.updateValue(cover, forKey: trackId) == nil {
            self.order.append(trackId)
            if self.order.count > PlumaMusicLateCovers.maxKept {
                self.known.removeValue(forKey: self.order.removeFirst())
            }
        }
    }
}

private final class PlumaMusicCoverLoader: ObservableObject {
    struct Source: Equatable {
        let image: TelegramMediaImage?
        /// Whose cover is looked for when it has none.
        let trackId: Int64?

        static func ==(lhs: Source, rhs: Source) -> Bool {
            return lhs.image?.imageId == rhs.image?.imageId && (lhs.image != nil || lhs.trackId == rhs.trackId)
        }
    }

    @Published private(set) var image: UIImage?
    private var source: Source?
    private var pixelSide: CGFloat = 0.0
    private let disposable = MetaDisposable()

    deinit {
        self.disposable.dispose()
    }

    func load(_ source: Source, pixelSide: CGFloat, covers: PlumaMusicCovers) {
        if self.source == source && self.pixelSide == pixelSide && (self.image != nil || (source.image == nil && source.trackId == nil)) {
            return
        }
        let isSame = self.source == source
        self.source = source
        self.pixelSide = pixelSide
        if let image = source.image {
            self.load(image, isSame: isSame, covers: covers)
        } else if let trackId = source.trackId {
            if !isSame {
                self.image = nil
            }
            self.disposable.set((covers.lateCover(trackId: trackId)
            |> deliverOnMainQueue).startStrict(next: { [weak self, weak covers] image in
                Queue.mainQueue().async {
                    if let self, let covers, self.source == source {
                        self.load(image, isSame: true, covers: covers)
                    }
                }
            }))
        } else {
            self.image = nil
            self.disposable.set(nil)
        }
    }

    private func load(_ image: TelegramMediaImage, isSame: Bool, covers: PlumaMusicCovers) {
        let cached = covers.cached(image, pixelSide: self.pixelSide)
        if let cached {
            self.image = cached.image
            if cached.isExact {
                self.disposable.set(nil)
                return
            }
        } else if !isSame {
            self.image = nil
        }
        self.disposable.set((covers.load(image, pixelSide: self.pixelSide)
        |> deliverOnMainQueue).startStrict(next: { [weak self] result in
            guard let self else {
                return
            }
            if self.image == nil {
                withAnimation(.easeOut(duration: 0.22)) {
                    self.image = result
                }
            } else {
                self.image = result
            }
        }))
    }
}

/// What a cover is of: its shape, and the symbol shown while there is no picture.
enum PlumaMusicCoverKind {
    case track
    case album
    case artist
    case playlist

    var symbol: String {
        switch self {
        case .track:
            return "music.note"
        case .album:
            return "square.stack"
        case .artist:
            return "music.mic"
        case .playlist:
            return "music.note.list"
        }
    }
}

/// A square picture (round for an artist). It says nothing to VoiceOver: the texts beside it do.
struct PlumaMusicCover: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var loader = PlumaMusicCoverLoader()

    private let source: PlumaMusicCoverLoader.Source
    private let kind: PlumaMusicCoverKind
    private let side: CGFloat
    private let radius: CGFloat
    private let isPlain: Bool

    /// `isPlain`: without the hairline and the symbol, for a picture that is a background.
    init(image: TelegramMediaImage?, kind: PlumaMusicCoverKind, side: CGFloat, radius: CGFloat = PlumaMusicTheme.cardRadius, isPlain: Bool = false) {
        self.source = PlumaMusicCoverLoader.Source(image: image, trackId: nil)
        self.kind = kind
        self.side = side
        self.radius = radius
        self.isPlain = isPlain
    }

    /// The cover of a track; one that is not known yet comes by itself when the server finds it.
    init(track: PlumaMusicTrack, side: CGFloat, radius: CGFloat = PlumaMusicTheme.cardRadius, isPlain: Bool = false) {
        self.source = PlumaMusicCoverLoader.Source(image: track.cover, trackId: track.id)
        self.kind = .track
        self.side = side
        self.radius = radius
        self.isPlain = isPlain
    }

    private var shape: RoundedRectangle {
        return RoundedRectangle(cornerRadius: self.kind == .artist ? self.side / 2.0 : self.radius, style: self.kind == .artist ? .circular : .continuous)
    }

    private func load(_ source: PlumaMusicCoverLoader.Source) {
        self.loader.load(source, pixelSide: min(1280.0, ceil(self.side * UIScreenScale)), covers: self.model.music.covers)
    }

    var body: some View {
        ZStack {
            self.model.theme.fill
            if let picture = self.loader.image {
                Image(uiImage: picture).resizable().scaledToFill().transition(.opacity)
            } else if !self.isPlain {
                Image(systemName: self.kind.symbol)
                .font(.system(size: self.side * 0.34, weight: .semibold))
                .foregroundColor(self.model.theme.tertiary)
            }
        }
        .frame(width: self.side, height: self.side)
        .clipShape(self.shape)
        .overlay(self.shape.strokeBorder(self.model.theme.pictureBorder, lineWidth: self.isPlain ? 0.0 : UIScreenPixel))
        .accessibilityHidden(true)
        .onAppear {
            self.load(self.source)
        }
        .onChange(of: self.source) { source in
            // What the closure has of the view itself is from before the change.
            self.load(source)
        }
    }
}

/// A cover the section paints itself, for what has no picture of its own (a mix, a genre). Its colours go by its place
/// (PlumaMusicPalette).
struct PlumaMusicPaintedCover: View {
    let colors: [UInt32]
    let title: String
    let side: CGFloat

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: PlumaMusicTheme.cardRadius, style: .continuous)
        ZStack(alignment: .bottomLeading) {
            PlumaMusicPaintedBackground(colors: self.colors, side: self.side)
            Text(self.title)
            .font(.system(size: max(12.0, self.side * 0.135), weight: .bold))
            .foregroundColor(.white)
            .shadow(color: .black.opacity(0.25), radius: 4.0)
            .lineLimit(3)
            .minimumScaleFactor(0.7)
            .padding(self.side * 0.09)
        }
        .frame(width: self.side, height: self.side)
        .clipShape(shape)
        .accessibilityHidden(true)
    }
}

/// The gradient, the light spot and the rings of a painted card.
struct PlumaMusicPaintedBackground: View {
    let colors: [UInt32]
    let side: CGFloat

    var body: some View {
        ZStack {
            LinearGradient(colors: [Color(rgb: self.colors[0]), Color(rgb: self.colors[1])], startPoint: .topLeading, endPoint: .bottomTrailing)
            Circle().fill(Color(rgb: self.colors[2]).opacity(0.75)).frame(width: self.side * 0.8).blur(radius: self.side * 0.16).offset(x: self.side * 0.3, y: -self.side * 0.28)
            Circle().stroke(Color.white.opacity(0.22), lineWidth: max(1.0, self.side * 0.012)).frame(width: self.side * 0.95).offset(x: -self.side * 0.38, y: self.side * 0.42)
            Circle().stroke(Color.white.opacity(0.14), lineWidth: max(1.0, self.side * 0.012)).frame(width: self.side * 0.62).offset(x: -self.side * 0.38, y: self.side * 0.42)
        }
    }
}

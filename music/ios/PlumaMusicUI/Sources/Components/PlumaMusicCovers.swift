import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore

/// The pictures of the section: photos of the server, read as every photo of the app is, decoded at the size they are
/// shown at.
final class PlumaMusicCovers {
    private let engine: TelegramEngine
    private let cache = NSCache<NSString, UIImage>()

    init(engine: TelegramEngine) {
        self.engine = engine
        self.cache.totalCostLimit = 48 * 1024 * 1024
    }

    private func representation(_ image: TelegramMediaImage, pixelSide: CGFloat) -> TelegramMediaImageRepresentation? {
        let size = PixelDimensions(width: Int32(pixelSide), height: Int32(pixelSide))
        return imageRepresentationLargerThan(image.representations, size: size) ?? largestImageRepresentation(image.representations)
    }

    private func key(_ image: TelegramMediaImage, pixelSide: CGFloat) -> NSString {
        return "\(image.imageId.id)_\(Int(pixelSide))" as NSString
    }

    func cached(_ image: TelegramMediaImage, pixelSide: CGFloat) -> UIImage? {
        return self.cache.object(forKey: self.key(image, pixelSide: pixelSide))
    }

    /// Ends without a picture when it cannot be read.
    func load(_ image: TelegramMediaImage, pixelSide: CGFloat) -> Signal<UIImage, NoError> {
        guard let representation = self.representation(image, pixelSide: pixelSide) else {
            return .complete()
        }
        let engine = self.engine
        let cache = self.cache
        let key = self.key(image, pixelSide: pixelSide)
        let reference = ImageMediaReference.standalone(media: image).resourceReference(representation.resource)
        func decode(_ bytes: Data?) -> UIImage? {
            guard let bytes, let decoded = decodeUntrustedImage(bytes, fillingPixelSize: CGSize(width: pixelSide, height: pixelSide)) else {
                return nil
            }
            let result = UIImage(cgImage: decoded)
            cache.setObject(result, forKey: key, cost: decoded.bytesPerRow * decoded.height)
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
            let fetch = engine.resources.fetch(reference: reference, userLocation: .other, userContentType: .image).startStrict()
            return ActionDisposable {
                data.dispose()
                fetch.dispose()
            }
        }
    }
}

private final class PlumaMusicCoverLoader: ObservableObject {
    @Published private(set) var image: UIImage?
    private var id: EngineMedia.Id?
    private let disposable = MetaDisposable()

    deinit {
        self.disposable.dispose()
    }

    func load(_ image: TelegramMediaImage?, pixelSide: CGFloat, covers: PlumaMusicCovers) {
        if self.id == image?.imageId && (self.image != nil || image == nil) {
            return
        }
        self.id = image?.imageId
        guard let image else {
            self.image = nil
            self.disposable.set(nil)
            return
        }
        if let cached = covers.cached(image, pixelSide: pixelSide) {
            self.image = cached
            self.disposable.set(nil)
            return
        }
        self.image = nil
        self.disposable.set((covers.load(image, pixelSide: pixelSide)
        |> deliverOnMainQueue).startStrict(next: { [weak self] result in
            self?.image = result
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

    let image: TelegramMediaImage?
    let kind: PlumaMusicCoverKind
    let side: CGFloat
    var radius: CGFloat = PlumaMusicTheme.cardRadius
    /// Without the hairline and the symbol: a picture that is a background.
    var isPlain = false

    private struct Picture: Equatable {
        let image: TelegramMediaImage?

        static func ==(lhs: Picture, rhs: Picture) -> Bool {
            return lhs.image?.imageId == rhs.image?.imageId
        }
    }

    private var shape: RoundedRectangle {
        return RoundedRectangle(cornerRadius: self.kind == .artist ? self.side / 2.0 : self.radius, style: self.kind == .artist ? .circular : .continuous)
    }

    private func load(_ image: TelegramMediaImage?) {
        self.loader.load(image, pixelSide: min(1280.0, ceil(self.side * UIScreenScale)), covers: self.model.music.covers)
    }

    var body: some View {
        ZStack {
            self.model.theme.fill
            if let picture = self.loader.image {
                Image(uiImage: picture).resizable().scaledToFill()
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
            self.load(self.image)
        }
        .onChange(of: Picture(image: self.image)) { picture in
            // What the closure has of the view itself is from before the change.
            self.load(picture.image)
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

import Foundation
import UIKit
import Display

/// The system's own choice of a photo, with its square cut. It needs no access to the library.
final class PlumaMusicPictureChooser: NSObject, ObservableObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
    /// The side of a cover the server keeps.
    private static let side: CGFloat = 1000.0

    private var chosen: ((Data) -> Void)?

    func choose(from window: Window1?, chosen: @escaping (Data) -> Void) {
        guard let window, UIImagePickerController.isSourceTypeAvailable(.photoLibrary) else {
            return
        }
        self.chosen = chosen
        let picker = UIImagePickerController()
        picker.sourceType = .photoLibrary
        picker.allowsEditing = true
        picker.delegate = self
        window.presentNative(picker)
    }

    /// The square in the middle, no larger than a cover has to be.
    private static func cover(of image: UIImage) -> Data? {
        let side = min(image.size.width, image.size.height)
        guard side > 0.0 else {
            return nil
        }
        let target = min(PlumaMusicPictureChooser.side, side * image.scale)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1.0
        format.opaque = true
        let scale = target / side
        let size = CGSize(width: image.size.width * scale, height: image.size.height * scale)
        return UIGraphicsImageRenderer(size: CGSize(width: target, height: target), format: format).jpegData(withCompressionQuality: 0.9, actions: { _ in
            image.draw(in: CGRect(origin: CGPoint(x: (target - size.width) * 0.5, y: (target - size.height) * 0.5), size: size))
        })
    }

    func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
        picker.dismiss(animated: true)
        let chosen = self.chosen
        self.chosen = nil
        if let image = (info[.editedImage] ?? info[.originalImage]) as? UIImage, let data = PlumaMusicPictureChooser.cover(of: image) {
            chosen?(data)
        }
    }

    func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
        picker.dismiss(animated: true)
        self.chosen = nil
    }
}

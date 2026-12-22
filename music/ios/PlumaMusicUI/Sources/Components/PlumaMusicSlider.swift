import Foundation
import SwiftUI

/// The line of the player (0...1): dragged from where it is and not to where the finger is, so that a second is easy to
/// hit; thicker while it is dragged.
struct PlumaMusicSlider: View {
    let value: Double
    /// The colour of the line.
    let ink: Color
    var thickness: CGFloat = 7.0
    var height: CGFloat = 30.0
    /// While the finger moves; `isFinal` when it leaves.
    let changed: (_ value: Double, _ isFinal: Bool) -> Void
    /// What VoiceOver says of the place, and how far one swipe goes.
    var accessibilityLabel = ""
    var accessibilityValue = ""
    var accessibilityStep: Double = 0.05

    @State private var dragged: (start: Double, value: Double)?

    var body: some View {
        GeometryReader { geometry in
            let width = max(1.0, geometry.size.width)
            let value = max(0.0, min(1.0, self.dragged?.value ?? self.value))
            ZStack(alignment: .leading) {
                Rectangle().fill(self.ink.opacity(0.25))
                Rectangle().fill(self.ink.opacity(self.dragged != nil ? 1.0 : 0.8)).frame(width: width * CGFloat(value))
            }
            .clipShape(Capsule())
            .frame(height: self.dragged != nil ? self.thickness * 2.0 : self.thickness)
            .frame(maxHeight: .infinity)
            .contentShape(Rectangle())
            .gesture(
                DragGesture(minimumDistance: 0.0)
                .onChanged { gesture in
                    let start = self.dragged?.start ?? value
                    let moved = max(0.0, min(1.0, start + Double(gesture.translation.width / width)))
                    if self.dragged == nil {
                        withAnimation(.easeInOut(duration: 0.15)) {
                            self.dragged = (start, moved)
                        }
                    } else {
                        self.dragged = (start, moved)
                    }
                    if gesture.translation.width != 0.0 {
                        self.changed(moved, false)
                    }
                }
                .onEnded { gesture in
                    let start = self.dragged?.start ?? value
                    let moved = max(0.0, min(1.0, start + Double(gesture.translation.width / width)))
                    withAnimation(.easeInOut(duration: 0.2)) {
                        self.dragged = nil
                    }
                    if gesture.translation.width != 0.0 {
                        self.changed(moved, true)
                    }
                }
            )
        }
        .frame(height: self.height)
        .environment(\.layoutDirection, .leftToRight)
        .accessibilityElement()
        .accessibilityLabel(Text(self.accessibilityLabel))
        .accessibilityValue(Text(self.accessibilityValue))
        .accessibilityAdjustableAction { direction in
            switch direction {
            case .increment:
                self.changed(min(1.0, self.value + self.accessibilityStep), true)
            case .decrement:
                self.changed(max(0.0, self.value - self.accessibilityStep), true)
            @unknown default:
                break
            }
        }
    }
}

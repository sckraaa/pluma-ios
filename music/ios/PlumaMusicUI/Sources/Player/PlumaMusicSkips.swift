import Foundation
import SwiftUI
import UIKit

/// The taps on the picture of the player: two at a side of it go five seconds back or on, each one more five seconds
/// more; a single tap is somebody else's.
final class PlumaMusicSkips: ObservableObject {
    struct Skip: Equatable {
        let isForward: Bool
        let seconds: Int
        /// Tells one skip from the next.
        let number: Int
    }

    private static let step = 5
    /// How soon the second tap comes, and how long a series of them goes on.
    private static let double: TimeInterval = 0.26
    private static let series: TimeInterval = 0.65

    @Published private(set) var skip: Skip?

    private var last: (isForward: Bool, time: TimeInterval)?
    private var single: DispatchWorkItem?
    private var number = 0

    /// `x`: where along the picture, from 0 at its left edge to 1. `skipped` gets the seconds, less than zero for back.
    func tap(at x: CGFloat, skipped: @escaping (Double) -> Void, single: @escaping () -> Void) {
        let now = CACurrentMediaTime()
        let side: Bool? = x < 0.4 ? false : (x > 0.6 ? true : nil)
        if let side, let last = self.last, last.isForward == side, now - last.time < (self.skip != nil ? PlumaMusicSkips.series : PlumaMusicSkips.double) {
            self.single?.cancel()
            self.single = nil
            self.last = (side, now)
            self.number += 1
            let number = self.number
            var seconds = PlumaMusicSkips.step
            if let skip = self.skip, skip.isForward == side {
                seconds += skip.seconds
            }
            self.skip = Skip(isForward: side, seconds: seconds, number: number)
            PlumaMusicHaptic.tap()
            skipped(Double(side ? PlumaMusicSkips.step : -PlumaMusicSkips.step))
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.78) { [weak self] in
                if let self, self.number == number {
                    self.skip = nil
                    self.last = nil
                }
            }
            return
        }
        self.single?.cancel()
        self.last = side.map { ($0, now) }
        guard side != nil else {
            self.single = nil
            single()
            return
        }
        let work = DispatchWorkItem { [weak self] in
            self?.single = nil
            single()
        }
        self.single = work
        DispatchQueue.main.asyncAfter(deadline: .now() + PlumaMusicSkips.double, execute: work)
    }
}

/// What a skip shows at its side of the picture: a wave from under the finger, arrows and the seconds.
struct PlumaMusicSkipWaves: View {
    @ObservedObject var skips: PlumaMusicSkips

    var body: some View {
        GeometryReader { geometry in
            ZStack {
                if let skip = self.skips.skip {
                    PlumaMusicSkipWave(skip: skip)
                    .frame(width: geometry.size.width * 0.42, height: geometry.size.height)
                    .position(x: geometry.size.width * (skip.isForward ? 0.79 : 0.21), y: geometry.size.height * 0.5)
                    .id(skip.isForward)
                    .transition(.opacity)
                }
            }
            .animation(.easeOut(duration: 0.24), value: self.skips.skip == nil)
        }
        .environment(\.layoutDirection, .leftToRight)
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }
}

private struct PlumaMusicSkipWave: View {
    let skip: PlumaMusicSkips.Skip

    @State private var isSpread = false
    @State private var light = 0

    private func pulse() {
        self.isSpread = false
        withAnimation(.easeOut(duration: 0.52)) {
            self.isSpread = true
        }
        for index in 0 ..< 4 {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.11 * Double(index)) {
                withAnimation(.easeOut(duration: 0.12)) {
                    self.light = index
                }
            }
        }
    }

    var body: some View {
        GeometryReader { geometry in
            let side = max(geometry.size.width, geometry.size.height) * 1.5
            ZStack {
                Circle().fill(Color.white.opacity(0.2))
                .frame(width: side, height: side)
                .scaleEffect(self.isSpread ? 1.0 : 0.35)
                .position(x: self.skip.isForward ? geometry.size.width * 0.5 + side * 0.28 : geometry.size.width * 0.5 - side * 0.28, y: geometry.size.height * 0.5)
                VStack(spacing: 6.0) {
                    HStack(spacing: 1.0) {
                        ForEach(0 ..< 3) { index in
                            Image(systemName: "play.fill").font(.system(size: 15.0))
                            .opacity(self.light == index ? 1.0 : 0.45)
                        }
                    }
                    .scaleEffect(x: self.skip.isForward ? 1.0 : -1.0)
                    Text("\(self.skip.isForward ? "+" : "−")\(self.skip.seconds)").font(.system(size: 17.0, weight: .bold).monospacedDigit())
                }
                .foregroundColor(.white)
                .shadow(color: .black.opacity(0.4), radius: 5.0)
                .position(x: geometry.size.width * 0.5, y: geometry.size.height * 0.5)
            }
            .frame(width: geometry.size.width, height: geometry.size.height)
        }
        .onAppear(perform: self.pulse)
        .onChange(of: self.skip.number) { _ in
            self.pulse()
        }
    }
}

/// Taps with their place; what is around it still gets its drags.
struct PlumaMusicTapArea: UIViewRepresentable {
    /// Where along the view, from 0 at its left edge to 1.
    let tapped: (CGFloat) -> Void

    final class Coordinator: NSObject {
        var tapped: ((CGFloat) -> Void)?

        @objc func tap(_ recognizer: UITapGestureRecognizer) {
            if let view = recognizer.view, view.bounds.width > 0.0 {
                self.tapped?(recognizer.location(in: view).x / view.bounds.width)
            }
        }
    }

    func makeCoordinator() -> Coordinator {
        return Coordinator()
    }

    func makeUIView(context: Context) -> UIView {
        let view = UIView()
        view.addGestureRecognizer(UITapGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.tap(_:))))
        return view
    }

    func updateUIView(_ view: UIView, context: Context) {
        context.coordinator.tapped = self.tapped
    }
}

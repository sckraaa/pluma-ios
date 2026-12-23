import Foundation
import SwiftUI
import UIKit
import Display

/// The touch of the section's actions, by the app's own feedback.
enum PlumaMusicHaptic {
    private static let feedback = HapticFeedback()

    /// A step: a screen under the finger, a track of a queue.
    static func tick() {
        self.feedback.tap()
    }

    static func tap() {
        self.feedback.impact(.light)
    }

    static func success() {
        self.feedback.success()
    }

    static func error() {
        self.feedback.error()
    }
}

/// One line of text. A text that is longer than its place glides through it, again and again, when `isGliding`; it ends
/// with dots otherwise, and when the person asked the system for less motion.
struct PlumaMusicLine: View {
    private static let speed: Double = 32.0
    private static let pause: Double = 1.8
    private static let gap: CGFloat = 44.0
    private static let fade: CGFloat = 14.0

    let text: String
    let font: SwiftUI.Font
    let color: Color
    var isGliding = true

    @Environment(\.accessibilityReduceMotion) private var isMotionReduced
    @State private var textWidth: CGFloat = 0.0
    @State private var width: CGFloat = 0.0
    @State private var start = Date()

    private var isLong: Bool {
        return self.textWidth > self.width + 1.0 && self.width > 0.0
    }

    private var label: some View {
        Text(self.text).font(self.font).foregroundColor(self.color).lineLimit(1)
    }

    private func offset(_ date: Date) -> CGFloat {
        let way = Double(self.textWidth + PlumaMusicLine.gap)
        let period = PlumaMusicLine.pause + way / PlumaMusicLine.speed
        let time = max(0.0, date.timeIntervalSince(self.start)).truncatingRemainder(dividingBy: period)
        return CGFloat(max(0.0, time - PlumaMusicLine.pause) * PlumaMusicLine.speed)
    }

    var body: some View {
        let glides = self.isGliding && self.isLong && !self.isMotionReduced
        // The text itself keeps the place, and says it to VoiceOver.
        self.label
        .opacity(glides ? 0.0 : 1.0)
        .background {
            GeometryReader { geometry in
                Color.clear.preference(key: PlumaMusicWidthKey.self, value: geometry.size.width)
            }
        }
        .onPreferenceChange(PlumaMusicWidthKey.self) { value in
            self.width = value
        }
        .background {
            self.label.fixedSize().hidden()
            .background {
                GeometryReader { geometry in
                    Color.clear.preference(key: PlumaMusicTextWidthKey.self, value: geometry.size.width)
                }
            }
            .onPreferenceChange(PlumaMusicTextWidthKey.self) { value in
                self.textWidth = value
            }
            .accessibilityHidden(true)
        }
        .overlay(alignment: .leading) {
            if glides {
                TimelineView(.animation) { context in
                    let offset = self.offset(context.date)
                    Color.clear
                    .overlay(alignment: .leading) {
                        HStack(spacing: PlumaMusicLine.gap) {
                            self.label.fixedSize()
                            self.label.fixedSize()
                        }
                        .offset(x: -offset)
                    }
                    .mask {
                        HStack(spacing: 0.0) {
                            LinearGradient(colors: [.black.opacity(offset > 0.0 ? 0.0 : 1.0), .black], startPoint: .leading, endPoint: .trailing).frame(width: PlumaMusicLine.fade)
                            Color.black
                            LinearGradient(colors: [.black, .black.opacity(0.0)], startPoint: .leading, endPoint: .trailing).frame(width: PlumaMusicLine.fade)
                        }
                    }
                }
                .environment(\.layoutDirection, .leftToRight)
                .accessibilityHidden(true)
            }
        }
        .onChange(of: self.text) { _ in
            self.start = Date()
        }
        .onChange(of: glides) { _ in
            self.start = Date()
        }
    }
}

private struct PlumaMusicWidthKey: PreferenceKey {
    static let defaultValue: CGFloat = 0.0

    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

private struct PlumaMusicTextWidthKey: PreferenceKey {
    static let defaultValue: CGFloat = 0.0

    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

/// The outline of what is on its way: grey shapes with a light that runs over them.
struct PlumaMusicSkeleton: View {
    enum Kind {
        /// Rows with a picture and two lines.
        case rows
        /// Shelves of cards under their titles.
        case shelves
        /// Cards in a grid.
        case grid
    }

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @Environment(\.accessibilityReduceMotion) private var isMotionReduced
    let kind: Kind
    @State private var isLit = false

    private func block(_ width: CGFloat?, _ height: CGFloat, radius: CGFloat = 5.0) -> some View {
        RoundedRectangle(cornerRadius: radius, style: .continuous).fill(self.model.theme.fill).frame(width: width, height: height)
    }

    private func card(_ side: CGFloat) -> some View {
        VStack(alignment: .leading, spacing: 7.0) {
            self.block(side, side, radius: PlumaMusicTheme.cardRadius)
            self.block(side * 0.7, 12.0)
            self.block(side * 0.45, 12.0)
        }
    }

    @ViewBuilder private var shapes: some View {
        switch self.kind {
        case .rows:
            VStack(alignment: .leading, spacing: 0.0) {
                ForEach(0 ..< 9, id: \.self) { index in
                    HStack(spacing: 12.0) {
                        self.block(48.0, 48.0, radius: PlumaMusicTheme.pictureRadius)
                        VStack(alignment: .leading, spacing: 8.0) {
                            self.block(CGFloat(120 + (index * 47) % 90), 13.0)
                            self.block(CGFloat(80 + (index * 31) % 60), 11.0)
                        }
                    }
                    .frame(height: self.model.theme.height(60.0))
                }
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
            .padding(.top, 8.0)
        case .shelves:
            VStack(alignment: .leading, spacing: 0.0) {
                ForEach(0 ..< 3, id: \.self) { index in
                    self.block(CGFloat(150 + index * 26), 20.0).padding(.top, 32.0).padding(.bottom, 14.0)
                    HStack(alignment: .top, spacing: PlumaMusicTheme.shelfSpacing) {
                        ForEach(0 ..< 4, id: \.self) { _ in
                            self.card(PlumaMusicTheme.card)
                        }
                    }
                }
            }
            .padding(.leading, PlumaMusicTheme.margin)
            .fixedSize(horizontal: true, vertical: false)
        case .grid:
            PlumaMusicGrid { width in
                ForEach(0 ..< 6, id: \.self) { _ in
                    self.card(width)
                }
            }
            .padding(.top, 16.0)
        }
    }

    var body: some View {
        self.shapes
        .frame(maxWidth: .infinity, alignment: .leading)
        .opacity(self.isLit ? 0.5 : 1.0)
        .frame(width: self.model.contentWidth > 0.0 ? self.model.contentWidth : nil, alignment: .leading)
        .clipped()
        .onAppear {
            if !self.isMotionReduced {
                withAnimation(.easeInOut(duration: 0.85).repeatForever(autoreverses: true)) {
                    self.isLit = true
                }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(self.model.strings.Channel_NotificationLoading))
        .allowsHitTesting(false)
    }
}

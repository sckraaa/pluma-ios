import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import UniversalMediaPlayer
import PlumaMusicPlayback
import PlumaMusicSupport

/// The picture of the clip in a view of the section. It is in one place at a time: the one that asked last.
struct PlumaMusicClipSurface: UIViewRepresentable {
    let picture: PlumaMusicClipPicture
    /// Whether it is here and not on the full screen.
    let isHere: Bool

    final class Host: UIView {
        var picture: PlumaMusicClipPicture?

        func update(_ picture: PlumaMusicClipPicture, isHere: Bool) {
            if self.picture !== picture {
                if let previous = self.picture, previous.node.view.superview === self {
                    previous.node.view.removeFromSuperview()
                }
                self.picture = picture
            }
            if isHere, picture.node.view.superview !== self {
                self.addSubview(picture.node.view)
            }
            self.setNeedsLayout()
        }

        override func layoutSubviews() {
            super.layoutSubviews()
            if let view = self.picture?.node.view, view.superview === self {
                self.picture?.node.frame = self.bounds
            }
        }
    }

    func makeUIView(context: Context) -> Host {
        let view = Host()
        view.isUserInteractionEnabled = false
        view.clipsToBounds = true
        return view
    }

    func updateUIView(_ view: Host, context: Context) {
        view.update(self.picture, isHere: self.isHere)
    }
}

/// Which way the queue goes, for the covers that change places. It is read as they move, not when they were drawn.
final class PlumaMusicTravel {
    /// 1 to the next track, -1 to the one before.
    var direction: CGFloat = 1.0
}

private struct PlumaMusicTravelModifier: ViewModifier, Animatable {
    let travel: PlumaMusicTravel
    let width: CGFloat
    /// 0 in its place; 1 not yet there; -1 gone.
    var phase: CGFloat

    var animatableData: CGFloat {
        get {
            return self.phase
        }
        set {
            self.phase = newValue
        }
    }

    func body(content: Content) -> some View {
        // The new one comes the whole way from its side; the old one steps back a third of it and fades.
        let way = self.phase > 0.0 ? self.phase : self.phase * 0.35
        content
        .offset(x: self.width * way * self.travel.direction)
        .opacity(self.phase < 0.0 ? Double(1.0 + self.phase) : 1.0)
    }
}

/// The place of the cover in the player: the cover, that slides as the tracks change, and the clip, that takes its place
/// and its own shape.
struct PlumaMusicStage<Cover: View>: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var player: PlumaMusicPlayerModel
    let item: PlumaMusicPlayerModel.Item
    let margin: CGFloat
    let isPlaying: Bool
    let openFullScreen: () -> Void
    let cover: (CGFloat) -> Cover

    @StateObject private var skips = PlumaMusicSkips()

    private func clipSize(_ size: CGSize) -> CGSize {
        let aspect = self.player.clipAspect
        let width = max(1.0, size.width - self.margin * 2.0)
        let height = max(1.0, min(width / aspect, size.height - 24.0))
        return CGSize(width: floor(min(width, height * aspect)), height: floor(height))
    }

    var body: some View {
        GeometryReader { geometry in
            let side = max(1.0, floor(min(geometry.size.width - self.margin * 2.0, geometry.size.height - 24.0)))
            let isClip = self.player.isClipShown
            let size = isClip ? self.clipSize(geometry.size) : CGSize(width: side, height: side)
            ZStack {
                if !isClip {
                    self.cover(side)
                    .shadow(color: .black.opacity(0.35), radius: 28.0, y: 16.0)
                    .scaleEffect(self.isPlaying ? 1.0 : 0.86)
                    .animation(.spring(response: 0.5, dampingFraction: 0.7), value: self.isPlaying)
                    .id(self.item.key)
                    .transition(.asymmetric(
                        insertion: .modifier(active: PlumaMusicTravelModifier(travel: self.player.travel, width: geometry.size.width, phase: 1.0), identity: PlumaMusicTravelModifier(travel: self.player.travel, width: geometry.size.width, phase: 0.0)),
                        removal: .modifier(active: PlumaMusicTravelModifier(travel: self.player.travel, width: geometry.size.width, phase: -1.0), identity: PlumaMusicTravelModifier(travel: self.player.travel, width: geometry.size.width, phase: 0.0))
                    ))
                }
                if let picture = self.player.clipPicture {
                    // It is under the cover until its first frame is there.
                    PlumaMusicClipSurface(picture: picture, isHere: !self.player.isFullScreen)
                    .frame(width: size.width, height: size.height)
                    .background(Color.black)
                    .clipShape(RoundedRectangle(cornerRadius: PlumaMusicTheme.cardRadius, style: .continuous))
                    .shadow(color: .black.opacity(0.35), radius: 28.0, y: 16.0)
                    .opacity(isClip ? 1.0 : 0.0)
                    .zIndex(isClip ? 1.0 : -1.0)
                }
                PlumaMusicSkipWaves(skips: self.skips)
                .frame(width: size.width, height: size.height)
                .clipShape(RoundedRectangle(cornerRadius: PlumaMusicTheme.cardRadius, style: .continuous))
                .zIndex(2.0)
                PlumaMusicTapArea { x in
                    self.skips.tap(at: x, skipped: self.player.jump(by:), single: {
                        if self.player.isClipShown {
                            self.openFullScreen()
                        }
                    })
                }
                .frame(width: size.width, height: size.height)
                .zIndex(3.0)
                .accessibilityHidden(!isClip)
                .accessibilityAddTraits(.isButton)
                .accessibilityLabel(Text(self.model.strings.Pluma_Music_Clip))
            }
            .frame(width: geometry.size.width, height: geometry.size.height)
            .animation(.timingCurve(0.22, 0.8, 0.28, 1.0, duration: 0.46), value: isClip)
            .animation(.timingCurve(0.22, 0.8, 0.28, 1.0, duration: 0.42), value: self.item.key)
        }
    }
}

/// The song or its clip: two signs in one capsule with a mark under the one that is on.
struct PlumaMusicClipSwitch: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var player: PlumaMusicPlayerModel
    let ink: Color

    private func side(_ symbol: String, isClip: Bool, _ title: String) -> some View {
        let isOn = self.player.wantsClip == isClip
        return Button {
            PlumaMusicHaptic.tick()
            self.player.setWantsClip(isClip)
        } label: {
            ZStack {
                if isClip && self.player.isPreparingClip {
                    ProgressView().progressViewStyle(CircularProgressViewStyle(tint: self.ink)).scaleEffect(0.75)
                } else {
                    Image(systemName: symbol).font(.system(size: 14.0, weight: .semibold)).foregroundColor(self.ink.opacity(isOn ? 1.0 : 0.6))
                }
            }
            .frame(width: 50.0, height: 28.0)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(title))
        .accessibilityAddTraits(isOn ? [.isButton, .isSelected] : .isButton)
    }

    var body: some View {
        HStack(spacing: 0.0) {
            self.side("music.note", isClip: false, self.model.strings.Pluma_Music_Song)
            self.side("play.rectangle.fill", isClip: true, self.player.isPreparingClip ? self.model.strings.Pluma_Music_ClipPreparing : self.model.strings.Pluma_Music_Clip)
        }
        .background(alignment: .leading) {
            Capsule().fill(self.ink.opacity(0.18)).frame(width: 50.0, height: 28.0)
            .offset(x: self.player.wantsClip ? 50.0 : 0.0)
            .animation(.spring(response: 0.32, dampingFraction: 0.8), value: self.player.wantsClip)
        }
        .padding(2.0)
        .background(self.ink.opacity(0.12), in: Capsule())
        .environment(\.layoutDirection, .leftToRight)
    }
}

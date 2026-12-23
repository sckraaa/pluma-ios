import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import AccountContext
import UniversalMediaPlayer
import PlumaMusicPlayback
import PlumaMusicSupport

/// The clip on the whole screen, lying on its side as the videos of the app do: the phone is turned with the app, and back
/// as it closes.
final class PlumaMusicClipScreen: PlumaMusicHostScreen {
    private let playerModel: PlumaMusicPlayerModel
    private let turns: Bool
    private var isClosing = false

    init(context: AccountContext, player: PlumaMusicPlayerModel) {
        self.playerModel = player
        self.turns = UIDevice.current.userInterfaceIdiom == .phone && player.clipAspect > 1.0
        super.init(context: context, hasNavigationBar: false)
        self.statusBar.statusBarStyle = .Hide
        self.supportedOrientations = ViewControllerSupportedOrientations(regularSize: .all, compactSize: .allButUpsideDown)
    }

    required init(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        self.turnBack()
    }

    override func backgroundColor(_ theme: PresentationTheme) -> UIColor {
        return .black
    }

    override func presentationDataUpdated(_ presentationData: PresentationData) {
        self.statusBar.statusBarStyle = .Hide
    }

    override func makeContent() -> AnyView {
        return AnyView(PlumaMusicClipFullView(player: self.playerModel, close: { [weak self] in
            self?.close()
        }))
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        if self.turns {
            self.context.sharedContext.applicationBindings.forceOrientation(.landscapeRight)
        }
    }

    private func turnBack() {
        if self.turns && !self.isClosing {
            self.isClosing = true
            self.context.sharedContext.applicationBindings.forceOrientation(.portrait)
        }
    }

    func close() {
        self.turnBack()
        self.playerModel.isFullScreen = false
        self.dismiss()
    }
}

private struct PlumaMusicClipFullView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var player: PlumaMusicPlayerModel
    let close: () -> Void

    @StateObject private var skips = PlumaMusicSkips()
    @State private var isControlled = true
    @State private var hideNumber = 0
    @State private var dragged: Double?

    private var isPlaying: Bool {
        return self.player.status?.isPlayingOrWaiting ?? false
    }

    private func size(_ size: CGSize) -> CGSize {
        let aspect = self.player.clipAspect
        let width = min(size.width, size.height * aspect)
        return CGSize(width: width, height: width / aspect)
    }

    private func setIsControlled(_ value: Bool) {
        withAnimation(.easeInOut(duration: 0.22)) {
            self.isControlled = value
        }
        self.hideLater()
    }

    /// The controls leave the picture alone when nobody needs them.
    private func hideLater() {
        self.hideNumber += 1
        let number = self.hideNumber
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.8) {
            if self.hideNumber == number && self.isControlled && self.isPlaying && self.dragged == nil {
                withAnimation(.easeInOut(duration: 0.22)) {
                    self.isControlled = false
                }
            }
        }
    }

    private var names: some View {
        HStack {
            VStack(alignment: .leading, spacing: 2.0) {
                Text(self.player.item?.title ?? "").font(.system(size: 17.0, weight: .semibold)).lineLimit(1)
                Text(self.player.item?.performer ?? "").font(.system(size: 14.0)).opacity(0.75).lineLimit(1)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 0.0)
        }
        .padding(.top, 18.0)
    }

    private var line: some View {
        TimelineView(.periodic(from: Date(), by: 0.25)) { _ in
            let status = self.player.status
            let duration = max(1.0, status?.duration ?? 1.0)
            let position = self.dragged.flatMap { $0 * duration } ?? status?.position() ?? 0.0
            HStack(spacing: 14.0) {
                Text(plumaMusicDurationText(Int32(position))).font(.system(size: 13.0, weight: .semibold).monospacedDigit()).accessibilityHidden(true)
                PlumaMusicSlider(value: position / duration, ink: .white, changed: { value, isFinal in
                    if isFinal {
                        self.player.seek(to: value * duration)
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                            self.dragged = nil
                            self.hideLater()
                        }
                    }
                    self.dragged = value
                }, accessibilityLabel: self.model.strings.VoiceOver_Media_PlaybackPlay, accessibilityValue: plumaMusicDurationText(Int32(position)))
                Text(plumaMusicDurationText(Int32(duration))).font(.system(size: 13.0, weight: .semibold).monospacedDigit()).accessibilityHidden(true)
                Button {
                    PlumaMusicHaptic.tap()
                    self.close()
                } label: {
                    Image(systemName: "arrow.down.right.and.arrow.up.left").font(.system(size: 18.0, weight: .semibold)).frame(width: 44.0, height: 44.0).contentShape(Rectangle())
                }
                .buttonStyle(PlumaMusicPressStyle())
                .accessibilityLabel(Text(self.model.strings.Common_Close))
            }
        }
        .environment(\.layoutDirection, .leftToRight)
        .padding(.bottom, max(10.0, self.model.insets.bottom))
    }

    private var controls: some View {
        ZStack {
            VStack {
                LinearGradient(colors: [.black.opacity(0.55), .clear], startPoint: .top, endPoint: .bottom).frame(height: 110.0)
                Spacer()
                LinearGradient(colors: [.clear, .black.opacity(0.65)], startPoint: .top, endPoint: .bottom).frame(height: 130.0)
            }
            .allowsHitTesting(false)
            VStack {
                self.names
                Spacer()
                self.line
            }
            .padding(.leading, max(24.0, self.model.insets.left))
            .padding(.trailing, max(24.0, self.model.insets.right))
            Button {
                PlumaMusicHaptic.tap()
                self.player.toggle()
                self.hideLater()
            } label: {
                Image(systemName: self.isPlaying ? "pause.fill" : "play.fill").font(.system(size: 30.0))
                .frame(width: 68.0, height: 68.0)
                .background(.black.opacity(0.4), in: Circle())
                .contentShape(Circle())
            }
            .buttonStyle(PlumaMusicPressStyle())
            .accessibilityLabel(Text(self.isPlaying ? self.model.strings.VoiceOver_Media_PlaybackPause : self.model.strings.VoiceOver_Media_PlaybackPlay))
        }
        .foregroundColor(.white)
    }

    var body: some View {
        GeometryReader { geometry in
            ZStack {
                Color.black
                if let picture = self.player.clipPicture {
                    let size = self.size(geometry.size)
                    PlumaMusicClipSurface(picture: picture, isHere: self.player.isFullScreen)
                    .frame(width: size.width, height: size.height)
                }
                PlumaMusicSkipWaves(skips: self.skips)
                PlumaMusicTapArea { x in
                    self.skips.tap(at: x, skipped: self.player.jump(by:), single: {
                        self.setIsControlled(!self.isControlled)
                    })
                }
                .accessibilityHidden(true)
                if self.isControlled {
                    self.controls.transition(.opacity)
                }
            }
            .frame(width: geometry.size.width, height: geometry.size.height)
        }
        .ignoresSafeArea()
        .environment(\.colorScheme, .dark)
        .onAppear(perform: self.hideLater)
        .onChange(of: self.isPlaying) { isPlaying in
            if isPlaying {
                self.hideLater()
            } else {
                self.setIsControlled(true)
            }
        }
        .onChange(of: self.player.isClipOn) { isOn in
            // The next track has the cover again.
            if !isOn {
                self.close()
            }
        }
    }
}

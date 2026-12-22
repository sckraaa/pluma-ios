import Foundation
import UIKit
import Display
import ObjectiveC
import SwiftSignalKit
import TelegramCore
import AccountContext
import TelegramPresentationData
import UndoUI
import PlumaMusicSupport

/// The Music section (ADR 0077 of the server repository, sections 10 and 11).
public enum PlumaMusic {
    /// Whether this account has the section: the server's app config says so and this build declares that it reads the
    /// section's constructors.
    public static func isEnabled(context: AccountContext) -> Signal<Bool, NoError> {
        return combineLatest(context.engine.data.subscribe(TelegramEngine.EngineData.Item.Configuration.App()), context.engine.plumaMusic.isDeclared)
        |> map { appConfiguration, isDeclared -> Bool in
            return isDeclared && plumaMusicIsOn(appConfiguration: appConfiguration)
        }
        |> distinctUntilChanged
    }

    /// The same as it is known at the start, for the tabs the app opens with. The capability is not known yet then; a
    /// build that does not declare it loses the tab in a moment (`isEnabled`).
    public static func isEnabledAtStart(context: AccountContext) -> Bool {
        return plumaMusicIsOn(appConfiguration: context.currentAppConfiguration.with { $0 })
    }

    /// The section's tab.
    public static func makeTabController(context: AccountContext) -> ViewController {
        return PlumaMusicTabScreen(context: context)
    }

    /// Plays the row of the queue the app's player shows; false when the queue is not the section's.
    public static func playQueueTrack(context: AccountContext, playlistLocation: SharedMediaPlaylistLocation?, messageId: EngineMessage.Id) -> Bool {
        return PlumaMusicContext.get(context).player.playQueueTrack(location: playlistLocation, messageId: messageId)
    }

    /// Whether a message of the app's player is a track of the section, whose document is in no chat and no profile.
    public static func isTrack(context: AccountContext, playlistLocation: SharedMediaPlaylistLocation?) -> Bool {
        return PlumaMusicContext.get(context).player.isOwn(location: playlistLocation)
    }
}

/// What the section keeps for an account while its context lives.
final class PlumaMusicContext {
    private(set) weak var accountContext: AccountContext?
    let requests: PlumaMusicRequests
    let player: PlumaMusicPlayer
    let library: PlumaMusicLibrary
    let covers: PlumaMusicCovers
    let home: PlumaMusicHomeModel

    private static var associationKey: UInt8 = 0

    static func get(_ context: AccountContext) -> PlumaMusicContext {
        assert(Queue.mainQueue().isCurrent())
        if let current = objc_getAssociatedObject(context, &self.associationKey) as? PlumaMusicContext {
            return current
        }
        let value = PlumaMusicContext(context: context)
        objc_setAssociatedObject(context, &self.associationKey, value, .OBJC_ASSOCIATION_RETAIN)
        return value
    }

    /// Says over whatever screen is there that a track cannot be played: it may have been the queue that came to it.
    private func showFailure(_ track: PlumaMusicTrack, _ error: PlumaMusicError) {
        guard let context = self.accountContext, let navigationController = context.sharedContext.mainWindow?.viewController as? NavigationController else {
            return
        }
        let presentationData = context.sharedContext.currentPresentationData.with { $0 }
        let strings = presentationData.strings
        let text: String
        switch error {
        case .trackUnavailable, .notFound:
            text = strings.Pluma_Music_TrackUnavailable
        case .preparing:
            text = strings.Pluma_Music_PreparingLong
        case .unavailable, .limitExceeded, .titleInvalid, .aboutTooLong:
            text = strings.Pluma_Music_PlayFailed
        }
        navigationController.presentOverlay(controller: UndoOverlayController(presentationData: presentationData, content: .info(title: track.title, text: text, timeout: 4.0, customUndoText: nil), elevatedLayout: true, action: { _ in
            return true
        }))
    }

    private init(context: AccountContext) {
        self.accountContext = context
        self.requests = context.engine.plumaMusic
        self.library = PlumaMusicLibrary(requests: self.requests, updates: context.account.stateManager.plumaMusicUpdates())
        self.player = PlumaMusicPlayer(context: context)
        self.covers = PlumaMusicCovers(engine: context.engine)
        self.home = PlumaMusicHomeModel(requests: self.requests)
        self.player.trackFailed = { [weak self] track, error in
            self?.showFailure(track, error)
        }
    }
}

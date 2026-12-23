import Foundation
import Combine
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import AccountContext
import PlumaMusicSupport

/// What the person makes of a playlist before it is saved.
private final class PlumaMusicPlaylistDraft: ObservableObject {
    @Published var title: String
    @Published var about: String
    @Published var tracks: [PlumaMusicTrack]

    init(title: String, about: String, tracks: [PlumaMusicTrack]) {
        self.title = title
        self.about = about
        self.tracks = tracks
    }
}

/// A new playlist, or the name, the description and the tracks of one's own.
final class PlumaMusicPlaylistEditScreen: PlumaMusicHostScreen {
    enum Mode {
        case create(tracks: [PlumaMusicTrack])
        case edit(PlumaMusicPlaylistFull)
    }

    /// The server's limits, in characters as it counts them (pkg/musiclibrary).
    private static let maxTitleLength = 128
    private static let maxAboutLength = 255

    private let mode: Mode
    private let completion: (PlumaMusicPlaylist) -> Void
    private let draft: PlumaMusicPlaylistDraft
    private let saveDisposable = MetaDisposable()
    private var titleSubscription: AnyCancellable?
    private var isSaving = false

    init(context: AccountContext, mode: Mode, completion: @escaping (PlumaMusicPlaylist) -> Void) {
        self.mode = mode
        self.completion = completion
        switch mode {
        case let .create(tracks):
            self.draft = PlumaMusicPlaylistDraft(title: "", about: "", tracks: tracks)
        case let .edit(full):
            self.draft = PlumaMusicPlaylistDraft(title: full.playlist.title, about: full.playlist.about ?? "", tracks: full.tracks)
        }
        super.init(context: context, hasNavigationBar: true)
        self.navigationPresentation = .modal
        self.navigationItem.leftBarButtonItem = UIBarButtonItem(title: self.model.strings.Common_Cancel, style: .plain, target: self, action: #selector(self.cancelPressed))
        self.navigationItem.rightBarButtonItem = UIBarButtonItem(title: self.model.strings.Common_Done, style: .done, target: self, action: #selector(self.donePressed))
        self.titleSubscription = self.draft.$title.sink(receiveValue: { [weak self] title in
            self?.updateIsEnabled(title: title)
        })
    }

    required init(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        self.saveDisposable.dispose()
    }

    override func presentationDataUpdated(_ presentationData: PresentationData) {
        switch self.mode {
        case .create:
            self.title = presentationData.strings.Pluma_Music_NewPlaylist
        case .edit:
            self.title = presentationData.strings.Pluma_Music_EditPlaylist
        }
    }

    override func makeContent() -> AnyView {
        return AnyView(PlumaMusicPlaylistForm(draft: self.draft))
    }

    private static func trimmed(_ text: String) -> String {
        return text.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private func updateIsEnabled(title: String) {
        let length = PlumaMusicPlaylistEditScreen.trimmed(title).unicodeScalars.count
        self.navigationItem.rightBarButtonItem?.isEnabled = !self.isSaving && length > 0 && length <= PlumaMusicPlaylistEditScreen.maxTitleLength
    }

    @objc private func cancelPressed() {
        self.dismiss()
    }

    @objc private func donePressed() {
        let title = PlumaMusicPlaylistEditScreen.trimmed(self.draft.title)
        let about = String(String.UnicodeScalarView(PlumaMusicPlaylistEditScreen.trimmed(self.draft.about).unicodeScalars.prefix(PlumaMusicPlaylistEditScreen.maxAboutLength)))
        if title.isEmpty || self.isSaving {
            return
        }
        let requests = self.model.music.requests
        let save: Signal<PlumaMusicPlaylist, PlumaMusicError>
        switch self.mode {
        case .create:
            save = requests.createPlaylist(title: title, about: about.isEmpty ? nil : about, tracks: self.draft.tracks.map(\.id))
        case let .edit(full):
            // Only what changed: a track added on another device meanwhile stays.
            let before = full.tracks.map(\.id)
            let after = self.draft.tracks.map(\.id)
            let kept = Set(after)
            let removed = before.filter { !kept.contains($0) }
            let isReordered = before.filter { kept.contains($0) } != after
            let playlist = full.playlist
            if title == playlist.title && about == (playlist.about ?? "") && removed.isEmpty && !isReordered {
                self.dismiss()
                return
            }
            save = requests.editPlaylist(playlist, title: title == playlist.title ? nil : title, about: about == (playlist.about ?? "") ? nil : about, remove: removed.isEmpty ? nil : removed, order: isReordered ? after : nil)
        }
        self.isSaving = true
        self.updateIsEnabled(title: title)
        self.saveDisposable.set((save
        |> deliverOnMainQueue).startStrict(next: { [weak self] playlist in
            guard let self else {
                return
            }
            self.model.music.library.playlistsChanged()
            let completion = self.completion
            self.dismiss(completion: {
                completion(playlist)
            })
        }, error: { [weak self] _ in
            guard let self else {
                return
            }
            self.isSaving = false
            self.updateIsEnabled(title: self.draft.title)
            self.model.toast(self.model.strings.Pluma_Music_ActionFailed, isDone: false)
        }))
    }
}

private struct PlumaMusicPlaylistForm: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var draft: PlumaMusicPlaylistDraft
    @FocusState private var isTitleFocused: Bool

    var body: some View {
        let theme = self.model.theme
        let strings = self.model.strings
        List {
            Section {
                TextField(strings.Pluma_Music_PlaylistName, text: self.$draft.title).font(theme.font(17.0)).foregroundColor(theme.primary).focused(self.$isTitleFocused)
                TextField(strings.Pluma_Music_PlaylistAbout, text: self.$draft.about).font(theme.font(17.0)).foregroundColor(theme.primary)
            }
            .listRowBackground(theme.background)
            if !self.draft.tracks.isEmpty {
                Section {
                    ForEach(self.draft.tracks, id: \.id) { track in
                        HStack(spacing: 12.0) {
                            PlumaMusicCover(track: track, side: 40.0, radius: PlumaMusicTheme.pictureRadius)
                            VStack(alignment: .leading, spacing: 1.0) {
                                Text(track.title).font(theme.font(17.0)).foregroundColor(theme.primary).lineLimit(1)
                                Text(track.performer).font(theme.font(15.0)).foregroundColor(theme.secondary).lineLimit(1)
                            }
                        }
                        .accessibilityElement(children: .combine)
                    }
                    .onMove { source, destination in
                        self.draft.tracks.move(fromOffsets: source, toOffset: destination)
                    }
                    .onDelete { offsets in
                        self.draft.tracks.remove(atOffsets: offsets)
                    }
                }
                .listRowBackground(theme.background)
            }
        }
        .listStyle(.plain)
        .environment(\.editMode, .constant(.active))
        .padding(.horizontal, PlumaMusicTheme.margin)
        .padding(.top, self.model.insets.top)
        .padding(.bottom, self.model.insets.bottom)
        .background(theme.background)
        .onAppear {
            // A new playlist begins with its name. Once the screen has come up: before that the field takes no focus.
            if self.draft.title.isEmpty {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.45) {
                    self.isTitleFocused = true
                }
            }
        }
    }
}

/// Where to add tracks: one's own playlists, or a new one.
final class PlumaMusicPlaylistPickerScreen: PlumaMusicHostScreen {
    private let tracks: [PlumaMusicTrack]
    private let added: (PlumaMusicPlaylist) -> Void
    private let addDisposable = MetaDisposable()

    init(context: AccountContext, tracks: [PlumaMusicTrack], added: @escaping (PlumaMusicPlaylist) -> Void) {
        self.tracks = tracks
        self.added = added
        super.init(context: context, hasNavigationBar: true)
        self.navigationPresentation = .modal
        self.navigationItem.leftBarButtonItem = UIBarButtonItem(title: self.model.strings.Common_Cancel, style: .plain, target: self, action: #selector(self.cancelPressed))
    }

    required init(coder aDecoder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    deinit {
        self.addDisposable.dispose()
    }

    override func presentationDataUpdated(_ presentationData: PresentationData) {
        self.title = presentationData.strings.Pluma_Music_AddToPlaylist
    }

    override func makeContent() -> AnyView {
        return AnyView(PlumaMusicPlaylistPicker(model: self.model, create: { [weak self] in
            self?.create()
        }, select: { [weak self] playlist in
            self?.add(to: playlist)
        }))
    }

    @objc private func cancelPressed() {
        self.dismiss()
    }

    private func finish(_ playlist: PlumaMusicPlaylist) {
        self.model.music.library.playlistsChanged()
        let added = self.added
        self.dismiss(completion: {
            added(playlist)
        })
    }

    private func create() {
        self.model.push(PlumaMusicPlaylistEditScreen(context: self.context, mode: .create(tracks: self.tracks), completion: { [weak self] playlist in
            self?.finish(playlist)
        }))
    }

    private func add(to playlist: PlumaMusicPlaylist) {
        self.addDisposable.set((self.model.music.requests.editPlaylist(playlist, add: self.tracks.map(\.id))
        |> deliverOnMainQueue).startStrict(next: { [weak self] _ in
            self?.finish(playlist)
        }, error: { [weak self] _ in
            if let self {
                self.model.toast(self.model.strings.Pluma_Music_ActionFailed, isDone: false)
            }
        }))
    }
}

private struct PlumaMusicPlaylistPicker: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var list: PlumaMusicList
    private let create: () -> Void
    private let select: (PlumaMusicPlaylist) -> Void

    init(model: PlumaMusicScreenModel, create: @escaping () -> Void, select: @escaping (PlumaMusicPlaylist) -> Void) {
        self._list = StateObject(wrappedValue: model.libraryList(.playlists))
        self.create = create
        self.select = select
    }

    var body: some View {
        let theme = self.model.theme
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0.0) {
                Color.clear.frame(height: self.model.insets.top)
                Button(action: self.create) {
                    HStack(spacing: 12.0) {
                        Image(systemName: "plus").font(.system(size: 20.0, weight: .medium)).foregroundColor(theme.accent)
                        .frame(width: 48.0, height: 48.0)
                        .background(theme.fill, in: RoundedRectangle(cornerRadius: PlumaMusicTheme.pictureRadius, style: .continuous))
                        Text(self.model.strings.Pluma_Music_NewPlaylist).font(theme.font(17.0)).foregroundColor(theme.accent)
                        Spacer(minLength: 8.0)
                    }
                    .padding(.horizontal, PlumaMusicTheme.margin)
                    .frame(minHeight: theme.height(64.0))
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }) { items in
                    // Only its owner changes a playlist.
                    let playlists = items.playlists.filter { $0.isCreator }
                    ForEach(playlists, id: \.id) { playlist in
                        PlumaMusicEntityRow(title: playlist.title, subtitle: "\(self.model.strings.Pluma_Music_Tracks): \(playlist.tracksCount)", image: playlist.cover, kind: .playlist, isLast: playlist.id == playlists.last?.id, action: {
                            self.select(playlist)
                        })
                    }
                    PlumaMusicListEnd(list: self.list, loaded: items.playlists.count)
                }
                Color.clear.frame(height: self.model.insets.bottom + 16.0)
            }
        }
        .background(theme.background)
    }
}

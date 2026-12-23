import Foundation
import SwiftUI
import UIKit
import UniformTypeIdentifiers
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import PlumaMusicSupport

/// The lists the person moves from other services, asked for again while one of them is on its way.
private final class PlumaMusicTransfers: ObservableObject {
    /// How often the lists on their way are asked for.
    private static let interval = 3.0
    /// The server draws the cover of a playlist a little after its last track came; it is asked for this many times.
    private static let coverTries = 5

    @Published private(set) var list: [PlumaMusicTransfer] = []
    @Published private(set) var isSending = false
    /// The services the server has a sign-in to, and the one whose library is being read.
    @Published private(set) var services: [String] = []
    @Published private(set) var reading: String?

    private let requests: PlumaMusicRequests
    private let library: PlumaMusicLibrary
    private let listDisposable = MetaDisposable()
    private let actionDisposable = MetaDisposable()
    private let servicesDisposable = MetaDisposable()
    private let signInDisposable = MetaDisposable()
    private let page = PlumaMusicSignInPage()
    private var signInTimer: SwiftSignalKit.Timer?
    private var timer: SwiftSignalKit.Timer?
    private var isVisible = false
    private var moved: Int32?
    private var coverTry = 0

    init(music: PlumaMusicContext) {
        self.requests = music.requests
        self.library = music.library
        self.servicesDisposable.set((self.requests.signInServices()
        |> deliverOnMainQueue).startStrict(next: { [weak self] services in
            self?.services = services
        }))
    }

    deinit {
        self.listDisposable.dispose()
        self.actionDisposable.dispose()
        self.servicesDisposable.dispose()
        self.signInDisposable.dispose()
        self.timer?.invalidate()
        self.signInTimer?.invalidate()
    }

    func setIsVisible(_ value: Bool) {
        self.isVisible = value
        self.timer?.invalidate()
        self.timer = nil
        if value {
            self.load()
        }
    }

    private func load() {
        self.listDisposable.set((self.requests.transfers()
        |> deliverOnMainQueue).startStrict(next: { [weak self] list in
            self?.arrived(list)
        }, error: { [weak self] _ in
            self?.loadLater()
        }))
    }

    private func loadLater() {
        self.timer?.invalidate()
        self.timer = nil
        guard self.isVisible else {
            return
        }
        let timer = SwiftSignalKit.Timer(timeout: PlumaMusicTransfers.interval, repeat: false, completion: { [weak self] in
            self?.load()
        }, queue: .mainQueue())
        self.timer = timer
        timer.start()
    }

    private func arrived(_ list: [PlumaMusicTransfer]) {
        self.list = list
        let moved = list.reduce(0, { $0 &+ $1.moved })
        if let before = self.moved, moved > before {
            self.library.playlistsChanged()
        }
        self.moved = moved
        if list.contains(where: { !$0.isDone }) {
            self.coverTry = 0
            self.loadLater()
        } else if self.coverTry < PlumaMusicTransfers.coverTries, list.contains(where: { $0.moved > 0 && $0.playlist.map({ $0.cover == nil }) ?? false }) {
            self.coverTry += 1
            self.loadLater()
        }
    }

    func start(_ signal: Signal<[PlumaMusicTransfer], PlumaMusicError>, done: @escaping () -> Void, failed: @escaping (PlumaMusicError) -> Void) {
        self.isSending = true
        self.actionDisposable.set((signal
        |> deliverOnMainQueue).startStrict(next: { [weak self] list in
            guard let self else {
                return
            }
            self.isSending = false
            self.coverTry = 0
            self.arrived(list)
            self.library.playlistsChanged()
            done()
        }, error: { [weak self] error in
            self?.isSending = false
            failed(error)
        }))
    }

    func start(link: String, done: @escaping () -> Void, failed: @escaping (PlumaMusicError) -> Void) {
        self.start(self.requests.startTransfer(link: link), done: done, failed: failed)
    }

    func start(file: Data, name: String, done: @escaping () -> Void, failed: @escaping (PlumaMusicError) -> Void) {
        self.start(self.requests.startTransfer(file: file, name: name), done: done, failed: failed)
    }

    /// Takes the whole library of a service the person signs in to; done gets what the server did not give, or nil.
    func signIn(service: String, done: @escaping (PlumaMusicSignIn.Failure?) -> Void, failed: @escaping (PlumaMusicError) -> Void) {
        self.reading = service
        let failed: (PlumaMusicError) -> Void = { [weak self] error in
            self?.reading = nil
            failed(error)
        }
        self.signInDisposable.set((self.requests.startSignIn(service: service)
        |> deliverOnMainQueue).startStrict(next: { [weak self] signIn in
            self?.page.open(id: signIn.id, completion: { result in
                guard let self else {
                    return
                }
                switch result {
                case let .allowed(ticket):
                    self.follow(self.requests.finishSignIn(id: ticket.id, ticket: ticket.value), done: done, failed: { _ in
                        self.reading = nil
                        done(.failed)
                    })
                case .closed:
                    self.reading = nil
                case .failed:
                    failed(.unavailable)
                }
            })
        }, error: failed))
    }

    /// Asks the server until it has read the library.
    private func follow(_ signal: Signal<PlumaMusicSignIn, PlumaMusicError>, done: @escaping (PlumaMusicSignIn.Failure?) -> Void, failed: @escaping (PlumaMusicError) -> Void) {
        self.signInDisposable.set((signal
        |> deliverOnMainQueue).startStrict(next: { [weak self] signIn in
            guard let self else {
                return
            }
            guard signIn.isDone else {
                self.followLater(id: signIn.id, done: done)
                return
            }
            self.reading = nil
            self.library.playlistsChanged()
            self.load()
            done(signIn.failure)
        }, error: failed))
    }

    private func followLater(id: String, done: @escaping (PlumaMusicSignIn.Failure?) -> Void) {
        self.signInTimer?.invalidate()
        let timer = SwiftSignalKit.Timer(timeout: PlumaMusicTransfers.interval, repeat: false, completion: { [weak self] in
            guard let self else {
                return
            }
            self.follow(self.requests.signIn(id: id), done: done, failed: { [weak self] error in
                if case .notFound = error {
                    self?.reading = nil
                    done(.failed)
                } else {
                    self?.followLater(id: id, done: done)
                }
            })
        }, queue: .mainQueue())
        self.signInTimer = timer
        timer.start()
    }

    func delete(_ transfer: PlumaMusicTransfer, failed: @escaping (PlumaMusicError) -> Void) {
        self.actionDisposable.set((self.requests.deleteTransfer(id: transfer.id)
        |> deliverOnMainQueue).startStrict(error: { [weak self] error in
            failed(error)
            self?.load()
        }, completed: { [weak self] in
            self?.load()
        }))
    }

    func missing(_ transfer: PlumaMusicTransfer, completion: @escaping ([String]) -> Void, failed: @escaping (PlumaMusicError) -> Void) {
        self.actionDisposable.set((self.requests.transferMissing(id: transfer.id)
        |> deliverOnMainQueue).startStrict(next: completion, error: failed))
    }
}

/// Moving playlists and liked tracks here: the whole library, from a service
/// the person signs in to or from Apple Music on the iPhone, a playlist by its
/// link, or lists by a file.
struct PlumaMusicTransferView: View {
    /// The most the server reads of a file.
    private static let maxFile = 32 * 1024 * 1024

    private struct Missing: Identifiable {
        let id: Int64
        let names: [String]
    }

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @StateObject private var transfers: PlumaMusicTransfers
    @State private var link = ""
    @State private var isChoosingFile = false
    @State private var isReadingLibrary = false
    @State private var missing: Missing?
    @FocusState private var isLinkFocused: Bool

    init(model: PlumaMusicScreenModel) {
        self._transfers = StateObject(wrappedValue: PlumaMusicTransfers(music: model.music))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0.0) {
            self.fromAppleMusic
            self.fromServices
            self.byLink.padding(.top, 22.0)
            self.byFile
            if !self.transfers.list.isEmpty {
                self.lists
            }
        }
        .padding(.top, 10.0)
        .onAppear {
            self.transfers.setIsVisible(true)
        }
        .onDisappear {
            self.transfers.setIsVisible(false)
        }
        .fileImporter(isPresented: self.$isChoosingFile, allowedContentTypes: [.commaSeparatedText, .json, .zip, .plainText, .data]) { result in
            if case let .success(url) = result {
                self.send(file: url)
            }
        }
        .sheet(item: self.$missing) { missing in
            PlumaMusicMissingView(names: missing.names, close: {
                self.missing = nil
            })
            .environmentObject(self.model)
        }
    }

    private func note(_ text: String) -> some View {
        Text(text).font(self.model.theme.font(13.0)).foregroundColor(self.model.theme.secondary).fixedSize(horizontal: false, vertical: true)
        .padding(.horizontal, PlumaMusicTheme.margin)
    }

    private var byLink: some View {
        let theme = self.model.theme
        let strings = self.model.strings
        return VStack(alignment: .leading, spacing: 12.0) {
            Text(strings.Pluma_Music_TransferText).font(theme.font(15.0)).foregroundColor(theme.secondary).fixedSize(horizontal: false, vertical: true)
            TextField(strings.Pluma_Music_TransferLink, text: self.$link)
            .font(theme.font(17.0)).foregroundColor(theme.primary)
            .keyboardType(.URL).textInputAutocapitalization(.never).disableAutocorrection(true).submitLabel(.done)
            .focused(self.$isLinkFocused)
            .onSubmit {
                self.sendLink()
            }
            .padding(.horizontal, 14.0)
            .frame(minHeight: 48.0)
            .background(theme.fill, in: RoundedRectangle(cornerRadius: 12.0, style: .continuous))
            Button {
                self.sendLink()
            } label: {
                ZStack {
                    Text(strings.Pluma_Music_TransferStart).font(theme.font(17.0, .semibold)).foregroundColor(theme.onAccent).opacity(self.transfers.isSending ? 0.0 : 1.0)
                    if self.transfers.isSending {
                        ProgressView().tint(theme.onAccent)
                    }
                }
                .frame(maxWidth: .infinity, minHeight: 48.0)
                .background(theme.accent, in: RoundedRectangle(cornerRadius: 12.0, style: .continuous))
                .contentShape(Rectangle())
            }
            .buttonStyle(PlumaMusicPressStyle())
            .disabled(self.transfers.isSending)
            .accessibilityLabel(Text(strings.Pluma_Music_TransferStart))
        }
        .padding(.horizontal, PlumaMusicTheme.margin)
    }

    private func way(_ title: String, icon: String, text: String?, isBusy: Bool = false, action: @escaping () -> Void) -> some View {
        let theme = self.model.theme
        return VStack(alignment: .leading, spacing: 4.0) {
            Button {
                PlumaMusicHaptic.tick()
                self.model.endEditing()
                action()
            } label: {
                HStack(spacing: 12.0) {
                    Image(systemName: icon).font(.system(size: 20.0)).frame(width: 30.0)
                    Text(title).font(theme.font(17.0))
                    Spacer(minLength: 8.0)
                    if isBusy {
                        ProgressView().tint(theme.accent)
                    }
                }
                .foregroundColor(theme.accent)
                .padding(.horizontal, PlumaMusicTheme.margin)
                .frame(minHeight: theme.height(48.0))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .disabled(self.transfers.isSending || self.isReadingLibrary || self.transfers.reading != nil)
            if let text {
                self.note(text)
            }
        }
        .padding(.top, 14.0)
    }

    private var fromAppleMusic: some View {
        let strings = self.model.strings
        return self.way(strings.Pluma_Music_TransferAppleMusic, icon: "plus.circle", text: strings.Pluma_Music_TransferAppleMusicText, isBusy: self.isReadingLibrary) {
            self.sendLibrary()
        }
    }

    @ViewBuilder
    private var fromServices: some View {
        let strings = self.model.strings
        let ways = [("youtube", strings.Pluma_Music_TransferYouTubeMusic), ("spotify", strings.Pluma_Music_TransferSpotify)].filter { self.transfers.services.contains($0.0) }
        ForEach(ways, id: \.0) { service, title in
            self.way(title, icon: "plus.circle", text: service == ways.last?.0 ? (self.transfers.reading == nil ? strings.Pluma_Music_TransferSignInText : strings.Pluma_Music_TransferSignInReading) : nil, isBusy: self.transfers.reading == service) {
                self.signIn(service: service)
            }
        }
    }

    private var byFile: some View {
        let strings = self.model.strings
        return self.way(strings.Pluma_Music_TransferFile, icon: "doc.text", text: strings.Pluma_Music_TransferFileText) {
            self.isChoosingFile = true
        }
    }

    private var lists: some View {
        let strings = self.model.strings
        let list = self.transfers.list
        return VStack(alignment: .leading, spacing: 0.0) {
            PlumaMusicShelfHeader(title: strings.Pluma_Music_Transfers)
            ForEach(list, id: \.id) { transfer in
                self.row(transfer, isLast: transfer.id == list.last?.id)
            }
            VStack(alignment: .leading, spacing: 8.0) {
                if list.contains(where: { $0.listed > $0.total }) {
                    self.note(strings.Pluma_Music_TransferPartial)
                }
                if list.contains(where: { !$0.isDone }) {
                    self.note(strings.Pluma_Music_TransfersText)
                }
            }
            .padding(.top, 10.0)
        }
        .padding(.top, 8.0)
    }

    private func row(_ transfer: PlumaMusicTransfer, isLast: Bool) -> some View {
        let theme = self.model.theme
        let strings = self.model.strings
        let count = max(transfer.listed, transfer.total)
        var state = "\(strings.Pluma_Music_TransferMoved): \(transfer.moved) / \(count)"
        if transfer.missing > 0 {
            state += " · \(strings.Pluma_Music_TransferMissing): \(transfer.missing)"
        }
        return HStack(spacing: 0.0) {
            Button {
                self.open(transfer)
            } label: {
                HStack(spacing: 12.0) {
                    if let playlist = transfer.playlist {
                        PlumaMusicCover(image: playlist.cover, kind: .playlist, side: 48.0, radius: PlumaMusicTheme.pictureRadius)
                    } else {
                        PlumaMusicOwnCover(playlist: .liked, side: 48.0)
                    }
                    VStack(alignment: .leading, spacing: 2.0) {
                        Text(transfer.playlist?.title ?? strings.Pluma_Music_Liked).font(theme.font(17.0)).foregroundColor(theme.primary).lineLimit(1)
                        Text(state).font(theme.font(15.0).monospacedDigit()).foregroundColor(theme.secondary).lineLimit(1)
                        if !transfer.isDone {
                            ProgressView(value: Double(min(transfer.moved + transfer.missing, transfer.total)), total: Double(max(1, transfer.total))).tint(theme.accent).padding(.top, 3.0)
                        }
                    }
                    Spacer(minLength: 0.0)
                }
                .padding(.leading, PlumaMusicTheme.margin)
                .frame(minHeight: theme.height(64.0))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .combine)
            Menu {
                Button {
                    self.open(transfer)
                } label: {
                    Label(strings.Pluma_Music_TransferOpen, systemImage: "music.note.list")
                }
                if transfer.missing > 0 {
                    Button {
                        self.showMissing(transfer)
                    } label: {
                        Label("\(strings.Pluma_Music_TransferMissing): \(transfer.missing)", systemImage: "questionmark.circle")
                    }
                }
                Button(role: .destructive) {
                    self.transfers.delete(transfer, failed: self.failed)
                } label: {
                    Label(transfer.isDone ? strings.Pluma_Music_TransferForget : strings.Pluma_Music_TransferStop, systemImage: transfer.isDone ? "minus.circle" : "stop.circle")
                }
            } label: {
                Image(systemName: "ellipsis").font(.system(size: 17.0, weight: .medium)).foregroundColor(theme.secondary).frame(width: 52.0, height: 48.0).contentShape(Rectangle())
            }
            .accessibilityLabel(Text(strings.Common_More))
        }
        .overlay(alignment: .bottom) {
            if !isLast {
                PlumaMusicHairline().padding(.leading, PlumaMusicTheme.margin + 60.0)
            }
        }
    }

    private func open(_ transfer: PlumaMusicTransfer) {
        self.model.open(transfer.playlist.flatMap { .playlist($0, isSaved: true) } ?? .liked)
    }

    private func showMissing(_ transfer: PlumaMusicTransfer) {
        self.transfers.missing(transfer, completion: { names in
            self.missing = Missing(id: transfer.id, names: names)
        }, failed: self.failed)
    }

    private func sendLink() {
        let link = self.link.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !self.transfers.isSending else {
            return
        }
        guard !link.isEmpty else {
            PlumaMusicHaptic.error()
            self.isLinkFocused = true
            return
        }
        self.model.endEditing()
        self.transfers.start(link: link, done: {
            PlumaMusicHaptic.success()
            self.link = ""
        }, failed: self.failed)
    }

    private func sendLibrary() {
        self.isReadingLibrary = true
        PlumaMusicDeviceLibrary.table { data, failure in
            self.isReadingLibrary = false
            let strings = self.model.strings
            switch failure {
            case .refused:
                self.model.toast(strings.Pluma_Music_TransferAppleMusicDenied, isDone: false)
            case .denied:
                self.model.context.sharedContext.applicationBindings.openSettings()
            case .empty:
                self.model.toast(strings.Pluma_Music_TransferAppleMusicEmpty, isDone: false)
            case nil:
                guard let data, data.count <= PlumaMusicTransferView.maxFile else {
                    self.failed(.transferFileInvalid)
                    return
                }
                self.transfers.start(file: data, name: PlumaMusicSongTable.name, done: {
                    PlumaMusicHaptic.success()
                }, failed: self.failed)
            }
        }
    }

    private func signIn(service: String) {
        self.transfers.signIn(service: service, done: { failure in
            guard let failure else {
                PlumaMusicHaptic.success()
                return
            }
            let strings = self.model.strings
            let text: String
            switch failure {
            case .empty:
                text = strings.Pluma_Music_TransferSignInEmpty
            case .refused:
                text = strings.Pluma_Music_TransferSignInRefused
            case .limited:
                text = strings.Pluma_Music_TransferSignInLimited
            case .partial:
                text = strings.Pluma_Music_TransferSignInPartial
            case .tooMuch:
                text = strings.Pluma_Music_TransferTooMany
            case .failed:
                text = strings.Pluma_Music_TransferSignInFailed
            }
            self.model.toast(text, isDone: false)
        }, failed: self.failed)
    }

    private func send(file url: URL) {
        // A file of another app may be read only between these calls.
        let isScoped = url.startAccessingSecurityScopedResource()
        defer {
            if isScoped {
                url.stopAccessingSecurityScopedResource()
            }
        }
        let size = (try? url.resourceValues(forKeys: [.fileSizeKey]))?.fileSize ?? 0
        guard size <= PlumaMusicTransferView.maxFile, let data = try? Data(contentsOf: url), !data.isEmpty else {
            self.failed(.transferFileInvalid)
            return
        }
        self.transfers.start(file: data, name: url.lastPathComponent, done: {
            PlumaMusicHaptic.success()
        }, failed: self.failed)
    }

    private func failed(_ error: PlumaMusicError) {
        let strings = self.model.strings
        let text: String
        switch error {
        case .transferLinkInvalid:
            text = strings.Pluma_Music_TransferLinkInvalid
        case .transferFileInvalid:
            text = strings.Pluma_Music_TransferFileInvalid
        case .transfersTooMany:
            text = strings.Pluma_Music_TransferTooMany
        case .unavailable:
            text = strings.Pluma_Music_Unavailable
        case .preparing, .trackUnavailable, .notFound, .limitExceeded, .titleInvalid, .aboutTooLong:
            text = strings.Pluma_Music_ActionFailed
        }
        self.model.toast(text, isDone: false)
    }
}

/// The tracks of a list the catalog does not have.
private struct PlumaMusicMissingView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let names: [String]
    let close: () -> Void

    var body: some View {
        let theme = self.model.theme
        let strings = self.model.strings
        VStack(spacing: 0.0) {
            ZStack {
                Text(strings.Pluma_Music_TransferMissing).font(theme.font(17.0, .semibold)).foregroundColor(theme.primary).accessibilityAddTraits(.isHeader)
                HStack {
                    Spacer()
                    Button(action: self.close) {
                        Text(strings.Common_Done).font(theme.font(17.0, .semibold)).foregroundColor(theme.accent).frame(minHeight: 44.0).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal, PlumaMusicTheme.margin)
            .frame(height: 56.0)
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0.0) {
                    ForEach(Array(self.names.enumerated()), id: \.offset) { index, name in
                        Text(name).font(theme.font(17.0)).foregroundColor(theme.primary).textSelection(.enabled)
                        .frame(maxWidth: .infinity, minHeight: 48.0, alignment: .leading)
                        .padding(.vertical, 4.0)
                        .overlay(alignment: .bottom) {
                            if index != self.names.count - 1 {
                                PlumaMusicHairline()
                            }
                        }
                    }
                }
                .padding(.horizontal, PlumaMusicTheme.margin)
            }
        }
        .background(theme.background.ignoresSafeArea())
    }
}

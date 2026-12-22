import Foundation
import SwiftUI
import UIKit
import Display
import TelegramCore
import TelegramPresentationData
import PlumaMusicSupport

/// The sheet's own list: what plays now, then what was listened to and what is in the library, in the app's rounded
/// blocks.
struct PlumaMusicPickerView: View {
    private static let shownTracks = 5

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var picker: PlumaMusicPickerModel
    let isBanned: Bool
    let selectFiles: () -> Void
    let close: () -> Void
    let send: (PlumaMusicMedia) -> Void

    @State private var showsAllTracks = false

    private var block: Color {
        return Color(self.model.presentationData.theme.withModalBlocksBackground().list.itemBlocksBackgroundColor)
    }

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView(showsIndicators: false) {
                VStack(alignment: .leading, spacing: 0.0) {
                    Color.clear.frame(height: 68.0).id("top")
                    if self.isBanned {
                        PlumaMusicNotice(symbol: "music.note", title: self.model.strings.Conversation_DefaultRestrictedMedia)
                    } else if self.picker.isSearching {
                        self.searchContent
                    } else {
                        self.browse
                    }
                    // Over the tabs of the sheet, or the field of the caption.
                    Color.clear.frame(height: self.model.insets.bottom + 110.0)
                }
                .padding(.leading, self.model.insets.left)
                .padding(.trailing, self.model.insets.right)
            }
            .onChange(of: self.model.scrollToTopToken) { _ in
                withAnimation {
                    proxy.scrollTo("top", anchor: .top)
                }
            }
        }
        .overlay(alignment: .top) {
            self.header
        }
    }

    // MARK: The header

    private func roundButton(_ symbol: String, _ title: String, _ action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol).font(.system(size: 17.0, weight: .medium)).foregroundColor(self.model.theme.primary)
            .frame(width: 44.0, height: 44.0)
            .background(PlumaMusicGlass(isDark: self.model.theme.isDark))
            .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(title))
    }

    private var header: some View {
        let strings = self.model.strings
        let background = Color(self.model.presentationData.theme.withModalBlocksBackground().list.blocksBackgroundColor)
        return HStack(spacing: 8.0) {
            if self.picker.isSearching {
                HStack(spacing: 6.0) {
                    Image(systemName: "magnifyingglass").font(.system(size: 16.0, weight: .medium)).foregroundColor(self.model.theme.secondary).accessibilityHidden(true)
                    PlumaMusicPickerField(text: self.$picker.query, placeholder: strings.Pluma_Music_SearchHint, theme: self.model.presentationData.theme, isActive: !self.picker.isSelecting)
                }
                .padding(.horizontal, 14.0)
                .frame(height: 44.0)
                .background(PlumaMusicGlass(isDark: self.model.theme.isDark))
                self.roundButton("xmark", strings.Common_Cancel) {
                    self.picker.setSearching(false)
                }
            } else {
                self.roundButton("xmark", self.picker.isSelecting ? strings.Common_Cancel : strings.Common_Close) {
                    if self.picker.isSelecting {
                        withAnimation(.easeInOut(duration: 0.2)) {
                            self.picker.cancelSelecting()
                        }
                    } else {
                        self.close()
                    }
                }
                Spacer(minLength: 0.0)
                if !self.isBanned {
                    self.roundButton("magnifyingglass", strings.Common_Search) {
                        self.picker.setSearching(true)
                    }
                }
            }
        }
        .overlay {
            if !self.picker.isSearching {
                Text(self.picker.isSelecting ? "\(strings.Pluma_Music_Selected): \(self.picker.selected.count)" : strings.Pluma_Music_Title)
                .font(.system(size: 17.0, weight: .semibold).monospacedDigit()).foregroundColor(self.model.theme.primary).lineLimit(1)
                .padding(.horizontal, 60.0)
                .accessibilityAddTraits(.isHeader)
            }
        }
        .padding(.leading, self.model.insets.left + 16.0)
        .padding(.trailing, self.model.insets.right + 16.0)
        .padding(.top, 16.0)
        .padding(.bottom, 8.0)
        .background {
            LinearGradient(stops: [
                .init(color: background, location: 0.0),
                .init(color: background.opacity(0.92), location: 0.7),
                .init(color: background.opacity(0.0), location: 1.0)
            ], startPoint: .top, endPoint: .bottom)
            .padding(.bottom, -12.0)
            .allowsHitTesting(false)
        }
    }

    // MARK: The lists

    private func title(_ text: String) -> some View {
        Text(text.uppercased()).font(self.model.theme.font(13.0)).foregroundColor(self.model.theme.secondary)
        .padding(.horizontal, 32.0)
        .padding(.top, 20.0)
        .padding(.bottom, 7.0)
        .accessibilityAddTraits(.isHeader)
    }

    private func group<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        VStack(spacing: 0.0) {
            content()
        }
        .background(self.block)
        .clipShape(RoundedRectangle(cornerRadius: 26.0, style: .continuous))
        .padding(.horizontal, 16.0)
    }

    private func list(_ items: [PlumaMusicPickerModel.Item], hasMore: Bool = false) -> some View {
        ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
            PlumaMusicPickerRow(picker: self.picker, item: item, isLast: !hasMore && index == items.count - 1, send: self.send)
        }
    }

    private func scopeButton(_ title: String, _ scope: PlumaMusicPickerModel.Scope) -> some View {
        let isOn = self.picker.scope == scope
        return Button {
            self.picker.scope = scope
        } label: {
            Text(title).font(.system(size: 15.0, weight: .medium)).foregroundColor(isOn ? self.model.theme.onAccent : self.model.theme.primary).lineLimit(1).minimumScaleFactor(0.8)
            .padding(.horizontal, 14.0)
            .frame(height: 32.0)
            .background(isOn ? self.model.theme.accent : self.block, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isOn ? [.isButton, .isSelected] : .isButton)
    }

    @ViewBuilder private var browse: some View {
        let strings = self.model.strings
        if let nowPlaying = self.picker.nowPlaying {
            self.title(strings.Pluma_Music_NowPlaying)
            self.group {
                PlumaMusicPickerRow(picker: self.picker, item: .track(nowPlaying.track), isLast: false, hasMoment: false, send: self.send)
                PlumaMusicMomentOption(moment: nowPlaying.moment, theme: self.model.theme, strings: strings, isCentered: false)
                .padding(.leading, 65.0)
                .padding(.trailing, 16.0)
            }
        }
        HStack(spacing: 8.0) {
            self.scopeButton(strings.Pluma_Music_Tracks, .tracks)
            self.scopeButton(strings.Pluma_Music_Playlists, .playlists)
            self.scopeButton(strings.Pluma_Music_Albums, .albums)
        }
        .padding(.horizontal, 16.0)
        .padding(.top, 18.0)
        switch self.picker.scope {
        case .tracks:
            PlumaMusicPickerPart(list: self.picker.recent) { items in
                // What plays now stands above already.
                let tracks = items.tracks.filter { $0.id != self.picker.nowPlaying?.track.id }
                if !tracks.isEmpty {
                    self.title(strings.Pluma_Music_Home_Recent)
                    self.group {
                        self.list(tracks.prefix(PlumaMusicPickerView.shownTracks).map { .track($0) })
                    }
                }
            }
            PlumaMusicPickerPart(list: self.picker.tracks) { items in
                if items.tracks.isEmpty {
                    if (self.picker.recent.state.value?.tracks ?? []).isEmpty {
                        PlumaMusicNotice(symbol: "music.note", title: strings.Pluma_Music_Empty, text: strings.Pluma_Music_EmptyLibraryText)
                    }
                } else {
                    let hasMore = !self.showsAllTracks && items.tracks.count > PlumaMusicPickerView.shownTracks
                    self.title(strings.Pluma_Music_InLibrary)
                    self.group {
                        self.list((hasMore ? Array(items.tracks.prefix(PlumaMusicPickerView.shownTracks)) : items.tracks).map { .track($0) }, hasMore: hasMore)
                        if hasMore {
                            self.showMore
                        }
                    }
                }
            }
        case .playlists:
            PlumaMusicPickerPart(list: self.picker.playlists) { items in
                if items.playlists.isEmpty {
                    PlumaMusicNotice(symbol: "music.note.list", title: strings.Pluma_Music_Empty)
                } else {
                    self.title(strings.Pluma_Music_InLibrary)
                    self.group {
                        self.list(items.playlists.map { .playlist($0) })
                    }
                }
            }
        case .albums:
            PlumaMusicPickerPart(list: self.picker.albums) { items in
                if items.albums.isEmpty {
                    PlumaMusicNotice(symbol: "square.stack", title: strings.Pluma_Music_Empty, text: strings.Pluma_Music_EmptyLibraryText)
                } else {
                    self.title(strings.Pluma_Music_InLibrary)
                    self.group {
                        self.list(items.albums.map { .album($0) })
                    }
                }
            }
        }
        if !self.picker.isSelecting {
            self.group {
                Button(action: self.selectFiles) {
                    HStack(spacing: 0.0) {
                        Image(systemName: "folder").font(.system(size: 18.0)).frame(width: 65.0)
                        Text(strings.Attachment_SelectFromFiles).font(self.model.theme.font(17.0)).lineLimit(1)
                        Spacer(minLength: 0.0)
                    }
                    .foregroundColor(self.model.theme.accent)
                    .frame(height: 52.0)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
            .padding(.top, 24.0)
        }
    }

    private var showMore: some View {
        Button {
            self.showsAllTracks = true
            self.picker.expand?()
        } label: {
            HStack(spacing: 0.0) {
                Image(systemName: "chevron.down").font(.system(size: 14.0, weight: .semibold)).frame(width: 65.0)
                Text(self.model.strings.ChatList_Search_ShowMore).font(self.model.theme.font(17.0)).lineLimit(1)
                Spacer(minLength: 0.0)
            }
            .foregroundColor(self.model.theme.accent)
            .frame(height: 52.0)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder private var searchContent: some View {
        if let results = self.picker.results {
            PlumaMusicPickerPart(list: results) { items in
                let strings = self.model.strings
                if items.tracks.isEmpty && items.albums.isEmpty && items.playlists.isEmpty {
                    PlumaMusicNotice(symbol: "magnifyingglass", title: strings.Pluma_Music_NothingFound, text: strings.Pluma_Music_NothingFoundText)
                }
                if !items.tracks.isEmpty {
                    self.title(strings.Pluma_Music_Tracks)
                    self.group {
                        self.list(items.tracks.map { .track($0) })
                    }
                }
                if !items.albums.isEmpty {
                    self.title(strings.Pluma_Music_Albums)
                    self.group {
                        self.list(items.albums.map { .album($0) })
                    }
                }
                if !items.playlists.isEmpty {
                    self.title(strings.Pluma_Music_Playlists)
                    self.group {
                        self.list(items.playlists.map { .playlist($0) })
                    }
                }
            }
            .id(ObjectIdentifier(results))
        }
    }
}

/// The field of the search. It takes the keyboard as soon as it is on the screen, which SwiftUI's own field does not do in
/// a sheet that is growing; and gives it back when something is chosen: the panel that sends stands in its place.
private struct PlumaMusicPickerField: UIViewRepresentable {
    @Binding var text: String
    let placeholder: String
    let theme: PresentationTheme
    let isActive: Bool

    final class Field: UITextField {
        override func didMoveToWindow() {
            super.didMoveToWindow()
            if self.window != nil {
                self.becomeFirstResponder()
            }
        }
    }

    final class Coordinator: NSObject, UITextFieldDelegate {
        var changed: (String) -> Void = { _ in }
        var wasActive = true

        @objc func editingChanged(_ field: UITextField) {
            self.changed(field.text ?? "")
        }

        func textFieldShouldReturn(_ field: UITextField) -> Bool {
            field.resignFirstResponder()
            return false
        }
    }

    func makeCoordinator() -> Coordinator {
        return Coordinator()
    }

    func makeUIView(context: Context) -> Field {
        let field = Field()
        field.font = UIFont.systemFont(ofSize: 17.0)
        field.returnKeyType = .search
        field.autocorrectionType = .no
        field.delegate = context.coordinator
        field.addTarget(context.coordinator, action: #selector(Coordinator.editingChanged(_:)), for: .editingChanged)
        field.setContentHuggingPriority(.defaultLow, for: .horizontal)
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        return field
    }

    func updateUIView(_ field: Field, context: Context) {
        context.coordinator.changed = { self.text = $0 }
        if field.text != self.text {
            field.text = self.text
        }
        field.textColor = self.theme.list.itemPrimaryTextColor
        field.tintColor = self.theme.list.itemAccentColor
        field.keyboardAppearance = self.theme.rootController.keyboardColor.keyboardAppearance
        field.attributedPlaceholder = NSAttributedString(string: self.placeholder, attributes: [.foregroundColor: self.theme.list.itemSecondaryTextColor])
        if context.coordinator.wasActive != self.isActive {
            context.coordinator.wasActive = self.isActive
            if !self.isActive {
                field.resignFirstResponder()
            }
        }
    }
}

/// A list of the sheet while it is read, when it failed, and when it is there.
private struct PlumaMusicPickerPart<Content: View>: View {
    @ObservedObject var list: PlumaMusicList
    @ViewBuilder let content: (PlumaMusicList.Items) -> Content

    var body: some View {
        PlumaMusicLoading(state: self.list.state, retry: { self.list.reload() }, content: self.content)
    }
}

/// A row: the picture, the names, the length of a track. The length opens the line of the track's moment under the row.
private struct PlumaMusicPickerRow: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var picker: PlumaMusicPickerModel
    let item: PlumaMusicPickerModel.Item
    let isLast: Bool
    var hasMoment = true
    let send: (PlumaMusicMedia) -> Void
    /// The finger that began the choice is still down: lifting it is not a tap.
    @State private var isHeld = false

    private var track: PlumaMusicTrack? {
        if case let .track(track) = self.item {
            return track
        }
        return nil
    }

    private var texts: (title: String, subtitle: String) {
        switch self.item {
        case let .track(track):
            return (track.title, [track.performer, track.album ?? ""].filter { !$0.isEmpty }.joined(separator: " • "))
        case let .album(album):
            return (album.title, [album.performer, album.year.flatMap { $0 > 0 ? "\($0)" : nil } ?? ""].filter { !$0.isEmpty }.joined(separator: " • "))
        case let .playlist(playlist):
            return (playlist.title, "\(self.model.strings.Pluma_Music_Tracks): \(playlist.tracksCount)")
        }
    }

    @ViewBuilder private var picture: some View {
        switch self.item {
        case let .track(track):
            PlumaMusicCover(image: track.cover, kind: .track, side: 40.0, radius: 20.0)
        case let .album(album):
            PlumaMusicCover(image: album.cover, kind: .album, side: 40.0, radius: 8.0)
        case let .playlist(playlist):
            PlumaMusicCover(image: playlist.cover, kind: .playlist, side: 40.0, radius: 8.0)
        }
    }

    private func tap() {
        if self.picker.isSelecting {
            withAnimation(.easeInOut(duration: 0.2)) {
                self.picker.toggle(self.item)
            }
        } else {
            self.send(self.picker.media(self.item))
        }
    }

    var body: some View {
        let theme = self.model.theme
        let number = self.picker.number(of: self.item)
        let texts = self.texts
        VStack(spacing: 0.0) {
            HStack(spacing: 0.0) {
                HStack(spacing: 0.0) {
                    if self.picker.isSelecting {
                        PlumaMusicCheck(theme: theme, isOn: number != nil, number: number, side: 26.0).padding(.leading, 13.0).transition(.move(edge: .leading).combined(with: .opacity))
                    }
                    self.picture.padding(.horizontal, 12.5)
                    VStack(alignment: .leading, spacing: 1.0) {
                        Text(texts.title).font(theme.font(16.0, .semibold)).foregroundColor(theme.primary).lineLimit(1)
                        if !texts.subtitle.isEmpty {
                            Text(texts.subtitle).font(theme.font(14.0)).foregroundColor(theme.secondary).lineLimit(1)
                        }
                    }
                    Spacer(minLength: 8.0)
                }
                .frame(minHeight: theme.height(56.0))
                .contentShape(Rectangle())
                .onTapGesture {
                    if self.isHeld {
                        self.isHeld = false
                    } else {
                        self.tap()
                    }
                }
                .onLongPressGesture(minimumDuration: 0.35) {
                    self.isHeld = true
                    if !self.picker.isSelecting {
                        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
                        withAnimation(.easeInOut(duration: 0.25)) {
                            self.picker.beginSelecting(self.item)
                        }
                    }
                } onPressingChanged: { isPressing in
                    if isPressing {
                        self.isHeld = false
                    }
                }
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(number != nil ? [.isButton, .isSelected] : .isButton)
                .accessibilityAction {
                    self.tap()
                }
                if let track = self.track, track.duration > 0 {
                    self.length(track)
                }
            }
            if let track = self.track, self.hasMoment, self.picker.openMoment == track.id, let moment = self.picker.moment(of: track) {
                HStack(spacing: 10.0) {
                    PlumaMusicMomentLine(moment: moment, theme: theme, strings: self.model.strings)
                    Button {
                        withAnimation(.easeInOut(duration: 0.2)) {
                            self.picker.removeMoment(of: track)
                        }
                    } label: {
                        Image(systemName: "xmark").font(.system(size: 11.0, weight: .bold)).foregroundColor(theme.secondary).frame(width: 28.0, height: 28.0).background(theme.fill, in: Circle()).contentShape(Circle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(Text(self.model.strings.Pluma_Music_RemoveMoment))
                }
                .padding(.leading, 65.0)
                .padding(.trailing, 16.0)
                .padding(.bottom, 10.0)
                .transition(.opacity)
            }
        }
        .overlay(alignment: .bottom) {
            if !self.isLast {
                PlumaMusicHairline().padding(.leading, self.picker.isSelecting ? 104.0 : 65.0).padding(.trailing, 16.0)
            }
        }
    }

    @ViewBuilder private func length(_ track: PlumaMusicTrack) -> some View {
        if self.hasMoment {
            Button {
                withAnimation(.easeInOut(duration: 0.25)) {
                    self.picker.toggleMoment(of: track)
                }
            } label: {
                Group {
                    if let moment = self.picker.moment(of: track) {
                        PlumaMusicPickerMoment(moment: moment, color: self.model.theme.accent)
                    } else {
                        Text(plumaMusicDurationText(track.duration)).font(.system(size: 14.0).monospacedDigit()).foregroundColor(self.model.theme.secondary)
                    }
                }
                .padding(.leading, 10.0)
                .padding(.trailing, 16.0)
                .frame(minHeight: self.model.theme.height(56.0))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text(self.model.strings.Pluma_Music_SendFromMoment))
        } else {
            Text(plumaMusicDurationText(track.duration)).font(.system(size: 14.0).monospacedDigit()).foregroundColor(self.model.theme.secondary).padding(.trailing, 16.0).accessibilityHidden(true)
        }
    }
}

private struct PlumaMusicPickerMoment: View {
    @ObservedObject var moment: PlumaMusicMoment
    let color: Color

    var body: some View {
        HStack(spacing: 3.0) {
            Image(systemName: "timer").font(.system(size: 11.0, weight: .semibold))
            Text(plumaMusicDurationText(self.moment.shown)).font(.system(size: 14.0, weight: .medium).monospacedDigit())
        }
        .foregroundColor(self.color)
    }
}

import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import TelegramStringFormatting
import PlumaMusicSupport

/// The music on the device: what is on its way there, the albums and the playlists kept as a whole, all of the tracks.
struct PlumaMusicDownloadsView: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel

    private struct Content {
        var active: [PlumaMusicOfflineTrack] = []
        var ready: [PlumaMusicTrack] = []
    }

    private var content: Content {
        var result = Content()
        for item in self.model.offline.tracks {
            if item.status.isReady {
                result.ready.append(self.model.music.offline.track(id: item.track.id) ?? item.track)
            } else {
                result.active.append(item)
            }
        }
        return result
    }

    private func sizeText(_ bytes: Int64) -> String {
        let size = PlumaMusicSize.rounded(bytes: bytes)
        let value = String(format: "%.\(size.fractionDigits)f", locale: Locale(identifier: self.model.strings.baseLanguageCode), size.value)
        switch size.unit {
        case .megabytes:
            return self.model.strings.FileSize_MB(value).string
        case .gigabytes:
            return self.model.strings.FileSize_GB(value).string
        }
    }

    var body: some View {
        let strings = self.model.strings
        let offline = self.model.offline
        let content = self.content
        VStack(spacing: 0.0) {
            PlumaMusicCollectionHeader(title: strings.Pluma_Music_Downloaded, subtitle: "", detail: content.ready.isEmpty ? "" : "\(strings.Pluma_Music_Tracks): \(content.ready.count) · \(self.sizeText(offline.size))", hasTracks: !content.ready.isEmpty, play: { shuffled in
                self.model.play(content.ready, shuffled: shuffled)
            }, picture: {
                PlumaMusicOwnCover(playlist: .downloads, side: PlumaMusicCollectionHeader<EmptyView, EmptyView>.side)
            }, extra: {
                self.menu(offline)
            }, status: {
                nil
            })
            if offline.tracks.isEmpty {
                PlumaMusicNotice(symbol: "arrow.down.circle", title: strings.Pluma_Music_Empty, text: strings.Pluma_Music_DownloadsEmptyText)
            } else {
                LazyVStack(alignment: .leading, spacing: 0.0) {
                    if !content.active.isEmpty {
                        PlumaMusicShelfHeader(title: strings.Pluma_Music_Downloading)
                        ForEach(content.active, id: \.track.id) { item in
                            self.active(item, isLast: item.track.id == content.active.last?.track.id)
                        }
                    }
                    self.collections(strings.Pluma_Music_Albums, offline.collections.filter { $0.isAlbum })
                    self.collections(strings.Pluma_Music_Playlists, offline.collections.filter { !$0.isAlbum })
                    if !content.ready.isEmpty {
                        if !content.active.isEmpty || !offline.collections.isEmpty {
                            PlumaMusicShelfHeader(title: strings.Pluma_Music_Tracks)
                        }
                        ForEach(content.ready, id: \.id) { track in
                            PlumaMusicTrackRow(track: track, isLast: track.id == content.ready.last?.id, action: {
                                self.model.tap(track, in: content.ready)
                            })
                        }
                    }
                }
            }
        }
    }

    private func limitText(_ limit: Int64) -> String {
        if limit == 0 {
            return self.model.strings.Pluma_Music_NoLimit
        }
        return dataSizeString(limit, formatting: DataSizeStringFormatting(presentationData: self.model.presentationData))
    }

    /// How much of the device the music may take, and freeing it.
    private func menu(_ offline: PlumaMusicOffline) -> some View {
        let strings = self.model.strings
        return Menu {
            Menu {
                Picker(strings.Pluma_Music_DownloadsLimit, selection: Binding(get: { offline.limit }, set: { self.model.music.offline.setLimit($0) })) {
                    ForEach(PlumaMusicOfflineStore.limits, id: \.self) { limit in
                        Text(self.limitText(limit)).tag(limit)
                    }
                }
            } label: {
                Label("\(strings.Pluma_Music_DownloadsLimit) · \(self.limitText(offline.limit))", systemImage: "internaldrive")
            }
            if !offline.tracks.isEmpty {
                Button(role: .destructive) {
                    self.model.confirm(title: strings.Pluma_Music_RemoveAllDownloads, text: strings.Pluma_Music_RemoveAllDownloadsText, action: strings.Common_Delete, perform: {
                        self.model.music.offline.removeAll()
                    })
                } label: {
                    Label(strings.Pluma_Music_RemoveAllDownloads, systemImage: "trash")
                }
            }
        } label: {
            PlumaMusicPageSymbol(name: "ellipsis")
        }
        .accessibilityLabel(Text(strings.Common_More))
    }

    @ViewBuilder private func collections(_ title: String, _ list: [PlumaMusicOfflineCollection]) -> some View {
        if !list.isEmpty {
            PlumaMusicShelfHeader(title: title)
            ForEach(list, id: \.content.id) { collection in
                self.collection(collection, isLast: collection.content.id == list.last?.content.id)
            }
        }
    }

    private func active(_ item: PlumaMusicOfflineTrack, isLast: Bool) -> some View {
        let theme = self.model.theme
        return HStack(spacing: 12.0) {
            PlumaMusicCover(track: item.track, side: 48.0, radius: PlumaMusicTheme.pictureRadius)
            VStack(alignment: .leading, spacing: 1.0) {
                Text(item.track.title).font(theme.font(17.0)).foregroundColor(theme.primary).lineLimit(1)
                Text(self.model.downloadText(item.status) ?? item.track.performer).font(theme.font(15.0).monospacedDigit()).foregroundColor(theme.secondary).lineLimit(2)
            }
            Spacer(minLength: 8.0)
            Button {
                self.model.music.offline.remove(trackIds: [item.track.id])
            } label: {
                Image(systemName: "xmark").font(.system(size: 13.0, weight: .bold)).foregroundColor(theme.secondary).frame(width: 30.0, height: 30.0).background(theme.fill, in: Circle()).contentShape(Circle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(Text(self.model.strings.Common_Cancel))
        }
        .padding(.horizontal, PlumaMusicTheme.margin)
        .frame(minHeight: theme.height(60.0))
        .contentShape(Rectangle())
        .onTapGesture {
            if item.status.isFailed {
                self.model.music.offline.download([item.track])
            }
        }
        .overlay(alignment: .bottom) {
            if !isLast {
                PlumaMusicHairline().padding(.leading, PlumaMusicTheme.margin + 60.0)
            }
        }
    }

    @ViewBuilder private func collection(_ collection: PlumaMusicOfflineCollection, isLast: Bool) -> some View {
        let strings = self.model.strings
        // Without a network the server's cover may not be there; the first track's one is.
        let cover = collection.trackIds.lazy.compactMap { self.model.music.offline.track(id: $0)?.cover }.first
        let count = "\(strings.Pluma_Music_Tracks): \(collection.trackIds.count)"
        switch collection.content {
        case let .album(album):
            PlumaMusicEntityRow(title: album.title, subtitle: [album.performer, count].filter { !$0.isEmpty }.joined(separator: " · "), image: self.model.isOffline ? cover : album.cover ?? cover, kind: .album, isLast: isLast, action: {
                self.model.open(.album(album))
            })
        case let .playlist(playlist):
            PlumaMusicEntityRow(title: playlist.title, subtitle: count, image: self.model.isOffline ? cover : playlist.cover ?? cover, kind: .playlist, isLast: isLast, action: {
                self.model.open(.playlist(playlist, isSaved: nil))
            })
        }
    }
}

private extension PlumaMusicOfflineCollection {
    var isAlbum: Bool {
        if case .album = self.content {
            return true
        }
        return false
    }
}

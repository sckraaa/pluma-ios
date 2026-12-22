import Foundation
import SwiftUI
import UIKit
import Display
import SwiftSignalKit
import TelegramCore
import TelegramPresentationData
import PlumaMusicSupport

/// The title of a mix or a chart by its kind; empty for a kind this build has no words for.
func plumaMusicKindTitle(_ kind: String, strings: PresentationStrings) -> String {
    switch kind {
    case "mix_deeper":
        return strings.Pluma_Music_Home_MixDeeper
    case "mix_recall":
        return strings.Pluma_Music_Home_MixRecall
    case "mix_new":
        return strings.Pluma_Music_Home_MixNew
    case "chart_cis":
        return strings.Pluma_Music_Home_ChartCis
    case "chart_world":
        return strings.Pluma_Music_Home_ChartWorld
    case "chart_pluma":
        return strings.Pluma_Music_Home_ChartPluma
    case "mix_genre_alternative":
        return strings.Pluma_Music_Home_MixGenreAlternative
    case "mix_genre_blues":
        return strings.Pluma_Music_Home_MixGenreBlues
    case "mix_genre_classical":
        return strings.Pluma_Music_Home_MixGenreClassical
    case "mix_genre_country":
        return strings.Pluma_Music_Home_MixGenreCountry
    case "mix_genre_electronic":
        return strings.Pluma_Music_Home_MixGenreElectronic
    case "mix_genre_folk":
        return strings.Pluma_Music_Home_MixGenreFolk
    case "mix_genre_hiphop":
        return strings.Pluma_Music_Home_MixGenreHiphop
    case "mix_genre_jazz":
        return strings.Pluma_Music_Home_MixGenreJazz
    case "mix_genre_latin":
        return strings.Pluma_Music_Home_MixGenreLatin
    case "mix_genre_metal":
        return strings.Pluma_Music_Home_MixGenreMetal
    case "mix_genre_pop":
        return strings.Pluma_Music_Home_MixGenrePop
    case "mix_genre_reggae":
        return strings.Pluma_Music_Home_MixGenreReggae
    case "mix_genre_rock":
        return strings.Pluma_Music_Home_MixGenreRock
    case "mix_genre_soul":
        return strings.Pluma_Music_Home_MixGenreSoul
    default:
        return ""
    }
}

extension PlumaMusicHomeLayout {
    /// The genres this build has a name for: a newer server may have more.
    func namedGenreMixes(strings: PresentationStrings) -> [Mix] {
        return self.genreMixes.filter { !plumaMusicKindTitle($0.kind, strings: strings).isEmpty }
    }
}

struct PlumaMusicHomeView: View {
    /// Where the colours of the genre covers begin, away from those of the cards above them.
    static let genreColorsStart = 5

    @EnvironmentObject private var model: PlumaMusicScreenModel
    @ObservedObject var home: PlumaMusicHomeModel

    var body: some View {
        PlumaMusicLoading(state: self.home.state, retry: { self.home.refresh() }) { layout in
            if layout.isEmpty {
                PlumaMusicNotice(symbol: "music.note", title: self.model.strings.Pluma_Music_Empty)
            } else {
                self.content(layout)
            }
        }
    }

    @ViewBuilder private func content(_ layout: PlumaMusicHomeLayout) -> some View {
        let strings = self.model.strings
        let genres = layout.namedGenreMixes(strings: strings)
        VStack(alignment: .leading, spacing: 0.0) {
            if !layout.picks.isEmpty {
                PlumaMusicShelfHeader(title: strings.Pluma_Music_Home_TopPicks)
                PlumaMusicShelf {
                    ForEach(Array(layout.picks.enumerated()), id: \.element.id) { index, pick in
                        PlumaMusicPickCard(pick: pick, colors: PlumaMusicPalette.colors(place: index, start: 1))
                    }
                }
            }
            if !layout.recentAlbums.isEmpty || !layout.recentTracks.isEmpty {
                PlumaMusicShelfHeader(title: strings.Pluma_Music_Home_Recent)
                PlumaMusicShelf {
                    ForEach(layout.recentAlbums, id: \.id) { album in
                        PlumaMusicCard(album: album, model: self.model)
                    }
                    ForEach(layout.recentTracks, id: \.id) { track in
                        PlumaMusicCard(title: track.title, subtitle: track.performer, action: {
                            self.model.tap(track, in: layout.recentTracks)
                        }, picture: {
                            PlumaMusicCover(image: track.cover, kind: .track, side: PlumaMusicTheme.card)
                        })
                    }
                }
            }
            if !genres.isEmpty {
                PlumaMusicShelfHeader(title: strings.Pluma_Music_Home_MadeForYou)
                PlumaMusicShelf {
                    ForEach(Array(genres.enumerated()), id: \.element.id) { index, mix in
                        let title = plumaMusicKindTitle(mix.kind, strings: strings)
                        let colors = PlumaMusicPalette.colors(place: index, start: PlumaMusicHomeView.genreColorsStart)
                        PlumaMusicCard(title: title, subtitle: plumaMusicPerformers(mix.tracks), action: {
                            self.model.open(.mix(mix, colors: colors))
                        }, picture: {
                            PlumaMusicPaintedCover(colors: colors, title: title, side: PlumaMusicTheme.card)
                        })
                    }
                }
            }
            if !layout.stations.isEmpty {
                PlumaMusicShelfHeader(title: strings.Pluma_Music_Home_Stations)
                PlumaMusicShelf {
                    ForEach(layout.stations, id: \.id) { artist in
                        // A station plays at once instead of opening a page.
                        PlumaMusicCard(title: artist.name, subtitle: strings.Pluma_Music_Station, action: {
                            self.model.playRadio(.artist(artist.id))
                        }, picture: {
                            PlumaMusicCover(image: artist.photo, kind: .artist, side: PlumaMusicTheme.card)
                            .overlay(alignment: .bottomTrailing) {
                                ZStack {
                                    Circle().fill(self.model.theme.accent)
                                    if self.model.startingRadio == .artist(artist.id) {
                                        ProgressView().progressViewStyle(CircularProgressViewStyle(tint: self.model.theme.onAccent))
                                    } else {
                                        Image(systemName: "dot.radiowaves.left.and.right").font(.system(size: 17.0, weight: .semibold)).foregroundColor(self.model.theme.onAccent)
                                    }
                                }
                                .frame(width: 42.0, height: 42.0)
                                .padding(4.0)
                                .accessibilityHidden(true)
                            }
                        })
                    }
                }
            }
            if !layout.newAlbums.isEmpty {
                PlumaMusicShelfHeader(title: strings.Pluma_Music_Home_NewAlbums)
                PlumaMusicShelf {
                    ForEach(layout.newAlbums, id: \.id) { album in
                        PlumaMusicCard(album: album, model: self.model)
                    }
                }
            }
            if !layout.artists.isEmpty {
                PlumaMusicShelfHeader(title: strings.Pluma_Music_Home_Artists)
                PlumaMusicShelf(spacing: 16.0) {
                    ForEach(layout.artists, id: \.id) { artist in
                        PlumaMusicCard(artist: artist, model: self.model)
                    }
                }
            }
            ForEach(layout.charts) { chart in
                PlumaMusicShelfHeader(title: plumaMusicKindTitle(chart.kind, strings: strings), action: {
                    self.model.open(.chart(chart.chart, kind: chart.kind))
                })
                self.chart(chart)
            }
            PlumaMusicRadioCredit()
        }
    }

    /// The head of a chart: columns of four places.
    private func chart(_ chart: PlumaMusicHomeLayout.Chart) -> some View {
        let columns = (chart.tracks.count + 3) / 4
        let width = max(260.0, min(420.0, self.model.size.width - 48.0))
        return PlumaMusicShelf(spacing: 16.0) {
            ForEach(0 ..< columns, id: \.self) { column in
                VStack(spacing: 0.0) {
                    ForEach(Array(chart.tracks.enumerated().dropFirst(column * 4).prefix(4)), id: \.element.id) { index, track in
                        PlumaMusicTrackRow(track: track, lead: .place(index + 1), isLast: index % 4 == 3 || index == chart.tracks.count - 1, margin: 0.0, action: {
                            self.model.tap(track, in: chart.tracks)
                        })
                    }
                }
                .frame(width: width)
            }
        }
    }
}

/// "Kino, Zemfira, Molchat Doma": who is in a mix.
func plumaMusicPerformers(_ tracks: [PlumaMusicTrack]) -> String {
    var result: [String] = []
    for track in tracks where !track.performer.isEmpty && !result.contains(track.performer) {
        result.append(track.performer)
        if result.count == 3 {
            break
        }
    }
    return result.joined(separator: ", ")
}

/// Where the data of the radio come from, as their licence asks; the server names it in the app config.
private struct PlumaMusicRadioCredit: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel

    var body: some View {
        if let credit = self.model.context.currentAppConfiguration.with({ $0 }).data?["pluma_music_radio_credit"] as? String, !credit.isEmpty {
            Text(self.model.strings.Pluma_Music_RadioSource(credit).string)
            .font(self.model.theme.font(13.0))
            .foregroundColor(self.model.theme.secondary)
            .padding(.horizontal, PlumaMusicTheme.margin)
            .padding(.top, 28.0)
        }
    }
}

/// A wide card in its place's colours: a mix with the covers of what is in it, or an album.
private struct PlumaMusicPickCard: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let pick: PlumaMusicHomeLayout.Pick
    let colors: [UInt32]

    private static let size = CGSize(width: 320.0, height: 200.0)
    private static let ink = Color.black.opacity(0.86)
    /// The texts keep to the left of the card and the covers to the right, with room between them however the covers lean.
    private static let textWidth: CGFloat = 138.0
    private static let picturesLeft: CGFloat = 176.0

    private var caption: String {
        switch self.pick {
        case .mix:
            return self.model.strings.Pluma_Music_Home_MadeForYou
        case .newAlbum:
            return self.model.strings.Pluma_Music_NewRelease
        case .recentAlbum:
            return self.model.strings.Pluma_Music_ListenAgain
        }
    }

    private var title: String {
        switch self.pick {
        case let .mix(mix):
            return plumaMusicKindTitle(mix.kind, strings: self.model.strings)
        case let .newAlbum(album), let .recentAlbum(album):
            return album.title
        }
    }

    private var subtitle: String {
        switch self.pick {
        case let .mix(mix):
            return plumaMusicPerformers(mix.tracks)
        case let .newAlbum(album), let .recentAlbum(album):
            return album.performer
        }
    }

    /// The covers of a mix, one of each album.
    private func fan(_ tracks: [PlumaMusicTrack]) -> [PlumaMusicTrack] {
        var seen = Set<EngineMedia.Id>()
        return Array(tracks.filter { track in
            return track.cover.flatMap { seen.insert($0.imageId).inserted } ?? false
        }.prefix(3))
    }

    private func open() {
        switch self.pick {
        case let .mix(mix):
            self.model.open(.mix(mix, colors: self.colors))
        case let .newAlbum(album), let .recentAlbum(album):
            self.model.open(.album(album))
        }
    }

    private func play() {
        switch self.pick {
        case let .mix(mix):
            self.model.play(mix.tracks, shuffled: false)
        case let .newAlbum(album), let .recentAlbum(album):
            self.model.playAlbum(id: album.id)
        }
    }

    @ViewBuilder private var pictures: some View {
        switch self.pick {
        case let .mix(mix):
            // A mix has no picture of its own.
            let tracks = self.fan(mix.tracks)
            ZStack {
                ForEach(Array(tracks.enumerated()), id: \.element.id) { index, track in
                    let place = Double(index) - Double(tracks.count - 1) / 2.0
                    PlumaMusicCover(image: track.cover, kind: .track, side: 80.0, radius: 12.0)
                    .shadow(color: .black.opacity(0.35), radius: 10.0, y: 6.0)
                    .rotationEffect(.degrees(place * 11.0 + 4.0), anchor: .bottom)
                    .offset(x: CGFloat(place) * 20.0, y: place == 0.0 ? -8.0 : 0.0)
                    .zIndex(place == 0.0 ? 2.0 : 1.0)
                }
            }
            .frame(width: 126.0, height: 120.0)
        case let .newAlbum(album), let .recentAlbum(album):
            PlumaMusicCover(image: album.cover, kind: .album, side: 106.0, radius: 14.0)
            .shadow(color: .black.opacity(0.35), radius: 14.0, y: 8.0)
            .rotationEffect(.degrees(6.0))
            .frame(width: 126.0, height: 120.0)
        }
    }

    var body: some View {
        let size = PlumaMusicPickCard.size
        ZStack(alignment: .topLeading) {
            Button(action: self.open) {
                ZStack(alignment: .topLeading) {
                    LinearGradient(colors: [Color(rgb: self.colors[0]), Color(rgb: self.colors[1])], startPoint: .topLeading, endPoint: .bottomTrailing)
                    ZStack {
                        Circle().fill(Color(rgb: self.colors[2]).opacity(0.85)).frame(width: 230.0).blur(radius: 42.0).offset(x: 145.0, y: -50.0)
                        ForEach(0 ..< 3, id: \.self) { index in
                            Circle().stroke(Color.white.opacity(0.26 - Double(index) * 0.07), lineWidth: 2.0).frame(width: CGFloat(120 + index * 62)).offset(x: 112.0, y: 34.0)
                        }
                    }
                    .frame(width: size.width, height: size.height)
                    self.pictures.offset(x: PlumaMusicPickCard.picturesLeft, y: 22.0)
                    VStack(alignment: .leading, spacing: 3.0) {
                        Text(self.caption.uppercased()).font(.system(size: 11.0, weight: .bold)).foregroundColor(.black.opacity(0.55)).lineLimit(1).minimumScaleFactor(0.7)
                        Text(self.title).font(.system(size: 24.0, weight: .bold)).foregroundColor(PlumaMusicPickCard.ink).lineLimit(2).minimumScaleFactor(0.7)
                        Text(self.subtitle).font(.system(size: 14.0)).foregroundColor(.black.opacity(0.62)).lineLimit(2)
                    }
                    .frame(width: PlumaMusicPickCard.textWidth, alignment: .leading)
                    .clipped()
                    .padding(20.0)
                }
                .frame(width: size.width, height: size.height)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(Text("\(self.caption). \(self.title), \(self.subtitle)"))
            .accessibilityAddTraits(.isButton)

            HStack(spacing: 18.0) {
                Button(action: self.play) {
                    Image(systemName: "play.fill").font(.system(size: 20.0)).foregroundColor(.white).frame(width: 54.0, height: 54.0).background(Color.black.opacity(0.84), in: Circle())
                }
                .accessibilityLabel(Text(self.model.strings.Pluma_Music_Listen))
                switch self.pick {
                case let .newAlbum(album), let .recentAlbum(album):
                    let isSaved = self.model.saved.contains(.album(album.id))
                    Button {
                        self.model.toggleSaved(.album(album.id))
                    } label: {
                        Image(systemName: isSaved ? "heart.fill" : "heart").font(.system(size: 22.0)).foregroundColor(PlumaMusicPickCard.ink).frame(width: 44.0, height: 44.0)
                    }
                    .accessibilityLabel(Text(isSaved ? self.model.strings.Pluma_Music_RemoveFromLibrary : self.model.strings.Pluma_Music_AddToLibrary))
                case .mix:
                    EmptyView()
                }
            }
            .buttonStyle(.plain)
            .padding(.leading, 20.0)
            .padding(.top, size.height - 20.0 - 54.0)
        }
        .frame(width: size.width, height: size.height)
        .clipShape(RoundedRectangle(cornerRadius: 26.0, style: .continuous))
    }
}

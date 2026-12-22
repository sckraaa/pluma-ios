import Foundation
import SwiftUI
import UIKit
import Display
import TelegramPresentationData
import PlumaMusicSupport

/// The app's theme as the section's screens use it: the colours of its lists, the size of its texts.
struct PlumaMusicTheme {
    let isDark: Bool
    let background: Color
    let primary: Color
    let secondary: Color
    let tertiary: Color
    let accent: Color
    let onAccent: Color
    let separator: Color
    let destructive: Color
    /// Search fields, pills, large controls.
    let fill: Color
    /// The hairline around a picture, so that a light cover does not melt into a white screen.
    let pictureBorder: Color
    /// The ring of a check that is off.
    let checkBorder: Color
    private let textScale: CGFloat

    /// The margin of a screen: titles, shelves, plain rows.
    static let margin: CGFloat = 20.0
    static let cardRadius: CGFloat = 10.0
    static let pictureRadius: CGFloat = 6.0
    static let card: CGFloat = 160.0
    static let shelfSpacing: CGFloat = 12.0

    init(_ presentationData: PresentationData) {
        self.init(presentationData.theme, textScale: presentationData.listsFontSize.itemListBaseFontSize / 17.0)
    }

    init(_ theme: PresentationTheme, textScale: CGFloat = 1.0) {
        self.isDark = theme.overallDarkAppearance
        self.background = Color(theme.list.plainBackgroundColor)
        self.primary = Color(theme.list.itemPrimaryTextColor)
        self.secondary = Color(theme.list.itemSecondaryTextColor)
        self.tertiary = Color(theme.list.disclosureArrowColor)
        self.accent = Color(theme.list.itemAccentColor)
        self.onAccent = Color(theme.list.itemCheckColors.foregroundColor)
        self.separator = Color(theme.list.itemPlainSeparatorColor)
        self.destructive = Color(theme.list.itemDestructiveColor)
        self.fill = Color(theme.list.itemPrimaryTextColor.withMultipliedAlpha(theme.overallDarkAppearance ? 0.1 : 0.06))
        self.pictureBorder = Color(UIColor(white: theme.overallDarkAppearance ? 1.0 : 0.0, alpha: theme.overallDarkAppearance ? 0.1 : 0.08))
        self.checkBorder = Color(theme.list.itemCheckColors.strokeColor)
        self.textScale = textScale
    }

    /// `size`: at the app's usual text size.
    func font(_ size: CGFloat, _ weight: SwiftUI.Font.Weight = .regular) -> SwiftUI.Font {
        return .system(size: floor(size * self.textScale), weight: weight)
    }

    /// A height that holds texts of the app's text size.
    func height(_ value: CGFloat) -> CGFloat {
        return floor(value * max(1.0, self.textScale))
    }
}

extension Color {
    init(rgb: UInt32) {
        self.init(UIColor(rgb: rgb))
    }
}

/// The hairline of a list. Pad its leading edge to the start of the row's text.
struct PlumaMusicHairline: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel

    var body: some View {
        Rectangle().fill(self.model.theme.separator).frame(height: UIScreenPixel)
    }
}

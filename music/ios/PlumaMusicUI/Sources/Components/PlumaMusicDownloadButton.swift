import Foundation
import SwiftUI
import TelegramCore

/// Where a download is: an arrow, a ring that fills, a mark of what is on the device.
struct PlumaMusicDownloadSymbol: View {
    let status: PlumaMusicOfflineStatus?
    let color: Color
    let readyColor: Color
    var size: CGFloat = 19.0

    var body: some View {
        switch self.status {
        case nil:
            Image(systemName: "arrow.down.circle").font(.system(size: self.size, weight: .semibold)).foregroundColor(self.color)
        case .waiting:
            Image(systemName: "clock").font(.system(size: self.size, weight: .semibold)).foregroundColor(self.color)
        case let .loading(share):
            ZStack {
                Circle().stroke(self.color.opacity(0.35), lineWidth: 2.5)
                Circle().trim(from: 0.0, to: CGFloat(max(0.03, share))).stroke(self.readyColor, style: StrokeStyle(lineWidth: 2.5, lineCap: .round)).rotationEffect(.degrees(-90.0))
                RoundedRectangle(cornerRadius: 1.5).fill(self.readyColor).frame(width: self.size * 0.3, height: self.size * 0.3)
            }
            .frame(width: self.size, height: self.size)
        case .ready:
            Image(systemName: "arrow.down.circle.fill").font(.system(size: self.size, weight: .semibold)).foregroundColor(self.readyColor)
        case .failed:
            Image(systemName: "exclamationmark.circle").font(.system(size: self.size, weight: .semibold)).foregroundColor(self.color)
        }
    }
}

struct PlumaMusicDownloadButton: View {
    @EnvironmentObject private var model: PlumaMusicScreenModel
    let status: PlumaMusicOfflineStatus?
    let color: Color
    let readyColor: Color
    let action: () -> Void

    var body: some View {
        Button(action: self.action) {
            PlumaMusicDownloadSymbol(status: self.status, color: self.color, readyColor: self.readyColor).frame(width: 46.0, height: 36.0).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(self.model.downloadTitle(self.status)))
        .accessibilityValue(Text(self.model.downloadText(self.status) ?? ""))
    }
}

extension PlumaMusicOfflineStatus {
    var isFailed: Bool {
        if case .failed = self {
            return true
        }
        return false
    }
}

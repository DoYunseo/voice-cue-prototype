import AVKit
import SwiftUI

@main
struct VoiceCueLabApp: App {
    @StateObject private var library = Library()
    @StateObject private var player = Player()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(library)
                .environmentObject(player)
        }
    }
}

struct RootView: View {
    @EnvironmentObject var library: Library
    @EnvironmentObject var player: Player

    var body: some View {
        VStack(spacing: 0) {
            OutputBar()
            TabView {
                AskView().tabItem { Label("대화", systemImage: "bubble.left.and.text.bubble.right") }
                BrowseView().tabItem { Label("듣기", systemImage: "waveform") }
                BlindView().tabItem { Label("평가", systemImage: "checklist") }
                SettingsView().tabItem { Label("설정", systemImage: "gearshape") }
            }
        }
    }
}

/// 화면 맨 위: 지금 소리가 어디로 나가는지 + 출력 장치 고르기
struct OutputBar: View {
    @EnvironmentObject var player: Player

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 10) {
                Image(systemName: player.glassesConnected ? "eyeglasses" : "iphone")
                    .font(.title3)
                    .foregroundStyle(player.glassesConnected ? .green : .orange)
                VStack(alignment: .leading, spacing: 1) {
                    Text(player.glassesConnected ? "안경(블루투스)으로 출력" : "폰으로 출력 중")
                        .font(.subheadline.weight(.semibold))
                    Text(player.routeName).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                RoutePicker().frame(width: 36, height: 36)
            }
            if let err = player.lastError {
                Text(err).font(.caption).foregroundStyle(.red)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
        .background(.bar)
    }
}

struct RoutePicker: UIViewRepresentable {
    func makeUIView(context: Context) -> AVRoutePickerView {
        let v = AVRoutePickerView()
        v.prioritizesVideoDevices = false
        return v
    }
    func updateUIView(_ uiView: AVRoutePickerView, context: Context) {}
}

/// 패키지가 없을 때 안내
struct EmptyPackageView: View {
    var body: some View {
        ContentUnavailableView {
            Label("음성 자극이 없어요", systemImage: "waveform.slash")
        } description: {
            Text("맥에서\n`python -m tts_lab export-app <run>` 후 다시 빌드하거나,\n`python -m tts_lab serve <run>` 을 켜고 설정 > Mac에서 받기를 눌러 주세요.")
        }
    }
}

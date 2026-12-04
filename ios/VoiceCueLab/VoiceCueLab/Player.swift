import AVFoundation
import Foundation
import MediaPlayer

/// 음성 재생. 오디오 세션은 .playback 이라 Ray-Ban Meta 를 블루투스로 연결하면 안경 스피커로 나와요.
@MainActor
final class Player: NSObject, ObservableObject, AVAudioPlayerDelegate {
    @Published private(set) var playingID: String?
    @Published private(set) var waitingID: String?      // 추가 지연 대기 중
    @Published private(set) var position: Double = 0
    @Published private(set) var routeName = "-"
    @Published private(set) var lastError: String?
    @Published private(set) var glassesConnected = false   // 출력이 블루투스 기기(안경)인지
    @Published private(set) var lastRemoteEvent: String?

    /// 안경 터치패드 탭(블루투스 재생/정지 명령)이 들어오면 호출돼요. 화면마다 원하는 동작을 넣어요.
    var onRemoteTrigger: (() -> Void)?
    var requireGlasses: Bool { UserDefaults.standard.bool(forKey: "requireGlasses") }

    /// 파일 안의 응답 지연(lead) 외에 재생 전에 더 기다리는 시간 (설정에서 조절)
    var extraDelay: Double { UserDefaults.standard.double(forKey: "extraDelay") }
    var onFinish: ((String) -> Void)?

    private var player: AVAudioPlayer?
    private var timer: Timer?
    private var startTask: Task<Void, Never>?

    override init() {
        super.init()
        let session = AVAudioSession.sharedInstance()
        try? session.setCategory(.playback, mode: .spokenAudio, options: [])
        try? session.setActive(true)
        updateRoute()
        setupRemoteCommands()
        NotificationCenter.default.addObserver(forName: AVAudioSession.routeChangeNotification, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.updateRoute() }
        }
    }

    func updateRoute() {
        let outs = AVAudioSession.sharedInstance().currentRoute.outputs
        routeName = outs.map { "\($0.portName) (\(Self.portLabel($0.portType)))" }.joined(separator: ", ")
        if routeName.isEmpty { routeName = "-" }
        glassesConnected = outs.contains { [.bluetoothA2DP, .bluetoothHFP, .bluetoothLE].contains($0.portType) }
    }

    // MARK: 안경 터치패드 → 블루투스 미디어 명령 (AVRCP)
    private func setupRemoteCommands() {
        let c = MPRemoteCommandCenter.shared()
        let handler: (String) -> (MPRemoteCommandEvent) -> MPRemoteCommandHandlerStatus = { name in
            { [weak self] _ in
                MainActor.assumeIsolated {
                    guard let self else { return }
                    self.lastRemoteEvent = "\(name) · \(Date().formatted(date: .omitted, time: .standard))"
                    if self.playingID != nil || self.waitingID != nil { self.stop() } else { self.onRemoteTrigger?() }
                }
                return .success
            }
        }
        c.togglePlayPauseCommand.addTarget(handler: handler("재생/정지"))
        c.playCommand.addTarget(handler: handler("재생"))
        c.pauseCommand.addTarget(handler: handler("정지"))
        c.nextTrackCommand.addTarget(handler: handler("다음"))
        // 처음부터 명령을 받으려면 '지금 재생 중' 앱이어야 해요
        MPNowPlayingInfoCenter.default().nowPlayingInfo = [MPMediaItemPropertyTitle: "Voice Cue Lab", MPNowPlayingInfoPropertyPlaybackRate: 0.0]
    }

    private func setNowPlaying(_ title: String?, duration: Double = 0) {
        var info: [String: Any] = [MPMediaItemPropertyTitle: title ?? "Voice Cue Lab"]
        info[MPMediaItemPropertyPlaybackDuration] = duration
        info[MPNowPlayingInfoPropertyPlaybackRate] = title == nil ? 0.0 : 1.0
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info
    }

    static func portLabel(_ t: AVAudioSession.Port) -> String {
        switch t {
        case .builtInSpeaker: return "폰 스피커"
        case .builtInReceiver: return "수화부"
        case .bluetoothA2DP: return "블루투스"
        case .bluetoothHFP: return "블루투스 통화"
        case .bluetoothLE: return "블루투스 LE"
        case .headphones: return "이어폰"
        case .airPlay: return "AirPlay"
        default: return t.rawValue
        }
    }

    func isActive(_ id: String) -> Bool { playingID == id || waitingID == id }

    func toggle(_ clip: Clip, in pkg: LoadedPackage) {
        if isActive(clip.id) { stop() } else { play(clip, in: pkg) }
    }

    func play(_ clip: Clip, in pkg: LoadedPackage, from start: Double = 0, useDelay: Bool = true) {
        playFile(pkg.url(for: clip), id: clip.id, title: clip.cond, from: start, useDelay: useDelay)
    }

    /// 대화 탭의 실시간 응답처럼 패키지 밖 파일 재생
    func playFile(_ url: URL, id: String, title: String = "AI 응답", from start: Double = 0, useDelay: Bool = true) {
        stop()
        lastError = nil
        updateRoute()
        if requireGlasses && !glassesConnected {
            lastError = "안경(블루투스)으로 연결돼 있지 않아서 재생하지 않았어요. 위의 출력 버튼에서 안경을 고르세요."
            return
        }
        let delay = useDelay ? extraDelay : 0
        waitingID = id
        startTask = Task { [weak self] in
            if delay > 0 { try? await Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000)) }
            guard let self, !Task.isCancelled else { return }
            self.waitingID = nil
            do {
                try AVAudioSession.sharedInstance().setActive(true)
                let p = try AVAudioPlayer(contentsOf: url)
                p.delegate = self
                p.currentTime = max(0, min(start, p.duration - 0.05))
                p.prepareToPlay()
                p.play()
                self.player = p
                self.playingID = id
                self.position = p.currentTime
                self.setNowPlaying(title, duration: p.duration)
                self.timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 30, repeats: true) { [weak self] _ in
                    MainActor.assumeIsolated {
                        guard let self, let p = self.player else { return }
                        self.position = p.currentTime
                    }
                }
            } catch {
                self.lastError = "재생 실패: \(error.localizedDescription)"
            }
        }
    }

    func stop() {
        startTask?.cancel()
        startTask = nil
        timer?.invalidate()
        timer = nil
        player?.stop()
        player = nil
        playingID = nil
        waitingID = nil
        position = 0
        setNowPlaying(nil)
    }

    nonisolated func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        Task { @MainActor in
            guard let id = self.playingID else { return }
            self.stop()
            self.onFinish?(id)
        }
    }
}

import AVFoundation
import Speech

/// 질문 받아쓰기 (한국어). 안경 마이크(블루투스 HFP) 또는 폰 마이크.
/// 듣는 동안만 녹음 세션으로 바꾸고, 끝나면 고음질 재생 세션(.playback)으로 돌려놔요.
@MainActor
final class Listener: ObservableObject {
    @Published private(set) var transcript = ""
    @Published private(set) var isListening = false
    @Published private(set) var inputName = ""
    @Published var error: String?

    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "ko-KR"))
    private let engine = AVAudioEngine()
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var finalReceived = false

    func authorize() async -> Bool {
        let speech = await withCheckedContinuation { c in
            SFSpeechRecognizer.requestAuthorization { c.resume(returning: $0 == .authorized) }
        }
        let mic = await AVAudioApplication.requestRecordPermission()
        if !speech { error = "설정 > 개인정보 보호 > 음성 인식에서 허용해 주세요." }
        else if !mic { error = "설정 > 개인정보 보호 > 마이크에서 허용해 주세요." }
        return speech && mic
    }

    func start(useGlassesMic: Bool) async {
        guard !isListening else { return }
        error = nil
        guard await authorize() else { return }
        guard let recognizer, recognizer.isAvailable else { error = "한국어 음성 인식을 지금 쓸 수 없어요."; return }
        do {
            let s = AVAudioSession.sharedInstance()
            try s.setCategory(.playAndRecord, mode: .default, options: useGlassesMic ? [.allowBluetooth] : [.defaultToSpeaker])
            try s.setActive(true)
            let inputs = s.availableInputs ?? []
            if useGlassesMic {
                guard let bt = inputs.first(where: { $0.portType == .bluetoothHFP }) else {
                    throw NSError(domain: "Listener", code: 1, userInfo: [NSLocalizedDescriptionKey: "블루투스 마이크(안경)를 찾지 못했어요. 안경 연결을 확인하거나 폰 마이크로 바꿔 주세요."])
                }
                try s.setPreferredInput(bt)
            } else if let mic = inputs.first(where: { $0.portType == .builtInMic }) {
                try s.setPreferredInput(mic)
            }
            inputName = s.currentRoute.inputs.first?.portName ?? "-"

            let req = SFSpeechAudioBufferRecognitionRequest()
            req.shouldReportPartialResults = true
            req.taskHint = .search
            request = req
            transcript = ""
            finalReceived = false
            let input = engine.inputNode
            let format = input.outputFormat(forBus: 0)
            input.removeTap(onBus: 0)
            input.installTap(onBus: 0, bufferSize: 1024, format: format) { buf, _ in req.append(buf) }
            engine.prepare()
            try engine.start()
            task = recognizer.recognitionTask(with: req) { [weak self] result, err in
                let text = result?.bestTranscription.formattedString
                let isFinal = result?.isFinal ?? false
                Task { @MainActor in
                    guard let self else { return }
                    if let text { self.transcript = text }
                    if isFinal || err != nil { self.finalReceived = true }
                }
            }
            isListening = true
        } catch {
            self.error = error.localizedDescription
            restorePlayback()
        }
    }

    /// 듣기를 멈추고 최종 문장을 돌려줘요 (최종 인식 결과를 최대 1초 기다려요)
    func finish() async -> String {
        guard isListening else { return transcript }
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        request?.endAudio()
        for _ in 0..<20 where !finalReceived { try? await Task.sleep(nanoseconds: 50_000_000) }
        task?.cancel()
        task = nil
        request = nil
        isListening = false
        restorePlayback()
        return transcript.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    func cancel() {
        guard isListening else { return }
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        task?.cancel()
        task = nil
        request = nil
        isListening = false
        restorePlayback()
    }

    private func restorePlayback() {
        let s = AVAudioSession.sharedInstance()
        try? s.setPreferredInput(nil)
        try? s.setCategory(.playback, mode: .spokenAudio, options: [])
        try? s.setActive(true)
    }
}

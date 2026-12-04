import SwiftUI

/// 대화 탭: 질문(말 또는 글) → 맥 서버(python -m tts_lab assistant) → 불확실성 단서가 담긴 음성 답 → 안경으로 재생
struct AskView: View {
    @EnvironmentObject var player: Player
    @StateObject private var listener = Listener()
    @Environment(\.scenePhase) private var scenePhase

    struct Health: Decodable {
        struct Cond: Decodable, Hashable { let id: String; let desc: String }
        struct Rule: Decodable, Hashable { let min: Double; let condition: String }
        let llm: String
        let providers: [String]
        let conditions: [Cond]
        let autoMap: [Rule]
        let defaultProvider: String
        let defaultMode: String
    }

    struct Turn: Decodable, Identifiable {
        struct Timing: Decodable { let llmS: Double; let ttsS: Double; let totalS: Double }
        let id: String
        let question: String
        let answer: String
        let spoken: String
        let confidence: Double
        let reason: String
        let cueMode: String
        let lexicalHedges: Bool?
        let condition: String
        let conditionDesc: String
        let provider: String
        let mode: String
        let dropped: String
        let duration: Double
        let audioUrl: String
        let timing: Timing
        var localFile: URL? = nil

        enum CodingKeys: String, CodingKey {
            case id, question, answer, spoken, confidence, reason, cueMode, lexicalHedges, condition, conditionDesc, provider, mode, dropped, duration, audioUrl, timing
        }
    }

    enum CueMode: String, CaseIterable { case auto = "자동 (LLM 확신도)", fixed = "고정 조건" }

    @AppStorage("assistantAddress") private var address = ServerFinder.defaultAddress
    @AppStorage("ask.cueMode") private var cueMode = CueMode.auto
    @AppStorage("ask.condition") private var condition = "C7_combined"
    @AppStorage("ask.provider") private var provider = ""
    @AppStorage("ask.mode") private var mode = "native"
    @AppStorage("ask.glassesMic") private var glassesMic = true
    @AppStorage("ask.showAnswer") private var showAnswer = true
    @AppStorage("ask.hedges") private var hedges = true
    @AppStorage("ask.context") private var context = ""
    @State private var health: Health?
    @State private var status: String?
    @State private var busy = false
    @State private var typed = ""
    @State private var turns: [Turn] = []
    @State private var showSettings = true
    @State private var connecting = false

    var body: some View {
        NavigationStack {
            List {
                Section {
                    DisclosureGroup("서버 · 단서 설정", isExpanded: $showSettings) { settings }
                }
                Section { inputArea }
                if let status { Section { Text(status).font(.caption).foregroundStyle(status.hasPrefix("오류") ? .red : .secondary) } }
                ForEach(turns.reversed()) { t in Section { turnRow(t) } }
            }
            .navigationTitle("대화")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                if !turns.isEmpty { Button("새 대화") { turns.removeAll(); resetNext = true } }
            }
        }
        .onAppear { bindRemote(); if health == nil { Task { await connect() } } }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active, health == nil { Task { await connect() } }
        }
    }

    @State private var resetNext = true

    // MARK: 설정
    @ViewBuilder private var settings: some View {
        HStack {
            TextField("http://맥IP:8766", text: $address).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
            Button("연결") { Task { await connect() } }.disabled(connecting)
        }
        if connecting { Text("서버 찾는 중… (저장된 주소 → 기본 주소 → 같은 Wi-Fi 자동 검색)").font(.caption).foregroundStyle(.secondary) }
        if let h = health {
            Text("연결됨 · LLM \(h.llm) · TTS \(h.providers.joined(separator: ", "))").font(.caption).foregroundStyle(.green)
            Picker("단서", selection: $cueMode) { ForEach(CueMode.allCases, id: \.self) { Text($0.rawValue).tag($0) } }.pickerStyle(.segmented)
            if cueMode == .fixed {
                Picker("조건", selection: $condition) { ForEach(h.conditions, id: \.id) { Text("\($0.id) · \($0.desc)").tag($0.id) } }
            } else {
                Text(h.autoMap.map { "≥" + String(format: "%.1f", $0.min) + " → " + $0.condition }.joined(separator: "\n"))
                    .font(.caption.monospaced()).foregroundStyle(.secondary)
            }
            Picker("TTS 모델", selection: $provider) { ForEach(h.providers, id: \.self) { Text($0).tag($0) } }
            Picker("모드", selection: $mode) { Text("native").tag("native"); Text("post").tag("post") }.pickerStyle(.segmented)
        }
        Picker("마이크", selection: $glassesMic) { Text("안경 마이크").tag(true); Text("폰 마이크").tag(false) }.pickerStyle(.segmented)
        Toggle("답 문장에 '음…', '아마' 허용", isOn: $hedges)
        Toggle("답 텍스트 보기", isOn: $showAnswer)
        VStack(alignment: .leading) {
            Text("상황 · 메뉴 정보 (비우면 서버 기본값)").font(.caption).foregroundStyle(.secondary)
            TextEditor(text: $context).frame(minHeight: 70).font(.callout)
        }
    }

    // MARK: 입력
    private var inputArea: some View {
        VStack(spacing: 12) {
            Button {
                Task { listener.isListening ? await stopAndSend() : await listener.start(useGlassesMic: glassesMic) }
            } label: {
                VStack(spacing: 6) {
                    Image(systemName: listener.isListening ? "stop.fill" : (busy ? "ellipsis" : "mic.fill"))
                        .font(.system(size: 32)).frame(width: 84, height: 84)
                        .background(Circle().fill(listener.isListening ? Color.red : Color.accentColor)).foregroundStyle(.white)
                    Text(listener.isListening ? "듣는 중 · 다시 누르면 보내기" : (busy ? "답 만드는 중…" : "눌러서 말하기 (안경 탭도 가능)"))
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            .buttonStyle(.plain).disabled(busy || health == nil)
            if listener.isListening || !listener.transcript.isEmpty {
                Text(listener.transcript.isEmpty ? "…" : listener.transcript).font(.callout).frame(maxWidth: .infinity, alignment: .leading)
                if listener.isListening { Text("입력: \(listener.inputName)").font(.caption2).foregroundStyle(.secondary) }
            }
            if let e = listener.error { Text(e).font(.caption).foregroundStyle(.red) }
            HStack {
                TextField("또는 질문 입력", text: $typed).textFieldStyle(.roundedBorder).onSubmit { send(typed) }
                Button("보내기") { send(typed) }.disabled(typed.trimmingCharacters(in: .whitespaces).isEmpty || busy || health == nil)
            }
        }
        .padding(.vertical, 6)
    }

    // MARK: 대화 기록
    private func turnRow(_ t: Turn) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Q. \(t.question)").font(.subheadline.weight(.semibold))
            if showAnswer { Text("A. \(t.spoken)").font(.callout) }
            HStack(spacing: 6) {
                chip(String(format: "확신도 %.2f", t.confidence), t.confidence >= 0.8 ? .green : (t.confidence >= 0.5 ? .orange : .red))
                chip(t.condition, .blue)
                chip("\(t.provider)/\(t.mode)", .gray)
            }
            Text("\(t.conditionDesc) · \(t.cueMode == "auto" ? "자동" : "고정")\(t.lexicalHedges == true ? " · 말 표현 허용" : "") · LLM \(t.timing.llmS, specifier: "%.1f")s + TTS \(t.timing.ttsS, specifier: "%.1f")s")
                .font(.caption2).foregroundStyle(.secondary)
            if !t.reason.isEmpty { Text("확신도 이유: \(t.reason)").font(.caption2).foregroundStyle(.secondary) }
            if !t.dropped.isEmpty { Text("미적용 단서: \(t.dropped)").font(.caption2).foregroundStyle(.orange) }
            if let f = t.localFile {
                Button {
                    player.isActive(t.id) ? player.stop() : player.playFile(f, id: t.id, useDelay: false)
                } label: {
                    Label(player.isActive(t.id) ? "정지" : String(format: "다시 듣기 (%.1fs)", t.duration),
                          systemImage: player.isActive(t.id) ? "stop.fill" : "play.fill")
                }
            }
        }
    }

    private func chip(_ s: String, _ c: Color) -> some View {
        Text(s).font(.caption2.weight(.medium)).padding(.horizontal, 7).padding(.vertical, 3)
            .background(Capsule().fill(c.opacity(0.15))).foregroundStyle(c)
    }

    // MARK: 동작
    private var base: URL? {
        var s = address.trimmingCharacters(in: .whitespacesAndNewlines)
        if !s.hasPrefix("http") { s = "http://" + s }
        return URL(string: s)
    }

    private static let decoder: JSONDecoder = { let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase; return d }()

    private func connect() async {
        guard !connecting else { return }
        connecting = true
        defer { connecting = false }
        var candidates = [address, ServerFinder.defaultAddress].compactMap(ServerFinder.normalize)
        var found: (URL, Data)?
        for c in candidates where found == nil {
            if let d = await ServerFinder.probe(c) { found = (c, d) }
        }
        if found == nil, let c = await ServerFinder.discover(), let d = await ServerFinder.probe(c) {
            found = (c, d)
            candidates.append(c)
        }
        guard let (url, data) = found else {
            health = nil
            status = "오류: 서버를 찾지 못했어요. 맥에서 `python -m tts_lab assistant` 가 켜져 있고 같은 Wi-Fi 인지 확인하세요. 학교 Wi-Fi 는 기기끼리 연결을 막기도 해요."
            return
        }
        address = url.absoluteString
        do {
            let h = try Self.decoder.decode(Health.self, from: data)
            health = h
            if !h.providers.contains(provider) { provider = h.defaultProvider }
            if !h.conditions.contains(where: { $0.id == condition }) { condition = h.conditions.first?.id ?? "" }
            status = nil
        } catch {
            health = nil
            status = "오류: 서버에 연결하지 못했어요. 맥에서 `python -m tts_lab assistant` 가 켜져 있고 같은 Wi-Fi 인지 확인하세요. (\(error.localizedDescription))"
        }
    }

    private func stopAndSend() async {
        let q = await listener.finish()
        if q.isEmpty { status = "말소리를 알아듣지 못했어요. 다시 시도해 주세요."; return }
        send(q)
    }

    private func send(_ question: String) {
        let q = question.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty, !busy, let base else { return }
        typed = ""
        busy = true
        status = "생각 중… “\(q)”"
        player.stop()
        Task {
            defer { busy = false }
            do {
                var req = URLRequest(url: base.appendingPathComponent("ask"))
                req.httpMethod = "POST"
                req.timeoutInterval = 120
                req.setValue("application/json", forHTTPHeaderField: "Content-Type")
                var body: [String: Any] = ["question": q, "cue_mode": cueMode == .auto ? "auto" : "fixed",
                                           "condition": condition, "provider": provider, "mode": mode, "reset": resetNext,
                                           "lexical_hedges": hedges]
                if !context.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { body["context"] = context }
                req.httpBody = try JSONSerialization.data(withJSONObject: body)
                let (data, resp) = try await URLSession.shared.data(for: req)
                if (resp as? HTTPURLResponse)?.statusCode != 200 {
                    let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["error"] as? String
                    throw NSError(domain: "Ask", code: 1, userInfo: [NSLocalizedDescriptionKey: msg ?? "서버 오류"])
                }
                var turn = try Self.decoder.decode(Turn.self, from: data)
                resetNext = false
                let audioURL = URL(string: turn.audioUrl, relativeTo: base)!
                let (tmp, _) = try await URLSession.shared.download(from: audioURL)
                let dir = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("Live", isDirectory: true)
                try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                let dest = dir.appendingPathComponent(audioURL.lastPathComponent)
                try? FileManager.default.removeItem(at: dest)
                try FileManager.default.moveItem(at: tmp, to: dest)
                turn.localFile = dest
                turns.append(turn)
                status = nil
                player.playFile(dest, id: turn.id)
            } catch {
                status = "오류: \(error.localizedDescription)"
                if error is URLError {  // 서버 주소가 바뀌었을 수 있어요 → 다시 찾기
                    health = nil
                    await connect()
                }
            }
        }
    }

    /// 안경 탭: 듣는 중이면 보내기, 아니면 듣기 시작 (재생 중 탭은 Player 가 정지 처리)
    private func bindRemote() {
        player.onRemoteTrigger = {
            Task {
                if listener.isListening { await stopAndSend() }
                else if !busy && health != nil { await listener.start(useGlassesMic: glassesMic) }
            }
        }
    }
}

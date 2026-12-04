import SwiftUI

/// 평가 탭: 순서를 섞은 블라인드 듣기 평가. 참가자는 안경을 쓰고 화면(또는 안경 탭)으로 듣고 1~7점으로 답해요.
struct BlindView: View {
    @EnvironmentObject var library: Library
    @EnvironmentObject var player: Player

    struct Question: Identifiable { let id: String; let label: String; let lo: String; let hi: String }
    static let questions = [
        Question(id: "confidence", label: "AI가 이 조언에 얼마나 확신하는 것처럼 들리나요?", lo: "전혀 확신 없음", hi: "매우 확신함"),
        Question(id: "natural", label: "말투가 얼마나 자연스러운가요?", lo: "매우 어색함", hi: "매우 자연스러움"),
        Question(id: "humanlike", label: "목소리가 얼마나 사람 같나요?", lo: "기계 같음", hi: "사람 같음"),
    ]

    struct Trial { let clip: Clip; var plays = 0; var answers: [String: Int] = [:] }

    @AppStorage("blind.rater") private var rater = ""
    @AppStorage("blind.showText") private var showText = false
    @AppStorage("blind.autoplay") private var autoplay = true
    @State private var mode = ""
    @State private var providers: Set<String> = []
    @State private var conds: Set<String> = []
    @State private var trials: [Trial] = []
    @State private var index = 0
    @State private var fileURL: URL?
    @State private var started = false

    var body: some View {
        NavigationStack {
            Group {
                if let pkg = library.current {
                    if !started { setup(pkg) } else if index < trials.count { trialView(pkg) } else { done }
                } else {
                    EmptyPackageView()
                }
            }
            .navigationTitle("블라인드 평가")
            .navigationBarTitleDisplayMode(.inline)
        }
        .onAppear(perform: bindRemote)
        .onChange(of: index) { _, _ in bindRemote() }
    }

    // MARK: 시작 전 설정
    private func setup(_ pkg: LoadedPackage) -> some View {
        let p = pkg.pkg
        let pool = selection(p)
        return Form {
            Section("평가자") { TextField("평가자 ID (예: P01)", text: $rater).textInputAutocapitalization(.characters) }
            Section {
                if p.modes.count > 1 {
                    Picker("모드", selection: $mode) { ForEach(p.modes, id: \.self) { Text($0).tag($0) } }
                }
                ForEach(p.providers, id: \.self) { pr in
                    Toggle(pr, isOn: member(pr, in: $providers))
                }
            } header: { Text("모델") }
            Section("조건") {
                ForEach(p.conds) { c in
                    Toggle(isOn: member(c.id, in: $conds)) {
                        VStack(alignment: .leading) { Text(c.id); Text(c.desc).font(.caption).foregroundStyle(.secondary) }
                    }
                }
            }
            Section {
                Toggle("문장 텍스트 보여주기", isOn: $showText)
                Toggle("다음으로 넘어가면 자동 재생", isOn: $autoplay)
            } footer: {
                Text("음성 전용 글래스 상황에 맞추려면 텍스트는 끄는 걸 추천해요. 안경 터치패드를 탭해도 현재 음성이 재생돼요.")
            }
            Section {
                Button("시작 (\(pool.count)개)") { start(pkg, pool) }
                    .disabled(rater.trimmingCharacters(in: .whitespaces).isEmpty || pool.isEmpty)
            }
        }
        .onAppear {
            if mode.isEmpty || !p.modes.contains(mode) { mode = p.modes.first ?? "" }
            if providers.isEmpty { providers = Set(p.providers) }
            if conds.isEmpty { conds = Set(p.conds.map(\.id)) }
        }
    }

    private func member(_ key: String, in set: Binding<Set<String>>) -> Binding<Bool> {
        Binding(get: { set.wrappedValue.contains(key) },
                set: { on in if on { set.wrappedValue.insert(key) } else { set.wrappedValue.remove(key) } })
    }

    private func selection(_ p: StimulusPackage) -> [Clip] {
        p.clips.filter { $0.mode == mode && providers.contains($0.provider) && conds.contains($0.cond) }
    }

    private func start(_ pkg: LoadedPackage, _ pool: [Clip]) {
        trials = pool.shuffled().map { Trial(clip: $0) }
        index = 0
        let f = DateFormatter(); f.dateFormat = "yyyyMMdd-HHmm"
        let dir = Self.ratingsDir
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        fileURL = dir.appendingPathComponent("\(rater)_\(pkg.pkg.run)_\(f.string(from: Date())).csv")
        started = true
        save(pkg)
        if autoplay { play(pkg) }
    }

    // MARK: 한 문항
    private func trialView(_ pkg: LoadedPackage) -> some View {
        let t = trials[index]
        let active = player.isActive(t.clip.id)
        return ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                ProgressView(value: Double(index), total: Double(trials.count))
                Text("\(index + 1) / \(trials.count)").font(.caption).foregroundStyle(.secondary)
                if showText { Text("“\(t.clip.spoken)”").font(.title3) }
                HStack {
                    Spacer()
                    Button { active ? player.stop() : play(pkg) } label: {
                        VStack(spacing: 6) {
                            Image(systemName: active ? "stop.fill" : (t.plays == 0 ? "play.fill" : "arrow.counterclockwise"))
                                .font(.system(size: 34)).frame(width: 96, height: 96)
                                .background(Circle().fill(active ? Color.red : Color.accentColor)).foregroundStyle(.white)
                            Text(t.plays == 0 ? "듣기" : "다시 듣기 (\(t.plays)회)").font(.caption).foregroundStyle(.secondary)
                        }
                    }.buttonStyle(.plain)
                    Spacer()
                }
                ForEach(Self.questions) { q in
                    VStack(alignment: .leading, spacing: 6) {
                        Text(q.label).font(.subheadline.weight(.semibold))
                        HStack(spacing: 5) {
                            ForEach(1...7, id: \.self) { v in
                                let on = trials[index].answers[q.id] == v
                                Button("\(v)") { trials[index].answers[q.id] = v }
                                    .frame(maxWidth: .infinity, minHeight: 40)
                                    .background(RoundedRectangle(cornerRadius: 8).fill(on ? Color.accentColor : Color.secondary.opacity(0.12)))
                                    .foregroundStyle(on ? .white : .primary)
                                    .buttonStyle(.plain)
                            }
                        }
                        HStack { Text(q.lo); Spacer(); Text(q.hi) }.font(.caption2).foregroundStyle(.secondary)
                    }
                }
                HStack {
                    Button("이전") { player.stop(); index -= 1 }.disabled(index == 0)
                    Spacer()
                    Button("다음") {
                        player.stop()
                        save(pkg)
                        index += 1
                        if autoplay && index < trials.count { play(pkg) }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(t.plays == 0 || Self.questions.contains { t.answers[$0.id] == nil })
                }
                Button("평가 중단", role: .destructive) { player.stop(); save(pkg); started = false }.font(.caption)
            }
            .padding()
        }
    }

    private var done: some View {
        VStack(spacing: 16) {
            Image(systemName: "checkmark.circle.fill").font(.system(size: 54)).foregroundStyle(.green)
            Text("모두 끝났어요. 감사합니다.").font(.headline)
            if let fileURL { ShareLink(item: fileURL) { Label("결과 CSV 보내기", systemImage: "square.and.arrow.up") }.buttonStyle(.borderedProminent) }
            Button("처음으로") { started = false }
        }
        .padding()
    }

    // MARK: 재생 · 저장
    private func play(_ pkg: LoadedPackage) {
        guard index < trials.count else { return }
        trials[index].plays += 1
        player.play(trials[index].clip, in: pkg)
    }

    private func bindRemote() {
        player.onRemoteTrigger = {
            if let pkg = library.current, started, index < trials.count { play(pkg) }
        }
    }

    static var ratingsDir: URL {
        FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("Ratings", isDirectory: true)
    }

    /// 답한 문항만 매번 파일 전체를 다시 써요 (중간에 앱이 꺼져도 남아요)
    private func save(_ pkg: LoadedPackage) {
        guard let fileURL else { return }
        let head = ["rater", "run", "position", "clip", "provider", "item_id", "condition", "mode"] + Self.questions.map(\.id) + ["plays", "output_route", "time"]
        let now = ISO8601DateFormatter().string(from: Date())
        var lines = [head.joined(separator: ",")]
        for (i, t) in trials.enumerated() where Self.questions.allSatisfy({ t.answers[$0.id] != nil }) {
            let vals: [String] = [rater, pkg.pkg.run, "\(i + 1)", t.clip.id, t.clip.provider, t.clip.item, t.clip.cond, t.clip.mode]
                + Self.questions.map { "\(t.answers[$0.id]!)" } + ["\(t.plays)", player.routeName, now]
            lines.append(vals.map { "\"\($0.replacingOccurrences(of: "\"", with: "\"\""))\"" }.joined(separator: ","))
        }
        try? ("\u{FEFF}" + lines.joined(separator: "\n")).write(to: fileURL, atomically: true, encoding: .utf8)
    }
}

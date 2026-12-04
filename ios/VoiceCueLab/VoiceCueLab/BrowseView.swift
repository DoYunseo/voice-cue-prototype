import SwiftUI

/// 듣기 탭: 문장 하나를 고르고 조건별(한 모델) 또는 모델별(한 조건)로 나란히 들어요.
struct BrowseView: View {
    @EnvironmentObject var library: Library
    @EnvironmentObject var player: Player

    enum Axis: String, CaseIterable { case conditions = "조건 비교", providers = "모델 비교" }

    @AppStorage("browse.item") private var itemID = ""
    @AppStorage("browse.axis") private var axis = Axis.conditions
    @AppStorage("browse.provider") private var provider = ""
    @AppStorage("browse.cond") private var cond = ""
    @AppStorage("browse.mode") private var mode = ""
    @AppStorage("browse.showText") private var showText = true
    @State private var detail: Clip?
    @State private var lastClipID: String?

    var body: some View {
        NavigationStack {
            if let pkg = library.current {
                content(pkg)
                    .navigationTitle(pkg.pkg.run)
                    .navigationBarTitleDisplayMode(.inline)
                    .onAppear { fixSelection(pkg); bindRemote(pkg) }
                    .onChange(of: library.currentID) { _, _ in if let p = library.current { fixSelection(p); bindRemote(p) } }
                    .sheet(item: $detail) { ClipDetailView(clip: $0, pkg: pkg) }
            } else {
                EmptyPackageView()
            }
        }
    }

    private func rows(_ pkg: LoadedPackage) -> [(title: String, sub: String, chips: [String], clip: Clip?)] {
        let p = pkg.pkg
        switch axis {
        case .conditions:
            return p.conds.map { c in
                (c.id, c.desc, c.chips, p.clips.first { $0.provider == provider && $0.item == itemID && $0.cond == c.id && $0.mode == mode })
            }
        case .providers:
            return p.providers.map { pr in
                (pr, "", [], p.clips.first { $0.provider == pr && $0.item == itemID && $0.cond == cond && $0.mode == mode })
            }
        }
    }

    @ViewBuilder private func content(_ pkg: LoadedPackage) -> some View {
        let rs = rows(pkg)
        let shown = rs.compactMap(\.clip)
        let maxDur = max(1, shown.map(\.dur).max() ?? 1)
        let fr = F0.range(pkg.pkg.clips)
        List {
            Section {
                Picker("문장", selection: $itemID) {
                    ForEach(pkg.pkg.items) { Text("\($0.id) · \($0.text)").tag($0.id) }
                }
                Picker("비교", selection: $axis) {
                    ForEach(Axis.allCases, id: \.self) { Text($0.rawValue).tag($0) }
                }.pickerStyle(.segmented)
                if axis == .conditions {
                    Picker("모델", selection: $provider) { ForEach(pkg.pkg.providers, id: \.self) { Text($0).tag($0) } }
                } else {
                    Picker("조건", selection: $cond) { ForEach(pkg.pkg.conds) { Text("\($0.id) · \($0.desc)").tag($0.id) } }
                }
                if pkg.pkg.modes.count > 1 {
                    Picker("모드", selection: $mode) { ForEach(pkg.pkg.modes, id: \.self) { Text($0).tag($0) } }.pickerStyle(.segmented)
                }
                Toggle("문장 텍스트 보기", isOn: $showText)
            } footer: {
                Text("칸을 누르면 재생, 파형을 누르면 그 지점부터 재생해요. 안경 터치패드를 탭하면 마지막으로 들은 음성을 다시 재생해요. 보라 = 응답 지연, 노랑 = 휴지, 파란 선 = 피치.")
            }
            Section {
                ForEach(rs, id: \.title) { r in
                    if let c = r.clip {
                        ClipRow(title: r.title, sub: r.sub, chips: r.chips, clip: c, maxDur: maxDur, f0Range: fr,
                                showText: showText, onInfo: { detail = c }, onPlay: { lastClipID = c.id }, pkg: pkg)
                    } else {
                        HStack { Text(r.title).font(.subheadline); Spacer(); Text("없음").foregroundStyle(.secondary) }
                    }
                }
            }
        }
    }

    private func fixSelection(_ pkg: LoadedPackage) {
        let p = pkg.pkg
        if !p.items.contains(where: { $0.id == itemID }) { itemID = p.items.first?.id ?? "" }
        if !p.providers.contains(provider) { provider = p.providers.first ?? "" }
        if !p.conds.contains(where: { $0.id == cond }) { cond = p.conds.first?.id ?? "" }
        if !p.modes.contains(mode) { mode = p.modes.first ?? "" }
    }

    private func bindRemote(_ pkg: LoadedPackage) {
        player.onRemoteTrigger = {
            let clip = pkg.pkg.clips.first { $0.id == lastClipID } ?? rows(pkg).compactMap(\.clip).first
            if let clip { lastClipID = clip.id; player.play(clip, in: pkg) }
        }
    }
}

struct ClipRow: View {
    @EnvironmentObject var player: Player
    let title: String
    let sub: String
    let chips: [String]
    let clip: Clip
    let maxDur: Double
    let f0Range: ClosedRange<Double>
    let showText: Bool
    let onInfo: () -> Void
    let onPlay: () -> Void
    let pkg: LoadedPackage

    var body: some View {
        let active = player.isActive(clip.id)
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                Button {
                    onPlay()
                    player.toggle(clip, in: pkg)
                } label: {
                    Image(systemName: player.waitingID == clip.id ? "hourglass" : (active ? "stop.fill" : "play.fill"))
                        .frame(width: 34, height: 34)
                        .background(Circle().fill(active ? Color.red : Color.accentColor))
                        .foregroundStyle(.white)
                }.buttonStyle(.plain)
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.subheadline.weight(.semibold))
                    if !sub.isEmpty { Text(sub).font(.caption).foregroundStyle(.secondary) }
                }
                Spacer()
                Text(String(format: "%.2fs", clip.dur)).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                Button(action: onInfo) { Image(systemName: "info.circle") }.buttonStyle(.plain).foregroundStyle(.secondary)
            }
            if !chips.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 4) {
                        ForEach(chips, id: \.self) { Text($0).font(.caption2).padding(.horizontal, 6).padding(.vertical, 2).background(Capsule().fill(.quaternary)) }
                    }
                }
            }
            if showText { Text(clip.spoken).font(.caption).foregroundStyle(.secondary) }
            WaveformView(clip: clip, maxDur: maxDur, position: player.playingID == clip.id ? player.position : nil, f0Range: f0Range) { t in
                onPlay()
                player.play(clip, in: pkg, from: t, useDelay: false)
            }
            .frame(height: 56)
            MetricStrip(clip: clip)
            if !clip.dropped.isEmpty {
                Label("이 모델이 표현 못 한 단서: \(clip.dropped)", systemImage: "exclamationmark.triangle").font(.caption2).foregroundStyle(.orange)
            }
        }
        .padding(.vertical, 4)
    }
}

struct MetricStrip: View {
    let clip: Clip
    var body: some View {
        let d = clip.delta
        let m = clip.metrics
        HStack {
            cell("지연", d?.onsetMs ?? m.onsetMs, "ms", d != nil, 0)
            cell("휴지", d?.pauseTotalMs ?? m.pauseTotalMs, "ms", d != nil, 0)
            cell("속도", d?.speechRate ?? m.speechRate, "음절/s", d != nil, 2)
            cell("끝억양", d?.finalSlopeStS ?? m.finalSlopeStS, "st/s", d != nil, 1)
        }
    }

    private func cell(_ name: String, _ v: Double?, _ unit: String, _ isDelta: Bool, _ digits: Int) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text((isDelta ? "Δ" : "") + name).font(.system(size: 9)).foregroundStyle(.secondary)
            Text(v.map { (isDelta && $0 > 0 ? "+" : "") + String(format: "%.\(digits)f", $0) } ?? "–")
                .font(.caption2.monospacedDigit())
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct ClipDetailView: View {
    let clip: Clip
    let pkg: LoadedPackage

    var body: some View {
        NavigationStack {
            List {
                Section("음성") {
                    row("모델", clip.provider); row("문장", clip.item); row("조건", clip.cond); row("모드", clip.mode)
                    Text(clip.spoken).font(.callout)
                }
                Section("단서 처리") {
                    row("모델이 표현", clip.native.isEmpty ? "–" : clip.native)
                    row("후처리", clip.post.isEmpty ? "–" : clip.post)
                    row("미적용", clip.dropped.isEmpty ? "–" : clip.dropped)
                }
                Section("측정 (값 / C0 대비)") {
                    m("응답 지연 ms", clip.metrics.onsetMs, clip.delta?.onsetMs)
                    m("휴지 합 ms", clip.metrics.pauseTotalMs, clip.delta?.pauseTotalMs)
                    m("휴지 수", clip.metrics.pauseCount, clip.delta?.pauseCount)
                    m("말속도 음절/s", clip.metrics.speechRate, clip.delta?.speechRate)
                    m("조음속도 음절/s", clip.metrics.articulationRate, clip.delta?.articulationRate)
                    m("F0 평균 Hz", clip.metrics.f0MeanHz, clip.delta?.f0MeanHz)
                    m("피치 변동 st", clip.metrics.f0SdSt, clip.delta?.f0SdSt)
                    m("끝억양 st/s", clip.metrics.finalSlopeStS, clip.delta?.finalSlopeStS)
                }
                Section { Text(clip.file).font(.caption.monospaced()) }
            }
            .navigationTitle(clip.cond)
            .navigationBarTitleDisplayMode(.inline)
        }
        .presentationDetents([.medium, .large])
    }

    private func row(_ k: String, _ v: String) -> some View {
        HStack { Text(k).foregroundStyle(.secondary); Spacer(); Text(v) }
    }
    private func m(_ k: String, _ v: Double?, _ d: Double?) -> some View {
        HStack {
            Text(k).foregroundStyle(.secondary)
            Spacer()
            Text(v.map { String(format: "%.2f", $0) } ?? "–").monospacedDigit()
            Text(d.map { ($0 > 0 ? "+" : "") + String(format: "%.2f", $0) } ?? "").monospacedDigit().foregroundStyle(.secondary).frame(width: 70, alignment: .trailing)
        }
    }
}

import Foundation

// MARK: - 자극 패키지 (python -m tts_lab export-app / serve 가 만드는 stimuli.json)

struct StimulusPackage: Codable {
    let run: String
    let created: String?
    let items: [ItemInfo]
    let conds: [CondInfo]
    let providers: [String]
    let modes: [String]
    let clips: [Clip]
}

struct ItemInfo: Codable, Identifiable, Hashable {
    let id: String
    let text: String
    let topic: String?
    let correct: Bool?
}

struct CondInfo: Codable, Identifiable, Hashable {
    let id: String
    let desc: String
    let chips: [String]
}

struct Metrics: Codable, Hashable {
    let onsetMs: Double?
    let pauseTotalMs: Double?
    let pauseCount: Double?
    let speechRate: Double?
    let articulationRate: Double?
    let f0MeanHz: Double?
    let f0SdSt: Double?
    let finalSlopeStS: Double?
}

struct Clip: Codable, Identifiable, Hashable {
    let id: String
    let file: String
    let provider: String
    let item: String
    let cond: String
    let mode: String
    let spoken: String
    let dur: Double
    let lead: Double?
    let pauses: [[Double]]
    let env: [Double]
    let f0: [Double?]
    let f0Step: Double
    let f0T0: Double
    let native: String
    let post: String
    let dropped: String
    let metrics: Metrics
    let delta: Metrics?
}

struct LoadedPackage: Identifiable {
    enum Source: String { case bundled = "앱에 포함", downloaded = "Mac에서 받음" }
    let id: String          // source:run
    let source: Source
    let baseURL: URL
    let pkg: StimulusPackage

    func url(for clip: Clip) -> URL { baseURL.appendingPathComponent(clip.file) }
    func item(_ id: String) -> ItemInfo? { pkg.items.first { $0.id == id } }
    func cond(_ id: String) -> CondInfo? { pkg.conds.first { $0.id == id } }
}

// MARK: - 패키지 목록 관리

@MainActor
final class Library: ObservableObject {
    @Published private(set) var packages: [LoadedPackage] = []
    @Published var currentID: String? {
        didSet { UserDefaults.standard.set(currentID, forKey: "currentPackage") }
    }
    @Published var downloadStatus: String?
    @Published var isDownloading = false

    var current: LoadedPackage? { packages.first { $0.id == currentID } ?? packages.first }

    static var downloadsDir: URL {
        FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent("Runs", isDirectory: true)
    }

    init() {
        currentID = UserDefaults.standard.string(forKey: "currentPackage")
        reload()
    }

    func reload() {
        var found: [LoadedPackage] = []
        if let root = Bundle.main.url(forResource: "Stimuli", withExtension: nil) {
            found += scan(root, source: .bundled)
        }
        found += scan(Self.downloadsDir, source: .downloaded)
        packages = found
        if current == nil || !packages.contains(where: { $0.id == currentID }) {
            currentID = packages.first?.id
        }
    }

    private func scan(_ root: URL, source: LoadedPackage.Source) -> [LoadedPackage] {
        let dirs = (try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: nil)) ?? []
        return dirs.sorted { $0.lastPathComponent < $1.lastPathComponent }.compactMap { dir in
            let json = dir.appendingPathComponent("stimuli.json")
            guard let data = try? Data(contentsOf: json), let pkg = try? Self.decoder.decode(StimulusPackage.self, from: data) else { return nil }
            return LoadedPackage(id: "\(source.rawValue):\(dir.lastPathComponent)", source: source, baseURL: dir, pkg: pkg)
        }
    }

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    /// Mac 에서 `python -m tts_lab serve <run>` 으로 연 주소에서 패키지를 받아요.
    func download(from address: String) async {
        var text = address.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.hasPrefix("http") { text = "http://" + text }
        guard let base = URL(string: text) else { downloadStatus = "주소 형식이 이상해요"; return }
        isDownloading = true
        defer { isDownloading = false }
        do {
            downloadStatus = "목록 받는 중…"
            let (data, resp) = try await URLSession.shared.data(from: base.appendingPathComponent("stimuli.json"))
            guard (resp as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
            let pkg = try Self.decoder.decode(StimulusPackage.self, from: data)
            let dest = Self.downloadsDir.appendingPathComponent(pkg.run, isDirectory: true)
            let tmp = Self.downloadsDir.appendingPathComponent(".\(pkg.run)-\(UUID().uuidString)", isDirectory: true)
            try FileManager.default.createDirectory(at: tmp.appendingPathComponent("audio"), withIntermediateDirectories: true)
            for (n, clip) in pkg.clips.enumerated() {
                downloadStatus = "음성 받는 중 \(n + 1)/\(pkg.clips.count)"
                let (file, r) = try await URLSession.shared.download(from: base.appendingPathComponent(clip.file))
                guard (r as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
                try FileManager.default.moveItem(at: file, to: tmp.appendingPathComponent(clip.file))
            }
            try data.write(to: tmp.appendingPathComponent("stimuli.json"))
            try? FileManager.default.removeItem(at: dest)
            try FileManager.default.moveItem(at: tmp, to: dest)
            reload()
            currentID = "\(LoadedPackage.Source.downloaded.rawValue):\(pkg.run)"
            downloadStatus = "받기 완료 · \(pkg.run) · \(pkg.clips.count)개"
        } catch {
            downloadStatus = "받기 실패: \(error.localizedDescription)\n맥에서 serve 가 켜져 있고 같은 Wi-Fi 인지 확인하세요."
        }
    }

    func delete(_ p: LoadedPackage) {
        guard p.source == .downloaded else { return }
        try? FileManager.default.removeItem(at: p.baseURL)
        reload()
    }
}

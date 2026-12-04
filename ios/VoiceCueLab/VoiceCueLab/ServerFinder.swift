import Foundation
import Network

/// 맥 대화 서버 찾기: 저장된 주소 → 기본 주소 → Bonjour(_voicecue._tcp) 순서로 시도해요.
enum ServerFinder {
    static let defaultAddress = "http://172.21.163.88:8766"

    static func normalize(_ s: String) -> URL? {
        var t = s.trimmingCharacters(in: .whitespacesAndNewlines)
        if t.isEmpty { return nil }
        if !t.hasPrefix("http") { t = "http://" + t }
        return URL(string: t)
    }

    /// /health 가 2.5초 안에 응답하면 그 데이터를 돌려줘요
    static func probe(_ base: URL) async -> Data? {
        var req = URLRequest(url: base.appendingPathComponent("health"))
        req.timeoutInterval = 2.5
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return data
    }

    /// Bonjour 로 같은 네트워크의 서버를 찾아요. 서버가 TXT 레코드(url=http://IP:port)로 자기 Wi-Fi 주소를 알려줘요.
    static func discover(timeout: Double = 4) async -> URL? {
        let candidates = await browse(timeout: timeout)
        for url in candidates where await probe(url) != nil { return url }
        return nil
    }

    private final class Box: @unchecked Sendable {
        var done = false
        var urls: [URL] = []
    }

    private static func browse(timeout: Double) async -> [URL] {
        await withCheckedContinuation { (cont: CheckedContinuation<[URL], Never>) in
            let queue = DispatchQueue(label: "ServerFinder")
            let box = Box()
            let browser = NWBrowser(for: .bonjourWithTXTRecord(type: "_voicecue._tcp", domain: nil), using: .tcp)
            let finish: @Sendable () -> Void = {
                guard !box.done else { return }
                box.done = true
                browser.cancel()
                cont.resume(returning: box.urls)
            }
            browser.browseResultsChangedHandler = { results, _ in
                for r in results {
                    if case let .bonjour(txt) = r.metadata, let s = txt["url"], let u = URL(string: s), !box.urls.contains(u) {
                        box.urls.append(u)
                    }
                }
                if !box.urls.isEmpty { queue.asyncAfter(deadline: .now() + 0.3, execute: finish) }
            }
            browser.start(queue: queue)
            queue.asyncAfter(deadline: .now() + timeout, execute: finish)
        }
    }
}

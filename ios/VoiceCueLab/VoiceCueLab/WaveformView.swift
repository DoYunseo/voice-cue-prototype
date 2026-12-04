import SwiftUI

/// 파형(음량) + 피치 곡선 + 응답 지연(보라) + 내부 휴지(노랑) + 재생 위치.
/// maxDur 를 같게 주면 여러 칸이 같은 시간축이 돼요.
struct WaveformView: View {
    let clip: Clip
    let maxDur: Double
    var position: Double? = nil
    var f0Range: ClosedRange<Double> = 0...24
    var onSeek: ((Double) -> Void)? = nil

    var body: some View {
        GeometryReader { geo in
            let W = geo.size.width, H = geo.size.height
            let sx = W / max(maxDur, 0.1)
            Canvas { ctx, _ in
                if let lead = clip.lead {
                    ctx.fill(Path(CGRect(x: 0, y: 0, width: lead * sx, height: H)), with: .color(.purple.opacity(0.18)))
                }
                for p in clip.pauses where p.count == 2 {
                    ctx.fill(Path(CGRect(x: p[0] * sx, y: 0, width: (p[1] - p[0]) * sx, height: H)), with: .color(.yellow.opacity(0.35)))
                }
                // 파형: env 는 dur 를 균등 분할한 음량 (0~1)
                let n = clip.env.count
                if n > 1 {
                    let step = clip.dur / Double(n)
                    var path = Path()
                    let mid = H / 2
                    path.move(to: CGPoint(x: 0, y: mid))
                    for (i, v) in clip.env.enumerated() { path.addLine(to: CGPoint(x: (Double(i) + 0.5) * step * sx, y: mid - v * H * 0.42)) }
                    for (i, v) in clip.env.enumerated().reversed() { path.addLine(to: CGPoint(x: (Double(i) + 0.5) * step * sx, y: mid + v * H * 0.42)) }
                    path.closeSubpath()
                    ctx.fill(path, with: .color(.gray.opacity(0.55)))
                }
                // 피치
                var f0 = Path()
                var pen = false
                let lo = f0Range.lowerBound, hi = f0Range.upperBound
                for (i, v) in clip.f0.enumerated() {
                    guard let v else { pen = false; continue }
                    let x = (clip.f0T0 + Double(i) * clip.f0Step) * sx
                    let y = H - 3 - (v - lo) / max(hi - lo, 1) * (H - 6)
                    if pen { f0.addLine(to: CGPoint(x: x, y: y)) } else { f0.move(to: CGPoint(x: x, y: y)) }
                    pen = true
                }
                ctx.stroke(f0, with: .color(.blue), lineWidth: 1.6)
                if let position {
                    ctx.fill(Path(CGRect(x: position * sx - 1, y: 0, width: 2, height: H)), with: .color(.red))
                }
            }
            .contentShape(Rectangle())
            .onTapGesture { loc in onSeek?(min(max(0, loc.x / sx), clip.dur)) }
        }
    }
}

enum F0 {
    static func range(_ clips: [Clip]) -> ClosedRange<Double> {
        let v = clips.flatMap { $0.f0.compactMap { $0 } }.sorted()
        guard v.count > 10 else { return 0...24 }
        return (v[v.count / 50] - 1)...(v[v.count * 49 / 50] + 1)
    }
}

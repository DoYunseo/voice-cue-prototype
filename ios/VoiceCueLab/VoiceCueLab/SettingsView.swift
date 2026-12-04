import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var library: Library
    @EnvironmentObject var player: Player
    @AppStorage("extraDelay") private var extraDelay = 0.0
    @AppStorage("requireGlasses") private var requireGlasses = false
    @AppStorage("serverAddress") private var address = "http://192.168.0.2:8765"
    @State private var ratingFiles: [URL] = []

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    HStack {
                        Label(player.glassesConnected ? "안경(블루투스) 연결됨" : "블루투스 출력 없음",
                              systemImage: player.glassesConnected ? "eyeglasses" : "iphone")
                            .foregroundStyle(player.glassesConnected ? .green : .orange)
                        Spacer()
                        RoutePicker().frame(width: 36, height: 36)
                    }
                    Text(player.routeName).font(.caption).foregroundStyle(.secondary)
                    Toggle("안경으로만 재생", isOn: $requireGlasses)
                    if let ev = player.lastRemoteEvent {
                        Text("마지막 안경 탭: \(ev)").font(.caption).foregroundStyle(.secondary)
                    }
                } header: {
                    Text("AI 글래스 출력")
                } footer: {
                    Text("Ray-Ban Meta 를 아이폰 블루투스에 연결하면 소리가 안경 스피커로 나와요. 오른쪽 버튼으로 출력 장치를 고를 수 있어요. '안경으로만 재생'을 켜면 폰 스피커로는 재생하지 않아요. 안경 터치패드 탭(재생/정지)은 듣기 탭에서는 마지막 음성 다시 듣기, 평가 탭에서는 현재 문항 재생이에요.")
                }

                Section {
                    VStack(alignment: .leading) {
                        Text("재생 전 추가 지연: \(extraDelay, specifier: "%.1f")초")
                        Slider(value: $extraDelay, in: 0...3, step: 0.1)
                    }
                } header: {
                    Text("재생")
                } footer: {
                    Text("음성 파일 안에 이미 조건별 응답 지연(lead)이 들어 있어요. 이 값은 모든 음성 앞에 똑같이 더해져요 (예: 안경 탭 후 AI가 생각하는 시간 흉내).")
                }

                Section("음성 세트") {
                    ForEach(library.packages) { p in
                        Button { library.currentID = p.id } label: {
                            HStack {
                                VStack(alignment: .leading) {
                                    Text(p.pkg.run).foregroundStyle(.primary)
                                    Text("\(p.source.rawValue) · \(p.pkg.clips.count)개 · \(p.pkg.providers.joined(separator: ", "))")
                                        .font(.caption).foregroundStyle(.secondary)
                                }
                                Spacer()
                                if library.current?.id == p.id { Image(systemName: "checkmark") }
                            }
                        }
                        .swipeActions { if p.source == .downloaded { Button("삭제", role: .destructive) { library.delete(p) } } }
                    }
                    if library.packages.isEmpty { Text("없음").foregroundStyle(.secondary) }
                }

                Section {
                    TextField("http://맥IP:8765", text: $address)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button(library.isDownloading ? "받는 중…" : "Mac에서 받기") { Task { await library.download(from: address) } }
                        .disabled(library.isDownloading)
                    if let s = library.downloadStatus { Text(s).font(.caption).foregroundStyle(.secondary) }
                } header: {
                    Text("Mac에서 받기")
                } footer: {
                    Text("맥에서 `python -m tts_lab serve <run>` 을 실행하면 주소가 나와요. 폰과 맥이 같은 Wi-Fi 여야 하고, 처음엔 로컬 네트워크 접근 허용을 눌러 주세요.")
                }

                Section("평가 결과 파일") {
                    ForEach(ratingFiles, id: \.self) { f in
                        ShareLink(item: f) { Label(f.lastPathComponent, systemImage: "doc.text") }
                    }
                    if ratingFiles.isEmpty { Text("아직 없어요").foregroundStyle(.secondary) }
                }
            }
            .navigationTitle("설정")
            .onAppear {
                player.updateRoute()
                ratingFiles = ((try? FileManager.default.contentsOfDirectory(at: BlindView.ratingsDir, includingPropertiesForKeys: nil)) ?? [])
                    .filter { $0.pathExtension == "csv" }.sorted { $0.lastPathComponent > $1.lastPathComponent }
            }
        }
    }
}

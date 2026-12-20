import AVFoundation
import SwiftUI
import UIKit

@main
struct WebForgeApp: App {
    private let config = AppConfig.load()

    init() {
        if config.backgroundAudio {
            // .playback keeps web audio going when the phone is locked or
            // the app is backgrounded (paired with the audio background mode
            // that prepare.py adds to Info.plist only when this is enabled).
            let session = AVAudioSession.sharedInstance()
            try? session.setCategory(.playback, mode: .default)
            try? session.setActive(true)
        }
        if config.keepAwake {
            UIApplication.shared.isIdleTimerDisabled = true
        }
    }

    var body: some Scene {
        WindowGroup {
            ContentView(config: config)
        }
    }
}

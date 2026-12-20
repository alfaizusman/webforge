import LocalAuthentication
import SwiftUI

struct ContentView: View {
    let config: AppConfig
    @StateObject private var model: BrowserModel
    @Environment(\.scenePhase) private var scenePhase

    @State private var controlsExpanded = true
    @State private var fadeTask: DispatchWorkItem?
    @State private var isLocked: Bool
    @State private var isAuthenticating = false

    init(config: AppConfig) {
        self.config = config
        _model = StateObject(wrappedValue: BrowserModel(config: config))
        _isLocked = State(initialValue: config.appLock)
    }

    var body: some View {
        ZStack {
            // Theme color fills the notch/home-indicator areas; the web
            // page itself stays inside the safe area so site headers and
            // search bars never hide under the notch. Only the immersive
            // hide-status-bar option goes truly edge-to-edge.
            config.themeSwiftUIColor
                .ignoresSafeArea()
            WebView(config: config, model: model)
                .ignoresSafeArea(edges: (config.hideStatusBar || !config.respectSafeArea) ? .all : [])

            if model.isLoading && !model.hasLoadedOnce {
                splash
            }

            if let error = model.errorMessage {
                errorOverlay(message: error)
            }

            if config.floatingControls && !isLocked {
                floatingControls
            }

            if isLocked {
                lockOverlay
            }
        }
        .statusBar(hidden: config.hideStatusBar)
        .sheet(item: $model.shareFile) { file in
            ActivityView(items: [file.url])
        }
        .onAppear {
            scheduleControlsFade()
            if isLocked {
                authenticate()
            }
        }
        .onChange(of: scenePhase) { phase in
            guard config.appLock else { return }
            if phase == .background {
                isLocked = true
            } else if phase == .active && isLocked && !isAuthenticating {
                authenticate()
            }
        }
    }

    // MARK: - Splash / error / lock overlays

    private var splash: some View {
        ZStack {
            config.themeSwiftUIColor.ignoresSafeArea()
            VStack(spacing: 16) {
                Text(config.appName)
                    .font(.title2.weight(.semibold))
                    .foregroundColor(config.onThemeColor)
                ProgressView()
                    .progressViewStyle(CircularProgressViewStyle(tint: config.onThemeColor))
            }
        }
    }

    private func errorOverlay(message: String) -> some View {
        ZStack {
            config.themeSwiftUIColor.opacity(0.97).ignoresSafeArea()
            VStack(spacing: 14) {
                Image(systemName: "wifi.exclamationmark")
                    .font(.system(size: 40))
                Text("Couldn't load \(config.appName)")
                    .font(.headline)
                Text(message)
                    .font(.subheadline)
                    .multilineTextAlignment(.center)
                    .opacity(0.8)
                Button("Retry") {
                    model.reload()
                }
                .buttonStyle(.borderedProminent)
            }
            .foregroundColor(config.onThemeColor)
            .padding(32)
        }
    }

    private var lockOverlay: some View {
        ZStack {
            config.themeSwiftUIColor.ignoresSafeArea()
            VStack(spacing: 16) {
                Image(systemName: "lock.fill")
                    .font(.system(size: 40))
                Text(config.appName)
                    .font(.headline)
                Button("Unlock") {
                    authenticate()
                }
                .buttonStyle(.borderedProminent)
            }
            .foregroundColor(config.onThemeColor)
            .padding(32)
        }
    }

    private func authenticate() {
        guard !isAuthenticating else { return }
        isAuthenticating = true
        let context = LAContext()
        var authError: NSError?
        // .deviceOwnerAuthentication = Face ID / Touch ID with passcode
        // fallback, so the user can never be locked out of their own app.
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &authError) else {
            isAuthenticating = false
            isLocked = false
            return
        }
        context.evaluatePolicy(
            .deviceOwnerAuthentication,
            localizedReason: "Unlock \(config.appName)"
        ) { success, _ in
            DispatchQueue.main.async {
                isAuthenticating = false
                if success {
                    isLocked = false
                }
            }
        }
    }

    // MARK: - Floating controls

    private var floatingControls: some View {
        VStack {
            Spacer()
            if controlsExpanded {
                expandedControls
            } else {
                // Collapsed: one small, clearly visible button. Tapping it
                // brings the full bar back — faded controls must never
                // become unusable or invisible.
                Button {
                    wakeControls()
                } label: {
                    Image(systemName: "ellipsis")
                        .font(.system(size: 18, weight: .bold))
                        .frame(width: 48, height: 48)
                        .contentShape(Circle())
                }
                .foregroundColor(.primary)
                .background(
                    Circle()
                        .fill(Color(UIColor.systemBackground).opacity(0.85))
                        .shadow(color: .black.opacity(0.2), radius: 8, y: 2)
                )
                .opacity(0.75)
                .padding(.bottom, 12)
                .transition(.scale.combined(with: .opacity))
            }
        }
    }

    private var expandedControls: some View {
            HStack(spacing: 4) {
                controlButton("chevron.left", enabled: model.canGoBack) {
                    model.goBack()
                }
                controlButton("chevron.right", enabled: model.canGoForward) {
                    model.goForward()
                }
                controlButton("arrow.clockwise", enabled: true) {
                    model.reload()
                }
                if config.pictureInPicture {
                    controlButton("pip.enter", enabled: true) {
                        model.enterPictureInPicture()
                    }
                }
                Menu {
                    Button {
                        model.openInSafari()
                    } label: {
                        Label("Open in Safari", systemImage: "safari")
                    }
                    Button(role: .destructive) {
                        model.clearWebsiteData()
                    } label: {
                        Label("Clear website data", systemImage: "trash")
                    }
                } label: {
                    Image(systemName: "ellipsis.circle")
                        .font(.system(size: 20, weight: .medium))
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .simultaneousGesture(TapGesture().onEnded { wakeControls() })
            }
            .foregroundColor(.primary)
            .padding(.horizontal, 8)
            .background(
                Capsule()
                    .fill(Color(UIColor.systemBackground).opacity(0.85))
                    .shadow(color: .black.opacity(0.2), radius: 8, y: 2)
            )
            .padding(.bottom, 12)
            .transition(.scale.combined(with: .opacity))
    }

    private func controlButton(
        _ systemName: String,
        enabled: Bool,
        action: @escaping () -> Void
    ) -> some View {
        Button {
            wakeControls()
            action()
        } label: {
            Image(systemName: systemName)
                .font(.system(size: 18, weight: .semibold))
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
        }
        .disabled(!enabled)
        .opacity(enabled ? 1 : 0.3)
    }

    private func wakeControls() {
        withAnimation(.easeInOut(duration: 0.25)) {
            controlsExpanded = true
        }
        scheduleControlsFade()
    }

    private func scheduleControlsFade() {
        fadeTask?.cancel()
        let task = DispatchWorkItem {
            withAnimation(.easeInOut(duration: 0.35)) {
                // Collapse to the small button, never fade to invisible.
                controlsExpanded = false
            }
        }
        fadeTask = task
        DispatchQueue.main.asyncAfter(deadline: .now() + 4, execute: task)
    }
}

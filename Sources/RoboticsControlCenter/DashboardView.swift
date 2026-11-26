import SwiftUI
import WebKit
import DarkstarCore

/// Renders the same Fleet Overview assets as the native Linux dashboard.
struct DashboardView: NSViewRepresentable {
    @EnvironmentObject private var runtime: RuntimeController

    func makeCoordinator() -> Coordinator { Coordinator(runtime: runtime) }

    func makeNSView(context: Context) -> WKWebView {
        let configuration = WKWebViewConfiguration()
        configuration.userContentController.add(context.coordinator, name: "darkstarAction")
        let view = WKWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = context.coordinator
        guard let page = Bundle.module.url(forResource: "index", withExtension: "html", subdirectory: "Overview"),
              let folder = Bundle.module.resourceURL else {
            view.loadHTMLString("<p>Fleet Overview assets are missing.</p>", baseURL: nil)
            return view
        }
        view.loadFileURL(page, allowingReadAccessTo: folder)
        return view
    }

    func updateNSView(_ view: WKWebView, context: Context) {
        context.coordinator.update(view)
    }

    static func dismantleNSView(_ view: WKWebView, coordinator: Coordinator) {
        view.configuration.userContentController.removeScriptMessageHandler(forName: "darkstarAction")
        view.navigationDelegate = nil
    }

    @MainActor final class Coordinator: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        let runtime: RuntimeController
        private var loaded = false
        private var lastData: Data?

        init(runtime: RuntimeController) { self.runtime = runtime }

        func webView(_ view: WKWebView, didFinish navigation: WKNavigation!) {
            loaded = true
            lastData = nil
            update(view)
        }

        func webView(_ view: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            decisionHandler(action.request.url?.isFileURL == true ? .allow : .cancel)
        }

        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            guard message.frameInfo.isMainFrame,
                  message.frameInfo.request.url?.isFileURL == true,
                  let action = message.body as? String else { return }
            switch action {
            case "start": runtime.startVM()
            case "stop": runtime.stopVM()
            case "restart": runtime.forceRestartVM()
            case "console": runtime.openConsole()
            case "ssh": runtime.openSSHTerminal()
            case "dismiss": runtime.clearActionError()
            case "refresh": runtime.refresh(forceStackProbe: true)
            default:
                let prefix = "quit:"
                guard action.hasPrefix(prefix) else { return }
                let name = String(action.dropFirst(prefix.count))
                if canQuit(name) { runtime.quitApp(named: name) }
            }
        }

        func update(_ view: WKWebView) {
            guard loaded,
                  let data = try? JSONSerialization.data(withJSONObject: snapshot(), options: [.sortedKeys]),
                  data != lastData,
                  let json = String(data: data, encoding: .utf8) else { return }
            lastData = data
            view.evaluateJavaScript("window.updateDarkstarOverview(\(json))", completionHandler: nil)
        }

        private func canQuit(_ name: String) -> Bool {
            runtime.quittableAppNames.contains(name) && name != "Darkstar Robotics" && name != "RoboticsControlCenter"
        }

        private func snapshot() -> [String: Any] {
            func chip(_ label: String, _ state: String) -> [String: String] {
                ["label": label, "state": state]
            }

            let live = chip("LIVE", "live")
            let unknown = chip("UNKNOWN", "unknown")
            let runtimeBadge = runtime.isRuntimeLive ? live : chip(runtime.vmStatusLabel.uppercased(), "unknown")
            let running = runtime.vmState == "Running"
            let restarting = runtime.isForceRestarting
            let needsRestart = restarting || runtime.runtimeHealth.isUnresponsive
            var actions: [[String: Any]] = [
                ["id": needsRestart ? "restart" : (running ? "stop" : "start"),
                 "label": restarting ? "Restarting…" : (needsRestart ? "Force restart" : (running ? "Stop" : "Start")),
                 "disabled": restarting],
                ["id": "console", "label": "Console"],
                ["id": "ssh", "label": "SSH"],
            ]
            if runtime.lastActionError != nil { actions.append(["id": "dismiss", "label": "Dismiss error"]) }
            let detail = [runtime.runtimeHealth.userMessage, runtime.runtimeHealth.recoverySuggestion,
                          runtime.lastActionError?.userMessage, runtime.lastActionError?.recoverySuggestion]
                .compactMap { $0 }.joined(separator: " ")
            var resources: [String: Any] = [
                "title": "Workstation Resources", "status": unknown,
                "rows": [[String]](), "detail": "Measuring this Mac’s memory…",
            ]

            if let memory = runtime.memory {
                func format(_ bytes: Int64) -> String { ByteCountFormatter.string(fromByteCount: bytes, countStyle: .memory) }
                var rows = [["Memory used", "\(format(memory.usedBytes)) of \(format(memory.totalBytes))"],
                            ["Available", format(memory.availableBytes)], ["Pressure", memory.pressure.label]]
                if let reservation = runtime.vmReservationBytes {
                    rows.append(["VM memory", "\(format(reservation)) · \(running ? "Running" : "Stopped")"])
                }
                rows += runtime.topProcesses.map { [$0.name, format($0.bytes)] }
                let headroom = ResourceRules.runtimeHeadroom(
                    pressure: memory.pressure, availableBytes: memory.availableBytes,
                    reservationBytes: runtime.vmReservationBytes, vmRunning: running
                )
                let headroomText: String
                switch headroom {
                case .fits: headroomText = "Runtime memory headroom: fits"
                case .tight: headroomText = "Runtime memory headroom: tight"
                case .wontFit: headroomText = "Runtime memory headroom: insufficient"
                case .unknown: headroomText = "Runtime memory headroom: unknown"
                }
                resources["status"] = live
                resources["rows"] = rows
                resources["actions"] = runtime.topProcesses.filter { canQuit($0.name) }.map {
                    ["id": "quit:" + $0.name, "label": "Quit " + $0.name]
                }
                resources["detail"] = headroomText
                resources["memoryUsedFraction"] = memory.usedFraction
            }

            let cards: [[String: Any]] = [
                ["title": "Linux Runtime", "status": runtimeBadge, "actions": actions, "detail": detail,
                 "rows": [["Virtual machine", runtime.vmName], ["State", runtime.vmStatusLabel]]],
                ["title": "Active Pairing", "status": chip("VALIDATED", "recorded"),
                 "rows": [["Ubuntu", "24.04 LTS"], ["ROS 2", "Jazzy"], ["Simulator", "Gazebo Harmonic 8.15"]]],
                ["title": "PX4 SITL", "status": chip("VERIFIED 2026-10-23", "recorded"),
                 "rows": [["Autopilot", "PX4-Autopilot"], ["Bridge", "Micro XRCE-DDS · UDP 8888"],
                          ["Messages", "px4_msgs @ 392e831"]]],
                ["title": "Runtime Connection", "status": runtime.tailscaleState.contains("Connected") ? live : unknown,
                 "rows": [["Transport", "Tailscale"], ["State", runtime.tailscaleState],
                          ["Runtime address", runtime.sshHost]]],
            ]
            return [
                "logo": "../hangar-bay-logo.png",
                "subtitle": "BUILD • EXPLORE • DEPLOY · \(runtime.hostSummary)",
                "badges": [chip("RUNTIME · " + runtimeBadge["label", default: "UNKNOWN"], runtimeBadge["state", default: "unknown"]),
                           chip("GOLDEN DEMO · PASS", "recorded")],
                "cards": cards, "resources": resources,
            ]
        }
    }
}

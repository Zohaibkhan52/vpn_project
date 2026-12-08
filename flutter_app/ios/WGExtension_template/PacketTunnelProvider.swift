//
//  PacketTunnelProvider.swift
//  WGExtension (Packet Tunnel Provider)
//
//  Adapted from wireguard_flutter_plus 1.0.9 `ios_setup_readme.md`.
//  Changes from that version:
//   - never logs the wg-quick config (it contains the private key);
//   - the App Group comes from one constant (must match Runner and
//     AppIds.iosAppGroup in lib/core/config/env.dart);
//   - imports Network for IPv4Address/IPv6Address.
//
//  The app (wireguard_flutter_plus) stores the config in
//  NETunnelProviderProtocol.providerConfiguration["wgQuickConfig"] and asks
//  for traffic stats with the "getStats" app message.
//

import Foundation
import Network
import NetworkExtension
import WireGuardKit
import os.log

/// TODO(release): real bundle id. Must equal Runner's App Group.
private let appGroupId = "group.com.example.vpnProject"

enum PacketTunnelProviderError: String, Error {
    case invalidProtocolConfiguration
    case cantParseWgQuickConfig
}

// MARK: - wg-quick parser (WireGuardKit has no parser of its own)

extension String {
    func splitToArray(separator: Character = ",", trimmingCharacters: CharacterSet? = nil) -> [String] {
        return split(separator: separator).map {
            if let charSet = trimmingCharacters {
                return $0.trimmingCharacters(in: charSet)
            } else {
                return String($0)
            }
        }
    }
}

extension TunnelConfiguration {
    enum ParserState {
        case inInterfaceSection
        case inPeerSection
        case notInASection
    }

    enum ParseError: Error {
        case invalidLine
        case noInterface
        case multipleInterfaces
        case interfaceHasNoPrivateKey
        case interfaceHasInvalidPrivateKey
        case interfaceHasInvalidListenPort(String)
        case interfaceHasInvalidAddress(String)
        case interfaceHasInvalidDNS(String)
        case interfaceHasInvalidMTU(String)
        case interfaceHasUnrecognizedKey(String)
        case peerHasNoPublicKey
        case peerHasInvalidPublicKey(String)
        case peerHasInvalidPreSharedKey
        case peerHasInvalidAllowedIP(String)
        case peerHasInvalidEndpoint(String)
        case peerHasInvalidPersistentKeepAlive(String)
        case peerHasUnrecognizedKey(String)
        case multiplePeersWithSamePublicKey
        case multipleEntriesForKey(String)
    }

    convenience init(fromWgQuickConfig wgQuickConfig: String, called name: String? = nil) throws {
        var interfaceConfiguration: InterfaceConfiguration?
        var peerConfigurations = [PeerConfiguration]()

        let lines = wgQuickConfig.split { $0.isNewline }
        var parserState = ParserState.notInASection
        var attributes = [String: String]()

        for (lineIndex, line) in lines.enumerated() {
            var trimmedLine: String
            if let commentRange = line.range(of: "#") {
                trimmedLine = String(line[..<commentRange.lowerBound])
            } else {
                trimmedLine = String(line)
            }

            trimmedLine = trimmedLine.trimmingCharacters(in: .whitespacesAndNewlines)
            let lowercasedLine = trimmedLine.lowercased()

            if !trimmedLine.isEmpty {
                if let equalsIndex = trimmedLine.firstIndex(of: "=") {
                    let keyWithCase = trimmedLine[..<equalsIndex].trimmingCharacters(in: .whitespacesAndNewlines)
                    let key = keyWithCase.lowercased()
                    let value = trimmedLine[trimmedLine.index(equalsIndex, offsetBy: 1)...].trimmingCharacters(in: .whitespacesAndNewlines)
                    let keysWithMultipleEntriesAllowed: Set<String> = ["address", "allowedips", "dns"]
                    if let presentValue = attributes[key] {
                        if keysWithMultipleEntriesAllowed.contains(key) {
                            attributes[key] = presentValue + "," + value
                        } else {
                            throw ParseError.multipleEntriesForKey(keyWithCase)
                        }
                    } else {
                        attributes[key] = value
                    }
                    let interfaceSectionKeys: Set<String> = ["privatekey", "listenport", "address", "dns", "mtu"]
                    let peerSectionKeys: Set<String> = ["publickey", "presharedkey", "allowedips", "endpoint", "persistentkeepalive"]
                    if parserState == .inInterfaceSection {
                        guard interfaceSectionKeys.contains(key) else {
                            throw ParseError.interfaceHasUnrecognizedKey(keyWithCase)
                        }
                    } else if parserState == .inPeerSection {
                        guard peerSectionKeys.contains(key) else {
                            throw ParseError.peerHasUnrecognizedKey(keyWithCase)
                        }
                    }
                } else if lowercasedLine != "[interface]" && lowercasedLine != "[peer]" {
                    throw ParseError.invalidLine
                }
            }

            let isLastLine = lineIndex == lines.count - 1
            if isLastLine || lowercasedLine == "[interface]" || lowercasedLine == "[peer]" {
                if parserState == .inInterfaceSection {
                    let interface = try TunnelConfiguration.collate(interfaceAttributes: attributes)
                    guard interfaceConfiguration == nil else { throw ParseError.multipleInterfaces }
                    interfaceConfiguration = interface
                } else if parserState == .inPeerSection {
                    let peer = try TunnelConfiguration.collate(peerAttributes: attributes)
                    peerConfigurations.append(peer)
                }
            }

            if lowercasedLine == "[interface]" {
                parserState = .inInterfaceSection
                attributes.removeAll()
            } else if lowercasedLine == "[peer]" {
                parserState = .inPeerSection
                attributes.removeAll()
            }
        }

        let peerPublicKeysArray = peerConfigurations.map { $0.publicKey }
        let peerPublicKeysSet = Set<PublicKey>(peerPublicKeysArray)
        if peerPublicKeysArray.count != peerPublicKeysSet.count {
            throw ParseError.multiplePeersWithSamePublicKey
        }

        if let interfaceConfiguration = interfaceConfiguration {
            self.init(name: name, interface: interfaceConfiguration, peers: peerConfigurations)
        } else {
            throw ParseError.noInterface
        }
    }

    private static func collate(interfaceAttributes attributes: [String: String]) throws -> InterfaceConfiguration {
        guard let privateKeyString = attributes["privatekey"] else {
            throw ParseError.interfaceHasNoPrivateKey
        }
        guard let privateKey = PrivateKey(base64Key: privateKeyString) else {
            throw ParseError.interfaceHasInvalidPrivateKey // never include the key itself
        }
        var interface = InterfaceConfiguration(privateKey: privateKey)
        if let listenPortString = attributes["listenport"] {
            guard let listenPort = UInt16(listenPortString) else {
                throw ParseError.interfaceHasInvalidListenPort(listenPortString)
            }
            interface.listenPort = listenPort
        }
        if let addressesString = attributes["address"] {
            var addresses = [IPAddressRange]()
            for addressString in addressesString.splitToArray(trimmingCharacters: .whitespacesAndNewlines) {
                guard let address = IPAddressRange(from: addressString) else {
                    throw ParseError.interfaceHasInvalidAddress(addressString)
                }
                addresses.append(address)
            }
            interface.addresses = addresses
        }
        if let dnsString = attributes["dns"] {
            var dnsServers = [DNSServer]()
            var dnsSearch = [String]()
            for dnsServerString in dnsString.splitToArray(trimmingCharacters: .whitespacesAndNewlines) {
                if let dnsServer = DNSServer(from: dnsServerString) {
                    dnsServers.append(dnsServer)
                } else {
                    dnsSearch.append(dnsServerString)
                }
            }
            interface.dns = dnsServers
            interface.dnsSearch = dnsSearch
        }
        if let mtuString = attributes["mtu"] {
            guard let mtu = UInt16(mtuString) else {
                throw ParseError.interfaceHasInvalidMTU(mtuString)
            }
            interface.mtu = mtu
        }
        return interface
    }

    private static func collate(peerAttributes attributes: [String: String]) throws -> PeerConfiguration {
        guard let publicKeyString = attributes["publickey"] else {
            throw ParseError.peerHasNoPublicKey
        }
        guard let publicKey = PublicKey(base64Key: publicKeyString) else {
            throw ParseError.peerHasInvalidPublicKey(publicKeyString)
        }
        var peer = PeerConfiguration(publicKey: publicKey)
        if let preSharedKeyString = attributes["presharedkey"] {
            guard let preSharedKey = PreSharedKey(base64Key: preSharedKeyString) else {
                throw ParseError.peerHasInvalidPreSharedKey
            }
            peer.preSharedKey = preSharedKey
        }
        if let allowedIPsString = attributes["allowedips"] {
            var allowedIPs = [IPAddressRange]()
            for allowedIPString in allowedIPsString.splitToArray(trimmingCharacters: .whitespacesAndNewlines) {
                guard let allowedIP = IPAddressRange(from: allowedIPString) else {
                    throw ParseError.peerHasInvalidAllowedIP(allowedIPString)
                }
                allowedIPs.append(allowedIP)
            }
            peer.allowedIPs = allowedIPs
        }
        if let endpointString = attributes["endpoint"] {
            guard let endpoint = Endpoint(from: endpointString) else {
                throw ParseError.peerHasInvalidEndpoint(endpointString)
            }
            peer.endpoint = endpoint
        }
        if let persistentKeepAliveString = attributes["persistentkeepalive"] {
            guard let persistentKeepAlive = UInt16(persistentKeepAliveString) else {
                throw ParseError.peerHasInvalidPersistentKeepAlive(persistentKeepAliveString)
            }
            peer.persistentKeepAlive = persistentKeepAlive
        }
        return peer
    }
}

// MARK: - Provider

public class PacketTunnelProvider: NEPacketTunnelProvider {
    private lazy var adapter: WireGuardAdapter = {
        return WireGuardAdapter(with: self) { [weak self] _, message in
            self?.log(message)
        }
    }()

    private var totalDownloadBytes: Int64 = 0
    private var totalUploadBytes: Int64 = 0
    private var lastDownloadBytes: Int64 = 0
    private var lastUploadBytes: Int64 = 0
    private var trafficStatsTimer: Timer?

    private static let logger = OSLog(
        subsystem: Bundle.main.bundleIdentifier ?? "WGExtension",
        category: "PacketTunnel"
    )

    func log(_ message: String) {
        os_log("%{public}@", log: PacketTunnelProvider.logger, type: .default, "WireGuard: \(message)")
    }

    public override func startTunnel(options: [String: NSObject]?, completionHandler: @escaping (Error?) -> Void) {
        log("Starting tunnel")

        guard let protocolConfiguration = self.protocolConfiguration as? NETunnelProviderProtocol,
              let providerConfiguration = protocolConfiguration.providerConfiguration,
              let wgQuickConfig = providerConfiguration["wgQuickConfig"] as? String else {
            log("Invalid provider configuration")
            completionHandler(PacketTunnelProviderError.invalidProtocolConfiguration)
            return
        }

        let tunnelConfiguration: TunnelConfiguration
        do {
            tunnelConfiguration = try TunnelConfiguration(fromWgQuickConfig: wgQuickConfig)
        } catch {
            // Log the error kind only: the config holds the private key.
            log("wg-quick config parsing failed: \(error)")
            completionHandler(PacketTunnelProviderError.cantParseWgQuickConfig)
            return
        }

        // Strip IPv6 allowed IPs if the interface has no IPv6 address.
        var activeConfig = tunnelConfiguration
        let hasIPv6 = tunnelConfiguration.interface.addresses.contains { $0.address is IPv6Address }
        if !hasIPv6 {
            var updatedPeers = [PeerConfiguration]()
            for peer in tunnelConfiguration.peers {
                var updatedPeer = peer
                updatedPeer.allowedIPs = peer.allowedIPs.filter { $0.address is IPv4Address }
                updatedPeers.append(updatedPeer)
            }
            activeConfig = TunnelConfiguration(
                name: tunnelConfiguration.name,
                interface: tunnelConfiguration.interface,
                peers: updatedPeers
            )
        }

        adapter.start(tunnelConfiguration: activeConfig) { [weak self] adapterError in
            guard let self = self else { return }
            if let adapterError = adapterError {
                self.log("WireGuard adapter error: \(adapterError.localizedDescription)")
            } else {
                self.log("Tunnel interface is \(self.adapter.interfaceName ?? "unknown")")
                self.startTrafficMonitoring()
            }
            completionHandler(adapterError)
        }
    }

    public override func stopTunnel(with reason: NEProviderStopReason, completionHandler: @escaping () -> Void) {
        log("Stopping tunnel, reason \(reason.rawValue)")
        stopTrafficMonitoring()
        adapter.stop { [weak self] error in
            if let error = error {
                self?.log("Failed to stop WireGuard adapter: \(error.localizedDescription)")
            }
            completionHandler()
        }
    }

    func startTrafficMonitoring() {
        stopTrafficMonitoring()
        trafficStatsTimer = Timer.scheduledTimer(withTimeInterval: 3.0, repeats: true) { [weak self] _ in
            guard let self = self else { return }
            DispatchQueue.global(qos: .background).async {
                self.adapter.getRuntimeConfiguration { config in
                    guard let configString = config else { return }
                    // UAPI format: "rx_bytes=…" / "tx_bytes=…" lines per peer.
                    var rx: Int64 = 0
                    var tx: Int64 = 0
                    for line in configString.split(separator: "\n") {
                        if line.hasPrefix("rx_bytes="), let v = Int64(line.dropFirst(9)) { rx += v }
                        if line.hasPrefix("tx_bytes="), let v = Int64(line.dropFirst(9)) { tx += v }
                    }
                    let downloadSpeed = rx - self.lastDownloadBytes
                    let uploadSpeed = tx - self.lastUploadBytes
                    self.lastDownloadBytes = rx
                    self.lastUploadBytes = tx
                    self.totalDownloadBytes = rx
                    self.totalUploadBytes = tx
                    if let shared = UserDefaults(suiteName: appGroupId) {
                        shared.set(downloadSpeed, forKey: "downloadSpeed")
                        shared.set(uploadSpeed, forKey: "uploadSpeed")
                        shared.set(rx, forKey: "totalDownloadBytes")
                        shared.set(tx, forKey: "totalUploadBytes")
                    }
                }
            }
        }
    }

    func stopTrafficMonitoring() {
        trafficStatsTimer?.invalidate()
        trafficStatsTimer = nil
    }

    public override func handleAppMessage(_ messageData: Data, completionHandler: ((Data?) -> Void)? = nil) {
        guard let message = String(data: messageData, encoding: .utf8), message == "getStats" else {
            completionHandler?(nil)
            return
        }
        if let stats = interfaceTrafficStats() {
            let dict: [String: UInt64] = ["rx": stats.rx, "tx": stats.tx]
            completionHandler?(try? JSONSerialization.data(withJSONObject: dict, options: []))
        } else if totalDownloadBytes > 0 || totalUploadBytes > 0 {
            let dict: [String: UInt64] = [
                "rx": UInt64(max(0, totalDownloadBytes)),
                "tx": UInt64(max(0, totalUploadBytes)),
            ]
            completionHandler?(try? JSONSerialization.data(withJSONObject: dict, options: []))
        } else {
            completionHandler?(nil)
        }
    }

    /// Byte counters of the utun interfaces.
    func interfaceTrafficStats() -> (rx: UInt64, tx: UInt64)? {
        var ifaddr: UnsafeMutablePointer<ifaddrs>?
        guard getifaddrs(&ifaddr) == 0 else { return nil }
        defer { freeifaddrs(ifaddr) }

        var ptr = ifaddr
        var rxBytes: UInt64 = 0
        var txBytes: UInt64 = 0
        while let interface = ptr?.pointee {
            let name = String(cString: interface.ifa_name)
            if name.hasPrefix("utun"), let data = interface.ifa_data?.assumingMemoryBound(to: if_data.self).pointee {
                rxBytes += UInt64(data.ifi_ibytes)
                txBytes += UInt64(data.ifi_obytes)
            }
            ptr = interface.ifa_next
        }
        return (rxBytes, txBytes)
    }

    public override func sleep(completionHandler: @escaping () -> Void) {
        stopTrafficMonitoring()
        completionHandler()
    }

    public override func wake() {
        startTrafficMonitoring()
    }
}

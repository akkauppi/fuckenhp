#!/usr/bin/env python3
"""Configure compatible HP LEDM printers on WPA2 Wi-Fi using their local API."""
import argparse
import getpass
import ipaddress
import platform
import re
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET

HOST = "192.168.223.1"
PROFILE = "/IoMgmt/Adapters/Wifi0/Profiles/1"
IO = "http://www.hp.com/schemas/imaging/con/ledm/iomgmt/2008/11/30"
WIFI = "http://www.hp.com/schemas/imaging/con/wifi/2009/06/26"


def command(*args, timeout=30, required=True):
    result = subprocess.run(args, capture_output=True, text=True,
                            errors="replace", timeout=timeout)
    if required and result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr.strip()}")
    return result.stdout


def xml_body(ssid, password):
    ET.register_namespace("io", IO)
    ET.register_namespace("wifi", WIFI)
    root = ET.Element(f"{{{IO}}}Profile")
    adapter = ET.SubElement(root, f"{{{IO}}}AdapterProfile")
    wireless = ET.SubElement(adapter, f"{{{IO}}}WifiProfile")
    fields = {
        "SSID": ssid.encode().hex(),
        "CommunicationMode": "infrastructure",
        "EncryptionType": "WPA_PSK",
        "AuthenticationMode": "WPA_PSK",
    }
    for name, value in fields.items():
        ET.SubElement(wireless, f"{{{WIFI}}}{name}").text = value
    key = ET.SubElement(wireless, f"{{{IO}}}KeyInfo")
    phrase = ET.SubElement(key, f"{{{IO}}}WpaPassPhraseInfo")
    for name, value in {
        "RsnEncryption": "AESOrTKIP",
        "RsnAuthorization": "autoWPA",
        "PassPhrase": password.encode().hex(),
    }.items():
        ET.SubElement(phrase, f"{{{WIFI}}}{name}").text = value
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def opener(pin=None):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_ciphers("DEFAULT:@SECLEVEL=0")
    context.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    handlers = [LocalOnlyRedirect(), urllib.request.ProxyHandler({}),
                urllib.request.HTTPSHandler(context=context)]
    if pin:
        manager = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        manager.add_password(None, f"https://{HOST}/", "admin", pin)
        handlers += [urllib.request.HTTPDigestAuthHandler(manager),
                     urllib.request.HTTPBasicAuthHandler(manager)]
    return urllib.request.build_opener(*handlers)


class LocalOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "Unexpected redirect", headers, fp)


def query(client, path, body=None):
    if not path.startswith("/") or path.startswith("//"):
        raise RuntimeError("Invalid local printer resource path")
    request = urllib.request.Request(f"https://{HOST}{path}", data=body,
                                     method="PUT" if body else "GET",
                                     headers={"Content-Type": "text/xml"})
    with client.open(request, timeout=15) as response:
        return response.status, response.read()


def tag(element):
    return element.tag.rsplit("}", 1)[-1]


def profile_path(client):
    _, discovery = query(client, "/DevMgmt/DiscoveryTree.xml")
    root = ET.fromstring(discovery)
    for feature in root.iter():
        fields = {tag(child): child.text for child in feature}
        if "hpLedmIoMgmt" not in (fields.get("ResourceType") or ""):
            continue
        uri = fields.get("ResourceURI") or fields.get("ManifestURI")
        if not uri:
            continue
        try:
            _, manifest = query(client, uri)
        except urllib.error.HTTPError as error:
            if error.code not in (403, 404, 405):
                raise
            break
        tree = ET.fromstring(manifest)

        def walk(node, prefix="", wifi=False):
            link = next((child for child in node if tag(child) == "ResourceLink"), None)
            if link is not None:
                relative = next((child.text for child in link if tag(child) == "ResourceURI"), "")
                prefix += relative or ""
            resource = next((child.text for child in node.iter()
                             if tag(child) == "IoMgmtResourceType"), "")
            wifi = wifi or resource == "WifiAdapter" or "/Wifi0" in prefix
            if wifi and resource == "Profile" and re.search(r"/Profiles/\d+$", prefix):
                return prefix
            for child in node:
                if tag(child) in ("ResourceMap", "ResourceNode"):
                    found = walk(child, prefix, wifi)
                    if found:
                        return found
            return None

        for node in tree.iter():
            if tag(node) == "ResourceMap":
                found = walk(node)
                if found:
                    return found
                break
    return PROFILE


def configure(network, target, password, pin, progress=print):
    if not target or not 8 <= len(password.encode()) <= 63:
        raise RuntimeError("Enter a Wi-Fi name and WPA2 passphrase (8–63 bytes)")
    try:
        progress("Connecting to printer setup network")
        network.connect()
        progress("Checking printer capabilities")
        client = opener(pin)
        path = profile_path(client)
        _, profile = query(client, path)
        root = ET.fromstring(profile)
        if not any(tag(element) == "WifiProfile" for element in root.iter()):
            raise RuntimeError("Printer does not expose a compatible Wi-Fi profile")
        progress("Sending Wi-Fi configuration")
        status, _ = query(client, path, xml_body(target, password))
        progress(f"Printer accepted configuration (HTTP {status})")
    finally:
        progress("Restoring original Wi-Fi")
        network.restore()


def reachable():
    try:
        _, data = query(opener(), "/DevMgmt/DiscoveryTree.xml")
        ET.fromstring(data)
        return True
    except (OSError, ET.ParseError):
        return False


class Linux:
    def __init__(self, args):
        rows = command("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device").splitlines()
        devices = [line.split(":")[0] for line in rows if ":wifi:connected" in line]
        self.interface = args.interface or (devices[0] if len(devices) == 1 else None)
        if not self.interface:
            raise RuntimeError("Specify --interface for the connected Wi-Fi adapter")
        self.original = command("nmcli", "-g", "GENERAL.CON-UUID", "device", "show",
                                self.interface).strip()
        if not self.original or self.original == "--":
            raise RuntimeError("Connect to your home Wi-Fi first")
        self.target = command("nmcli", "-g", "802-11-wireless.ssid", "connection",
                              "show", self.original).strip()
        scan = command("nmcli", "-t", "--escape", "no", "-f", "SSID,BSSID",
                       "device", "wifi", "list", "ifname", self.interface)
        matches = [(line[:-18], line[-17:]) for line in scan.splitlines()
                   if len(line) > 18 and re.search(r"HP[= -]Setup", line, re.I)]
        if args.setup_ssid:
            matches = [item for item in matches if item[0] == args.setup_ssid]
        if len(matches) != 1:
            raise RuntimeError("Expected one HP setup network. Use --setup-ssid. Found: "
                               + ", ".join(item[0] for item in matches))
        self.setup, self.bssid = matches[0]
        self.temp = str(uuid.uuid4())

    def connect(self):
        command("nmcli", "connection", "add", "type", "wifi", "ifname", self.interface,
                "con-name", "HP temporary " + self.temp[:8], "connection.uuid", self.temp,
                "ssid", self.setup, "802-11-wireless.bssid", self.bssid,
                "connection.autoconnect", "no", "ipv4.method", "auto",
                "ipv4.dhcp-timeout", "15", "ipv4.never-default", "yes",
                "ipv6.method", "disabled")
        command("nmcli", "--wait", "25", "connection", "up", "uuid", self.temp,
                required=False)
        if not reachable():
            command("nmcli", "connection", "modify", "uuid", self.temp,
                    "ipv4.method", "manual", "ipv4.addresses", "192.168.223.10/24")
            command("nmcli", "--wait", "25", "connection", "up", "uuid", self.temp)

    def restore(self):
        try:
            command("nmcli", "--wait", "25", "connection", "up", "uuid", self.original)
        finally:
            command("nmcli", "connection", "delete", "uuid", self.temp, required=False)


class Windows:
    def __init__(self, args):
        import tempfile
        from pathlib import Path
        self.interface = args.interface
        if not self.interface or not args.target_ssid or not args.setup_ssid or not args.original_profile:
            raise RuntimeError("Windows requires --interface, --target-ssid, --setup-ssid and --original-profile")
        self.target = args.target_ssid
        self.setup = args.setup_ssid
        self.original = args.original_profile
        self.temp = "HP temporary " + uuid.uuid4().hex[:8]
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "setup.xml"

    def connect(self):
        from xml.sax.saxutils import escape
        # The temporary WLAN profile contains only the open setup network.
        self.path.write_text(f'''<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
<name>{escape(self.temp)}</name><SSIDConfig><SSID><hex>{self.setup.encode().hex().upper()}</hex>
<name>{escape(self.setup)}</name></SSID></SSIDConfig>
<connectionType>ESS</connectionType><connectionMode>manual</connectionMode>
<MSM><security><authEncryption><authentication>open</authentication>
<encryption>none</encryption><useOneX>false</useOneX></authEncryption></security></MSM>
</WLANProfile>''', encoding="utf-8")
        command("netsh", "wlan", "add", "profile", f"filename={self.path}",
                f"interface={self.interface}", "user=current")
        command("netsh", "wlan", "connect", f"name={self.temp}",
                f"ssid={self.setup}", f"interface={self.interface}")
        for _ in range(8):
            time.sleep(3)
            if reachable():
                return
        raise RuntimeError("Windows did not reach the setup API; check WLAN association and DHCP")

    def restore(self):
        try:
            command("netsh", "wlan", "connect", f"name={self.original}",
                    f"interface={self.interface}")
        finally:
            command("netsh", "wlan", "delete", "profile", f"name={self.temp}",
                    f"interface={self.interface}", required=False)
            self.directory.cleanup()


def verify(address):
    # IPP Get-Printer-Attributes, using only the standard library.
    import struct
    import http.client
    def attr(tag, name, value):
        name, value = name.encode(), value.encode()
        return bytes([tag]) + struct.pack(">H", len(name)) + name + struct.pack(">H", len(value)) + value
    packet = b"\x01\x01\x00\x0b\x00\x00\x00\x01\x01"
    packet += attr(0x47, "attributes-charset", "utf-8")
    packet += attr(0x48, "attributes-natural-language", "en")
    packet += attr(0x45, "printer-uri", f"ipp://{address}/ipp/print") + b"\x03"
    connection = http.client.HTTPConnection(address, 631, timeout=2)
    try:
        connection.request("POST", "/ipp/print", packet, {"Content-Type": "application/ipp"})
        response = connection.getresponse()
        data = response.read()
        return response.status == 200 and len(data) >= 8 and data[2:4] == b"\x00\x00" and (b"HP " in data or b"Hewlett-Packard" in data)
    except OSError:
        return False
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interface")
    parser.add_argument("--setup-ssid")
    parser.add_argument("--target-ssid", help="Exact home SSID (case sensitive)")
    parser.add_argument("--original-profile", help="Windows saved WLAN profile name")
    parser.add_argument("--printer-ip", help="Verify an already known printer IP and exit")
    args = parser.parse_args()
    if args.printer_ip:
        address = str(ipaddress.IPv4Address(args.printer_ip))
        if verify(address):
            print(f"Verified HP IPP service: ipp://{address}/ipp/print")
            return 0
        print("Printer verification failed")
        return 1
    system = platform.system()
    if system not in ("Linux", "Windows"):
        parser.error("Use Linux with NetworkManager or Windows")
    network = Linux(args) if system == "Linux" else Windows(args)
    target = args.target_ssid or network.target
    print(f"Setup network: {network.setup}; target: {target}", flush=True)
    password = getpass.getpass("Home Wi-Fi password: ")
    pin = getpass.getpass("Printer administrator PIN (inside cartridge door): ")
    configure(network, target, password, pin)
    print("Configuration submitted. Verify the printer on your home LAN before printing.")
    if system == "Linux":
        time.sleep(15)
        print(command("avahi-browse", "-rtp", "_ipp._tcp", required=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except urllib.error.HTTPError as error:
        print(f"Printer returned HTTP {error.code}. Check the administrator PIN.", file=sys.stderr)
        sys.exit(1)
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ET.ParseError) as error:
        print(f"Setup failed: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(1)

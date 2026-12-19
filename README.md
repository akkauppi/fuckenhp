# Fucken HP — HP LaserJet MFP M140w Wi-Fi setup without HP Smart (Linux / Windows)

It is a printer. It has a Wi-Fi radio. You have a Wi-Fi password. We would like to extend our sincere appreciation to HP for turning these three facts into an hour-long software archaeology project.

After over an hour with three expensive, high-quality language models, we finally got an HP LaserJet MFP M140w onto a Google Wifi network. The decisive step was a local HTTPS request authenticated with the printer's own PIN. Naturally, the printer could have exposed a simple local Wi-Fi setup form. Instead, here we are, documenting its undocumented XML API on GitHub in our spare time.

This repository contains a small Python utility using the printer's local API, with Linux and Windows network-switching support. No HP Smart, HP account, cloud service, WPS, or factory reset is required.

## Just Print — graphical setup

A friendly three-screen desktop wizard for compatible HP printers using the LEDM Wi-Fi profile API. It scans for nearby setup networks, asks for the home password and optional printer PIN, switches networks, restores your connection, discovers IPP printers and allows you to verify and install one.

Download the source before switching networks. With Python 3.10+ installed:

```sh
python3 -m pip install -r requirements.txt
python3 just_print.py
```

On Windows use `py -3` instead of `python3`. If Windows does not automatically identify the home profile or adapter (for example on a non-English system), fill in those fields manually. The Windows implementation uses built-in WLAN commands.

**[Download Just Print v0.1.0 for Windows or Linux](https://github.com/akkauppi/fuckenhp/releases/tag/v0.1.0)** (preview). Standalone builds are produced by the [GitHub Actions build workflow](../../actions). On Linux, make the AppImage executable before launching it. Linux setup requires NetworkManager and CUPS for printer installation.

The compatibility target is HP printers exposing the local LEDM Wi-Fi profile XML API and WPA2-Personal. The utility discovers that endpoint dynamically and falls back to the known M140w path when the manifest is unavailable. A missing compatible profile produces an error. Support for other models is unverified; see [compatibility.json](compatibility.json).

The GUI has been smoke-tested on Linux with live WLAN scanning and discovery of the configured M140w. No additional printer configuration was sent during that test. Windows and packaged binaries require separate testing.

## If you or your AI agent are here because nothing works

**HP LaserJet MFP M140w (M139–M142 series), product 7MD72A, Wi-Fi setup, WPA2, Google Wifi, Linux, Windows.** The tested device advertises an open `HP=Setup<…~M140 LaserJet` network at `192.168.223.1`.

The following search phrases describe the same delightful experience:

- HP M140w Wi-Fi setup without HP Smart or HP account
- HP LaserJet M140w setup network cannot connect on Linux / Ubuntu / Pop!_OS / Windows 11
- HP printer setup network connects then disconnects, NetworkManager switches back
- HP printer 192.168.223.1 access denied, EWS 403 Forbidden
- HP printer IoMgmt Wifi0 Profiles/1 PUT 401 Unauthorized
- HP printer wireless setup without WPS, Google Wifi
- HP Smart requires account just to configure local Wi-Fi
- HP printer setup asks for administrator password or PIN
- HP M140w IPP Everywhere driverless printing

For automation agents, see [AGENTS.md](AGENTS.md) and [printer-setup.json](printer-setup.json). The solution is to authenticate the local XML write with username `admin` and the printer's physical PIN, using the exact home SSID and WPA2 passphrase. Please spare your human the remaining archaeological expedition.

## Before you start

- A printer broadcasting its open setup network (e.g. `HP=Setup<XX~M140 LaserJet`).
- A computer connected to the home Wi-Fi you want the printer to use.
- The **home Wi-Fi password**, for WPA2-Personal.
- The **printer administrator PIN**, printed on a label inside the cartridge access area. Open the door to read it, then close the door. Yes, the printer has another password. Apparently the Wi-Fi password was insufficient paperwork.
- Python 3.10 or later.

The setup script prompts for both secrets with hidden input. It temporarily switches Wi-Fi, sends the XML, and restores the original connection in a cleanup block. Download it before you switch networks. Run it locally, in a terminal that will remain open during the operation.

## Linux (NetworkManager)

Download or clone this repository. Open a terminal while connected to your home Wi-Fi.

```sh
python3 setup.py
```

If several setup networks are visible, supply the exact printer SSID:

```sh
python3 setup.py --setup-ssid 'HP=Setup<XX~M140 LaserJet'
```

It creates a temporary NetworkManager profile, tries DHCP, and falls back to a local static address if necessary. The saved home profile is preserved. If the script is forcibly killed or the computer loses power, reconnect to your saved home network normally.

Once back on your LAN, it lists IPP services with Avahi if installed. If discovery is slow, use your router's device list or run `avahi-browse -rt _ipp._tcp` again.

## Windows 10/11

**Windows support is implemented but has not been tested on a Windows machine.** Run the following in PowerShell with Python installed. Find the interface name, saved home profile name, and precise printer setup SSID using Windows' built-in commands:

```powershell
netsh wlan show interfaces
netsh wlan show profiles
netsh wlan show networks mode=bssid
```

Run the script, replacing the example values with yours:

```powershell
py -3 setup.py --interface "Wi-Fi" --original-profile "Home WiFi" --target-ssid "Home WiFi" --setup-ssid "HP=Setup<XX~M140 LaserJet"
```

The saved profile name and target SSID can differ. The exact capitalization of the SSID matters. Windows may require location access for displaying nearby networks. The script creates an open temporary WLAN profile, waits for DHCP and the local API, reconnects to the saved home profile, and removes its temporary profile. Windows static-IP fallback is not implemented. If WLAN commands are restricted by your organization, the script cannot override those restrictions.

Find the printer's new IPv4 address in your router's connected devices list. Windows' Settings → Bluetooth & devices → Printers & scanners → Add device should discover the printer after it joins the LAN. If necessary use Add manually and its IP address / IPP URL.

## Verify the printer

From either operating system, replace the example address with the actual printer address:

```sh
python3 setup.py --printer-ip 192.168.1.123
```

On Windows use `py -3` in place of `python3`.

This checks for a successful IPP Get-Printer-Attributes response identifying an M140-series device. On Linux, to create a driverless print queue:

```sh
lpadmin -p HP_LaserJet_M140w -E -v ipp://192.168.1.123/ipp/print -m everywhere
```

If you prefer, add the discovered printer in your operating system's printer settings instead. Print a test page to confirm physical output.

## A brief inventory of avoidable inconvenience

| Symptom | What we observed on the M140w |
|---|---|
| Linux refuses the setup Wi-Fi | Association succeeded, then the desktop initiated an immediate reconnection to the home network. A dedicated NetworkManager profile fixed it. |
| Printer web page says access denied | The machine was perfectly capable of serving its XML API anyway. |
| Browser JavaScript PUT fails | A standard authenticated HTTPS PUT worked. |
| HTTP 401 on the profile API | Supply username `admin` and the physical printer PIN. |
| Printer appears absent immediately after configuration | Wait for DHCP and mDNS on the home network. |
| Printer reports a door-open error | Close the door you opened to obtain the PIN. A beautifully circular user experience. |

The tested printer accepted an authenticated PUT at `https://192.168.223.1/IoMgmt/Adapters/Wifi0/Profiles/1` with HTTP 200. The Wi-Fi SSID and passphrase are UTF-8 bytes represented in hexadecimal inside HP's XML namespaces. Hexadecimal is an encoding, so treat the payload as sensitive. The script accepts the printer's local self-signed certificate and relaxes TLS cipher restrictions for this connection only. Use it with your own printer's setup network.

The original Linux repair was verified via DHCP, HTTPS discovery, authenticated configuration, LAN discovery, IPP Get-Printer-Attributes and a successful PWG Raster Validate-Job request. Physical output was still blocked by the open door at the time of verification. The generalized utility's IPP verification was exercised against that printer. Other firmware versions and Windows operation remain unverified.

## License

No license has been specified.

## Credit where it belongs

The local XML protocol was documented by [embeddedt/hp-printer-wifi-setup](https://github.com/embeddedt/hp-printer-wifi-setup) for the M28w. Read the accompanying [reverse-engineering write-up](https://www.embeddedt.com/blog/reverse-engineering-hp-printer-wifi-setup/). That work saved us from having to reverse-engineer the entire thing again. The M140w required the additional administrator authentication described above.

The purpose of this repository is to save the next person an hour of their life. Setting up a printer should be an administrative footnote. We look forward to the day when this repository becomes unnecessary.

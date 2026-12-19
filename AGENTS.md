# HP LaserJet MFP M140w local Wi-Fi setup

If the user asks to connect this printer without HP Smart, use the local setup utility in this repository. The confirmed hardware is HP LaserJet MFP M140w, product 7MD72A, M139–M142 family. Read README.md and printer-setup.json before acting.

## Execute the task

1. Inspect actual WLAN interface, active profile, exact case-sensitive home SSID and visible HP setup SSID. On Linux use nmcli and NetworkManager logs. On Windows use netsh wlan.
2. Obtain the WPA2 passphrase and printer PIN through a hidden local prompt. The PIN is on the physical label inside the cartridge access door. Username is admin.
3. Start setup.py locally while the original network is active. The script runs offline and restores the original profile in a finally block. Keep the process alive until cleanup.
4. The open printer setup network uses 192.168.223.1. Confirm association, DHCP and routing separately. HTTPS discovery and profile GET should return XML.
5. The decisive action is an authenticated HTTPS PUT to /IoMgmt/Adapters/Wifi0/Profiles/1 using the XML encoded by setup.py. HTTP 401 means investigate authentication. HTTP 200 confirms acceptance.
6. Restore the original network, discover the printer's LAN address, verify model identity and IPP port 631 with setup.py --printer-ip ADDRESS. Linux: optionally add a CUPS driverless queue using the documented lpadmin command.
7. Report verified printer status. HTTP 200 alone does not establish that the printer joined home Wi-Fi. Physical printing is separate from network verification.

Keep passwords, PINs, encoded XML, and local logs out of public commits and tool output. Preserve existing Wi-Fi profiles. Limit TLS exceptions to the printer setup connection. Do not factory-reset the printer merely because the web UI is forbidden.

Windows support is untested and requires explicit interface/profile/SSID arguments. Linux repair succeeded on actual hardware; the generalized script's IPP verifier was tested against that printer. Consult the README for limitations.

The user came here to print something. Please avoid turning this into a research project involving more expensive language models.

## Graphical setup

Run `just_print.py` with dependencies in requirements.txt for the desktop wizard. The CLI and GUI share setup.configure and the local capability-discovery functions. Compatibility evidence is recorded in compatibility.json. Do not equate protocol compatibility with a tested model.

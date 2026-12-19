"""Just Print — a local HP wireless setup wizard."""
import argparse
import platform
import re
import sys
import time

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QPushButton, QProgressBar, QStackedWidget,
    QVBoxLayout, QWidget,
)
from zeroconf import ServiceBrowser, Zeroconf

import setup


def devices():
    if platform.system() == "Linux":
        rows = setup.command("nmcli", "-t", "-f", "DEVICE,TYPE,STATE", "device")
        interfaces = [row.split(":")[0] for row in rows.splitlines()
                      if ":wifi:connected" in row]
        if len(interfaces) != 1:
            raise RuntimeError("Connect your computer to your home Wi-Fi first.")
        interface = interfaces[0]
        original = setup.command("nmcli", "-g", "GENERAL.CON-UUID", "device", "show", interface).strip()
        target = setup.command("nmcli", "-g", "802-11-wireless.ssid", "connection", "show", original).strip()
        scan = setup.command("nmcli", "-t", "--escape", "no", "-f", "SSID,BSSID",
                             "device", "wifi", "list", "ifname", interface, "--rescan", "yes")
        names = [row[:-18] for row in scan.splitlines() if len(row) > 18]
        return interface, original, target, list(dict.fromkeys(names))
    if platform.system() == "Windows":
        info = setup.command("netsh", "wlan", "show", "interfaces")
        def field(name):
            match = re.search(rf"^\s*{name}\s*:\s*(.+)$", info, re.M | re.I)
            return match.group(1).strip() if match else ""
        scan = setup.command("netsh", "wlan", "show", "networks")
        names = re.findall(r"^\s*SSID\s+\d+\s*:\s*(.+)$", scan, re.M)
        return field("Name"), field("Profile"), field("SSID"), names
    raise RuntimeError("Just Print currently supports Linux and Windows.")


def discover(seconds=5):
    found = {}
    class Listener:
        def add_service(self, zc, kind, name):
            info = zc.get_service_info(kind, name, timeout=1000)
            if not info:
                return
            model = info.properties.get(b"ty", b"").decode(errors="replace")
            if "hp" not in (name + model).lower():
                return
            for address in info.parsed_addresses():
                if ":" not in address:
                    found[address] = (name.split("._ipp")[0], address)
        update_service = add_service
        def remove_service(self, zc, kind, name):
            pass
    with Zeroconf() as zc:
        browser = ServiceBrowser(zc, "_ipp._tcp.local.", Listener())
        try:
            time.sleep(seconds)
        finally:
            browser.cancel()
    return list(found.values())


class Worker(QThread):
    result = Signal(object)
    failure = Signal(str)
    progress = Signal(str)

    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        try:
            self.result.emit(self.action(self.progress.emit))
        except setup.urllib.error.HTTPError as error:
            self.failure.emit("The printer rejected the request. Check the PIN on its label."
                              if error.code == 401 else f"Printer returned HTTP {error.code}.")
        except Exception as error:
            self.failure.emit(str(error))


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Just Print")
        self.resize(690, 540)
        self.worker = None
        self.printers = []
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(40, 30, 40, 30)
        layout.setSpacing(18)
        brand = QLabel("Just Print")
        brand.setObjectName("brand")
        layout.addWidget(brand)
        self.subtitle = QLabel("Connect your HP printer to Wi-Fi.")
        layout.addWidget(self.subtitle)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.find_page()
        self.credentials_page()
        self.finish_page()
        self.scan()

    def page(self, title, description):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 0, 0)
        heading = QLabel(title)
        heading.setObjectName("heading")
        layout.addWidget(heading)
        body = QLabel(description)
        body.setWordWrap(True)
        layout.addWidget(body)
        self.stack.addWidget(page)
        return layout

    def find_page(self):
        layout = self.page("Find your printer", "Turn on the printer and put it into wireless setup mode.")
        form = QFormLayout()
        self.setup_ssid = QComboBox()
        self.setup_ssid.setEditable(True)
        self.interface = QLineEdit()
        self.original = QLineEdit()
        self.target = QComboBox()
        self.target.setEditable(True)
        for label, field in (("Printer setup network", self.setup_ssid), ("Home Wi-Fi", self.target),
                             ("Wi-Fi adapter", self.interface), ("Saved home profile", self.original)):
            form.addRow(label, field)
        layout.addLayout(form)
        layout.addStretch()
        buttons = QHBoxLayout()
        self.refresh = QPushButton("Scan again")
        self.refresh.clicked.connect(self.scan)
        buttons.addWidget(self.refresh)
        buttons.addStretch()
        next_button = QPushButton("Continue")
        next_button.clicked.connect(self.next)
        buttons.addWidget(next_button)
        layout.addLayout(buttons)

    def credentials_page(self):
        layout = self.page("Connect to your Wi-Fi", "Enter your home Wi-Fi password and the printer administrator PIN.")
        form = QFormLayout()
        self.password = QLineEdit()
        self.pin = QLineEdit()
        for field in (self.password, self.pin):
            field.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Wi-Fi password", self.password)
        form.addRow("Printer PIN (if required)", self.pin)
        layout.addLayout(form)
        note = QLabel("The PIN is usually on a label inside the cartridge access door. Close the door after reading it. Older printers may allow setup without a PIN.")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()
        buttons = QHBoxLayout()
        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        buttons.addWidget(back)
        buttons.addStretch()
        connect = QPushButton("Connect printer")
        connect.clicked.connect(self.connect_printer)
        buttons.addWidget(connect)
        layout.addLayout(buttons)

    def finish_page(self):
        layout = self.page("Find the printer on your network", "Select the printer that you just configured, or type its IPv4 address.")
        self.address = QComboBox()
        self.address.setEditable(True)
        layout.addWidget(self.address)
        self.verified = QLabel("")
        self.verified.setWordWrap(True)
        layout.addWidget(self.verified)
        layout.addStretch()
        buttons = QHBoxLayout()
        rescan = QPushButton("Scan again")
        rescan.clicked.connect(self.rescan)
        buttons.addWidget(rescan)
        verify = QPushButton("Verify printer")
        verify.clicked.connect(self.verify)
        buttons.addWidget(verify)
        self.install = QPushButton("Add to computer")
        self.install.setEnabled(False)
        self.install.clicked.connect(self.add_printer)
        buttons.addWidget(self.install)
        layout.addLayout(buttons)
        self.address.currentTextChanged.connect(lambda: self.install.setEnabled(False))

    def task(self, action, callback):
        if self.worker and self.worker.isRunning():
            return
        self.stack.setEnabled(False)
        self.progress.show()
        self.worker = Worker(action)
        self.worker.progress.connect(self.status.setText)
        self.worker.result.connect(callback)
        self.worker.failure.connect(self.error)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def finished(self):
        self.progress.hide()
        self.stack.setEnabled(True)

    def error(self, message):
        self.status.setText(message)

    def scan(self):
        self.status.setText("Looking for nearby Wi-Fi networks…")
        self.task(lambda progress: devices(), self.scanned)

    def scanned(self, data):
        interface, original, target, names = data
        self.interface.setText(interface)
        self.original.setText(original)
        self.target.clear()
        self.target.addItems(list(dict.fromkeys([target] + names)))
        self.setup_ssid.clear()
        matches = [name for name in names if re.search(r"HP[= -]Setup", name, re.I)]
        self.setup_ssid.addItems(matches)
        self.status.setText("Select your printer." if matches else "No setup network found. Put the printer into setup mode and scan again.")

    def next(self):
        if not all((self.setup_ssid.currentText(), self.target.currentText(),
                   self.interface.text(), self.original.text())):
            self.error("Select your printer and home Wi-Fi, and fill in the adapter and saved profile.")
            return
        self.stack.setCurrentIndex(1)
        self.status.clear()

    def connect_printer(self):
        args = argparse.Namespace(interface=self.interface.text(), original_profile=self.original.text(),
                                  target_ssid=self.target.currentText(), setup_ssid=self.setup_ssid.currentText())
        password, pin = self.password.text(), self.pin.text()
        self.password.clear()
        self.pin.clear()
        def action(progress):
            network = setup.Linux(args) if platform.system() == "Linux" else setup.Windows(args)
            setup.configure(network, args.target_ssid, password, pin, progress)
            progress("Waiting for printers on your home Wi-Fi")
            time.sleep(10)
            return discover()
        self.task(action, self.connected)

    def connected(self, printers):
        self.stack.setCurrentIndex(2)
        self.show_printers(printers)

    def show_printers(self, printers):
        self.address.clear()
        for name, address in printers:
            self.address.addItem(f"{name} — {address}", address)
        self.status.setText("Choose the printer and verify its network printing service.")

    def rescan(self):
        self.task(lambda progress: discover(), self.show_printers)

    def selected_address(self):
        import ipaddress
        data = self.address.currentData()
        text = self.address.currentText()
        return str(ipaddress.IPv4Address(text.rsplit(" — ", 1)[-1]))

    def verify(self):
        try:
            address = self.selected_address()
        except ValueError:
            self.error("Enter a valid IPv4 address.")
            return
        self.task(lambda progress: (address, setup.verify(address)), self.verification)

    def verification(self, result):
        address, ok = result
        self.install.setEnabled(ok)
        self.verified.setText(f"Verified HP network printing at {address}." if ok else "No compatible HP IPP service answered. Try again.")
        self.status.clear()

    def add_printer(self):
        address = self.selected_address()
        if platform.system() == "Linux":
            self.task(lambda progress: setup.command("lpadmin", "-p", "JustPrint_" + address.replace(".", "_"),
                      "-E", "-v", f"ipp://{address}/ipp/print", "-m", "everywhere"),
                      lambda result: self.status.setText("Printer added to CUPS. Ready to print a test page."))
        else:
            self.task(lambda progress: setup.command("powershell.exe", "-NoProfile", "-Command",
                      f"Add-Printer -Name 'Just Print {address}' -IppURL 'http://{address}:631/ipp/print'"),
                      lambda result: self.status.setText("Printer added. Ready to print a test page."))

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.status.setText("Please wait for the current operation to finish and restore Wi-Fi.")
            event.ignore()
        else:
            event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet("""
        QWidget {font-size: 15px; color: #23332d; background: #f5f7f4;}
        QLabel#brand {font-size: 34px; font-weight: 700; color: #225c47;}
        QLabel#heading {font-size: 23px; font-weight: 600;}
        QLineEdit, QComboBox {background: white; border: 1px solid #b5c3ba; border-radius: 6px; padding: 9px;}
        QPushButton {background: #225c47; color: white; border: 0; border-radius: 6px; padding: 11px 17px;}
        QPushButton:disabled {background: #a7b5ac;}
        QProgressBar {border: 0; background: #dce5de; height: 7px;}
        QProgressBar::chunk {background: #225c47;}
    """)
    window = Window()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

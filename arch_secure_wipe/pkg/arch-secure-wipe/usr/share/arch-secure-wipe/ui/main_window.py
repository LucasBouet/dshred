"""
Main window: left panel drive list, right panel tabs (Overview, Security, SMART, Wipe Options, Logs).
Dark mode support; progress and status.
"""
from __future__ import annotations

import asyncio
import threading
import time
from typing import Optional, Callable

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gtk, Gdk, GLib, GObject

from core.drive_detection import detect_drives, DetectedDrive, DriveType
from core.capability_detection import detect_capabilities, DriveCapabilities
from core.method_selector import (
    WipeMethod,
    suggest_method,
    get_available_methods,
    method_display_name,
)
from core.safety import (
    validate_safe_to_wipe,
    is_device_mounted,
    confirmation_phrase,
    SafetyError,
)
from core.smart_info import get_smart_info, format_smart_for_display
from core.wipe_executor import run_wipe_async, WipeProgress, WipeState
from core.verification import verify_after_wipe
from core.logger import create_wipe_log, list_recent_logs
from ui.dialogs import (
    confirm_wipe_dialog,
    progress_dialog,
    error_dialog,
    info_dialog,
    warn_multiple_drives_dialog,
)


def _drive_type_label(d: DetectedDrive) -> str:
    return {
        DriveType.HDD: "HDD",
        DriveType.SATA_SSD: "SATA SSD",
        DriveType.NVME: "NVMe",
        DriveType.USB: "USB",
        DriveType.UNKNOWN: "Unknown",
    }.get(d.drive_type, "Unknown")


class ArchSecureWipeApp(Gtk.Application):
    def __init__(self, application_id: str, **kwargs):
        super().__init__(application_id=application_id, **kwargs)
        self.win: Optional[MainWindow] = None

    def do_activate(self) -> None:
        if not self.win:
            self.win = MainWindow(application=self)
        self.win.present()


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, application: Gtk.Application):
        super().__init__(application=application, title="Arch Secure Wipe")
        self.set_default_size(900, 600)
        self.set_child(self._build_ui())
        self._drives: list[DetectedDrive] = []
        self._selected_drive: Optional[DetectedDrive] = None
        self._caps: Optional[DriveCapabilities] = None
        self._suggestion = None
        self._selected_method: Optional[WipeMethod] = None
        self._available_methods: list[WipeMethod] = []
        # Dark mode
        self._style_provider = Gtk.CssProvider()
        self._apply_dark_mode()

    def _apply_dark_mode(self) -> None:
        try:
            self._style_provider.load_from_string(b"""
                window { background-color: #1e1e1e; }
                .sidebar list { background: #252526; }
                .drive-row { padding: 8px; }
                .drive-row:selected { background: #094771; }
                .removable { color: #ce9178; }
                .error { color: #f48771; }
                .title-2 { font-weight: bold; font-size: 1.2em; }
            """)
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(),
                self._style_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
        except Exception:
            pass

    def _build_ui(self) -> Gtk.Widget:
        main = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        main.set_hexpand(True)
        main.set_vexpand(True)

        # Left: drive list
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=280)
        left.add_css_class("sidebar")
        left.set_margin_start(8)
        left.set_margin_end(8)
        left.set_margin_top(8)
        left.set_margin_bottom(8)
        left_label = Gtk.Label(label="Block devices")
        left_label.set_xalign(0)
        left_label.set_margin_bottom(4)
        left.append(left_label)
        self._drive_list = Gtk.ListBox()
        self._drive_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._drive_list.set_hexpand(True)
        self._drive_list.set_vexpand(True)
        self._drive_list.connect("row-activated", self._on_drive_selected)
        self._drive_list.connect("row-selected", self._on_drive_selected_row)
        scr_left = Gtk.ScrolledWindow()
        scr_left.set_child(self._drive_list)
        scr_left.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        left.append(scr_left)
        refresh_btn = Gtk.Button(label="Refresh")
        refresh_btn.connect("clicked", lambda _: self._refresh_drives())
        left.append(refresh_btn)
        main.append(left)

        # Right: notebook
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        right.set_hexpand(True)
        right.set_vexpand(True)
        right.set_margin_start(8)
        right.set_margin_end(8)
        right.set_margin_top(8)
        right.set_margin_bottom(8)
        self._notebook = Gtk.Notebook()
        self._notebook.set_hexpand(True)
        self._notebook.set_vexpand(True)

        # Tab: Overview
        over_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._overview_model = Gtk.Label(label="Select a drive")
        self._overview_model.set_xalign(0)
        self._overview_model.set_wrap(True)
        self._overview_serial = Gtk.Label(label="")
        self._overview_serial.set_xalign(0)
        self._overview_size = Gtk.Label(label="")
        self._overview_size.set_xalign(0)
        self._overview_transport = Gtk.Label(label="")
        self._overview_transport.set_xalign(0)
        over_box.append(self._overview_model)
        over_box.append(self._overview_serial)
        over_box.append(self._overview_size)
        over_box.append(self._overview_transport)
        self._notebook.append_page(over_box, Gtk.Label(label="Overview"))

        # Tab: Security Capabilities
        cap_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._cap_text = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self._cap_text.set_vexpand(True)
        scr_cap = Gtk.ScrolledWindow()
        scr_cap.set_child(self._cap_text)
        cap_box.append(scr_cap)
        self._notebook.append_page(cap_box, Gtk.Label(label="Security Capabilities"))

        # Tab: SMART
        smart_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._smart_text = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self._smart_text.set_vexpand(True)
        scr_smart = Gtk.ScrolledWindow()
        scr_smart.set_child(self._smart_text)
        smart_box.append(scr_smart)
        self._notebook.append_page(smart_box, Gtk.Label(label="SMART"))

        # Tab: Wipe Options
        wipe_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._suggestion_label = Gtk.Label(label="Select a drive for suggested method.")
        self._suggestion_label.set_xalign(0)
        self._suggestion_label.set_wrap(True)
        wipe_box.append(self._suggestion_label)
        self._method_combo = Gtk.DropDown.new_from_strings(["Select a drive"])
        wipe_box.append(self._method_combo)
        self._wipe_btn = Gtk.Button(label="Secure Wipe")
        self._wipe_btn.add_css_class("suggested-action")
        self._wipe_btn.set_sensitive(False)
        self._wipe_btn.connect("clicked", self._on_wipe_clicked)
        wipe_box.append(self._wipe_btn)
        self._notebook.append_page(wipe_box, Gtk.Label(label="Wipe Options"))

        # Tab: Logs
        log_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._log_text = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, monospace=True)
        self._log_text.set_vexpand(True)
        scr_log = Gtk.ScrolledWindow()
        scr_log.set_child(self._log_text)
        log_box.append(scr_log)
        log_refresh = Gtk.Button(label="Refresh logs")
        log_refresh.connect("clicked", lambda _: self._refresh_logs())
        log_box.append(log_refresh)
        self._notebook.append_page(log_box, Gtk.Label(label="Logs"))

        right.append(self._notebook)
        main.append(right)

        self._refresh_drives()
        return main

    def _refresh_drives(self) -> None:
        self._drives = detect_drives()
        # Clear list
        while True:
            row = self._drive_list.get_row_at_index(0)
            if row is None:
                break
            self._drive_list.remove(row)
        for d in self._drives:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            row.add_css_class("drive-row")
            lbl = Gtk.Label(label=f"{d.model} — {d.path}")
            lbl.set_xalign(0)
            lbl.set_halign(Gtk.Align.START)
            row.append(lbl)
            sub = Gtk.Label(label=f"{_drive_type_label(d)} · {d.size}" + (" · Removable" if d.is_removable else ""))
            sub.set_xalign(0)
            sub.set_halign(Gtk.Align.START)
            if d.is_removable:
                sub.add_css_class("removable")
            row.append(sub)
            list_row = Gtk.ListBoxRow(child=row)
            list_row.drive = d  # store for row-selected/activated
            self._drive_list.append(list_row)
        self._selected_drive = None
        self._update_right_panel()

    def _on_drive_selected_row(self, _list: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]) -> None:
        if row is None:
            self._selected_drive = None
        else:
            self._selected_drive = getattr(row, "drive", None)
        self._update_right_panel()

    def _on_drive_selected(self, _list: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        self._selected_drive = getattr(row, "drive", None)
        self._update_right_panel()

    def _update_right_panel(self) -> None:
        d = self._selected_drive
        if d is None:
            self._overview_model.set_label("Select a drive")
            self._overview_serial.set_label("")
            self._overview_size.set_label("")
            self._overview_transport.set_label("")
            self._set_cap_text("")
            self._set_smart_text("")
            self._suggestion_label.set_label("Select a drive for suggested method.")
            self._wipe_btn.set_sensitive(False)
            return
        self._overview_model.set_label(f"Model: {d.model}")
        self._overview_serial.set_label(f"Serial: {d.serial}")
        self._overview_size.set_label(f"Size: {d.size}")
        self._overview_transport.set_label(f"Transport: {d.transport} · {_drive_type_label(d)}" + (" · Removable" if d.is_removable else ""))
        self._cap_text.get_buffer().set_text("Loading...")
        self._smart_text.get_buffer().set_text("Loading...")
        self._caps = None
        self._suggestion = None
        self._wipe_btn.set_sensitive(False)
        # Load capabilities and SMART in background so UI stays responsive
        def load() -> None:
            caps = detect_capabilities(d)
            smart_result = get_smart_info(d.path)
            suggestion = suggest_method(d, caps)
            available = get_available_methods(d, caps)
            GLib.idle_add(_apply, caps, smart_result, suggestion, available)

        def _apply(caps: DriveCapabilities, smart_result, suggestion, available: list) -> None:
            self._caps = caps
            self._suggestion = suggestion
            cap_lines = []
            if caps.error:
                cap_lines.append(f"Error: {caps.error}")
            else:
                if caps.kind.value == "sata":
                    cap_lines.append(f"Security supported: {caps.security_supported}")
                    cap_lines.append(f"Security enabled: {caps.security_enabled}")
                    cap_lines.append(f"Frozen: {caps.frozen}")
                    cap_lines.append(f"Enhanced Secure Erase: {caps.enhanced_secure_erase}")
                    cap_lines.append(f"TCG Opal: {caps.tcg_opal}")
                else:
                    cap_lines.append(f"Format support: {caps.format_support}")
                    cap_lines.append(f"Sanitize support: {caps.sanitize_support}")
                    cap_lines.append(f"Crypto erase: {caps.crypto_erase_support}")
                    cap_lines.append(f"Namespace count: {caps.namespace_count}")
            self._set_cap_text("\n".join(cap_lines))
            self._set_smart_text(format_smart_for_display(smart_result))
            self._suggestion_label.set_label(
                f"Suggested: {method_display_name(suggestion.primary)}\n{suggestion.reason}"
                + (f"\n⚠ {suggestion.blocked}" if suggestion.blocked else "")
            )
            self._selected_method = suggestion.primary
            self._available_methods = available
            names = [method_display_name(m) for m in available]
            self._method_combo.set_model(Gtk.StringList.new(names))
            idx = next((i for i, m in enumerate(available) if m == suggestion.primary), 0)
            self._method_combo.set_selected(idx)
            self._wipe_btn.set_sensitive(True)

        threading.Thread(target=load, daemon=True).start()

    def _set_cap_text(self, s: str) -> None:
        self._cap_text.get_buffer().set_text(s)

    def _set_smart_text(self, s: str) -> None:
        self._smart_text.get_buffer().set_text(s)

    def _get_selected_method(self) -> Optional[WipeMethod]:
        if not self._available_methods:
            return self._suggestion.primary if self._suggestion else None
        idx = self._method_combo.get_selected()
        if idx is None or idx >= len(self._available_methods):
            return self._suggestion.primary if self._suggestion else None
        return self._available_methods[idx]

    def _on_wipe_clicked(self, _btn: Gtk.Button) -> None:
        d = self._selected_drive
        if not d:
            return
        method = self._get_selected_method()
        if not method:
            return
        try:
            validate_safe_to_wipe(d.path)
        except SafetyError as e:
            error_dialog(self, "Cannot wipe", str(e))
            return
        if is_device_mounted(d.path):
            error_dialog(self, "Cannot wipe", f"{d.path} or its partitions are mounted.")
            return
        if len(self._drives) > 1:
            wd = warn_multiple_drives_dialog(self, len(self._drives))
            wd.connect("response", lambda _d, r: GLib.idle_add(self._do_confirm_wipe_after_warn, d, method, r))
            wd.present()
            return
        self._show_confirm_and_wipe(d, method)

    def _do_confirm_wipe_after_warn(self, d: DetectedDrive, method: WipeMethod, response: int) -> None:
        if response == Gtk.ResponseType.OK:
            self._show_confirm_and_wipe(d, method)

    def _show_confirm_and_wipe(self, d: DetectedDrive, method: WipeMethod) -> None:
        def on_confirm() -> None:
            self._run_wipe(d, method)

        confirm_wipe_dialog(
            self,
            d.path,
            d.model,
            d.serial,
            method_display_name(method),
            on_confirm=on_confirm,
        )

    def _run_wipe(self, d: DetectedDrive, method: WipeMethod) -> None:
        prog_dialog, prog_bar, prog_label = progress_dialog(self, "Secure Wipe", "Starting...")
        prog_dialog.present()
        start_time = time.monotonic()
        loop = asyncio.new_event_loop()

        def progress_cb(p: WipeProgress) -> None:
            def update() -> None:
                prog_label.set_label(p.message)
                prog_bar.set_fraction(p.percent / 100.0 if p.percent else 0.0)
                return False
            GLib.idle_add(update)

        def run() -> None:
            asyncio.set_event_loop(loop)
            success, err = loop.run_until_complete(
                run_wipe_async(d.path, method, d, progress_callback=progress_cb)
            )
            duration = time.monotonic() - start_time
            # Verification
            from core.verification import verify_after_wipe
            from core.smart_info import get_smart_info
            from dataclasses import asdict
            ver = verify_after_wipe(d.path) if success else None
            smart_after = asdict(get_smart_info(d.path).summary) if success else None
            smart_before = None  # TODO: capture before wipe if needed
            create_wipe_log(
                d.path,
                d.model,
                d.serial,
                method.value,
                duration,
                success,
                smart_before=smart_before,
                smart_after=smart_after,
                verification_result=asdict(ver) if ver else None,
                error=err if not success else None,
            )
            def show_result() -> None:
                prog_dialog.close()
                if success:
                    info_dialog(self, "Wipe complete", f"Verification: {ver.message if ver else 'N/A'}")
                    self._refresh_drives()
                else:
                    error_dialog(self, "Wipe failed", err or "Unknown error")
                return False
            GLib.idle_add(show_result)

        threading.Thread(target=run, daemon=True).start()

    def _refresh_logs(self) -> None:
        entries = list_recent_logs(50)
        lines = []
        for e in entries:
            lines.append(f"{e.get('timestamp','')} | {e.get('device_path','')} | {e.get('method_used','')} | success={e.get('success',False)}")
        self._log_text.get_buffer().set_text("\n".join(lines) if lines else "No logs yet.")

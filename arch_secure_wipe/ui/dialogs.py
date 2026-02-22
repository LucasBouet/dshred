"""
Modal dialogs: confirmation (type WIPE /dev/sdX), progress, error/info.
"""
from __future__ import annotations

from typing import Callable, Optional

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib


def confirm_wipe_dialog(
    parent: Gtk.Window,
    device_path: str,
    model: str,
    serial: str,
    method_label: str,
    on_confirm: Callable[[], None],
    on_cancel: Optional[Callable[[], None]] = None,
) -> Gtk.Dialog:
    """
    Modal dialog: show drive model, serial, method; require user to type "WIPE /dev/sdX".
    """
    from core.safety import confirmation_phrase

    dialog = Gtk.Dialog(modal=True)
    dialog.set_transient_for(parent)
    dialog.set_title("Confirm Secure Wipe")
    dialog.set_default_size(480, 320)
    box = dialog.get_content_area()
    box.set_margin_start(18)
    box.set_margin_end(18)
    box.set_margin_top(18)
    box.set_margin_bottom(18)
    box.set_spacing(12)

    title = Gtk.Label(label="⚠ Destructive action")
    title.set_xalign(0)
    title.add_css_class("title-2")
    box.append(title)

    info = Gtk.Label(label=f"Device: {device_path}\nModel: {model}\nSerial: {serial}\nMethod: {method_label}")
    info.set_xalign(0)
    info.set_selectable(True)
    info.set_wrap(True)
    info.set_halign(Gtk.Align.START)
    box.append(info)

    prompt = Gtk.Label(label=f'Type exactly the following to confirm:\n  {confirmation_phrase(device_path)}')
    prompt.set_xalign(0)
    prompt.set_wrap(True)
    prompt.set_halign(Gtk.Align.START)
    box.append(prompt)

    entry = Gtk.Entry()
    entry.set_placeholder_text(confirmation_phrase(device_path))
    entry.set_hexpand(True)
    box.append(entry)

    err = Gtk.Label(label="")
    err.set_xalign(0)
    err.add_css_class("error")
    err.set_visible(False)
    box.append(err)

    def try_confirm() -> None:
        from core.safety import user_confirmation_matches
        if user_confirmation_matches(entry.get_text() or "", device_path):
            err.set_visible(False)
            dialog.close()
            on_confirm()
        else:
            err.set_label("Text does not match. Type exactly as shown.")
            err.set_visible(True)

    def on_response(_d: Gtk.Dialog, response_id: int) -> None:
        if response_id == Gtk.ResponseType.ACCEPT:
            try_confirm()
        else:
            dialog.close()
            if on_cancel:
                on_cancel()

    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Wipe", Gtk.ResponseType.ACCEPT)
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    dialog.connect("response", on_response)
    dialog.present()
    return dialog


def progress_dialog(
    parent: Gtk.Window,
    title_str: str,
    initial_message: str = "Preparing...",
) -> tuple[Gtk.Dialog, Gtk.ProgressBar, Gtk.Label]:
    """Create a progress dialog with progress bar and status label. Caller must present() and update."""
    dialog = Gtk.Dialog(modal=True)
    dialog.set_transient_for(parent)
    dialog.set_title(title_str)
    dialog.set_default_size(400, 140)
    dialog.set_deletable(False)
    box = dialog.get_content_area()
    box.set_margin_start(18)
    box.set_margin_end(18)
    box.set_margin_top(18)
    box.set_margin_bottom(18)
    box.set_spacing(12)

    label = Gtk.Label(label=initial_message)
    label.set_xalign(0)
    label.set_wrap(True)
    label.set_halign(Gtk.Align.START)
    box.append(label)

    bar = Gtk.ProgressBar()
    bar.set_show_text(True)
    bar.set_fraction(0.0)
    box.append(bar)

    return dialog, bar, label


def _simple_message_dialog(parent: Gtk.Window, title: str, message: str, add_cancel: bool = False) -> Gtk.Dialog:
    """GTK4-compatible message dialog (no MessageDialog)."""
    d = Gtk.Dialog(modal=True)
    d.set_transient_for(parent)
    d.set_title(title)
    box = d.get_content_area()
    box.set_margin_start(18)
    box.set_margin_end(18)
    box.set_margin_top(18)
    box.set_margin_bottom(18)
    lbl = Gtk.Label(label=message)
    lbl.set_wrap(True)
    lbl.set_halign(Gtk.Align.START)
    lbl.set_selectable(True)
    box.append(lbl)
    d.add_button("OK", Gtk.ResponseType.OK)
    if add_cancel:
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    d.connect("response", lambda _d, _r: _d.close())
    return d


def error_dialog(parent: Gtk.Window, title: str, message: str) -> None:
    """Show modal error message."""
    d = _simple_message_dialog(parent, title, message)
    d.present()


def info_dialog(parent: Gtk.Window, title: str, message: str) -> None:
    """Show modal info message."""
    d = _simple_message_dialog(parent, title, message)
    d.present()


def warn_multiple_drives_dialog(parent: Gtk.Window, count: int) -> Gtk.Dialog:
    """Warn that multiple drives are present; user can still proceed."""
    d = _simple_message_dialog(
        parent,
        "Multiple drives detected",
        f"{count} block devices were found. Ensure you have selected the correct drive.",
        add_cancel=True,
    )
    return d

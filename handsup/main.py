"""Entry point: menu bar app by default, --no-ui for headless mode."""

import argparse
import subprocess
import sys

from .config import load_config
from .service import HandsUpService


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gmeet-handsup",
        description="Raise your hand in Google Meet when someone says a trigger phrase.",
    )
    p.add_argument("--config", help="path to config.json (default: repo config.json)")
    p.add_argument("--no-ui", action="store_true", help="run headless, no menu bar icon")
    p.add_argument(
        "--list-devices", action="store_true", help="list audio input devices and exit"
    )
    p.add_argument(
        "--test-trigger",
        action="store_true",
        help="raise hand in the current Meet tab once and exit (permission check)",
    )
    return p


def run_menu_bar(service: HandsUpService):
    import rumps

    class HandsUpApp(rumps.App):
        def __init__(self):
            super().__init__("✋", quit_button=None)
            self.status_item = rumps.MenuItem("Listening")
            self.toggle_item = rumps.MenuItem("Pause", callback=self.toggle)
            self.history_menu = rumps.MenuItem("Recent detections")
            self.history_menu.add(rumps.MenuItem("(none yet)"))
            self.menu = [
                self.status_item,
                self.toggle_item,
                None,
                self.history_menu,
                rumps.MenuItem("Open log", callback=self.open_log),
                None,
                rumps.MenuItem("Quit", callback=self.quit),
            ]
            service.on_detection = lambda det: self.refresh_history()

        def toggle(self, sender):
            service.paused = not service.paused
            sender.title = "Resume" if service.paused else "Pause"
            self.status_item.title = "Paused" if service.paused else "Listening"
            self.title = "🤚" if service.paused else "✋"

        def refresh_history(self):
            self.history_menu.clear()
            items = service.history.recent(10)
            if not items:
                self.history_menu.add(rumps.MenuItem("(none yet)"))
            for det in items:
                self.history_menu.add(rumps.MenuItem(det.label()))

        def open_log(self, _):
            subprocess.run(["open", str(service.config.resolved_log_file)])

        def quit(self, _):
            service.stop()
            rumps.quit_application()

    service.start()
    HandsUpApp().run()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list_devices:
        from .audio import list_input_devices

        print("\n".join(list_input_devices()))
        return 0

    config = load_config(args.config)

    if args.test_trigger:
        from .meet import find_meet_tab, raise_hand

        tab = find_meet_tab(config.browser)
        if tab is None:
            print(f"No active Meet meeting found in {config.browser}.")
            return 1
        raise_hand(config.browser, tab, config.trigger_method)
        print(f"Toggled raise-hand in {tab.url}")
        return 0

    if not config.resolved_model_path.exists():
        print(
            f"Vosk model not found at {config.resolved_model_path}.\n"
            "Run scripts/setup.sh to download it.",
            file=sys.stderr,
        )
        return 1

    service = HandsUpService(config)

    if args.no_ui:
        service.run_forever()
        return 0

    try:
        run_menu_bar(service)
    except ImportError:
        print("rumps not installed; running headless (pip install rumps for menu bar)")
        service.run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

from __future__ import annotations

from app.paths import ensure_dirs


def main() -> None:
    ensure_dirs()
    from app.ui.app import VoiceApp

    app = VoiceApp()
    app.run()


if __name__ == "__main__":
    main()
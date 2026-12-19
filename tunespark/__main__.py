"""python -m tunespark"""
import sys


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("TuneSpark needs PySide6.  Install the requirements with:\n"
              "    pip install -r requirements.txt", file=sys.stderr)
        return 1
    from .ui.main_window import MainWindow
    from .ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName("TuneSpark")
    app.setOrganizationName("TuneSpark")
    apply_theme(app)
    if "--fresh" in sys.argv:
        app.setProperty("fresh", True)
    from pathlib import Path
    from PySide6.QtGui import QIcon
    icon = Path(__file__).parent / "assets" / "tunespark.svg"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    app.setDesktopFileName("tunespark")
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

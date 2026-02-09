#!/usr/bin/env python3
"""
Truss - 2D Canvas Node Drawing Application
"""

__version__ = "0.4.0"

import sys
import argparse
from PyQt6.QtWidgets import QApplication
from truss.main_window import MainWindow


def main():
    parser = argparse.ArgumentParser(description="Truss - 2D Canvas Node Drawing Application")
    parser.add_argument(
        "--version", "-v",
        action="version",
        version=f"Truss {__version__}"
    )
    parser.parse_args()

    app = QApplication(sys.argv)
    app.setApplicationName("Truss")
    app.setApplicationVersion(__version__)

    window = MainWindow(__version__)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()

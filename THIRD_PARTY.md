# WinDoctor 0.3.0 for Windows

The [portable release](https://github.com/Alexandredargent/Windoctor/releases/tag/v0.3.0) includes a separate Third-party-notices.zip with license texts. WinDoctor’s own source is distributed under the [MIT license](LICENSE).

| Component | Distribution and source |
| --- | --- |
| Python 3.10.6 | [Python Software Foundation and included notices](https://www.python.org/downloads/release/python-3106/) |
| Qt 6.10.3 | [Qt sources](https://download.qt.io/archive/qt/6.10/6.10.3/submodules/), GNU LGPL v3, The Qt Company and contributors |
| PySide6 Essentials and Shiboken6 6.10.3 | [Qt for Python sources](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.3-src/), GNU LGPL v3 |
| psutil 7.2.2 | [Source and BSD 3-Clause license](https://github.com/giampaolo/psutil/tree/release-7.2.2) |
| PyInstaller 6.22.3 | [Packaging tool and bootloader](https://github.com/pyinstaller/pyinstaller/tree/v6.22.3), GPL v2 or later with bootloader exception |
| OpenSSL | [OpenSSL project](https://www.openssl.org/), OpenSSL and SSLeay licenses for 1.1.1, Apache 2.0 for 3.x |

This product includes software developed by the OpenSSL Project for use in the OpenSSL Toolkit. This product includes cryptographic software written by Eric Young (eay@cryptsoft.com). This product includes software written by Tim Hudson (tjh@cryptsoft.com).

## Using modified Qt libraries

The executable bundles dynamically loaded Qt libraries. To use your own compatible build, download the source for this release, follow the Python environment steps in the README and install your replacement wheels into that environment. Launch gui.py directly, or run the PyInstaller command from build.ps1 with the environment’s Python interpreter to package your changes. The LGPL permits modification and reverse engineering for debugging such changes. See LGPL-3.0-only.txt and GPL-3.0-only.txt in the notices archive.

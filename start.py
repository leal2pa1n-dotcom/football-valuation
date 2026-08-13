"""
One-command launcher: migrate DB → start API → open browser.

Run:  python start.py   (or double-click start.bat)
"""

import subprocess
import sys
import threading
import time
import webbrowser


def _open_browser(port: int):
    time.sleep(2.0)  # give uvicorn a moment to bind
    webbrowser.open(f"http://127.0.0.1:{port}")


def main():
    # 1. ensure schema is current (idempotent)
    subprocess.run([sys.executable, "-m", "db.migrate"], check=False)

    # 2. open the browser in the background once the server is up
    threading.Thread(target=_open_browser, args=(8000,), daemon=True).start()

    # 3. start the API (blocks)
    import uvicorn
    uvicorn.run("api.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()

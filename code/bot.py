# Space Tycoon Bot — launcher.
import multiprocessing
import os
import sys

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)

from version import __version__
from logger import get_logger

log = get_logger()


def main():
    if "--dashboard-webview" in sys.argv:
        import dashboard
        parent_pid = 0
        if "--parent-pid" in sys.argv:
            try:
                parent_pid = int(sys.argv[sys.argv.index("--parent-pid") + 1])
            except Exception:
                parent_pid = 0
        sys.exit(dashboard.run_webview_window(parent_pid))

    log.info(f"[ST] Space Tycoon Bot {__version__}")
    log.info("[ST] Prestige loop. Waiting for Start.")
    import dashboard
    dashboard.start_background()
    import threading
    from hub_rock import run_forever
    threading.Thread(target=run_forever, daemon=True, name="st-loop").start()
    from ingame_watch import loop as ingame_loop
    threading.Thread(target=ingame_loop, daemon=True, name="st-ingame").start()
    from overlay import run_overlay_mainloop
    run_overlay_mainloop()
    threading.Event().wait()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()

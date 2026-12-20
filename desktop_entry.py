"""Standalone Windows program entry point."""
import sys
from radar.local_ui import main

if __name__ == "__main__":
    # Windows English consoles must not fail when writing Chinese log output.
    for stream in (sys.stdout,sys.stderr):
        if stream and hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8",errors="replace")
    main()

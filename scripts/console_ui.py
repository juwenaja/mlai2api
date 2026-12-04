"""Small, dependency-free console helpers for interactive setup output.

The restrained colors distinguish headings, pending work, and outcomes. Color
always has a text label beside it, and motion only runs in an interactive TTY.
"""

import os
import sys
import threading
import time


def _is_tty(stream):
    try:
        return bool(stream.isatty())
    except (AttributeError, OSError):
        return False


def _color_enabled(stream):
    term = os.environ.get("TERM")
    if not _is_tty(stream) or os.environ.get("NO_COLOR") is not None or term == "dumb":
        return False
    if os.name != "nt":
        return term not in (None, "")
    return bool(
        os.environ.get("WT_SESSION")
        or os.environ.get("ANSICON")
        or os.environ.get("ConEmuANSI") == "ON"
        or os.environ.get("TERM") not in (None, "", "dumb")
    )


def styled(text, code, stream=None):
    stream = stream or sys.stdout
    if not _color_enabled(stream):
        return str(text)
    return "\033[%sm%s\033[0m" % (code, text)


def banner(title, subtitle=None, emit=print):
    emit()
    emit(styled("  " + title, "1;36"))
    if subtitle:
        emit("  " + subtitle)
    emit(styled("  " + "-" * 48, "90"))


def info(text, emit=print):
    emit("  " + str(text))


def detail(label, value, emit=print):
    emit("  %-16s %s" % (str(label) + ":", value))


def success_line(text, emit=print):
    emit(styled(text, "1;32"))


def success(text, emit=print):
    emit(styled("  [OK] " + str(text), "1;32"))


def error(text, *, prefix="Error:", stream=None):
    stream = stream or sys.stderr
    print(styled("%s %s" % (prefix, text), "1;31", stream), file=stream, flush=True)


class Spinner:
    def __init__(self, message, enabled=True, stream=None):
        self.message = message
        self.enabled = enabled
        self.stream = stream or sys.stdout
        self.animated = enabled and _is_tty(self.stream) and os.environ.get("TERM") != "dumb"
        self.stop_event = threading.Event()
        self.thread = None
        self.started = False
        self.last_width = 0

    def start(self):
        if not self.enabled:
            return self
        self.started = True
        self.started_at = time.monotonic()
        if self.animated:
            self.thread = threading.Thread(target=self._animate, daemon=True)
            self.thread.start()
        else:
            self.stream.write("  [..] " + self.message + "...\n")
            self.stream.flush()
        return self

    def _animate(self):
        frames = "|/-\\"
        tick = 0
        while not self.stop_event.wait(0.1):
            elapsed = int(time.monotonic() - self.started_at)
            line = "  [%s] %s  %02d:%02d" % (frames[tick % len(frames)], self.message, elapsed // 60, elapsed % 60)
            self.last_width = max(self.last_width, len(line))
            self.stream.write("\r" + styled(line, "36", self.stream) + " " * max(0, self.last_width - len(line)))
            self.stream.flush()
            tick += 1

    def stop(self, result, success=True):
        if not self.enabled or not self.started:
            return
        if self.animated:
            self.stop_event.set()
            if self.thread is not None:
                self.thread.join(timeout=1)
            self.stream.write("\r" + " " * self.last_width + "\r")
        tag = "[OK]" if success else "[FAIL]"
        code = "1;32" if success else "1;31"
        self.stream.write(styled("  %s %s" % (tag, result), code, self.stream) + "\n")
        self.stream.flush()

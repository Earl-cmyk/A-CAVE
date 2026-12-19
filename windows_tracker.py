"""Forward-only Windows foreground-app tracking using the standard library."""

import ctypes
import csv
import logging
import os
import sys
import threading
import time
from datetime import datetime
from ctypes import wintypes

from data_collector import append_live_usage_record


_LOGGER = logging.getLogger("acave.tracker")
_IGNORED_PROCESSES = {
    "lockapp.exe", "logonui.exe", "dwm.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "searchhost.exe",
}


class _LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


class _WindowsApi:
    def __init__(self, excluded_pid):
        self.excluded_pid = excluded_pid
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.GetWindowThreadProcessId.argtypes = (
            wintypes.HWND, ctypes.POINTER(wintypes.DWORD),
        )
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user32.GetLastInputInfo.argtypes = (ctypes.POINTER(_LastInputInfo),)
        self.user32.GetLastInputInfo.restype = wintypes.BOOL
        self.kernel32.OpenProcess.argtypes = (
            wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
        )
        self.kernel32.OpenProcess.restype = wintypes.HANDLE
        self.kernel32.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        )
        self.kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self.kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel32.CloseHandle.restype = wintypes.BOOL
        self.kernel32.GetTickCount.restype = wintypes.DWORD

    def foreground_app(self):
        window = self.user32.GetForegroundWindow()
        if not window:
            return None
        process_id = wintypes.DWORD()
        if not self.user32.GetWindowThreadProcessId(window, ctypes.byref(process_id)):
            return None
        if process_id.value == self.excluded_pid:
            return None

        handle = self.kernel32.OpenProcess(0x1000, False, process_id.value)
        if not handle:
            return None
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            length = wintypes.DWORD(len(buffer))
            if not self.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                return None
            process_name = os.path.basename(buffer.value)
            if process_name.casefold() in _IGNORED_PROCESSES:
                return None
            return os.path.splitext(process_name)[0] or None
        finally:
            self.kernel32.CloseHandle(handle)

    def user_is_idle(self, idle_after_seconds):
        last_input = _LastInputInfo()
        last_input.cbSize = ctypes.sizeof(last_input)
        if not self.user32.GetLastInputInfo(ctypes.byref(last_input)):
            raise ctypes.WinError(ctypes.get_last_error())
        elapsed_ms = (self.kernel32.GetTickCount() - last_input.dwTime) & 0xFFFFFFFF
        return elapsed_ms >= idle_after_seconds * 1000


class WindowsForegroundTracker:
    """Track process names in the foreground while this application is open."""

    def __init__(
        self,
        excluded_pid=None,
        poll_seconds=5,
        checkpoint_seconds=60,
        idle_after_seconds=120,
        foreground_reader=None,
        idle_reader=None,
        record_writer=append_live_usage_record,
    ):
        if foreground_reader is None:
            if sys.platform != "win32":
                raise OSError("Automatic foreground tracking is supported on Windows only.")
            api = _WindowsApi(excluded_pid or os.getpid())
            foreground_reader = api.foreground_app
            idle_reader = lambda: api.user_is_idle(idle_after_seconds)
        if idle_reader is None:
            idle_reader = lambda: False
        self.poll_seconds = poll_seconds
        self.checkpoint_seconds = checkpoint_seconds
        self.idle_after_seconds = idle_after_seconds
        self._foreground_reader = foreground_reader
        self._idle_reader = idle_reader
        self._record_writer = record_writer
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self._paused = False
        self._thread = None
        self.error = None
        self.saved_segments = 0
        self._current_application = None
        self._current_since = None

    @property
    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    @property
    def is_paused(self):
        with self._state_lock:
            return self._paused

    def active_application_snapshot(self):
        with self._state_lock:
            if not self._current_application or self._current_since is None:
                return None, 0.0
            return self._current_application, max(
                0.0, time.monotonic() - self._current_since,
            )

    def start(self):
        if self.is_running:
            return
        self._stop_event.clear()
        self.error = None
        self._thread = threading.Thread(
            target=self._run, name="acave-foreground-tracker", daemon=True,
        )
        self._thread.start()
        _LOGGER.info(
            "Foreground tracker started; idle cutoff is %d seconds.",
            self.idle_after_seconds,
        )

    def pause(self):
        with self._state_lock:
            self._paused = True
        _LOGGER.info("Foreground tracker paused by the user.")

    def resume(self):
        with self._state_lock:
            self._paused = False
        _LOGGER.info("Foreground tracker resumed by the user.")

    def stop(self):
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=max(3, self.poll_seconds * 2))
            if self._thread.is_alive():
                raise RuntimeError("The foreground tracker did not stop in time.")

    def _run(self):
        active_app = None
        segment_start = None
        accumulated_seconds = 0.0
        previous_sample = None
        try:
            while not self._stop_event.is_set():
                sample_time = time.monotonic()
                with self._state_lock:
                    paused = self._paused
                app_name = None if paused else self._foreground_reader()
                idle = True if paused else self._idle_reader()
                visible_app = app_name if app_name and not idle else None
                with self._state_lock:
                    if visible_app != self._current_application:
                        self._current_application = visible_app
                        self._current_since = sample_time if visible_app else None

                if active_app is not None:
                    elapsed = min(
                        max(0.0, sample_time - previous_sample),
                        self.poll_seconds * 2,
                    )
                    accumulated_seconds += elapsed
                    if (
                        app_name != active_app or idle
                        or accumulated_seconds >= self.checkpoint_seconds
                    ):
                        self._save_segment(
                            active_app, segment_start, accumulated_seconds,
                        )
                        active_app = None
                        segment_start = None
                        accumulated_seconds = 0.0

                if app_name and not idle and active_app is None:
                    active_app = app_name
                    segment_start = datetime.now().astimezone()

                previous_sample = sample_time
                self._stop_event.wait(self.poll_seconds)

            if active_app is not None:
                elapsed = min(
                    max(0.0, time.monotonic() - previous_sample),
                    self.poll_seconds * 2,
                )
                self._save_segment(
                    active_app, segment_start, accumulated_seconds + elapsed,
                )
            with self._state_lock:
                self._current_application = None
                self._current_since = None
        except (OSError, RuntimeError, ValueError, csv.Error) as error:
            self.error = str(error)
            _LOGGER.exception("Foreground tracking stopped after an error.")
            self._stop_event.set()
            with self._state_lock:
                self._current_application = None
                self._current_since = None

    def _save_segment(self, app_name, start, duration_seconds):
        if duration_seconds < 1:
            return
        local_start = start.astimezone()
        self._record_writer({
            "date": local_start.date().isoformat(),
            "application_name": app_name,
            "usage_duration": f"{duration_seconds / 60:.6f}".rstrip("0").rstrip("."),
            "time_of_access": local_start.strftime("%H:%M:%S"),
            "source_timestamp": local_start.isoformat(timespec="seconds"),
        })
        self.saved_segments += 1
        _LOGGER.info("Foreground usage checkpoint saved; total segments=%d.", self.saved_segments)

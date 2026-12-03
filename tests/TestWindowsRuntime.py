import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src import windows_runtime as runtime


@unittest.skipUnless(os.name == 'nt', 'Windows shell and window APIs')
class TestWindowsRuntime(unittest.TestCase):
    def test_capture_selection_with_a_late_wgc_frame(self):
        from config import config
        from ok.device.DeviceManager import DeviceManager
        from ok.device.capture_methods import update

        manager = DeviceManager.__new__(DeviceManager)
        manager.windows_capture_config = config['windows']
        manager.exit_event = threading.Event()
        manager.hwnd_window = SimpleNamespace(exists=True, app_exit_event=manager.exit_event,
                                              hwnd=123, capture_target_signature=(123, 1920, 1080))
        manager.capture_method = manager.interaction = None
        manager.config = {}
        wgc = update.WindowsGraphicsCaptureMethod
        hdr = update.WindowsGraphicsCaptureHDRMethod
        can_open_wgc = True

        def open_session(capture):
            if can_open_wgc or isinstance(capture, hdr):
                capture.frame_pool = capture.frame_pool or Mock()
                capture.capture_target_signature = capture.hwnd_window.capture_target_signature
                return True
            return False

        framework_probe = update._capture_can_produce_frame
        delayed = threading.Event()
        delay = threading.Timer(1.6, delayed.set)

        def late_frame(capture, timeout):
            with patch.object(capture, 'get_frame_for_probe', side_effect=lambda remaining:
                              object() if delayed.wait(remaining) else None):
                return framework_probe(capture, timeout)

        delay.start()
        self.addCleanup(delay.join)
        with patch.object(update, 'windows_graphics_available', return_value=True), \
                patch.object(wgc, 'start_or_stop', open_session), \
                patch.object(update, '_capture_can_produce_frame', side_effect=late_frame) as probe, \
                patch('ok.util.gpu_driver_settings.is_windows_hdr_enabled', return_value=None):
            for preference, expected in [(None, wgc), ('windows', wgc), ('WGC', wgc), ('WGC_HDR', hdr),
                                         ('windows', wgc), ('WGC_HDR', hdr), ('WGC', wgc),
                                         ('BitBlt_RenderFull', update.BitBltCaptureMethod)]:
                with self.subTest(preference=preference):
                    manager.config['capture'] = preference
                    manager.use_windows_capture()
                    self.assertIs(type(manager.capture_method), expected)
            self.assertEqual(probe.call_count, 5)

            manager.config['capture'] = 'WGC'
            probe.side_effect = None
            probe.return_value = False
            manager.use_windows_capture()
            self.assertIsInstance(manager.capture_method, update.BitBltCaptureMethod)
            self.assertEqual(probe.call_args.args[1], runtime.WGC_STARTUP_FRAME_TIMEOUT)

            manager.capture_method.close()
            can_open_wgc = False
            manager.use_windows_capture()
            self.assertIsInstance(manager.capture_method, update.BitBltCaptureMethod)
            manager.capture_method.close()

    def test_wgc_reuses_validated_target_and_preserves_busy_capture(self):
        import config
        from ok.device.capture_methods import update

        window = SimpleNamespace(exists=True, app_exit_event=threading.Event(), hwnd=123,
                                 capture_target_signature=(123, 1920, 1080))

        def start(capture):
            capture.frame_pool = capture.frame_pool or Mock()
            capture.capture_target_signature = capture.hwnd_window.capture_target_signature
            return True

        with patch.object(update, 'windows_graphics_available', return_value=True), \
                patch.object(update.WindowsGraphicsCaptureMethod, 'start_or_stop', start), \
                patch.object(update, '_capture_can_produce_frame', return_value=True) as probe:
            capture = runtime.select_windows_capture(config.config['windows'], None, window, window.app_exit_event)
            with patch.object(capture, 'close', wraps=capture.close) as close:
                self.assertIs(runtime.select_windows_capture(config.config['windows'], capture, window), capture)
                self.assertEqual(probe.call_count, 1)
                close.assert_not_called()
                window.capture_target_signature = (123, 2560, 1440)
                self.assertIs(runtime.select_windows_capture(config.config['windows'], capture, window), capture)
                self.assertEqual(probe.call_count, 2)
                # A frame request may own WGC's request lock during a refresh.
                with patch.object(capture, 'start_or_stop', side_effect=update.CaptureBusyException('busy')):
                    self.assertIs(runtime.select_windows_capture(config.config['windows'], capture, window), capture)
                del capture._xjtu_validated_session
                probe.side_effect = update.CaptureBusyException('busy probe')
                self.assertIs(runtime.select_windows_capture(config.config['windows'], capture, window), capture)
                close.assert_not_called()
                # Reopening the same HWND creates a new pool that must be tested.
                probe.side_effect = None
                probe.return_value = True
                runtime.select_windows_capture(config.config['windows'], capture, window)
                capture.close()
                probe.reset_mock()
                self.assertIs(runtime.select_windows_capture(config.config['windows'], capture, window), capture)
                probe.assert_called_once()
            capture.close()

    def test_concurrent_manager_capture_selection_publishes_one_session(self):
        from config import config
        from ok.device.DeviceManager import DeviceManager
        from ok.device.capture_methods import update

        manager = DeviceManager.__new__(DeviceManager)
        manager.windows_capture_config = config['windows']
        manager.exit_event = threading.Event()
        manager.hwnd_window = SimpleNamespace(exists=True, app_exit_event=manager.exit_event,
                                              hwnd=123, capture_target_signature=(123, 1920, 1080))
        manager.capture_method = manager.interaction = None
        manager.config = {'capture': 'WGC'}
        entered, release, second_started = threading.Event(), threading.Event(), threading.Event()
        results, errors = [], []

        def start(capture):
            capture.frame_pool = capture.frame_pool or Mock()
            capture.capture_target_signature = capture.hwnd_window.capture_target_signature
            return True

        def probe(capture, timeout):
            entered.set()
            if not release.wait(3):
                raise TimeoutError('test did not release the frame probe')
            return True

        def select(second=False):
            if second:
                second_started.set()
            try:
                manager.use_windows_capture()
                results.append(manager.capture_method)
            except Exception as error:
                errors.append(error)

        with patch.object(update, 'windows_graphics_available', return_value=True), \
                patch.object(update.WindowsGraphicsCaptureMethod, 'start_or_stop', start), \
                patch.object(update, '_capture_can_produce_frame', side_effect=probe) as validate:
            first = threading.Thread(target=select)
            second = threading.Thread(target=select, args=(True,))
            first.start()
            try:
                self.assertTrue(entered.wait(3))
                second.start()
                self.assertTrue(second_started.wait(3))
            finally:
                release.set()
                first.join(3)
                if second.ident is not None:
                    second.join(3)
            self.assertFalse(first.is_alive() or second.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(len(results), 2)
            self.assertIs(results[0], results[1])
            validate.assert_called_once()
            manager.capture_method.close()

    def test_capture_exports_and_auto_hdr_display_gate(self):
        import config
        import ok.device.DeviceManager as device_manager
        import ok.device.capture as capture
        from ok.core import start_controller
        from ok.device import capture_methods
        from ok.device.capture_methods import update
        from ok.util import gpu_driver_settings as gpu

        for module in (device_manager, capture, capture_methods, update):
            self.assertIs(module.update_capture_method, runtime.select_windows_capture)
        runtime.install_capture_fixes()
        controller = start_controller.StartController.__new__(start_controller.StartController)
        controller.config = config.config
        manager = SimpleNamespace(capture_method=None, hwnd_window=SimpleNamespace(hwnd=123, exe_full_path='game.exe'),
                                  get_preferred_device=lambda: {'device': 'windows'})
        with patch.object(start_controller.og, 'device_manager', manager), \
                patch.object(gpu, 'is_auto_hdr_enabled', return_value=True), \
                patch.object(gpu, '_windows_hdr_enabled_state') as state, \
                patch.object(start_controller, 'alert_error') as alert:
            for result, warn in [((False, 'DISPLAY1: enabled=False, supported=True, bits=8'), False),
                                 ((True, 'DISPLAY1: enabled=True, supported=True, bits=10'), True),
                                 ((False, 'check failed: unavailable'), True)]:
                with self.subTest(state=result):
                    state.return_value = result
                    alert.reset_mock()
                    controller.check_auto_hdr()
                    self.assertEqual(alert.called, warn)
                    state.assert_called_with(123)
            manager.capture_method = update.WindowsGraphicsCaptureHDRMethod.__new__(
                update.WindowsGraphicsCaptureHDRMethod)
            state.return_value = (True, 'DISPLAY1: enabled=True')
            alert.reset_mock()
            controller.check_auto_hdr()
            alert.assert_not_called()

    def test_elevation_quotes_frozen_and_source_arguments(self):
        for frozen in (True, False):
            with self.subTest(frozen=frozen), patch.object(sys, 'frozen', frozen, create=True), \
                    patch.object(sys, 'argv', [r'C:\中文 路径\main.py', '--stage', r'D:\更新 [目录]']), \
                    patch.object(ctypes.windll.shell32, 'IsUserAnAdmin', return_value=0), \
                    patch.object(ctypes.windll.shell32, 'ShellExecuteW', return_value=33) as launch:
                with self.assertRaises(SystemExit):
                    runtime.restart_as_admin()
                expected = [*sys.argv[1:], '--xjtu-admin-requested'] if frozen else [*sys.argv, '--xjtu-admin-requested']
                self.assertEqual(launch.call_args.args[3], subprocess.list2cmdline(expected))
                self.assertEqual(launch.call_args.args[5], 1)
        with patch.object(ctypes.windll.shell32, 'IsUserAnAdmin', return_value=0), \
                patch.object(ctypes.windll.shell32, 'ShellExecuteW', return_value=5):
            with self.assertRaises(OSError):
                runtime.restart_as_admin()

    def test_shortcut_preserves_admin_arguments_and_does_not_rewrite_matching_link(self):
        import pythoncom
        from win32com.shell import shell

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / '中文 [安装]'
            root.mkdir()
            target = root / 'xjtu-ww.exe'
            target.write_bytes(b'test executable, never launched')
            shortcut = root / '自定义快捷方式.lnk'
            self.assertTrue(runtime.write_shortcut(shortcut, str(target), '--custom "a b"', str(root), 'Custom', '', True))
            before, timestamp = shortcut.read_bytes(), shortcut.stat().st_mtime_ns
            alias = root / '..' / root.name / target.name
            self.assertFalse(runtime.write_shortcut(shortcut, str(alias), '', str(root), 'XJTU-WW', '', False))
            self.assertEqual(shortcut.read_bytes(), before)
            self.assertEqual(shortcut.stat().st_mtime_ns, timestamp)
            self.assertTrue(runtime._link_flags(shortcut) & runtime.RUNAS_USER)

            self.assertTrue(runtime._link_flags(shortcut) & runtime.FORCE_NO_LINKTRACK)

            legacy = root.parent / '.xjtu-ww-update-fixture/previous/xjtu-ww.exe'
            runtime.write_shortcut(shortcut, str(legacy), '', str(root), '', '', False)
            self.assertEqual(runtime.repair_shortcuts(root, [root]), [str(shortcut)])
            pythoncom.CoInitialize()
            try:
                link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                                  shell.IID_IShellLink)
                link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(shortcut))
                self.assertEqual(Path(link.GetPath(shell.SLGP_RAWPATH)[0]).resolve(), target.resolve())
                self.assertEqual(link.GetArguments(), '--custom "a b"')
            finally:
                pythoncom.CoUninitialize()
            self.assertTrue(runtime._link_flags(shortcut) & runtime.RUNAS_USER)

    def test_frozen_shortcut_uses_app_without_update_arguments(self):
        import ok
        import pyappify.shortcut as shortcut
        from ok.util import process
        from contextlib import ExitStack

        with ExitStack() as stack:
            for owner, name in [(ok, '_xjtu_windows_applied'), (ok, 'restart_as_admin'),
                                (process, 'restart_as_admin'), (shortcut, '_write_shortcut'),
                                (shortcut, '_app_command')]:
                stack.enter_context(patch.object(owner, name, getattr(owner, name, None), create=True))
            if 'ok.ui.qt.MainWindow' in sys.modules:
                stack.enter_context(patch.object(sys.modules['ok.ui.qt.MainWindow'], 'restart_as_admin'))
            ok._xjtu_windows_applied = False
            runtime.apply()
            with patch.object(sys, 'frozen', True, create=True):
                self.assertEqual(shortcut._app_command('', {}, ['app', '--post-update', 'stage']), (sys.executable, []))

"""Runtime identity layer: every patch must still reach its ok-script target."""

import contextlib
import ctypes
import logging
import os
import subprocess
import sys
import tempfile
import textwrap
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from src import identity

ROOT = Path(__file__).resolve().parents[1]


class TestSanitizeText(unittest.TestCase):
    def test_rewrites_every_upstream_variant(self):
        cases = {
            'ok-wuthering-waves/src/char/BaseChar.py': 'xjtuww/src/char/BaseChar.py',
            'ok_ww_team_123': 'xjtuww_team_123',
            'OK-WW': 'XJTUWW',
            'ok-script.Win32GdiOverlay': 'xjtuww.Win32GdiOverlay',
            'ok_oldking/ok-script': 'xjtuww/xjtuww',
            'okww 语言': 'xjtuww 语言',
            'okwutheringwaves': 'xjtuww',
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(identity.sanitize_text(source), expected)

    def test_leaves_other_values_untouched(self):
        for value in ('XJTU-WW ok_tasks/BaseChar.py', 'python.exe', '', None, 42, ['ok-ww']):
            self.assertEqual(identity.sanitize_text(value), value)


class TestSanitizingFilter(unittest.TestCase):
    def test_rewrites_interpolated_messages_and_tracebacks(self):
        record = logging.LogRecord('ok', logging.ERROR, 'x.py', 1, 'start %s ok-script', ('ok_ww',), None)
        record.exc_text = 'Traceback: ok-oldking/ok-wuthering-waves ok_ww'
        self.assertTrue(identity._SanitizingFilter().filter(record))
        self.assertEqual(record.getMessage(), 'start xjtuww xjtuww')
        self.assertIsNone(record.args)
        self.assertEqual(record.exc_text, 'Traceback: xjtuww/xjtuww xjtuww')

    def test_keeps_clean_records_as_they_are(self):
        record = logging.LogRecord('ok', logging.INFO, 'x.py', 1, 'plain %s', ('message',), None)
        self.assertTrue(identity._SanitizingFilter().filter(record))
        self.assertEqual(record.msg, 'plain %s')
        self.assertEqual(record.args, ('message',))


class TestLoggingPatches(unittest.TestCase):
    def test_filter_is_installed_once_per_framework_logger(self):
        loggers = [logging.getLogger(name) for name in ('ok', '', 'pyappify')]
        try:
            identity._patch_logging()
            identity._patch_logging()
            for logger in loggers:
                installed = [item for item in logger.filters if isinstance(item, identity._SanitizingFilter)]
                self.assertEqual(len(installed), 1, logger.name)
        finally:
            for logger in loggers:
                logger.filters = [item for item in logger.filters if not isinstance(item, identity._SanitizingFilter)]

    def test_config_logger_defaults_to_our_log_name(self):
        from ok.util import logger as logger_module
        original = logger_module.config_logger
        try:
            patched = identity._patch_logger_file()
            self.assertIs(logger_module.config_logger, patched)
            self.assertEqual(patched.__defaults__[:2], (None, identity.LOG_BASENAME))
            self.assertIs(patched.__defaults__[2], original)
        finally:
            logger_module.config_logger = original


class TestSingletonMarker(unittest.TestCase):
    def test_redirect_rewrites_only_the_upstream_owner_file(self):
        from ok.util import process as ok_process
        real_join, real_gettempdir = os.path.join, tempfile.gettempdir
        seen = {}

        def body():
            seen['marker'] = ok_process.os.path.join(ok_process.tempfile.gettempdir(), 'ok-script-abc.pid')
            seen['other'] = ok_process.os.path.join('C:\\Temp', 'ok-script-abc.txt')
            seen['plain'] = ok_process.os.path.join('C:\\Temp', 'x.txt')
            return 'done'

        self.assertEqual(identity._redirect_owner_files(body), 'done')
        self.assertTrue(seen['marker'].endswith(identity.MUTEX_PREFIX + 'abc.pid'), seen['marker'])
        self.assertEqual(seen['other'], real_join('C:\\Temp', 'ok-script-abc.txt'))
        self.assertEqual(seen['plain'], real_join('C:\\Temp', 'x.txt'))
        self.assertIs(os.path.join, real_join)
        self.assertIs(tempfile.gettempdir, real_gettempdir)
        self.assertIs(ok_process.os.path.join, real_join)


class TestBoundWrapper(unittest.TestCase):
    def test_restores_method_binding_for_assigned_functions(self):
        def greet(self, punctuation):
            return f'{self.name}{punctuation}'

        class Subject:
            name = 'xjtu'

        Subject.greet = identity._BoundWrapper(greet)
        self.assertIs(Subject.greet, greet)
        self.assertEqual(Subject().greet('!'), 'xjtu!')


@unittest.skipUnless(os.name == 'nt', 'Win32 overlay window class')
class TestOverlayWindowClass(unittest.TestCase):
    def test_patch_renames_the_overlay_class(self):
        from ok.ui.overlay import win32_gdi
        original = win32_gdi._window_class_name
        try:
            identity._patch_window_classes()
            self.assertEqual(win32_gdi._window_class_name, identity.OVERLAY_WINDOW_CLASS)
            self.assertTrue(original.startswith('ok-script'), original)
        finally:
            win32_gdi._window_class_name = original


class TestNotifierWindowClass(unittest.TestCase):
    def test_only_the_upstream_prefix_is_rewritten(self):
        rename = identity._rebrand_notifier_class
        self.assertEqual(rename('ok-script.SystemNotifier.123'), 'xjtu.SystemNotifier.123')
        self.assertEqual(rename('ok-script.SystemNotifier'), 'xjtu.SystemNotifier')
        self.assertEqual(rename('Qt661QWindowIcon'), 'Qt661QWindowIcon')
        self.assertEqual(rename('ok-script.Win32GdiOverlay'), 'ok-script.Win32GdiOverlay')
        self.assertEqual(rename(0), 0)

    def test_hooks_rename_at_registration_and_creation_then_restore_the_module(self):
        registered, created = [], []

        class WindowClass:
            def __init__(self, name):
                self.lpszClassName = name

        def RegisterClass(window_class):
            registered.append(window_class.lpszClassName)
            return 1

        def CreateWindow(*args):
            created.append(args[0])
            return 2

        fake = types.SimpleNamespace(RegisterClass=RegisterClass, CreateWindow=CreateWindow)
        hooks = identity._NotifierClassHooks(fake)
        hooks.install()
        try:
            fake.RegisterClass(WindowClass('ok-script.SystemNotifier.7'))
            fake.CreateWindow('ok-script.SystemNotifier.7', 'XJTU-WW', 0)
            fake.CreateWindow('Qt661QWindowIcon', 'other', 0)
            fake.RegisterClass(WindowClass(identity.OVERLAY_WINDOW_CLASS))
        finally:
            hooks.uninstall()
        self.assertEqual(registered, ['xjtu.SystemNotifier.7', identity.OVERLAY_WINDOW_CLASS])
        self.assertEqual(created, ['xjtu.SystemNotifier.7', 'Qt661QWindowIcon'])
        self.assertIs(fake.RegisterClass, RegisterClass)
        self.assertIs(fake.CreateWindow, CreateWindow)
        hooks.uninstall()


@unittest.skipUnless(os.name == 'nt', 'Win32 notifier')
class TestNotifierIdentity(unittest.TestCase):
    def test_init_reapplies_our_app_id_after_the_upstream_thread(self):
        from ok.notification import system as notifier_module
        notifier = notifier_module.WindowsSystemNotifier
        seen = {}

        def upstream_run(self):
            # ok-script's thread applies the id it computed before our wrapper runs.
            seen['thread_app_id'] = self.app_id
            self._ready.set()

        originals = notifier.__init__, notifier.show, notifier._run
        try:
            with patch.object(notifier, '_run', upstream_run), \
                    patch.object(ctypes.windll.shell32, 'SetCurrentProcessExplicitAppUserModelID') as set_app_id:
                identity._patch_notifications()
                instance = notifier('XJTU-WW', None)
                try:
                    self.assertEqual(seen['thread_app_id'], 'ok-script.XJTU-WW')
                    self.assertEqual(instance.app_name, identity.APP_TITLE)
                    self.assertEqual(instance.app_id, identity.NOTIFIER_APP_USER_MODEL_ID)
                    set_app_id.assert_called_once_with(identity.NOTIFIER_APP_USER_MODEL_ID)
                finally:
                    instance.close()
        finally:
            notifier.__init__, notifier.show, notifier._run = originals


class TestScheduledTasks(unittest.TestCase):
    def test_task_xml_names_this_app_as_author(self):
        from ok.util import windows_schedule
        manager_class = windows_schedule.WindowsScheduleManager
        original = manager_class._generate_task_xml
        try:
            identity._patch_scheduled_tasks()
            manager = object.__new__(manager_class)
            xml = manager._generate_task_xml('DailyTask', 0, windows_schedule.TriggerType.DAILY,
                                             description='daily run', task_identifier='src.task.DailyTask')
        finally:
            manager_class._generate_task_xml = original
        start, end = xml.index('<RegistrationInfo>'), xml.index('</RegistrationInfo>')
        registration = xml[start:end]
        self.assertIn(f'<Author>{identity.APP_TITLE}</Author>', registration)
        self.assertNotIn(identity.UPSTREAM_SCHEDULED_TASK_AUTHOR, registration)
        self.assertIn('<Description>daily run</Description>', registration)
        self.assertIn('-t src.task.DailyTask', xml)


class TestImportOrder(unittest.TestCase):
    def test_task_executor_imports_the_patched_config_logger(self):
        # TaskExecutor copies ``config_logger`` by name when it is first imported,
        # which happens after apply(); run that sequence in a clean interpreter.
        code = textwrap.dedent('''
            from src.identity import _patch_logger_file
            patched = _patch_logger_file()
            import ok.task.TaskExecutor as executor
            import ok.util.logger as logger_module
            assert executor.config_logger is patched, 'TaskExecutor kept the upstream config_logger'
            assert executor.config_logger is logger_module.config_logger
            assert executor.config_logger.__defaults__[:2] == (None, 'xjtu-ww')
            print('patched')
        ''')
        env = {**os.environ, 'PYTHONPATH': str(ROOT), 'OK_DISABLE_FILE_LOG': '1', 'ONEDNN_MAX_CPU_ISA': 'AVX2'}
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], cwd=folder, env=env,
                                    capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        self.assertIn('patched', result.stdout)


class TestApply(unittest.TestCase):
    PATCHES = ('_patch_logging', '_patch_logger_file', '_patch_mutex', '_patch_window_classes',
               '_patch_notifications', '_patch_scheduled_tasks', '_patch_log_page', '_export_ok_globals')

    def test_runs_folder_migration_then_every_patch_once(self):
        import ok as ok_package
        calls = []

        def recorder(name):
            def record(*_args):
                calls.append(name)
            return record

        previous = getattr(ok_package, '_xjtu_identity_applied', None)
        ok_package._xjtu_identity_applied = False
        try:
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.object(identity, '_migrate_script_folders', side_effect=recorder('_migrate')))
                for name in self.PATCHES:
                    stack.enter_context(patch.object(identity, name, side_effect=recorder(name)))
                stack.enter_context(patch('src.windows_runtime.apply', side_effect=recorder('windows_runtime.apply')))
                self.assertTrue(identity.apply())
                self.assertFalse(identity.apply())
        finally:
            if previous is None:
                delattr(ok_package, '_xjtu_identity_applied')
            else:
                ok_package._xjtu_identity_applied = previous
        self.assertEqual(calls, ['_migrate', *self.PATCHES, 'windows_runtime.apply'])


if __name__ == '__main__':
    unittest.main()

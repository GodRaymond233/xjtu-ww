"""Windows startup, capture selection and shell links."""

import ctypes
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

logger = logging.getLogger(__name__)
RUNAS_USER = 0x2000
FORCE_NO_LINKTRACK = 0x40000
WGC_STARTUP_FRAME_TIMEOUT = 15.0
_framework_select_capture = None


def select_windows_capture(config, capture_method, hwnd, exit_event=None, selected_method=None):
    from ok.device.capture_methods import update

    methods = config.get('capture_method', [])
    if selected_method != 'WGC_HDR':
        methods = [method for method in methods if method != 'WGC_HDR']
    if methods and selected_method not in methods:
        selected_method = methods[0]
    if selected_method == 'WGC' and hwnd.exists and update.windows_graphics_available():
        # HDR subclasses WGC but uses a different frame pool and colour conversion.
        if isinstance(capture_method, update.WindowsGraphicsCaptureHDRMethod):
            capture_method.close()
            capture_method = None
        try:
            capture_method = update.get_capture(capture_method, update.WindowsGraphicsCaptureMethod, hwnd, exit_event)
            started = capture_method.start_or_stop()
            target = capture_method.capture_target_signature
            if started and capture_method.connected():
                # A successful session need not emit another frame while static.
                validated = getattr(capture_method, '_xjtu_validated_session', None)
                if validated is not None and validated[0] is capture_method.frame_pool and validated[1] == target:
                    return capture_method
                if update._capture_can_produce_frame(capture_method, WGC_STARTUP_FRAME_TIMEOUT):
                    capture_method._xjtu_validated_session = (capture_method.frame_pool, target)
                    logger.info('use WGC capture')
                    return capture_method
        except update.CaptureBusyException:
            # A task's frame request can overlap selection, even with manager
            # selection serialized. Contention is not a failed capture.
            logger.debug('WGC validation deferred because capture is busy')
            return capture_method
        capture_method.close()
        capture_method = None
    if selected_method == 'WGC':
        methods = [method for method in methods if method != 'WGC']
    select = _framework_select_capture or update.update_capture_method
    capture_method = select({**config, 'capture_method': methods}, capture_method, hwnd, exit_event, selected_method)
    if selected_method == 'WGC_HDR' and isinstance(capture_method, update.WindowsGraphicsCaptureHDRMethod):
        from ok.util.gpu_driver_settings import is_windows_hdr_enabled

        if is_windows_hdr_enabled(getattr(hwnd, 'hwnd', None)) is None:
            logger.warning('WGC_HDR was explicitly selected, but Windows HDR is not confirmed active on the game '
                           'display. For an SDR game, select WGC to preserve recognition colours.')
    return capture_method


def install_capture_fixes():
    import ok.device.DeviceManager as device_manager
    import ok.device.capture as capture
    from ok.core import start_controller
    from ok.device import capture_methods
    from ok.device.capture_methods import update
    from src.identity import _BoundWrapper

    global _framework_select_capture
    if _framework_select_capture is not None:
        return
    _framework_select_capture = update.update_capture_method
    original_check_auto_hdr = start_controller.StartController.check_auto_hdr

    def serialize_capture(method):
        def locked(manager, *args, **kwargs):
            # Include ensure_hwnd() in do_start(): it temporarily resets hwnd
            # to zero, which must not race another thread's first-frame probe.
            lock = manager.__dict__.setdefault('_xjtu_capture_lock', threading.RLock())
            with lock:
                return method(manager, *args, **kwargs)
        return _BoundWrapper(locked)

    def check_auto_hdr(controller):
        if (controller.config.get('windows') or {}).get('check_auto_hdr', False):
            try:
                from ok.util import gpu_driver_settings as gpu

                manager = start_controller.og.device_manager
                device = manager.get_preferred_device()
                if device and device.get('device') == 'windows':
                    window = getattr(manager, 'hwnd_window', None)
                    enabled, detail = gpu._windows_hdr_enabled_state(getattr(window, 'hwnd', None))
                    # Missing display information is not evidence of SDR; retain
                    # the framework warning when the display query is inconclusive.
                    if not enabled and 'enabled=False' in detail:
                        path = getattr(window, 'exe_full_path', None) or device.get('full_path')
                        configured = gpu.is_auto_hdr_enabled(path)
                        logger.info('Auto HDR configured: %s; inactive on SDR game display (%s)', configured, detail)
                        return
            except Exception:
                logger.debug('Could not determine game display HDR state', exc_info=True)
        return original_check_auto_hdr(controller)

    # Module exports are plain callables. Class attributes need descriptors
    # because release builds use Cython binding=False.
    for module in (update, capture_methods, capture, device_manager):
        module.update_capture_method = select_windows_capture
    for name in ('do_start', 'use_windows_capture'):
        setattr(device_manager.DeviceManager, name, serialize_capture(getattr(device_manager.DeviceManager, name)))
    start_controller.StartController.check_auto_hdr = _BoundWrapper(check_auto_hdr)


def ensure_admin():
    if ctypes.windll.shell32.IsUserAnAdmin():
        return
    # The manifest normally elevates frozen builds before Python runs.
    if ('runasinvoker' in os.environ.get('__COMPAT_LAYER', '').casefold()
            or '--xjtu-admin-requested' in sys.argv):
        raise PermissionError('XJTU-WW requires administrator privileges. Remove RunAsInvoker compatibility settings.')
    restart_as_admin()


def restart_as_admin():
    if ctypes.windll.shell32.IsUserAnAdmin():
        return
    arguments = sys.argv[1:] if getattr(sys, 'frozen', False) else [str(Path(sys.argv[0]).resolve()), *sys.argv[1:]]
    arguments = [*arguments, '--xjtu-admin-requested']
    result = ctypes.windll.shell32.ShellExecuteW(
        None, 'runas', sys.executable, subprocess.list2cmdline(arguments), os.getcwd(), 1)
    if result <= 32:
        raise OSError(f'Unable to restart XJTU-WW as administrator ({result}).')
    raise SystemExit(0)


def _link_flags(path):
    data = path.read_bytes()
    if len(data) < 76 or data[:4] != b'L\x00\x00\x00':
        raise ValueError(f'Invalid shell link: {path}')
    return int.from_bytes(data[20:24], 'little')


def write_shortcut(path, target, arguments, working_dir, name, icon, run_as_admin):
    """Edit IShellLink in place without Resolve, retaining user arguments and flags."""
    import pythoncom
    from win32com.shell import shell

    path = Path(path)
    pythoncom.CoInitialize()
    try:
        link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                          shell.IID_IShellLink)
        persist = link.QueryInterface(pythoncom.IID_IPersistFile)
        exists = path.exists()
        flags = _link_flags(path) if exists else 0
        if exists:
            persist.Load(str(path))
        old_target = link.GetPath(shell.SLGP_RAWPATH)[0] if exists else ''
        # Explorer may expand an 8.3 component even when the original link is correct.
        target = Path(target).resolve()
        changed = not old_target or Path(os.path.expandvars(old_target)).resolve() != target
        if changed:
            link.SetPath(str(target))
            link.SetWorkingDirectory(str(Path(working_dir).resolve()))
            if not exists:
                link.SetArguments(arguments or '')
                link.SetDescription(name)
                link.SetIconLocation(str(icon or target), 0)
            elif link.GetIconLocation()[0].casefold() == old_target.casefold():
                link.SetIconLocation(str(target), 0)
            persist.Save(str(path), 1)
        current = _link_flags(path)
        updated = current | (flags & RUNAS_USER) | FORCE_NO_LINKTRACK | (RUNAS_USER if run_as_admin else 0)
        if current != updated:
            with path.open('r+b') as output:
                output.seek(20)
                output.write(updated.to_bytes(4, 'little'))
            changed = True
        return changed
    finally:
        pythoncom.CoUninitialize()


def repair_shortcuts(root, directories=None):
    """Repair only links owned by this install, including legacy moved targets."""
    import pythoncom
    from win32com.shell import shell, shellcon

    root = Path(root).resolve()
    target = root / 'xjtu-ww.exe'
    if directories is None:
        directories = [Path(shell.SHGetFolderPath(0, folder, 0, 0)) for folder in
                       (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_PROGRAMS)]
        directories.append(Path(os.environ['APPDATA']) / 'Microsoft/Internet Explorer/Quick Launch/User Pinned/TaskBar')
    changed = []
    pythoncom.CoInitialize()
    try:
        for directory in directories:
            for path in Path(directory).rglob('*.lnk'):
                try:
                    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                                      shell.IID_IShellLink)
                    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path))
                    raw = link.GetPath(shell.SLGP_RAWPATH)[0]
                    if not raw:
                        continue
                    old = Path(os.path.expandvars(raw)).resolve()
                    legacy = (old.name.casefold() == target.name and old.parent.name == 'previous'
                              and old.parent.parent.name.startswith('.xjtu-ww-update-')
                              and old.parent.parent.parent == root.parent
                              and link.GetWorkingDirectory()
                              and Path(link.GetWorkingDirectory()).resolve() == root)
                    if old == target or legacy:
                        if write_shortcut(path, str(target), '', str(root), 'XJTU-WW', str(target), False):
                            changed.append(str(path))
                except (OSError, ValueError, pythoncom.com_error) as error:
                    logger.warning('Could not repair shortcut %s: %s', path, error)
    finally:
        pythoncom.CoUninitialize()
    return changed


def apply():
    import ok
    import pyappify.shortcut as shortcut
    from ok.util import process

    if getattr(ok, '_xjtu_windows_applied', False):
        return
    process.restart_as_admin = restart_as_admin
    # Qt imports this function lazily; the package export serves older adapters.
    ok.restart_as_admin = restart_as_admin
    main_window = sys.modules.get('ok.ui.qt.MainWindow')
    if main_window is not None:
        main_window.restart_as_admin = restart_as_admin
    shortcut._write_shortcut = write_shortcut
    original_command = shortcut._app_command

    def app_command(working_dir, profile, command):
        if getattr(sys, 'frozen', False):
            return sys.executable, []
        return original_command(working_dir, profile, command)

    shortcut._app_command = app_command
    ok._xjtu_windows_applied = True

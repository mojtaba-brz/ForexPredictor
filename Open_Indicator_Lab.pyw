"""Double-click this file to open the desktop application on Windows."""
from pathlib import Path
import os
import subprocess
import sys


_diagnostic_stream = None


def _record(message):
    if _diagnostic_stream is not None:
        from datetime import datetime, timezone
        _diagnostic_stream.write(f"{datetime.now(timezone.utc).isoformat()} {message}\n")
        _diagnostic_stream.flush()


def _enable_diagnostics(project):
    """Keep the file open through native shutdown, including under pythonw.exe."""
    global _diagnostic_stream
    if _diagnostic_stream is not None:
        return
    import faulthandler
    import traceback
    folder = project / "artifacts" / "runtime"
    folder.mkdir(parents=True, exist_ok=True)
    _diagnostic_stream = (folder / f"gui-{os.getpid()}.log").open("a", encoding="utf-8", buffering=1)
    faulthandler.enable(file=_diagnostic_stream, all_threads=True)
    _record(f"START executable={sys.executable} python={sys.version} prefix={sys.prefix}")

    def report_exception(kind, value, trace):
        traceback.print_exception(kind, value, trace, file=_diagnostic_stream)
        _diagnostic_stream.flush()
        if sys.stderr is not None:
            sys.__excepthook__(kind, value, trace)

    sys.excepthook = report_exception


def main():
    project = Path(__file__).resolve().parent
    environment = project / ".venv"
    if environment.is_dir() and Path(sys.prefix).resolve() != environment.resolve():
        candidates = (environment / "Scripts/pythonw.exe", environment / "Scripts/python.exe",
                      environment / "bin/python")
        runtime = next((path for path in candidates if path.is_file()), None)
        if runtime is None:
            raise RuntimeError("The project's .venv is incomplete. Restore its Python environment first.")
        subprocess.Popen([str(runtime), str(Path(__file__).resolve())], cwd=str(project),
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return 0

    os.chdir(project)
    _enable_diagnostics(project)
    sys.path.insert(0, str(project / "src"))
    from indicator_lab.gui import launch
    from PySide6 import __version__ as pyside_version
    _record(f"GUI_IMPORT_COMPLETE PySide6={pyside_version}")
    result = launch()
    _record(f"GUI_EVENT_LOOP_RETURN code={result}")
    return result


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        import traceback
        if _diagnostic_stream is not None:
            traceback.print_exc(file=_diagnostic_stream)
            _diagnostic_stream.flush()
        message = "Indicator Research Lab could not start.\n\n" + str(error)
        if _diagnostic_stream is not None:
            message += "\n\nDetails: " + _diagnostic_stream.name
        if os.name == "nt":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, "Indicator Research Lab", 0x10)
        else:
            print(message, file=sys.stderr)
        raise SystemExit(1)

@echo off
cd /d "%~dp0"
python -B -X utf8 -c "import psutil,pathlib; p=psutil.Process(int(pathlib.Path('watch.pid').read_text(encoding='utf-8-sig'))); args=p.cmdline(); ok=args[-2:]==['monitor.py','watch'] and pathlib.Path(p.cwd()).resolve()==pathlib.Path.cwd(); p.terminate() if ok else exit(1); p.wait(10)"
if errorlevel 1 pause

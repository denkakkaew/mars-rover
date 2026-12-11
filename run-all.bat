@echo off
rem Launch the operator station: the vision detector and the control box bridge,
rem both minimised, then the console.
rem
rem   run-all.bat                          camera at %CAMERA_URL%, or the default below
rem   run-all.bat http://192.168.1.45      camera board's base URL (xiaostream), by IP
rem
rem The default finds the camera by name, http://rover-cam.local (mDNS, firmware/src/
rem xiao_stream.cpp), whatever address the router gave it. Pass an IP only if this
rem network blocks .local names - on Windows, set the network to Private, not Public.
rem The console finds the rover the same way, as ws://rover.local:81/.
rem
rem The detector posts to the console's detection API on 127.0.0.1:8765; it does not mind
rem starting first, and the console shows DETECTOR OFFLINE until its snapshots arrive.
rem Set ROVER_URL beforehand to point the console at tools\fake_rover.py, as with
rem run-console.bat.
rem
rem One screen (step SV.2, docs\single-screen-plan.md): the detector opens no window of its
rem own. It re-serves its annotated video on http://127.0.0.1:8767/stream and the console
rem shows it in its video panel. To stop the detector, restore its minimised window from
rem the taskbar and press Ctrl+C. For the old full-screen detector window, run
rem vision\detect_stream.py by hand without --no-window.
rem
rem The joystick control box (docs\control-box.md) is read by tools\control_box.py on
rem %CONTROL_BOX_COM%, default COM7, which feeds the console on udp 127.0.0.1:8766. Keep
rem your hands off the box while it starts: the first half second measures where the
rem sticks rest. If the box is unplugged it retries every second, so it can be plugged
rem in later. Without the bridge the box does nothing and the CONTROL BOX chip reads OFF.

setlocal

if not "%~1"=="" set "CAMERA_URL=%~1"
if not defined CAMERA_URL set "CAMERA_URL=http://rover-cam.local"
if not defined CONTROL_BOX_COM set "CONTROL_BOX_COM=COM7"

where python >nul 2>nul
if errorlevel 1 (
    echo Python not found on PATH; the vision detector needs it.
    exit /b 1
)

echo Starting vision detector against %CAMERA_URL% ...
rem cmd /k keeps the window open if the detector exits, so its error stays readable.
start "Vision detector" /min cmd /k python "%~dp0vision\detect_stream.py" --url %CAMERA_URL% --no-window --serve 8767

echo Starting control box bridge on %CONTROL_BOX_COM% - hands off the box ...
start "Control box" /min cmd /k python "%~dp0tools\control_box.py" --port %CONTROL_BOX_COM%

echo Starting operator console ...
call "%~dp0run-console.bat"
exit /b %ERRORLEVEL%

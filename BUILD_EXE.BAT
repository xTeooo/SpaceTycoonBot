@echo off
title Kompilacja SpaceTycoonBot EXE
echo.
echo === Kompilacja SpaceTycoonBot do EXE ===
echo.

:: Sprawdź czy pyinstaller jest zainstalowany
py -c "import PyInstaller" if %errorlevel% neq 0 (
    echo.
    echo [INFO] Instalacja PyInstaller...
    pip install pyinstaller
)

:: Czyszczenie poprzednich plików build (Windows commands)
echo.
echo [Czyszczenie poprzednich plików...]
if exist dist (rmdir /s /q dist)
if exist build (rmdir /s /q build)
if exist *.manifest (del /f /q *.manifest)

:: Głowna kompilacja
echo.
echo [Kompilacja głównego pliku bot.py...]
py -m PyInstaller ^
    --name "SpaceTycoonBot" ^
    --icon "MT2RebirthBot-icon-1.ico" ^
    --onefile ^
    --windowed ^
    --noconsole ^
    --add-data "code;code" ^
    --add-data "data;data" ^
    --add-data "images;images" ^
    --add-data "web;web" ^
    --hidden-import easyocr ^
    --hidden-import cv2 ^
    --hidden-import numpy ^
    --hidden-import mss ^
    --hidden-import psutil ^
    --hidden-import flask ^
    --hidden-import PIL ^
    --hidden-import pyautogui ^
    --hidden-import webview ^
    code\bot.py

echo.
echo === Gotowe! ===
echo.
echo Plik EXE został utworzony w folderze: dist\SpaceTycoonBot.exe
echo.
pause

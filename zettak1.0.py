#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ZettaK 1.0 - Optimizador Dinamico para Windows 10 Pro
Diseñado para procesadores Intel Core de 4ta generacion (i5) hasta gama baja (i3 / Pentium / Celeron).

Caracteristicas:
- Interfaz grafica moderna en modo oscuro construida con Tkinter (sin dependencias externas).
- Monitoreo dinamico en tiempo real de CPU, RAM, disco, procesos y servicios.
- Ejecucion en hilos secundarios (la ventana nunca se congela).
- Auto-elevacion a permisos de Administrador en Windows.
- Respaldo automatico de servicios en el Escritorio y opcion de revertir cambios.
- Listo para compilarse como ejecutable portable unico: zettak1.0.exe (via PyInstaller).
"""

from __future__ import annotations

import csv
import ctypes
import datetime
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk
from typing import Any, Callable

IS_WINDOWS = os.name == "nt"
if IS_WINDOWS:
    import winreg


# ------------------------------------------------------------------------------
# CONSTANTES Y RUTAS
# ------------------------------------------------------------------------------
APP_NAME = "zettak1.0"
APP_TITLE = "ZettaK 1.0  |  Optimizador Windows 10 Pro"

if getattr(sys, "frozen", False):
    SCRIPT_DIR = Path(sys.executable).resolve().parent
else:
    SCRIPT_DIR = Path(__file__).resolve().parent

TIMESTAMP = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
LOG_FILE = SCRIPT_DIR / f"{APP_NAME}_{TIMESTAMP}.log"
BACKUP_DIR = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop" / "Backup_ZettaK_1.0"
SERVICES_BACKUP_FILE = BACKUP_DIR / "servicios_respaldo.csv"

HIGH_PERF_GUID = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
BALANCED_GUID = "381b4222-f694-41f0-9685-ff5bb260df2e"

# Paleta de colores oscura moderna
BG_ROOT = "#0B1120"
BG_CARD = "#111A2E"
BG_CARD_ALT = "#162238"
BG_INPUT = "#0E1729"
BORDER = "#24344D"
ACCENT = "#00D1B2"
ACCENT_HOVER = "#00B89C"
BLUE = "#38BDF8"
BLUE_HOVER = "#0EA5E9"
AMBER = "#F59E0B"
RED = "#EF4444"
RED_HOVER = "#DC2626"
TEXT_MAIN = "#E2E8F0"
TEXT_MUTED = "#94A3B8"
TEXT_DARK = "#071019"

BASE_SERVICES: list[tuple[str, str, str]] = [
    ("DiagTrack", "disabled", "Telemetria y experiencias de usuario conectado"),
    ("dmwappushservice", "disabled", "Enrutamiento de mensajes push WAP (telemetria)"),
    ("WerSvc", "demand", "Informe de errores de Windows"),
    ("PcaSvc", "demand", "Asistente de compatibilidad de programas"),
    ("MapsBroker", "disabled", "Administrador de mapas descargados"),
    ("lfsvc", "demand", "Servicio de geolocalizacion"),
    ("RetailDemo", "disabled", "Servicio de demostracion comercial"),
    ("Fax", "disabled", "Servicio de Fax"),
    ("RemoteRegistry", "disabled", "Registro remoto (seguridad y rendimiento)"),
    ("WMPNetworkSvc", "demand", "Uso compartido en red de Windows Media Player"),
    ("wisvc", "demand", "Servicio Windows Insider"),
    ("PhoneSvc", "demand", "Servicio telefonico"),
    ("TrkWks", "demand", "Cliente de seguimiento de vinculos distribuidos"),
    ("SCardSvr", "demand", "Tarjeta inteligente (Smart Card)"),
    ("SEMgrSvc", "demand", "Administrador de pagos y NFC"),
    ("WalletService", "demand", "Servicio de Cartera de Microsoft"),
    ("icssvc", "demand", "Zona con cobertura inalambrica movil"),
    ("WpcMonSvc", "demand", "Control parental de Windows"),
]

OPTIONAL_SERVICES: dict[str, list[tuple[str, str, str]]] = {
    "xbox": [
        ("XblAuthManager", "demand", "Administrador de autenticacion de Xbox Live"),
        ("XblGameSave", "demand", "Guardado en la nube de Xbox Live"),
        ("XboxNetApiSvc", "demand", "Servicio de red de Xbox Live"),
        ("XboxGipSvc", "demand", "Servicio de accesorios Xbox"),
    ],
    "sysmain": [
        ("SysMain", "disabled", "Superfetch/SysMain (clave en HDD o poca RAM)"),
    ],
    "search": [
        ("WSearch", "disabled", "Indexacion de Windows Search"),
    ],
    "print": [
        ("Spooler", "demand", "Cola de impresion"),
    ],
}


# ------------------------------------------------------------------------------
# UTILIDADES DEL SISTEMA
# ------------------------------------------------------------------------------
def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate_if_needed() -> None:
    if not IS_WINDOWS or is_admin():
        return
    if getattr(sys, "frozen", False):
        exe = sys.executable
        params = ""
    else:
        exe = sys.executable
        params = f'"{Path(__file__).resolve()}"'
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    if ret > 32:
        sys.exit(0)


def write_log_file(message: str, level: str = "INFO") -> None:
    line = f"[{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [{level}] {message}\n"
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass


def run_cmd(args: list[str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    creation_flags = 0x08000000 if IS_WINDOWS else 0  # CREATE_NO_WINDOW
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        creationflags=creation_flags,
    )


def run_ps(command: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return run_cmd(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        timeout=timeout,
    )


def set_reg_value(hive: int, subkey: str, name: str, value: Any, reg_type: int) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        with winreg.CreateKeyEx(hive, subkey, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, reg_type, value)
        write_log_file(f"Registro: {subkey} -> {name} = {value}")
        return True
    except OSError as exc:
        write_log_file(f"Error registro ({subkey} -> {name}): {exc}", "WARN")
        return False


# ------------------------------------------------------------------------------
# MOTOR DE OPTIMIZACION (SEGURO PARA HILOS)
# ------------------------------------------------------------------------------
class OptimizerEngine:
    def __init__(self, emit: Callable[[str, str], None], progress: Callable[[float, str], None]):
        self.emit = emit
        self.progress = progress

    def log(self, text: str, tag: str = "info") -> None:
        write_log_file(text, tag.upper())
        self.emit(text, tag)

    def detect_has_hdd(self) -> bool:
        if not IS_WINDOWS:
            return False
        res = run_ps("(Get-PhysicalDisk -ErrorAction SilentlyContinue | Where-Object { $_.MediaType -eq 'HDD' }).Count")
        try:
            return int(res.stdout.strip() or "0") > 0
        except ValueError:
            return False

    def detect_is_laptop(self) -> bool:
        if not IS_WINDOWS:
            return False
        res = run_ps("(Get-CimInstance -ClassName Win32_Battery -ErrorAction SilentlyContinue | Measure-Object).Count")
        try:
            return int(res.stdout.strip() or "0") > 0
        except ValueError:
            return False

    def create_restore_point(self) -> bool:
        if not IS_WINDOWS:
            self.log("Modo vista previa: la creacion de puntos de restauracion requiere Windows.", "warn")
            return False
        self.log("Creando punto de restauracion del sistema...", "info")
        set_reg_value(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore",
            "SystemRestorePointCreationFrequency",
            0,
            winreg.REG_DWORD,
        )
        ps = (
            "Enable-ComputerRestore -Drive \"$env:SystemDrive\\\" -ErrorAction SilentlyContinue; "
            f"Checkpoint-Computer -Description 'ZettaK_1.0_{TIMESTAMP}' "
            "-RestorePointType 'MODIFY_SETTINGS' -ErrorAction Stop"
        )
        res = run_ps(ps, timeout=180)
        if res.returncode == 0:
            self.log("Punto de restauracion creado correctamente.", "ok")
            return True
        self.log(f"No se pudo crear el punto de restauracion: {res.stderr.strip() or 'Error desconocido'}", "warn")
        return False

    def backup_services(self) -> None:
        if not IS_WINDOWS:
            return
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        if SERVICES_BACKUP_FILE.exists():
            self.log(f"Respaldo existente conservado en: {SERVICES_BACKUP_FILE}", "muted")
            return

        all_names = [s[0] for s in BASE_SERVICES]
        for grp in OPTIONAL_SERVICES.values():
            all_names.extend([s[0] for s in grp])

        names_ps = ",".join(f"'{n}'" for n in all_names)
        ps = (
            f"@({names_ps}) | ForEach-Object {{ "
            "$svc = Get-Service -Name $_ -ErrorAction SilentlyContinue; "
            "if ($svc) { "
            "$sm = (Get-CimInstance Win32_Service -Filter \"Name='$($svc.Name)'\" -ErrorAction SilentlyContinue).StartMode; "
            "\"$($svc.Name),$sm,$($svc.Status)\" "
            "} }"
        )
        res = run_ps(ps)
        rows = [
            [p.strip() for p in line.split(",")]
            for line in res.stdout.splitlines()
            if len(line.split(",")) == 3
        ]
        with SERVICES_BACKUP_FILE.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["Name", "StartMode", "Status"])
            writer.writerows(rows)
        self.log(f"Respaldo de servicios guardado en: {SERVICES_BACKUP_FILE}", "ok")

    def optimize_services(self, opts: dict[str, bool]) -> None:
        if not IS_WINDOWS:
            self.log("[Vista previa] Optimizacion de servicios simulada.", "muted")
            return
        self.log("Iniciando reduccion de servicios en segundo plano...", "title")
        self.backup_services()

        to_apply = list(BASE_SERVICES)
        if opts.get("xbox", True):
            to_apply.extend(OPTIONAL_SERVICES["xbox"])
        if opts.get("sysmain", False):
            to_apply.extend(OPTIONAL_SERVICES["sysmain"])
        if opts.get("search", False):
            to_apply.extend(OPTIONAL_SERVICES["search"])
        if opts.get("print", False):
            to_apply.extend(OPTIONAL_SERVICES["print"])

        adjusted = 0
        for name, mode, desc in to_apply:
            if mode == "disabled":
                run_cmd(["sc", "stop", name])
            res = run_cmd(["sc", "config", name, f"start= {mode}"])
            if res.returncode == 0:
                adjusted += 1
                lbl = "Deshabilitado" if mode == "disabled" else "Manual"
                self.log(f"  {name} -> {lbl} ({desc})", "ok")
            else:
                write_log_file(f"No se pudo ajustar {name}: {res.stdout.strip()}", "WARN")
        self.log(f"Servicios optimizados: {adjusted} ajustados.", "ok")

    def optimize_visuals(self) -> None:
        if not IS_WINDOWS:
            self.log("[Vista previa] Efectos visuales simulados.", "muted")
            return
        self.log("Deshabilitando efectos visuales pesados y transparencias...", "title")
        hkcu = winreg.HKEY_CURRENT_USER
        hklm = winreg.HKEY_LOCAL_MACHINE

        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects", "VisualFXSetting", 2, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Control Panel\Desktop", "FontSmoothing", "2", winreg.REG_SZ)
        set_reg_value(hkcu, r"Control Panel\Desktop", "MenuShowDelay", "0", winreg.REG_SZ)
        set_reg_value(hkcu, r"Control Panel\Desktop", "DragFullWindows", "0", winreg.REG_SZ)
        set_reg_value(hkcu, r"Control Panel\Desktop\WindowMetrics", "MinAnimate", "0", winreg.REG_SZ)
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 0, winreg.REG_DWORD)

        adv = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
        set_reg_value(hkcu, adv, "TaskbarAnimations", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, adv, "ListviewAlphaSelect", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, adv, "ListviewShadow", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, adv, "IconsOnly", 0, winreg.REG_DWORD)

        search = r"Software\Microsoft\Windows\CurrentVersion\Search"
        set_reg_value(hkcu, search, "BingSearchEnabled", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, search, "CortanaConsent", 0, winreg.REG_DWORD)
        set_reg_value(hklm, r"SOFTWARE\Policies\Microsoft\Windows\Windows Search", "AllowCortana", 0, winreg.REG_DWORD)

        set_reg_value(hkcu, r"Control Panel\Desktop", "WaitToKillAppTimeout", "4000", winreg.REG_SZ)
        set_reg_value(hkcu, r"Control Panel\Desktop", "HungAppTimeout", "3000", winreg.REG_SZ)
        set_reg_value(hkcu, r"Control Panel\Desktop", "AutoEndTasks", "1", winreg.REG_SZ)

        self.log("Interfaz optimizada (fuentes suaves conservadas).", "ok")

    def optimize_telemetry(self) -> None:
        if not IS_WINDOWS:
            self.log("[Vista previa] Telemetria y Game DVR simulados.", "muted")
            return
        self.log("Deshabilitando telemetria, apps en 2do plano y Game DVR...", "title")
        hkcu = winreg.HKEY_CURRENT_USER
        hklm = winreg.HKEY_LOCAL_MACHINE

        set_reg_value(hklm, r"SOFTWARE\Policies\Microsoft\Windows\DataCollection", "AllowTelemetry", 0, winreg.REG_DWORD)
        set_reg_value(hklm, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\DataCollection", "AllowTelemetry", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled", 1, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\Search", "BackgroundAppGlobalToggle", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, r"System\GameConfigStore", "GameDVR_Enabled", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 0, winreg.REG_DWORD)
        set_reg_value(hklm, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR", 0, winreg.REG_DWORD)

        cdm = r"Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
        for key_name in (
            "SubscribedContent-338388Enabled",
            "SubscribedContent-338389Enabled",
            "SubscribedContent-353694Enabled",
            "SystemPaneSuggestionsEnabled",
            "SilentInstalledAppsEnabled",
        ):
            set_reg_value(hkcu, cdm, key_name, 0, winreg.REG_DWORD)
        set_reg_value(hklm, r"SOFTWARE\Policies\Microsoft\Windows\CloudContent", "DisableWindowsConsumerFeatures", 1, winreg.REG_DWORD)
        set_reg_value(hklm, r"SOFTWARE\Policies\Microsoft\Windows\DeliveryOptimization", "DODownloadMode", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Software\Microsoft\Siuf\Rules", "NumberOfSIUFInPeriod", 0, winreg.REG_DWORD)
        set_reg_value(hklm, r"SOFTWARE\Microsoft\Windows\Windows Error Reporting", "Disabled", 1, winreg.REG_DWORD)

        tasks = [
            r"\Microsoft\Windows\Application Experience\Microsoft Compatibility Appraiser",
            r"\Microsoft\Windows\Application Experience\ProgramDataUpdater",
            r"\Microsoft\Windows\Application Experience\StartupAppTask",
            r"\Microsoft\Windows\Autochk\Proxy",
            r"\Microsoft\Windows\Customer Experience Improvement Program\Consolidator",
            r"\Microsoft\Windows\Customer Experience Improvement Program\UsbCeip",
            r"\Microsoft\Windows\DiskDiagnostic\Microsoft-Windows-DiskDiagnosticDataCollector",
            r"\Microsoft\Windows\Feedback\Siuf\DmClient",
            r"\Microsoft\Windows\Feedback\Siuf\DmClientOnScenarioDownload",
            r"\Microsoft\Windows\Windows Error Reporting\QueueReporting",
        ]
        disabled_tasks = 0
        for task in tasks:
            res = run_cmd(["schtasks", "/Change", "/TN", task, "/Disable"])
            if res.returncode == 0:
                disabled_tasks += 1
        self.log(f"Telemetria desactivada y {disabled_tasks} tareas programadas detenidas.", "ok")

    def optimize_power(self, force_high_perf: bool = False) -> None:
        if not IS_WINDOWS:
            self.log("[Vista previa] Plan de energia simulado.", "muted")
            return
        self.log("Optimizando plan de energia y gestion de CPU...", "title")
        if self.detect_is_laptop() and not force_high_perf:
            run_cmd(["powercfg", "/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PROCTHROTTLEMAX", "100"])
            run_cmd(["powercfg", "/setactive", "SCHEME_CURRENT"])
            self.log("Laptop detectada: se cuida bateria y se asegura CPU al 100% con cargador.", "info")
            return

        list_res = run_cmd(["powercfg", "/list"])
        if HIGH_PERF_GUID not in list_res.stdout.lower():
            run_cmd(["powercfg", "-duplicatescheme", HIGH_PERF_GUID])
        run_cmd(["powercfg", "/setactive", HIGH_PERF_GUID])
        run_cmd(["powercfg", "/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PROCTHROTTLEMIN", "50"])
        run_cmd(["powercfg", "/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PROCTHROTTLEMAX", "100"])
        run_cmd(["powercfg", "/setactive", "SCHEME_CURRENT"])
        self.log("Plan 'Alto rendimiento' activado (CPU 50% min / 100% max con corriente).", "ok")

    def cleanup_temp(self, empty_bin: bool = False) -> None:
        if not IS_WINDOWS:
            self.log("[Vista previa] Limpieza temporal simulada.", "muted")
            return
        self.log("Limpiando archivos temporales y cache DNS...", "title")
        temp_dirs = [
            Path(tempfile.gettempdir()),
            Path(os.environ.get("WINDIR", r"C:\Windows")) / "Temp",
        ]
        deleted = 0
        freed_bytes = 0
        for folder in temp_dirs:
            if not folder.exists():
                continue
            for entry in folder.iterdir():
                try:
                    if entry.is_file() or entry.is_symlink():
                        freed_bytes += entry.stat().st_size
                        entry.unlink()
                        deleted += 1
                    elif entry.is_dir():
                        dir_size = sum(f.stat().st_size for f in entry.rglob("*") if f.is_file())
                        shutil.rmtree(entry)
                        freed_bytes += dir_size
                        deleted += 1
                except OSError:
                    continue
        freed_mb = round(freed_bytes / (1024 * 1024), 2)
        self.log(f"Eliminados {deleted} elementos temporales ({freed_mb} MB liberados).", "ok")

        run_cmd(["ipconfig", "/flushdns"])
        self.log("Cache DNS vaciada.", "ok")

        if empty_bin:
            res = run_ps("Clear-RecycleBin -Force -ErrorAction Stop")
            if res.returncode == 0:
                self.log("Papelera de reciclaje vaciada.", "ok")
            else:
                self.log("La papelera ya estaba vacia o no pudo vaciarse.", "muted")

    def restore_defaults(self) -> None:
        if not IS_WINDOWS:
            self.log("[Vista previa] Reversion de cambios simulada.", "muted")
            return
        self.log("Revirtiendo cambios a los valores anteriores...", "title")
        if SERVICES_BACKUP_FILE.exists():
            mode_map = {"Auto": "auto", "Automatic": "auto", "Manual": "demand", "Disabled": "disabled"}
            restored = 0
            with SERVICES_BACKUP_FILE.open("r", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    name = row["Name"].strip()
                    sc_mode = mode_map.get(row["StartMode"].strip(), "demand")
                    if run_cmd(["sc", "config", name, f"start= {sc_mode}"]).returncode == 0:
                        if row["Status"].strip() == "Running":
                            run_cmd(["sc", "start", name])
                        restored += 1
            self.log(f"Servicios restaurados desde respaldo: {restored}.", "ok")
        else:
            self.log("No se encontro respaldo previo de servicios.", "warn")

        hkcu = winreg.HKEY_CURRENT_USER
        hklm = winreg.HKEY_LOCAL_MACHINE
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects", "VisualFXSetting", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", 1, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "TaskbarAnimations", 1, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Control Panel\Desktop", "DragFullWindows", "1", winreg.REG_SZ)
        set_reg_value(hkcu, r"Control Panel\Desktop\WindowMetrics", "MinAnimate", "1", winreg.REG_SZ)
        set_reg_value(hkcu, r"Control Panel\Desktop", "AutoEndTasks", "0", winreg.REG_SZ)
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled", 0, winreg.REG_DWORD)
        set_reg_value(hkcu, r"System\GameConfigStore", "GameDVR_Enabled", 1, winreg.REG_DWORD)
        set_reg_value(hkcu, r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 1, winreg.REG_DWORD)
        set_reg_value(hklm, r"SOFTWARE\Policies\Microsoft\Windows\GameDVR", "AllowGameDVR", 1, winreg.REG_DWORD)
        run_cmd(["powercfg", "/setactive", BALANCED_GUID])
        self.log("Ajustes visuales, energia y apps restaurados. Reinicia el equipo.", "ok")


# ------------------------------------------------------------------------------
# INTERFAZ GRAFICA DINAMICA (TKINTER)
# ------------------------------------------------------------------------------
class SplashScreen(tk.Toplevel):
    def __init__(self, master: tk.Tk, on_finish: Callable[[], None], duration_ms: int = 2600) -> None:
        super().__init__(master)
        self.on_finish = on_finish
        self.duration_ms = duration_ms
        self.progress_val = 0

        self.overrideredirect(True)
        self.configure(bg=BG_CARD, highlightthickness=2, highlightbackground=ACCENT)
        self.attributes("-topmost", True)

        w, h = 520, 260
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

        # Logo principal
        brand = tk.Frame(self, bg=BG_CARD)
        brand.pack(pady=(34, 8))
        tk.Label(brand, text="ZETTAK", font=("Segoe UI", 28, "bold"), fg=ACCENT, bg=BG_CARD).pack(side="left")
        tk.Label(brand, text=" 1.0", font=("Segoe UI", 28, "bold"), fg=TEXT_MAIN, bg=BG_CARD).pack(side="left")

        # Mensaje solicitado de bienvenida
        tk.Label(
            self,
            text="Gracias por usar zettak1.0",
            font=("Segoe UI", 13, "bold"),
            fg=TEXT_MAIN,
            bg=BG_CARD,
        ).pack(pady=(4, 2))
        tk.Label(
            self,
            text="Potenciador para PC gama bajas",
            font=("Segoe UI", 11),
            fg=BLUE,
            bg=BG_CARD,
        ).pack(pady=(0, 20))

        # Barra de carga animada
        self.bar_canvas = tk.Canvas(self, width=380, height=8, bg=BG_INPUT, highlightthickness=0)
        self.bar_canvas.pack()
        self.lbl_loading = tk.Label(
            self,
            text="Iniciando módulos del sistema...",
            font=("Segoe UI", 8),
            fg=TEXT_MUTED,
            bg=BG_CARD,
        )
        self.lbl_loading.pack(pady=(10, 0))

        self._step()

    def _step(self) -> None:
        self.progress_val += 4
        pct = min(100, self.progress_val)
        fill_w = int(380 * pct / 100)
        self.bar_canvas.delete("all")
        self.bar_canvas.create_rectangle(0, 0, fill_w, 8, fill=ACCENT, outline="")

        if pct < 40:
            self.lbl_loading.configure(text="Iniciando zettak1.0...")
        elif pct < 75:
            self.lbl_loading.configure(text="Preparando panel de optimización...")
        elif pct < 100:
            self.lbl_loading.configure(text="Listo para potenciar tu PC...")

        if pct >= 100:
            self.after(220, self._close_and_continue)
        else:
            interval = max(20, self.duration_ms // 25)
            self.after(interval, self._step)

    def _close_and_continue(self) -> None:
        self.destroy()
        self.on_finish()


class ZettaKApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("980x660")
        self.minsize(880, 600)
        self.configure(bg=BG_ROOT)

        self.ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.busy = False
        self.polling_stats = True

        self.engine = OptimizerEngine(
            emit=lambda txt, tag: self.ui_queue.put(("log", (txt, tag))),
            progress=lambda pct, txt: self.ui_queue.put(("progress", (pct, txt))),
        )

        # Variables de modulos
        self.var_restore_point = tk.BooleanVar(value=True)
        self.var_services = tk.BooleanVar(value=True)
        self.var_xbox = tk.BooleanVar(value=True)
        self.var_sysmain = tk.BooleanVar(value=False)
        self.var_search = tk.BooleanVar(value=False)
        self.var_print = tk.BooleanVar(value=False)
        self.var_visuals = tk.BooleanVar(value=True)
        self.var_telemetry = tk.BooleanVar(value=True)
        self.var_power = tk.BooleanVar(value=True)
        self.var_force_hp = tk.BooleanVar(value=False)
        self.var_cleanup = tk.BooleanVar(value=True)
        self.var_empty_bin = tk.BooleanVar(value=False)

        self._setup_styles()
        self._build_header()
        self._build_tabs()
        self._build_footer()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._process_queue)
        self.after(400, self._refresh_metrics_async)

        admin_txt = "Administrador" if is_admin() else ("Usuario estandar" if IS_WINDOWS else "Vista previa (no Windows)")
        self._append_log(f"Bienvenido a ZettaK 1.0  |  Estado: {admin_txt}", "title")
        if IS_WINDOWS and not is_admin():
            self._append_log("ADVERTENCIA: Ejecuta como Administrador para aplicar los cambios correctamente.", "warn")

    def _setup_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure("TNotebook", background=BG_ROOT, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=BG_CARD,
            foreground=TEXT_MUTED,
            padding=(18, 10),
            font=("Segoe UI", 10, "bold"),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", BG_CARD_ALT)],
            foreground=[("selected", ACCENT)],
        )

        style.configure(
            "Treeview",
            background=BG_INPUT,
            foreground=TEXT_MAIN,
            fieldbackground=BG_INPUT,
            rowheight=26,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=BG_CARD_ALT,
            foreground=BLUE,
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
        )
        style.map("Treeview", background=[("selected", "#1E3A5F")], foreground=[("selected", "#FFFFFF")])

        style.configure(
            "Zetta.Horizontal.TProgressbar",
            troughcolor=BG_INPUT,
            background=ACCENT,
            bordercolor=BG_INPUT,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=10,
        )

    def _build_header(self) -> None:
        header = tk.Frame(self, bg=BG_CARD, height=68, highlightthickness=1, highlightbackground=BORDER)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        left = tk.Frame(header, bg=BG_CARD)
        left.pack(side="left", padx=22, pady=10)

        tk.Label(
            left, text="ZETTAK", font=("Segoe UI", 18, "bold"), fg=ACCENT, bg=BG_CARD
        ).pack(side="left")
        tk.Label(
            left, text=" 1.0", font=("Segoe UI", 18, "bold"), fg=TEXT_MAIN, bg=BG_CARD
        ).pack(side="left")
        tk.Label(
            left,
            text="   |   Optimizador Windows 10 Pro · Intel Core 4ta Gen & Gama Baja",
            font=("Segoe UI", 9),
            fg=TEXT_MUTED,
            bg=BG_CARD,
        ).pack(side="left", pady=(4, 0))

        badge_color = "#064E3B" if is_admin() else "#451A03"
        badge_fg = ACCENT if is_admin() else AMBER
        badge_text = "ADMIN ACTIVO" if is_admin() else ("SIN ADMIN" if IS_WINDOWS else "MODO PREVIEW")
        badge = tk.Label(
            header,
            text=badge_text,
            font=("Segoe UI", 8, "bold"),
            fg=badge_fg,
            bg=badge_color,
            padx=12,
            pady=5,
        )
        badge.pack(side="right", padx=22)

    def _build_tabs(self) -> None:
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=16, pady=(12, 8))

        self.tab_home = tk.Frame(self.notebook, bg=BG_ROOT)
        self.tab_modules = tk.Frame(self.notebook, bg=BG_ROOT)
        self.tab_diag = tk.Frame(self.notebook, bg=BG_ROOT)

        self.notebook.add(self.tab_home, text="  Panel Principal  ")
        self.notebook.add(self.tab_modules, text="  Módulos y Ajustes  ")
        self.notebook.add(self.tab_diag, text="  Diagnóstico y Procesos  ")

        self._build_home_tab()
        self._build_modules_tab()
        self._build_diag_tab()

    def _make_stat_card(self, parent: tk.Frame, title: str) -> tuple[tk.Label, tk.Label, tk.Canvas]:
        card = tk.Frame(parent, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=14, pady=12)
        card.pack(side="left", fill="both", expand=True, padx=5)

        tk.Label(card, text=title.upper(), font=("Segoe UI", 8, "bold"), fg=TEXT_MUTED, bg=BG_CARD).pack(anchor="w")
        val_lbl = tk.Label(card, text="—", font=("Segoe UI", 16, "bold"), fg=TEXT_MAIN, bg=BG_CARD)
        val_lbl.pack(anchor="w", pady=(4, 1))
        sub_lbl = tk.Label(card, text="Leyendo...", font=("Segoe UI", 8), fg=BLUE, bg=BG_CARD)
        sub_lbl.pack(anchor="w")

        bar = tk.Canvas(card, height=6, bg=BG_INPUT, highlightthickness=0)
        bar.pack(fill="x", pady=(8, 0))
        return val_lbl, sub_lbl, bar

    def _draw_bar(self, canvas: tk.Canvas, percent: float, color: str) -> None:
        canvas.update_idletasks()
        w = max(canvas.winfo_width(), 100)
        canvas.delete("all")
        fill_w = int(w * max(0.0, min(100.0, percent)) / 100.0)
        canvas.create_rectangle(0, 0, fill_w, 6, fill=color, outline="")

    def _make_button(
        self,
        parent: tk.Widget,
        text: str,
        cmd: Callable[[], None],
        bg: str,
        fg: str = "#FFFFFF",
        hover_bg: str | None = None,
        width: int | None = None,
    ) -> tk.Button:
        btn = tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=bg,
            fg=fg,
            activebackground=hover_bg or bg,
            activeforeground=fg,
            relief="flat",
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
            padx=16,
            pady=10,
            bd=0,
        )
        if width:
            btn.configure(width=width)
        if hover_bg:
            btn.bind("<Enter>", lambda _e: btn.configure(bg=hover_bg))
            btn.bind("<Leave>", lambda _e: btn.configure(bg=bg))
        return btn

    def _build_home_tab(self) -> None:
        # Fila de tarjetas de metricas
        stats_row = tk.Frame(self.tab_home, bg=BG_ROOT)
        stats_row.pack(fill="x", pady=(10, 8))

        self.lbl_cpu_val, self.lbl_cpu_sub, self.bar_cpu = self._make_stat_card(stats_row, "Uso de CPU")
        self.lbl_ram_val, self.lbl_ram_sub, self.bar_ram = self._make_stat_card(stats_row, "Memoria RAM")
        self.lbl_disk_val, self.lbl_disk_sub, self.bar_disk = self._make_stat_card(stats_row, "Almacenamiento")
        self.lbl_proc_val, self.lbl_proc_sub, self.bar_proc = self._make_stat_card(stats_row, "Procesos Activos")

        # Fila de acciones principales
        act_card = tk.Frame(self.tab_home, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=18, pady=16)
        act_card.pack(fill="x", padx=5, pady=6)

        tk.Label(
            act_card,
            text="Acciones rápidas",
            font=("Segoe UI", 11, "bold"),
            fg=TEXT_MAIN,
            bg=BG_CARD,
        ).pack(anchor="w")
        tk.Label(
            act_card,
            text="Reduce procesos innecesarios, telemetría y efectos visuales sin afectar Windows Update ni tu red.",
            font=("Segoe UI", 9),
            fg=TEXT_MUTED,
            bg=BG_CARD,
        ).pack(anchor="w", pady=(2, 12))

        btns = tk.Frame(act_card, bg=BG_CARD)
        btns.pack(fill="x")

        self.btn_quick_opt = self._make_button(
            btns,
            "⚡  Optimización Completa Segura",
            self._run_full_optimization,
            bg=ACCENT,
            fg=TEXT_DARK,
            hover_bg=ACCENT_HOVER,
        )
        self.btn_quick_opt.pack(side="left", padx=(0, 10))

        self.btn_restore_pt = self._make_button(
            btns,
            "Punto de Restauración",
            self._run_restore_point_only,
            bg=BG_CARD_ALT,
            fg=TEXT_MAIN,
            hover_bg="#22324F",
        )
        self.btn_restore_pt.pack(side="left", padx=(0, 10))

        self.btn_revert = self._make_button(
            btns,
            "Revertir Cambios",
            self._run_revert,
            bg="#3B1219",
            fg="#FCA5A5",
            hover_bg=RED_HOVER,
        )
        self.btn_revert.pack(side="right")

        # Consola en vivo
        log_card = tk.Frame(self.tab_home, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=14, pady=10)
        log_card.pack(fill="both", expand=True, padx=5, pady=(6, 4))

        top_log = tk.Frame(log_card, bg=BG_CARD)
        top_log.pack(fill="x", pady=(0, 6))
        tk.Label(top_log, text="REGISTRO EN VIVO", font=("Segoe UI", 8, "bold"), fg=TEXT_MUTED, bg=BG_CARD).pack(side="left")

        clear_btn = tk.Button(
            top_log,
            text="Limpiar consola",
            command=self._clear_log,
            bg=BG_CARD,
            fg=BLUE,
            relief="flat",
            font=("Segoe UI", 8),
            cursor="hand2",
            bd=0,
        )
        clear_btn.pack(side="right")

        self.log_box = scrolledtext.ScrolledText(
            log_card,
            bg=BG_INPUT,
            fg=TEXT_MAIN,
            insertbackground=TEXT_MAIN,
            relief="flat",
            font=("Consolas", 9),
            wrap="word",
            state="disabled",
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.tag_config("ok", foreground=ACCENT)
        self.log_box.tag_config("warn", foreground=AMBER)
        self.log_box.tag_config("error", foreground="#F87171")
        self.log_box.tag_config("title", foreground=BLUE, font=("Consolas", 9, "bold"))
        self.log_box.tag_config("muted", foreground=TEXT_MUTED)
        self.log_box.tag_config("info", foreground=TEXT_MAIN)

    def _check_item(self, parent: tk.Widget, text: str, var: tk.BooleanVar, note: str = "") -> None:
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill="x", pady=3)
        cb = tk.Checkbutton(
            row,
            text=text,
            variable=var,
            bg=BG_CARD,
            fg=TEXT_MAIN,
            selectcolor=BG_INPUT,
            activebackground=BG_CARD,
            activeforeground=ACCENT,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
            bd=0,
            highlightthickness=0,
        )
        cb.pack(anchor="w")
        if note:
            tk.Label(row, text=f"     {note}", font=("Segoe UI", 8), fg=TEXT_MUTED, bg=BG_CARD).pack(anchor="w")

    def _build_modules_tab(self) -> None:
        container = tk.Frame(self.tab_modules, bg=BG_ROOT)
        container.pack(fill="both", expand=True, padx=5, pady=10)

        left_col = tk.Frame(container, bg=BG_ROOT)
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 6))
        right_col = tk.Frame(container, bg=BG_ROOT)
        right_col.pack(side="left", fill="both", expand=True, padx=(6, 0))

        # Tarjeta Servicios
        c_svc = tk.Frame(left_col, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=16, pady=14)
        c_svc.pack(fill="x", pady=(0, 10))
        tk.Label(c_svc, text="Servicios en Segundo Plano", font=("Segoe UI", 10, "bold"), fg=ACCENT, bg=BG_CARD).pack(anchor="w", pady=(0, 6))
        self._check_item(c_svc, "Reducir servicios innecesarios base", self.var_services, "Telemetria, Fax, Mapas, RemoteRegistry, Demo, etc.")
        self._check_item(c_svc, "Servicios Xbox Live / Game Pass a Manual", self.var_xbox, "Ahorra RAM si no usas apps de Xbox.")
        self._check_item(c_svc, "Deshabilitar SysMain (Superfetch)", self.var_sysmain, "Muy recomendado en discos mecanicos HDD o 4-8 GB RAM.")
        self._check_item(c_svc, "Deshabilitar Windows Search (indexacion)", self.var_search, "Evita picos de CPU/disco en segundo plano.")
        self._check_item(c_svc, "Cola de impresion (Spooler) a Manual", self.var_print, "Activalo solo si NO usas impresora.")

        # Tarjeta Energia
        c_pwr = tk.Frame(left_col, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=16, pady=14)
        c_pwr.pack(fill="x")
        tk.Label(c_pwr, text="Energía y Procesador", font=("Segoe UI", 10, "bold"), fg=ACCENT, bg=BG_CARD).pack(anchor="w", pady=(0, 6))
        self._check_item(c_pwr, "Optimizar plan de energía", self.var_power, "Alto rendimiento en PC escritorio (cuida bateria en laptop).")
        self._check_item(c_pwr, "Forzar Alto Rendimiento incluso en laptop", self.var_force_hp, "Puede reducir la duracion de la bateria.")

        # Tarjeta Interfaz
        c_vis = tk.Frame(right_col, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=16, pady=14)
        c_vis.pack(fill="x", pady=(0, 10))
        tk.Label(c_vis, text="Efectos Visuales e Interfaz", font=("Segoe UI", 10, "bold"), fg=ACCENT, bg=BG_CARD).pack(anchor="w", pady=(0, 6))
        self._check_item(c_vis, "Desactivar animaciones y transparencias", self.var_visuals, "Alivia CPU e Intel HD Graphics manteniendo fuentes nítidas.")

        # Tarjeta Telemetria
        c_tel = tk.Frame(right_col, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=16, pady=14)
        c_tel.pack(fill="x", pady=(0, 10))
        tk.Label(c_tel, text="Telemetría, Apps y Game DVR", font=("Segoe UI", 10, "bold"), fg=ACCENT, bg=BG_CARD).pack(anchor="w", pady=(0, 6))
        self._check_item(c_tel, "Desactivar telemetría, Game DVR y apps UWP", self.var_telemetry, "Incluye tareas programadas y anuncios en Inicio.")

        # Tarjeta Limpieza
        c_cln = tk.Frame(right_col, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=16, pady=14)
        c_cln.pack(fill="x")
        tk.Label(c_cln, text="Limpieza y Seguridad", font=("Segoe UI", 10, "bold"), fg=ACCENT, bg=BG_CARD).pack(anchor="w", pady=(0, 6))
        self._check_item(c_cln, "Limpiar archivos temporales y caché DNS", self.var_cleanup, "Elimina basura de %TEMP% y Windows\\Temp.")
        self._check_item(c_cln, "Vaciar Papelera de reciclaje", self.var_empty_bin, "Opcional: borra definitivamente archivos en papelera.")
        self._check_item(c_cln, "Crear Punto de Restauración previo", self.var_restore_point, "Recomendado antes de aplicar cambios.")

        # Barra inferior del tab
        bar = tk.Frame(self.tab_modules, bg=BG_ROOT)
        bar.pack(fill="x", padx=5, pady=(6, 4))
        self.btn_apply_selected = self._make_button(
            bar,
            "Aplicar Módulos Seleccionados",
            self._run_selected_optimization,
            bg=BLUE,
            fg=TEXT_DARK,
            hover_bg=BLUE_HOVER,
        )
        self.btn_apply_selected.pack(side="right")

    def _build_diag_tab(self) -> None:
        top = tk.Frame(self.tab_diag, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=16, pady=12)
        top.pack(fill="x", padx=5, pady=(10, 8))

        self.lbl_hw_detail = tk.Label(
            top,
            text="Cargando detalles del hardware...",
            font=("Consolas", 9),
            fg=TEXT_MAIN,
            bg=BG_CARD,
            justify="left",
            anchor="w",
        )
        self.lbl_hw_detail.pack(side="left", fill="x", expand=True)

        self._make_button(
            top,
            "↻  Refrescar",
            self._refresh_processes_async,
            bg=BG_CARD_ALT,
            fg=TEXT_MAIN,
            hover_bg="#22324F",
        ).pack(side="right")

        tbl_card = tk.Frame(self.tab_diag, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=12, pady=12)
        tbl_card.pack(fill="both", expand=True, padx=5, pady=(0, 4))

        tk.Label(tbl_card, text="TOP 12 PROCESOS POR CONSUMO DE MEMORIA RAM", font=("Segoe UI", 8, "bold"), fg=TEXT_MUTED, bg=BG_CARD).pack(anchor="w", pady=(0, 6))

        cols = ("Proceso", "PID", "RAM (MB)", "CPU (s)")
        self.tree_procs = ttk.Treeview(tbl_card, columns=cols, show="headings", height=12)
        for col, w, anchor in (
            ("Proceso", 340, "w"),
            ("PID", 110, "center"),
            ("RAM (MB)", 140, "e"),
            ("CPU (s)", 140, "e"),
        ):
            self.tree_procs.heading(col, text=col)
            self.tree_procs.column(col, width=w, anchor=anchor)
        self.tree_procs.pack(fill="both", expand=True)

    def _build_footer(self) -> None:
        footer = tk.Frame(self, bg=BG_CARD, height=44, highlightthickness=1, highlightbackground=BORDER)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)

        self.lbl_status = tk.Label(footer, text="Listo.", font=("Segoe UI", 9), fg=TEXT_MUTED, bg=BG_CARD)
        self.lbl_status.pack(side="left", padx=18)

        self.progressbar = ttk.Progressbar(
            footer, style="Zetta.Horizontal.TProgressbar", mode="determinate", length=280, maximum=100
        )
        self.progressbar.pack(side="right", padx=18, pady=12)

    # --------------------------------------------------------------------------
    # GESTION DE UI, LOGS Y COLA SEGURA
    # --------------------------------------------------------------------------
    def _append_log(self, text: str, tag: str = "info") -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{ts}] ", "muted")
        self.log_box.insert("end", f"{text}\n", tag)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for btn in (self.btn_quick_opt, self.btn_restore_pt, self.btn_revert, self.btn_apply_selected):
            btn.configure(state=state)

    def _process_queue(self) -> None:
        while not self.ui_queue.empty():
            kind, payload = self.ui_queue.get_nowait()
            if kind == "log":
                txt, tag = payload
                self._append_log(txt, tag)
            elif kind == "progress":
                pct, txt = payload
                self.progressbar["value"] = pct
                self.lbl_status.configure(text=txt)
            elif kind == "done":
                self._set_busy(False)
                self.progressbar["value"] = 100
                self.lbl_status.configure(text=payload)
            elif kind == "metrics":
                self._apply_metrics_to_ui(payload)
            elif kind == "procs":
                self._apply_procs_to_ui(payload)
        self.after(100, self._process_queue)

    # --------------------------------------------------------------------------
    # METRICAS EN TIEMPO REAL
    # --------------------------------------------------------------------------
    def _refresh_metrics_async(self) -> None:
        if not self.polling_stats:
            return
        threading.Thread(target=self._fetch_metrics_worker, daemon=True).start()
        self.after(5000, self._refresh_metrics_async)

    def _fetch_metrics_worker(self) -> None:
        if not IS_WINDOWS:
            data = {
                "cpu_pct": 14.0,
                "cpu_name": "Intel Core i5-4570 (simulado)",
                "ram_pct": 48.0,
                "ram_txt": "3.8 / 8.0 GB",
                "disk_type": "HDD / SSD",
                "disk_sub": "Vista previa fuera de Windows",
                "procs": 94,
                "svcs": 72,
                "hw_detail": "Sistema: Vista previa (ejecuta en Windows 10 Pro para leer datos reales)",
            }
            self.ui_queue.put(("metrics", data))
            return

        ps = r"""
        $os = Get-CimInstance Win32_OperatingSystem
        $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
        $cpuLoad = if ($null -ne $cpu.LoadPercentage) { [double]$cpu.LoadPercentage } else { 0 }
        $ramTotal = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
        $ramFree = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
        $ramUsed = [math]::Round($ramTotal - $ramFree, 1)
        $ramPct = if ($ramTotal -gt 0) { [math]::Round(($ramUsed / $ramTotal) * 100, 1) } else { 0 }
        $disks = @(Get-PhysicalDisk -ErrorAction SilentlyContinue | Select-Object -ExpandProperty MediaType -Unique)
        $diskType = if ($disks.Count -gt 0) { $disks -join ' + ' } else { 'N/D' }
        $pc = (Get-Process).Count
        $sc = (Get-Service | Where-Object { $_.Status -eq 'Running' }).Count
        "$cpuLoad|$($cpu.Name.Trim())|$ramPct|$ramUsed / $ramTotal GB|$diskType|$pc|$sc|$($cpu.NumberOfCores)C/$($cpu.NumberOfLogicalProcessors)T|$($os.Caption) (Build $($os.BuildNumber))"
        """
        res = run_ps(ps, timeout=20)
        line = res.stdout.strip().splitlines()
        if not line:
            return
        parts = line[-1].split("|")
        if len(parts) < 9:
            return
        try:
            data = {
                "cpu_pct": float(parts[0].replace(",", ".")),
                "cpu_name": parts[1],
                "ram_pct": float(parts[2].replace(",", ".")),
                "ram_txt": parts[3],
                "disk_type": parts[4],
                "disk_sub": "HDD detectado: activa SysMain off" if "HDD" in parts[4] else "SSD detectado",
                "procs": int(parts[5]),
                "svcs": int(parts[6]),
                "hw_detail": f"SO: {parts[8]}\nCPU: {parts[1]} ({parts[7]})\nRAM: {parts[3]}  |  Discos: {parts[4]}",
            }
            self.ui_queue.put(("metrics", data))
        except ValueError:
            return

    def _apply_metrics_to_ui(self, d: dict[str, Any]) -> None:
        cpu_color = ACCENT if d["cpu_pct"] < 65 else (AMBER if d["cpu_pct"] < 85 else RED)
        ram_color = BLUE if d["ram_pct"] < 70 else (AMBER if d["ram_pct"] < 88 else RED)

        self.lbl_cpu_val.configure(text=f"{d['cpu_pct']:.0f}%")
        self.lbl_cpu_sub.configure(text=d["cpu_name"][:28])
        self._draw_bar(self.bar_cpu, d["cpu_pct"], cpu_color)

        self.lbl_ram_val.configure(text=f"{d['ram_pct']:.0f}%")
        self.lbl_ram_sub.configure(text=d["ram_txt"])
        self._draw_bar(self.bar_ram, d["ram_pct"], ram_color)

        self.lbl_disk_val.configure(text=d["disk_type"][:14])
        self.lbl_disk_sub.configure(text=d["disk_sub"][:30])
        self._draw_bar(self.bar_disk, 100 if "SSD" in d["disk_type"] else 60, ACCENT if "SSD" in d["disk_type"] else AMBER)

        self.lbl_proc_val.configure(text=f"{d['procs']}")
        self.lbl_proc_sub.configure(text=f"{d['svcs']} servicios en ejecucion")
        self._draw_bar(self.bar_proc, min(100.0, d["procs"] * 0.5), BLUE)

        self.lbl_hw_detail.configure(text=d["hw_detail"])

    def _refresh_processes_async(self) -> None:
        threading.Thread(target=self._fetch_procs_worker, daemon=True).start()

    def _fetch_procs_worker(self) -> None:
        if not IS_WINDOWS:
            rows = [
                ("chrome", "4120", "642.5", "124.2"),
                ("explorer", "2104", "138.1", "48.0"),
                ("svchost", "1088", "84.3", "22.5"),
            ]
            self.ui_queue.put(("procs", rows))
            return

        ps = (
            "Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 12 | "
            "ForEach-Object { \"$($_.ProcessName)|$($_.Id)|$([math]::Round($_.WorkingSet64/1MB,1))|$(if($_.CPU){[math]::Round($_.CPU,1)}else{0})\" }"
        )
        res = run_ps(ps, timeout=20)
        rows = [tuple(line.split("|")) for line in res.stdout.splitlines() if len(line.split("|")) == 4]
        self.ui_queue.put(("procs", rows))

    def _apply_procs_to_ui(self, rows: list[tuple[str, ...]]) -> None:
        for item in self.tree_procs.get_children():
            self.tree_procs.delete(item)
        for row in rows:
            self.tree_procs.insert("", "end", values=row)

    # --------------------------------------------------------------------------
    # ACCIONES DE OPTIMIZACION
    # --------------------------------------------------------------------------
    def _run_in_worker(self, task_fn: Callable[[], None]) -> None:
        if self.busy:
            return
        self._set_busy(True)
        self.progressbar["value"] = 0
        self.notebook.select(self.tab_home)
        threading.Thread(target=task_fn, daemon=True).start()

    def _run_full_optimization(self) -> None:
        create_rp = messagebox.askyesno(
            "ZettaK 1.0 - Seguridad",
            "¿Deseas crear un Punto de Restauración antes de aplicar la optimización completa?\n\n(Recomendado)",
        )

        def worker() -> None:
            steps = 6 if create_rp else 5
            idx = 0
            if create_rp:
                idx += 1
                self.ui_queue.put(("progress", ((idx / steps) * 90, "Creando punto de restauracion...")))
                self.engine.create_restore_point()

            has_hdd = self.engine.detect_has_hdd()
            idx += 1
            self.ui_queue.put(("progress", ((idx / steps) * 90, "Optimizando servicios...")))
            self.engine.optimize_services({"xbox": True, "sysmain": has_hdd, "search": False, "print": False})

            idx += 1
            self.ui_queue.put(("progress", ((idx / steps) * 90, "Optimizando efectos visuales...")))
            self.engine.optimize_visuals()

            idx += 1
            self.ui_queue.put(("progress", ((idx / steps) * 90, "Deshabilitando telemetria y Game DVR...")))
            self.engine.optimize_telemetry()

            idx += 1
            self.ui_queue.put(("progress", ((idx / steps) * 90, "Optimizando plan de energia...")))
            self.engine.optimize_power(force_high_perf=False)

            idx += 1
            self.ui_queue.put(("progress", ((idx / steps) * 90, "Limpiando temporales y cache DNS...")))
            self.engine.cleanup_temp(empty_bin=False)

            self.ui_queue.put(("log", ("Optimizacion completa finalizada. Reinicia tu PC para notar el maximo cambio.", "ok")))
            self.ui_queue.put(("done", "Optimización completa finalizada."))

        self._run_in_worker(worker)

    def _run_selected_optimization(self) -> None:
        def worker() -> None:
            selected = []
            if self.var_restore_point.get():
                selected.append(("Punto de restauracion", self.engine.create_restore_point))
            if self.var_services.get():
                opts = {
                    "xbox": self.var_xbox.get(),
                    "sysmain": self.var_sysmain.get(),
                    "search": self.var_search.get(),
                    "print": self.var_print.get(),
                }
                selected.append(("Servicios", lambda o=opts: self.engine.optimize_services(o)))
            if self.var_visuals.get():
                selected.append(("Efectos visuales", self.engine.optimize_visuals))
            if self.var_telemetry.get():
                selected.append(("Telemetria y Game DVR", self.engine.optimize_telemetry))
            if self.var_power.get():
                fp = self.var_force_hp.get()
                selected.append(("Plan de energia", lambda f=fp: self.engine.optimize_power(f)))
            if self.var_cleanup.get():
                eb = self.var_empty_bin.get()
                selected.append(("Limpieza temporal", lambda e=eb: self.engine.cleanup_temp(e)))

            if not selected:
                self.ui_queue.put(("log", ("No seleccionaste ningun modulo.", "warn")))
                self.ui_queue.put(("done", "Sin cambios aplicados."))
                return

            total = len(selected)
            for i, (label, fn) in enumerate(selected, start=1):
                self.ui_queue.put(("progress", (((i - 0.5) / total) * 100, f"Ejecutando: {label}...")))
                fn()

            self.ui_queue.put(("log", ("Módulos seleccionados aplicados. Se recomienda reiniciar el equipo.", "ok")))
            self.ui_queue.put(("done", "Optimización personalizada finalizada."))

        self._run_in_worker(worker)

    def _run_restore_point_only(self) -> None:
        def worker() -> None:
            self.ui_queue.put(("progress", (30, "Creando punto de restauracion...")))
            self.engine.create_restore_point()
            self.ui_queue.put(("done", "Proceso de respaldo finalizado."))

        self._run_in_worker(worker)

    def _run_revert(self) -> None:
        if not messagebox.askyesno(
            "Revertir Cambios",
            "¿Seguro que deseas restaurar los servicios respaldados y los valores visuales/energía predeterminados?",
        ):
            return

        def worker() -> None:
            self.ui_queue.put(("progress", (40, "Revirtiendo configuraciones...")))
            self.engine.restore_defaults()
            self.ui_queue.put(("done", "Cambios revertidos."))

        self._run_in_worker(worker)

    def _on_close(self) -> None:
        self.polling_stats = False
        self.destroy()


def main() -> None:
    elevate_if_needed()
    app = ZettaKApp()
    app.withdraw()

    def show_main_window() -> None:
        app.deiconify()
        app.lift()
        app.focus_force()

    SplashScreen(app, on_finish=show_main_window)
    app.mainloop()


if __name__ == "__main__":
    main()

import os
import site
import subprocess
import sys
import sysconfig
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SD_SCRIPTS_DIR = BASE_DIR / "sd-scripts"
PYTHON_EXECUTABLE = sys.executable

def run_command(command, cwd=None):
    try:
        subprocess.check_call(command, cwd=cwd)
        return True
    except Exception as e:
        print(f"Error executing command: {command}")
        print(e)
        return False


def ensure_pip():
    if run_command([PYTHON_EXECUTABLE, "-m", "pip", "--version"]):
        return True

    print("[SETUP] pip not found. Attempting to bootstrap with ensurepip...")
    if not run_command([PYTHON_EXECUTABLE, "-m", "ensurepip", "--upgrade"]):
        print("[ERROR] pip is not available for this Python interpreter.")
        print("[ERROR] Please install pip for this interpreter or use a standard Python installation / virtual environment.")
        return False

    return run_command([PYTHON_EXECUTABLE, "-m", "pip", "--version"])


def in_virtualenv():
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix) or bool(os.environ.get("VIRTUAL_ENV"))


def is_externally_managed():
    stdlib_dir = Path(sysconfig.get_path("stdlib"))
    return not in_virtualenv() and (stdlib_dir / "EXTERNALLY-MANAGED").exists()


def build_pip_install_command(*args):
    command = [PYTHON_EXECUTABLE, "-m", "pip", "install"]
    if is_externally_managed():
        if not site.ENABLE_USER_SITE:
            print("[ERROR] This Python installation is externally managed and user site-packages are disabled.")
            print("[ERROR] Please use a virtual environment or a Python installation that supports user installs.")
            return None
        print("[INFO] Using user site-packages for this externally managed Python environment.")
        command.extend(["--user", "--break-system-packages"])
    command.extend(args)
    return command

def check_sd_scripts():
    if not SD_SCRIPTS_DIR.exists():
        print("[SETUP] sd-scripts not found. Cloning from repository...")
        if not run_command(["git", "clone", "https://github.com/kohya-ss/sd-scripts.git", str(SD_SCRIPTS_DIR)]):
            print("[ERROR] Failed to clone sd-scripts. Please ensure git is installed and you have an internet connection.")
            return False
        print("[SETUP] sd-scripts cloned successfully.")
    else:
        print("[INFO] sd-scripts found.")
    return True

def check_pytorch():
    if not ensure_pip():
        return False

    try:
        import torch
        print(f"[INFO] PyTorch version: {torch.version.__version__}")
        
        if not torch.cuda.is_available():
            print("[WARNING] CUDA is not available. Training will be extremely slow on CPU.")
            return True
        
        # Blackwell check (RTX 50 series)
        major, minor = torch.cuda.get_device_capability()
        cc = major * 10 + minor
        arch_list = torch.cuda.get_arch_list()
        
        print(f"[INFO] GPU Compute Capability: {major}.{minor}")
        
        if cc >= 120 and "sm_120" not in arch_list:
            print("[SETUP] RTX 50 series detected, but current PyTorch does not support Blackwell (sm_120).")
            print("[SETUP] Upgrading to PyTorch Nightly (CUDA 13.0)...")
            install_command = build_pip_install_command("--pre", "torch", "torchvision", "--upgrade", "--index-url", "https://download.pytorch.org/whl/nightly/cu130")
            if install_command is None or not run_command(install_command):
                print("[ERROR] Failed to upgrade PyTorch. Training might fail.")
                return False
            print("[SETUP] PyTorch upgraded successfully.")
        else:
            print("[INFO] PyTorch is compatible with your GPU.")
            
    except ImportError:
        print("[SETUP] PyTorch not found. Installing standard version...")
        install_command = build_pip_install_command("torch", "torchvision", "--index-url", "https://download.pytorch.org/whl/cu121")
        if install_command is None or not run_command(install_command):
            return False

    return True

def check_requirements():
    print("[INFO] Checking other dependencies...")
    req_path = BASE_DIR / "requirements.txt"
    if req_path.exists():
        if not ensure_pip():
            return False
        install_command = build_pip_install_command("-r", str(req_path))
        if install_command is None:
            return False
        return run_command(install_command)
    return True

if __name__ == "__main__":
    print("="*50)
    print("  Anima LoRA Factory - Environment Setup Check")
    print("="*50)
    
    success = True

    if not check_sd_scripts():
        success = False

    if success and not check_pytorch():
        success = False

    if success and not check_requirements():
        success = False

    if success:
        print("="*50)
        print("  Setup Check Completed Successfully!")
        print("="*50)
        sys.exit(0)
    else:
        print("="*50)
        print("  Setup Check encountered some issues.")
        print("="*50)
        sys.exit(1)

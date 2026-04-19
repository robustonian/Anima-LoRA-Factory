import asyncio
import importlib.util
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path

import toml
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI()

# Supported image extensions
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
LOG_PREFIXES = {
    "train": "[TRAIN] ",
    "tagger": "[TAGGER] ",
    "convert": "[CONVERT] ",
}

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent
FRONTEND_DIR = REPO_ROOT / "frontend"
SD_SCRIPTS_DIR = BACKEND_DIR / "sd-scripts"
SETUP_CHECK_SCRIPT = BACKEND_DIR / "setup_check.py"
PYTHON_EXECUTABLE = sys.executable
runtime_setup_lock = asyncio.Lock()
TRAINING_RUNTIME_MODULES = {
    "PyTorch": "torch",
    "accelerate": "accelerate",
    "diffusers": "diffusers",
    "transformers": "transformers",
    "safetensors": "safetensors",
}

def get_tag_category(tag):
    tag = tag.strip().lower()
    if tag.startswith("@") or tag in ["1girl", "1boy", "girl", "boy", "solo"]:
        return "tag-char"
    if any(x in tag for x in ["hair", "eyes", "skin", "body"]):
        return "tag-char"
    if any(x in tag for x in ["shirt", "skirt", "pants", "dress", "uniform", "clothes", "wearing"]):
        return "tag-clothes"
    if any(x in tag for x in ["background", "outdoor", "indoor", "room", "sky", "tree", "nature"]):
        return "tag-bg"
    if any(x in tag for x in ["masterpiece", "best quality", "highres", "year", "score"]):
        return "tag-meta"
    return "tag-general"

def generate_dataset_toml(image_dir: str, output_path: Path):
    config = {
        "general": {
            "enable_bucket": True,
            "resolution": [1024, 1024],
            "min_bucket_reso": 256,
            "max_bucket_reso": 2048,
            "caption_extension": ".txt"
        },
        "datasets": [
            {
                "subsets": [
                    {
                        "image_dir": image_dir,
                        "num_repeats": 10
                    }
                ]
            }
        ]
    }
    with output_path.open("w", encoding="utf-8") as f:
        toml.dump(config, f)


def create_temp_dataset_config(image_dir: str) -> Path:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".toml", prefix="anima_dataset_", delete=False) as handle:
        output_path = Path(handle.name)
    generate_dataset_toml(image_dir, output_path)
    return output_path


def resolve_existing_path(path_value: str, label: str, *, expect_dir: bool = False, required: bool = True) -> Path | None:
    cleaned = path_value.strip()
    if not cleaned:
        if required:
            raise HTTPException(status_code=400, detail=f"{label} is required.")
        return None

    path = Path(cleaned).expanduser()
    if not path.exists():
        raise HTTPException(status_code=400, detail=f"{label} not found on the server: {path}")
    if expect_dir and not path.is_dir():
        raise HTTPException(status_code=400, detail=f"{label} must be a directory: {path}")
    if not expect_dir and not path.is_file():
        raise HTTPException(status_code=400, detail=f"{label} must be a file: {path}")
    return path


def get_shutdown_command() -> tuple[list[str] | None, str | None]:
    system_name = platform.system()
    if system_name == "Windows":
        return ["shutdown", "/s", "/t", "60"], "shutdown /a"
    if system_name == "Linux":
        return ["shutdown", "-h", "+1"], "shutdown -c"
    return None, None


def schedule_host_shutdown() -> tuple[bool, str]:
    command, cancel_command = get_shutdown_command()
    if command is None or cancel_command is None:
        return False, f"Auto shutdown is not supported on {platform.system()}."

    try:
        subprocess.run(command, check=True)
    except FileNotFoundError:
        return False, f"Shutdown command is not available on {platform.system()}."
    except subprocess.CalledProcessError as exc:
        return False, f"Failed to schedule shutdown: {exc}"

    return True, cancel_command


def has_module(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def get_runtime_setup_issues(scripts_dir: Path) -> list[str]:
    issues: list[str] = []
    if scripts_dir == SD_SCRIPTS_DIR and not (scripts_dir / "anima_train_network.py").exists():
        issues.append("sd-scripts")
    issues.extend(label for label, module_name in TRAINING_RUNTIME_MODULES.items() if not has_module(module_name))
    return issues

# Global variable to store logs and active connections
training_logs = ""
tagging_logs = ""
training_process = None
active_connections: list[WebSocket] = []

@app.websocket("/ws/logs")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_connections.append(websocket)
    try:
        await websocket.send_text("--- Connection Established ---")
        while True:
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in active_connections:
            active_connections.remove(websocket)

async def broadcast_log(line: str, type="train"):
    global training_logs, tagging_logs
    prefix = LOG_PREFIXES.get(type, "[INFO] ")
    full_line = prefix + line

    if type == "train":
        training_logs += full_line
    else:
        tagging_logs += full_line

    stale_connections: list[WebSocket] = []
    for connection in list(active_connections):
        try:
            await connection.send_text(full_line)
        except Exception as exc:
            print(f"WebSocket broadcast failed: {exc}", file=sys.stderr)
            stale_connections.append(connection)

    for connection in stale_connections:
        if connection in active_connections:
            active_connections.remove(connection)


async def run_logged_subprocess(command: list[str], log_type: str, cwd: Path | None = None) -> int:
    process = subprocess.Popen(
        command,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    await run_and_capture(process, log_type)
    return process.returncode


async def ensure_runtime_ready(scripts_dir: Path, log_type: str = "train", force: bool = False) -> bool:
    if scripts_dir != SD_SCRIPTS_DIR:
        return has_module("torch")

    async with runtime_setup_lock:
        issues = get_runtime_setup_issues(scripts_dir)
        if not force and not issues:
            return True

        reason = ", ".join(issues) if issues else "manual setup request"
        await broadcast_log(
            f"Runtime setup required ({reason}). Running setup_check.py with {PYTHON_EXECUTABLE}...\n",
            log_type,
        )
        return_code = await run_logged_subprocess([PYTHON_EXECUTABLE, str(SETUP_CHECK_SCRIPT)], log_type, cwd=REPO_ROOT)
        if return_code != 0:
            await broadcast_log("Runtime setup failed. Please review the logs above.\n", log_type)
            return False

        remaining_issues = get_runtime_setup_issues(scripts_dir)
        if remaining_issues:
            await broadcast_log(
                f"Runtime setup completed, but requirements are still missing: {', '.join(remaining_issues)}\n",
                log_type,
            )
            return False

        await broadcast_log("Runtime setup is complete.\n", log_type)
        return True

class TrainingConfig(BaseModel):
    path: str
    model: str
    vae: str = ""
    qwen3: str = ""
    output_dir: str
    name: str
    vram: str
    epochs: int
    lr: str
    rank: int = 4
    alpha: int = 1
    keep_unet: bool = False
    shutdown: bool = False

@app.post("/api/start-training")
async def start_training(config: TrainingConfig, script_path: str = ""):
    global training_logs, training_process

    if training_process and training_process.poll() is None:
        return {"status": "error", "message": "Training is already running"}

    dataset_dir = resolve_existing_path(config.path, "Dataset path", expect_dir=True)
    model_path = resolve_existing_path(config.model, "Base model path")
    vae_path = resolve_existing_path(config.vae, "VAE path", required=False)
    qwen_path = resolve_existing_path(config.qwen3, "Qwen3 path", required=False)
    output_dir = resolve_existing_path(config.output_dir, "Output directory", expect_dir=True)
    output_name = config.name.strip()
    if not output_name:
        raise HTTPException(status_code=400, detail="Output name is required.")

    training_logs = "Initializing training...\n"

    scripts_dir = Path(script_path).expanduser() if script_path else SD_SCRIPTS_DIR
    if not await ensure_runtime_ready(scripts_dir, "train"):
        return {"status": "error", "message": "Runtime setup failed"}

    train_script = scripts_dir / "anima_train_network.py"
    if not train_script.exists():
        msg = f"Error: {train_script} が見つかりません。sd-scriptsのパスを確認するか、セットアップを行ってください。\n"
        await broadcast_log(msg, "train")
        return {"status": "error", "message": "Script not found"}
    if not has_module("torch"):
        await broadcast_log("Error: PyTorch is still not available in the backend runtime.\n", "train")
        return {"status": "error", "message": "PyTorch is not installed"}

    try:
        dataset_config_path = create_temp_dataset_config(str(dataset_dir))
        training_logs += f"Generated dataset config at {dataset_config_path}\n"
    except Exception as e:
        return {"status": "error", "message": f"Failed to generate TOML: {str(e)}"}

    command = [
        PYTHON_EXECUTABLE,
        str(train_script),
        f"--pretrained_model_name_or_path={model_path}",
        f"--output_dir={output_dir}",
        f"--output_name={output_name}",
        f"--dataset_config={dataset_config_path}",
        "--network_module=networks.lora_anima",
        f"--max_train_epochs={config.epochs}",
        f"--learning_rate={config.lr}",
        f"--network_dim={config.rank}",
        f"--network_alpha={config.alpha}",
        "--mixed_precision=bf16",
        "--gradient_checkpointing"
    ]
    if vae_path:
        command.append(f"--vae={vae_path}")
    if qwen_path:
        command.append(f"--qwen3={qwen_path}")

    if config.vram == "low":
        command.append("--blocks_to_swap=20")
    elif config.vram == "balanced":
        command.append("--blocks_to_swap=10")

    for i, arg in enumerate(command):
        if arg.startswith("--output_name="):
            command[i] = f"--output_name={output_name}_unet"

    training_logs = f"Running command: {' '.join(command)}\n"

    try:
        asyncio.create_task(train_and_convert_task(config, command, scripts_dir, output_name, dataset_config_path))
        return {"status": "started"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

async def train_and_convert_task(
    config: TrainingConfig,
    command: list[str],
    scripts_dir: Path,
    output_name: str,
    dataset_config_path: Path,
):
    global training_process
    try:
        training_process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        await run_and_capture(training_process, "train")

        if training_process.returncode != 0:
            await broadcast_log("Training failed. Skipping conversion.\n", "train")
            return

        await broadcast_log("\n--- Starting Conversion to ComfyUI ---\n", "train")
        output_dir = Path(config.output_dir).expanduser()
        src_path = output_dir / f"{output_name}_unet.safetensors"
        dst_path = output_dir / f"{output_name}_comfy.safetensors"
        convert_script = scripts_dir / "networks" / "convert_anima_lora_to_comfy.py"
        if not convert_script.exists():
            await broadcast_log(f"Error: Conversion script not found at {convert_script}\n", "train")
            return

        conv_command = [PYTHON_EXECUTABLE, str(convert_script), str(src_path), str(dst_path)]
        conv_process = subprocess.Popen(
            conv_command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        await run_and_capture(conv_process, "train")

        if not config.keep_unet:
            await broadcast_log(f"Cleaning up temporary UNET file: {src_path.name}\n", "train")
            if src_path.exists():
                src_path.unlink()

        await broadcast_log("\n--- All Processes Finished Successfully ---\n", "train")

        if config.shutdown:
            success, cancel_command = schedule_host_shutdown()
            if success:
                await broadcast_log("\n⚠️ シャットダウン命令を受信しました。60秒後にサーバーPCをシャットダウンします。\n", "train")
                await broadcast_log(f"中止する場合はサーバー側で '{cancel_command}' を実行してください。\n", "train")
            else:
                await broadcast_log(f"\n⚠️ 自動シャットダウンを設定できませんでした: {cancel_command}\n", "train")
    except Exception as e:
        await broadcast_log(f"Critical Error in process chain: {str(e)}\n", "train")
    finally:
        if dataset_config_path.exists():
            dataset_config_path.unlink()

async def run_and_capture(process, type):
    loop = asyncio.get_running_loop()
    while True:
        line = await loop.run_in_executor(None, process.stdout.readline)
        if not line:
            break

        if "triton not found" in line or "not compatible with the current PyTorch installation" in line:
            continue

        await broadcast_log(line, type)
    process.wait()
    await broadcast_log(f"\n--- {type.upper()} Finished ---\n", type)

@app.get("/api/browse-folder")
async def browse_folder():
    raise HTTPException(
        status_code=410,
        detail="Server-side file dialogs have been removed. Enter a folder path from the server running Anima LoRA Factory.",
    )

@app.get("/api/browse-file")
async def browse_file():
    raise HTTPException(
        status_code=410,
        detail="Server-side file dialogs have been removed. Enter a file path from the server running Anima LoRA Factory.",
    )

@app.get("/api/gpu-info")
async def get_gpu_info():
    try:
        # Try to use nvidia-smi
        process = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        stdout, stderr = process.communicate()
        if process.returncode == 0 and stdout:
            parts = stdout.strip().split(', ')
            if len(parts) >= 2:
                return {"name": parts[0], "memory": parts[1]}
        return {"name": "Unknown GPU (or no NVIDIA GPU found)", "memory": "N/A"}
    except FileNotFoundError:
        return {"name": "nvidia-smi not found (CPU only or non-NVIDIA)", "memory": "N/A"}
    except Exception as e:
        return {"name": "Error getting GPU info", "memory": str(e)}

@app.get("/api/check-scripts")
async def check_scripts():
    train_script = SD_SCRIPTS_DIR / "anima_train_network.py"
    missing = get_runtime_setup_issues(SD_SCRIPTS_DIR)
    ready = train_script.exists() and not missing
    return {
        "exists": ready,
        "scripts_exists": train_script.exists(),
        "torch_ready": has_module("torch"),
        "missing": missing,
        "path": str(SD_SCRIPTS_DIR) if train_script.exists() else "",
    }

@app.post("/api/setup-scripts")
async def setup_scripts():
    try:
        asyncio.create_task(setup_scripts_task())
        return {"status": "started", "message": "Setup started..."}
    except Exception as e:
        return {"status": "error", "message": f"Error: {str(e)}"}

async def setup_scripts_task():
    try:
        if await ensure_runtime_ready(SD_SCRIPTS_DIR, "train", force=True):
            await broadcast_log("\n--- Setup Fully Completed ---\n", "train")
    except Exception as e:
        await broadcast_log(f"Setup Error: {str(e)}\n", "train")

@app.get("/api/dataset/images")
async def list_images(path: str):
    dataset_dir = resolve_existing_path(path, "Dataset path", expect_dir=True)

    files = []
    for f in sorted(os.listdir(dataset_dir)):
        ext = os.path.splitext(f)[1].lower()
        if ext in IMAGE_EXTENSIONS:
            base = os.path.splitext(f)[0]
            txt_path = dataset_dir / f"{base}.txt"
            tags = []
            if txt_path.exists():
                with txt_path.open("r", encoding="utf-8") as tf:
                    raw_tags = tf.read().split(",")
                    for t in raw_tags:
                        t = t.strip()
                        if t:
                            tags.append({"name": t, "category": get_tag_category(t)})

            files.append({
                "name": f,
                "path": str(dataset_dir / f),
                "tags": tags,
            })
    return {"files": files}

class TagUpdate(BaseModel):
    path: str
    tags: list[str]

@app.post("/api/dataset/update-tags")
async def update_tags(update: TagUpdate):
    image_path = resolve_existing_path(update.path, "Image path")
    txt_path = image_path.with_suffix(".txt")
    try:
        with txt_path.open("w", encoding="utf-8") as f:
            f.write(", ".join(update.tags))
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/image")
async def get_image(path: str):
    image_path = resolve_existing_path(path, "Image path")
    return FileResponse(image_path)

class TaggerConfig(BaseModel):
    path: str
    model: str = ""
    output_dir: str = ""
    name: str = ""
    vram: str = ""
    epochs: int = 1
    lr: str = ""

@app.post("/api/run-tagger")
async def run_tagger(config: TaggerConfig):
    global tagging_logs

    dataset_dir = resolve_existing_path(config.path, "Dataset path", expect_dir=True)
    tagger_script = BACKEND_DIR / "bundled_tagger.py"
    if not tagger_script.exists():
        return {"status": "error", "message": f"Tagger script not found: {tagger_script}"}

    command = [
        PYTHON_EXECUTABLE,
        str(tagger_script),
        f"--train_data_dir={dataset_dir}",
    ]

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        asyncio.create_task(run_and_capture(process, "tagger"))
        return {"status": "started"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

@app.post("/api/convert-to-comfy")
async def convert_to_comfy(config: TrainingConfig):
    output_dir = resolve_existing_path(config.output_dir, "Output directory", expect_dir=True)
    output_name = config.name.strip()
    src_path = output_dir / f"{output_name}.safetensors"
    dst_path = output_dir / f"{output_name}_comfy.safetensors"

    if not src_path.exists():
        return {"status": "error", "message": f"Source file not found: {src_path}"}

    convert_script = SD_SCRIPTS_DIR / "networks" / "convert_anima_lora_to_comfy.py"
    if not convert_script.exists():
        return {"status": "error", "message": f"Conversion script not found: {convert_script}"}

    command = [
        PYTHON_EXECUTABLE,
        str(convert_script),
        str(src_path),
        str(dst_path),
    ]

    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        asyncio.create_task(run_and_capture(process, "convert"))
        return {"status": "started", "output": str(dst_path)}
    except Exception as e:
        return {"status": "error", "message": str(e)}

# Serve frontend
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host=os.getenv("ANIMA_HOST", "0.0.0.0"),
        port=int(os.getenv("ANIMA_PORT", "8000")),
    )

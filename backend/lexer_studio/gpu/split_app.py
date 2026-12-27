"""Split's own model server on Modal (docs/m6-plan.md, §3): Qwen3.5-27B in FP8, alone on one GPU, reading the pages'
pictures next to their text and reasoning over the notes of a whole file. The other features' model server
(models_app.py) keeps its own GPU, too small for the 27B. Modal's proxy auth stands in front of it, so
LEXER_STUDIO_MODEL_API_KEY works here too; LEXER_STUDIO_SPLIT_URL names this server's URL. Nothing logs requests, and no
document text or picture is written to disk.

A request starts a container when none runs and is answered 503 until it is ready, about two minutes; the container
stops SCALEDOWN_S after its last request, a reply in progress or not (gpu/models.py, reason). The model (31 GB) is read
from a volume, filled once. From backend/:

    .venv/bin/modal run -m lexer_studio.gpu.split_app::fetch
    .venv/bin/modal deploy -m lexer_studio.gpu.split_app

For a measurement, deploy a copy of its own with `--name lexer-studio-split-dev` and stop it afterwards.
"""

import os
import subprocess
import time
import urllib.request

import modal

# Not in contract.py: that file is part of the parse version, and a change there ends the reuse of every stored parse.
APP = "lexer-studio-split"
VLLM_VERSION = "0.32.0"
MODEL = ("Qwen/Qwen3.5-27B-FP8", "97f5941bf617e31c5e237364a8602ce3f03a551a")
PORT = 8000
GPUS = ["H100"]  # the only one the reasoning over a whole file was measured on
SCALEDOWN_S = 90
FILES = "/m"  # the model, and the kernels compiled for it

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("uv==0.13.5")
    .run_commands(f"uv pip install --system vllm=={VLLM_VERSION}")
    .env({"HF_HOME": f"{FILES}/hf", "HF_HUB_DISABLE_TELEMETRY": "1", "VLLM_NO_USAGE_STATS": "1", "DO_NOT_TRACK": "1",
          # A cache made by a server that takes no pictures breaks one that does: this one is for these flags only.
          "VLLM_CACHE_ROOT": f"{FILES}/vllm-whole-file",
          "VLLM_USE_FLASHINFER_SAMPLER": "0",
          "VLLM_USE_DEEP_GEMM": "0"})  # its FP8 kernels need a CUDA toolkit, which the image doesn't have
)
volume = modal.Volume.from_name("lexer-studio-split-27b", create_if_missing=True)
app = modal.App(APP)


@app.function(image=image, volumes={FILES: volume}, cpu=4.0, memory=8192, timeout=1800)
def fetch():
    subprocess.run(["hf", "download", MODEL[0], "--revision", MODEL[1]], check=True, stdout=subprocess.DEVNULL)
    volume.commit()


@app.server(image=image, gpu=GPUS, cpu=8.0, memory=49152, port=PORT, volumes={FILES: volume},
            startup_timeout=1200, scaledown_window=SCALEDOWN_S, max_containers=1)
class SplitModel:
    @modal.enter()
    def start(self):
        began = time.time()
        self.proc = subprocess.Popen(
            ["vllm", "serve", MODEL[0], "--revision", MODEL[1], "--port", str(PORT), "--disable-uvicorn-access-log",
             # Room for the outline of 500 pages, at some 115 tokens each, and a reply of 24,000 tokens.
             "--max-model-len", "98304", "--gpu-memory-utilization", "0.92", "--max-num-seqs", "24",
             "--limit-mm-per-prompt", '{"image": 20, "video": 0}',  # lexer_studio/split/notes.py: MOST
             "--reasoning-parser", "qwen3",  # keeps the reasoning apart from the answer, and lets a request limit it
             "--default-chat-template-kwargs", '{"enable_thinking": false}'],
            env={**os.environ, "HF_HUB_OFFLINE": "1"},  # serve exactly what the volume holds
        )
        while time.time() - began < 1100:
            if self.proc.poll() is not None:
                raise RuntimeError(f"vllm exited ({self.proc.returncode})")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
            except OSError:
                time.sleep(2)
            else:
                print(f"Split's model ready in {time.time() - began:.0f} s", flush=True)
                return
        raise RuntimeError("Split's model is not healthy")

    @modal.exit()
    def stop(self):
        self.proc.terminate()
        self.proc.wait(30)

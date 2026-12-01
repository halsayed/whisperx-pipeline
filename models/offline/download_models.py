"""Download (or check) the WhisperX models in the layout the worker expects.

    python download_models.py          download into $MODELS_DIR (default /models)
    python download_models.py check    verify a folder offline, download nothing

Layout written:
    $MODELS_DIR/hf      -> HF_HOME    (Hugging Face cache)
    $MODELS_DIR/torch   -> TORCH_HOME (torchaudio checkpoints)
    $MODELS_DIR/MANIFEST.txt

Same model list as ../20-download-job.yaml; keep the two in step.
"""
import datetime
import os
import shutil
import sys
import urllib.request

MODELS_DIR = os.environ.get("MODELS_DIR", "/models")
os.environ["HF_HOME"] = os.path.join(MODELS_DIR, "hf")
os.environ["TORCH_HOME"] = os.path.join(MODELS_DIR, "torch")
CHECK = len(sys.argv) > 1 and sys.argv[1] == "check"
if CHECK:
    os.environ["HF_HUB_OFFLINE"] = "1"

from huggingface_hub import snapshot_download  # noqa: E402  (after the env is set)

# Skip TensorFlow / Flax weights; WhisperX only uses PyTorch / CTranslate2.
IGNORE = ["*.msgpack", "*.h5", "*.ot", "*.onnx"]

# (repo, required, purpose)
HF_MODELS = [
    ("Systran/faster-whisper-large-v3", True, "transcription (default)"),
    ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", False, "transcription (faster option)"),
    ("jonatasgrosman/wav2vec2-large-xlsr-53-arabic", True, "alignment: Arabic"),
    ("pyannote/speaker-diarization-3.1", True, "diarization pipeline (gated)"),
    ("pyannote/segmentation-3.0", True, "diarization segmentation (gated)"),
    ("pyannote/wespeaker-voxceleb-resnet34-LM", True, "diarization speaker embedding"),
    ("pyannote/speaker-diarization-community-1", False, "diarization, newer pyannote 4.x (gated)"),
]

# (url, required, purpose) -> $TORCH_HOME/hub/checkpoints/<filename>
TORCH_FILES = [
    ("https://download.pytorch.org/torchaudio/models/wav2vec2_fairseq_base_ls960_asr_ls960.pth",
     True, "alignment: English"),
]


def broken_links(path):
    """Files in a snapshot are symlinks into blobs/; list those that do not resolve."""
    bad, seen = [], 0
    for root, _, files in os.walk(path):
        for name in files:
            seen += 1
            full = os.path.join(root, name)
            if not os.path.exists(full) or os.path.getsize(full) == 0:
                bad.append(os.path.relpath(full, path))
    if not seen:  # a refused gated download leaves an empty snapshot folder
        bad.append("(snapshot folder is empty)")
    return bad


lines, failed = [], []

for repo, required, purpose in HF_MODELS:
    try:
        path = snapshot_download(repo, ignore_patterns=IGNORE)
        bad = broken_links(path)
        if bad:
            raise RuntimeError(f"{len(bad)} broken or empty file(s), e.g. {bad[0]}")
        rev = os.path.basename(path)
        print(f"OK    {repo} @ {rev}", flush=True)
        lines.append(f"hf     {repo}  rev={rev}  # {purpose}")
    except Exception as e:  # gated / network / not found / broken copy
        kind = "FAIL " if required else "SKIP "
        print(f"{kind} {repo}: {type(e).__name__}: {str(e).splitlines()[0]}", flush=True)
        if not CHECK:  # a refused download leaves a partial folder; do not ship it
            shutil.rmtree(os.path.join(os.environ["HF_HOME"], "hub",
                                       "models--" + repo.replace("/", "--")), ignore_errors=True)
        lines.append(f"hf     {repo}  NOT DOWNLOADED ({type(e).__name__})  # {purpose}")
        if required:
            failed.append(repo)

ckpt = os.path.join(os.environ["TORCH_HOME"], "hub", "checkpoints")
for url, required, purpose in TORCH_FILES:
    name = os.path.basename(url)
    dest = os.path.join(ckpt, name)
    try:
        if not os.path.exists(dest):
            if CHECK:
                raise FileNotFoundError(dest)
            os.makedirs(ckpt, exist_ok=True)
            urllib.request.urlretrieve(url, dest + ".part")
            os.rename(dest + ".part", dest)
        print(f"OK    {name} ({os.path.getsize(dest)} bytes)", flush=True)
        lines.append(f"torch  {name}  bytes={os.path.getsize(dest)}  # {purpose}")
    except Exception as e:
        print(f"FAIL  {name}: {type(e).__name__}: {e}", flush=True)
        lines.append(f"torch  {name}  NOT DOWNLOADED  # {purpose}")
        if required:
            failed.append(name)

if not CHECK:
    with open(os.path.join(MODELS_DIR, "MANIFEST.txt"), "w") as f:
        f.write(f"# written {datetime.datetime.now(datetime.timezone.utc).isoformat()}\n")
        f.write("\n".join(lines) + "\n")

if failed:
    print("Required models missing:", ", ".join(failed))
    sys.exit(1)
print(f"All required models are in {MODELS_DIR}.")

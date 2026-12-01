# Download the models with Docker and carry them to an air-gapped cluster

Use this when the connected machine has **Docker but no Kubernetes**. It
replaces the download Job in [../README.md](../README.md); the result on the
share is identical.

```
 connected machine                        air-gapped site
 docker run downloader ─► ./models ─► whisperx-models.tar ─► NFS export ─► PV /models
```

You need about 13 GB free on the connected machine (6 GB of models plus the
archive) and a Linux or macOS shell. On Windows, work inside WSL2 and keep the
folder on the WSL file system; the model cache uses symbolic links, which a
Windows drive does not keep.

## 1. Hugging Face access (once)

1. Log in at <https://huggingface.co> and click "Agree" on both gated model
   pages:
   - <https://huggingface.co/pyannote/speaker-diarization-3.1>
   - <https://huggingface.co/pyannote/segmentation-3.0>
2. Create a **read** token under Settings → Access Tokens.

## 2. Build the downloader

From this folder (`models/offline/`):

```bash
docker build -t whisperx-model-downloader .
```

## 3. Download

```bash
mkdir -p models
```

Put the token in the environment without leaving it in the shell history
(type or paste it, then Enter):

```bash
read -rs HF_TOKEN && export HF_TOKEN
```

```bash
docker run --rm --user "$(id -u):$(id -g)" -e HF_TOKEN -v "$PWD/models:/models" whisperx-model-downloader
```

It prints one line per model and ends with
`All required models are in /models.`

| Line starts with | Meaning |
|---|---|
| `OK` | Downloaded |
| `SKIP` | An optional model could not be fetched. Safe to ignore. `speaker-diarization-community-1` is skipped unless you accepted its terms; the pipeline does not use it. |
| `FAIL` | A required model is missing. For a pyannote model the usual cause is that the terms in step 1 were not accepted with the account that owns the token. |

The command can be run again; it resumes and skips finished files.

The folder now looks like this (about 6 GB):

```
models/
├── hf/hub/models--Systran--faster-whisper-large-v3/...
├── hf/hub/models--jonatasgrosman--wav2vec2-large-xlsr-53-arabic/...
├── hf/hub/models--pyannote--.../...
├── torch/hub/checkpoints/wav2vec2_fairseq_base_ls960_asr_ls960.pth
└── MANIFEST.txt
```

## 4. Check and pack

Check the folder offline (no token, no network):

```bash
docker run --rm --network none --user "$(id -u):$(id -g)" -v "$PWD/models:/models" whisperx-model-downloader check
```

Pack it. Use `tar`, not zip and not a file manager copy: the cache is built
from symbolic links and `tar` keeps them. The models are already compressed,
so the archive is not gzipped.

```bash
tar -cf whisperx-models.tar -C models .
```

```bash
sha256sum whisperx-models.tar > whisperx-models.tar.sha256
```

(On macOS use `shasum -a 256` instead of `sha256sum`.)

Carry `whisperx-models.tar` and `whisperx-models.tar.sha256` to the
air-gapped site.

## 5. Unpack onto the NFS export (air-gapped site)

On any Linux machine there that can mount the export:

```bash
sha256sum -c whisperx-models.tar.sha256
```

```bash
sudo mkdir -p /mnt/voice-models && sudo mount -t nfs <nfs-server>:/<export> /mnt/voice-models
```

```bash
tar -xf whisperx-models.tar -C /mnt/voice-models
```

Three things matter here:

- **Unpack into the root of the export**, so that `hf/`, `torch/` and
  `MANIFEST.txt` sit directly in it. The worker looks for
  `/models/hf/hub/...`; one folder too deep or too shallow and it finds
  nothing.
- **Do not unpack as root** if the export squashes root (Nutanix Files does).
  Use a regular user that may write to the export.
- **The worker reads as UID 1000.** If you unpacked as another user, make the
  files readable by everyone: `chmod -R a+rX /mnt/voice-models`.

Quick look:

```bash
cat /mnt/voice-models/MANIFEST.txt && ls /mnt/voice-models/hf/hub
```

## 6. Attach and verify in the cluster

Set `server` and `path` in `../10-storage.yaml` to the export, then:

```bash
kubectl apply -f ../10-storage.yaml
```

Set `image` in `../30-check-job.yaml` to your worker image, then:

```bash
kubectl apply -f ../30-check-job.yaml
```

```bash
kubectl -n whisperx logs -f job/model-check
```

Every line must start with `OK`. The check runs with the worker's image, user
and mount, so if it passes, the worker will find the models. Continue with
Step 2 of the [main guide](../../README.md).

## If the worker says `LocalEntryNotFoundError`

```
LocalEntryNotFoundError: Cannot find an appropriate cached snapshot folder ...
outgoing traffic has been disabled
```

The worker did not find a model on the share. Do **not** set
`HF_HUB_OFFLINE=0`; run the check Job from step 6 and read its first line,
which lists what the pod sees in `/models`:

| What the check shows | Cause | Fix |
|---|---|---|
| `/models contains: []` | Wrong export, or nothing was unpacked | Correct `server` / `path` in `10-storage.yaml`, or redo step 5 |
| `/models contains: ['models']` or another single folder | Unpacked one level too deep | Move `hf/`, `torch/`, `MANIFEST.txt` to the root of the export |
| `['hub', ...]` instead of `['MANIFEST.txt', 'hf', 'torch']` | Unpacked one level too shallow, or the models were fetched another way (`git clone`, `huggingface-cli --local-dir`) | Redo steps 3 to 5 with this guide |
| `FAIL ... broken links` | Symbolic links were lost (zip, Windows, object storage, `cp` without `-a`) | Re-copy the tar and unpack it with `tar -xf` |
| `PermissionError` or `FAIL` with correct folders | UID 1000 cannot read the files | `chmod -R a+rX` on the export |

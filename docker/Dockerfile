# Perception experiments on NVIDIA Jetson Thor (aarch64, JetPack 7).
# Base: NGC PyTorch container (CUDA + PyTorch + torchvision for ARM64/Thor already included).
# Check the newest tag that lists Jetson Thor support: https://catalog.ngc.nvidia.com/orgs/nvidia/containers/pytorch
ARG BASE_IMAGE=nvcr.io/nvidia/pytorch:25.08-py3
FROM ${BASE_IMAGE}

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        git wget curl unzip libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Never replace the NVIDIA-built torch/torchvision with generic pip wheels (they have no Thor CUDA support).
RUN pip list --format=freeze | grep -Ei '^(torch|torchvision|numpy)==' > /etc/pip-constraints.txt \
    && cat /etc/pip-constraints.txt
ENV PIP_CONSTRAINT=/etc/pip-constraints.txt

# Python packages for the experiments (depth models, YOLO, evaluation)
RUN pip install \
        opencv-python-headless \
        'ultralytics>=8.4' \
        tqdm matplotlib pandas scipy \
        huggingface_hub \
        transformers \
        rosbags \
    && pip uninstall -y opencv-python 2>/dev/null || true \
    && pip install --force-reinstall --no-deps opencv-python-headless

# Model repositories (code only; checkpoints are downloaded into a mounted folder, not into the image)
WORKDIR /opt/repos
RUN git clone --depth 1 https://github.com/DepthAnything/Depth-Anything-V2.git \
    && git clone --depth 1 https://github.com/princeton-vl/RAFT-Stereo.git \
    && git clone --depth 1 https://github.com/lpiccinelli-eth/UniDepth.git \
    && git clone --depth 1 https://github.com/fabiotosi92/ZipDepth.git \
    && for r in */; do echo "$r $(git -C $r rev-parse HEAD)"; done > /opt/repos/VERSIONS.txt \
    && cat /opt/repos/VERSIONS.txt

# UniDepth + ZipDepth: install their requirements WITHOUT torch/torchvision/xformers/triton/numpy (keep NVIDIA's Thor builds;
# the container's torch is built against numpy 1.26, UniDepth asks for numpy>=2), and without gradio/opencv-python (demo only / headless used),
# then the packages themselves with --no-deps. xformers is optional for UniDepth (slower without it).
RUN set -e; for r in UniDepth ZipDepth; do \
        grep -viE '^(torch|torchvision|torchaudio|xformers|triton|numpy|gradio|opencv-python)([<>=~ \[].*)?$' /opt/repos/$r/requirements.txt > /tmp/req_$r.txt; \
        pip install -r /tmp/req_$r.txt && pip install --no-deps -e /opt/repos/$r; \
    done \
    && python -c "import unidepth, torch; print('unidepth ok, torch', torch.__version__)"

# Mount points (see scripts/run.sh)
#   /workspace/code   this repository
#   /data             datasets (KITTI)
#   /checkpoints      model weights
#   /results          predictions + evaluation output
RUN mkdir -p /workspace/code /data /checkpoints /results
ENV REPOS=/opt/repos DATA=/data CKPT=/checkpoints RESULTS=/results
WORKDIR /workspace/code
CMD ["bash"]

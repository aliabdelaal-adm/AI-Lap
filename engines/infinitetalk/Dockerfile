# UNBUILT AND UNTESTED. Mirrors upstream README installation (Python 3.10,
# torch 2.4.1 + CUDA 12.1 wheels, flash-attn 2.7.4.post1). The base image tag is
# our choice; it matches the CUDA 12.1 wheels but compatibility was not verified.
# Needs the NVIDIA Container Toolkit on the host. Weights are mounted, not baked in.
#
#   docker build -f engines/infinitetalk/Dockerfile -t studio-infinitetalk .
#   docker run --gpus all -v "$PWD/engines/infinitetalk/weights:/weights:ro" \
#     -v "$PWD/data:/data" -p 127.0.0.1:8000:8000 \
#     -e STUDIO_API_TOKENS -e STUDIO_ENGINE=infinitetalk studio-infinitetalk
FROM nvidia/cuda:12.1.1-cudnn8-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3.10 python3.10-venv python3-pip git ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . /app
RUN /usr/bin/python3.10 scripts/fetch_infinitetalk_source.py --from-zip

ENV INFINITETALK_ENGINE_DIR=/app/engines/infinitetalk \
    INFINITETALK_WEIGHTS_DIR=/weights \
    STUDIO_DATA_DIR=/data \
    INFINITETALK_BOOTSTRAP_PYTHON=/usr/bin/python3.10 \
    INFINITETALK_FFMPEG=/usr/bin/ffmpeg
RUN bash scripts/setup_infinitetalk_env.sh \
    && /usr/bin/python3.10 -m venv /opt/service \
    && /opt/service/bin/pip install -r requirements.txt

EXPOSE 8000
CMD ["/opt/service/bin/uvicorn", "studio_ai_lab.app:app", "--host", "0.0.0.0", "--port", "8000"]

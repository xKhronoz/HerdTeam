# Adapted from Trail of Bits devcontainer-setup; see DEVCONTAINER-NOTICE.md.
FROM ghcr.io/astral-sh/uv:0.10@sha256:10902f58a1606787602f303954cea099626a4adb02acbac4c69920fe9d278f82 AS uv
FROM mcr.microsoft.com/devcontainers/base:ubuntu24.04@sha256:4bcb1b466771b1ba1ea110e2a27daea2f6093f9527fb75ee59703ec89b5561cb
USER root
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential fd-find jq python3 ripgrep tmux \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
RUN mkdir -p /workspace /home/vscode/.local/bin \
    && chown vscode:vscode /workspace /home/vscode/.local /home/vscode/.local/bin
COPY post_install.py /opt/post_install.py
ENV PATH="/home/vscode/.local/bin:$PATH"
ENV UV_LINK_MODE=copy PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /workspace
USER vscode
# PYTHON_RUNTIME

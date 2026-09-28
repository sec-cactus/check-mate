# check-mate image: opencode CLI + this skill + Python helpers.
#
# Build:
#   docker build -t check-mate .
#
# Run (mount the project to audit as /work):
#   docker run --rm -it \
#     -v /path/to/project:/work \
#     check-mate
#
# Then in the agent session: /check-mate  (skill lives at /opt/check-mate)
#
# Headless (opencode):
#   docker run --rm \
#     -v /path/to/project:/work \
#     -v ~/.local/share/opencode/auth.json:/root/.local/share/opencode/auth.json:ro \
#     check-mate opencode run -m opencode-go/deepseek-v4-flash --auto --dir /work -- \
#       "Read /opt/check-mate/SKILL.md and run check-mate on /work"
#
# Do not bake opencode credentials into the image. Mount ~/.local/share/opencode/auth.json
# read-only at runtime.
#
# Gate B compilers (jdk, golang-go, gcc, …) belong with the *target* tree,
# not this skill image. Install them in a derived Dockerfile if you need them.

FROM python:3.12-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/root/.local/bin:${PATH}" \
    SKILL_PATH=/opt/check-mate \
    CLAUDE_SKILL_DIR=/opt/check-mate \
    HOME=/root

RUN apt-get update && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        git \
        procps \
        ripgrep \
        sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# opencode CLI. Installed via npm; workers inherit this binary.
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g opencode-ai@1.18.21 \
    && test -x "$(which opencode)" \
    && opencode --version

RUN pip install --no-cache-dir "pyyaml>=6.0"

COPY . /opt/check-mate
RUN chmod +x /opt/check-mate/docker-entrypoint.sh \
    && ln -sfn /opt/check-mate/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh \
    && mkdir -p /root/.cursor/skills /root/.claude/skills /root/.codex/skills /work \
    && ln -sfn /opt/check-mate /root/.cursor/skills/check-mate \
    && ln -sfn /opt/check-mate /root/.claude/skills/check-mate \
    && ln -sfn /opt/check-mate /root/.codex/skills/check-mate \
    && python3 -m py_compile \
        /opt/check-mate/scripts/phase_data.py \
        /opt/check-mate/scripts/p5_run.py \
        /opt/check-mate/scripts/p5_harvest.py \
        /opt/check-mate/fact-graph/scripts/orchestrator.py \
    && test -f /opt/check-mate/SKILL.md

WORKDIR /work
EXPOSE 8720

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["opencode"]

# check-mate image: Cursor CLI (`agent`) + this skill + Python helpers.
#
# Build:
#   docker build -t check-mate .
#
# Run (mount the project to audit as /work):
#   docker run --rm -it \
#     -e CURSOR_API_KEY \
#     -v /path/to/project:/work \
#     -p 8720:8720 \
#     check-mate
#
# Then in the agent session: /check-mate  (skill lives at /opt/check-mate)
#
# Headless:
#   docker run --rm \
#     -e CURSOR_API_KEY \
#     -v /path/to/project:/work \
#     -p 8720:8720 \
#     check-mate agent -p --force --trust --workspace /work -- \
#       "Read /opt/check-mate/SKILL.md and run check-mate on /work"
#
# Do not bake CURSOR_API_KEY into the image. Get a key from
# https://cursor.com/dashboard/integrations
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

# Cursor CLI (`agent`). Official installer; workers inherit this binary.
RUN curl -fsS https://cursor.com/install | bash \
    && test -x /root/.local/bin/agent \
    && agent --version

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
CMD ["agent"]

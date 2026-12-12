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
# Gate B toolchains ARE baked in (see "Gate B lab toolchains" below). Historical
# runs degraded to `theoretical` because the box had no compiler for the target
# stack (Go/JVM/PHP) and no C dev headers for `./configure`. P6 is expected to
# build Origin and run a harness, not to declare "environment insufficient".
#
# Covered high-frequency stacks: C/C++, Go, Java/Maven, PHP/Composer,
# Node/npm, Python. Rare stacks (Rust, Ruby, .NET, …) are installed on demand by
# scripts/p6_lab.py --provision, which uses the same Debian apt layer.

FROM python:3.12-bookworm

ARG GO_VERSION=1.24.13
ARG GO_TARBALL_URL=https://mirrors.aliyun.com/golang/go${GO_VERSION}.linux-amd64.tar.gz
ARG DEBIAN_MIRROR=https://mirrors.aliyun.com/debian
ARG DEBIAN_SECURITY_MIRROR=https://mirrors.aliyun.com/debian-security

# The lab box reaches the public internet directly, but deb.debian.org is
# throttled to ~50KB/s from here, which made a toolchain build take 30+ minutes.
# Point apt at a fast mirror; this also speeds up p6_lab.py --provision.
RUN set -eux; \
    rm -f /etc/apt/sources.list /etc/apt/sources.list.d/*.sources /etc/apt/sources.list.d/*.list; \
    { \
      echo "deb ${DEBIAN_MIRROR}/ bookworm main contrib non-free non-free-firmware"; \
      echo "deb ${DEBIAN_MIRROR}/ bookworm-updates main contrib non-free non-free-firmware"; \
      echo "deb ${DEBIAN_SECURITY_MIRROR}/ bookworm-security main contrib non-free non-free-firmware"; \
    } > /etc/apt/sources.list; \
    apt-get update

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/root/.local/bin:/usr/local/go/bin:/root/go/bin:${PATH}" \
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

# ---------------------------------------------------------------- Gate B toolchains
# High-frequency stacks only. Kept in one layer so the image stays cacheable.

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        cmake \
        ninja-build \
        libtool \
        autoconf \
        automake \
        pkg-config \
        ccache \
        clang \
        gdb \
        valgrind \
        strace \
        ltrace \
        file \
        jq \
        unzip \
        zip \
        xxd \
        netcat-openbsd \
        socat \
        tcpdump \
        python3-venv \
    && rm -rf /var/lib/apt/lists/*

# C/C++ -dev headers commonly required by autotools/cmake targets under audit.
RUN apt-get update && apt-get install -y --no-install-recommends \
        zlib1g-dev \
        libssl-dev \
        libpcre2-dev \
        libyaml-dev \
        libjansson-dev \
        libpcap-dev \
        libmagic-dev \
        libxml2-dev \
        libcurl4-openssl-dev \
        libsqlite3-dev \
        libffi-dev \
        libncurses-dev \
        libreadline-dev \
        libbz2-dev \
        liblzma-dev \
        uuid-dev \
        libgnutls28-dev \
        libbpf-dev \
        libelf-dev \
        libmnl-dev \
        libnetfilter-queue-dev \
        libnfnetlink-dev \
        libpcre3-dev \
    && rm -rf /var/lib/apt/lists/*

# Java / Maven
RUN apt-get update && apt-get install -y --no-install-recommends \
        openjdk-17-jdk-headless \
        maven \
    && rm -rf /var/lib/apt/lists/*

# PHP / Composer
RUN apt-get update && apt-get install -y --no-install-recommends \
        php-cli \
        php-curl \
        php-mbstring \
        php-xml \
        php-sqlite3 \
        php-zip \
        php-bcmath \
    && rm -rf /var/lib/apt/lists/*

# Go: Debian bookworm ships 1.19, which is older than the go directive in most
# current modules (containerd/moby need >= 1.21). Install a pinned tarball, with
# the official China mirror as fallback if the primary is unavailable.
RUN set -eux; \
    if ! curl -fsSL --max-time 300 -o /tmp/go.tgz "${GO_TARBALL_URL}"; then \
        curl -fsSL --max-time 300 -o /tmp/go.tgz \
            "https://golang.google.cn/dl/go${GO_VERSION}.linux-amd64.tar.gz"; \
    fi; \
    rm -rf /usr/local/go; \
    tar -C /usr/local -xzf /tmp/go.tgz; \
    rm -f /tmp/go.tgz; \
    /usr/local/go/bin/go version

# opencode CLI. Installed via npm; workers inherit this binary.
#
# Keep this in step with the CLI on the PIC host. An older CLI here ships a
# smaller model catalogue, and a model id the host can use may be unknown here —
# the worker then fails its very first bootstrap call with an opaque
# "Unexpected server error", which is exactly how research 14 was lost.
# `pic` validates model ids against this image (pic.settings.available_models).
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g opencode-ai@1.18.35 \
    && test -x "$(which opencode)" \
    && opencode --version

RUN pip install --no-cache-dir "pyyaml>=6.0"

# `bash -l` resets PATH from /etc/profile, which drops /usr/local/go/bin and
# makes every Gate B Go build fail with "go: command not found" while a plain
# `bash -c` works. Harness drivers are written as one-liners and often get run
# through a login shell, so re-export the toolchain paths for those too.
RUN printf '%s\n' \
      'export PATH="/root/.local/bin:/usr/local/go/bin:/root/go/bin:$PATH"' \
      > /etc/profile.d/zz-checkmate-path.sh \
    && chmod +x /etc/profile.d/zz-checkmate-path.sh

# ---------------------------------------------------------------- package mirrors
# The lab box reaches the public internet directly, but proxy.golang.org and
# packagist.org are unreachable from it, which used to break `go mod download`
# and `composer install` mid-Gate-B. Bake reachable mirrors so dependency
# resolution works without any host proxy plumbing. Override at runtime with -e.

ENV GOPROXY=https://goproxy.cn,direct \
    GOSUMDB=sum.golang.google.cn \
    GOFLAGS=-mod=mod \
    PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
    PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn \
    npm_config_registry=https://registry.npmmirror.com \
    COMPOSER_ALLOW_SUPERUSER=1

RUN set -eux; \
    npm config set registry https://registry.npmmirror.com; \
    curl -fsSL --max-time 300 -o /tmp/composer-setup.php https://getcomposer.org/installer; \
    php /tmp/composer-setup.php --install-dir=/usr/local/bin --filename=composer; \
    rm -f /tmp/composer-setup.php; \
    composer --version; \
    composer config -g repos.packagist composer https://mirrors.aliyun.com/composer/; \
    mkdir -p /root/.m2; \
    printf '%s\n' \
      '<settings>' \
      '  <mirrors>' \
      '    <mirror>' \
      '      <id>aliyun</id>' \
      '      <mirrorOf>central</mirrorOf>' \
      '      <name>Aliyun Maven Central</name>' \
      '      <url>https://maven.aliyun.com/repository/central</url>' \
      '    </mirror>' \
      '  </mirrors>' \
      '</settings>' > /root/.m2/settings.xml

# Smoke-check that each toolchain actually compiles/runs in this image, including
# through a login shell (`bash -lc`), which is how harness drivers often run.
RUN set -eux; \
    mkdir -p /tmp/tc && cd /tmp/tc; \
    printf 'int main(){return 0;}\n' > t.c; gcc -fsanitize=address -g t.c -o t_c && ./t_c; \
    printf 'package main\nfunc main(){}\n' > t.go; go run t.go; \
    printf 'public class T{public static void main(String[] a){}}\n' > T.java; \
        javac T.java && java -cp . T; \
    printf '<?php echo "ok\\n";\n' > t.php && php t.php; \
    printf 'console.log("ok")\n' > t.js && node t.js; \
    python3 -c 'print("ok")'; \
    cmake --version >/dev/null; valgrind --version; \
    bash -lc 'command -v go >/dev/null'; \
    rm -rf /tmp/tc

COPY . /opt/check-mate
RUN chmod +x /opt/check-mate/docker-entrypoint.sh \
    && chmod +x /opt/check-mate/scripts/p6_lab.py \
    && chmod +x /opt/check-mate/templates/p6-lab/peer_recorder.py \
    && chmod +x /opt/check-mate/templates/p6-lab/run_gateb.sh \
    && chmod +x /opt/check-mate/templates/p6-lab/asan_wrap.sh \
    && ln -sfn /opt/check-mate/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh \
    && mkdir -p /root/.cursor/skills /root/.claude/skills /root/.codex/skills /work \
    && ln -sfn /opt/check-mate /root/.cursor/skills/check-mate \
    && ln -sfn /opt/check-mate /root/.claude/skills/check-mate \
    && ln -sfn /opt/check-mate /root/.codex/skills/check-mate \
    && python3 -m py_compile \
        /opt/check-mate/scripts/phase_data.py \
        /opt/check-mate/scripts/p5_run.py \
        /opt/check-mate/scripts/p5_harvest.py \
        /opt/check-mate/scripts/p6_lab.py \
        /opt/check-mate/templates/p6-lab/peer_recorder.py \
        /opt/check-mate/fact-graph/scripts/orchestrator.py \
    && test -f /opt/check-mate/SKILL.md \
    && test -f /opt/check-mate/templates/p6-lab/README.md

WORKDIR /work
EXPOSE 8720

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["opencode"]

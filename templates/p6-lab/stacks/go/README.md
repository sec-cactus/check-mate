# Go — build + driver recipe

Historical Go targets (containerd, docker/moby) degraded to `theoretical`
because no Go toolchain was present. It is baked in now; the usual blocker is
network access to `proxy.golang.org`, handled by `GOPROXY=https://goproxy.cn`.

## Build

```bash
go version                     # confirm the toolchain
go mod download                # resolve deps through the configured mirror
go build ./...                 # or: go build -o "$LAB/origin" ./cmd/<target>
```

Vendored or offline tree:

```bash
go build -mod=vendor ./...
```

Cross-target note: if a module requires a newer Go than the image pins, set
`GOTOOLCHAIN=auto` (default in modern Go) so the pinned toolchain can fetch the
required one through `GOPROXY`, or record the version error as a pending
prerequisite.

## Driver shape

Prefer the in-tree test suite first — most Go sinks have a fuzz or unit test
that already enters the sink:

```bash
DRIVER_CMD="go test ./pkg/<pkg>/... -run '<TestName>' -v"
DRIVER_CMD="go test ./pkg/<pkg>/... -fuzz=Fuzz<Name> -fuzztime=30s"
```

When no in-tree test reaches the sink, drive the API from a throwaway
`main.go` in the module (so it resolves the module's deps):

```bash
mkdir -p "$LAB/godriver"
cat > "$LAB/godriver/main.go" <<'EOF'
package main

import (
	"context"
	"fmt"
	"os"

	"<module>/pkg/<pkg>"
)

func main() {
	// attacker-controlled input reaching the cited sink
	if err := target.Do(context.Background(), os.Args[1]); err != nil {
		fmt.Println("driver: err =", err)
		os.Exit(1)
	}
	fmt.Println("driver: sink returned without error")
}
EOF
cd /work/Risk_Assessment_Report && go run "$LAB/godriver/main.go" "$LAB/input.bin"
```

Service-style sinks (daemon, registry, API server): build and start the binary
on loopback, then point a `peer_recorder.py` HTTP peer or a plain client at it.

## Observe

```bash
OBSERVE_CMD="tail -n 40 $LAB/driver.log"
```

Go panics print `goroutine N [running]:` followed by the frame — quote that
frame; it names the cited sink. Exit 2 (non-zero without a panic) means the sink
was not reached: fix the driver input, do not claim `verified`.
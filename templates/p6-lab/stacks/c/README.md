# C / C++ — build + driver recipe

## Build

Prefer AddressSanitizer; it turns a memory bug into a quotable first frame.

```bash
./configure --with-cc-opt="-fsanitize=address -g -O1 -fno-omit-frame-pointer" \
            --with-ld-opt="-fsanitize=address" \
    && make -j"$(nproc)"
```

CMake projects:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DCMAKE_C_FLAGS="-fsanitize=address -g -fno-omit-frame-pointer" \
      -DCMAKE_EXE_LINKER_FLAGS="-fsanitize=address"
cmake --build build -j"$(nproc)"
```

Wrap the run so the report lands in a known file:

```bash
../asan_wrap.sh ./objs/<target> -c conf/<config>
```

## Driver shape

Two roles, pick whichever the sink needs:

- **Drive the binary over a socket** — start `peer_recorder.py` as the remote
  peer, then send the malformed frame/stream/packet with a client script.
- **Call the library** — write a small C file linking the built library and call
  the vulnerable function directly with the oversized/forged input.

### Binary-over-socket (streaming, size, race, protocol-parsing sinks)

```bash
PEER_CMD="python3 $LAB/peer_recorder.py --mode http --port 8090 --log $LAB/peer_hits.log \
          --body-size 16777216 --chunk-size 4096 --chunk-delay 0.005"
DRIVER_CMD="python3 $LAB/driver.py --target 127.0.0.1 --port <origin-port> --reset-after 65536"
```

For race/ordering sinks, sweep parameters instead of one shot — the historical
nginx run needed ~54 combinations before the interleaving lined up:

```bash
for total in 4194304 8388608 2097152; do
  for delay in 0 0.0005 0.002; do
    for frac in 50 80 90 95 97 99; do
      ... # restart peer + origin, drive, check asan_logs/ for a new report
    done
  done
done
```

### Library call (parser, decoder, overflow sinks)

```c
/* driver.c - build with: gcc -fsanitize=address -g driver.c -I<src> -L<build> -l<target> */
#include <stdio.h>
#include <stdlib.h>
int main(void) {
    FILE *f = fopen("input.bin", "rb");
    if (!f) return 2;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    unsigned char *buf = malloc((size_t)n);
    if (fread(buf, 1, (size_t)n, f) != (size_t)n) return 2;
    fclose(f);
    target_parse(buf, (size_t)n);   /* <-- cited sink */
    free(buf);
    return 0;
}
```

## Observe

```bash
OBSERVE_CMD="grep -m1 -A15 'ERROR: AddressSanitizer' $LAB/asan_logs/asan.*"
```

`verified` observation = the ASan header plus the first frame, which must name
the cited `file:function:line`. If the run completes with no report, that is
`sink not reached` (exit 1), not `verified`.
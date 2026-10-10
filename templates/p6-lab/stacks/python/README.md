# Python — build + driver recipe

`python3` (3.12) with `pip` is present. Mirrors are configured via
`PIP_INDEX_URL` (Tsinghua). `python3-venv` is baked in; `python3-dev` +
`gcc` are available if a target has C extensions.

## Build

```bash
python3 -m pip install -e .            # or: pip install -r requirements.txt
python3 -m pip install -e '.[test]'    # extras for the test suite
```

For a C-extension target, ensure headers are present:

```bash
python3-config --includes
python3 setup.py build_ext --inplace
```

## Driver shape

In-tree tests first — `pytest` reaches most parser/serialization sinks directly:

```bash
DRIVER_CMD="python3 -m pytest tests/test_<mod>.py::<test_function> -v"
DRIVER_CMD="python3 -m pytest tests/test_<mod>.py -k <pattern> -v"
```

For framework targets, use the app's own test client so no socket is needed:

```python
# driver.py
import io, sys
from myapp import create_app            # <-- app factory under test

app = create_app()
client = app.test_client()

# attacker-controlled input reaching the cited sink
resp = client.post("/upload", data={"file": (io.BytesIO(b"A" * (8 << 20)), "a.bin")},
                   content_type="multipart/form-data")
print("driver: status =", resp.status_code)
print("driver: body =", resp.get_data(as_text=True)[:500])
```

```bash
DRIVER_CMD="python3 $LAB/driver.py"
```

For network-facing sinks (SSRF, request smuggling, TLS verification), start the
app on loopback and use `peer_recorder.py` as the remote party.

## Observe

```bash
OBSERVE_CMD="tail -n 60 $LAB/driver.log"
```

Quote the traceback frame that names the cited sink (the deepest project frame,
not the test wrapper), plus the observed effect (status code, leaked content,
unexpected file read). An exception traceback that ends inside the cited
function is a quotable `verified` observation.
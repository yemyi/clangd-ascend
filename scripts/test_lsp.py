#!/usr/bin/env python3
"""Test Ascend C editor features using the project's real clangd configuration."""

import argparse
from pathlib import Path
from urllib.parse import unquote, urlparse

from check import LSPClient, format_diagnostics
from config import DEFAULT_CLANGD, PROJECT_DIR


def check_tensor(client, root, check_sdk):
    # Open an unsaved buffer so an installed project needs no copy of tests/.
    sample = PROJECT_DIR / "tests/global_tensor.asc"
    source = sample.read_text(encoding="utf-8")
    path = root / sample.name
    document = {"uri": path.as_uri()}
    client.notify("textDocument/didOpen", {
        "textDocument": {**document, "languageId": "cpp", "version": 1, "text": source}
    })
    diagnostics = client.wait_for_diagnostics(file_path=path)
    if any(d["severity"] == 1 for d in diagnostics[0]["diagnostics"]):
        raise RuntimeError("\n".join(format_diagnostics(diagnostics)))

    # Ask for completion and definition at tensor.SetGlob|alBuffer.
    prefix = source[:source.index("SetGlobalBuffer") + len("SetGlob")]
    position = {"line": prefix.count("\n"), "character": len(prefix.split("\n")[-1])}
    params = {"textDocument": document, "position": position}
    completions = client.request("textDocument/completion", params)["result"]
    if not any(item.get("filterText") == "SetGlobalBuffer" for item in completions["items"]):
        raise RuntimeError("GlobalTensor<half> completion is missing SetGlobalBuffer")
    locations = client.request("textDocument/definition", params)["result"] or []
    target = next((loc["uri"] for loc in locations
                   if loc["uri"].endswith(("/kernel_tensor.h", "/kernel_tensor_impl.h"))), None)
    if not target:
        raise RuntimeError(f"Expected SetGlobalBuffer in a CANN header, got {locations}")
    if check_sdk:
        # Only user mode configures the SDK outside the project's own tree.
        header = unquote(urlparse(target).path)
        client.open_file(header)
        diagnostics = client.wait_for_diagnostics(file_path=header)
        if any(d["severity"] == 1 for d in diagnostics[0]["diagnostics"]):
            raise RuntimeError("\n".join(format_diagnostics(diagnostics)))
        print(f"PASS opening {header}")

    # A UB pointer cannot be passed where SetGlobalBuffer requires GM.
    client.notify("textDocument/didChange", {
        "textDocument": {**document, "version": 2},
        "contentChanges": [{"text": source.replace("__gm__", "__ubuf__")}],
    })
    diagnostics = client.wait_for_diagnostics(file_path=path)
    if not any(d["severity"] == 1 and d["range"]["start"]["line"] == position["line"]
               for d in diagnostics[0]["diagnostics"]):
        raise RuntimeError("Expected an address space error at SetGlobalBuffer")


def check_launch(client, root):
    # The host-to-GM conversion is specific to launch arguments. In
    # particular it must not relax the checks on device function calls.
    path = root / "launch_checks.asc"
    source = """\
__global__ __vector__ void kernel(__gm__ int *p) {}
__aicore__ void device(__gm__ int *p) {}
__aicore__ void check_device(int *p) {
    device(p); // error
}
void launch(int *p, const int *c, float *f, __ubuf__ int *u) {
    kernel<<<1, nullptr, nullptr>>>(p);
    kernel<<<1, nullptr, nullptr>>>(c); // error
    kernel<<<1, nullptr, nullptr>>>(f); // error
    kernel<<<1, nullptr, nullptr>>>(u); // error
    kernel<<<"bad", nullptr, nullptr>>>(p); // error
}
"""
    client.notify("textDocument/didOpen", {
        "textDocument": {"uri": path.as_uri(), "languageId": "cpp", "version": 1, "text": source}
    })
    diagnostics = client.wait_for_diagnostics(file_path=path)
    expected = {i for i, line in enumerate(source.splitlines()) if "// error" in line}
    actual = {d["range"]["start"]["line"] for d in diagnostics[0]["diagnostics"]
              if d["severity"] == 1}
    if actual != expected:
        raise RuntimeError("Unexpected kernel launch diagnostics\n" +
                           "\n".join(format_diagnostics(diagnostics)))
    print("PASS host pointer launch, element type, const and address space checks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=PROJECT_DIR)
    parser.add_argument("--clangd", type=Path, default=DEFAULT_CLANGD)
    parser.add_argument("--check-sdk", action="store_true",
                        help="Also open the definition in the SDK (requires user configuration)")
    args = parser.parse_args()
    root = args.root.resolve()
    if not root.is_dir() or not args.clangd.is_file():
        parser.error("Provide an existing project directory and clangd binary")
    client = LSPClient(str(args.clangd.resolve()), str(root))
    try:
        client.initialize()
        check_tensor(client, root, args.check_sdk)
        check_launch(client, root)
        client.shutdown()
    except Exception as exc:
        client.close()
        raise SystemExit(f"FAIL {exc}") from exc
    print("PASS half, GlobalTensor completion, CANN definition and address space diagnostics")


if __name__ == "__main__":
    main()

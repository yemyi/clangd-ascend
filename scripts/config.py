#!/usr/bin/env python3
"""Shared compiler flags and editor configuration for Ascend C."""

import argparse
import json
import os
import platform
import re
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CLANGD = PROJECT_DIR / "build/bin/clangd"
DEFAULT_STUBS = PROJECT_DIR / "include/cce_stubs"


def default_cann():
    for name in ("ASCEND_HOME_PATH", "ASCEND_TOOLKIT_HOME"):
        if os.environ.get(name):
            return Path(os.environ[name])
    local = Path.home() / "Ascend/cann"
    return local if local.is_dir() else Path("/usr/local/Ascend/cann")


DEFAULT_CANN = default_cann()


def cann_layout(cann_path):
    arch = platform.machine()
    if arch not in ("aarch64", "x86_64"):
        raise ValueError(f"unsupported host architecture: {arch}")
    cann = Path(cann_path).expanduser().absolute()
    if (cann / "cann").is_dir():
        cann /= "cann"
    sdk = cann / f"{arch}-linux"
    if not (sdk / "asc/include/kernel_operator.h").is_file():
        raise ValueError(f"Ascend C headers not found in {sdk}; pass --cann-path")
    resources = cann / "tools/bisheng_compiler/lib/clang"
    wrappers = list(resources.glob("*/include/__clang_cce_runtime_wrapper.h"))
    if len(wrappers) != 1:
        raise ValueError(f"expected one BiSheng runtime wrapper under {resources}; pass --cann-path")
    return cann, sdk, wrappers[0].parent


def compile_flags(cann_path=DEFAULT_CANN, *, no_shim=False, stubs=DEFAULT_STUBS):
    _, sdk, resource = cann_layout(cann_path)
    flags = ["-xc++", "-std=c++20"]
    if platform.machine() == "x86_64":
        # The CCE frontend aliases __cce_half to __fp16. On x86 Clang
        # otherwise disallows that type in function signatures.
        flags += ["-Xclang", "-fnative-half-arguments-and-returns"]
    if not no_shim:
        flags += ["-include", str(stubs.resolve() / "cce_stubs.h")]

    paths = [sdk / "include", sdk / "asc", sdk / "asc/include"]
    paths += [sdk / "asc/include" / name for name in (
        "c_api", "basic_api", "aicpu_api", "simt_api", "adv_api", "adv_api/matmul",
        "interface", "tiling", "utils", "utils/debug", "micro_api", "tensor_api", "comm_api")]
    paths.append(sdk / "include/ascendc/highlevel_api")
    paths += [sdk / "asc/impl" / name for name in (
        "", "adv_api", "basic_api", "c_api", "micro_api", "simt_api", "utils")]
    paths += [sdk / "tikcpp/tikcfw" / name for name in (
        "", "lib", "lib/matmul", "impl", "interface")]
    # CANN 9.2 renamed the implementation directory for the same device.
    for device in ("dav_3510", "dav_c310"):
        base = sdk / "asc/impl/basic_api" / device
        paths += [base, base / "kfc"]
    # These are vendor headers. Newer Clang versions diagnose some of the
    # older template syntax in CANN's matmul headers outside system includes.
    flags += [f"-isystem{path}" for path in paths if path.is_dir()]
    # BiSheng also ships standard Clang headers. Keep clangd's matching
    # resource headers first for stddef.h, stdint.h and other host includes.
    flags += [f"-idirafter{resource}", "-ferror-limit=0", "-Wno-unknown-attributes",
              "-fms-extensions"]
    return flags


def add_arguments(parser):
    parser.add_argument("--cann-path", type=Path, default=DEFAULT_CANN)
    parser.add_argument("--clangd", type=Path, default=DEFAULT_CLANGD)
    parser.add_argument("--no-shim", action="store_true", help="Do not force-include cce_stubs.h")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    parser.add_argument("--stubs-dir", type=Path, default=DEFAULT_STUBS)
    parser.add_argument("--user", action="store_true", help="Configure matching files across projects")
    parser.add_argument("--check", action="store_true", help="Validate CANN without writing files")
    args = parser.parse_args()
    try:
        flags = compile_flags(args.cann_path, no_shim=args.no_shim, stubs=args.stubs_dir)
    except ValueError as error:
        parser.error(str(error))
    if args.check:
        return

    config = ("CompileFlags:\n  CompilationDatabase: None\n  Add:\n" +
              "".join(f"    - {json.dumps(flag)}\n" for flag in flags))
    if args.user:
        cann, _, _ = cann_layout(args.cann_path)
        # clangd can see either the SDK symlink or its versioned destination.
        roots = [re.escape(str(path)) for path in dict.fromkeys((cann, cann.resolve()))]
        patterns = [r".*\.asc", r".*\.ascend\..*"] + [root + "/.*" for root in roots]
        config = f"If:\n  PathMatch: {json.dumps(patterns)}\n\n" + config
        # When following definitions, the implementation file itself is the
        # main file. The public header normally defines this include guard.
        internal = [root + f"/{platform.machine()}-linux/asc/impl/.*" for root in roots]
        config += (f"---\nIf:\n  PathMatch: {json.dumps(internal)}\n"
                   "CompileFlags:\n  Add: [-D__ASCENDC_INCLUDE_INTERNAL_HEADERS__]\n")
        config_dir = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        config_path = config_dir / "clangd/config.yaml"
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(config)
        print(f"Generated {config_path}")
        return

    settings_path = Path(".vscode/settings.json")
    settings_path.parent.mkdir(exist_ok=True)
    settings = json.loads(settings_path.read_text()) if settings_path.exists() else {}
    settings["clangd.path"] = str(args.clangd.resolve())
    settings.setdefault("files.associations", {}).update({"*.asc": "cpp", "*.h": "cpp"})
    settings["editor.semanticHighlighting.enabled"] = True
    settings_path.write_text(json.dumps(settings, indent=4) + "\n")
    Path(".clangd").write_text(config)
    print(f"Generated .clangd and .vscode/settings.json in {Path.cwd()}")


if __name__ == "__main__":
    main()

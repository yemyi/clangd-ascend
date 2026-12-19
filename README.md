# clangd-ascend

clangd-ascend is a customized version of clangd for AscendC, providing code
completion, diagnostics, navigation, and other features for `.asc` files to aid
kernel development. It supports most AscendC builtin types, address spaces, and
kernel launch syntax. The headers in `include/cce_stubs/` provide declarations
for builtin functions.

clangd-ascend 是对 AscendC 定制的 clangd，能够为 `.asc` 文件提供代码补全、诊断、跳转等功能，为算子开发提供辅助。clangd-ascend 支持大部分 AscendC 的内建类型、地址空间和内核启动语法。`include/cce_stubs/` 中的头文件提供了内建函数的声明。

## 在 Linux / WSL 上使用

支持 x86_64 和 aarch64 主机。主机架构决定 LLVM 目标和 CANN 头文件路径，
设备端按 `dav-3510`（`__NPU_ARCH__=3510`）解析。编辑时只需要本机的
CANN Toolkit 头文件，无需 NPU 或驱动。该工具用于编辑器语义分析，
内建函数中有部分是模拟声明，实际编译和运行仍需使用毕昇及相应运行环境。

在仓库目录中构建并验证，需要 Git、CMake、Ninja、C++ 编译器、静态链接库和 Python 3.10+。
安装脚本使用 GNU Binutils 的 `readelf` 检查安装包架构。

```bash
./scripts/build-clangd.sh       # 可用 --jobs 4 限制内存占用
./scripts/develop.sh           # 为当前目录生成 .clangd 和 VS Code 配置
./scripts/test.sh              # 检查示例和桩头文件的诊断、语义高亮
python3 scripts/test_lsp.py     # 通过真实配置检查补全、跳转和错误诊断
./scripts/release.sh
```

默认依次查找 `ASCEND_HOME_PATH`、`ASCEND_TOOLKIT_HOME`、`~/Ascend/cann`
和 `/usr/local/Ascend/cann`。可以给安装、开发或测试脚本传入
`--cann-path "$HOME/Ascend"` 或 `--cann-path "$HOME/Ascend/cann"`。

## Installation

Run **one** of the following from the Ascend C project you want to edit.
Set `repo` to this repository's absolute path. Both modes install the binary,
Clang resource headers and editor stubs in `~/.ascend-clangd/`. CANN headers
stay in your local toolkit.

```bash
repo=/path/to/clangd-ascend
package="$repo/dist/ascend-clangd-$(uname -m).tar.gz"

# Project mode applies Ascend C flags to all source files in this directory.
"$repo/install.sh" --package "$package"

# User mode applies to *.asc, *.ascend.* and files under the selected CANN SDK.
"$repo/install.sh" --user --package "$package"
```

Project mode writes `.clangd` and updates `.vscode/settings.json` (standard JSON).
Use it for kernels in ordinary `.cpp` or `.h` files. User mode writes
`~/.config/clangd/config.yaml` (or `$XDG_CONFIG_HOME/clangd/config.yaml`).
Back up any existing clangd configuration before replacing it.

For user mode, point your editor at the **absolute** path to
`~/.ascend-clangd/bin/clangd` and associate `*.asc` with C++. In VS Code use
`clangd.path` and `files.associations`, then run **clangd: Restart language server**.

To verify user mode outside the repository, run this from an Ascend C project.
It opens an in-memory example, requests completion, follows the definition into
the CANN SDK and checks that passing a pointer from the wrong address space fails.

```bash
python3 "$repo/scripts/test_lsp.py" --root "$PWD" \
    --clangd "$HOME/.ascend-clangd/bin/clangd" --check-sdk
```

## License

Project code, including the editor stubs in `include/`, uses the [MIT License](LICENSE).
LLVM patches use [Apache-2.0 WITH LLVM-exception](patches/LICENSE), with the
full license text included in that file.
SDK headers are supplied by the user's local CANN installation under its
accompanying terms.
See [NOTICE](NOTICE) for component origins and redistribution notices.

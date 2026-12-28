# Rust 与 Tauri 工作树如何节省编译空间

同一个可信仓库的多个工作树反复编译相同依赖时，先查现有入口。目标是复用第三方依赖，验收时仍能确认运行的是当前树的程序。稀疏检出节省源码空间，无法约束 Cargo 的输出。

## 先决定是否共享

- 在各树的实际构建目录运行 `cargo metadata --format-version 1 --no-deps --offline --locked`，对照 `workspace_root`、`target_directory` 和可见的 `build_directory`。没有锁文件时不要用诊断命令新建它。核对脚本中的 `--target-dir`、`CARGO_TARGET_DIR`、`CARGO_BUILD_BUILD_DIR`、Cargo 配置和 npm 子命令。相同的相对路径可能落到不同树。自定义中间目录须单独核对，模板检测到 `CARGO_BUILD_BUILD_DIR` 会停止。
- 适合共享的是同一 Cargo 工作区、同一信任边界、工具链和构建参数相近且能串行使用同名程序的本地开发。已经有项目入口就先验证它。保留现有 sccache 等编译器缓存，不改全局配置。
- 不可信代码、要求干净构建的发布、并行验收同名程序、不同工作区或未验证的交叉编译要隔离。每项任务选独立绝对目录，构建和验收沿用同一路径。不能让环境变量或脚本里的旧覆盖指回共享目录。共享模式的 Cargo 锁不会保护编译完成后使用程序的测试进程。

## 项目选择接入时

仅在获准修改的目标项目中使用。模板适用于 macOS/Linux 标准 Git 主检出及其链接工作树。先确认主检出可写、`.local/cargo-target/` 已忽略、无同名路径冲突，且未配置其他工作区包装器。将 [命令入口](../templates/cargo-shared.sh) 与 [编译器转发脚本](../templates/rustc-worktree.sh) 一并放进目标仓库根的 `scripts/`，保留可执行位。两者随每棵树检出，不能共用一个全局脚本路径或从 Skill 目录直接运行。已有文件先对照，不覆盖。

```sh
./scripts/cargo-shared.sh cargo metadata --format-version 1 --no-deps --offline --locked
./scripts/cargo-shared.sh cargo build --locked --message-format=json
```

入口通过 Git 公共目录定位主检出的 `.local/cargo-target`。仅统一输出目录时，较旧工作树可能误用另一棵树的较新产物。每棵树使用自己路径下的 [RUSTC_WORKSPACE_WRAPPER](https://doc.rust-lang.org/cargo/reference/environment-variables.html#environment-variables-cargo-reads)，区分工作区成员的编译产物。依赖仍可复用。显式 `CARGO_TARGET_DIR` 用于隔离。模板用 Python 3 核对已有路径和待建目录，拒绝指回共享目录的别名、无法解析的链接及仅大小写或 Unicode 规范化形式不同的路径。选择与共享目录明确不同的隔离路径，不要让多棵树共用同一个覆盖值。

Tauri 和 npm 项目用入口包住整个构建与验收命令。检查脚本中写死的 `target/debug`、`target/release` 和 `bundle`。按实际 profile、目标三元组和包名定位程序，优先取构建消息中对应目标的 `executable`，把实际路径传给测试。共享的顶层同名程序仍会被替换，从构建到运行结束都需串行。把用法与隔离例外写进项目现有开发规范。

## 验证与空间核算

在本 Skill 目录运行 `python3 scripts/test_cargo_worktrees.py`，通过临时 Git 仓库测试目录别名和合法覆盖，不改项目目录。接入项目后另做以下验证。

1. 用隔离仓库的两个真实工作树，保持包名和版本相同，让程序分别输出 A、B。先编译 A，再写入并编译 B，最后不改 A 的源码重新编译 A。每次运行刚构建的程序，须依次得到 A、B、A。再测项目日常的 npm、Tauri 或测试入口。给第三次构建强行改时间戳会掩盖误用旧程序的问题。
2. 对比两次构建的结构化消息，按包来源核第三方 `compiler-artifact` 的 `fresh` 与本仓产物归属。检查是否又在各树生成额外输出目录。另验显式隔离路径、子目录、含空格路径和命令失败。误用其他树的程序或无法验证时恢复隔离。
3. 分列共享目录、各树独立产物和缓存大小，硬链接按设备和 inode 去重。比较相同输入的独立构建与共享构建，记录实际复用和代价。目录读数不能直接当作已释放空间。
4. 不自动迁移或删除旧目录，不对共享目录执行 `cargo clean`。入口仅拒绝最直接的清理命令，不能拦截别名和子脚本。回收另核使用者、验收引用、活跃写入和授权，保留唯一程序、打包结果及证据。

# enuma iCloud / App Store 辅助源码（纯源码存档）

本目录存档自 `mac-mini:~/enuma-icloud/src/` 同步的纯源码文件，**不含任何二进制、`.dylib`、凭证、密钥或备份文件**。

| 文件 | 用途 |
| --- | --- |
| `redwood_anisetted.mm` | 本机 Anisette / FairPlay 自动授权与启动扫描守护（显式 `--kernel-register`，等待 `/dev/hakios_fp` 就绪并支持竞态短退避重试） |
| `inject_store26.m` | 商店 / `passd` 注入库（`libredwood_store.dylib`，含 `g_is_passd` 防护） |
| `redwood_anisette_util.h` | 公共辅助头文件 |

## 来源与构建
- 来源：`mac-mini:~/enuma-icloud/src/`（iPadOS 17.7.11 `21H461` `arm64` 构建，4K 签名后通过 `scripts/assemble_rootfs_overlay.py` 打包至本地 `.cache/overlays/`，严禁将产物提交入 Git）。
- 构建说明：在 `mac-mini` 使用 CLT + `~/sdks` 编译为 `arm64-apple-ios17.0` 产物，经 `ldid` 签名并校验 CDHash 后更新本地 `owner-trust-nativemetal.bundle`。

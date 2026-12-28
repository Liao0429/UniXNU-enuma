#!/usr/bin/env python3
"""Rebuild bsd/netinet/{tcp_log,udp_log}.o and bsd/kern/uipc_socket.o with
DEVELOPMENT network log spam silenced (preserving runtime sysctl switches).
"""

import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess


DEVICE = Path(__file__).resolve().parents[2]
_PINNED_UNIXNU = DEVICE.parent / ".bk-cache/pinned-unixnu"
BASE = _PINNED_UNIXNU if _PINNED_UNIXNU.is_dir() else DEVICE.parent.parent / "UniXNU"
SOC = DEVICE.parent / "UniXNU-sm8250-common"
XNU = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced"))
SERIES = (
    BASE / "profiles/arch/arm64/patches/xnu/series",
    SOC / "patches/xnu/series",
    DEVICE / "patches/xnu/os-series",
    DEVICE / "patches/xnu/series",
)
UNITS = (
    ("bsd/netinet/tcp_log.c", "tcp_log.o", "bsd/netinet"),
    ("bsd/netinet/udp_log.c", "udp_log.o", "bsd/netinet"),
    ("bsd/kern/uipc_socket.c", "uipc_socket.o", "bsd/kern"),
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace_once(text, old, new, label):
    if text.count(old) != 1:
        raise ValueError(f"{label} source anchor differs: " + old.splitlines()[0])
    return text.replace(old, new, 1)


def apply_series(stage_tree, rel, output):
    git_env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(output))
    for listing in SERIES:
        if not listing.is_file():
            continue
        for line in listing.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            patch = (BASE / "kits/XnuPrelink" / line.split("/", 1)[1]
                     if line.startswith("xnu-prelink/")
                     else listing.parent / line)
            if not patch.is_file():
                continue
            if rel not in patch.read_text(errors="replace"):
                continue
            proc = subprocess.run(
                ["git", "apply", "--check", "--ignore-whitespace",
                 f"--include={rel}", str(patch)],
                cwd=stage_tree, env=git_env,
                capture_output=True, text=True,
            )
            if proc.returncode == 0:
                subprocess.run(
                    ["git", "apply", "--ignore-whitespace",
                     f"--include={rel}", str(patch)],
                    cwd=stage_tree, env=git_env, check=True,
                )


def stage_tcp_log(text):
    text = replace_once(
        text,
        "#if (DEVELOPMENT || DEBUG)\n"
        "#define TCP_LOG_ENABLE_DEFAULT \\\n"
        "    (TLEF_CONNECTION | TLEF_DST_LOCAL | TLEF_DST_GW | \\\n"
        "    TLEF_DROP_NECP | TLEF_DROP_PCB | TLEF_DROP_PKT | \\\n"
        "    TLEF_SYN_RXMT)\n"
        "#else /* (DEVELOPMENT || DEBUG) */\n"
        "#define TCP_LOG_ENABLE_DEFAULT 0\n"
        "#endif /* (DEVELOPMENT || DEBUG) */\n",
        "#define TCP_LOG_ENABLE_DEFAULT 0 /* enuma: quiet by default; use sysctl net.inet.tcp.log.enable */\n",
        "tcp_log.c",
    )
    return replace_once(
        text,
        "#if (DEVELOPMENT || DEBUG)\n"
        "#define TCP_LOG_THFLAGS_IF_FAMILY_DEFAULT (0xfffffffe & ~BIT(IFNET_FAMILY_LOOPBACK))\n"
        "#else /* (DEVELOPMENT || DEBUG) */\n"
        "#define TCP_LOG_THFLAGS_IF_FAMILY_DEFAULT 0\n"
        "#endif /* (DEVELOPMENT || DEBUG) */\n",
        "#define TCP_LOG_THFLAGS_IF_FAMILY_DEFAULT 0 /* enuma: quiet by default */\n",
        "tcp_log.c",
    )


def stage_udp_log(text):
    return replace_once(
        text,
        "#if (DEVELOPMENT || DEBUG)\n"
        "#define UDP_LOG_ENABLE_DEFAULT \\\n"
        "    (ULEF_CONNECTION | ULEF_DST_LOCAL | ULEF_DST_GW)\n"
        "#else /* (DEVELOPMENT || DEBUG) */\n"
        "#define UDP_LOG_ENABLE_DEFAULT 0\n"
        "#endif /* (DEVELOPMENT || DEBUG) */\n",
        "#define UDP_LOG_ENABLE_DEFAULT 0 /* enuma: quiet by default; use sysctl net.inet.udp.log.enable */\n",
        "udp_log.c",
    )


def stage_uipc_socket(text):
    text = replace_once(
        text,
        "\t\t\t\tif (necp_set_socket_domain_attributes(so, metadata.domain, metadata.domain_owner)) {\n"
        "\t\t\t\t\tprintf(\"connect() - failed necp_set_socket_domain_attributes\");\n"
        "\t\t\t\t}\n",
        "\t\t\t\tif (necp_set_socket_domain_attributes(so, metadata.domain, metadata.domain_owner)) {\n"
        "\t\t\t\t\t(void)0;\n"
        "\t\t\t\t}\n",
        "uipc_socket.c",
    )
    return replace_once(
        text,
        "\t\t\t\tif (necp_set_socket_domain_attributes(so, metadata.domain, metadata.domain_owner)) {\n"
        "\t\t\t\t\tprintf(\"connectx() - failed necp_set_socket_domain_attributes\");\n"
        "\t\t\t\t}\n",
        "\t\t\t\tif (necp_set_socket_domain_attributes(so, metadata.domain, metadata.domain_owner)) {\n"
        "\t\t\t\t\t(void)0;\n"
        "\t\t\t\t}\n",
        "uipc_socket.c",
    )


def build(headers, output):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    kdebug = load("enuma_kdebug_object", DEVICE / "profiles/enuma/kdebug-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)

    stage_tree = output / "xnu-stage"
    for rel, _, _ in UNITS:
        dst = stage_tree / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(XNU / rel, dst)
        apply_series(stage_tree, rel, output)

    tcp_src = stage_tree / "bsd/netinet/tcp_log.c"
    tcp_src.write_text(stage_tcp_log(tcp_src.read_text()))

    udp_src = stage_tree / "bsd/netinet/udp_log.c"
    udp_src.write_text(stage_udp_log(udp_src.read_text()))

    sock_src = stage_tree / "bsd/kern/uipc_socket.c"
    sock_src.write_text(stage_uipc_socket(sock_src.read_text()))

    env = dict(os.environ)
    for name in ("CCC_OVERRIDE_OPTIONS", "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH",
                 "OBJC_INCLUDE_PATH", "SDKROOT", "IPHONEOS_DEPLOYMENT_TARGET",
                 "MACOSX_DEPLOYMENT_TARGET"):
        env.pop(name, None)
    env["LC_ALL"] = "C"

    for rel, obj, iquote in UNITS:
        src = stage_tree / rel
        cwd, argv = kdebug.command(header_dir, src, output / obj)
        argv.extend(("-iquote", str(header_dir / "source" / iquote)))
        core.run(argv, cwd=cwd, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headers", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.headers.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()

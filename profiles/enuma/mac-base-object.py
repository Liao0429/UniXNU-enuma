#!/usr/bin/env python3
"""Rebuild security/mac_base.o with AMFI call 90 DYLD_INSERT_LIBRARIES allowlist
including Preferences and SpringBoard (replaces icloud-apps and appsync-coreservices bindfs).

Derived from patches/xnu/enuma-amfi-dyld-inject.patch (Kerfand-UniXNU-fuxi MIT).
Runs as a leaf object node so headers/xnu-objects caches remain intact.
"""

import argparse
import importlib.util
import os
from pathlib import Path


DEVICE = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("BK_SOURCE_TREE_XNU", "/opt/unixnu-sources/xnu-b7545ced")) / "security/mac_base.c"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("mac_base source anchor differs: " + old.splitlines()[0])
    return text.replace(old, new, 1)


AMFI_HOOK = """
\t/*
\t * Derived from Kerfand-UniXNU-fuxi/patches/xnu/fuxi-appleid-compat-inject.patch (MIT).
\t * Release 21H461 AMFI ignores amfi_get_out_of_my_way=1, so dyld4 strips
\t * DYLD_INSERT_LIBRARIES from platform binaries unless call 90 sets
\t * ALLOW_AT_PATH | ALLOW_PATH_VARS | ALLOW_ENV_VARS.
\t */
\tif (error == 0 && p != NULL && strcmp(target, "AMFI") == 0 && uap->call == 90 &&
\t    (strcmp(p->p_name, "locationd") == 0 ||
\t     strcmp(p->p_name, "SpringBoard") == 0 ||
\t     strcmp(p->p_name, "Preferences") == 0 ||
\t     strcmp(p->p_name, "mediaserverd") == 0 ||
\t     strcmp(p->p_name, "Music") == 0 ||
\t     strcmp(p->p_name, "itunescloudd") == 0 ||
\t     strcmp(p->p_name, "Weather") == 0 ||
\t     strcmp(p->p_name, "weatherd") == 0 ||
\t     strcmp(p->p_name, "WeatherWidget") == 0 ||
\t     strcmp(p->p_name, "Stocks") == 0 ||
\t     strcmp(p->p_name, "StocksWidget") == 0 ||
\t     strcmp(p->p_name, "Maps") == 0 ||
\t     strcmp(p->p_name, "Podcasts") == 0 ||
\t     strcmp(p->p_name, "Books") == 0 ||
\t     strcmp(p->p_name, "AppleTV") == 0 ||
\t     strcmp(p->p_name, "TV") == 0 ||
\t     strcmp(p->p_name, "Tips") == 0 ||
\t     strcmp(p->p_name, "Translate") == 0 ||
\t     strcmp(p->p_name, "AppStore") == 0 ||
\t     strcmp(p->p_name, "storekitd") == 0 ||
\t     strcmp(p->p_name, "passd") == 0 ||
\t     strcmp(p->p_name, "amsengagementd") == 0 ||
\t     strcmp(p->p_name, "jetpackassetd") == 0 ||
\t     strcmp(p->p_name, "bookassetd") == 0 ||
\t     strcmp(p->p_name, "bookdatastored") == 0 ||
\t     strncmp(p->p_name, "storebookkeeper", 15) == 0 ||
\t     strcmp(p->p_name, "tipsd") == 0 ||
\t     strcmp(p->p_name, "translationd") == 0 ||
\t     strncmp(p->p_name, "com.apple.weath", 15) == 0) &&
\t    csproc_get_platform_binary(p)) {
\t\tstruct {
\t\t\tuint64_t input;
\t\t\tuser_addr_t output;
\t\t} req;
\t\tuint64_t flags = 0;
\t\tif (copyin(uap->arg, &req, sizeof(req)) == 0 &&
\t\t    copyin(req.output, &flags, sizeof(flags)) == 0) {
\t\t\tflags |= (UINT64_C(1) << 0) | (UINT64_C(1) << 1) | (UINT64_C(1) << 6);
\t\t\tif (copyout(&flags, req.output, sizeof(flags)) != 0) {
\t\t\t\terror = EFAULT;
\t\t\t}
\t\t}
\t}
"""


def stage(text):
    if "strcmp(p->p_name, \"SpringBoard\")" in text and "strcmp(p->p_name, \"Preferences\")" in text and "strcmp(p->p_name, \"mediaserverd\")" in text:
        return text
    if "enuma-appleid-compat-inject" in text or "fuxi-appleid-compat-inject" in text:
        return replace_once(
            text,
            '\t     strcmp(p->p_name, "Music") == 0 ||\n',
            '\t     strcmp(p->p_name, "SpringBoard") == 0 ||\n'
            '\t     strcmp(p->p_name, "Preferences") == 0 ||\n'
            '\t     strcmp(p->p_name, "mediaserverd") == 0 ||\n'
            '\t     strcmp(p->p_name, "Music") == 0 ||\n',
        )
    text = replace_once(
        text,
        "#include <sys/param.h>\n",
        "#include <sys/param.h>\n#include <sys/codesign.h>\n",
    )
    text = replace_once(
        text,
        "\t\tmac_policy_list_unbusy();\n\t}\n\ndone:\n\treturn error;\n}\n",
        "\t\tmac_policy_list_unbusy();\n\t}\n\ndone:\n" + AMFI_HOOK + "\treturn error;\n}\n",
    )
    return text


def build(headers, output):
    core = load("enuma_core_node", DEVICE / "scripts/enuma_core_common.py")
    kdebug = load("enuma_kdebug_object", DEVICE / "profiles/enuma/kdebug-object.py")
    output.mkdir()
    header_dir = output / "headers"
    core.unpack_headers(headers, header_dir)
    source = output / "mac_base.c"
    source.write_text(stage(SOURCE.read_text()))
    cwd, argv = kdebug.command(header_dir, source, output / "mac_base.o")
    argv.extend(("-iquote", str(header_dir / "source/security"),
                 "-I", str(header_dir / "source")))
    env = dict(os.environ)
    for name in ("CCC_OVERRIDE_OPTIONS", "CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH",
                 "OBJC_INCLUDE_PATH", "SDKROOT", "IPHONEOS_DEPLOYMENT_TARGET",
                 "MACOSX_DEPLOYMENT_TARGET"):
        env.pop(name, None)
    env["LC_ALL"] = "C"
    core.run(argv, cwd=cwd, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headers", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.headers.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()

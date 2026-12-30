#!/usr/bin/env python3
"""Incremental private clang build for UniXNU's pinned Linux LLVM Ninja build."""
import argparse
import hashlib
from pathlib import Path
import shlex
import shutil
import subprocess

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('source', type=Path)
p.add_argument('patch', type=Path)
p.add_argument('prefix', type=Path)
args = p.parse_args()
src = args.source.resolve()
build = src / 'build'
out = args.prefix.resolve()
patch = args.patch.resolve()
newsrc = out / 'src'
if out.exists() or out.is_relative_to(src):
    p.error('Pass a new prefix outside the existing LLVM build')
targets = [
    ('clang/lib/Driver/ToolChains/Darwin.cpp', '3885ce06d23d53db1876c05a2486452358988c565783415ac4ca1edd4702cab2',
     'tools/clang/lib/Driver/CMakeFiles/obj.clangDriver.dir/ToolChains/Darwin.cpp.o'),
    ('llvm/lib/MC/MachObjectWriter.cpp', '062b68649a22b635ba28a1c3933f99cd479ca3771da2187269d362913add1151',
     'lib/MC/CMakeFiles/LLVMMC.dir/MachObjectWriter.cpp.o')]

def invoke(cmd, cwd=build):
    print('+', shlex.join([str(a) for a in cmd]), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)

def recipe(target):
    lines = subprocess.check_output(['ninja', '-t', 'commands', target], cwd=build, text=True)
    return shlex.split(lines.strip().splitlines()[-1])

for path, digest, _ in targets:
    if hashlib.sha256((src / path).read_bytes()).hexdigest() != digest:
        raise ValueError('Expected UniXNU Linux LLVM 58c46bae: ' + path)
    (newsrc / path).parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(src / path, newsrc / path)
invoke(['git', 'apply', '--check', '--whitespace=error-all', patch], newsrc)
invoke(['git', 'apply', '--whitespace=error-all', patch], newsrc)
objects = []
for path, _, target in targets:
    obj = out / Path(target).name
    cmd = recipe(target)
    if cmd[-2:] != ['-c', str(src / path)] or cmd[cmd.index('-o') + 1] != target:
        raise ValueError('Unexpected compiler recipe')
    cmd[-1] = str(newsrc / path)
    for flag, value in [('-MT', obj), ('-MF', str(obj)+'.d'), ('-o', obj)]:
        cmd[cmd.index(flag)+1] = str(value)
    cmd[1:1] = ['-iquote', str((src / path).parent)]
    invoke(cmd)
    objects.append(str(obj))

link = recipe('bin/clang-24')
if link[:2] != [':', '&&'] or link[-2:] != ['&&', ':']:
    raise ValueError('Unexpected linker recipe')
link = link[2:-2]
if link[link.index('-o')+1] != 'bin/clang-24' or '&&' in link:
    raise ValueError('Unsupported clang link command')
(out/'bin').mkdir()
(out/'lib').mkdir()
(out/'lib/clang').symlink_to(build/'lib/clang', target_is_directory=True)
compiler = out/'bin/clang-24'
link[link.index('-o')+1] = str(compiler)
link[link.index('-o'):link.index('-o')] = objects
invoke(link)
for name in ['clang','clang++']:
    (out/'bin'/name).symlink_to(compiler.name)
invoke([compiler, '--version'])
print('Private compiler:', compiler)

"""The tunnel program of the MCP button (Z 2.19.126.63): Setup fetches cloudflared once into the bin folder at the top of Zygote, and the MCP button finds it there (or on the PATH).

Plain Python, no Qt. Setup is the only caller and a person started it. Nothing here runs by itself, nothing stays running, and nothing is fetched when the program is already there.
The file comes from the program's own releases page (data/mcp.json, "fetch"). The release page publishes no checksum next to the file, so none is checked (said in the notes)."""
import json
import os
import platform
import shutil
import stat
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / 'bin'
MCP_FILE = ROOT / 'app' / 'data' / 'mcp.json'


def settings():
    """The tunnel and fetch parts of data/mcp.json (read by hand, written by hand)."""
    data = json.loads(MCP_FILE.read_text(encoding='utf-8'))
    return data['tunnel'], data['fetch']


def program_file(program):
    """The file name of the program on this system (cloudflared.exe on Windows)."""
    return program + ('.exe' if os.name == 'nt' else '')


def installed(program, folder=None):
    """The full path of the program when Setup put it in the bin folder, else None. (The PATH is looked at by the caller.)"""
    path = Path(folder or BIN) / program_file(program)
    return str(path) if path.is_file() else None


def asset_for(assets, system=None, machine=None):
    """The release file name for this operating system and chip, from the hand-written list. Raises RuntimeError (with the words) when this system is not in the list."""
    system = (system or platform.system()).lower()
    machine = (machine or platform.machine()).lower()
    chip = {'amd64': 'amd64', 'x86_64': 'amd64', 'arm64': 'arm64', 'aarch64': 'arm64', 'x86': '386', 'i386': '386', 'i686': '386', 'armv7l': 'arm', 'armv6l': 'arm'}.get(machine, machine)
    key = f'{system}-{chip}'
    if key not in assets:
        raise RuntimeError(f'No cloudflared download is listed for {system} on {machine}. Install it by hand and put it on the PATH.')
    return assets[key]


def unpack(downloaded, name, target):
    """A .tgz (macOS) holds the program inside: take that one file out. Any other file is the program itself."""
    if name.endswith('.tgz'):
        with tarfile.open(downloaded) as archive:
            member = next((one for one in archive.getmembers() if one.isfile() and Path(one.name).name.startswith('cloudflared')), None)
            if member is None:
                raise RuntimeError(f'{name} holds no cloudflared file.')
            with archive.extractfile(member) as source, open(target, 'wb') as out:
                shutil.copyfileobj(source, out)
    else:
        shutil.copyfile(downloaded, target)
    target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def fetch(folder=None, opener=None, system=None, machine=None):
    """Put the program in the bin folder unless it is already there or on the PATH. Returns the sentence Setup shows. Raises RuntimeError (with the words) when it cannot."""
    tunnel, fetching = settings()
    program = tunnel['program']
    on_path = shutil.which(program)
    if on_path:
        return f'{program} is already on this computer ({on_path}).'
    folder = Path(folder or BIN)
    there = installed(program, folder)
    if there:
        return f'{program} is already in {folder.name}.'
    name = asset_for(fetching['assets'], system, machine)
    address = fetching['base'].rstrip('/') + '/' + name
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as scratch:
        downloaded = Path(scratch) / name
        try:
            with (opener or urllib.request.urlopen)(address, timeout=120) as reply, open(downloaded, 'wb') as out:
                shutil.copyfileobj(reply, out)
        except OSError as error:
            raise RuntimeError(f'{program} could not be fetched from {address} ({error}). The MCP button works on this computer only until it is installed.') from error
        unpack(downloaded, name, folder / program_file(program))
    return f'{program} was fetched into {folder.name} for the MCP button.'

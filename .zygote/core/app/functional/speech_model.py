"""The listener's speech model (Z 2.19.86): one download, made by Setup (a person ran Setup: that is the action), into .zygote\\models. Nothing here runs by itself and nothing is left behind:
the ZIP is read from memory, unpacked beside the target and moved into place only when whole. A failure says why and leaves no half model."""
import io
import shutil
import urllib.request
import zipfile
from pathlib import Path

from functional import core


class SpeechModelError(RuntimeError):
    pass


def present(target=None):
    """True when the model folder exists and holds the model (its am\\ folder)."""
    return (Path(target or core.SPEECH_MODEL_DIR) / 'am').is_dir()


def download(url):
    """The bytes of the model ZIP. Any network failure is said in plain words."""
    try:
        with urllib.request.urlopen(url, timeout=60) as reply:
            return reply.read()
    except (OSError, ValueError) as error:
        raise SpeechModelError(f'The speech model could not be downloaded from {url}: {error}') from error


def top_folder(names):
    """The single folder a model ZIP keeps everything in (vosk-model-small-en-us-0.15/...), or '' when the files sit at the top."""
    tops = {name.split('/')[0] for name in names if name.strip('/')}
    return tops.pop() if len(tops) == 1 and any('/' in name for name in names) else ''


def install(target=None, url=None, fetch=None):
    """Put the model at `target`. Returns a sentence for Setup to show. `fetch(url)` gives the ZIP's bytes (tests replace it)."""
    target = Path(target or core.SPEECH_MODEL_DIR)
    if present(target):
        return 'The speech model is already here.'
    data = (fetch or download)(url or core.SPEECH_MODEL_URL)
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise SpeechModelError(f'The speech model file is not a ZIP: {error}') from error
    names = archive.namelist()
    top = top_folder(names)
    staging = target.with_name(target.name + '.partial')
    shutil.rmtree(staging, ignore_errors=True)
    archive.extractall(staging)
    source = staging / top if top else staging
    if not (source / 'am').is_dir():
        shutil.rmtree(staging, ignore_errors=True)
        raise SpeechModelError('The downloaded file is not a speech model (it has no am folder).')
    shutil.rmtree(target, ignore_errors=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(source), str(target))
    shutil.rmtree(staging, ignore_errors=True)
    return f'The speech model was put in {target} ({len(data) // (1024 * 1024)} MB).'

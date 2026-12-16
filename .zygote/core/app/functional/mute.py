"""Pause mutes the computer's sound AND its microphone, Play gives both back (Z 2.19.95 the sound; Z 2.19.101 the microphone: a pause usually means someone walked in, and the chat
must not hear side talk). One small class for each operating system, chosen by `sys.platform`; one object for the speakers, one for the microphone.

Only Windows has a way to do it without starting a process: the pycaw package (the Windows core audio library, loaded only on Windows, only when asked).
Everywhere else `Muter` answers "not available" and the words are still sent: nothing is guessed and no process is started. A sound that was already muted
before Pause is NEVER un-muted by Play: `mute()` remembers whether it was the one that muted it.
"""
import sys


class Muter:
    """The base: no way to mute here. `mute()` returns True when the sound is now muted by this call or was before; False when it cannot be done."""
    name = 'none'

    def __init__(self, device='speakers'):
        self.device = device                                    # 'speakers' (the sound) or 'microphone'
        self.we_muted = False                                   # True only while the sound is muted BECAUSE of Pause

    def is_muted(self):
        raise NotImplementedError

    def set_muted(self, on):
        raise NotImplementedError

    def available(self):
        return False

    def mute(self):
        """Pause: mute the sound. Returns 'muted', 'was muted' (already muted: left alone) or 'unavailable'."""
        if not self.available():
            return 'unavailable'
        if self.is_muted():
            self.we_muted = False
            return 'was muted'
        self.set_muted(True)
        self.we_muted = True
        return 'muted'

    def restore(self):
        """Play: un-mute only when Pause muted it. Returns 'restored', 'left muted' (it was muted before Pause) or 'unavailable'."""
        if not self.available():
            return 'unavailable'
        if not self.we_muted:
            return 'left muted' if self.is_muted() else 'restored'
        self.set_muted(False)
        self.we_muted = False
        return 'restored'


class WindowsMuter(Muter):
    name = 'windows'

    def __init__(self, device='speakers'):
        super().__init__(device)
        self.volume = None

    def endpoint(self):
        from pycaw.pycaw import AudioUtilities
        if self.device == 'microphone':
            return self.microphone_volume(AudioUtilities.GetMicrophone())       # Z 2.19.101: the default recording device; a missing one is a loud error, never a guess
        return AudioUtilities.GetSpeakers().EndpointVolume          # Z 2.19.96: pycaw 20260927 hands back a wrapper whose EndpointVolume IS the volume interface (no Activate on it)

    @staticmethod
    def microphone_volume(device):
        """Z 2.19.126.30: GetMicrophone() hands back the raw device (a POINTER(IMMDevice)) with no EndpointVolume on it (the speakers' call returns a wrapper that has one): the volume interface is asked of the device itself."""
        if hasattr(device, 'EndpointVolume'):
            return device.EndpointVolume
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import IAudioEndpointVolume
        return cast(device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))

    def available(self):
        try:
            import pycaw.pycaw  # noqa: F401
        except ImportError:
            return False
        return True

    def is_muted(self):
        return bool(self.endpoint().GetMute())

    def set_muted(self, on):
        self.endpoint().SetMute(1 if on else 0, None)


class MuteHold:
    """Z 2.20.25.29 (Luis): the ONE owner of the mute. The speakers and the microphone are shared by every chat window of this Zygote, and each muter remembers only one "I muted it": a second window that pressed
    Pause overwrote that memory and its Play then un-muted the wrong way. So only the window that muted may press Pause or Play of the mute; the others only SHOW that it is muted (and by whom).
    The owner is a (key, name) pair; it is memory only."""

    def __init__(self):
        self.owner = None

    def take(self, key, name):
        self.owner = (key, name)

    def release(self, key):
        if self.owner is not None and self.owner[0] == key:
            self.owner = None

    def other(self, key):
        """The name of the window that holds the mute when it is not `key`, else None."""
        return self.owner[1] if self.owner is not None and self.owner[0] != key else None


HOLD = MuteHold()


def make_muter(platform=None, device='speakers'):
    """The muter of this operating system for the speakers or the microphone (the base one, which says unavailable, for every other)."""
    platform = platform or sys.platform
    if platform == 'win32':
        return WindowsMuter(device)
    return Muter(device)

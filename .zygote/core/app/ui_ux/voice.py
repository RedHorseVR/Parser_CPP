"""The mic button's parts (Z 2.19.64): what was said becomes a command (words from data\\voice_commands.json), the commands that need an answer ask first, and the toasts are
spoken. Nothing here starts by itself: the main window makes these when the mic button is pushed in and drops them when it is pushed out.

VoiceCommands  reads the words and says which command a sentence holds.
Conversation   the rules of conduct: a command that needs no question happens, one that does is asked and waits for "confirmation" (or the Confirm button).
Speaker        says a text out loud (Qt text to speech); tells loudly when this computer has no voice.
Listener       the ears (Z 2.19.86): microphone -> Vosk -> sentences that start with the wake phrase. Its `hear` is the one door."""
import json
import re
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from functional import core


def words_of(text):
    """Lower case words, no punctuation: 'Okay, Update core!' gives 'okay update core'."""
    return ' '.join(re.findall(r"[a-z0-9']+", (text or '').lower()))


class VoiceCommands:
    def __init__(self, data):
        self.commands = data['commands']
        self.confirm_words = [words_of(word) for word in data['confirm_words']]
        self.stop_words = [words_of(word) for word in self.commands['stop']['words']]
        self.wake_words = [words_of(word) for word in data['wake_words']]
        self.dialog_words = [words_of(word) for word in data.get('dialog_words', [])]          # Z 2.19.90: the words of dialog buttons the recognizer must know (it only returns what is in its grammar)

    @classmethod
    def load(cls):
        """From data\\voice_commands.json. Unreadable or malformed: it says so (nothing is guessed)."""
        path = core.VOICE_COMMANDS_FILE
        try:
            return cls(json.loads(path.read_text(encoding='utf-8')))
        except (OSError, ValueError, KeyError) as error:
            raise core.ZygoteError(f'The voice command list {path} cannot be read: {error}') from error

    def has(self, said, phrases):
        """Whole words of `phrases` inside what was said (the longest phrase counts first)."""
        text = f' {words_of(said)} '
        return any(f' {phrase} ' in text for phrase in sorted(phrases, key=len, reverse=True))

    def command_in(self, said):
        """The name of the command in a sentence, or None. The longest matching phrase wins ('stop the run' over 'run')."""
        text = f' {words_of(said)} '
        best, length = None, 0
        for name, spec in self.commands.items():
            for phrase in spec['words']:
                phrase = words_of(phrase)
                if f' {phrase} ' in text and len(phrase) > length:
                    best, length = name, len(phrase)
        return best

    def has_wake(self, said):
        """True when the sentence starts with the wake phrase (alone or with a command after it)."""
        text = words_of(said)
        return any(text == wake or text.startswith(wake + ' ') for wake in self.wake_words)

    def after_wake(self, said, waiting):
        """What follows the wake phrase ('hey zygote run' gives 'run'), '' when the wake phrase is said alone, None when the sentence does not start with it. While a question waits for its
        answer (`waiting`), the answer needs no wake phrase."""
        text = words_of(said)
        for wake in sorted(self.wake_words, key=len, reverse=True):
            if text == wake or text.startswith(wake + ' '):
                return text[len(wake):].strip()
        return text if waiting else None

    def grammar(self):
        """Every sentence the recognizer may return: the wake phrase followed by each command phrase, and the confirm words alone; anything else it hears is '[unk]' and is dropped."""
        phrases = [f'{wake} {words_of(phrase)}' for wake in self.wake_words for spec in self.commands.values() for phrase in spec['words']]
        spoken = [f'{wake} {word}' for wake in self.wake_words for word in self.dialog_words]
        return sorted(set(phrases + spoken + list(self.wake_words) + self.confirm_words + ['[unk]']))

    def confirms(self, said):
        return self.has(said, self.confirm_words)

    def stops(self, said):
        return self.has(said, self.stop_words)

    def says(self, name):
        """The short answer spoken when the command is carried out (from the data: 'Okay, running.')."""
        return self.commands[name]['says']

    def busy(self, name):
        """What is said when the command's button cannot act now (from the data: 'Already running.')."""
        return self.commands[name]['busy']

    def needs_question(self, name, auto_install):
        rule = self.commands[name]['confirm']
        return (not auto_install) if rule == 'unless_auto_install' else bool(rule)


class DialogVoice:
    """Spoken presses of the buttons of the dialog that is open (Z 2.19.90): ONE function for every dialog of Zygote. "Hey Zygote, cancel" presses the button of the open dialog whose
    words are "cancel". The dialog is whatever Qt says is the open one (a modal dialog, or the active dialog window); its buttons are read from it now (nothing is listed in the code).
    Only push buttons: a check box is not pressed by voice (not now). When two buttons carry the same words nothing is pressed."""

    @staticmethod
    def open_dialog():
        widget = QApplication.activeModalWidget()
        if widget is None:
            widget = QApplication.activeWindow()
        return widget if isinstance(widget, QDialog) else None

    @staticmethod
    def buttons(dialog):
        """The push buttons the person could press now: shown, enabled, with words."""
        return [button for button in dialog.findChildren(QPushButton) if button.isVisible() and button.isEnabled() and words_of(button.text())]

    @classmethod
    def match(cls, dialog, said):
        """The buttons of the dialog whose whole words are what was said (after the wake phrase)."""
        wanted = words_of(said)
        return [button for button in cls.buttons(dialog) if words_of(button.text()) == wanted]


class Conversation:
    """`do(name)` carries a command out; `ask(name)` shows the question (a pop-up with Confirm) ; `closed()` takes the question away; `auto_install()` says whether Auto install is ticked.
    `dialog(said)` (Z 2.19.90) is asked first when no question of ours waits: it presses a button of the open dialog when the words are that button's, and says what it did ('pressed', 'ambiguous'
    or None when no dialog button was meant)."""

    def __init__(self, commands, do, ask, closed, auto_install, dialog=None):
        self.commands, self.do, self.ask, self.closed, self.auto_install = commands, do, ask, closed, auto_install
        self.dialog = dialog or (lambda said: None)
        self.pending = None

    def is_waiting(self):
        return self.pending is not None

    def hear(self, said):
        """One sentence from the listener. Returns what happened: 'done', 'asked', 'confirmed', 'dropped' or 'ignored'."""
        if self.pending is not None:
            if self.commands.confirms(said):
                return self.confirm()
            if self.commands.stops(said):
                self.drop()
                return 'dropped'
            return 'ignored'                                   # "okay" and anything else is not an answer
        result = self.dialog(said)
        if result is not None:
            return result                                     # the words were a button of the open dialog
        name = self.commands.command_in(said)
        if name is None:
            return 'ignored'
        if self.commands.needs_question(name, self.auto_install()):
            self.pending = name
            self.ask(name)
            return 'asked'
        self.do(name)
        return 'done'

    def confirm(self):
        """The Confirm button or the confirm words: the waiting command happens."""
        name, self.pending = self.pending, None
        if name is None:
            return 'ignored'
        self.closed()
        self.do(name)
        return 'confirmed'

    def drop(self):
        """The question is cancelled (the Cancel button or a stop word): nothing happens."""
        self.pending = None
        self.closed()


class Speaker:
    """Says texts out loud with Qt text to speech (the computer's own voice: nothing is sent anywhere)."""

    def __init__(self):
        from PySide6.QtTextToSpeech import QTextToSpeech
        self.voice = QTextToSpeech()
        self.problem = '' if self.voice.availableEngines() else 'this computer has no text to speech voice'
        self.voice.errorOccurred.connect(self.failed)

    def failed(self, _reason, message):
        """The voice broke: it stays quiet from now on, and the next mic press says why."""
        self.problem = message or 'the voice failed'

    def say(self, text):
        if not self.problem:
            self.voice.say(text)

    def is_speaking(self):
        """True while the voice is talking (read when asked: no signal, no timer)."""
        from PySide6.QtTextToSpeech import QTextToSpeech
        return not self.problem and self.voice.state() == QTextToSpeech.State.Speaking

    def stop(self):
        if not self.problem:
            self.voice.stop()


class Listener(QObject):
    """The ears (Z 2.19.86). While the mic button is pushed in, the microphone's sound arrives as events (Qt audio, no timer), goes to the speech recognizer (Vosk, a library inside this program: no
    process is started) and comes out as sentences. A sentence that does not start with the wake phrase is thrown away on the spot: nothing of background talk is kept or logged. The recognizer
    only knows the command sentences (a grammar built from data\\voice_commands.json), so everything else comes back as nothing.
    `heard(text)` carries the words after the wake phrase; `failed(text)` carries a loud problem (no model, no microphone, the microphone stopped)."""
    heard = Signal(str)
    overheard = Signal(str)       # every sentence that started with the wake phrase, as heard (for the toast: so the person can check the words)
    failed = Signal(str)
    RATE = 16000

    def __init__(self, parent, commands, waiting=None, model_dir=None, muted=None):
        super().__init__(parent)
        self.commands = commands
        self.waiting = waiting or (lambda: False)
        self.muted = muted or (lambda: False)             # Z 2.19.89: true while Zygote itself speaks: its own voice must not be heard as a command
        self.model_dir = Path(model_dir or core.SPEECH_MODEL_DIR)
        self.recognizer = None
        self.source = None
        self.stream = None
        self.device = None
        self.devices = None

    def problem(self):
        """Why this listener cannot start, or '' when it can."""
        if not (self.model_dir / 'am').is_dir():
            return f'the speech model is not installed ({self.model_dir}); run Setup once'
        try:
            import vosk                                   # noqa: F401
        except ImportError as error:
            return f'the speech library is not installed ({error}); start Zygote again so the environment is built'
        return ''

    def available(self):
        return not self.problem()

    def start(self):
        """Open the recognizer and the microphone. False (and `failed` said) when either cannot be opened."""
        why = self.problem()
        if not why:
            why = self.open_recognizer() or self.open_microphone()
        if why:
            self.failed.emit(why)
            return False
        return True

    def open_recognizer(self):
        import vosk
        vosk.SetLogLevel(-1)
        try:
            self.recognizer = vosk.KaldiRecognizer(vosk.Model(str(self.model_dir)), self.RATE, json.dumps(self.commands.grammar()))
        except Exception as error:                        # the library raises plain Exception for a model it cannot read
            return f'the speech model cannot be read ({error})'
        return ''

    def open_microphone(self):
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
        self.device = QMediaDevices.defaultAudioInput()
        if self.device.isNull():
            return 'this computer has no microphone'
        audio = QAudioFormat()
        audio.setSampleRate(self.RATE)
        audio.setChannelCount(1)
        audio.setSampleFormat(QAudioFormat.Int16)
        self.source = QAudioSource(self.device, audio, self)
        self.devices = QMediaDevices(self)                # Z 2.19.88: the microphone's state-change signal is not used (PySide cannot convert its QAudio.State argument on this computer); a microphone going away is told by the list of microphones changing
        self.devices.audioInputsChanged.connect(self.check_microphone)
        self.stream = self.source.start()                 # a pull device: its readyRead says when sound is there
        if self.stream is None:
            return 'the microphone could not be opened'
        self.stream.readyRead.connect(self.sound_ready)
        return ''

    def sound_ready(self):
        self.feed(bytes(self.stream.readAll()))

    def feed(self, sound):
        """A piece of sound goes to the recognizer; a finished sentence goes to `hear`. The sound is not kept."""
        if self.recognizer is None:
            return
        if self.muted():
            self.recognizer.Reset()                       # Zygote is speaking: this sound is its own voice, thrown away; listening starts clean when it is done
            return
        if self.recognizer.AcceptWaveform(sound):
            self.hear(json.loads(self.recognizer.Result()).get('text', ''))

    def hear(self, sentence):
        """The one door of the sentences. Without the wake phrase (and with no question waiting) the sentence is dropped: not kept, not logged."""
        said = words_of(sentence)
        if said in ('', 'unk'):
            return                                                    # the recognizer's own word for "no command was said"
        if self.commands.has_wake(sentence) or self.waiting():           # Z 2.19.89: an answer heard while a question waits is shown (and so logged) too: a confirmation that was heard or not is no longer a guess
            self.overheard.emit(said)
        command = self.commands.after_wake(sentence, self.waiting())
        if command:
            self.heard.emit(command)

    def check_microphone(self):
        """The list of microphones changed (one was unplugged or taken): when the one in use stopped with an error, or is no longer there, it is said loudly."""
        from PySide6.QtMultimedia import QAudio
        source = self.source
        if source is not None and (source.error() != QAudio.NoError or source.state() == QAudio.StoppedState):
            self.failed.emit('the microphone stopped working')

    def stop(self):
        """Pushed out or the project closes: the microphone and the recognizer are let go."""
        source, devices, self.source, self.devices, self.recognizer = self.source, self.devices, None, None, None
        if devices is not None:
            devices.audioInputsChanged.disconnect(self.check_microphone)
        if source is not None:
            source.stop()


def mic_icon(color='#e6e6e6', size=22):
    """A drawn microphone (the capsule, the cradle, the stem and the foot) on a small picture."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(size / 12)
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(QRectF(size * 0.37, size * 0.08, size * 0.26, size * 0.46), size * 0.13, size * 0.13)
    painter.setBrush(Qt.NoBrush)
    painter.drawArc(QRectF(size * 0.24, size * 0.26, size * 0.52, size * 0.42), 180 * 16, 180 * 16)
    painter.drawLine(int(size * 0.5), int(size * 0.68), int(size * 0.5), int(size * 0.86))
    painter.drawLine(int(size * 0.34), int(size * 0.88), int(size * 0.66), int(size * 0.88))
    painter.end()
    return QIcon(pixmap)

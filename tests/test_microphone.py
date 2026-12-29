import runpy
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

DEVICES = [
    {"index": 0, "name": "system default mic", "hostapi": 2, "default_samplerate": 22050.0},
    {"index": 1, "name": "MME mic", "hostapi": 0, "default_samplerate": 44100.0},
    {"index": 2, "name": "WASAPI mic", "hostapi": 1, "default_samplerate": 48000.0},
]


class FakeSoundDevice(types.ModuleType):
    """Stands in for sounddevice, and notes which mic was opened."""

    PortAudioError = type("PortAudioError", (Exception,), {})

    def __init__(self):
        super().__init__("sounddevice")
        self.systems = [
            {"name": "MME", "default_input_device": 1},
            {"name": "Windows WASAPI", "default_input_device": 2},
            {"name": "Other", "default_input_device": 0},
        ]
        self.opened = None

    def query_devices(self, device=None, kind=None):
        return DEVICES[0 if device is None else device]

    def query_hostapis(self, index=None):
        return self.systems if index is None else self.systems[index]

    def InputStream(self, **settings):
        self.opened = settings
        return FakeStream()


class FakeStream:
    def __enter__(self):
        # As if Ctrl+C were pressed as soon as the mic opened.
        raise KeyboardInterrupt

    def __exit__(self, *error):
        pass


@pytest.fixture
def fake_sd(monkeypatch):
    fake = FakeSoundDevice()
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    sys.modules.pop("pitch_tracker.microphone", None)
    yield fake
    # Otherwise later tests would get the copy that imported the fake.
    sys.modules.pop("pitch_tracker.microphone", None)


def run_live(monkeypatch, *options):
    monkeypatch.setattr(sys, "argv", ["pitch_tracker", "--live", *options])
    runpy.run_module("pitch_tracker", run_name="__main__")


@pytest.mark.parametrize("options, device, sample_rate, system", [
    ([], 0, 22050, "Other"),
    (["--audio-system", "mme"], 1, 44100, "MME"),
    (["--audio-system", "wasapi"], 2, 48000, "Windows WASAPI"),
])
def test_opens_the_right_microphone(
    fake_sd, monkeypatch, capsys, options, device, sample_rate, system
):
    run_live(monkeypatch, *options)
    assert fake_sd.opened["device"] == device
    assert fake_sd.opened["samplerate"] == sample_rate
    assert f"Audio system: {system}\n" in capsys.readouterr().out


@pytest.mark.parametrize("error", [None, KeyboardInterrupt, RuntimeError])
def test_run_length_is_measured_however_the_run_ends(fake_sd, monkeypatch, error):
    class OpenStream(FakeStream):
        def __enter__(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr(fake_sd, "InputStream", lambda **settings: OpenStream())
    from pitch_tracker.microphone import LiveSession

    session = LiveSession(None, lambda pitch, note: None)
    try:
        with session.listening():
            time.sleep(0.1)
            if error is not None:
                raise error
    except (KeyboardInterrupt, RuntimeError):
        pass
    # The upper limit is loose because a busy computer can be slow to wake up.
    assert 0.09 < session.run_seconds < 5
    assert not session.tracker.running


def test_missing_audio_system_is_a_clear_error(fake_sd, monkeypatch, capsys):
    fake_sd.systems = [{"name": "ALSA", "default_input_device": 0}]
    with pytest.raises(SystemExit):
        run_live(monkeypatch, "--audio-system", "wasapi")
    assert "Windows WASAPI is not available on this computer" in capsys.readouterr().err
    assert fake_sd.opened is None


def test_audio_system_without_a_microphone_is_a_clear_error(fake_sd, monkeypatch, capsys):
    fake_sd.systems[0]["default_input_device"] = -1
    with pytest.raises(SystemExit):
        run_live(monkeypatch, "--audio-system", "mme")
    assert "MME has no default microphone" in capsys.readouterr().err
    assert fake_sd.opened is None


@pytest.mark.parametrize("options, message", [
    (["440", "--audio-system", "mme"], "only works with --live"),
    (["--live", "--audio-system", "asio"], "invalid choice"),
])
def test_wrong_use_of_the_option_is_an_error(options, message):
    result = subprocess.run(
        [sys.executable, "-m", "pitch_tracker", *options],
        cwd=Path(__file__).parent.parent, capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert message in result.stderr

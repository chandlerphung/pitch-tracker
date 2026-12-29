# Pitch Tracker

A Python app that detects musical pitch, working toward a real-time singing trainer.
The pitch detection is written from scratch using autocorrelation.

**Status:** early. It detects the pitch of generated tones, prints the notes in a WAV file over time,
and has a first version of live microphone mode. Detection has been checked on generated sounds and
one recording of one voice. Live mode has been tried with one voice on
one computer. The delay from the voice starting to the first pitch on screen was about 160 to 220 ms,
depending on the audio system and terminal.
See [ROADMAP.md](ROADMAP.md).

## Setup (Windows PowerShell, Python 3.12)
```
python -m venv .venv-win
.venv-win\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Use
```
python -m pitch_tracker 440
python -m pitch_tracker --file recording.wav
python -m pitch_tracker --live
python -m pitch_tracker --live --audio-system wasapi
python -m pytest
```
WAV files must be 16-bit, mono or stereo.
Live mode uses the default microphone. `--audio-system` picks a Windows audio system: `mme` or `wasapi`. Press Ctrl+C to stop and see a latency report. Run it in Windows PowerShell, not WSL.

## How it works
A note is a sound wave that repeats. The detector compares the wave with delayed copies
of itself and finds the shortest delay where they line up. Sample rate divided by that
delay gives the frequency, which is then matched to the nearest note.

Built with Claude Code. I set the direction, requirements, and design decisions.

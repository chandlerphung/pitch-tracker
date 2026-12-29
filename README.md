# Pitch Tracker

A Python app that detects musical pitch, working toward a real-time singing trainer.
The pitch detection is written from scratch using autocorrelation.

**Status:** early. It detects the pitch of generated tones, prints the notes in a WAV file over time,
shows the note you sing into a microphone, and draws your pitch as a moving line in a window.
It can also scroll the melody from a MIDI file past your pitch line, and score your singing.
Detection has been checked on generated sounds and one recording of one voice. Live mode has been tried with one voice on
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
python -m pitch_tracker --window
python -m pitch_tracker --melody songs/twinkle.mid
python -m pitch_tracker --melody songs/twinkle.mid --transpose -5
python -m pitch_tracker --window --melody songs/twinkle.mid
python -m pitch_tracker --window --melody songs/twinkle.mid --play --keep-melody --audio-system wasapi
python -m pytest
```
WAV files must be 16-bit, mono or stereo.
Window mode shows the last 10 seconds, with a gap wherever there is no clear note. Close the window to stop.
`--audio-system` works with it too.
With `--debug`, pressing S saves the last 10 seconds of sound and scores to `recordings/`, to investigate a wrong
pitch. These files contain your voice.

The detector finds notes from about 70 to 1100 Hz. The graph covers C2 to C6 (65 to 1047 Hz), so the top
is within range but the lowest two notes, C2 and C#2, are too low to detect. In a check with generated tones,
anything above about 1115 Hz (just over C#6) was shown an octave too low.

Melody mode prints each note's start, length and name. If several tracks have notes, it lists them so you can
pick one with `--track`. Where notes overlap, it keeps the highest and says how many it cut. Drums are ignored.
`--transpose` shifts every note by that many semitones, to fit your voice. The melody has to stay between D2 and
C6, which the detector can hear.
`songs/twinkle.mid` was made by `songs/make_twinkle.py`.

With `--window --melody`, target notes scroll left as amber bars, and your voice is the blue line. The white line in
the middle is now. The song starts after a 3-second countdown and stops at the end so you can look at it.
If your voice looks late, `--voice-delay 100` draws it 100 ms earlier. If you sing an octave off, your
line is out of view, but the large note name still shows what you sang.

With `--play`, you also hear the music: every track except the melody, or every track with `--keep-melody`. The first
melody note plays once in the countdown. `--transpose` shifts everything except drums. It needs `--audio-system wasapi`
and plays through Windows' default output. **Wear headphones**, or the mic will hear the music and score it as your voice.
Use wired ones if you can: Bluetooth adds a delay, so the music may sound later than the bars. How closely the music
and bars match over a whole song has not been measured yet.

`--play` also needs two free downloads that are not in this repo:
1. [FluidSynth](https://github.com/FluidSynth/fluidsynth/releases) (tested with 2.6.4): unzip the `win10-x64` file and
   add its `bin` folder to your user PATH, then restart your terminal.
2. [GeneralUser GS](https://schristiancollins.com/generaluser.php), a 32 MB SoundFont: save it as
   `soundfonts/GeneralUser-GS.sf2`.

The score has two numbers. Accuracy is how much of your singing was within 40 cents of the target note, in the same
octave. While your line is inside a bar, you are scoring hits. Coverage is how much of the target notes you sang at all. Rests and lost sound don't count. Set
`--voice-delay` before comparing scores: if your voice is matched late, the start of each new note counts as a miss.

**Mic tip:** if the line suddenly drops to a much lower note, your breath may be hitting the mic. Try moving it
15-20 cm away and off to one side, or use a pop filter.

Live mode uses the default microphone. `--audio-system` picks a Windows audio system: `mme` or `wasapi`. Press Ctrl+C to stop and see a latency report. Run it in Windows PowerShell, not WSL.

## How it works
A note is a sound wave that repeats. The detector compares the wave with delayed copies
of itself and finds the shortest delay where they line up. Sample rate divided by that
delay gives the frequency, which is then matched to the nearest note.

Built with Claude Code. I set the direction, requirements, and design decisions.

# Roadmap
Finish and commit each step before starting the next.

- [ ] **1. Test tone.** Detect the note of a generated tone.
      Done when: tests pass, and I can explain autocorrelation.
      (Code and tests are written. The explanation is still to do.)
- [x] **2. Recording.** Detect notes in a WAV file of my voice.
      Done when: a held note is named correctly and silence gives no note.
- [x] **3. Live mic.** Show the note while I sing.
      Done when: it runs for 5 minutes without crashing and latency is measured.
- [x] **4. Graph.** Draw my pitch as a moving line in a desktop window.
- [x] **5. Karaoke.** Load a MIDI melody, scroll the target notes, score my singing.
- [ ] **Bonus.** Pull the vocal melody out of a real song.

## Decisions
Record each choice and why. This is interview prep.
- Autocorrelation for pitch detection: simple enough to write and explain ourselves.
- Chunk size 2048 instead of 4096 (hop 1024 instead of 2048): nearly as steady on my recording, and
  it cuts the wait for the first note from about 94 ms to 51 ms at 48,000 Hz. That is calculated as
  the time to fill one chunk plus the slowest measured processing time, not measured with a mic.
  Known risk: fewer repeats per chunk on low notes.
- Sticky note names (hysteresis): keep showing a note until the pitch is more than 65 cents away, so
  a voice wobbling around the halfway line (50 cents) doesn't flicker between two names. "No note"
  resets it. Only the name is affected, never the measured frequency.
  Trade-off: the name shown can be the second-nearest note when the pitch is 50 to 65 cents off.
- Live mic uses two threads: the audio callback only queues sound, and a separate thread does the math,
  because a slow callback makes the audio system lose sound.
- When analysis falls behind, drop old sound and jump to the newest: for live singing, a current note
  matters more than a complete one. The queue holds 32 blocks, about 0.17 s at 48,000 Hz (calculated).
  The chunk restarts so it never joins sound across a gap, but the note name is kept to avoid flicker.
- Mics above about 71,000 Hz are refused: 2048 samples would be too short for the lowest note (70 Hz).
- Latency runs from when a chunk's newest sample was captured to just after its result is printed. The
  main number covers only chunks with a note, because silent chunks finish early and look too fast.
- If any capture timestamp is bad, the whole run uses the time each block reached the app. This happens
  with MME on my mic: its timestamps restart from 0 every five blocks. It also delivers those five
  blocks at once, about every 30 ms, so arrival time leaves out some waiting.
- PySide6 and pyqtgraph for the window: PySide6 gives normal desktop windows from Python and a clear way
  to grow into karaoke, and pyqtgraph is made for graphs that redraw many times a second.
  Installed as `PySide6-Essentials`, the same library without extras like a web browser engine
  (85 MB to download instead of 261 MB, including pyqtgraph).
- pyqtgraph was replaced with drawing in Qt directly (`graph.py`), on 2026-12-29. The demo look needs rounded bars that
  change color partway along, and pyqtgraph has no ready-made item for that. Once the bars were our own drawing, little
  was left for it to do: the axes are fixed, and nobody zooms or pans. It also means one dependency fewer.
  Trade-offs: more drawing code of our own to look after, and slower redraws (see Measurements), though still quick
  enough. All colors and sizes are in `theme.py`.
- Bar colors come from the scorer's own result for each moment, so they can't disagree with the score. Not singing leaves
  an empty outline instead of red, because it lowers coverage, not accuracy. Green is also much lighter than red, for
  color-blind users.
- The voice line only shows measured points. With a voice delay, the newest point and its dot sit left of the now line.
- The analysis thread never touches the window, because Qt windows may only be used from one thread. It
  puts results in a queue, and the window collects them on a timer. If the queue fills, the oldest are dropped.
- Points on the graph are timed by counting samples, not by when sound arrives, because sound arrives in
  bursts and would make the line jerky. A jump of more than one hop means lost sound, so the line breaks there.
- Advise on mic position instead of changing the detector's 95% rule for the pitch drops described in
  Known issues. Less noise should also bring back hidden notes, which the rule can't. If drops are still a
  problem, try 85% next: it fixed 18 of the 24 captured drops and changed nothing in three older recordings.
  75% goes too far: it made 10 chunks of a low recording jump too high.
- mido to read MIDI files: it handles the file format, which is fiddly and not the point of this project, and
  our own code does the timing. Checked 2026-12-29: version 1.3.3 supports Python 3.12 and is small. Releases are
  rare (the last was October 2024), but the project is still active. The app only reads files with it.
  The Twinkle script and the tests also use it to write them.
- Where MIDI notes overlap, keep the highest at each moment, since the melody is usually on top. A lower note is
  cut rather than removed, because many files let notes overlap slightly. Leftover pieces under 50 ms are dropped.
  Known limit: a melody that sits below its accompaniment in the same track comes out wrong.
- Singers change the key to fit their voice with `--transpose`, so scoring will compare exact notes, octave
  included. Accepting any octave would also hide real mistakes, including the detector's own octave errors.
- Melodies have to stay between D2 and C6. The detector hears those two correctly even when sung 50 cents flat or
  sharp (checked with generated tones). C#6 reads an octave too low when sung 50 cents sharp, so it is left out.
- The now line is in the middle of the song window, with 5 seconds either side, because singers mostly know the
  song and want to review what they just sang.
- The song and the voice share one clock: the microphone's sample count. The voice line was already timed by it, so
  the two can't drift apart. The computer's clock only smooths the scrolling between bursts of sound.
- Backing music: the mic stays the clock for the bars and score. The music runs on the headphones' own clock, so the
  bars are lined up with it once, early in the countdown, using the times the audio system gives for both. The two
  could still drift apart during a song. That is not measured yet, so nothing corrects for it.
- The output plays silence until it has run for 1 second without a pause, and only then starts the countdown. My
  WH-1000XM5 headphones once paused for about 0.65 s just after starting. The likely cause, from what I remember, is that
  I walked away and they lost connection. It was not reproduced in five later runs. In a simulation, a 1.5 s pause put
  the bars 1.5 s out for the whole song. Half a second would start sooner but could miss a later pause. After 10 s it
  gives up with an error.
  Not handled: a dropout in the middle of a song, which could leave the music behind the bars for the rest of it. The
  steady delay Bluetooth adds isn't fixed either, and still needs `--voice-delay`.
- The whole song is turned into sound before the countdown, so the output callback only copies the next block.
- FluidSynth is run as a separate program, which avoids a new Python package. The SoundFont is not in Git: it is 32 MB,
  and its author can't be sure where every sample came from.
- `--play` needs WASAPI, because MME's timestamps on my mic restart every five blocks. WASAPI's capture times are wrong
  on my mic too (later than the moment the sound arrives), so the time each block arrives is used instead.
- Score in two numbers, so that missing a note and singing it wrong look different. Accuracy = hits / results where I
  sang. Coverage = results where I sang / all results during target notes. Every result counts the same, so long notes
  weigh more. If nothing was sung, accuracy says so, because 0% would mean singing it all wrong.
- A hit is within 40 cents, a little stricter than the halfway point to the next note (50 cents). It uses the exact
  pitch, because the sticky note name can be up to 65 cents off.
- Rests don't count. Neither does lost sound: it never produces a result, so the singer isn't blamed for it.
  A pitch the detector gets wrong, such as an octave drop from breath noise, does count as a miss.
- The start of a note gets no extra leeway. A late start is usually the voice delay, and leeway would hide it. The
  final score shows the delay used, because scores with different delays can't be compared.
- Percentages are rounded down, so 100% means every result. A song stopped early says how much had played.

## Measurements
Record real numbers here for the resume (accuracy, latency, test conditions).

**Chunk size, 2026-12-28.** One recording of one voice (`voice1.wav`, 48,000 Hz), with
notes confirmed by ear. The hop is half the chunk size. Only chunks fully inside a section count.

| Chunk size | G#2 correct | No note correct | E3 correct | G#2 variation | E3 variation | Average time | Slowest time |
|---|---|---|---|---|---|---|---|
| 2048 | 99.3% (143/144) | 100% (87/87) | 100% (130/130) | 10.1 cents | 11.3 cents | 4.11 ms | 7.99 ms |
| 4096 | 100% (71/71) | 100% (43/43) | 100% (64/64) | 9.5 cents | 10.3 cents | 5.54 ms | 9.04 ms |
| 8192 | 100% (35/35) | 100% (21/21) | 100% (31/31) | 8.6 cents | 9.3 cents | 8.19 ms | 12.07 ms |

- Sections: G#2 at 0.0-3.1 s, no note at 3.4-5.3 s, E3 at 5.8-8.6 s.
- Variation is the standard deviation of the pitch. It includes the voice's own wobble, not just detector error.
- Times are for detecting one sung chunk (5 passes, WSL2, Intel i5-13400F). They are not mic latency.
- Run it with `python -m benchmarks.chunk_size`. The recording is not in the repo.

**Live run, 2026-12-28.** 476.8 s on MME, with 0 dropped blocks and 0 audio problems. App only, from sound arriving
to the note being printed: average 5.6 ms, 95% within 10.9 ms.

**Voice to screen, 2026-12-28.** From the start of the voice to the first pitch on screen, timed from
60 fps phone video. One voice, one computer, Blue Yeti USB mic. Roughly +/-15 ms.

| Setup | Notes | Total | Without voice settling + chunk filling |
|---|---|---|---|
| MME, VS Code terminal | 12 | 220 ms | 139 ms |
| WASAPI, VS Code terminal | 21 | 181 ms | 116 ms |
| WASAPI, Windows PowerShell | 13 | 163 ms | 92 ms |

- Voice settling and chunk filling were estimated by running our detector on the video's sound.
- Known issue: 2 of 34 WASAPI notes briefly showed a wrong note at the start.

**Window run, 2026-12-29.** About 5 minutes on WASAPI with the mic about 15-20 cm away. No crash, with
0 dropped blocks, 0 audio problems and 0 dropped results.

**Redraw time, 2026-12-29.** Before and after the new look, for a made-up busy song and voice drawn off screen. Two runs
of 750 redraws each; the higher of the two runs is shown. The target was 95% under 10 ms.

| Window | Size | Before: 95% within | After: 95% within | Before: worst | After: worst |
|---|---|---|---|---|---|
| Song | 1000 x 700 | 3.1 ms | 4.7 ms | 4.5 ms | 7.6 ms |
| Song | 1920 x 1080 | 5.4 ms | 7.4 ms | 8.1 ms | 12.8 ms |
| Plain | 1000 x 700 | 1.9 ms | 4.3 ms | 4.1 ms | 9.2 ms |
| Plain | 1920 x 1080 | 3.3 ms | 6.7 ms | 9.1 ms | 9.1 ms |

**Mic position and pitch drops, 2026-12-29.** 10-second debug captures of a siren sound on WASAPI. A drop is a
chunk shown below 200 Hz. A hidden note is a chunk with no pitch shown, although the sound above 150 Hz has a
clear one. Noise is the median 70-200 Hz level on the lower note.

| Capture | Drops | Hidden notes | Noise |
|---|---|---|---|
| 15:18:08, before moving the mic | 17 | 21 | -47 dB |
| 15:18:36, before moving the mic | 7 | 17 | -24 dB |
| 15:36:41, mic 15-20 cm away | 0 | 0 | -89 dB |

- One capture with the mic moved, and one voice. The siren's lower note was about 280 Hz, up from about 265 Hz.

## Known issues
- **The window can fall behind and drop results.** On 2026-12-29, a 38.9 s song run on WASAPI dropped 25 results, with
  0 dropped blocks and 0 audio problems. That means the window stopped collecting for about 1.9 s (calculated).
  The cause of those 25 drops was not found: the window was not resized in that run.
  Fast resizing can cause the same thing. Resizing every 8 ms in a test stopped collection for up to 2.9 s, because
  redrawing keeps the timer waiting. Startup, drawing, the end of the song, closing and moving the window all stayed
  under 0.11 s.
  The queue now holds 512 results (about 11 s) instead of 64, so a stall like that should lose nothing. On exit, the
  window prints the longest wait and when it began, to help find the cause if it happens again.
- **Low noise can make the pitch line drop to a lower note.** Noise at 70-200 Hz, probably breath on the mic,
  makes the true note score below 95% of a delay two or three times longer, so the detector picks that one.
  It can also hide a note completely.
  Evidence from debug captures, 2026-12-29 (one voice, one mic): removing the 70-200 Hz sound fixed all 24
  drops. Adding that noise to a clean clip created 44 drops in 638 chunks (the clip was used twice, with the
  noise shifted). Sound below 70 Hz was not the cause: removing it fixed none.
  Breath is the likely source, not a proven one.

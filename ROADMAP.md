# Roadmap
Finish and commit each step before starting the next.

- [x] **1. Test tone.** Detect the note of a generated tone.
      Done when: tests pass, and I can explain autocorrelation.
      (Code and tests are written. The explanation is still to do.)
- [x] **2. Recording.** Detect notes in a WAV file of my voice.
      Done when: a held note is named correctly and silence gives no note.
- [x] **3. Live mic.** Show the note while I sing.
      Done when: it runs for 5 minutes without crashing and latency is measured.
- [ ] **4. Graph.** Draw my pitch as a moving line in a desktop window.
- [ ] **5. Karaoke.** Load a MIDI melody, scroll the target notes, score my singing.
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
- The analysis thread never touches the window, because Qt windows may only be used from one thread. It
  puts results in a queue, and the window collects them on a timer. If the queue fills, the oldest are dropped.
- Points on the graph are timed by counting samples, not by when sound arrives, because sound arrives in
  bursts and would make the line jerky. A jump of more than one hop means lost sound, so the line breaks there.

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

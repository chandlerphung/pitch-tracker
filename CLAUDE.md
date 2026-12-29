# Pitch Tracker
Python desktop app that detects the pitch of a voice in real time.
Long-term goal: karaoke-style singing practice. See ROADMAP.md for the current step.

## How we work
- I direct: I choose features, set requirements, and approve plans.
- You build: write the code, write the tests, run them, and report real results.
- Work on the current ROADMAP step only. Don't add later features early.
- Before coding, give a short plan with any design choices I need to make.
- Make small changes. If a test fails, say so; never weaken a test to make it pass.
- At the end of each step, explain the code simply, then ask me 3 questions
  to check I can explain it in an interview. Then tick off the step.

## Commits and comments
- I make the commits. When a change is tested and I've reviewed it, stop and
  suggest a message. Don't commit or push yourself.
- One idea per commit. Use messages like "Add silence check to detector".
- Never fake or backdate history.
- Comments explain why, not what. Delete any that repeat the code.
- Keep the README honest about AI use and about what works today.

## Technical rules
- Pitch detection is our own code. No library that detects pitch for us.
- Keep detection separate from mic input and display, so it can be tested alone.
- Return None for silence or unclear pitch instead of guessing.
- Ask before adding a dependency.
- Never claim accuracy or latency numbers we haven't measured.

## Commands (Windows PowerShell, from the project folder)
- Create environment (Python 3.12): `python -m venv .venv-win`
- Activate: `.venv-win\Scripts\Activate.ps1`
- Install: `python -m pip install -r requirements.txt`
- Test: `python -m pytest`
- Demo: `python -m pitch_tracker 440`
- Live mic: `python -m pitch_tracker --live` (Windows PowerShell, not WSL)
- Melody: `python -m pitch_tracker --melody songs/twinkle.mid`
- Sing along: `python -m pitch_tracker --window --melody songs/twinkle.mid` (Windows PowerShell, not WSL)
- Pitch window: `python -m pitch_tracker --window` (Windows PowerShell, not WSL)

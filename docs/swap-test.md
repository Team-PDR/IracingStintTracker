# Driver swap test

Goal: prove the new client and the event API record a team race with a driver swap correctly, before republishing ClickOnce to everyone.

**Pass:** the race shows **one complete pit stop per swap**, with the swap recorded (from → to driver), and **one stint per driver stint**, each with exactly one driver.

## Before the session (you)

1. Build the test client:
   ```powershell
   .\tools\package_test_build.ps1
   ```
   This creates `artifacts\StintTracker-test.zip`. Use `-SelfContained` for anyone without the .NET 10 Desktop Runtime (anyone with the ClickOnce app installed already has it).
2. Send the zip to every driver taking part. It contains the production API key, so share it privately.
3. Check the API is up: `python tools/stint_check.py recent` should run without errors.

## Before the session (every driver)

1. **Exit the installed Stint Tracker** from its tray icon (right-click → Exit). Only one copy can run at a time, so the test build exits immediately if the old one is open.
2. Unzip anywhere and run `StintTracker.exe`.
3. Check the window: **iRacing: Running** once the sim is open, **API: Connected**.
4. Everyone in the team car runs the test build, including drivers who are only spectating at first. Spectators send no car data, but this makes sure that whoever gets in next is on the new client.

## During the session

- Use a race session (practice and qualifying are ignored). A short hosted race is enough.
- Do **at least one driver swap** in the pits. Ideally also one stop without a swap, for comparison.
- Optional extra coverage: a tow, a drive-through (pit lane without stopping), or someone joining partway through.
- If a driver's app shows **API: Not connected**, keep racing; events are queued on their PC and sent when the connection returns.

## After the session

1. Every driver: check that nothing is stuck on their PC (leave the app open for a minute after the race first):
   ```powershell
   python tools/stint_check.py outbox
   ```
   Or check by hand: `%LOCALAPPDATA%\StintTracker\outbox` should contain no `.json` files.
2. You: check the race:
   ```powershell
   python tools/stint_check.py
   ```
   This prints the newest car's stints, pit stops (with swaps), drive-throughs, laps and a list of checks. To look at a specific car, use `recent` to find its `session_id` and `car_idx`, then `timeline <session_id> <car_idx>`.
3. Compare with what actually happened: number of stops, who drove each stint, roughly when the swap happened.

## What the checks mean

| Check | If it fails |
|---|---|
| all pit stops complete | A stop has no pit road exit. Was the exiting driver's app closed, or the race finished in pit lane? |
| every stop's entry was observed | A client started or joined mid-stop without the earlier events, e.g. the previous driver wasn't running the test build. |
| driver swaps recorded | Should equal the number of swaps you did. 0 means the joining driver's `driver_entered` wasn't seen in the pits. |
| no stints ended abnormally | A driver disconnected or quit on track, or the next driver's client never reported leaving. |
| no gaps in lap numbers | Laps were lost, typically while nobody on the new client was driving. |
| every lap belongs to a stint | A lap was reported while the car was stopped in the box, or stint boundaries are off. |

## If something looks wrong

Don't fix the data. Save the evidence and send it over:
- the `session_id` and `car_idx` (from `stint_check.py recent`);
- the raw events: `GET /v1/sessions/{session_id}/cars/{car_idx}/events`;
- from each driver, any files left in `%LOCALAPPDATA%\StintTracker\outbox` and `outbox\bad`.

The raw events are the source of truth: a derivation bug can be fixed and the timeline re-derived without re-running the race.

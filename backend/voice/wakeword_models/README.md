# Custom wake word models

G.H.O.S.T. uses **"Hey Jarvis"** (built into openWakeWord) until a custom model is added.

## Setup (once per computer)

```
pip install openwakeword
python -c "import openwakeword.utils as u; u.download_models()"
```

## Using a custom "Hey Ghost" model

1. Train it with openWakeWord's free Google Colab notebook (linked from the openWakeWord
   GitHub page). It takes about an hour, mostly waiting.
2. Download the **`.onnx`** version of the model and put it in this folder,
   e.g. `hey_ghost.onnx`.
3. In `.env`:
   ```
   GHOST_WAKE_WORD=backend/voice/wakeword_models/hey_ghost.onnx
   ```
4. Restart the server. The page will show "Hey Ghost" automatically (from the file name).

If it triggers by accident, raise `GHOST_WAKE_THRESHOLD` (e.g. 0.6). If it misses you, lower it (e.g. 0.4).

Note: openWakeWord's built-in models are licensed CC BY-NC-SA 4.0 (non-commercial).

"""Child process: read text from a UTF-8 file and write speech to a WAV file with the OS voice."""
import sys

import pyttsx3

src, out, rate = sys.argv[1], sys.argv[2], int(sys.argv[3])
with open(src, encoding="utf-8") as f:
    text = f.read()
engine = pyttsx3.init()
engine.setProperty("rate", rate)
engine.save_to_file(text, out)
engine.runAndWait()

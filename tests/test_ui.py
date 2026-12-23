"""Browser test of the real UI (optional; needs `pip install playwright` and a Chromium).
Starts the backend against the mock Ollama fixture and clicks through every screen.
Run:  python tests/test_ui.py [screenshot-dir]"""
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parent))
from test_e2e import ROOT, check, free_port, start_backend, wait, RESULTS  # noqa: E402


def main():
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    tmp = Path(tempfile.mkdtemp(prefix="studymate-ui-"))
    oport, port = free_port(), free_port()
    mock = subprocess.Popen([sys.executable, str(ROOT / "tests" / "mock_ollama.py"), str(oport)])
    wait(f"http://127.0.0.1:{oport}/api/tags")
    backend = start_backend(port, oport, tmp)
    errors, external = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "503" not in m.text else None)
            page.on("request", lambda r: external.append(r.url) if not r.url.startswith(
                (f"http://127.0.0.1:{port}", "blob:", "data:")) else None)
            page.on("dialog", lambda d: d.accept())
            snap = lambda n: shots and page.screenshot(path=str(shots / f"{n}.png"))  # noqa: E731

            page.goto(f"http://127.0.0.1:{port}")
            page.wait_for_selector(".pill.ok")
            check("UI: status pill shows the resolved model", page.inner_text(".pill") == "llama3.2:3b")

            page.fill(".composer textarea", "What is osmosis?")
            page.click(".composer .btn.primary")
            page.wait_for_selector(".msg.assistant .msg-actions")
            check("UI: chat shows the streamed answer", "Mock reply to: What is osmosis?" in page.inner_text(".msg.assistant"))
            check("UI: conversation appears in the sidebar", page.locator(".conv").count() == 1)

            page.click("text=New conversation")
            page.click("text=Teach me a topic")
            page.fill(".composer textarea", "Binary search")
            page.keyboard.press("Enter")
            page.wait_for_selector(".msg.assistant .msg-actions")
            check("UI: topic lesson is produced", "Teach me this topic" in page.inner_text(".msg.assistant"))

            page.click("button.mic")
            page.wait_for_selector("button.mic.rec")
            page.wait_for_timeout(700)
            page.click("button.mic")
            page.wait_for_selector(".thread > .notice.err")
            msg = page.inner_text(".thread > .notice.err")
            check("UI: microphone records, uploads WAV and reports the missing speech model/package",
                  "Vosk" in msg or "Speech recognition package" in msg, msg)

            page.click("nav >> text=Documents")
            page.set_input_files("input[type=file]", str(ROOT / "tests" / "sample.pdf"))
            page.wait_for_selector("table.table td")
            check("UI: uploaded PDF is listed", "sample.pdf" in page.inner_text("table.table"))
            snap("documents")
            page.click("table.table >> text=Summarise")
            page.wait_for_selector(".msg.assistant .msg-actions")
            check("UI: Summarise opens the tutor with a summary of the PDF",
                  "Summarise sample.pdf" in page.inner_text(".msg.user") and "p.3" in page.inner_text(".sources"))

            page.click("nav >> text=Tutor")
            page.click("text=New conversation")
            page.click("text=Ask anything")
            if page.locator(".chip.on").count() == 0:
                page.click(".chip")
            page.fill(".composer textarea", "What temperature was the zebrafish tank kept at?")
            page.click(".composer .btn.primary")
            page.wait_for_selector(".sources")
            page.wait_for_selector(".msg.assistant .msg-actions")
            check("UI: PDF answer shows page sources", "p.3" in page.inner_text(".sources"))
            snap("chat")
            page.reload()
            page.wait_for_selector(".conv")
            page.locator(".conv").first.click()
            page.wait_for_selector(".msg.assistant")
            check("UI: history reloads after a page refresh", page.locator(".conv").count() == 4
                  and "zebrafish" in page.inner_text(".messages"))

            page.click("nav >> text=Flashcards")
            page.fill("form input >> nth=0", "Mitosis")
            page.click("text=Generate deck")
            page.wait_for_selector(".card")
            front = page.inner_text(".card-text")
            page.click(".card")
            check("UI: flashcard flips from question to answer", front == "Question 1?" and page.inner_text(".card-text") == "Answer 1.")
            snap("flashcards")
            page.click("text=I know this")
            page.wait_for_function("document.querySelector('.card-text').innerText === 'Question 2?'")
            check("UI: marking a card advances and counts it", "1 of 10 marked as known" in page.inner_text(".page"))

            page.click("text=← All decks")
            page.wait_for_selector(".tile")
            check("UI: deck shows how many cards are due", "9 due now" in page.inner_text(".tile") and "Review due (9)" in page.inner_text(".tile"))
            page.click("nav >> text=Quiz")
            page.fill("form input >> nth=0", "Mitosis")
            page.click("text=Generate quiz")
            page.wait_for_selector(".question")
            for i in range(5):
                page.locator(".question").nth(i).locator(".option").first.click()
            page.click("text=Submit answers")
            page.wait_for_selector(".option.right")
            # key is [0, C=2, 2, 3, 0]; always choosing the first option gives 2 of 5
            check("UI: quiz score comes from the graded attempt", "2 / 5" in page.inner_text(".panel.center"))
            snap("quiz")

            page.click("nav >> text=Translate")
            page.wait_for_selector("select option[value=hi]", state="attached")
            page.fill(".two textarea", "Good morning")
            page.click(".page .row .btn.primary")
            page.wait_for_selector(".out .pre")
            check("UI: translation is shown with its engine", page.inner_text(".out .pre") == "[Hindi] Good morning"
                  and "local Ollama model" in page.inner_text(".out"))

            page.click("nav >> text=Memory")
            page.fill("input.grow", "I study biology")
            page.click(".page form .btn.primary")
            page.wait_for_selector(".mem")
            check("UI: memory is saved and listed", "I study biology" in page.inner_text(".mem"))

            page.click("nav >> text=System")
            page.wait_for_selector(".meter")
            page.wait_for_selector(".status")
            text = page.inner_text(".page")
            check("UI: system page shows resources, Ollama and voice status",
                  "CPU" in text and "Memory" in text and "0.0.0-mock" in text and "Speech recognition" in text)
            page.select_option(".form select >> nth=0", "fast")
            page.wait_for_function("document.querySelector('.page').innerText.includes('Fast: short prompts')")
            page.click("text=Free memory now")
            page.wait_for_function("document.querySelector('.page').innerText.includes('Unloaded llama3.2:3b')")
            check("UI: speed preset and free-memory controls work", True)
            snap("system")

            check("UI: no JavaScript errors", not errors, errors)
            check("UI: the page made no request to any host except the local backend", not external, external)
            browser.close()
    finally:
        backend.terminate()
        mock.terminate()
    failed = [n for n, ok in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

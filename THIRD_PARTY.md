# Third-party software

The Apache license covers this project's own code and documentation. The application uses separately installed components. Check the applicable licenses and notices for each exact build before redistributing software, images, weights or outputs.

- Python packages are listed in [review requirements](requirements.txt), [Projects requirements](requirements-projects.txt), [Windows voice requirements](requirements-voice-windows.txt) and [test requirements](requirements-checks.txt).
- The browser tests use Playwright. The [npm lockfile](package-lock.json) records versions and integrity values.
- The workstation calls external FFmpeg and FFprobe programs. The Dockerfiles install distribution packages at build time. Check the selected base image, codecs and FFmpeg build configuration if distributing images.
- Optional adapters support locally installed Real-ESRGAN, Whisper, Qwen through llama.cpp and Kokoro. Check model, runtime, training data and voice usage terms separately.

No dependency environment, pretrained checkpoint, voice bank, third-party media collection or generated episode is included in this repository.


import asyncio
import os
import shutil
from pathlib import Path


# PROJECT CONFIGURATION

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Override these for faster local hardware/model variants without code changes.
WHISPER_MODEL_PATH = Path(os.getenv("RECRUITAI_WHISPER_MODEL", str(PROJECT_ROOT / "models" / "whisper" / "ggml-large-v3-turbo.bin")))

WHISPER_EXECUTABLE = shutil.which("whisper-cli")

SUPPORTED_LANGUAGES = {
    "English": "en",
    "Telugu": "te",
    "Hindi": "hi",
}

MODEL_NAME = "whisper-large-v3-turbo"
TRANSCRIPTION_TIMEOUT = float(os.getenv("RECRUITAI_WHISPER_TIMEOUT", "45"))


async def transcribe_audio(
    audio_path: str,
    language: str = "English",
) -> dict:
    """Transcribe an audio file using local Whisper.cpp."""

    audio_file = Path(audio_path)

    if not audio_file.exists() or not audio_file.is_file():
        return {
            "success": False,
            "message": "Audio file not found.",
        }

    if audio_file.stat().st_size == 0:
        return {
            "success": False,
            "message": "Audio file is empty.",
        }

    if language not in SUPPORTED_LANGUAGES:
        return {
            "success": False,
            "message": (
                "Unsupported language. "
                "Choose English, Telugu, or Hindi."
            ),
        }

    if WHISPER_EXECUTABLE is None:
        return {
            "success": False,
            "message": "whisper-cli was not found in PATH.",
        }

    if not WHISPER_MODEL_PATH.exists():
        return {
            "success": False,
            "message": "Whisper model file was not found.",
        }

    language_code = SUPPORTED_LANGUAGES[language]

    command = [
        WHISPER_EXECUTABLE,
        "-m",
        str(WHISPER_MODEL_PATH),
        "-f",
        str(audio_file.resolve()),
        "-l",
        language_code,
        "-nt",
        "-np",
    ]

    process = None

    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=TRANSCRIPTION_TIMEOUT,
        )

        if process.returncode != 0:
            error_message = stderr.decode(
                "utf-8",
                errors="replace",
            ).strip()

            return {
                "success": False,
                "message": (
                    error_message
                    or "Whisper transcription failed."
                ),
            }

        transcription = stdout.decode(
            "utf-8",
            errors="replace",
        ).strip()

        if not transcription:
            return {
                "success": False,
                "message": "Whisper returned an empty transcription.",
            }

        return {
            "success": True,
            "text": transcription,
            "language": language,
            "model": MODEL_NAME,
        }

    except asyncio.TimeoutError:
        if process is not None:
            process.kill()
            await process.wait()

        return {
            "success": False,
            "message": "Speech recognition timed out.",
        }

    except OSError as error:
        return {
            "success": False,
            "message": f"Unable to run Whisper: {error}",
        }

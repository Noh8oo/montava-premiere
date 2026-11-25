"""Run Montava tools on FilmCraft projects without installing an Adobe panel."""
import argparse
import importlib.util
from pathlib import Path


def readiness():
    from opencut.core import neural_sfx, person_matte, whisper_cpp_light
    from opencut.core.filmcraft_project_tools import _cli

    _cli()
    voice = whisper_cpp_light.status()["available"]
    matte = person_matte.status()["available"] and importlib.util.find_spec("onnxruntime") is not None
    sfx = neural_sfx.status(verify=False)["installed"]
    print("FilmCraft CLI: detected")
    print("Subtitle import: available")
    for label, configured in (
        ("Offline transcription", voice), ("Person matte", matte), ("Small-SFX", sfx)
    ):
        print(f"{label}: {'configured' if configured else 'optional setup required'}")
    print("Cloud transcription: OpenRouter key and provider access required; no request sent.")


def add_subtitles(project, subtitles, output, language):
    from opencut.core.open_editing_tools import import_subtitles

    project = project.resolve(strict=True)
    subtitles = subtitles.resolve(strict=True)
    if not project.is_file() or project.suffix.lower() != ".fcproj":
        raise ValueError("Choose a saved .fcproj project.")
    if not subtitles.is_file() or subtitles.suffix.lower() != ".srt":
        raise ValueError("Choose an .srt subtitle file.")
    output.mkdir(parents=True, exist_ok=True)
    result = import_subtitles(str(project), str(output.resolve()), str(subtitles), language=language)
    print("Edited copy:", result["output_path"])
    print("Subtitle verification:", result["verification_status"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--subtitles", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--language", default="ar")
    args = parser.parse_args()
    if args.status:
        readiness()
        return
    if not any((args.project, args.subtitles, args.output)):
        readiness()
        print("\nEnter the two paths to add subtitles to a new copy, or press Enter to exit.")
        project = input("FilmCraft project (.fcproj): ").strip().strip('"')
        if not project:
            return
        subtitles = input("Subtitle file (.srt): ").strip().strip('"')
        if not subtitles:
            return
        args.project = Path(project)
        args.subtitles = Path(subtitles)
        args.output = args.project.parent / "Montava"
    if not all((args.project, args.subtitles, args.output)):
        parser.error("--project, --subtitles and --output are required together")
    add_subtitles(args.project, args.subtitles, args.output, args.language)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        raise SystemExit(f"Montava: {error}") from None

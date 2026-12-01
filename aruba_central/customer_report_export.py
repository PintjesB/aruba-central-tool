"""Regenerate customer-facing HTML and Excel reports from a saved capture only."""
import argparse
from pathlib import Path

from .config_app import Workspace, audit_files
from .review_dispositions import snapshot_binding
from .remaining_gap_qualification import write_operator_exports


def export_customer_reports(directory, output, *, snapshot=None, detailed=False):
    workspace = Workspace(Path(directory))
    files = audit_files(workspace.directory)
    if not files:
        raise ValueError("No saved capture")
    name = snapshot or files[0].name
    bundle = workspace.reviewed_snapshot(name)
    binding = snapshot_binding(workspace, name, bundle)
    if snapshot_binding(workspace, name, bundle) != binding:
        raise ValueError("Capture changed")
    result = write_operator_exports(workspace, name, bundle, Path(output))
    if detailed:
        from .detailed_assessment import write_detailed_exports
        result.update(write_detailed_exports(workspace, bundle, Path(output)))
    if snapshot_binding(workspace, name, bundle) != binding:
        raise ValueError("Capture changed during export; discard the generated reports")
    return {**result, "same_capture_verified": True, "central_api_requests": 0, "central_mutations": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--snapshot", help="Exact saved capture filename; default is latest")
    parser.add_argument("--output", type=Path, required=True, help="New directory for both reports")
    parser.add_argument("--detailed", action="store_true", help="Also write private engineering annexes with actual named findings")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new report directory")
    try:
        export_customer_reports(args.directory, args.output, snapshot=args.snapshot, detailed=args.detailed)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError):
        parser.exit(1, "Offline report export failed. Check the capture and output directory; discard any incomplete export.\n")
    print("HTML and Excel reports generated from the saved capture. No Central requests.")
    if args.detailed:
        print("Private engineering annexes include actual profile and device names.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

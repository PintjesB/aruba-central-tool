"""Create a disposable synthetic-only workspace for manual UI qualification."""
import argparse
import json
import sys
from pathlib import Path

# Allow invocation directly from the checked-out repository, without installing
# Playwright or importing customer captures.
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from test_toolbox_visual_audit import populated_states, historical_states


def prepare(directory):
    directory=Path(directory)
    directory.mkdir()  # Never overwrite or merge into an existing workspace.
    current=directory/"current"
    current.mkdir()
    bundle,scenarios=populated_states()
    snapshot="config-audit-example.json"
    (current/snapshot).write_text(json.dumps(bundle),encoding="utf-8")
    historical=directory/"historical"
    history_name,history_scenarios=historical_states(historical)
    def manifest(name,rows):
        return {"snapshot":name,"scenarios":[{"task":label,"route":route,"parameters":params}
                                              for label,route,params,_ in rows]}
    report={"synthetic_only":True,"current":manifest(snapshot,scenarios),
            "historical":manifest(history_name,history_scenarios)}
    (directory/"scenarios.json").write_text(json.dumps(report,indent=2),encoding="utf-8")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory",type=Path,required=True,help="New directory; parent must already exist")
    args=parser.parse_args()
    try:
        prepare(args.directory)
    except FileExistsError:
        parser.error("Choose a new directory; existing workspaces are not modified.")
    print("Synthetic-only workspaces created.")
    print("Current:",args.directory/"current")
    print("Historical:",args.directory/"historical")


if __name__=="__main__":
    main()

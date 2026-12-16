# Independent UI operator acceptance

The automated responsive and accessibility qualification does not replace actual Windows, keyboard, screen-reader or operator acceptance. Use these synthetic fixtures. Do not copy customer captures, credentials or private exports into the fixture directory. Do not start a Central collection or run any suggested external command.

## Prepare a disposable test workspace

From the repository root in PowerShell, with the normal application Python environment active:

```powershell
$review = Join-Path $env:TEMP ("central-ui-acceptance-" + (Get-Date -Format yyyyMMdd-HHmmss))
python tests/prepare_ui_acceptance.py --directory $review
python -m aruba_central app --directory (Join-Path $review "current") --customer-directory (Join-Path $review "historical")
```

The generator only creates a new directory with fixed synthetic captures, a local frozen standard and a task manifest (`scenarios.json`). It refuses existing destinations. The application opens on loopback. Select the historical workspace to review multiple snapshots; the current workspace contains the populated engineering scenarios. No Playwright browser installation is needed for fixture generation. Use the existing application launcher/environment.

## Choose an audit source

Use **Overview** to switch sources. The Central form remains read-only with respect to the network. The selected filename identifies the saved evidence, not the current state of a device. Switching sources does not start a collection.

- **Aruba Central / Collect snapshot** opens the connection form. In this acceptance run, do not enter credentials or submit the form. Open and close **Collection options**, then reopen the form from **Collect snapshot** using the keyboard.
- **Local controller** selects the fixed ArubaOS 8 SSH checks. Confirm the command preview, host-key reminder and unchecked permission box. Without optional packages, expect setup instructions instead of credentials. Do not contact a device. Use **Explore a sample map** to review synthetic replies, or **Local network** for other supported platforms.
- **Saved snapshots** focuses the selector. Choose a capture; confirm that the full filename and timestamp or explicit missing-date note identify the intended snapshot. **Inspect coverage** explains gaps; **Review findings** opens the worklist; **Open private report** offers Excel export and print/PDF. No numerical score establishes complete configuration or approval to deploy. When a capture lacks evidence for detailed review, choose another capture or start a fresh collection outside this acceptance run.

## Record actual environment and outcome

Record application commit, Windows version, browser/version, display scaling, browser zoom, screen reader/version where applicable, theme, input method and task. Use **Pass**, **Defect** or **Not exercised** for every case. Record the observed result and a reproducible action for defects. Report no completion percentage unless every required case has a disposition. Screenshots must contain only the synthetic workspace.

| Task | Expected behavior |
|---|---|
| Source switching | In the historical workspace, choose the older capture. Open **Local controller**, switch connection method, then choose **Saved snapshots**. Verify that focus moves to the picker and that the exact older capture is still selected. Open its private report and confirm the same snapshot in the report URL. |
| Navigation and find | Use keyboard alone to open and dismiss the navigation drawer and command palette, reach the main content, find a captured device or VLAN profile, and return without losing context. Visible focus and logical tab order. |
| Configuration and Library | Choose an existing module/profile, inspect a source or assignment, distinguish observed, unknown and unavailable states, and close the inspector. Focus returns to the initiating control. |
| Consolidation and assessment | Filter the worklist, select eligible candidates, inspect evidence, change the filter, and export a private review-only artifact. Selection and export scope remain clear; no deployment implication. |
| Port review | Select captured ports, inspect a repeated setting and change selection. Confirm the result distinguishes current settings, retained fields and proposed template. |
| NAC and policy review | Inspect captured authorization policies or synthetic flow evidence. Missing runtime information must not be presented as confirmed enforcement. |
| Audit editor | Create a typed rule, try invalid input, recover without losing the draft, evaluate, export and save a local copy. Check actual native unsaved-change navigation prompt: choose stay, verify draft preserved, then leave deliberately. |
| Historical tasks | In the historical workspace, choose the timestamped current capture, compare it with the baseline, review the saved standard and trends, open a profile timeline and its evidence inspector. Change selection without losing the submitted context. Unknown capture timestamp remains a gap. |
| Customer report | Open the customer assessment, inspect the first A4 print preview in the actual browser and confirm headings, counts and execution steps remain legible. No hidden control text in print. |

## Real browser and assistive-technology checks

- At Windows 125% and 150% scaling, review normal desktop width, short laptop height, 200% zoom and 400% zoom where applicable. Ordinary worklists reflow, labels do not clip, and primary tasks remain reachable. Genuine matrices may require purposeful, labeled horizontal scrolling.
- With keyboard only, exercise selection, sort/filter, disclosures, dialog dismissal, focus return, export and invalid-input recovery. No keyboard trap or invisible focus.
- With NVDA or an available screen reader, check task heading and landmarks, form names and error announcements, table row/column associations, status announcements and inspector name/focus. Test both a worklist and its mobile record layout.
- Record independent operator feedback on unnecessary actions, unclear labels, evidence interpretation, and ability to complete the selected tasks. Do not claim full WCAG compliance from clean automated scans.

The fixture directory can be deleted after closing the application. Do not delete the normal customer workspace.

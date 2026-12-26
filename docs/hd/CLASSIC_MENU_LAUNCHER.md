# Wide Classic menu routing

Use [the Windows launcher](INSTALL.md) and choose **800×600** for stable
Classic. The first run selects experimental 1920×1080. The explicit
`--profile classic` command still supports reproducing individual tests.

This note describes the `classic_menu_widgets_v1` predecessor. For Classic
presets at least 1144 pixels wide it admits only authenticated native menu
descriptor tuples to widened bounds. Foreign or parked widget descriptors
retain the original limit. The Classic predecessor at 800×600 and 1024×768
uses the scalar path. The current [larger presets](MULTIRES_LAUNCHER.md)
have their own recipes.

The earlier wide-menu bundles live under
`C:/ClashTests/launcher/classic-menu-validation/<resolution>/`, separate from
historical scalar candidates and all other profiles. The facade shares the
existing source-only HD preparation and launch verification path. Before reuse
or Play it reconstructs the requested recipe, verifies exact executable/probe
and sidecar bytes, and checks the deployed wrapper/configuration identities.
Renaming or rehashing a modified candidate does not bypass reconstruction.

Inspect or prepare the current Classic 1080p successor from a source checkout.

```powershell
python src/launcher/run.py --profile classic --resolution 1920x1080 --describe-plan
python src/launcher/run.py --profile classic --resolution 1920x1080 --prepare
```

Inspection builds nothing. Preparation does not launch the game. Play still
requires the GUI action, or both `--launch --yes-launch` for the CLI. The Windows package includes verified source resources for the current
presets. Use the exact legacy stage when reproducing an earlier result.

The exact launcher validation checkpoint is recorded in
[`classic_launcher_menu_20260920.md`](../../reports/classic_launcher_menu_20260920.md).
Source/UI tests do not replace actual menu, input, map or save/load checks. All
new routing and menu corrections remain experimental; no historical capture is
relabelled and no stable promotion is implied.

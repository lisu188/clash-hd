# World200 native map import

[200 × 200 map guide](WORLD200.md) · [Player setup](INSTALL.md) · [Engineering guides](README.md#engineering-guides)

The native map envelope contains three X-major WORD layers, a five-player
trap-mask byte layer and a theme byte. The expanded destination uses row-major
terrain records and a separate trap plane.

The source-only importer in `src/world200/native_map_import.py` first validates
the complete envelope and all trap masks, then initializes the expanded bank
and transposes each layer. It does not alter the original loader, install a
hook, create entities or establish a playable session.

The reference and emitted x86 CPU contract is
`tools/test_world200_native_map_import.py`. The test compares the entire
705,016-byte bank with the independent Python conversion at two code bases,
checks asymmetric coordinates and verifies invalid inputs leave the bank
unchanged.

See [the main World200 implementation guide](WORLD200.md#native-map-import-adapter)
for byte offsets, ABI and caller obligations.

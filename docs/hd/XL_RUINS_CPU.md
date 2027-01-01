# Native destroyed-building records

`tools/test_xl_destroy.py` checks a retained occupancy state that appeared in
the five-human XL surrender replay. The native destruction function ends
construction and removes the rules handle while retaining the building's
kind, coordinates, owner and spatial footprint. The original executable
behaves the same way as the XL layout.

```powershell
python -B tools/test_xl_destroy.py -v
python -B tools/test_xl_destroy.py --original C:\Clash\clash95.exe --parent $parent -v
```

The source method validates synthetic starting records for Standard and the
v2, v3 and v4 public formats, with all four native building kinds. The optional
run authenticates the original `500055d7` image and `81804ba8` HD parent. At
both `0x400000` and `0x2400000`, eight original-engine cases execute
`Building_Destroy` at `0x41FB50` and `Rules_RetractCastleFact` at `0x4553A0`.
The destruction span is byte-identical in the integrated image. Its record
field at `+16` changes from zero to −1, the fact handle at `+463` clears,
and the native caller passes the correct owner and building index to the
destroyed-castle event sink. Occupancy stays byte-identical for one-cell
kinds 0/3 and two-by-two kinds 1/2.

Eight more cases run integrated native destruction, SaveGame and LoadGame
for Standard and XL inputs staged from all three public formats. The
destroyed kind-2 footprint and `+16 = -1` survive the save/load cycle, while
the original loader skips the building's active-object relinking callback.
These sixteen CPU cases and the source method pass in the 2027-01-01 run.

Debug output, CLIPS retraction and the final event sink are modeled. The
paired-save fixture also models file calls, rules serialization and parsing,
object relinking and presentation. It executes no garrison evacuation,
later rules settlement, outer turn loop or Windows process. The fixture
does not edit a validator or claim acceptance of the retained real save.

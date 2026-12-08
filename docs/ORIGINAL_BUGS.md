# Bugs in the original game

These bugs are in the 1997 game itself, not caused by the English edition. The ones in the table are not fixed yet and
may be fixed in a later version.

| Bug | What happens | How to avoid it | Checked |
|---|---|---|---|
| Crash when loading during a picture message | Opening a saved town or starting a new game while a "... has disappeared" picture message is on screen crashes the game, usually within a few seconds. | Close the message first. Save often, so a crash costs little. | Tested on the original Japanese program (with only the Windows 10/11 fixes applied): it crashes the same way. |
| Canal error messages never appear | The game contains specific messages for canal mistakes (for example "Canals can't cross each other."), but it never shows them. Every invalid click just says "You can't build here." | Check the [canal rules](GUIDE.md#water-supply) in the guide. | Found by reading the program: the specific messages are never used. |
| Floating Island does nothing without a dam | **Build > Floating Island** does nothing at all until a dam has been built. | Build the dam first. | Seen in play. Not yet compared with the original. |

## Fixed in the English edition

- Residents' Views Survey: two of the five "Total" boxes in Past Results sat a few pixels to the right of the others.

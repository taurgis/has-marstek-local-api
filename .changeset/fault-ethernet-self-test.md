---
"ha-marstek-release-tools": patch
---

Leave EMS error 0x800 out of Fault and Active error count. It is the Ethernet chip self-test, which some batteries report permanently although nothing is wrong. The EMS error code sensor still shows it.

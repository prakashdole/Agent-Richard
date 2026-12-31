# Coordination

Workers never edit each other's files. Use these files instead (append only, newest at the bottom, each entry dated):

- `A-log.md`, `B-log.md`, `C-log.md`: progress, contract deltas (top section), measured results, known defects, final report.
- `A-requests.md`, `B-requests.md`, `C-requests.md`: requests for another worker or the lead (what, why, exact proposed signature or field). The lead relays them.

Ports: final app 8787 (lead only). Worker A 8790 (API) and 5180 (Vite). Worker B 8791–8794. Worker C 8795–8798. Tests pick free ports.

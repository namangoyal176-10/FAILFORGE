# Local use only
Run one worker on a trusted computer. There is no authentication. Local processes can read results and trigger runs. Never expose these ports. Only enable an owned test port with safe GET handlers. Stop if another application occupies a reserved port.

Targets use literal loopback, restricted paths and no redirects or environment proxies. The engine accepts JSON posts up to 4096 bytes, reads up to 64 KiB per response and omits response bodies and headers from evidence. Keep secrets out of project metadata. SQLite stores local records without encryption.

A single suite runs at once with 105 ms minimum between request starts, 100 baseline samples maximum and a 30 second deadline. Separate demo probes exercise request-scoped faults. No infrastructure is stopped. Cancellation leaves completed ledger writes intact. Report security concerns privately to the repository owner.

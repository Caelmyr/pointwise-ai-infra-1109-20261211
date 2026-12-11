# Workbench design

`protocols` owns lines and immutable review commitments. `ballots` separates accepted transport from the contiguous sequence available to evaluate. `streak` owns exact risk observations at those checkpoints. `notices` binds an order to statistical or independently authorized practice evidence. `topology` applies the order to physical seats and exposes the generation lineage. `delivery` creates an execution receipt before a separate collection action. `journal` stores the evidence and coordinates transaction boundaries shared by the CLI and reader.

SQLite persists line-scoped records by stable keys. Every mutation uses one immediate write transaction. Metadata, business rows and event sequence either all advance or roll back. A review can be resent in a different packet, but it cannot inhabit a different commitment or carry a different source or outcome. Digests use sorted JSON serialization with domain labels.

One active rack refers to immutable historical generations. Replacing it updates the active record and embeds the issuing order in the new historical generation. Job computation uses the actual assigned seats and a deterministic token classifier. This gives the workbench distinct reference and candidate replies without requiring a model download. A staged execution records its original seat arrangement and request digest. The consumer sees the output payload only after collection.

The reader uses the same journal and domain services as the command line. Its read transactions are short and independent of the operator's session. The `bench` command times independent exact report calculations and emits throughput, p95 and traced peak memory. The seeded `fuzz` command checks full-reveal equality over different delivery orders.

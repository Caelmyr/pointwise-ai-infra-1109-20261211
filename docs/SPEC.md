# Operator interface

Set `PYTHONPATH=src`. The CLI has a global `--db` path before its subcommand. It prints JSON on stdout and emits an error on stderr with status 2 for invalid operations. Name fields take lowercase ASCII letters, digits and hyphens and start with a letter. JSON files have at most 256 KiB. Operations accept exact content retries and report changed retries as conflicts.

## Review protocol

`register FILE` names the line, on-duty operator, reference revision and candidate revision. `open LINE FILE` arranges a trial for that immutable line and declares a positive risk threshold power, a count of committed slots, and an independent roster of reviewers. Inspect the arrangement through `profile`, `trials`, `commitment`, `independence`, and `compare-profiles`. `propose LINE TRIAL FILE` checks a potential reviewer roster and requested coverage against the existing registration.

`submit LINE TRIAL FILE` takes a `reviews` array. Each review specifies `sequence`, `reviewer`, `outcome` (`pass` or `fail`), and a `source` digest for that request. A position can be populated only by a reviewer in the protocol. The same source cannot occupy two positions in a trial. A conflict rolls back the packet. `submit-preview` runs a nonmutating intake check. `reviews` pages over received items and distinguishes already revealed positions. Read the smallest missing slots through `gaps`, a source through `source`, or review coverage through `reviewer`.

`report` returns counts, exact risk units, their observed peak, and a witness when the review permits a hold. Only the contiguous committed prefix from position 1 is visible to the risk calculation. `path`, `snippet`, `trace`, `frontier`, `movement` and `compare` expose the trajectory. `verify-witness LINE TRIAL FILE` compares an asserted crossing position and witness digest with the current evidence. A report without contiguous evidence is explicitly marked `no-evidence`.

## Holds and two-seat adoption

`hold LINE TRIAL NAME` issues an order from an authorized risk witness. The existing `order LINE FILE` issues an independent practice order with the line operator and reason. `check-order`, `receipt` and `notice-history` distinguish locally issued authority, actual adoption, and historical presence. `orders`, `pending` and `authorities` list the adoption queue and history.

`adopt LINE NAME` commits the actual rack change for a known order. For practice orders only, `--policy fallback` or `--policy inspection` allows the operator to reproduce a reference or inspection placement. Risk orders use the workbench default. Each order is bound to a rack generation at most once. Retrying an older adoption reads its previous receipt and keeps the newer active generation. `rack`, `layouts`, `layout`, `same-rack`, `adoption`, `verify-layout` and `seat-changes` expose live and historical layouts. The normal setup uses candidate live inference. After a hold candidate can only participate in paired inspection. Live reference operation requires two reference seats. Paired inspection requires one reference and one candidate seat on the same active rack.

## Inference handoff

`start LINE FILE` records `job`, `lane` (`live` or `probe`), and input `text`. `compute LINE JOB` executes the assigned local model service within the currently active layout and stages a receipt. `collect LINE JOB` is the handoff to the consumer. `infer LINE FILE` performs these actions together in one journal transaction. Jobs cannot change their frozen input. Repeated delivery reads the same receipt. Results include the model revision, seat, category and input match count. `job`, `jobs`, `lane`, `delivery-check` and `verify-delivery` are read-only checks.

The HTTP reader exposes `/healthz`, `/routes`, `/risk/{line}/{trial}`, `/rack/{line}`, `/result/{line}/{job}`, `/receipt/{line}/{order}` and `/activity/{line}?after=0&limit=20`. The result route exposes the same job state as the operator CLI. HTTP handles validation errors with status 400 and unknown routes with 404. `events`, `event`, `page-check`, `audit`, `inventory` and `lines` inspect the durable journal.

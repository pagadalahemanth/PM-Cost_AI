# Synthetic Variance and Approval Governance

Version 1.0; fictional training material for the PM-Cost_AI demonstration.

## Variance approval bands

The comparison engine rounds percentage changes to two decimal places. Apply
the following policy to the absolute rounded percentage:

- At or below 5.00%: `AUTO_APPROVE_ELIGIBLE`.
- Above 5.00% and at or below 10.00%: `L1_L2_REVIEW_REQUIRED`.
- Above 10.00%: `FINANCE_ESCALATION`.

The calculation and comparison are deterministic. AI-generated explanations
must use the verified values returned by the application and must not invent
or recompute financial facts.

## Price and formulation effects

For a material present in both calculations, the price effect is the rate
change multiplied by the prior quantity. The quantity/formulation effect is
the quantity change multiplied by the current rate. Rounding residuals are
assigned deterministically so the effects reconcile to the line amount delta.
New or removed materials are represented as drivers rather than being hidden.

## Immutable evidence and governance

Saved calculation headers, input snapshots, and detail-line snapshots are
historical evidence and are not rewritten when a scenario or later price is
created. A what-if simulation is in-memory only. Any quotation-derived price
must be approved by a person or pass the configured automatic-match policy
before it can be committed.

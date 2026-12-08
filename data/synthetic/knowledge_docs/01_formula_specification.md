# Synthetic Packaging Cost Formula Specification

Version 1.0; fictional training material for the PM-Cost_AI demonstration.

## Recipe basis

A recipe revision lists material percentages that sum to exactly 100. For each
recipe material, calculate the used quantity as the configured recipe-basis
quantity multiplied by the material percentage divided by 100. Multiply that
quantity by the effective unit price to obtain the raw-material line amount.

## Supported cost component methods

- `RECIPE_BASIS` expands an active recipe revision using its material prices.
- `FIXED_AMOUNT` adds the configured amount once.
- `RATE_PER_UNIT` multiplies the configured rate by the recipe-basis quantity.
- `PERCENTAGE_OF_SUBTOTAL` multiplies the current subtotal by the configured
  percentage divided by 100.

Only the synthetic calculation engine determines numeric totals. An AI
assistant may describe stored results but must not replace the calculation.

## Rounding and traceability

Amounts are `Decimal` values rounded with `ROUND_HALF_UP` to six decimal places
at calculation-line boundaries. The saved calculation total must reconcile to
the sum of its lines. Each calculation stores an immutable JSONB input snapshot
and line-level evidence so that a later comparison can be traced to its source.

## Effective dates and site scope

Price intervals are half-open: `effective_from <= date < effective_to`, with a
null `effective_to` representing no known end. A price scoped to the requested
site takes precedence over a global price whose `site_id` is null. A commit
must close an eligible prior open interval and must reject other overlapping
intervals.

# Conceptual domain model

This independently designed model describes domain entities and relationships
for a synthetic packaging costing application. SQLAlchemy models and Alembic
migrations implement the relational schema; domain rules enforce cross-row
calculation requirements such as recipe percentages totaling 100%. Internal
identifiers are generated surrogate keys; readable business codes are
separate, unique attributes.

## Master data

### `raw_material`

- **Purpose:** identifies an ingredient used in a packaging recipe.
- **Important attributes:** `material_code`, `name`, `category`, `base_uom`,
  `active`.
- **Primary key:** `id`.
- **Foreign keys:** none.
- **Relationships:** has many prices, and can appear in many recipe components.
- **Synthetic example:** `RM-SYN-001`, “Sample polymer resin”, base unit `KG`.

### `supplier`

- **Purpose:** identifies a fictional supplier independently of its prices.
- **Important attributes:** `supplier_code`, `display_name`, `active`.
- **Primary key:** `id`.
- **Foreign keys:** none.
- **Relationships:** has many raw-material prices and packaging cost mappings.
- **Synthetic example:** `SUP-SYN-001`, “Example Supplier A”.

### `site`

- **Purpose:** identifies a fictional manufacturing or costing location.
- **Important attributes:** `site_code`, `name`, `active`.
- **Primary key:** `id`.
- **Foreign keys:** none.
- **Relationships:** can scope raw-material prices and has many packaging cost
  mappings.
- **Synthetic example:** `SITE-SYN-001`, “Example Plant North”.

### `business_unit`

- **Purpose:** identifies a fictional business classification used when
  selecting a packaging cost.
- **Important attributes:** `business_unit_code`, `name`, `active`.
- **Primary key:** `id`.
- **Foreign keys:** none.
- **Relationships:** has many packaging cost mappings.
- **Synthetic example:** `BU-SYN-001`, “Example Flexible Packaging”.

### `packaging_material`

- **Purpose:** identifies a finished packaging item whose cost is calculated.
- **Important attributes:** `material_code`, `description`, `finished_uom`,
  `active`.
- **Primary key:** `id`.
- **Foreign keys:** none.
- **Relationships:** has many packaging cost mappings over time and across
  business dimensions.
- **Synthetic example:** `PKG-SYN-001`, “Sample beverage pouch”, unit `EA`.

## Raw-material pricing

### `raw_material_price`

- **Purpose:** records a supplier's price for a raw material over a defined
  effective period.
- **Important attributes:** `raw_material_id`, `supplier_id`, optional
  `site_id`, `unit_price`, `currency`, `unit_of_measure`, `effective_from`,
  optional `effective_to`.
- **Primary key:** `id`.
- **Foreign keys:** `raw_material_id` to `raw_material`, `supplier_id` to
  `supplier`, and optional `site_id` to `site`.
- **Relationships:** each price belongs to one raw material and one supplier;
  one material, supplier, or site may be associated with many price records.
- **Synthetic example:** sample resin from `SUP-SYN-001` at `120.2500 INR/KG`
  from a fictional effective date.

Prices are appended when they change; old records are not overwritten. Use a
half-open validity interval, `[effective_from, effective_to)`, so adjacent
periods meet without overlapping. A null end date means no scheduled end.
Overlapping prices for the same material, supplier, site scope, currency, and
unit are not allowed.

## Recipes and revisions

### `recipe`

- **Purpose:** gives a stable identity to a named material formulation.
- **Important attributes:** `recipe_code`, `name`, `active`.
- **Primary key:** `id`.
- **Foreign keys:** none.
- **Relationships:** has one or more `recipe_version` records.
- **Synthetic example:** `REC-SYN-001`, “Sample pouch laminate”.

### `recipe_version`

- **Purpose:** preserves one approved or draft revision of a recipe.
- **Important attributes:** `recipe_id`, `version_number`, `effective_from`,
  optional `effective_to`, `status`.
- **Primary key:** `id`.
- **Foreign keys:** `recipe_id` to `recipe`.
- **Relationships:** belongs to one recipe and has one or more recipe
  components when complete; a draft may have none. A version can be selected
  by cost structures and calculations.
- **Synthetic example:** version 2 of `REC-SYN-001`, effective after a
  fictional reformulation.

The pair `(recipe_id, version_number)` is unique. Components belong to an
exact version, never just to the recipe identity, so later edits do not change
past formulations. A draft can be incomplete, but a version must have
components totaling 100% before it is selected for costing.

### `recipe_component`

- **Purpose:** records one raw material's share in a specific recipe version.
- **Important attributes:** `recipe_version_id`, `raw_material_id`,
  `sequence_number`, `percentage`, optional `target_quantity`, `unit_of_measure`.
- **Primary key:** `id`.
- **Foreign keys:** `recipe_version_id` to `recipe_version`,
  `raw_material_id` to `raw_material`.
- **Relationships:** each component belongs to one recipe version and one raw
  material; each version and material may be used in many components.
- **Synthetic example:** sample polymer resin at `60.000000%` in version 1.

Component percentages must be greater than zero and sum to 100% for a
complete recipe version. A version/material pair is unique in the initial
design; whether repeated ingredients in one recipe are a valid use case
remains an open question.

## Cost structures and revisions

### `cost_structure`

- **Purpose:** gives a stable identity to a set of cost rules for a packaging
  item.
- **Important attributes:** `cost_structure_code`, `name`, `active`.
- **Primary key:** `id`.
- **Foreign keys:** none.
- **Relationships:** has one or more `cost_structure_version` records.
- **Synthetic example:** `CS-SYN-001`, “Sample pouch standard costing”.

### `cost_structure_version`

- **Purpose:** preserves a revision of the costing assumptions and charges.
- **Important attributes:** `cost_structure_id`, `version_number`,
  `effective_from`, optional `effective_to`, `currency`, `status`.
- **Primary key:** `id`.
- **Foreign keys:** `cost_structure_id` to `cost_structure`.
- **Relationships:** belongs to one cost structure and has cost structure
  components; mappings and calculations select an exact version.
- **Synthetic example:** version 1 of `CS-SYN-001` in `INR`.

The pair `(cost_structure_id, version_number)` is unique. The version's
components include exactly one recipe-basis component before activation; it
references a specific `recipe_version`. Other components represent configured
charges such as conversion, labour, overhead, wastage, or freight.

### `cost_structure_component`

- **Purpose:** represents either the recipe basis or one additional charge in
  a cost structure version.
- **Important attributes:** `cost_structure_version_id`, `component_code`,
  `component_type`, `calculation_method`, `value`, `unit_of_measure`, optional
  `recipe_version_id`, `sequence_number`.
- **Primary key:** `id`.
- **Foreign keys:** `cost_structure_version_id` to
  `cost_structure_version`; optional `recipe_version_id` to `recipe_version`
  for the recipe-basis component.
- **Relationships:** each component belongs to one cost structure version;
  a recipe version can be selected as the basis for multiple cost structure
  versions.
- **Synthetic example:** a recipe-basis component selecting version 2 of
  `REC-SYN-001`, plus a conversion charge for the same cost structure version.

Valid `component_type` values are `RECIPE`, `CONVERSION`, `LABOUR`, `OVERHEAD`,
`WASTAGE`, and `FREIGHT`. A recipe-basis component must reference a recipe
version; other component types must not. The selected recipe version is
immutable for that cost structure version.

## Packaging mapping

### `packaging_cost_mapping`

- **Purpose:** selects the applicable supplier and cost structure version for
  a packaging material in a business unit and site.
- **Important attributes:** `mapping_code`, `packaging_material_id`,
  `business_unit_id`, `site_id`, `supplier_id`, `cost_structure_version_id`,
  `effective_from`, optional `effective_to`, `status`.
- **Primary key:** `id`.
- **Foreign keys:** references `packaging_material`, `business_unit`, `site`,
  `supplier`, and `cost_structure_version`.
- **Relationships:** each mapping points to exactly one record in each
  dimension; each dimension record can participate in many mappings.
- **Synthetic example:** `MAP-SYN-001` maps `PKG-SYN-001` to `SITE-SYN-001`,
  `BU-SYN-001`, `SUP-SYN-001`, and `CS-SYN-001` version 1 for a fictional
  period.

This is an associative business entity, not a list of IDs stored on
`packaging_material`. Its own identity, status, and effective dates allow
multiple valid material/site/supplier/cost combinations. Conflicting active
mappings for the same material, business unit, and site must be prevented or
resolved by an explicit selection rule.

## Calculation history

### `cost_calculation`

- **Purpose:** records one completed calculation and the exact inputs used.
- **Important attributes:** `mapping_id`, `recipe_version_id`,
  `cost_structure_version_id`, `effective_on`, `total_cost`, `currency`,
  `input_snapshot`, `formula_version`, `calculated_at`.
- **Primary key:** `id`.
- **Foreign keys:** references `packaging_cost_mapping`, `recipe_version`,
  and `cost_structure_version`.
- **Relationships:** each calculation uses one mapping and exact versions;
  one mapping or version can be used by many calculations. A calculation has
  one or more detail lines.
- **Synthetic example:** a calculation for `MAP-SYN-001` totals `150.0000 INR`
  on a fictional business date using recipe version 2 and cost-structure
  version 1.

The `input_snapshot` records the resolved prices, quantities, units, mapping
dimensions, and other inputs needed to explain the result as they were at
calculation time. The calculation is append-only: changed inputs produce a
new record rather than overwriting the old result. Its `recipe_version_id`
must match the recipe-basis component selected by its
`cost_structure_version_id`, and its `total_cost` must reconcile to its detail
lines under the chosen rounding policy.

### `cost_calculation_line`

- **Purpose:** records one traceable contribution to a calculation total.
- **Important attributes:** `cost_calculation_id`, `line_number`,
  `component_type`, `description_snapshot`, `quantity`, `unit_rate`, `amount`,
  optional source identifiers, `line_snapshot`.
- **Primary key:** `id`.
- **Foreign keys:** `cost_calculation_id` to `cost_calculation`; source
  references may point to `recipe_component`, `raw_material_price`, or
  `cost_structure_component`.
- **Relationships:** each line belongs to one calculation; a source record
  may be referenced by many historical lines.
- **Synthetic example:** a raw-material line contributes `100.0000 INR` from
  a selected synthetic resin price, while a freight line contributes
  `15.0000 INR`.

The line snapshot preserves the names, codes, rates, units, and formula
context that were actually used. This is intentional historical duplication,
not a replacement for normalized master data.

## Relationship summary

- **One-to-one:** no separate one-to-one entity is required by the initial
  scope. The calculation snapshot is one-to-one with its calculation but is
  stored as snapshot attributes on that calculation, not as another entity.
- **One-to-many:** examples include recipe to recipe versions, recipe version
  to components, supplier to raw-material prices, and calculation to lines.
- **Many-to-many:** recipes and raw materials are many-to-many through
  `recipe_component`. Packaging materials and sites are many-to-many through
  `packaging_cost_mapping`; that mapping also records business unit, supplier,
  cost structure version, status, and effective dates.
- **Referential integrity:** every foreign key must refer to an existing
  entity. Historical references should not be silently reassigned or
  cascaded away.
- **Uniqueness:** business codes are unique within their entity type;
  version numbers are unique within their parent; line numbers are unique
  within a calculation; and effective-dated records must not overlap within
  their defined scope.

## Normalization and financial representation

- **1NF:** keep values atomic. Recipe ingredients are separate
  `recipe_component` records, not a comma-separated material list.
- **2NF:** if a junction uses a composite business key, attributes must depend
  on the whole key. For example, a recipe percentage belongs to a particular
  recipe version/material pair, not just to the raw material.
- **3NF:** keep facts with the entity they describe. Supplier names belong to
  `supplier`, not repeated on every `raw_material_price`.
- **Intentional snapshot duplication:** calculation input and line snapshots
  repeat descriptive values so a historical result remains explainable after
  master data or prices change.

Use PostgreSQL `NUMERIC` for money, rates, quantities, and proportions. For
example, `NUMERIC(18, 4)` is a reasonable starting point for unit prices and
amounts, and `NUMERIC(12, 6)` for quantities or percentages; final precision
and scale depend on currency and business rounding rules. Binary `FLOAT`
cannot represent many decimal fractions exactly, so repeated arithmetic may
introduce small errors into financial totals. Use Python `Decimal`, created
from decimal strings (for example, `Decimal("120.2500")`), and define an
explicit rounding policy.

## Future approval, audit, and AI considerations

Approval workflows are future design work. A later model should record
approval requests and ordered approval steps, including actor, role, outcome,
timestamp, and reason. Each approval must reference the exact recipe or cost
structure version submitted; approving a parent identity must not implicitly
approve a newer version. Audit events should preserve who changed what and
when without making historical calculations mutable.

The model supports future cost variance analysis through comparable
calculations and component lines. Read-only application tools can retrieve a
mapping, selected versions, prices, and line-level evidence for LLM
explanations. Future RAG can store documents and embeddings separately from
business facts; pgvector can retrieve formula or policy passages, while SQL
remains the source for exact prices and totals. No embedding fields are
proposed on these business entities.

## Security and data quality

- Use synthetic data and fictional supplier/site names only.
- Do not add company-specific identifiers, real supplier details, or
  production data.
- Enforce foreign keys and unique business codes.
- Require effective end dates to be later than start dates; prevent
  conflicting overlapping periods within a pricing or mapping scope.
- Require positive prices and quantities where applicable, and constrain
  recipe percentages to valid positive values whose version total is 100%.
- Validate currency and unit codes against an agreed list.
- Preserve calculation snapshots as append-only evidence.

## Assumptions

- Surrogate numeric IDs are internal keys; human-readable codes are separate.
- Recipe percentages sum to 100% for a complete recipe version.
- Effective periods use inclusive start and exclusive end dates.
- A cost structure version selects exactly one recipe version through its
  recipe-basis component.
- A mapping selects one supplier and one cost structure version for a
  material/business-unit/site scope.
- Calculation amounts are per the mapped packaging material's unit unless a
  future quantity model defines another basis.

## Unanswered business questions

1. Are prices scoped by site, or can a global supplier price be inherited by a
   site?
2. Are effective dates calendar dates, timestamps, or accounting periods?
3. What determines precedence when a mapping is missing or multiple mapping
   candidates exist?
4. Can one recipe contain the same raw material more than once?
5. Which currencies, units, conversions, and exchange-rate dates are needed?
6. Are charges fixed per packaging unit, percentage-based, quantity-based, or
   a combination?
7. Which rounding mode and precision apply at line and total levels?
8. Do taxes, discounts, minimum order quantities, or payment terms affect
   calculated cost, or remain commercial metadata?
9. Which workflow states and actor identities are needed for approvals and
   audit retention?
10. Can historical calculations be rerun under a newer formula version, and
    how should those results be distinguished from the original calculation?

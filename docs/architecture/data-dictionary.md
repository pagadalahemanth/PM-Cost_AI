# Conceptual data dictionary

This dictionary describes proposed attributes and types for the Day 3
conceptual model. It is not SQL DDL and does not create database tables.
Recommended precision is provisional and must be confirmed against currency,
unit-conversion, and rounding requirements.

Unless noted otherwise, entities use a generated `BIGINT` primary key named
`id`. Business codes are separate `VARCHAR(32)` values and unique within
their entity type. Foreign keys are `BIGINT` references to the corresponding
entity.

## Master data

### `raw_material`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Internal identifier |
| `material_code` | `VARCHAR(32)` | Unique, required | Synthetic material code |
| `name` | `VARCHAR(160)` | Required | Display name |
| `category` | `VARCHAR(40)` | Required | Material classification |
| `base_uom` | `VARCHAR(16)` | Required | Base unit of measure |
| `active` | `BOOLEAN` | Required | Whether available for new use |
| `created_at` | `TIMESTAMPTZ` | Required | Record creation time |

### `supplier`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Internal identifier |
| `supplier_code` | `VARCHAR(32)` | Unique, required | Fictional supplier code |
| `display_name` | `VARCHAR(160)` | Required | Fictional supplier name |
| `active` | `BOOLEAN` | Required | Whether available for new use |
| `created_at` | `TIMESTAMPTZ` | Required | Record creation time |

Do not include real supplier contact or banking details in this portfolio
model.

### `site`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Internal identifier |
| `site_code` | `VARCHAR(32)` | Unique, required | Fictional site code |
| `name` | `VARCHAR(160)` | Required | Fictional site name |
| `active` | `BOOLEAN` | Required | Whether available for new use |
| `created_at` | `TIMESTAMPTZ` | Required | Record creation time |

### `business_unit`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Internal identifier |
| `business_unit_code` | `VARCHAR(32)` | Unique, required | Fictional unit code |
| `name` | `VARCHAR(160)` | Required | Business classification |
| `active` | `BOOLEAN` | Required | Whether available for new use |
| `created_at` | `TIMESTAMPTZ` | Required | Record creation time |

### `packaging_material`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Internal identifier |
| `material_code` | `VARCHAR(32)` | Unique, required | Fictional finished-item code |
| `description` | `VARCHAR(200)` | Required | Packaging item description |
| `finished_uom` | `VARCHAR(16)` | Required | Unit used for finished-item cost |
| `active` | `BOOLEAN` | Required | Whether available for new use |
| `created_at` | `TIMESTAMPTZ` | Required | Record creation time |

## Prices and recipes

### `raw_material_price`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Price record |
| `raw_material_id` | `BIGINT` | FK, required | Priced material |
| `supplier_id` | `BIGINT` | FK, required | Quoting supplier |
| `site_id` | `BIGINT` | FK, nullable | Optional site-specific scope |
| `unit_price` | `NUMERIC(18, 4)` | Positive, required | Price per listed unit |
| `currency` | `VARCHAR(3)` | Required | Currency code |
| `unit_of_measure` | `VARCHAR(16)` | Required | Unit the price applies to |
| `effective_from` | `DATE` | Required | Inclusive start date |
| `effective_to` | `DATE` | Nullable, later than start | Exclusive end date |
| `created_at` | `TIMESTAMPTZ` | Required | When this price record was captured |

Prevent overlapping periods for the same material, supplier, site scope,
currency, and unit. Preserve superseded price rows.

### `recipe`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Stable recipe identity |
| `recipe_code` | `VARCHAR(32)` | Unique, required | Fictional recipe code |
| `name` | `VARCHAR(160)` | Required | Recipe name |
| `active` | `BOOLEAN` | Required | Whether new versions may be created |

### `recipe_version`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Exact recipe revision |
| `recipe_id` | `BIGINT` | FK, required | Parent recipe |
| `version_number` | `INTEGER` | Unique per recipe, positive | Revision sequence |
| `effective_from` | `DATE` | Required | Inclusive validity start |
| `effective_to` | `DATE` | Nullable, later than start | Exclusive validity end |
| `status` | `VARCHAR(24)` | Required | Draft, active, or retired lifecycle |

### `recipe_component`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Component identity |
| `recipe_version_id` | `BIGINT` | FK, required | Exact recipe version |
| `raw_material_id` | `BIGINT` | FK, required | Ingredient |
| `sequence_number` | `INTEGER` | Unique within version | Stable display/calculation order |
| `percentage` | `NUMERIC(12, 6)` | Greater than 0 | Ingredient share |
| `target_quantity` | `NUMERIC(18, 6)` | Nullable, nonnegative | Optional batch quantity |
| `unit_of_measure` | `VARCHAR(16)` | Nullable | Unit for optional quantity |

The percentage total must equal 100% for a complete version. The initial
assumption is one component per material per version.

## Cost structures

### `cost_structure`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Stable costing-rule identity |
| `cost_structure_code` | `VARCHAR(32)` | Unique, required | Fictional cost-structure code |
| `name` | `VARCHAR(160)` | Required | Description |
| `active` | `BOOLEAN` | Required | Whether new versions may be created |

### `cost_structure_version`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Exact cost-structure revision |
| `cost_structure_id` | `BIGINT` | FK, required | Parent cost structure |
| `version_number` | `INTEGER` | Unique per structure, positive | Revision sequence |
| `effective_from` | `DATE` | Required | Inclusive validity start |
| `effective_to` | `DATE` | Nullable, later than start | Exclusive validity end |
| `currency` | `VARCHAR(3)` | Required | Currency for resulting charges |
| `status` | `VARCHAR(24)` | Required | Draft, active, or retired lifecycle |

### `cost_structure_component`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Component identity |
| `cost_structure_version_id` | `BIGINT` | FK, required | Parent version |
| `component_code` | `VARCHAR(32)` | Unique within version | Component identifier |
| `component_type` | `VARCHAR(24)` | Required | Recipe, conversion, labour, overhead, wastage, or freight |
| `calculation_method` | `VARCHAR(24)` | Required | Fixed amount, rate, or other agreed method |
| `value` | `NUMERIC(18, 6)` | Required, nonnegative | Configured amount or rate |
| `unit_of_measure` | `VARCHAR(16)` | Nullable | Unit for the configured value |
| `recipe_version_id` | `BIGINT` | FK, nullable | Set only for the recipe-basis component |
| `sequence_number` | `INTEGER` | Unique within version | Calculation/display order |

Each cost-structure version selects exactly one recipe version through its
recipe-basis component. Other component types must not set
`recipe_version_id`.

## Mapping and calculations

### `packaging_cost_mapping`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Mapping identity |
| `mapping_code` | `VARCHAR(32)` | Unique, required | Fictional mapping code |
| `packaging_material_id` | `BIGINT` | FK, required | Finished packaging item |
| `business_unit_id` | `BIGINT` | FK, required | Applicable business unit |
| `site_id` | `BIGINT` | FK, required | Applicable site |
| `supplier_id` | `BIGINT` | FK, required | Selected packaging supplier |
| `cost_structure_version_id` | `BIGINT` | FK, required | Exact costing version |
| `effective_from` | `DATE` | Required | Inclusive mapping start |
| `effective_to` | `DATE` | Nullable, later than start | Exclusive mapping end |
| `status` | `VARCHAR(24)` | Required | Draft, active, or retired lifecycle |

Conflicting active mappings for the same packaging material, business unit,
and site scope must be prevented or resolved explicitly.

### `cost_calculation`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Immutable calculation identity |
| `mapping_id` | `BIGINT` | FK, required | Mapping used |
| `recipe_version_id` | `BIGINT` | FK, required | Exact recipe version used |
| `cost_structure_version_id` | `BIGINT` | FK, required | Exact cost version used |
| `effective_on` | `DATE` | Required | Business date for price resolution |
| `total_cost` | `NUMERIC(20, 6)` | Required, nonnegative | Calculated total |
| `currency` | `VARCHAR(3)` | Required | Total currency |
| `input_snapshot` | `JSONB` | Required | Resolved input values at calculation time |
| `formula_version` | `VARCHAR(32)` | Required | Deterministic calculation-rule version |
| `calculated_at` | `TIMESTAMPTZ` | Required | Calculation timestamp |

The selected recipe version must match the recipe-basis component in the
selected cost-structure version. `total_cost` must reconcile to its lines
under the agreed rounding policy.

### `cost_calculation_line`

| Attribute | Recommended type | Key / rule | Meaning |
|---|---|---|---|
| `id` | `BIGINT` | PK | Line identity |
| `cost_calculation_id` | `BIGINT` | FK, required | Parent calculation |
| `line_number` | `INTEGER` | Unique within calculation | Stable line order |
| `component_type` | `VARCHAR(24)` | Required | Ingredient or charge category |
| `description_snapshot` | `VARCHAR(200)` | Required | Display description as calculated |
| `quantity` | `NUMERIC(18, 6)` | Nullable | Quantity used |
| `unit_of_measure` | `VARCHAR(16)` | Nullable | Quantity/rate unit |
| `unit_rate` | `NUMERIC(18, 6)` | Nullable | Rate used |
| `amount` | `NUMERIC(20, 6)` | Required | Line contribution to total |
| `recipe_component_id` | `BIGINT` | FK, nullable | Ingredient definition used |
| `raw_material_price_id` | `BIGINT` | FK, nullable | Exact effective price used |
| `cost_structure_component_id` | `BIGINT` | FK, nullable | Charge definition used |
| `line_snapshot` | `JSONB` | Required | Source labels and inputs as calculated |

Source references are nullable because a raw-material line and a configured
charge line have different sources. The conceptual rule is that each line
references the appropriate source record(s) for its `component_type`.

## Cross-cutting conventions

- Use `NUMERIC`, not binary `FLOAT`, for financial amounts, rates, and
  quantities. The listed precision is a starting point, not a final
  accounting policy.
- In Python, use `Decimal` constructed from strings and explicit rounding
  rules.
- Use `TIMESTAMPTZ` for event timestamps and `DATE` for business-effective
  dates unless requirements establish time-of-day validity.
- Enforce foreign-key integrity, unique business codes, positive version
  numbers, valid date ranges, positive recipe percentages, and a 100% recipe
  total.
- Use only synthetic examples and fictional identifiers. Do not store
  real supplier details, corporate identifiers, or production records.
- Approval and audit records are future design work; no approval tables or
  implementation are included in this Day 3 model.

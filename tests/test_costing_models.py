from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Float,
    ForeignKeyConstraint,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB

from pkg_cost_ai.infrastructure.database.base import Base
from pkg_cost_ai.infrastructure.database.models import (
    AiExecutionLog,
    BusinessUnit,
    CatalogEmbedding,
    ChatMessage,
    ChatSession,
    CostCalculation,
    CostCalculationLine,
    CostStructure,
    CostStructureComponent,
    CostStructureVersion,
    KnowledgeChunk,
    KnowledgeDocument,
    PackagingCostMapping,
    PackagingMaterial,
    RawMaterial,
    RawMaterialPrice,
    QuoteIngestionBatch,
    QuoteIngestionItem,
    Recipe,
    RecipeComponent,
    RecipeVersion,
    Site,
    Supplier,
)


EXPECTED_MODELS = {
    "raw_material": RawMaterial,
    "supplier": Supplier,
    "site": Site,
    "business_unit": BusinessUnit,
    "packaging_material": PackagingMaterial,
    "raw_material_price": RawMaterialPrice,
    "recipe": Recipe,
    "recipe_version": RecipeVersion,
    "recipe_component": RecipeComponent,
    "cost_structure": CostStructure,
    "cost_structure_version": CostStructureVersion,
    "cost_structure_component": CostStructureComponent,
    "packaging_cost_mapping": PackagingCostMapping,
    "cost_calculation": CostCalculation,
    "cost_calculation_line": CostCalculationLine,
    "catalog_embedding": CatalogEmbedding,
    "quote_ingestion_batch": QuoteIngestionBatch,
    "quote_ingestion_item": QuoteIngestionItem,
    "knowledge_document": KnowledgeDocument,
    "knowledge_chunk": KnowledgeChunk,
    "chat_session": ChatSession,
    "chat_message": ChatMessage,
    "ai_execution_log": AiExecutionLog,
}


def test_all_models_are_importable_and_registered():
    assert set(Base.metadata.tables) == set(EXPECTED_MODELS)
    assert all(
        model.__table__.name == table_name
        for table_name, model in EXPECTED_MODELS.items()
    )


def test_all_models_have_identity_bigint_primary_keys():
    for model in EXPECTED_MODELS.values():
        primary_key = model.__table__.c.id
        assert isinstance(primary_key.type, BigInteger)
        assert primary_key.primary_key
        assert primary_key.identity is not None
        assert primary_key.identity.always


def test_financial_and_quantity_columns_use_numeric():
    numeric_columns = {
        "raw_material_price": ("unit_price",),
        "recipe_component": ("percentage", "target_quantity"),
        "cost_structure_component": ("value",),
        "cost_calculation": ("total_cost",),
        "cost_calculation_line": ("quantity", "unit_rate", "amount"),
        "quote_ingestion_item": ("unit_price", "confidence_score"),
        "ai_execution_log": ("estimated_cost_usd", "latency_ms"),
    }

    for table_name, column_names in numeric_columns.items():
        table = Base.metadata.tables[table_name]
        for column_name in column_names:
            column_type = table.c[column_name].type
            assert isinstance(column_type, Numeric)
            assert not isinstance(column_type, Float)


def test_calculation_snapshots_use_postgresql_jsonb():
    assert isinstance(
        CostCalculation.__table__.c.input_snapshot.type,
        JSONB,
    )
    assert isinstance(
        CostCalculationLine.__table__.c.line_snapshot.type,
        JSONB,
    )
    assert isinstance(
        QuoteIngestionItem.__table__.c.candidates_json.type,
        JSONB,
    )
    assert isinstance(ChatMessage.__table__.c.structured_payload.type, JSONB)
    assert isinstance(ChatMessage.__table__.c.tool_calls_json.type, JSONB)
    assert CatalogEmbedding.__table__.c.embedding.type.dim == 1536
    assert KnowledgeChunk.__table__.c.embedding.type.dim == 1536


def test_expected_unique_and_check_constraints_exist():
    expected_unique_columns = {
        "recipe_component": {
            ("recipe_version_id", "sequence_number"),
            ("recipe_version_id", "raw_material_id"),
        },
        "cost_structure_component": {
            ("cost_structure_version_id", "component_code"),
            ("cost_structure_version_id", "sequence_number"),
        },
        "cost_calculation_line": {
            ("cost_calculation_id", "line_number"),
        },
        "catalog_embedding": {("entity_type", "entity_id")},
        "quote_ingestion_item": {("batch_id", "line_number")},
        "knowledge_document": {("doc_code",)},
        "knowledge_chunk": {("document_id", "chunk_index")},
        "chat_session": {("session_uuid",)},
    }
    for table_name, column_groups in expected_unique_columns.items():
        constraints = Base.metadata.tables[table_name].constraints
        actual = {
            tuple(column.name for column in constraint.columns)
            for constraint in constraints
            if isinstance(constraint, UniqueConstraint)
        }
        assert column_groups.issubset(actual)

    checks = {
        table.name: {
            constraint.name
            for constraint in table.constraints
            if isinstance(constraint, CheckConstraint)
        }
        for table in Base.metadata.tables.values()
    }
    assert "ck_cost_structure_component_recipe_ref_rule" in checks[
        "cost_structure_component"
    ]
    assert "ck_raw_material_price_dates_valid" in checks["raw_material_price"]
    assert "ck_cost_calculation_total_nonneg" in checks["cost_calculation"]
    assert "ck_quote_ingestion_item_dates_valid" in checks["quote_ingestion_item"]
    assert "ck_ai_execution_log_guard_status_valid" in checks["ai_execution_log"]


def test_lookup_indexes_and_foreign_key_delete_rules_exist():
    expected_indexes = {
        "raw_material_price": "ix_rm_price_lookup",
        "packaging_cost_mapping": "ix_pkg_mapping_scope",
        "cost_calculation": "ix_cost_calc_mapping_date",
        "catalog_embedding": "ix_catalog_emb_vec",
        "knowledge_chunk": "ix_know_chunk_vec",
        "ai_execution_log": "ix_ai_execution_log_created_at",
    }
    for table_name, index_name in expected_indexes.items():
        indexes = Base.metadata.tables[table_name].indexes
        assert any(index.name == index_name for index in indexes)

    catalog_indexes = {
        index.name: index
        for index in CatalogEmbedding.__table__.indexes
    }
    assert catalog_indexes["ix_catalog_emb_vec"].dialect_options["postgresql"][
        "using"
    ] == "hnsw"
    assert catalog_indexes["ix_catalog_emb_vec"].dialect_options["postgresql"][
        "ops"
    ]["embedding"] == "vector_cosine_ops"
    assert catalog_indexes["ix_catalog_emb_trgm"].dialect_options["postgresql"][
        "using"
    ] == "gin"
    assert catalog_indexes["ix_catalog_emb_trgm"].dialect_options["postgresql"][
        "ops"
    ]["canonical_text"] == "gin_trgm_ops"
    knowledge_indexes = {
        index.name: index
        for index in KnowledgeChunk.__table__.indexes
    }
    assert knowledge_indexes["ix_know_chunk_vec"].dialect_options["postgresql"][
        "ops"
    ]["embedding"] == "vector_cosine_ops"
    assert knowledge_indexes["ix_know_chunk_trgm"].dialect_options[
        "postgresql"
    ]["ops"]["chunk_text"] == "gin_trgm_ops"

    for table_name, table in Base.metadata.tables.items():
        for constraint in table.constraints:
            if isinstance(constraint, ForeignKeyConstraint):
                assert all(
                    element.ondelete == "RESTRICT"
                    for element in constraint.elements
                ), table_name


def test_constraint_names_fit_postgresql_identifier_limit():
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            assert constraint.name is None or len(constraint.name) <= 63

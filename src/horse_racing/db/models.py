from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from horse_racing.db.base import Base

ARTICLE_SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class RaceArticle(Base):
    __tablename__ = "race_articles"

    slug: Mapped[str] = mapped_column(String(120), primary_key=True)
    race_date: Mapped[date] = mapped_column(Date)
    start_time: Mapped[time | None] = mapped_column(Time)
    content: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_race_articles_order", race_date.desc(), start_time, slug),
    )


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    data_type: Mapped[str] = mapped_column(String(100), nullable=False)
    started_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    completed_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    records_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_written: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)

    documents: Mapped[list[SourceDocument]] = relationship(
        back_populates="ingestion_run", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'completed', 'failed', 'partial')",
            name="valid_status",
        ),
    )


class HistoricalBackfillBatch(Base):
    __tablename__ = "historical_backfill_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    source_name: Mapped[str] = mapped_column(String(100), nullable=False)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    cutoff_policy_json: Mapped[str] = mapped_column(Text, nullable=False)
    started_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    completed_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    records_written_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    validation_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'completed', 'failed')",
            name="valid_historical_backfill_status",
        ),
        Index("ix_historical_backfill_batches_started", "started_at_ms"),
    )


class SourceDocument(Base):
    __tablename__ = "source_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ingestion_run_id: Mapped[int] = mapped_column(
        ForeignKey("ingestion_runs.id", ondelete="CASCADE"), nullable=False
    )
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    endpoint: Mapped[str | None] = mapped_column(String(200))
    operation: Mapped[str | None] = mapped_column(String(100))
    request_params_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    requested_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    retrieved_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    http_status_code: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(String(100))
    response_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    local_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    ingestion_run: Mapped[IngestionRun] = relationship(back_populates="documents")

    __table_args__ = (
        UniqueConstraint(
            "ingestion_run_id",
            "source_url",
            "sha256",
            name="ingestion_run_source_url_sha256",
        ),
        Index("ix_source_documents_retrieved_at_ms", "retrieved_at_ms"),
    )


class Racecourse(Base):
    __tablename__ = "racecourses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kra_meet_code: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    name_ko: Mapped[str] = mapped_column(String(50), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(100))

    races: Mapped[list[Race]] = relationship(back_populates="racecourse")


class Horse(Base):
    __tablename__ = "horses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kra_horse_id: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    name_ko: Mapped[str] = mapped_column(String(100), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(150))
    sex: Mapped[str | None] = mapped_column(String(20))
    birth_date: Mapped[date | None] = mapped_column(Date)
    origin_country: Mapped[str | None] = mapped_column(String(50))
    grade: Mapped[str | None] = mapped_column(String(30))
    meet_code: Mapped[int | None] = mapped_column(Integer)
    sire_kra_id: Mapped[str | None] = mapped_column(String(30))
    sire_name: Mapped[str | None] = mapped_column(String(100))
    dam_kra_id: Mapped[str | None] = mapped_column(String(30))
    dam_name: Mapped[str | None] = mapped_column(String(100))
    last_sale_amount_raw: Mapped[str | None] = mapped_column(String(100))
    profile_observed_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    is_active: Mapped[bool | None] = mapped_column(Boolean)
    active_status_observed_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    active_status_source: Mapped[str | None] = mapped_column(String(100))

    entries: Mapped[list[RaceEntry]] = relationship(back_populates="horse")
    rating_snapshots: Mapped[list[HorseRatingSnapshot]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    weight_history: Mapped[list[HorseWeightHistory]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    training_records: Mapped[list[HorseTraining]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    medical_records: Mapped[list[HorseMedical]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    profile_snapshots: Mapped[list[HorseProfileSnapshot]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    grade_changes: Mapped[list[HorseGradeChange]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    start_training_records: Mapped[list[HorseStartTraining]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    swim_training_records: Mapped[list[HorseSwimTraining]] = relationship(
        back_populates="horse"
    )
    hill_training_records: Mapped[list[HorseHillTraining]] = relationship(
        back_populates="horse"
    )
    jockey_changes: Mapped[list[JockeyChange]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    race_scratches: Mapped[list[RaceScratch]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    equipment_records: Mapped[list[EntryEquipment]] = relationship(
        back_populates="horse", cascade="all, delete-orphan"
    )
    running_trial_results: Mapped[list[RunningTrialResult]] = relationship(
        back_populates="horse"
    )

    __table_args__ = (
        CheckConstraint(
            "(is_active IS NULL AND active_status_observed_at_ms IS NULL "
            "AND active_status_source IS NULL) OR "
            "(is_active IS NOT NULL AND active_status_observed_at_ms > 0 "
            "AND active_status_source IS NOT NULL)",
            name="ck_horses_active_status_evidence",
        ),
        Index("ix_horses_is_active", "is_active"),
    )


class Jockey(Base):
    __tablename__ = "jockeys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kra_jockey_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name_ko: Mapped[str] = mapped_column(String(100), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(150))

    entries: Mapped[list[RaceEntry]] = relationship(back_populates="jockey")
    running_trial_results: Mapped[list[RunningTrialResult]] = relationship(
        back_populates="jockey"
    )


class JockeyAffiliationSnapshot(Base):
    """Membership of a complete official active roster, by base affiliation."""

    __tablename__ = "jockey_affiliation_snapshots"

    jockey_id: Mapped[int] = mapped_column(
        ForeignKey("jockeys.id", ondelete="RESTRICT"), primary_key=True
    )
    observed_on: Mapped[date] = mapped_column(Date, primary_key=True)
    meet_code: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    official_name_ko: Mapped[str] = mapped_column(String(100), nullable=False)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    api_source_url: Mapped[str] = mapped_column(Text, nullable=False)
    api_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    debut_date: Mapped[date | None] = mapped_column(Date)
    riding_weight_own_kg: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    riding_weight_other_kg: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))

    __table_args__ = (
        CheckConstraint("meet_code IN (1, 2, 3)", name="valid_meet_code"),
        CheckConstraint("length(source_sha256) = 64", name="source_sha256_length"),
        CheckConstraint("length(api_sha256) = 64", name="api_sha256_length"),
        CheckConstraint("debut_date >= '1900-01-01'", name="jockey_profile_debut_valid"),
        CheckConstraint("riding_weight_own_kg > 0 AND riding_weight_own_kg < 100",
                        name="jockey_profile_own_weight_valid"),
        CheckConstraint("riding_weight_other_kg > 0 AND riding_weight_other_kg < 100",
                        name="jockey_profile_other_weight_valid"),
        Index("ix_jockey_affiliation_snapshots_observed_meet", "observed_on", "meet_code"),
    )


class Trainer(Base):
    __tablename__ = "trainers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kra_trainer_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name_ko: Mapped[str] = mapped_column(String(100), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(150))

    entries: Mapped[list[RaceEntry]] = relationship(back_populates="trainer")
    running_trial_results: Mapped[list[RunningTrialResult]] = relationship(
        back_populates="trainer"
    )
    affiliation_snapshots: Mapped[list[TrainerAffiliationSnapshot]] = relationship(
        back_populates="trainer"
    )
    historical_regions: Mapped[list[TrainerHistoricalRegion]] = relationship(
        back_populates="trainer"
    )


class TrainerAffiliationSnapshot(Base):
    """A dated observation of a trainer's officially listed stable part."""

    __tablename__ = "trainer_affiliation_snapshots"

    trainer_id: Mapped[int] = mapped_column(
        ForeignKey("trainers.id", ondelete="RESTRICT"), primary_key=True
    )
    observed_on: Mapped[date] = mapped_column(Date, primary_key=True)
    meet_code: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    stable_part: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    official_name_ko: Mapped[str] = mapped_column(String(100), nullable=False)
    stats_as_of: Mapped[date | None] = mapped_column(Date)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    trainer: Mapped[Trainer] = relationship(back_populates="affiliation_snapshots")

    __table_args__ = (
        CheckConstraint("meet_code IN (1, 2, 3)", name="valid_meet_code"),
        CheckConstraint("stable_part BETWEEN 1 AND 99", name="valid_stable_part"),
        CheckConstraint("length(source_sha256) = 64", name="source_sha256_length"),
        Index("ix_trainer_affiliation_snapshots_observed_meet", "observed_on", "meet_code"),
    )


class TrainerHistoricalRegion(Base):
    """Official API region for a trainer whose Korean tenure has ended."""

    __tablename__ = "trainer_historical_regions"

    trainer_id: Mapped[int] = mapped_column(
        ForeignKey("trainers.id", ondelete="RESTRICT"), primary_key=True
    )
    region_code: Mapped[str] = mapped_column(String(16), primary_key=True)
    observed_on: Mapped[date] = mapped_column(Date, primary_key=True)
    source_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    retired_list_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    trainer: Mapped[Trainer] = relationship(back_populates="historical_regions")

    __table_args__ = (
        CheckConstraint("region_code IN ('SEOUL', 'JEJU', 'YEONGNAM')", name="valid_region_code"),
        CheckConstraint("length(source_sha256) = 64", name="source_sha256_length"),
        Index("ix_trainer_historical_regions_region_date", "region_code", "observed_on"),
    )


class TrainerPerson(Base):
    """A reviewed human identity, independent of KRA registration numbers."""

    __tablename__ = "trainer_people"

    person_key: Mapped[str] = mapped_column(Text, primary_key=True)
    canonical_name_en: Mapped[str] = mapped_column(Text, nullable=False)
    birth_date: Mapped[date | None] = mapped_column(Date)
    identity_basis: Mapped[str] = mapped_column(Text, nullable=False)
    decision_source: Mapped[str] = mapped_column(Text, nullable=False)
    decided_on: Mapped[date] = mapped_column(Date, nullable=False)

    links: Mapped[list[TrainerPersonLink]] = relationship(back_populates="person")

    __table_args__ = (
        CheckConstraint(
            "identity_basis IN ('birth_date_and_name', 'english_name_and_visit', 'mixed')",
            name="valid_identity_basis",
        ),
    )


class TrainerPersonLink(Base):
    """An official or text-import trainer reference belonging to a person."""

    __tablename__ = "trainer_person_links"

    trainer_ref: Mapped[str] = mapped_column(Text, primary_key=True)
    person_key: Mapped[str] = mapped_column(
        ForeignKey("trainer_people.person_key", ondelete="RESTRICT"), nullable=False
    )
    ref_kind: Mapped[str] = mapped_column(Text, nullable=False)
    name_at_source: Mapped[str] = mapped_column(Text, nullable=False)
    link_basis: Mapped[str] = mapped_column(Text, nullable=False)
    source_reference: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_note: Mapped[str | None] = mapped_column(Text)

    person: Mapped[TrainerPerson] = relationship(back_populates="links")

    __table_args__ = (
        CheckConstraint("ref_kind IN ('official_tr_no', 'text_ingest_id')", name="valid_ref_kind"),
        CheckConstraint(
            "link_basis IN ('birth_date_match', 'english_name_and_visit', "
            "'archived_race_candidate')",
            name="valid_link_basis",
        ),
        Index("ix_trainer_person_links_person_key", "person_key"),
    )


class TrainerStatusObservation(Base):
    """Dated official-registration status; not a claim about overseas retirement."""

    __tablename__ = "trainer_status_observations"

    official_tr_no: Mapped[str] = mapped_column(Text, primary_key=True)
    observed_on: Mapped[date] = mapped_column(Date, primary_key=True)
    canonical_name_ko: Mapped[str] = mapped_column(Text, nullable=False)
    region_code: Mapped[str] = mapped_column(Text, nullable=False)
    status_code: Mapped[str] = mapped_column(Text, nullable=False)
    status_label_ko: Mapped[str] = mapped_column(Text, nullable=False)
    source_end_date: Mapped[date | None] = mapped_column(Date)
    classification_basis: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    source_api_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    retired_list_sha256: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("region_code IN ('SEOUL', 'JEJU', 'YEONGNAM')", name="valid_region"),
        CheckConstraint(
            "status_code IN ('active', 'retired_confirmed', 'domestic_registration_ended')",
            name="valid_status",
        ),
        CheckConstraint("length(source_api_sha256) = 64", name="valid_api_hash"),
        CheckConstraint(
            "retired_list_sha256 IS NULL OR length(retired_list_sha256) = 64",
            name="valid_retired_hash",
        ),
        CheckConstraint(
            "(status_code = 'active' AND source_end_date IS NULL AND status_label_ko = '현역') "
            "OR (status_code = 'retired_confirmed' AND source_end_date IS NOT NULL "
            "AND status_label_ko = '은퇴 확정') "
            "OR (status_code = 'domestic_registration_ended' "
            "AND source_end_date IS NOT NULL "
            "AND status_label_ko = '국내 등록 종료(은퇴 미확인)')",
            name="status_end_date_label_consistent",
        ),
        Index("ix_trainer_status_observations_status_date", "status_code", "observed_on"),
    )


class TrainerIdentityResolution(Base):
    """Keep a Text-import name while resolving its current official registration."""

    __tablename__ = "trainer_identity_resolutions"

    temporary_trainer_ref: Mapped[str] = mapped_column(
        ForeignKey("trainers.kra_trainer_id", ondelete="RESTRICT"), primary_key=True
    )
    official_tr_no: Mapped[str] = mapped_column(Text, nullable=False)
    source_name_ko: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_name_ko: Mapped[str] = mapped_column(Text, nullable=False)
    resolution_status: Mapped[str] = mapped_column(Text, nullable=False)
    matched_race_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    source_reference: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_on: Mapped[date] = mapped_column(Date, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "resolution_status IN ('confirmed', 'official_id_candidate')",
            name="valid_resolution_status",
        ),
        CheckConstraint("matched_race_rows > 0", name="positive_matched_race_rows"),
        Index("ix_trainer_identity_resolutions_official_no", "official_tr_no"),
    )


class Owner(Base):
    __tablename__ = "owners"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kra_owner_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name_ko: Mapped[str] = mapped_column(String(100), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(150))

    entries: Mapped[list[RaceEntry]] = relationship(back_populates="owner")


class OwnerCatalogSnapshot(Base):
    __tablename__ = "owner_catalog_snapshots"

    ingestion_run_id: Mapped[int] = mapped_column(
        ForeignKey("ingestion_runs.id", ondelete="RESTRICT"), primary_key=True
    )
    meet_code: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    kra_owner_id: Mapped[str] = mapped_column(String(6), primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("owners.id", ondelete="SET NULL"))
    official_name_ko: Mapped[str] = mapped_column(String(100), nullable=False)
    registration_date: Mapped[date | None] = mapped_column(Date)
    total_registered_horses: Mapped[int] = mapped_column(Integer, nullable=False)
    current_owned_horses: Mapped[int | None] = mapped_column(Integer)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_document_id: Mapped[int] = mapped_column(
        ForeignKey("source_documents.id", ondelete="RESTRICT"), nullable=False
    )

    __table_args__ = (
        CheckConstraint("meet_code IN (1, 2, 3)", name="valid_meet_code"),
        CheckConstraint("length(kra_owner_id) = 6", name="official_owner_id_length"),
        CheckConstraint("total_registered_horses >= 0", name="registered_horses_nonnegative"),
        CheckConstraint(
            "current_owned_horses >= 0 AND current_owned_horses <= total_registered_horses",
            name="current_owned_horses_valid",
        ),
        Index("ix_owner_catalog_snapshots_owner_run", "owner_id", "ingestion_run_id"),
        Index("ix_owner_catalog_snapshots_source_document", "source_document_id"),
    )


class Race(Base):
    __tablename__ = "races"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    racecourse_id: Mapped[int] = mapped_column(
        ForeignKey("racecourses.id", ondelete="RESTRICT"), nullable=False
    )
    race_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    race_number: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_m: Mapped[int] = mapped_column(Integer, nullable=False)
    grade: Mapped[str | None] = mapped_column(String(50))
    race_name: Mapped[str | None] = mapped_column(String(200))
    race_day_count: Mapped[int | None] = mapped_column(Integer)
    field_size: Mapped[int | None] = mapped_column(Integer)
    burden_type: Mapped[str | None] = mapped_column(String(50))
    age_condition: Mapped[str | None] = mapped_column(String(100))
    sex_condition: Mapped[str | None] = mapped_column(String(100))
    rating_condition: Mapped[str | None] = mapped_column(String(100))
    newcomer_condition: Mapped[str | None] = mapped_column(String(100))
    scheduled_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    actual_start_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    start_time_change_reason: Mapped[str | None] = mapped_column(String(300))
    weather: Mapped[str | None] = mapped_column(String(30))
    track_condition: Mapped[str | None] = mapped_column(String(30))
    track_moisture_percent: Mapped[float | None] = mapped_column(Float)
    weather_planned: Mapped[str | None] = mapped_column(String(30))
    track_condition_planned: Mapped[str | None] = mapped_column(String(30))
    track_moisture_percent_planned: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="scheduled")

    racecourse: Mapped[Racecourse] = relationship(back_populates="races")
    entries: Mapped[list[RaceEntry]] = relationship(
        back_populates="race", cascade="all, delete-orphan"
    )
    odds_snapshots: Mapped[list[OddsSnapshot]] = relationship(
        back_populates="race", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("racecourse_id", "race_date_local", "race_number", name="race_identity"),
        CheckConstraint("distance_m > 0", name="positive_distance"),
        CheckConstraint("race_number > 0", name="positive_race_number"),
        Index("ix_races_date_course", "race_date_local", "racecourse_id"),
        Index(
            "ix_races_status_date_distance_grade",
            "status",
            "race_date_local",
            "distance_m",
            "grade",
        ),
    )


class RaceEntry(Base):
    __tablename__ = "race_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id", ondelete="CASCADE"), nullable=False)
    horse_id: Mapped[int] = mapped_column(
        ForeignKey("horses.id", ondelete="RESTRICT"), nullable=False
    )
    jockey_id: Mapped[int | None] = mapped_column(ForeignKey("jockeys.id"))
    trainer_id: Mapped[int | None] = mapped_column(ForeignKey("trainers.id"))
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("owners.id"))
    horse_number: Mapped[int] = mapped_column(Integer, nullable=False)
    gate_number: Mapped[int | None] = mapped_column(Integer)
    carried_weight_kg: Mapped[float | None] = mapped_column(Float)
    body_weight_kg: Mapped[int | None] = mapped_column(Integer)
    body_weight_change_kg: Mapped[int | None] = mapped_column(Integer)
    rating: Mapped[float | None] = mapped_column(Float)
    equipment: Mapped[str | None] = mapped_column(Text)
    equipment_card_raw: Mapped[str | None] = mapped_column(Text)
    equipment_card_observed_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    running_style: Mapped[str | None] = mapped_column(String(30))
    scratched: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    race: Mapped[Race] = relationship(back_populates="entries")
    horse: Mapped[Horse] = relationship(back_populates="entries")
    jockey: Mapped[Jockey | None] = relationship(back_populates="entries")
    trainer: Mapped[Trainer | None] = relationship(back_populates="entries")
    owner: Mapped[Owner | None] = relationship(back_populates="entries")
    result: Mapped[RaceResult | None] = relationship(
        back_populates="race_entry", cascade="all, delete-orphan", uselist=False
    )
    equipment_changes: Mapped[list[EntryEquipmentChange]] = relationship(
        back_populates="race_entry", cascade="all, delete-orphan"
    )
    section_results: Mapped[list[RaceSectionResult]] = relationship(
        back_populates="race_entry", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("race_id", "horse_number", name="race_horse_number"),
        UniqueConstraint("race_id", "horse_id", name="race_horse"),
        CheckConstraint("horse_number > 0", name="positive_horse_number"),
        Index("ix_race_entries_horse_race", "horse_id", "race_id"),
        Index("ix_race_entries_jockey_race", "jockey_id", "race_id"),
        Index("ix_race_entries_trainer_id", "trainer_id"),
        Index("ix_race_entries_owner_id", "owner_id"),
    )


class RaceResult(Base):
    __tablename__ = "race_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    race_entry_id: Mapped[int] = mapped_column(
        ForeignKey("race_entries.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    finish_position: Mapped[int | None] = mapped_column(Integer)
    finish_time_ms: Mapped[int | None] = mapped_column(Integer)
    margin_text: Mapped[str | None] = mapped_column(String(50))
    prize_money_krw: Mapped[int | None] = mapped_column(BigInteger)
    bonus_prize_money_krw: Mapped[int | None] = mapped_column(BigInteger)
    rank_remark: Mapped[str | None] = mapped_column(String(200))
    disqualified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    race_entry: Mapped[RaceEntry] = relationship(back_populates="result")

    __table_args__ = (
        CheckConstraint(
            "finish_position IS NULL OR finish_position > 0", name="positive_finish_position"
        ),
        CheckConstraint("finish_time_ms IS NULL OR finish_time_ms > 0", name="positive_time"),
    )


class RaceSectionResult(Base):
    __tablename__ = "race_section_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    race_entry_id: Mapped[int] = mapped_column(
        ForeignKey("race_entries.id", ondelete="CASCADE"), nullable=False
    )
    section_code: Mapped[str] = mapped_column(String(20), nullable=False)
    distance_from_start_m: Mapped[int | None] = mapped_column(Integer)
    elapsed_time_ms: Mapped[int | None] = mapped_column(Integer)
    # cumulative = START to checkpoint; closing = checkpoint to FINISH.
    # NULL is retained for legacy records until their source is replayed.
    time_basis: Mapped[str | None] = mapped_column(String(20))
    source_kind: Mapped[str | None] = mapped_column(String(30))
    position: Mapped[int | None] = mapped_column(Integer)
    gap_to_leader_lengths: Mapped[float | None] = mapped_column(Float)
    group_notation_raw: Mapped[str | None] = mapped_column(Text)

    race_entry: Mapped[RaceEntry] = relationship(back_populates="section_results")

    __table_args__ = (
        UniqueConstraint("race_entry_id", "section_code", name="entry_section"),
        CheckConstraint(
            "distance_from_start_m IS NULL OR distance_from_start_m >= 0",
            name="nonnegative_distance",
        ),
        CheckConstraint("position IS NULL OR position > 0", name="positive_position"),
        Index("ix_race_section_results_code", "section_code"),
    )


class HorseRatingSnapshot(Base):
    __tablename__ = "horse_rating_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int] = mapped_column(
        ForeignKey("horses.id", ondelete="CASCADE"), nullable=False
    )
    meet_code: Mapped[int | None] = mapped_column(Integer)
    rating_1: Mapped[float | None] = mapped_column(Float)
    rating_2: Mapped[float | None] = mapped_column(Float)
    rating_3: Mapped[float | None] = mapped_column(Float)
    rating_4: Mapped[float | None] = mapped_column(Float)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse] = relationship(back_populates="rating_snapshots")

    __table_args__ = (
        UniqueConstraint(
            "horse_id", "observed_at_ms", name="uq_horse_rating_snapshots_horse_observed"
        ),
        Index("ix_horse_rating_snapshots_horse_observed", "horse_id", "observed_at_ms"),
    )


class HorseProfileSnapshot(Base):
    __tablename__ = "horse_profile_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int] = mapped_column(
        ForeignKey("horses.id", ondelete="CASCADE"), nullable=False
    )
    meet_code: Mapped[int | None] = mapped_column(Integer)
    grade: Mapped[str | None] = mapped_column(String(30))
    rating: Mapped[float | None] = mapped_column(Float)
    race_count_total: Mapped[int | None] = mapped_column(Integer)
    race_count_year: Mapped[int | None] = mapped_column(Integer)
    win_count_total: Mapped[int | None] = mapped_column(Integer)
    win_count_year: Mapped[int | None] = mapped_column(Integer)
    second_count_total: Mapped[int | None] = mapped_column(Integer)
    second_count_year: Mapped[int | None] = mapped_column(Integer)
    third_count_total: Mapped[int | None] = mapped_column(Integer)
    third_count_year: Mapped[int | None] = mapped_column(Integer)
    prize_money_total_krw: Mapped[int | None] = mapped_column(BigInteger)
    last_sale_amount_raw: Mapped[str | None] = mapped_column(String(100))
    trainer_kra_id: Mapped[str | None] = mapped_column(String(30))
    trainer_name: Mapped[str | None] = mapped_column(String(100))
    owner_kra_id: Mapped[str | None] = mapped_column(String(30))
    owner_name: Mapped[str | None] = mapped_column(String(100))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse] = relationship(back_populates="profile_snapshots")

    __table_args__ = (
        UniqueConstraint(
            "horse_id",
            "observed_at_ms",
            name="uq_horse_profile_snapshots_horse_observed",
        ),
        Index("ix_horse_profile_snapshots_horse_observed", "horse_id", "observed_at_ms"),
    )


class HorseWeightHistory(Base):
    __tablename__ = "horse_weight_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int] = mapped_column(
        ForeignKey("horses.id", ondelete="CASCADE"), nullable=False
    )
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    race_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    race_number: Mapped[int | None] = mapped_column(Integer)
    horse_number: Mapped[int | None] = mapped_column(Integer)
    body_weight_kg: Mapped[int | None] = mapped_column(Integer)
    body_weight_change_kg: Mapped[int | None] = mapped_column(Integer)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse] = relationship(back_populates="weight_history")

    __table_args__ = (
        UniqueConstraint(
            "horse_id",
            "meet_code",
            "race_date_local",
            "race_number",
            "horse_number",
            name="uq_horse_weight_history_natural",
        ),
        Index("ix_horse_weight_history_horse_date", "horse_id", "race_date_local"),
    )


class HorseTraining(Base):
    __tablename__ = "horse_training"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int] = mapped_column(
        ForeignKey("horses.id", ondelete="CASCADE"), nullable=False
    )
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    training_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    stable_part: Mapped[int | None] = mapped_column(Integer)
    stable_number: Mapped[int | None] = mapped_column(Integer)
    trainer_name: Mapped[str | None] = mapped_column(String(100))
    rider_type: Mapped[str | None] = mapped_column(String(30))
    rider_id: Mapped[str | None] = mapped_column(String(30))
    started_at_raw: Mapped[str | None] = mapped_column(String(20))
    ended_at_raw: Mapped[str | None] = mapped_column(String(20))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    canter_count: Mapped[int | None] = mapped_column(Integer)
    gallop_count: Mapped[int | None] = mapped_column(Integer)
    entry_plan: Mapped[str | None] = mapped_column(String(50))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse] = relationship(back_populates="training_records")

    __table_args__ = (
        UniqueConstraint(
            "horse_id",
            "meet_code",
            "training_date_local",
            "started_at_raw",
            "ended_at_raw",
            name="uq_horse_training_natural",
        ),
        Index("ix_horse_training_horse_date", "horse_id", "training_date_local"),
    )


class HorseTrainingRiderObservation(Base):
    """Latest same-event website evidence, separate from original API fields."""

    __tablename__ = "horse_training_rider_observations"

    horse_training_id: Mapped[int] = mapped_column(
        ForeignKey("horse_training.id", ondelete="CASCADE"), primary_key=True
    )
    source_document_id: Mapped[int] = mapped_column(
        ForeignKey("source_documents.id", ondelete="RESTRICT"), nullable=False
    )
    source_row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    rider_label_raw: Mapped[str] = mapped_column(String(100), nullable=False)
    rider_role: Mapped[str] = mapped_column(String(30), nullable=False)
    jockey_name: Mapped[str | None] = mapped_column(String(100))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        CheckConstraint("length(source_fingerprint) = 64", name="training_rider_fingerprint"),
        CheckConstraint("source_row_no > 0", name="training_rider_source_row"),
        CheckConstraint(
            "rider_role IN ('기수', '조교사', '조교보', '조교승인', '교육생', "
            "'기수후보생', '주로조교', '기수트랙라이더', '미확인')",
            name="training_rider_role",
        ),
        CheckConstraint("rider_role = '기수' OR jockey_name IS NULL", name="training_jockey_only_name"),
        Index("ix_training_rider_source_document", "source_document_id"),
    )


class HorseMedical(Base):
    __tablename__ = "horse_medical"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int] = mapped_column(
        ForeignKey("horses.id", ondelete="CASCADE"), nullable=False
    )
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    clinic_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    stable_part: Mapped[int | None] = mapped_column(Integer)
    hospital_name: Mapped[str | None] = mapped_column(String(100))
    diagnosis_1: Mapped[str | None] = mapped_column(String(200))
    diagnosis_2: Mapped[str | None] = mapped_column(String(200))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse] = relationship(back_populates="medical_records")

    __table_args__ = (
        UniqueConstraint(
            "horse_id",
            "meet_code",
            "clinic_date_local",
            "hospital_name",
            "diagnosis_1",
            "diagnosis_2",
            name="uq_horse_medical_natural",
        ),
        Index("ix_horse_medical_horse_date", "horse_id", "clinic_date_local"),
    )


class MedicalDiagnosisTerm(Base):
    """Unique source diagnosis text, without clinical synonym merging."""

    __tablename__ = "medical_diagnosis_terms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    raw_text: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)


class HorseMedicalDiagnosis(Base):
    """Preserve which original diagnosis slot referenced a catalog term."""

    __tablename__ = "horse_medical_diagnoses"

    horse_medical_id: Mapped[int] = mapped_column(
        ForeignKey("horse_medical.id", ondelete="CASCADE"), primary_key=True
    )
    source_slot: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    term_id: Mapped[int] = mapped_column(
        ForeignKey("medical_diagnosis_terms.id", ondelete="RESTRICT"), nullable=False
    )

    __table_args__ = (
        CheckConstraint("source_slot IN (1, 2)", name="valid_source_slot"),
        Index("ix_horse_medical_diagnoses_term_id", "term_id"),
    )


class JockeyChange(Base):
    __tablename__ = "jockey_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int | None] = mapped_column(
        ForeignKey("horses.id", ondelete="SET NULL")
    )
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    race_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    race_number: Mapped[int] = mapped_column(Integer, nullable=False)
    horse_number: Mapped[int] = mapped_column(Integer, nullable=False)
    jockey_before_id: Mapped[str | None] = mapped_column(Text)
    jockey_before_name: Mapped[str | None] = mapped_column(String(100))
    jockey_after_id: Mapped[str | None] = mapped_column(Text)
    jockey_after_name: Mapped[str | None] = mapped_column(String(100))
    carried_weight_before_kg: Mapped[float | None] = mapped_column(Float)
    carried_weight_after_kg: Mapped[float | None] = mapped_column(Float)
    reason: Mapped[str | None] = mapped_column(String(200))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse | None] = relationship(back_populates="jockey_changes")

    __table_args__ = (
        UniqueConstraint(
            "meet_code",
            "race_date_local",
            "race_number",
            "horse_number",
            "jockey_before_id",
            "jockey_after_id",
            name="uq_jockey_changes_natural",
        ),
        Index("ix_jockey_changes_date_meet", "race_date_local", "meet_code"),
        Index("ix_jockey_changes_horse_id", "horse_id"),
    )


class RaceScratch(Base):
    __tablename__ = "race_scratches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int | None] = mapped_column(
        ForeignKey("horses.id", ondelete="SET NULL")
    )
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    race_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    race_number: Mapped[int] = mapped_column(Integer, nullable=False)
    horse_number: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(String(200))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse | None] = relationship(back_populates="race_scratches")

    __table_args__ = (
        UniqueConstraint(
            "meet_code",
            "race_date_local",
            "race_number",
            "horse_id",
            name="uq_race_scratches_natural",
        ),
        Index("ix_race_scratches_date_meet", "race_date_local", "meet_code"),
        Index("ix_race_scratches_horse_id", "horse_id"),
    )


class EntryEquipment(Base):
    __tablename__ = "entry_equipment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int | None] = mapped_column(
        ForeignKey("horses.id", ondelete="SET NULL")
    )
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    race_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    race_number: Mapped[int] = mapped_column(Integer, nullable=False)
    horse_number: Mapped[int | None] = mapped_column(Integer)
    equipment_raw: Mapped[str | None] = mapped_column(String(200))
    bleeding_count: Mapped[int | None] = mapped_column(Integer)
    bleeding_date_raw: Mapped[str | None] = mapped_column(String(40))
    illness_note: Mapped[str | None] = mapped_column(String(200))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse | None] = relationship(back_populates="equipment_records")

    __table_args__ = (
        UniqueConstraint(
            "meet_code",
            "race_date_local",
            "race_number",
            "horse_number",
            name="uq_entry_equipment_natural",
        ),
        Index("ix_entry_equipment_horse_date", "horse_id", "race_date_local"),
    )


class EntryEquipmentChange(Base):
    """API78's official + (new) and - (removed) marks for one race entry."""

    __tablename__ = "entry_equipment_changes"

    race_entry_id: Mapped[int] = mapped_column(
        ForeignKey("race_entries.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    equipment_name_raw: Mapped[str] = mapped_column(Text, nullable=False)
    change_type: Mapped[str] = mapped_column(String(10), nullable=False)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    race_entry: Mapped[RaceEntry] = relationship(back_populates="equipment_changes")

    __table_args__ = (
        CheckConstraint("position > 0", name="positive_position"),
        CheckConstraint(
            "change_type IN ('added', 'removed')", name="valid_change_type"
        ),
    )


class HorseGradeChange(Base):
    __tablename__ = "horse_grade_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int] = mapped_column(
        ForeignKey("horses.id", ondelete="CASCADE"), nullable=False
    )
    meet_code: Mapped[int | None] = mapped_column(Integer)
    blood_type: Mapped[str | None] = mapped_column(String(50))
    grade_before: Mapped[str | None] = mapped_column(String(30))
    grade_after: Mapped[str | None] = mapped_column(String(30))
    start_date_local: Mapped[date | None] = mapped_column(Date)
    end_date_local: Mapped[date | None] = mapped_column(Date)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse] = relationship(back_populates="grade_changes")

    __table_args__ = (
        UniqueConstraint(
            "horse_id",
            "start_date_local",
            "grade_before",
            "grade_after",
            name="uq_horse_grade_changes_natural",
        ),
        Index("ix_horse_grade_changes_horse_start", "horse_id", "start_date_local"),
    )


class HorseStartTraining(Base):
    __tablename__ = "horse_start_training"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int] = mapped_column(
        ForeignKey("horses.id", ondelete="CASCADE"), nullable=False
    )
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    training_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    stable_part: Mapped[int | None] = mapped_column(Integer)
    stable_number: Mapped[str | None] = mapped_column(Text)
    rider_name: Mapped[str | None] = mapped_column(String(100))
    remark: Mapped[str | None] = mapped_column(String(200))
    # Storage ordinal only: neither a verified event ID nor chronological order.
    occurrence_no: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    source_kind: Mapped[str] = mapped_column(
        String(30), nullable=False, default="legacy_api22", server_default="legacy_api22"
    )
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("source_documents.id", ondelete="RESTRICT")
    )
    source_row_no: Mapped[int | None] = mapped_column(Integer)
    location_raw: Mapped[str | None] = mapped_column(Text)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse] = relationship(back_populates="start_training_records")

    __table_args__ = (
        UniqueConstraint(
            "horse_id",
            "meet_code",
            "training_date_local",
            "occurrence_no",
            name="uq_horse_start_training_occurrence",
        ),
        CheckConstraint("occurrence_no > 0", name="start_training_positive_occurrence"),
        Index("ix_horse_start_training_source", "source_document_id"),
        Index("ix_horse_start_training_horse_date", "horse_id", "training_date_local"),
    )


class HorseSwimTraining(Base):
    __tablename__ = "horse_swim_training"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("source_documents.id", ondelete="SET NULL")
    )
    horse_id: Mapped[int | None] = mapped_column(
        ForeignKey("horses.id", ondelete="SET NULL")
    )
    kra_horse_id_raw: Mapped[str] = mapped_column(String(30), nullable=False)
    horse_name_raw: Mapped[str] = mapped_column(String(100), nullable=False)
    meet_code: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    training_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    swim_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    quality_status: Mapped[str] = mapped_column(String(20), nullable=False)
    stable_part: Mapped[int | None] = mapped_column(SmallInteger)
    stable_note: Mapped[str | None] = mapped_column(Text)
    trainer_part: Mapped[int | None] = mapped_column(SmallInteger)
    trainer_name: Mapped[str | None] = mapped_column(String(100))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse | None] = relationship(back_populates="swim_training_records")

    __table_args__ = (
        CheckConstraint("meet_code IN (1, 2, 3, 4)", name="valid_meet_code"),
        CheckConstraint("swim_count >= 0", name="nonnegative_swim_count"),
        CheckConstraint(
            "quality_status IN ('valid', 'zero_record')",
            name="valid_quality_status",
        ),
        UniqueConstraint(
            "kra_horse_id_raw",
            "meet_code",
            "training_date_local",
            name="uq_horse_swim_training_natural",
        ),
        Index(
            "ix_horse_swim_training_horse_date",
            "horse_id",
            "training_date_local",
        ),
        Index(
            "ix_horse_swim_training_raw_horse_date",
            "kra_horse_id_raw",
            "training_date_local",
        ),
        Index("ix_horse_swim_training_source_document", "source_document_id"),
    )


class HorseHillTraining(Base):
    __tablename__ = "horse_hill_training"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("source_documents.id", ondelete="SET NULL")
    )
    horse_id: Mapped[int | None] = mapped_column(
        ForeignKey("horses.id", ondelete="SET NULL")
    )
    kra_horse_id_raw: Mapped[str] = mapped_column(String(30), nullable=False)
    horse_name_raw: Mapped[str] = mapped_column(String(100), nullable=False)
    farm_name: Mapped[str] = mapped_column(String(50), nullable=False)
    tag_id: Mapped[str | None] = mapped_column(String(30))
    chip_id: Mapped[str | None] = mapped_column(String(30))
    sex_raw: Mapped[str | None] = mapped_column(String(20))
    birth_date: Mapped[date | None] = mapped_column(Date)
    sire_name_raw: Mapped[str | None] = mapped_column(String(100))
    dam_name_raw: Mapped[str | None] = mapped_column(String(100))
    training_operator_name: Mapped[str | None] = mapped_column(String(100))
    owner_name_raw: Mapped[str | None] = mapped_column(String(100))
    farm_entry_date: Mapped[date | None] = mapped_column(Date)
    farm_entry_reason: Mapped[str | None] = mapped_column(String(100))
    training_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    training_time_local: Mapped[time | None] = mapped_column(Time)
    f1_seconds: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    f2_seconds: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    f3_seconds: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    total_seconds: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    quality_status: Mapped[str] = mapped_column(String(20), nullable=False)
    source_row_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    horse: Mapped[Horse | None] = relationship(back_populates="hill_training_records")

    __table_args__ = (
        CheckConstraint(
            "quality_status IN ('valid', 'zero_record', 'incomplete', 'invalid_record')",
            name="valid_quality_status",
        ),
        Index(
            "ix_horse_hill_training_horse_date",
            "horse_id",
            "training_date_local",
        ),
        Index(
            "ix_horse_hill_training_raw_horse_date",
            "kra_horse_id_raw",
            "training_date_local",
        ),
        Index("ix_horse_hill_training_source_document", "source_document_id"),
    )


class RaceStewardReport(Base):
    __tablename__ = "race_steward_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    race_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    race_number: Mapped[int] = mapped_column(Integer, nullable=False)
    weather: Mapped[str | None] = mapped_column(String(100))
    members: Mapped[str | None] = mapped_column(Text)
    judgement: Mapped[str | None] = mapped_column(Text)
    additional_judgement: Mapped[str | None] = mapped_column(Text)
    jockey_change_note: Mapped[str | None] = mapped_column(Text)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "meet_code",
            "race_date_local",
            "race_number",
            name="uq_race_steward_reports_natural",
        ),
        Index("ix_race_steward_reports_date_meet", "race_date_local", "meet_code"),
    )


class HorseStewardPhrase(Base):
    """Literal KRA horse-specific wording and its independently observed lineage."""

    __tablename__ = "horse_steward_phrases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    horse_id: Mapped[int] = mapped_column(ForeignKey("horses.id", ondelete="RESTRICT"), nullable=False)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id", ondelete="RESTRICT"), nullable=False)
    race_entry_id: Mapped[int | None] = mapped_column(ForeignKey("race_entries.id", ondelete="RESTRICT"))
    race_steward_report_id: Mapped[int | None] = mapped_column(
        ForeignKey("race_steward_reports.id", ondelete="RESTRICT")
    )
    historical_program: Mapped[int] = mapped_column(Integer, nullable=False)
    phrase_text: Mapped[str] = mapped_column(Text, nullable=False)
    phrase_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    text_basis: Mapped[str] = mapped_column(String(30), nullable=False, default="official_website")
    website_text_verified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    entry_link_status: Mapped[str] = mapped_column(String(30), nullable=False)
    provenance_json: Mapped[str] = mapped_column(Text, nullable=False)
    source_dataset_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_dataset_path: Mapped[str] = mapped_column(Text, nullable=False)
    first_observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_published_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    historical_publication_time_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ingested_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint("horse_id", "race_id", "phrase_sha256", name="uq_horse_steward_phrases_content"),
        CheckConstraint("historical_program > 0", name="positive_steward_program"),
        CheckConstraint("length(trim(phrase_text)) > 0", name="nonempty_steward_phrase"),
        CheckConstraint("text_basis = 'official_website'", name="official_steward_wording"),
        CheckConstraint("website_text_verified", name="verified_steward_wording"),
        CheckConstraint(
            "(entry_link_status = 'matched' AND race_entry_id IS NOT NULL) OR "
            "(entry_link_status = 'entry_missing' AND race_entry_id IS NULL)",
            name="steward_entry_link_status",
        ),
        CheckConstraint(
            "first_observed_at_ms > 0 AND last_observed_at_ms >= first_observed_at_ms "
            "AND ingested_at_ms >= last_observed_at_ms", name="steward_observation_times",
        ),
        CheckConstraint(
            "(NOT historical_publication_time_verified AND source_published_at_ms IS NULL) OR "
            "(historical_publication_time_verified AND source_published_at_ms IS NOT NULL AND source_published_at_ms > 0 "
            "AND source_published_at_ms <= first_observed_at_ms)", name="steward_publication_evidence",
        ),
        Index("ix_horse_steward_phrases_race", "race_id"),
        Index("ix_horse_steward_phrases_entry", "race_entry_id"),
        Index("ix_horse_steward_phrases_report", "race_steward_report_id"),
        Index("ix_horse_steward_phrases_observed", "first_observed_at_ms"),
    )


class RacePassingSummary(Base):
    __tablename__ = "race_passing_summaries"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    race_id: Mapped[int] = mapped_column(
        ForeignKey("races.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("source_documents.id", ondelete="SET NULL")
    )
    corner_1_raw: Mapped[str | None] = mapped_column(Text)
    corner_2_raw: Mapped[str | None] = mapped_column(Text)
    corner_3_raw: Mapped[str | None] = mapped_column(Text)
    corner_4_raw: Mapped[str | None] = mapped_column(Text)
    corner_5_raw: Mapped[str | None] = mapped_column(Text)
    corner_6_raw: Mapped[str | None] = mapped_column(Text)
    corner_7_raw: Mapped[str | None] = mapped_column(Text)
    corner_8_raw: Mapped[str | None] = mapped_column(Text)
    corner_9_raw: Mapped[str | None] = mapped_column(Text)
    pass_time_3f_raw: Mapped[str | None] = mapped_column(String(20))
    pass_time_4f_raw: Mapped[str | None] = mapped_column(String(20))
    pass_time_3f_ms: Mapped[int | None] = mapped_column(Integer)
    pass_time_4f_ms: Mapped[int | None] = mapped_column(Integer)
    tempo_raw: Mapped[str | None] = mapped_column(String(10))
    tempo_level: Mapped[int | None] = mapped_column(SmallInteger)
    quality_status: Mapped[str] = mapped_column(String(20), nullable=False)
    source_row_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        CheckConstraint(
            "tempo_level IS NULL OR tempo_level BETWEEN 1 AND 5",
            name="valid_tempo_level",
        ),
        CheckConstraint(
            "quality_status IN ('valid', 'incomplete')",
            name="valid_quality_status",
        ),
        CheckConstraint(
            "pass_time_3f_ms IS NULL OR pass_time_3f_ms > 0",
            name="positive_pass_time_3f",
        ),
        CheckConstraint(
            "pass_time_4f_ms IS NULL OR pass_time_4f_ms > 0",
            name="positive_pass_time_4f",
        ),
        Index("ix_race_passing_summaries_source_document", "source_document_id"),
        Index("ix_race_passing_summaries_tempo", "tempo_level"),
    )


class RacePointSourceBatch(Base):
    """Immutable score-sheet file that supplied canonical section/passing rows."""

    __tablename__ = "race_point_source_batches"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    source_file: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    source_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    meet_code: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    race_year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    section_row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    passing_group_row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    loaded_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    __table_args__ = (
        Index("ix_race_point_source_batches_meet_year", "meet_code", "race_year"),
        CheckConstraint("length(source_sha256) = 64", name="source_sha256_length"),
        CheckConstraint("meet_code BETWEEN 1 AND 4", name="meet_code_range"),
        CheckConstraint("race_year BETWEEN 2000 AND 2100", name="race_year_range"),
        CheckConstraint("section_row_count >= 0", name="section_rows_nonnegative"),
        CheckConstraint("passing_group_row_count >= 0", name="passing_rows_nonnegative"),
    )


class RaceSectionTime(Base):
    """One authoritative time kind per runner and official passage point."""

    __tablename__ = "race_section_times"

    race_entry_id: Mapped[int] = mapped_column(
        ForeignKey("race_entries.id", ondelete="CASCADE"), primary_key=True
    )
    point_code: Mapped[str] = mapped_column(Text, primary_key=True)
    time_kind: Mapped[str] = mapped_column(Text, primary_key=True)
    elapsed_time_ms: Mapped[int | None] = mapped_column(Integer)
    position_raw: Mapped[int | None] = mapped_column(Integer)
    source_name: Mapped[str] = mapped_column(Text, nullable=False)
    source_field: Mapped[str | None] = mapped_column(Text)
    source_batch_id: Mapped[int] = mapped_column(
        ForeignKey("race_point_source_batches.id"), nullable=False
    )

    __table_args__ = (
        CheckConstraint("time_kind IN ('cumulative','closing','segment')", name="valid_time_kind"),
        CheckConstraint(
            "elapsed_time_ms IS NULL OR elapsed_time_ms > 0", name="positive_elapsed_time"
        ),
        Index("race_section_times_point_kind_idx", "point_code", "time_kind", "race_entry_id"),
        Index("race_section_times_batch_idx", "source_batch_id"),
    )


class RacePassingGroup(Base):
    """Official whole-field passing notation at one passage point."""

    __tablename__ = "race_passing_groups"

    race_id: Mapped[int] = mapped_column(
        ForeignKey("races.id", ondelete="CASCADE"), primary_key=True
    )
    point_code: Mapped[str] = mapped_column(Text, primary_key=True)
    notation_raw: Mapped[str] = mapped_column(Text, nullable=False)
    source_batch_id: Mapped[int] = mapped_column(
        ForeignKey("race_point_source_batches.id"), nullable=False
    )

    __table_args__ = (Index("race_passing_groups_batch_idx", "source_batch_id"),)


class RunningTrial(Base):
    __tablename__ = "running_trials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("source_documents.id", ondelete="SET NULL")
    )
    meet_code: Mapped[int] = mapped_column(Integer, nullable=False)
    trial_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    trial_round: Mapped[int | None] = mapped_column(Integer)
    trial_race_number: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_m: Mapped[int] = mapped_column(Integer, nullable=False)
    weather: Mapped[str | None] = mapped_column(String(30))
    track_condition: Mapped[str | None] = mapped_column(Text)
    track_moisture_percent: Mapped[float | None] = mapped_column(Float)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    results: Mapped[list[RunningTrialResult]] = relationship(
        back_populates="trial", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint(
            "meet_code",
            "trial_date_local",
            "trial_race_number",
            name="uq_running_trials_natural",
        ),
        CheckConstraint("trial_race_number > 0", name="ck_running_trials_positive_race"),
        CheckConstraint("distance_m > 0", name="ck_running_trials_positive_distance"),
        Index("ix_running_trials_date_meet", "trial_date_local", "meet_code"),
        Index("ix_running_trials_source_document_id", "source_document_id"),
    )


class RunningTrialResult(Base):
    __tablename__ = "running_trial_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    running_trial_id: Mapped[int] = mapped_column(
        ForeignKey("running_trials.id", ondelete="CASCADE"), nullable=False
    )
    horse_id: Mapped[int | None] = mapped_column(
        ForeignKey("horses.id", ondelete="SET NULL")
    )
    jockey_id: Mapped[int | None] = mapped_column(
        ForeignKey("jockeys.id", ondelete="SET NULL")
    )
    trainer_id: Mapped[int | None] = mapped_column(
        ForeignKey("trainers.id", ondelete="SET NULL")
    )
    horse_number: Mapped[int] = mapped_column(Integer, nullable=False)
    horse_name_raw: Mapped[str] = mapped_column(String(100), nullable=False)
    finish_position: Mapped[int | None] = mapped_column(Integer)
    finish_rank_raw: Mapped[str | None] = mapped_column(String(10))
    origin_country: Mapped[str | None] = mapped_column(String(30))
    sex: Mapped[str | None] = mapped_column(String(20))
    age: Mapped[int | None] = mapped_column(Integer)
    carried_weight_base_kg: Mapped[float | None] = mapped_column(Float)
    carried_weight_extra_kg: Mapped[float | None] = mapped_column(Float)
    carried_weight_raw: Mapped[str | None] = mapped_column(String(30))
    jockey_name_raw: Mapped[str | None] = mapped_column(String(100))
    trainer_name_raw: Mapped[str | None] = mapped_column(String(100))
    body_weight_kg: Mapped[int | None] = mapped_column(Integer)
    finish_time_ms: Mapped[int | None] = mapped_column(Integer)
    margin_text: Mapped[str | None] = mapped_column(String(50))
    judgement: Mapped[str | None] = mapped_column(String(20))
    failure_reason: Mapped[str | None] = mapped_column(String(100))
    inspection_reason: Mapped[str | None] = mapped_column(String(150))
    g3f_ms: Mapped[int | None] = mapped_column(Integer)
    s1f_ms: Mapped[int | None] = mapped_column(Integer)
    corner_3_ms: Mapped[int | None] = mapped_column(Integer)
    corner_4_ms: Mapped[int | None] = mapped_column(Integer)
    g1f_ms: Mapped[int | None] = mapped_column(Integer)
    section_400_ms: Mapped[int | None] = mapped_column(Integer)
    final_400_ms: Mapped[int | None] = mapped_column(Integer)
    passing_order_raw: Mapped[str | None] = mapped_column(String(100))
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    trial: Mapped[RunningTrial] = relationship(back_populates="results")
    horse: Mapped[Horse | None] = relationship(back_populates="running_trial_results")
    jockey: Mapped[Jockey | None] = relationship(back_populates="running_trial_results")
    trainer: Mapped[Trainer | None] = relationship(back_populates="running_trial_results")

    __table_args__ = (
        UniqueConstraint(
            "running_trial_id",
            "horse_number",
            name="uq_running_trial_results_natural",
        ),
        CheckConstraint(
            "horse_number > 0", name="ck_running_trial_results_positive_horse_number"
        ),
        CheckConstraint(
            "finish_position IS NULL OR finish_position > 0",
            name="ck_running_trial_results_positive_finish_position",
        ),
        Index(
            "ix_running_trial_results_horse_trial",
            "horse_id",
            "running_trial_id",
        ),
        Index("ix_running_trial_results_jockey_id", "jockey_id"),
        Index("ix_running_trial_results_trainer_id", "trainer_id"),
    )


class OddsSnapshot(Base):
    __tablename__ = "odds_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    race_id: Mapped[int] = mapped_column(ForeignKey("races.id", ondelete="CASCADE"), nullable=False)
    bet_type: Mapped[str] = mapped_column(String(30), nullable=False)
    selection_key: Mapped[str] = mapped_column(String(50), nullable=False)
    odds: Mapped[float] = mapped_column(Float, nullable=False)
    observed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)

    race: Mapped[Race] = relationship(back_populates="odds_snapshots")

    __table_args__ = (
        UniqueConstraint(
            "race_id",
            "bet_type",
            "selection_key",
            "observed_at_ms",
            name="odds_observation",
        ),
        CheckConstraint("odds > 0", name="positive_odds"),
        Index("ix_odds_snapshots_race_time", "race_id", "observed_at_ms"),
    )


class PredictionRun(Base):
    """One immutable publication of pre-race probabilities."""

    __tablename__ = "prediction_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    experiment_run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    model_type: Mapped[str] = mapped_column(String(100), nullable=False)
    dataset_version: Mapped[str] = mapped_column(String(100), nullable=False)
    as_of_policy: Mapped[str] = mapped_column(String(50), nullable=False)
    race_date_local: Mapped[date] = mapped_column(Date, nullable=False)
    feature_cutoff_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    published_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    publication_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    model_artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    feature_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    predictions_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    publication_content_sha256: Mapped[str | None] = mapped_column(
        String(64), unique=True
    )
    domain: Mapped[str | None] = mapped_column(String(20))
    prediction_stage: Mapped[str | None] = mapped_column(String(30))
    parent_prediction_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("prediction_runs.id", ondelete="RESTRICT")
    )
    registry_sha256: Mapped[str | None] = mapped_column(String(64))
    input_card_sha256: Mapped[str | None] = mapped_column(String(64))
    source_card_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    history_cutoff_date: Mapped[date | None] = mapped_column(Date)
    data_availability_status: Mapped[str | None] = mapped_column(String(30))
    probability_contract: Mapped[str | None] = mapped_column(String(100))
    combination_algorithm_version: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)

    predictions: Mapped[list[ModelPrediction]] = relationship(
        back_populates="prediction_run", cascade="all, delete-orphan"
    )
    settlement: Mapped[PredictionSettlement | None] = relationship(
        back_populates="prediction_run", uselist=False
    )
    model_components: Mapped[list[PredictionModelComponent]] = relationship(
        back_populates="prediction_run", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "publication_mode IN ('live', 'historical')",
            name="ck_prediction_runs_publication_mode",
        ),
        CheckConstraint(
            "feature_cutoff_at_ms <= published_at_ms",
            name="ck_prediction_runs_cutoff_before_publication",
        ),
        CheckConstraint(
            "domain IS NULL OR domain IN ('thoroughbred', 'jeju')",
            name="ck_prediction_runs_domain",
        ),
        CheckConstraint(
            "prediction_stage IS NULL OR prediction_stage IN "
            "('initial_card', 'pre_race_update')",
            name="ck_prediction_runs_stage",
        ),
        CheckConstraint(
            "data_availability_status IS NULL OR data_availability_status IN "
            "('complete', 'partial', 'not_available')",
            name="ck_prediction_runs_availability",
        ),
        Index("ix_prediction_runs_date_mode", "race_date_local", "publication_mode"),
        Index("ix_prediction_runs_parent_id", "parent_prediction_run_id"),
    )


class ModelPrediction(Base):
    """Immutable runner-level probabilities belonging to a publication."""

    __tablename__ = "model_predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prediction_run_id: Mapped[int] = mapped_column(
        ForeignKey("prediction_runs.id", ondelete="RESTRICT"), nullable=False
    )
    race_id: Mapped[int] = mapped_column(
        ForeignKey("races.id", ondelete="RESTRICT"), nullable=False
    )
    race_entry_id: Mapped[int] = mapped_column(
        ForeignKey("race_entries.id", ondelete="RESTRICT"), nullable=False
    )
    horse_number: Mapped[int] = mapped_column(Integer, nullable=False)
    prob_win: Mapped[float] = mapped_column(Float, nullable=False)
    prob_top2: Mapped[float] = mapped_column(Float, nullable=False)
    prob_top3: Mapped[float] = mapped_column(Float, nullable=False)
    a_rank_in_race: Mapped[int | None] = mapped_column(Integer)
    field_size: Mapped[int | None] = mapped_column(Integer)
    raw_a_top3_score: Mapped[float | None] = mapped_column(Float)
    raw_bc_top3_score: Mapped[float | None] = mapped_column(Float)
    raw_win_score: Mapped[float | None] = mapped_column(Float)
    raw_rank_score: Mapped[float | None] = mapped_column(Float)
    raw_order_score: Mapped[float | None] = mapped_column(Float)
    beta_set: Mapped[float | None] = mapped_column(Float)
    beta_order: Mapped[float | None] = mapped_column(Float)
    runner_identifier: Mapped[str | None] = mapped_column(String(50))
    jockey_identifier: Mapped[str | None] = mapped_column(String(50))
    trainer_identifier: Mapped[str | None] = mapped_column(String(50))
    owner_identifier: Mapped[str | None] = mapped_column(String(50))
    starter_status: Mapped[str | None] = mapped_column(String(30))
    cancellation_status: Mapped[str | None] = mapped_column(String(30))
    body_weight_kg: Mapped[float | None] = mapped_column(Float)
    body_weight_change_kg: Mapped[float | None] = mapped_column(Float)
    data_quality_flags_json: Mapped[str | None] = mapped_column(Text)

    prediction_run: Mapped[PredictionRun] = relationship(back_populates="predictions")
    outcome: Mapped[PredictionOutcome | None] = relationship(
        back_populates="model_prediction", uselist=False
    )
    explanations: Mapped[list[ModelPredictionExplanation]] = relationship(
        back_populates="model_prediction", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint(
            "prediction_run_id",
            "race_entry_id",
            name="uq_model_predictions_run_entry",
        ),
        CheckConstraint("horse_number > 0", name="ck_model_predictions_positive_horse"),
        CheckConstraint(
            "prob_win >= 0 AND prob_win <= 1",
            name="ck_model_predictions_win_probability",
        ),
        CheckConstraint(
            "prob_top2 >= 0 AND prob_top2 <= 1",
            name="ck_model_predictions_top2_probability",
        ),
        CheckConstraint(
            "prob_top3 >= 0 AND prob_top3 <= 1",
            name="ck_model_predictions_top3_probability",
        ),
        CheckConstraint(
            "a_rank_in_race IS NULL OR a_rank_in_race > 0",
            name="ck_model_predictions_positive_rank",
        ),
        CheckConstraint(
            "field_size IS NULL OR field_size > 0",
            name="ck_model_predictions_positive_field_size",
        ),
        Index("ix_model_predictions_race", "race_id", "prediction_run_id"),
        Index("ix_model_predictions_race_entry_id", "race_entry_id"),
    )


class PredictionModelComponent(Base):
    """Hash-verified model component used by one immutable publication."""

    __tablename__ = "prediction_model_components"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prediction_run_id: Mapped[int] = mapped_column(
        ForeignKey("prediction_runs.id", ondelete="RESTRICT"), nullable=False
    )
    component: Mapped[str] = mapped_column(String(30), nullable=False)
    model_version: Mapped[str] = mapped_column(String(150), nullable=False)
    candidate_name: Mapped[str] = mapped_column(String(100), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_sha256: Mapped[str | None] = mapped_column(String(64))
    algorithm_version: Mapped[str | None] = mapped_column(String(100))
    parameters_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    prediction_run: Mapped[PredictionRun] = relationship(back_populates="model_components")

    __table_args__ = (
        UniqueConstraint(
            "prediction_run_id",
            "component",
            name="uq_prediction_model_components_run_component",
        ),
        Index("ix_prediction_model_components_run_id", "prediction_run_id"),
    )


class ModelPredictionExplanation(Base):
    """Top positive/negative raw-score contribution for one runner."""

    __tablename__ = "model_prediction_explanations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_prediction_id: Mapped[int] = mapped_column(
        ForeignKey("model_predictions.id", ondelete="RESTRICT"), nullable=False
    )
    component: Mapped[str] = mapped_column(String(30), nullable=False, default="A")
    feature_name: Mapped[str] = mapped_column(String(150), nullable=False)
    readable_feature_name: Mapped[str] = mapped_column(String(150), nullable=False)
    feature_value_json: Mapped[str] = mapped_column(Text, nullable=False)
    field_percentile: Mapped[float | None] = mapped_column(Float)
    contribution_direction: Mapped[str] = mapped_column(String(10), nullable=False)
    contribution_value: Mapped[float] = mapped_column(Float, nullable=False)
    contribution_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    explanation_type: Mapped[str] = mapped_column(String(30), nullable=False)
    explanation_method: Mapped[str] = mapped_column(String(50), nullable=False)
    source_cutoff_at_ms: Mapped[int | None] = mapped_column(BigInteger)

    model_prediction: Mapped[ModelPrediction] = relationship(back_populates="explanations")

    __table_args__ = (
        UniqueConstraint(
            "model_prediction_id",
            "component",
            "contribution_direction",
            "contribution_rank",
            name="uq_model_prediction_explanations_direction_rank",
        ),
        CheckConstraint(
            "contribution_direction IN ('positive', 'negative')",
            name="ck_model_prediction_explanations_direction",
        ),
        CheckConstraint(
            "contribution_rank >= 1 AND contribution_rank <= 3",
            name="ck_model_prediction_explanations_rank",
        ),
        CheckConstraint(
            "explanation_type IN "
            "('interpretable', 'categorical_model_effect', 'data_quality_flag')",
            name="ck_model_prediction_explanations_type",
        ),
        CheckConstraint(
            "field_percentile IS NULL OR "
            "(field_percentile >= 0 AND field_percentile <= 1)",
            name="ck_model_prediction_explanations_percentile",
        ),
        Index("ix_model_prediction_explanations_prediction_id", "model_prediction_id"),
    )


class PredictionSettlement(Base):
    """Immutable outcome snapshot and aggregate metrics for one publication."""

    __tablename__ = "prediction_settlements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(36), nullable=False, unique=True)
    prediction_run_id: Mapped[int] = mapped_column(
        ForeignKey("prediction_runs.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    settled_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    outcomes_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    n_races: Mapped[int] = mapped_column(Integer, nullable=False)
    n_entries: Mapped[int] = mapped_column(Integer, nullable=False)
    n_excluded_races: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    win_log_loss: Mapped[float] = mapped_column(Float, nullable=False)
    win_brier: Mapped[float] = mapped_column(Float, nullable=False)
    win_ece: Mapped[float] = mapped_column(Float, nullable=False)
    win_top1_hit_rate: Mapped[float] = mapped_column(Float, nullable=False)
    win_top3_inclusion_rate: Mapped[float] = mapped_column(Float, nullable=False)
    top2_log_loss: Mapped[float] = mapped_column(Float, nullable=False)
    top3_log_loss: Mapped[float] = mapped_column(Float, nullable=False)

    prediction_run: Mapped[PredictionRun] = relationship(back_populates="settlement")
    outcomes: Mapped[list[PredictionOutcome]] = relationship(
        back_populates="settlement", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("n_races > 0", name="ck_prediction_settlements_positive_races"),
        CheckConstraint("n_entries > 0", name="ck_prediction_settlements_positive_entries"),
        CheckConstraint(
            "n_excluded_races >= 0 AND n_excluded_races < n_races",
            name="ck_prediction_settlements_excluded_races",
        ),
        Index("ix_prediction_settlements_settled", "settled_at_ms"),
    )


class PredictionOutcome(Base):
    """Runner-level labels frozen at settlement time."""

    __tablename__ = "prediction_outcomes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    settlement_id: Mapped[int] = mapped_column(
        ForeignKey("prediction_settlements.id", ondelete="RESTRICT"), nullable=False
    )
    model_prediction_id: Mapped[int] = mapped_column(
        ForeignKey("model_predictions.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    finish_position: Mapped[int | None] = mapped_column(Integer)
    is_scored: Mapped[bool] = mapped_column(Boolean, nullable=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(100))
    win: Mapped[bool | None] = mapped_column(Boolean)
    top2: Mapped[bool | None] = mapped_column(Boolean)
    top3: Mapped[bool | None] = mapped_column(Boolean)
    win_log_loss: Mapped[float | None] = mapped_column(Float)

    settlement: Mapped[PredictionSettlement] = relationship(back_populates="outcomes")
    model_prediction: Mapped[ModelPrediction] = relationship(back_populates="outcome")

    __table_args__ = (
        CheckConstraint(
            "finish_position IS NULL OR finish_position > 0",
            name="ck_prediction_outcomes_positive_finish",
        ),
        CheckConstraint(
            "(is_scored AND exclusion_reason IS NULL AND win IS NOT NULL "
            "AND top2 IS NOT NULL AND top3 IS NOT NULL AND win_log_loss IS NOT NULL) "
            "OR (NOT is_scored AND exclusion_reason IS NOT NULL AND win IS NULL "
            "AND top2 IS NULL AND top3 IS NULL AND win_log_loss IS NULL)",
            name="ck_prediction_outcomes_scoring_state",
        ),
        Index("ix_prediction_outcomes_settlement", "settlement_id"),
    )

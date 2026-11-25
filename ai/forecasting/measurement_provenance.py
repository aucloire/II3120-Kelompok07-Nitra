"""Research-only measurement evidence and non-destructive quality-status sidecar.

Records distinguish original CSV fields (if captured by an ingesting caller)
from *accepted aggregated buckets* produced by the current research loaders.
No status is a sensor-fault diagnosis or operational forecasting approval.
"""

import argparse
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from ai.forecasting.constant_run_audit import (
    SCHEMA_VERSION as RUN_SCHEMA,
    audit_coverage_runs,
    constant_runs,
)
from ai.forecasting.experiment import (
    FORECAST_PARAMETERS, KAGGLE_COLUMNS, MONTERIA_COLUMNS,
    load_kaggle, load_monteria,
)
from ai.forecasting.features import from_epoch
from ai.forecasting.forecast_coverage import AUDIT_SCHEMA as COVERAGE_SCHEMA
from ai.forecasting.horizon_features import SUPPORTED_STEPS
from ai.forecasting.transfer_validation import _checksum

SCHEMA_VERSION = "nitra-measurement-evidence-v1"
SIGNAL_CONSTANT = "past_constant_run_at_least_threshold"
SIGNAL_GAP = "prior_cadence_bucket_missing"
ALLOWED_SIGNALS = frozenset((SIGNAL_CONSTANT, SIGNAL_GAP))


@dataclass(frozen=True, slots=True)
class MeasurementEvidence:
    """Immutable evidence record; never infer raw fields from aggregated data.

    An original source field records the exact CSV text and row number. A
    completed bucket records the accepted *aggregate*, not the original field.
    Both must point to the actual source checksum and printed clock label.
    """

    record_kind: str
    parameter: str
    source_id: str
    source_sha256: str
    source_column: str
    source_local_label: str
    declared_unit_token: str | None
    raw_value_text: str | None = None
    source_csv_row_number: int | None = None
    accepted_aggregated_value: float | None = None
    quality_signals: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.parameter not in FORECAST_PARAMETERS:
            raise ValueError("Unsupported measurement parameter")
        if (not isinstance(self.source_id, str) or not self.source_id.strip()
                or not isinstance(self.source_column, str) or not self.source_column.strip()
                or not isinstance(self.source_local_label, str) or not self.source_local_label.strip()):
            raise ValueError("Source id, column and time label are required")
        if (not isinstance(self.source_sha256, str)
                or re.fullmatch(r"[0-9a-f]{64}", self.source_sha256) is None):
            raise ValueError("The actual source CSV SHA256 is required")
        if self.declared_unit_token is not None and not isinstance(self.declared_unit_token, str):
            raise ValueError("Declared unit token must be a source string or None")
        if (not isinstance(self.quality_signals, tuple)
                or len(set(self.quality_signals)) != len(self.quality_signals)
                or any(flag not in ALLOWED_SIGNALS for flag in self.quality_signals)):
            raise ValueError("Unsupported or duplicate quality signals")
        if self.record_kind == "original_csv_field":
            if (not isinstance(self.raw_value_text, str)
                    or type(self.source_csv_row_number) is not int
                    or self.source_csv_row_number < 2
                    or self.accepted_aggregated_value is not None):
                raise ValueError("Original field requires exact raw text and CSV row number")
        elif self.record_kind == "accepted_aggregated_bucket":
            if (self.raw_value_text is not None or self.source_csv_row_number is not None
                    or isinstance(self.accepted_aggregated_value, bool)
                    or not isinstance(self.accepted_aggregated_value, (int, float))
                    or not math.isfinite(self.accepted_aggregated_value)):
                raise ValueError("Aggregated bucket cannot claim raw source text or a row number")
        else:
            raise ValueError("Unsupported evidence kind")

    def as_dict(self) -> dict[str, Any]:
        return {
            "schemaVersion": SCHEMA_VERSION,
            "recordKind": self.record_kind,
            "parameter": self.parameter,
            "source": {
                "id": self.source_id,
                "csvSha256": self.source_sha256,
                "columnHeader": self.source_column,
                "csvRowNumber": self.source_csv_row_number,
            },
            "sourceLocalTimestampLabel": self.source_local_label,
            "rawFieldText": self.raw_value_text,
            "acceptedAggregatedValue": self.accepted_aggregated_value,
            "declaredUnitTokenUnverified": self.declared_unit_token,
            "verification": {
                "physicalUnit": "unverified",
                "timestampClock": "unverified",
                "calibration": "unverified",
                "sensorProvenance": "unverified",
            },
            "qualitySignals": list(self.quality_signals),
            "qualityStatus": "review_recommended" if self.quality_signals else "observed_unverified",
            "operationalForecastEligible": False,
        }


def _column_and_unit(dataset: str, parameter: str) -> tuple[str, str | None]:
    if dataset == "kaggle":
        if parameter not in KAGGLE_COLUMNS:
            raise ValueError("No source column for this parameter")
        header = KAGGLE_COLUMNS[parameter]
        # These are tokens PRINTED by the source, not verified physical units.
        return header, {"DO": "g/ml", "TEMPERATURE": "C"}.get(parameter)
    if dataset == "hourly":
        return MONTERIA_COLUMNS[parameter], None
    raise ValueError("Unknown dataset")


def past_only_quality_signals(
    observations: dict[int, float], *, step_seconds: int, minimum_minutes: int,
) -> dict[int, tuple[str, ...]]:
    """Screen only elapsed equal-value history; a gap breaks its continuity.

    A maximal run is discovered retrospectively, but a timestamp receives the
    constant signal only after the past required number of buckets has elapsed.
    This signal cannot depend on any later value or a future forecast label.
    """
    if (step_seconds not in SUPPORTED_STEPS or type(minimum_minutes) is not int
            or minimum_minutes <= 0 or minimum_minutes * 60 % step_seconds):
        raise ValueError("Invalid cadence or constant-run threshold")
    required = minimum_minutes * 60 // step_seconds
    signals: dict[int, set[str]] = {stamp: set() for stamp in observations}
    ordered = sorted(t for t in observations if t % step_seconds == 0)
    for preceding, current in zip(ordered, ordered[1:]):
        if current - preceding != step_seconds:
            signals[current].add(SIGNAL_GAP)
    for run in constant_runs(observations, step_seconds=step_seconds):
        if run["buckets"] >= required:
            for timestamp in range(run["start"] + (required - 1) * step_seconds,
                                   run["end"] + step_seconds, step_seconds):
                signals[timestamp].add(SIGNAL_CONSTANT)
    return {timestamp: tuple(sorted(flags)) for timestamp, flags in signals.items()}


def build_evidence_report(
    coverage: dict, runs: dict,
    source: dict[str, dict[int, float]], target: dict[str, dict[int, float]], *,
    dataset: str, source_id: str, target_id: str,
    source_sha256: str, target_sha256: str,
    source_loader_audit: dict, target_loader_audit: dict,
    step_seconds: int, coverage_sha256: str,
    run_audit_sha256: str,
    records_output: Path | None = None,
) -> dict[str, Any]:
    """Verify both upstream reports and create a traceable sidecar.

    Optional JSONL contains one record per ACCEPTED aggregated bucket. This
    does not reconstruct raw CSV cells or reclassify invalid source rows.
    """
    if (coverage.get("schemaVersion") != COVERAGE_SCHEMA
            or runs.get("schemaVersion") != RUN_SCHEMA
            or coverage.get("researchOnly") is not True
            or runs.get("researchOnly") is not True
            or coverage.get("deploymentEligible") is not False
            or runs.get("deploymentEligible") is not False
            or runs.get("provenance", {}).get("coverageSha256") != coverage_sha256):
        raise ValueError("Audit chain must consist of matching research-only reports")
    minimum = runs.get("minimumConstantRunMinutes")
    max_runs = runs.get("maxReportedRunsPerParameter")
    checked = audit_coverage_runs(
        coverage, source, target, source_id=source_id, target_id=target_id,
        source_sha256=source_sha256, target_sha256=target_sha256,
        step_seconds=step_seconds, minimum_minutes=minimum,
        max_runs=max_runs, source_loader_audit=source_loader_audit,
        target_loader_audit=target_loader_audit,
    )
    if (checked["results"] != runs.get("results")
            or checked["provenance"]["source"] != runs.get("provenance", {}).get("source")
            or checked["provenance"]["target"] != runs.get("provenance", {}).get("target")):
        raise ValueError("Constant-run audit does not match current measurements")
    report: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "researchOnly": True,
        "deploymentEligible": False,
        "evidenceKind": "accepted_aggregated_bucket",
        "rawSourceRowsPreservedOnlyInOriginalInputs": True,
        "derivedFrom": {
            "coverageSha256": coverage_sha256,
            "constantRunAuditSha256": run_audit_sha256,
            "minimumConstantRunMinutes": minimum,
            "historyIntervalMinutes": step_seconds // 60,
        },
        "provenance": {}, "parameters": {},
        "limitations": [
            "Every exported observation is an accepted aggregate, not a raw sensor packet or CSV field.",
            "Raw source text is not reconstructible from the research aggregation; original files are unchanged.",
            "Reported unit tokens are source header claims, not physically verified units or conversions.",
            "Timestamps are source-local labels; UTC alignment and accuracy remain unverified.",
            "Sensor calibration and independent physical sensor provenance are unverified.",
            "Gap and constant-history signals are screening hints, not sensor-fault diagnoses.",
            "All records are operationally ineligible. Nothing here trains, selects or deploys a model.",
        ],
    }
    temporary_path: Path | None = None
    handle = None
    try:
        if records_output is not None:
            records_output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=records_output.parent,
                prefix=".nitra-evidence-", suffix=".tmp", delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
            handle = temporary_path.open("w", encoding="utf-8")
        for side, data, source_name, checksum, loader in (
            ("source", source, source_id, source_sha256, source_loader_audit),
            ("target", target, target_id, target_sha256, target_loader_audit),
        ):
            report["provenance"][side] = {
                "sourceId": source_name,
                "sourceCsvSha256": checksum,
                "loaderAudit": loader,
                "clockVerification": "unverified",
                "calibrationVerification": "unverified",
            }
            report["parameters"][side] = {}
            for parameter in FORECAST_PARAMETERS:
                values = data.get(parameter, {})
                if not values:
                    report["parameters"][side][parameter] = {
                        "status": "unavailable", "acceptedBuckets": 0,
                        "sourceColumn": None, "declaredUnitTokenUnverified": None,
                        "pastConstantFlagged": 0, "afterGapFlagged": 0,
                        "reviewRecommended": 0, "examples": [],
                    }
                    continue
                column, unit = _column_and_unit(dataset, parameter)
                screened = past_only_quality_signals(
                    values, step_seconds=step_seconds, minimum_minutes=minimum,
                )
                constant_count = sum(SIGNAL_CONSTANT in flags for flags in screened.values())
                if constant_count != runs["results"][side][parameter]["pastOnlyFlaggedOrigins"]:
                    raise ValueError("Past-only constant-history counts differ from run audit")
                gap_count = sum(SIGNAL_GAP in flags for flags in screened.values())
                examples = []
                review_count = 0
                for timestamp in sorted(values):
                    evidence = MeasurementEvidence(
                        record_kind="accepted_aggregated_bucket",
                        parameter=parameter, source_id=source_name,
                        source_sha256=checksum, source_column=column,
                        source_local_label=from_epoch(timestamp).isoformat(),
                        declared_unit_token=unit,
                        accepted_aggregated_value=float(values[timestamp]),
                        quality_signals=screened[timestamp],
                    ).as_dict()
                    if screened[timestamp]:
                        review_count += 1
                        if len(examples) < 3:
                            examples.append(evidence)
                    if handle is not None:
                        handle.write(json.dumps(evidence, ensure_ascii=False, allow_nan=False) + "\n")
                report["parameters"][side][parameter] = {
                    "status": "observed_unverified", "acceptedBuckets": len(values),
                    "sourceColumn": column, "declaredUnitTokenUnverified": unit,
                    "pastConstantFlagged": constant_count, "afterGapFlagged": gap_count,
                    "reviewRecommended": review_count, "examples": examples,
                }
        if handle is not None:
            handle.close()
            handle = None
            os.replace(temporary_path, records_output)
            temporary_path = None
        return report
    finally:
        if handle is not None:
            handle.close()
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Research-only measurement provenance and quality status")
    parser.add_argument("--dataset", choices=("kaggle", "hourly"), required=True)
    parser.add_argument("--input", type=Path, help="Kaggle ZIP")
    parser.add_argument("--source", type=Path, help="Source hourly CSV")
    parser.add_argument("--target", type=Path, help="Target hourly CSV")
    parser.add_argument("--coverage", type=Path, required=True)
    parser.add_argument("--run-audit", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--records-output", type=Path, help="Optional full bucket-evidence JSONL sidecar")
    args = parser.parse_args(argv)
    try:
        if args.dataset == "kaggle":
            if args.input is None or args.source is not None or args.target is not None:
                raise ValueError("Kaggle requires --input only")
        elif args.input is not None or args.source is None or args.target is None:
            raise ValueError("Hourly requires --source and --target only")
        protected = [p for p in (args.input, args.source, args.target,
                                 args.coverage, args.run_audit) if p is not None]
        outputs = [p for p in (args.output, args.records_output) if p is not None]
        resolved = [p.resolve() for p in protected + outputs]
        if len(resolved) != len(set(resolved)):
            raise ValueError("Output paths must be distinct and must not overwrite any input")
        coverage = json.loads(args.coverage.read_text(encoding="utf-8"))
        runs = json.loads(args.run_audit.read_text(encoding="utf-8"))
        coverage_sha = _checksum(args.coverage)
        runs_sha = _checksum(args.run_audit)
        if args.dataset == "kaggle":
            source_id = coverage["provenance"]["source"]["pondId"]
            target_id = coverage["provenance"]["target"]["pondId"]
            if (not isinstance(source_id, str) or not isinstance(target_id, str)
                    or not source_id.endswith(".csv") or not target_id.endswith(".csv")
                    or source_id == target_id):
                raise ValueError("Invalid Kaggle source and target member identities")
            source_digest, target_digest = _checksum(args.input, source_id), _checksum(args.input, target_id)
            source, source_loader = load_kaggle(args.input, source_id)
            target, target_loader = load_kaggle(args.input, target_id)
            step = 300
        else:
            source_id, target_id = str(args.source.resolve()), str(args.target.resolve())
            source_digest, target_digest = _checksum(args.source), _checksum(args.target)
            source, source_loader = load_monteria(args.source)
            target, target_loader = load_monteria(args.target)
            step = 3600
        report = build_evidence_report(
            coverage, runs, source, target, dataset=args.dataset,
            source_id=source_id, target_id=target_id,
            source_sha256=source_digest, target_sha256=target_digest,
            source_loader_audit=source_loader, target_loader_audit=target_loader,
            step_seconds=step, coverage_sha256=coverage_sha,
            run_audit_sha256=runs_sha, records_output=args.records_output,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                                          allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        parser.error(str(error))
    for side, parameters in report["parameters"].items():
        for parameter, summary in parameters.items():
            print(f"{side} {parameter}: accepted={summary['acceptedBuckets']}, "
                  f"past-constant={summary['pastConstantFlagged']}, "
                  f"after-gap={summary['afterGapFlagged']}, status={summary['status']}")
    print(f"Measurement evidence: {args.output}")
    if args.records_output is not None:
        print(f"Aggregated evidence JSONL: {args.records_output}")
    print("RESEARCH ONLY: no verified units, timestamps, calibration or live forecasts")


if __name__ == "__main__":
    main()

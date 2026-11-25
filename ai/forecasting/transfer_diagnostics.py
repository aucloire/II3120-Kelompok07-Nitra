"""Post-selection research diagnostics for held-out water-quality forecasts.

No fitting or model choice happens here. Chronological error slices and input
flatline screens help interpret transfer results, not certify live sensors.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from ai.forecasting.experiment import scores

FLATLINE_MINUTES = 180


def past_flatline_flags(
    observations: dict[int, float], origins: np.ndarray, step_seconds: int,
    *, minimum_minutes: int = FLATLINE_MINUTES,
) -> np.ndarray:
    """Flag origins with a long *completed* run of exact past sensor values.

    A gap, even when the values on both sides match, breaks a run. No values
    after the forecast origin affect its flag; flags do not confirm a fault.
    """
    origins = np.asarray(origins)
    if origins.ndim != 1 or not np.issubdtype(origins.dtype, np.integer):
        raise ValueError("origins must be an integer vector")
    if step_seconds <= 0 or minimum_minutes <= 0 or minimum_minutes * 60 % step_seconds:
        raise ValueError("Invalid exact run duration or sensor interval")
    if len(origins) > 1 and np.any(np.diff(origins) <= 0):
        raise ValueError("origins must strictly increase")
    needed = minimum_minutes * 60 // step_seconds
    flagged = set()
    previous_time = None
    previous_value = None
    run = 0
    for stamp, value in sorted(observations.items()):
        if (previous_time is not None and stamp - previous_time == step_seconds
                and value == previous_value):
            run += 1
        else:
            run = 1
        if run >= needed:
            flagged.add(stamp)
        previous_time, previous_value = stamp, value
    return np.fromiter((int(origin) in flagged for origin in origins), dtype=bool, count=len(origins))


def _error_metrics(actual: np.ndarray, predicted: np.ndarray) -> dict | None:
    if not len(actual):
        return None
    error = np.abs(actual - predicted)
    return {
        **scores(actual, predicted),
        "absoluteErrorP50": float(np.percentile(error, 50)),
        "absoluteErrorP90": float(np.percentile(error, 90)),
        "absoluteErrorP99": float(np.percentile(error, 99)),
        "absoluteErrorMax": float(np.max(error)),
    }


def heldout_diagnostics(
    actual: np.ndarray, predicted: np.ndarray, baseline: np.ndarray,
    origins: np.ndarray, target_times: np.ndarray,
    raw_observations: dict[int, float], step_seconds: int,
) -> dict:
    """Describe forecast errors in time and by past-only flatline context.

    Diagnostic percentiles and periods are read-only descriptions of the heldout
    data. They must NEVER be used to change the source-selected model.
    """
    actual, predicted, baseline = [np.asarray(x, dtype=float) for x in (actual, predicted, baseline)]
    origins, target_times = [np.asarray(x) for x in (origins, target_times)]
    n = len(actual)
    if not n or any(x.ndim != 1 or len(x) != n for x in (actual, predicted, baseline, origins, target_times)):
        raise ValueError("Diagnostic arrays must be aligned nonempty vectors")
    if not all(np.all(np.isfinite(x)) for x in (actual, predicted, baseline)):
        raise ValueError("Nonfinite values cannot be scored")
    if not np.issubdtype(origins.dtype, np.integer) or not np.issubdtype(target_times.dtype, np.integer):
        raise ValueError("Forecast times must be integer seconds")
    if np.any(target_times <= origins) or (n > 1 and (np.any(np.diff(origins) <= 0) or np.any(np.diff(target_times) <= 0))):
        raise ValueError("Chronological target times must follow strictly increasing origins")
    flags = past_flatline_flags(raw_observations, origins, step_seconds)
    segments = []
    for index, part in enumerate(np.array_split(np.arange(n), 3), start=1):
        if len(part):
            segments.append({
                "chronologicalPart": index,
                "samples": len(part),
                "firstTargetSourceLocalSeconds": int(target_times[part[0]]),
                "lastTargetSourceLocalSeconds": int(target_times[part[-1]]),
                "selected": scores(actual[part], predicted[part]),
                "persistence": scores(actual[part], baseline[part]),
            })
    return {
        "interpretation": "heldout_diagnostics_only_not_model_selection_or_sensor_failure_proof",
        "samples": n,
        "selected": _error_metrics(actual, predicted),
        "persistence": _error_metrics(actual, baseline),
        "chronologicalParts": segments,
        "pastOnlyExactFlatline": {
            "thresholdMinutes": FLATLINE_MINUTES,
            "flaggedOrigins": int(np.count_nonzero(flags)),
            "flaggedOriginFraction": float(np.mean(flags)),
            "flagged": {"samples": int(np.count_nonzero(flags)),
                        "selected": _error_metrics(actual[flags], predicted[flags])},
            "notFlagged": {"samples": int(np.count_nonzero(~flags)),
                           "selected": _error_metrics(actual[~flags], predicted[~flags])},
            "interpretation": "exact_repetition_screen_only_not_confirmed_sensor_failure",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print research-only multivariate transfer error diagnostics")
    parser.add_argument("--input", required=True, type=Path, help="Multivariate transfer JSON report")
    args = parser.parse_args(argv)
    try:
        report = json.loads(args.input.read_text(encoding="utf-8"))
        if report.get("schemaVersion") != "nitra-multivariate-transfer-v1" or report.get("deploymentEligible") is not False:
            raise ValueError("Expected a research-only multivariate transfer report")
        for code, result in report["results"].items():
            if result["status"] != "evaluated_not_deployed":
                print(f"{code}: unavailable ({result.get('reason', 'no evaluated model')})")
                continue
            diagnostics = result.get("targetDiagnostics")
            if not isinstance(diagnostics, dict):
                raise ValueError("Report lacks target diagnostics; rerun multivariate evaluation")
            selected = diagnostics["selected"]
            flagged = diagnostics["pastOnlyExactFlatline"]
            shift = result.get("shiftDiagnostics", {}).get("oneHourAbsoluteChange", {})
            change_summary = "change audit unavailable; regenerate the transfer report"
            if shift.get("status") == "assessed_not_deployed":
                share = shift["selectedAbsoluteErrorShareAboveCutoff"]
                share_text = "undefined" if share is None else f"{share:.1%}"
                change_summary = (
                    f"large-change fraction={shift['targetHeldoutAboveCutoffFraction']:.1%}, "
                    f"error share={share_text}"
                )
            elif shift.get("status") == "unavailable":
                change_summary = "large-change audit unavailable (zero source cutoff)"
            print(f"{code}: {result['selectedOnSourceValidation']} | "
                  f"MAE={selected['mae']:.4f}, P90={selected['absoluteErrorP90']:.4f}, "
                  f"max={selected['absoluteErrorMax']:.4f}; "
                  f"past-flatline flag={flagged['flaggedOriginFraction']:.1%}; "
                  f"{change_summary}")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print("RESEARCH ONLY: error diagnostics do not approve a model or diagnose a sensor")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

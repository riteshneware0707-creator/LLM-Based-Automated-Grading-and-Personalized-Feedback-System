"""Compute score-level accuracy metrics from de-identified teacher grades."""

import argparse
import csv
import json
import math
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

CSV_COLUMNS = {"predicted_score", "teacher_score", "max_score"}


def summarize_scores(rows: Iterable[Mapping[str, Any]]) -> dict[str, int | float]:
    absolute_errors: list[float] = []
    normalized_errors: list[float] = []
    signed_errors: list[float] = []
    exact_matches = 0

    for row_number, row in enumerate(rows, start=2):
        try:
            predicted = float(row["predicted_score"])
            teacher = float(row["teacher_score"])
            maximum = float(row["max_score"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(
                f"CSV row {row_number} must contain numeric predicted_score, "
                "teacher_score, and max_score values."
            ) from error

        if not all(math.isfinite(value) for value in (predicted, teacher, maximum)):
            raise ValueError(f"CSV row {row_number} contains a non-finite score.")
        if maximum <= 0:
            raise ValueError(f"CSV row {row_number} must have max_score greater than zero.")
        if not 0 <= predicted <= maximum or not 0 <= teacher <= maximum:
            raise ValueError(
                f"CSV row {row_number} scores must be between zero and max_score."
            )

        error = predicted - teacher
        absolute_errors.append(abs(error))
        normalized_errors.append(abs(error) / maximum * 100)
        signed_errors.append(error)
        exact_matches += predicted == teacher

    count = len(absolute_errors)
    if not count:
        raise ValueError("The CSV must contain at least one scored example.")

    return {
        "examples": count,
        "mean_absolute_error_marks": round(sum(absolute_errors) / count, 4),
        "mean_absolute_error_percent": round(sum(normalized_errors) / count, 4),
        "mean_bias_marks": round(sum(signed_errors) / count, 4),
        "exact_agreement_percent": round(exact_matches / count * 100, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Measure grading scores against teacher-verified marks."
    )
    parser.add_argument("csv_file", type=Path)
    args = parser.parse_args(argv)

    try:
        with args.csv_file.open(newline="", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            fieldnames = reader.fieldnames or []
            if len(fieldnames) != len(CSV_COLUMNS) or set(fieldnames) != CSV_COLUMNS:
                raise ValueError(
                    "CSV headers must be exactly: predicted_score, teacher_score, max_score."
                )
            metrics = summarize_scores(reader)
    except (OSError, csv.Error, ValueError) as error:
        parser.error(str(error))

    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

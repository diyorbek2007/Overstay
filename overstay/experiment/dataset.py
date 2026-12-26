"""The frozen files: a dataset that approaches may read, and labels that they may not."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ..errors import InputError
from ..loader import Fields, check_ref, parse_case, parse_json, read_bounded
from ..timeutil import parse_timestamp

DATASET_SCHEMA, LABELS_SCHEMA = "overstay-dataset-0.1", "overstay-labels-0.1"
MAX_DATASET_BYTES = 16 * 1_048_576
MAX_ITEMS = 1000
KINDS = ("grant", "departure", "transfer", "contract_end")
VIOLATIONS = ("none", "ended_late", "remains")


@dataclass(frozen=True)
class Dataset:
    """Everything an approach may know. It has no way to reach the labels."""
    source: dict
    start: datetime
    end: datetime
    #: parsed cases by ID, in ID order
    cases: dict
    fingerprint: str
    document: dict


@dataclass(frozen=True)
class Label:
    case_id: str
    type: str
    violation: str
    eligible_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    provable_at: datetime | None


@dataclass(frozen=True)
class Labels:
    items: dict
    fingerprint: str
    document: dict


@dataclass(frozen=True)
class Experiment:
    dataset: Dataset
    labels: Labels


def fingerprint(document: dict, key: str) -> str:
    """SHA-256 of the content; the order of the items does not matter."""
    ordered = {**document, key: sorted(document[key], key=lambda item: item["case_id"])}
    text = json.dumps(ordered, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def dump(document: dict) -> str:
    """One item per line, so that two datasets can be compared with ``diff``."""
    key = "cases" if "cases" in document else "labels"
    head = json.dumps({k: v for k, v in document.items() if k != key}, indent=1)[:-2]
    items = ",\n".join(json.dumps(item, separators=(",", ":")) for item in document[key])
    return f'{head},\n "{key}": [\n{items}\n ]\n}}\n'


def assemble(source: dict, horizon: tuple, cases: list, labels: list) -> Experiment:
    dataset = parse_dataset({
        "schema_version": DATASET_SCHEMA, "source": source,
        "horizon": {"start": horizon[0].isoformat(), "end": horizon[1].isoformat()},
        "cases": cases})
    return Experiment(dataset, parse_labels({
        "schema_version": LABELS_SCHEMA, "dataset_fingerprint": dataset.fingerprint,
        "labels": labels}, dataset))


def _items(fields: Fields, key: str) -> list:
    items = fields.items(key, MAX_ITEMS)
    if not items:
        raise InputError("needs at least one item", key)
    return items


def parse_dataset(data: object) -> Dataset:
    fields = Fields(data, "dataset")
    fields.choice("schema_version", (DATASET_SCHEMA,))
    source = fields.get("source")
    if not isinstance(source, dict):
        raise InputError("must be an object", "source")
    span = Fields(fields.get("horizon"), "horizon")
    start, end = span.time("start"), span.time("end")
    span.done()
    if not timedelta(0) < end - start <= timedelta(days=60):
        raise InputError("must end after it starts, within 60 days", "horizon")
    cases = {}
    for entry in _items(fields, "cases"):
        case = parse_case(entry)
        if case.case_id in cases:
            raise InputError("a case_id appears twice", "cases")
        cases[case.case_id] = case
    fields.done()
    return Dataset(source, start, end, dict(sorted(cases.items())),
                   fingerprint(data, "cases"), data)


def _optional(fields: Fields, key: str) -> datetime | None:
    value = fields.get(key)
    return None if value is None else parse_timestamp(value, fields.where)


def parse_labels(data: object, dataset: Dataset) -> Labels:
    fields = Fields(data, "labels")
    fields.choice("schema_version", (LABELS_SCHEMA,))
    if fields.text("dataset_fingerprint") != dataset.fingerprint:
        raise InputError("these labels belong to another dataset", "dataset_fingerprint")
    labels = {}
    for index, entry in enumerate(_items(fields, "labels")):
        item = Fields(entry, f"labels[{index}]")
        label = Label(
            check_ref(item.get("case_id"), item.where), item.choice("type", KINDS),
            item.choice("violation", VIOLATIONS), item.time("eligible_at"),
            _optional(item, "violation_started_at"), _optional(item, "violation_ended_at"),
            _optional(item, "provable_at"))
        item.done()
        if ((label.violation == "none") != (label.started_at is None)
                or (label.violation == "ended_late") != (label.ended_at is not None)):
            raise InputError("the times do not fit the kind of violation", item.where)
        if label.case_id in labels:
            raise InputError("a case_id appears twice", item.where)
        labels[label.case_id] = label
    fields.done()
    if set(labels) != set(dataset.cases):
        raise InputError("the labels and the dataset must name the same cases", "labels")
    return Labels(dict(sorted(labels.items())), fingerprint(data, "labels"), data)


def read_file(path: str | Path) -> object:
    return parse_json(read_bounded(path, MAX_DATASET_BYTES), MAX_DATASET_BYTES)


def load(dataset_path: str | Path, labels_path: str | Path) -> Experiment:
    dataset = parse_dataset(read_file(dataset_path))
    return Experiment(dataset, parse_labels(read_file(labels_path), dataset))
